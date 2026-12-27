import {inspectProducerAudioBus} from "./producer-audio-bus.mjs";
import { collectFactoryDeviceProfileIds, collectPluginProfileIds, getProducerChainBlueprint, listProducerChainBlueprints, verifyProducerChain } from "./producer-chain-knowledge.mjs";

const TOOLS = new Set([
  "list_producer_chain_blueprints",
  "get_producer_chain_blueprint",
  "inspect_producer_chain",
  "inspect_producer_bus",
  "inspect_producer_return_bus",
]);

export function isProducerTool(name) {
  return TOOLS.has(name);
}

export async function callProducerTool(ctx, name, args) {
  if (name === "list_producer_chain_blueprints") return { blueprints: listProducerChainBlueprints() }
  if (name === "get_producer_chain_blueprint") return { blueprint: getProducerChainBlueprint(args.target) }
  if (name === "inspect_producer_chain") {
    const observed = await ctx.bridge.request("list_devices", { trackId: args.trackId });
    if (observed.trackId !== args.trackId) throw new Error(`observed track ${observed.trackId} does not match ${args.trackId}`);
    return { stateVersion: observed.stateVersion, trackId: observed.trackId,
      verification: verifyProducerChain(args.target, observed.devices) };
  }
  if (name === "inspect_producer_bus") {
    if (args.busKind === "audio") return inspectProducerAudioBus(ctx.bridge,args);
    const blueprint = getProducerChainBlueprint(args.target);
    if (!["shared-instrument-bus", "shared-audio-bus"].includes(blueprint.topology))
      throw new Error("target must be a shared-bus blueprint");
    if (!Array.isArray(args.children) || args.children.length !== blueprint.children.length ||
      new Set(args.children.map(({ role }) => role)).size !== args.children.length ||
      new Set(args.children.map(({ trackId }) => trackId)).size !== args.children.length ||
      blueprint.children.some(({ role }) => !args.children.some((child) => child.role === role))) {
      throw new Error("children must map each blueprint role to one distinct track");
    }
    const trackList = await ctx.bridge.request("list_tracks", {});
    const bus = trackList.tracks.find(({ id }) => id === args.busTrackId);
    if (!bus?.isGroup) throw new Error("busTrackId must identify an existing Group Track");
    const read = async (method, trackId) => {
      const observed = await ctx.bridge.request(method, { trackId });
      if (observed.trackId !== trackId || observed.stateVersion !== trackList.stateVersion)
        throw new Error(`${method} observation changed track identity or state version`);
      return observed;
    };
    const busDevices = await read("list_devices", args.busTrackId);
    const busChain = verifyProducerChain(args.target, busDevices.devices);
    const children = [];
    for (const expected of blueprint.children) {
      const { trackId, pluginId = null } = args.children.find(({ role }) => role === expected.role);
      const track = trackList.tracks.find(({ id }) => id === trackId);
      if (!track) throw new Error(`unknown child track ${trackId}`);
      const childDevices = await read("list_devices", trackId);
      const routing = await read("get_track_routing", trackId);
      const observedInstrumentProfileIds = collectFactoryDeviceProfileIds(childDevices.devices);
      const observedPluginIds = collectPluginProfileIds(childDevices.devices);
      const instrumentMatches = pluginId ? observedPluginIds.includes(pluginId)
        : expected.instrumentProfileId ? observedInstrumentProfileIds.includes(expected.instrumentProfileId) : null;
      const expectedSourceType = expected.sourceType ?? "midi";
      const sourceMatches = track.type === expectedSourceType && (instrumentMatches ?? true);
      children.push({ role: expected.role, trackId,
        expectedSourceType, observedSourceType: track.type ?? null, sourceMatches,
        expectedInstrumentProfileId: pluginId ? null : expected.instrumentProfileId, expectedPluginId: pluginId,
        observedInstrumentProfileIds, observedPluginIds, instrumentMatches,
        grouped: track.groupTrackId === args.busTrackId,
        routed: routing.output?.type?.id === args.busTrackId ||
          (track.groupTrackId === args.busTrackId && routing.output?.type?.id === "Group") });
    }
    return { target: args.target, busTrackId: args.busTrackId, stateVersion: trackList.stateVersion,
      busChain, children,
      matchesBlueprint: busChain.matchesRequiredOrder && children.every(({ sourceMatches, grouped, routed }) => sourceMatches && grouped && routed),
      limitation: "Sequential read-only observations; state-version equality guards against intervening Live edits but does not prove source content, audible signal flow, sound quality or hidden plugin state." };
  }
  if (name === "inspect_producer_return_bus") {
    const blueprint = getProducerChainBlueprint(args.target);
    if (!["shared-instrument-bus", "shared-audio-bus"].includes(blueprint.topology))
      throw new Error("target must be a shared-bus blueprint");
    if (!Array.isArray(args.children) || args.children.length !== blueprint.children.length ||
      new Set(args.children.map(({ role }) => role)).size !== args.children.length ||
      new Set(args.children.map(({ trackId }) => trackId)).size !== args.children.length ||
      blueprint.children.some(({ role }) => !args.children.some((child) => child.role === role)))
      throw new Error("children must map each blueprint role to one distinct track");
    const trackList = await ctx.bridge.request("list_tracks", {});
    const mixer = await ctx.bridge.request("get_set_mixer", {});
    if (mixer.stateVersion !== trackList.stateVersion) throw new Error("mixer state version changed");
    const bus = mixer.returns?.find(({ id }) => id === args.returnTrackId);
    if (!bus) throw new Error(`unknown Return bus ${args.returnTrackId}`);
    const read = async (method, trackId) => {
      const observed = await ctx.bridge.request(method, { trackId });
      if (observed.trackId !== trackId || observed.stateVersion !== trackList.stateVersion)
        throw new Error(`${method} observation changed track identity or state version`);
      return observed;
    };
    const busDevices = await read("list_devices", args.returnTrackId);
    const busChain = verifyProducerChain(args.target, busDevices.devices);
    const children = [];
    for (const expected of blueprint.children) {
      const { trackId, pluginId = null } = args.children.find(({ role }) => role === expected.role);
      const track = trackList.tracks.find(({ id }) => id === trackId);
      if (!track) throw new Error(`unknown child track ${trackId}`);
      const childDevices = await read("list_devices", trackId);
      const trackMixer = await read("get_track_mixer", trackId);
      const routing = await read("get_track_routing", trackId);
      const instrumentProfiles = collectFactoryDeviceProfileIds(childDevices.devices);
      const observedPluginIds = collectPluginProfileIds(childDevices.devices);
      const instrumentMatches = pluginId ? observedPluginIds.includes(pluginId)
        : expected.instrumentProfileId ? instrumentProfiles.includes(expected.instrumentProfileId) : null;
      const expectedSourceType = expected.sourceType ?? "midi";
      const sourceMatches = track.type === expectedSourceType && (instrumentMatches ?? true);
      const sends = trackMixer.sends?.filter(({ returnTrackId }) => returnTrackId === args.returnTrackId) ?? [];
      const send = sends.length === 1 ? sends[0] : null;
      const sendsOnly = routing.output?.type?.name === "Sends Only";
      children.push({ role: expected.role, trackId, expectedSourceType, observedSourceType: track.type ?? null,
        sourceMatches, expectedInstrumentProfileId: pluginId ? null : expected.instrumentProfileId,
        expectedPluginId: pluginId, observedInstrumentProfileIds: instrumentProfiles, observedPluginIds, instrumentMatches,
        sendId: send?.id ?? null, sendValue: send?.value ?? null, sendsOnly,
        routed: sendsOnly && typeof send?.value === "number" && send.value > 0 });
    }
    return { target: args.target, returnTrackId: args.returnTrackId, returnName: bus.name,
      stateVersion: trackList.stateVersion, busChain, children,
      matchesBlueprint: busChain.matchesRequiredOrder && children.every(({ sourceMatches, routed }) => sourceMatches && routed),
      limitation: "Sequential read-only observations; state-version equality guards edits but does not prove audible signal, source content, sound quality, or hidden plugin state." };
  }
  throw new Error(`unknown tool ${name}`);
}
