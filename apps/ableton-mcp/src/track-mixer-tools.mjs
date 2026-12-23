import { confirmedMutation, consumeConfirmation, issueGuarded, observeDevice, requireExpectedState } from "./tool-write-helpers.mjs";
import {trackFreeze} from "./track-freeze.mjs";
import { assertExpectedState } from "./bridge-protocol.mjs";
import {setTrackVolumeDb} from "./track-volume.mjs";
import {parameterAutomation} from './parameter-automation.mjs';
import {browserPreview} from './browser-preview.mjs';
import {selectedControl} from './selected-control.mjs';
import {overrideParameterAutomation} from './parameter-override.mjs';
import {setTrackSendDb} from "./track-send.mjs";
import {mixerPanning,assertStereoPan} from './panning.mjs';

async function historyMutation(ctx, method, args) {
  requireExpectedState(args);
  const observed = await ctx.bridge.request("get_history_state", {});
  assertExpectedState(args, observed);
  const available = method === "undo" ? observed.canUndo : observed.canRedo;
  if (!available) throw new Error(`${method} is not available`);
  return confirmedMutation(ctx.bridge, ctx.confirmations, {
    method, expectedStateVersion: args.expectedStateVersion, before: observed
  }, args);
}

function mixerFields(ctx, args, sends = true) {
  const fields = ["volume", "pan", "mute", "solo"].filter(key => args[key] !== undefined);
  for (const key of ["mute", "solo"]) if (args[key] !== undefined && typeof args[key] !== "boolean") throw new Error(`${key} must be boolean`);
  if (sends && args.sends !== undefined) {
    if (!Array.isArray(args.sends)) throw new Error("sends must be an array");
    const seen = new Set();
    for (const send of args.sends) {
      if (!send || typeof send.id !== "string" || !/^send-(0|[1-9][0-9]*)$/.test(send.id)) throw new Error(`unknown send ${send?.id}`);
      if (seen.has(send.id)) throw new Error(`duplicate send ${send.id}`);
      seen.add(send.id); fields.push(send.id);
    }
  }
  return fields.sort();
}

async function routeTracksToBus(ctx, args) {
  requireExpectedState(args);
  if (!Array.isArray(args.trackIds) || !args.trackIds.length) throw new Error("trackIds must be a non-empty array");
  if (new Set(args.trackIds).size !== args.trackIds.length) throw new Error("trackIds must be unique");
  if (args.trackIds.includes(args.busTrackId)) throw new Error("a group bus cannot route to itself");
  const observed = await ctx.bridge.request("list_tracks", {});
  assertExpectedState(args, observed);
  const bus = observed.tracks.find(({ id }) => id === args.busTrackId);
  if (!bus) throw new Error(`unknown busTrackId ${args.busTrackId}`);
  if (!bus.isGroup) throw new Error(`track ${args.busTrackId} is not a group bus`);
  const routes = [];
  for (const trackId of args.trackIds) {
    if (!observed.tracks.some(({ id }) => id === trackId)) throw new Error(`unknown trackId ${trackId}`);
    const routing = await ctx.bridge.request("get_track_routing", { trackId });
    assertExpectedState(args, routing);
    const identityMatches = routing.output.availableTypes.filter(({ id }) => id === args.busTrackId);
    const nameIsUnique = observed.tracks.filter(({ isGroup, name }) => isGroup && name === bus.name).length === 1;
    const matches = identityMatches.length ? identityMatches
      : nameIsUnique ? routing.output.availableTypes.filter(({ id, name }) =>
        name === bus.name && !observed.tracks.some(({ id: trackId }) => trackId === id)) : [];
    if (matches.length !== 1) throw new Error(`group bus ${args.busTrackId} is not an unambiguous output routing choice for ${trackId}`);
    routes.push({ trackId, outputTypeId: matches[0].id, before: routing.output.type });
  }
  return confirmedMutation(ctx.bridge, ctx.confirmations, {
    method: "route_tracks_to_bus", expectedStateVersion: args.expectedStateVersion,
    busTrackId: args.busTrackId, bus, routes
  }, args);
}

async function routeTracksToReturnBus(ctx, args) {
  requireExpectedState(args);
  if (!Array.isArray(args.trackIds) || !args.trackIds.length || args.trackIds.length > 64 || new Set(args.trackIds).size !== args.trackIds.length) throw new Error("trackIds must be 1-64 unique IDs");
  if (!/^return-(0|[1-9]\d*)$/.test(args.returnTrackId)) throw new Error("returnTrackId must be canonical");
  if (typeof args.sendValue !== "number" || !Number.isFinite(args.sendValue) || args.sendValue < 0 || args.sendValue > 1) throw new Error("sendValue must be between 0 and 1");
  const mixer = await ctx.bridge.request("get_set_mixer", {});
  assertExpectedState(args, mixer);
  const beforeReturn = mixer.returns?.find(({ id }) => id === args.returnTrackId);
  if (!beforeReturn) throw new Error(`unknown returnTrackId ${args.returnTrackId}`);
  const routes = [];
  for (const trackId of args.trackIds) {
    const beforeMixer = await ctx.bridge.request("get_track_mixer", { trackId });
    const beforeRouting = await ctx.bridge.request("get_track_routing", { trackId });
    assertExpectedState(args, beforeMixer);
    assertExpectedState(args, beforeRouting);
    const sends = beforeMixer.sends?.filter((send) => send.returnTrackId === args.returnTrackId) ?? [];
    const choices = beforeRouting.output?.availableTypes?.filter((choice) => choice.name === "Sends Only") ?? [];
    if (sends.length !== 1 || choices.length !== 1) throw new Error(`Return send or Sends Only routing unavailable for ${trackId}`);
    if (args.sendValue < sends[0].min || args.sendValue > sends[0].max) throw new Error(`sendValue outside native range for ${trackId}`);
    routes.push({ trackId, sendId: sends[0].id, outputTypeId: choices[0].id, beforeMixer, beforeRouting });
  }
  return confirmedMutation(ctx.bridge, ctx.confirmations, { method: "route_tracks_to_return_bus", expectedStateVersion: args.expectedStateVersion, returnTrackId: args.returnTrackId, sendValue: args.sendValue, beforeReturn, routes }, args);
}

async function setBulkTrackMixer(ctx, args) {
  requireExpectedState(args);
  const trackIds = args.trackIds;
  if (!Array.isArray(trackIds) || !trackIds.length) throw new Error("trackIds must be a non-empty array");
  if (new Set(trackIds).size !== trackIds.length) throw new Error("trackIds must be unique");
  if (trackIds.length > 64) throw new Error("trackIds supports at most 64 tracks");
  const hasChange = ["volume", "pan", "mute", "solo"].some((key) => args[key] !== undefined);
  if (!hasChange) throw new Error("at least one bulk mixer change is required");
  const before = await trackMixerContext(ctx, args, trackIds, mixerFields(ctx, args, false));
  const soloTracks = [];
  const observedList = before.tracks;
  for (const observed of observedList) {
    if (args.pan !== undefined) assertStereoPan(observed.pan);
    if (args.solo === true && observed.solo) soloTracks.push(observed.trackId);
    if (args.volume !== undefined && !Number.isFinite(Number(args.volume))) throw new Error("volume must be finite");
  }
  const tracks = trackIds.map((trackId, index) => {
    const observed = observedList[index];
    const changes = {};
    for (const key of ["volume", "pan"]) {
      if (args[key] === undefined) continue;
      const requestedValue = Number(args[key]);
      changes[key] = {
        previousValue: observed[key].value, requestedValue,
        value: Math.max(observed[key].min, Math.min(observed[key].max, requestedValue))
      };
    }
    for (const key of ["mute", "solo"]) {
      if (args[key] === undefined) continue;
      changes[key] = { previousValue: observed[key], value: args[key] };
    }
    return { trackId, changes };
  });
  return confirmedMutation(ctx.bridge, ctx.confirmations, { method: "set_bulk_track_mixer",
    expectedStateVersion: args.expectedStateVersion,
    trackIds, tracks, before,
    ...(args.solo === true && soloTracks.length ? { warning: `Tracks ${soloTracks.join(", ")} were already soloed.` } : {}) }, args);
}

async function setBusMixer(ctx, method, args) {
  requireExpectedState(args);
  if (method === "set_return_mixer") {
    if (typeof args.returnTrackId !== "string" || !/^return-(0|[1-9][0-9]*)$/.test(args.returnTrackId)) throw new Error("canonical Return Track ID required");
    const fields = mixerFields(ctx, args, false);
    if (!fields.length) throw new Error("at least one return mixer change is required");
    const before = await ctx.bridge.request("get_return_mixer_edit_context", {returnTrackId: args.returnTrackId, fields});
    assertExpectedState({expectedStateVersion:args.expectedStateVersion}, before);
    if (typeof before.identityToken !== "string" || !before.identityToken ||
        JSON.stringify(before.trackIds) !== JSON.stringify([args.returnTrackId]) ||
        before.tracks?.length !== 1 || before.tracks[0].trackId !== args.returnTrackId) throw new Error("native Return mixer context required; update the Live bridge");
    if (before.readyToChange !== true) throw new Error(`Return mixer changes refused: ${(before.reasons ?? []).join(", ")}`);
    const target = before.tracks[0], changes = {};
    if (args.pan !== undefined) assertStereoPan(target.pan);
    for (const key of fields) {
      if (key === "mute" || key === "solo") changes[key] = {previousValue: target[key], value: args[key]};
      else {
        const requestedValue = Number(args[key]);
        if (!Number.isFinite(requestedValue)) throw new Error(`${key} must be finite`);
        changes[key] = {previousValue: target[key].value, requestedValue,
          value: Math.max(target[key].min, Math.min(target[key].max, requestedValue))};
      }
    }
    return confirmedMutation(ctx.bridge, ctx.confirmations, {method,returnTrackId:args.returnTrackId,expectedStateVersion:args.expectedStateVersion,before,changes},args);
  }
  const fields = ["volume","pan","cueVolume","crossfader","outputChannelId"].filter(key=>args[key]!==undefined).sort();
  if (!fields.length) throw new Error("at least one master mixer change is required");
  const before = await ctx.bridge.request("get_master_mixer_edit_context", {fields});
  assertExpectedState({expectedStateVersion:args.expectedStateVersion}, before);
  if (typeof before.identityToken !== "string" || !before.identityToken || !before.master ||
      JSON.stringify(before.fields)!==JSON.stringify(fields)) throw new Error("native Main mixer context required; update the Live bridge");
  if (before.readyToChange !== true) throw new Error(`Main mixer changes refused: ${(before.reasons ?? []).join(", ")}`);
  const target = before.master;
  if (args.pan !== undefined) assertStereoPan(target.pan);
  const numericKeys = ["volume", "pan", "cueVolume", "crossfader"];
  const changes = {};
  if (args.outputChannelId !== undefined) {
    const routing = target.outputRouting;
    const choices = routing?.availableChannels.filter(({ id }) => id === args.outputChannelId) ?? [];
    if (!routing?.supported || choices.length !== 1) throw new Error("master output channel is unavailable or ambiguous");
    const selected = choices[0];
    changes.outputChannelId = { previous: routing.channel, value: selected };
  }
  for (const key of numericKeys) {
    if (args[key] === undefined) continue;
    const requestedValue = Number(args[key]);
    if (!Number.isFinite(requestedValue)) throw new Error(`${key} must be finite`);
    changes[key] = {
      previousValue: target[key].value, requestedValue,
      value: Math.max(target[key].min, Math.min(target[key].max, requestedValue))
    };
  }
  if (!Object.keys(changes).length) {
    throw new Error("at least one master mixer change is required");
  }
  const plan = { method, expectedStateVersion: args.expectedStateVersion, changes, before };
  return confirmedMutation(ctx.bridge, ctx.confirmations, plan, args);
}

async function setGroupFoldState(ctx, args) {
  requireExpectedState(args);
  if (typeof args.folded !== "boolean") throw new Error("folded must be a boolean");
  const observed = await ctx.bridge.request("list_tracks", {});
  assertExpectedState({ expectedStateVersion: args.expectedStateVersion }, observed);
  const track = observed.tracks.find(({ id }) => id === args.trackId);
  if (!track) throw new Error(`unknown trackId ${args.trackId}`);
  if (!track.isGroup) throw new Error(`track ${args.trackId} is not a group`);
  return confirmedMutation(ctx.bridge, ctx.confirmations, {
    method: "set_group_fold_state", expectedStateVersion: args.expectedStateVersion,
    trackId: args.trackId, folded: args.folded, before: track
  }, args);
}

async function setTrackFreezeState(ctx, args) {
  requireExpectedState(args);
  if (typeof args.frozen !== "boolean") throw new Error("frozen must be boolean");
  return trackFreeze(ctx.bridge,ctx.confirmations,ctx.trackFreezeHost,args);
}

async function setTrackMidiRouting(ctx, args) {
  requireExpectedState(args);
  const observed = await ctx.bridge.request("get_track_midi_routing", { trackId: args.trackId });
  assertExpectedState(args, observed);
  if (!observed.midiRouting?.supported) throw new Error("track MIDI note routing is not exposed by this Live version");
  const changes = {};
  for (const key of ["inNote", "outNote"]) {
    if (args[key] === undefined) continue;
    const value = Number(args[key]);
    if (!Number.isInteger(value) || value < 0 || value > 127) throw new Error(`${key} must be an integer MIDI note from 0 to 127`);
    changes[key] = value;
  }
  for (const key of ["inScale", "outScale"]) {
    if (args[key] === undefined) continue;
    if (typeof args[key] !== "boolean") throw new Error(`${key} must be boolean`);
    changes[key] = args[key];
  }
  if (!Object.keys(changes).length) throw new Error("at least one MIDI routing change is required");
  return confirmedMutation(ctx.bridge, ctx.confirmations, { method: "set_track_midi_routing", trackId: args.trackId,
    expectedStateVersion: args.expectedStateVersion, before: observed.midiRouting, changes }, args);
}

async function setTrackMixer(ctx, args) {
  requireExpectedState(args);
  const hasScalar = ["volume", "pan", "mute", "solo"].some((key) => args[key] !== undefined);
  if (!hasScalar && (!Array.isArray(args.sends) || args.sends.length === 0)) {
    throw new Error("at least one mixer change is required");
  }
  const before = await trackMixerContext(ctx, args, [args.trackId], mixerFields(ctx, args));
  const observed = before.tracks[0];
  if (args.pan !== undefined) assertStereoPan(observed.pan);
  const changes = {};
  for (const key of ["volume", "pan"]) {
    if (args[key] === undefined) continue;
    const requestedValue = Number(args[key]);
    if (!Number.isFinite(requestedValue)) throw new Error(`${key} must be finite`);
    changes[key] = {
      previousValue: observed[key].value, requestedValue,
      value: Math.max(observed[key].min, Math.min(observed[key].max, requestedValue))
    };
  }
  for (const key of ["mute", "solo"]) {
    if (args[key] === undefined) continue;
    if (typeof args[key] !== "boolean") throw new Error(`${key} must be boolean`);
    changes[key] = { previousValue: observed[key], value: args[key] };
  }
  if (args.sends !== undefined) {
    if (!Array.isArray(args.sends)) throw new Error("sends must be an array");
    const sends = new Map(observed.sends.map((send) => [send.id, send]));
    const seen = new Set();
    changes.sends = args.sends.map((change) => {
      const send = sends.get(change.id);
      if (!send) throw new Error(`unknown send ${change.id}`);
      if (seen.has(change.id)) throw new Error(`duplicate send ${change.id}`);
      seen.add(change.id);
      const requestedValue = Number(change.value);
      if (!Number.isFinite(requestedValue)) throw new Error(`send ${change.id} value must be finite`);
      return {
        id: send.id, returnTrackId: send.returnTrackId, name: send.name,
        previousValue: send.value, requestedValue,
        value: Math.max(send.min, Math.min(send.max, requestedValue))
      };
    });
  }
  const plan = {
    method: "set_track_mixer", trackId: args.trackId,
    expectedStateVersion: args.expectedStateVersion, before, changes
  };
  const issued = issueGuarded(ctx.confirmations, plan, args);
  if (issued) return issued;
  const result = await ctx.bridge.request("set_track_mixer", plan);
  return { dryRun: false, requested: plan, observed: result, timestamp: new Date().toISOString() };
}

async function setTrackRouting(ctx, args) {
  requireExpectedState(args);
  const observed = await ctx.bridge.request("get_track_routing_edit_context", { trackId: args.trackId });
  assertExpectedState(args, observed);
  if (!observed.identityToken || observed.trackId !== args.trackId) throw new Error("native routing context required; update the Live bridge");
  if (!observed.recordingOff || !observed.launchesClear) throw new Error("routing requires known inactive recording, count-in and pending launches");
  const changes = {};
  for (const [argument, section, field] of [
    ["inputTypeId", "input", "type"], ["inputChannelId", "input", "channel"],
    ["outputTypeId", "output", "type"], ["outputChannelId", "output", "channel"]
  ]) {
    if (args[argument] === undefined) continue;
    if (typeof args[argument] !== "string") throw new Error(`${argument} must be a string`);
    const choices = observed[section][field === "type" ? "availableTypes" : "availableChannels"];
    const matches = choices.filter(({ id }) => id === args[argument]);
    if (matches.length > 1) throw new Error(`ambiguous ${argument} ${args[argument]}`);
    const selected = matches[0];
    if (!selected) throw new Error(`unknown ${argument} ${args[argument]}`);
    changes[argument] = { previous: observed[section][field], value: selected };
  }
  if (args.monitoring !== undefined) {
    if (!observed.monitoring) throw new Error("monitoring is not supported on this track");
    const selected = observed.monitoring.choices.find(({ name, value }) => name === args.monitoring || value === args.monitoring);
    if (!selected) throw new Error(`unknown monitoring ${args.monitoring}`);
    changes.monitoring = { previous: { value: observed.monitoring.value, name: observed.monitoring.name }, value: selected };
  }
  if (!Object.keys(changes).length) throw new Error("at least one routing change is required");
  if (Object.keys(changes).some(key => key.startsWith("input") || key === "monitoring")) {
    if (observed.target?.isGroup !== false) throw new Error("input and monitoring changes are not supported on Group Tracks");
    const arm = observed.armStates?.[Number(args.trackId.slice(6))];
    if (observed.target?.isFrozen !== false || arm?.armed !== false || arm?.implicitArm !== false) {
      throw new Error("input and monitoring changes require a known unfrozen, disarmed target");
    }
  }
  return confirmedMutation(ctx.bridge, ctx.confirmations, {
    method: "set_track_routing", trackId: args.trackId,
    expectedStateVersion: args.expectedStateVersion, before: observed, changes
  }, args);
}

async function stopAllClips(ctx, args) {
  requireExpectedState(args);
  const trackList = await ctx.bridge.request("list_tracks", {});
  assertExpectedState(args, trackList);
  const before = [];
  for (const track of trackList.tracks) {
    const clips = (await ctx.bridge.request("list_clips", { trackId: track.id })).clips
      .filter(({ hasClip, isPlaying }) => hasClip && isPlaying).map(({ id }) => id);
    before.push({ trackId: track.id, clipIds: clips });
  }
  if (!before.some(({ clipIds }) => clipIds.length)) throw new Error("no clips are playing");
  return confirmedMutation(ctx.bridge, ctx.confirmations, { method: "stop_all_clips",
    expectedStateVersion: args.expectedStateVersion, before }, args);
}

async function trackMixerContext(ctx, args, trackIds, fields) {
  const before = await ctx.bridge.request("get_track_mixer_edit_context", { trackIds, fields });
  assertExpectedState({ expectedStateVersion: args.expectedStateVersion }, before);
  if (typeof before.identityToken !== "string" || !before.identityToken ||
      JSON.stringify(before.trackIds) !== JSON.stringify(trackIds) ||
      JSON.stringify(before.tracks?.map(row => row.trackId)) !== JSON.stringify(trackIds)) {
    throw new Error("native mixer context required; update the Live bridge");
  }
  if (before.readyToChange !== true) throw new Error(`mixer changes refused: ${(before.reasons ?? []).join(", ")}`);
  return before;
}

const TOOLS = new Set([
  "set_track_mixer",
  "get_parameter_automation_context",
  "re_enable_parameter_automation",
  "get_browser_preview_context",
  "set_browser_preview",
  "get_selected_parameter_context",
  "set_selected_parameter",
  "override_parameter_automation",
  "set_track_volume_db",
  "set_track_send_db",
  "set_bulk_track_mixer",
  "stop_all_clips",
  "set_track_routing",
  "set_track_midi_routing",
  "set_track_freeze_state",
  "set_group_fold_state",
  "route_tracks_to_bus",
  "route_tracks_to_return_bus",
  "set_master_mixer",
  "set_return_mixer",
  "undo",
  "redo",
]);

export function isTrackMixerTool(name) {
  return TOOLS.has(name);
}

export async function callTrackMixerTool(ctx, name, args) {
  if (name === "set_track_mixer") return setTrackMixer(ctx, args);
  if (['get_parameter_automation_context','re_enable_parameter_automation'].includes(name)) return parameterAutomation(ctx.bridge,ctx.confirmations,name,args);
  if (['get_browser_preview_context','set_browser_preview'].includes(name)) return browserPreview(ctx.bridge,ctx.confirmations,name,args);
  if (['get_selected_parameter_context','set_selected_parameter'].includes(name)) return selectedControl(ctx.bridge,ctx.confirmations,name,args);
  if (name==='override_parameter_automation') return overrideParameterAutomation(ctx.bridge,ctx.confirmations,args);
  if (name === "set_track_volume_db") return setTrackVolumeDb(ctx.bridge,ctx.confirmations,args);
  if (name === "set_track_send_db") return setTrackSendDb(ctx.bridge,ctx.confirmations,args);
  if (name === "set_bulk_track_mixer") return setBulkTrackMixer(ctx, args);
  if (name === "stop_all_clips") return stopAllClips(ctx, args);
  if (name === "set_track_routing") return setTrackRouting(ctx, args);
  if (name === "set_track_midi_routing") return setTrackMidiRouting(ctx, args);
  if (name === "set_track_freeze_state") return setTrackFreezeState(ctx, args);
  if (name === "set_group_fold_state") return setGroupFoldState(ctx, args);
  if (name === "route_tracks_to_bus") return routeTracksToBus(ctx, args);
  if (name === "route_tracks_to_return_bus") return routeTracksToReturnBus(ctx, args);
  if (name === "set_master_mixer" || name === "set_return_mixer") return setBusMixer(ctx, name, args);
  if (name === "undo" || name === "redo") return historyMutation(ctx, name, args);
  throw new Error(`unknown tool ${name}`);
}
