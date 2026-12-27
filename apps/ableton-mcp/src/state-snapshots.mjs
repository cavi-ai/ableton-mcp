import { hashPlan } from "./confirmation-store.mjs";
import { beginGuardedWrite, guardedWrite } from "./guarded-write.mjs";
import { assertExpectedState } from "./bridge-protocol.mjs";

const observedPlanChanged = "confirmation plan hash mismatch: observed plan changed";

const STATE_SNAPSHOT_TOOLS = new Set([
  "list_saved_snapshots",
  "capture_device_chain_snapshot",
  "save_device_chain_snapshot",
  "load_device_chain_snapshot",
  "recall_device_chain_snapshot",
  "capture_track_state_snapshot",
  "capture_group_system_snapshot",
  "save_group_system_snapshot",
  "load_group_system_snapshot",
  "plan_group_system_recall",
  "recall_group_system_snapshot",
  "save_track_state_snapshot",
  "load_track_state_snapshot",
  "recall_track_state_snapshot",
]);

function requireExpectedState(args) {
  if (!Number.isInteger(args.expectedStateVersion)) {
    throw new Error("expectedStateVersion is required for mutations");
  }
}

function confirmationArgs(plan, args) {
  return args.planHash === undefined ? { ...args, planHash: hashPlan(plan) } : args;
}

function issueGuarded(confirmations, plan, args) {
  return beginGuardedWrite(confirmations, plan, confirmationArgs(plan, args), { mismatch: observedPlanChanged });
}

function confirmedMutation(bridge, confirmations, plan, args) {
  return guardedWrite(confirmations, plan, confirmationArgs(plan, args),
    { mismatch: observedPlanChanged, execute: () => bridge.request(plan.method, plan) });
}

function hasChainControls(device) {
  return ["chains", "returnChains"].some(key => (device[key] ?? []).some(chain =>
    chain.mixer?.volume !== null && chain.mixer?.volume !== undefined ||
    chain.mixer?.pan !== null && chain.mixer?.pan !== undefined ||
    (chain.mixer?.sends?.length ?? 0) > 0 ||
    chain.mixer?.mute !== null && chain.mixer?.mute !== undefined ||
    chain.mixer?.solo !== null && chain.mixer?.solo !== undefined ||
    chain.noteRouting?.inputNote !== null && chain.noteRouting?.inputNote !== undefined ||
    chain.noteRouting?.outputNote !== null && chain.noteRouting?.outputNote !== undefined ||
    (chain.devices ?? []).some(hasChainControls)));
}

function hasDrumPadState(device) {
  return (device.drumPads?.length ?? 0) > 0 || ["chains", "returnChains"].some(key =>
    (device[key] ?? []).some(chain => (chain.devices ?? []).some(hasDrumPadState)));
}

function persistedChainDevice(device, format) {
  const record = { name: device.name, className: device.className, type: device.type,
    parameters: device.parameters.map(p => ({ originalName: p.originalName, min: p.min, max: p.max,
      quantized: p.quantized, valueItems: p.valueItems, value: p.value })) };
  if (format !== "cavi-device-chain-v1") for (const key of ["chains", "returnChains"]) {
    if (Array.isArray(device[key])) record[key] = device[key].map(chain => {
      const saved = { name: chain.name, devices: chain.devices.map(child => persistedChainDevice(child, format)) };
      if (["cavi-device-chain-v3", "cavi-device-chain-v4", "cavi-device-chain-v5", "cavi-device-chain-v6"].includes(format)) {
        saved.mixer = { volume: chain.mixer.volume?.value ?? null, pan: chain.mixer.pan?.value ?? null,
          sends: chain.mixer.sends.map(send => send.value), mute: chain.mixer.mute, solo: chain.mixer.solo };
        saved.noteRouting = { inputNote: chain.noteRouting.inputNote, outputNote: chain.noteRouting.outputNote };
      }
      return saved;
    });
  }
  if (["cavi-device-chain-v4", "cavi-device-chain-v5", "cavi-device-chain-v6"].includes(format) && Array.isArray(device.drumPads))
    record.drumPads = device.drumPads.map(pad => ({ note: pad.note, mute: pad.mute, solo: pad.solo }));
  return record;
}

function persistedChainSnapshot(devices, format, ownerMixer) {
  return { format, ...(format === "cavi-device-chain-v5" ? { ownerMixer: {
    volume: ownerMixer.volume.value, pan: ownerMixer.pan.value, mute: ownerMixer.mute, solo: ownerMixer.solo
  } } : {}), ...(format === "cavi-device-chain-v6" ? { ownerMixer: {
    volume: ownerMixer.volume.value, pan: ownerMixer.pan.value,
    cueVolume: ownerMixer.cueVolume.value, crossfader: ownerMixer.crossfader.value,
    outputChannelId: ownerMixer.outputRouting.supported ? ownerMixer.outputRouting.channel?.id ?? null : null
  } } : {}), devices: devices.map(device => persistedChainDevice(device, format)) };
}

function validateChainControls(saved, native) {
  if (!saved.mixer || !saved.noteRouting || !native.mixer || !native.noteRouting) throw new Error("device chain control layout mismatch");
  for (const key of ["volume", "pan"]) {
    const value = saved.mixer[key], bounds = native.mixer[key];
    if (bounds === null) {
      if (value !== null) throw new Error("device chain control layout mismatch");
    } else if (!Number.isFinite(value) || value < bounds.min || value > bounds.max ||
        (value !== bounds.value && !bounds.enabled)) throw new Error("device chain control outside native range");
  }
  if (!Array.isArray(saved.mixer.sends) || saved.mixer.sends.length !== native.mixer.sends.length) throw new Error("device chain send layout mismatch");
  saved.mixer.sends.forEach((value, index) => {
    const bounds = native.mixer.sends[index];
    if (!Number.isFinite(value) || value < bounds.min || value > bounds.max ||
        (value !== bounds.value && !bounds.enabled)) throw new Error("device chain send outside native range");
  });
  for (const key of ["mute", "solo"]) {
    const value = saved.mixer[key], observed = native.mixer[key];
    if (observed === null ? value !== null : typeof value !== "boolean") throw new Error("device chain control layout mismatch");
  }
  for (const key of ["inputNote", "outputNote"]) {
    const value = saved.noteRouting[key], observed = native.noteRouting[key];
    if (observed === null ? value !== null : !Number.isInteger(value) || value < 0 || value > 127)
      throw new Error("device chain note routing outside native range");
  }
}

function validateChainDevice(saved, native, format, label = "device chain") {
  if (saved.className !== native.className || saved.type !== native.type ||
      typeof saved.name !== "string" || !saved.name.trim() ||
      !Array.isArray(saved.parameters) || saved.parameters.length !== native.parameters.length) {
    throw new Error(`${label} topology mismatch`);
  }
  if (native.className === "PluginDevice" && saved.name !== native.name)
    throw new Error("plug-in device name cannot be changed by snapshot recall in Live");
  saved.parameters.forEach((parameter, index) => {
    const current = native.parameters[index];
    for (const field of ["originalName", "min", "max", "quantized", "valueItems"]) {
      if (JSON.stringify(parameter[field]) !== JSON.stringify(current[field])) throw new Error(`${label} parameter layout mismatch`);
    }
    if (!Number.isFinite(parameter.value) || parameter.value < current.min || parameter.value > current.max ||
        (current.quantized && !Number.isInteger(parameter.value))) throw new Error(`${label} parameter value outside native range`);
    if (parameter.value !== current.value && !current.enabled) throw new Error(`parameter ${current.id} is disabled`);
  });
  if (["cavi-device-chain-v4", "cavi-device-chain-v5", "cavi-device-chain-v6"].includes(format)) {
    if (native.drumPads === undefined ? saved.drumPads !== undefined :
      !Array.isArray(saved.drumPads) || saved.drumPads.length !== native.drumPads.length)
      throw new Error("drum pad topology mismatch");
    saved.drumPads?.forEach((pad, index) => {
      if (pad.note !== native.drumPads[index].note || typeof pad.mute !== "boolean" ||
          typeof pad.solo !== "boolean" || (pad.mute && pad.solo))
        throw new Error("drum pad state or topology is invalid");
    });
  }
  if (format !== "cavi-device-chain-v1") for (const key of ["chains", "returnChains"]) {
    if (native[key] === undefined && saved[key] === undefined) continue;
    if (!Array.isArray(native[key]) || !Array.isArray(saved[key]) || native[key].length !== saved[key].length) {
      throw new Error(`${label} topology mismatch`);
    }
    saved[key].forEach((chain, index) => {
      const current = native[key][index];
      if (typeof chain.name !== "string" || !chain.name.trim() || !Array.isArray(chain.devices) ||
          chain.devices.length !== current.devices.length) throw new Error(`${label} topology mismatch`);
      if (["cavi-device-chain-v3", "cavi-device-chain-v4", "cavi-device-chain-v5", "cavi-device-chain-v6"].includes(format)) validateChainControls(chain, current);
      chain.devices.forEach((child, childIndex) => validateChainDevice(child, current.devices[childIndex], format, label));
    });
  }
}

async function captureTrackStateSnapshot(bridge, args) {
  const observed = await bridge.request("get_track_state_snapshot", { trackId: args.trackId });
  if (observed.trackId !== args.trackId || observed.track?.id !== args.trackId) throw new Error("track snapshot target mismatch");
  const { track, mixer, routing } = observed;
  const nested = observed.devices.some(device => Array.isArray(device.chains));
  const controlled = observed.devices.some(hasChainControls);
  const deviceFormat = observed.devices.some(hasDrumPadState) ? "cavi-device-chain-v4"
    : controlled ? "cavi-device-chain-v3" : nested ? "cavi-device-chain-v2" : "cavi-device-chain-v1";
  return { trackId: args.trackId, stateVersion: observed.stateVersion, snapshot: {
    format: deviceFormat.replace("cavi-device-chain", "cavi-track-state"),
    track: { name: track.name, type: track.type, isGroup: Boolean(track.isGroup),
      isGrouped: Boolean(track.isGrouped), groupTrackId: track.groupTrackId ?? null },
    mixer: { volume: mixer.volume.value, pan: mixer.pan.value, mute: mixer.mute, solo: mixer.solo,
      sends: mixer.sends.map(send => ({ id: send.id, name: send.name, value: send.value })) },
    routing: { inputTypeId: routing.input.type?.id ?? null, inputChannelId: routing.input.channel?.id ?? null,
      outputTypeId: routing.output.type?.id ?? null, outputChannelId: routing.output.channel?.id ?? null,
      monitoring: routing.monitoring?.value ?? null },
    devices: persistedChainSnapshot(observed.devices, deviceFormat).devices
  }, limitation: "Captures group membership, mixer, routing, ordered devices, exposed nested rack parameters, chain mixer, Drum Rack note routing and populated pad mute/solo. Not a native track preset: excludes clips, hidden plugin state, samples, automation and mappings." };
}

async function captureGroupSystemSnapshot(bridge, args) {
  const before = await bridge.request("list_tracks", {});
  if (!Array.isArray(before.tracks)) throw new Error("invalid track hierarchy observation");
  const byId = new Map(before.tracks.map(track => [track.id, track]));
  const bus = byId.get(args.busTrackId);
  if (!bus?.isGroup) throw new Error("busTrackId must identify an existing Group Track");
  const belongsToBus = (track) => {
    const visited = new Set([track.id]);
    let parentId = track.groupTrackId;
    while (parentId) {
      if (parentId === args.busTrackId) return true;
      if (visited.has(parentId)) throw new Error("group hierarchy contains a cycle");
      visited.add(parentId);
      const parent = byId.get(parentId);
      if (!parent) throw new Error("group hierarchy contains an unknown parent");
      parentId = parent.groupTrackId;
    }
    return false;
  };
  const members = before.tracks.filter(track => track.id === args.busTrackId || belongsToBus(track));
  const tracks = [];
  for (const track of members) {
    const capture = await captureTrackStateSnapshot(bridge, { trackId: track.id });
    if (capture.stateVersion !== before.stateVersion ||
        capture.snapshot.track.isGroup !== Boolean(track.isGroup) ||
        capture.snapshot.track.groupTrackId !== (track.groupTrackId ?? null) ||
        capture.snapshot.track.name !== track.name || capture.snapshot.track.type !== track.type)
      throw new Error("group system state changed during capture");
    tracks.push({ sourceTrackId: track.id, snapshot: capture.snapshot });
  }
  const after = await bridge.request("list_tracks", {});
  if (after.stateVersion !== before.stateVersion || JSON.stringify(after.tracks) !== JSON.stringify(before.tracks))
    throw new Error("group system state changed during capture");
  for (const item of tracks) {
    const repeated = await captureTrackStateSnapshot(bridge, { trackId: item.sourceTrackId });
    if (repeated.stateVersion !== before.stateVersion ||
        JSON.stringify(repeated.snapshot) !== JSON.stringify(item.snapshot))
      throw new Error("group system state changed during capture");
  }
  return { busTrackId: args.busTrackId, stateVersion: before.stateVersion,
    snapshot: { format: "cavi-group-system-v1", tracks },
    limitation: "Read-only ordered topology and exposed track state. Not a native Group Track preset; does not create or recall tracks, devices, clips, samples, hidden plugin state, automation or mappings." };
}

async function planGroupSystemRecall(bridge, confirmations, groupSystemLibrary, args) {
  if (!groupSystemLibrary) throw new Error("group-system snapshot library is not configured");
  const { snapshot } = await groupSystemLibrary.load(args.name);
  if (!Array.isArray(snapshot.tracks) || !snapshot.tracks.length || !Array.isArray(args.mapping) ||
      args.mapping.length !== snapshot.tracks.length) throw new Error("group-system mapping must cover every saved track");
  const sourceIds = snapshot.tracks.map(item => item.sourceTrackId);
  const map = new Map(args.mapping.map(item => [item.sourceTrackId, item.targetTrackId]));
  if (new Set(sourceIds).size !== sourceIds.length || map.size !== sourceIds.length ||
      new Set(map.values()).size !== sourceIds.length || sourceIds.some(id => !map.has(id)))
    throw new Error("group-system mapping must be one-to-one and cover every saved track");
  if (map.get(sourceIds[0]) !== args.busTrackId || !snapshot.tracks[0].snapshot?.track?.isGroup)
    throw new Error("group-system root mapping is incompatible");
  const before = await bridge.request("list_tracks", {});
  if (!Array.isArray(before.tracks)) throw new Error("invalid track hierarchy observation");
  const targetById = new Map(before.tracks.map(track => [track.id, track]));
  if (!targetById.get(args.busTrackId)?.isGroup) throw new Error("target bus must be an existing Group Track");
  const mappedIds = sourceIds.map(id => map.get(id));
  const descendants = before.tracks.filter(track => {
    const visited = new Set([track.id]);
    let parentId = track.groupTrackId;
    while (parentId) {
      if (parentId === args.busTrackId) return true;
      if (visited.has(parentId)) throw new Error("group-system target topology contains a cycle");
      visited.add(parentId);
      parentId = targetById.get(parentId)?.groupTrackId;
    }
    return false;
  });
  if (descendants.length + 1 !== mappedIds.length || descendants.some(track => !mappedIds.includes(track.id)))
    throw new Error("group-system target topology has unmapped descendants");
  const actualOrder = before.tracks.filter(track => mappedIds.includes(track.id)).map(track => track.id);
  if (JSON.stringify(actualOrder) !== JSON.stringify(mappedIds)) throw new Error("group-system target topology order mismatch");
  const tracks = [];
  const nativeBefore = new Map();
  for (const item of snapshot.tracks) {
    const targetTrackId = map.get(item.sourceTrackId);
    const native = targetById.get(targetTrackId);
    const savedTrack = item.snapshot?.track;
    const targetParentId = item.sourceTrackId === sourceIds[0] ? native?.groupTrackId ?? null
      : map.get(savedTrack?.groupTrackId);
    if (!native || !savedTrack || targetParentId === undefined ||
        native.groupTrackId !== targetParentId || native.type !== savedTrack.type ||
        Boolean(native.isGroup) !== Boolean(savedTrack.isGroup))
      throw new Error("group-system target topology is incompatible");
    const target = structuredClone(item.snapshot);
    target.track.groupTrackId = targetParentId;
    if (item.sourceTrackId === sourceIds[0]) target.track.isGrouped = Boolean(native.isGrouped);
    const observed = await bridge.request("get_track_state_snapshot", { trackId: targetTrackId });
    if (observed.stateVersion !== before.stateVersion || observed.trackId !== targetTrackId ||
        observed.track?.id !== targetTrackId) throw new Error("group system state changed during recall planning");
    nativeBefore.set(targetTrackId, observed);
    try {
      const planned = await recallTrackStateSnapshot(bridge, confirmations, { trackId: targetTrackId, snapshot: target,
        expectedStateVersion: before.stateVersion, dryRun: true });
      if (JSON.stringify(planned.plan.before) !== JSON.stringify(observed))
        throw new Error("group system state changed during recall planning");
      tracks.push({ sourceTrackId: item.sourceTrackId, targetTrackId, status: "compatible",
        before: observed, target: planned.plan.target });
    } catch (error) {
      if (!/snapshot already matches; no track changes required/.test(error.message)) throw error;
      tracks.push({ sourceTrackId: item.sourceTrackId, targetTrackId, status: "unchanged",
        before: observed, target });
    }
  }
  const after = await bridge.request("list_tracks", {});
  if (after.stateVersion !== before.stateVersion || JSON.stringify(after.tracks) !== JSON.stringify(before.tracks))
    throw new Error("group system state changed during recall planning");
  for (const targetTrackId of mappedIds) {
    const repeated = await bridge.request("get_track_state_snapshot", { trackId: targetTrackId });
    if (repeated.stateVersion !== before.stateVersion ||
        JSON.stringify(repeated) !== JSON.stringify(nativeBefore.get(targetTrackId)))
      throw new Error("group system state changed during recall planning");
  }
  return { dryRun: true, stateVersion: before.stateVersion, busTrackId: args.busTrackId, tracks,
    limitation: "Read-only compatibility plan for existing tracks. Does not apply a multi-track transaction or recreate tracks/devices." };
}

async function captureDeviceChainSnapshot(bridge, args) {
  const observed = await bridge.request("get_device_chain_snapshot", { trackId: args.trackId });
  if (observed.trackId !== args.trackId || !Array.isArray(observed.devices)) throw new Error("device chain snapshot target mismatch");
  const format = observed.ownerMixer && args.trackId === "master" ? "cavi-device-chain-v6"
    : observed.ownerMixer && args.trackId.startsWith("return-") ? "cavi-device-chain-v5"
    : observed.devices.some(hasDrumPadState) ? "cavi-device-chain-v4"
    : observed.devices.some(hasChainControls) ? "cavi-device-chain-v3"
    : observed.devices.some(device => Array.isArray(device.chains)) ? "cavi-device-chain-v2" : "cavi-device-chain-v1";
  return { trackId: args.trackId, stateVersion: observed.stateVersion,
    snapshot: persistedChainSnapshot(observed.devices, format, observed.ownerMixer),
    limitation: "Exposed topology, parameters, Return or master owner mixer and master output channel, chain mixer, Drum Rack note routing and populated pad mute/solo only. Not a native rack or plug-in preset; excludes hidden state, samples, automation and mappings."
  };
}

async function recallDeviceChainSnapshot(bridge, confirmations, args) {
  requireExpectedState(args);
  if (!["cavi-device-chain-v1", "cavi-device-chain-v2", "cavi-device-chain-v3", "cavi-device-chain-v4", "cavi-device-chain-v5", "cavi-device-chain-v6"].includes(args.snapshot?.format) || !Array.isArray(args.snapshot.devices)) throw new Error("invalid device chain snapshot format");
  const before = await bridge.request("get_device_chain_snapshot", { trackId: args.trackId });
  assertExpectedState(args, before);
  if (before.trackId !== args.trackId || before.devices.length !== args.snapshot.devices.length) throw new Error("device chain topology mismatch");
  if (args.snapshot.format === "cavi-device-chain-v5") {
    if (!args.trackId.startsWith("return-") || !before.ownerMixer || !args.snapshot.ownerMixer) throw new Error("Return mixer topology mismatch");
    for (const key of ["volume", "pan"]) {
      const value = args.snapshot.ownerMixer[key], bounds = before.ownerMixer[key];
      if (!bounds || !Number.isFinite(value) || value < bounds.min || value > bounds.max ||
          (value !== bounds.value && bounds.enabled === false)) throw new Error("Return mixer outside native range");
    }
    for (const key of ["mute", "solo"]) if (typeof args.snapshot.ownerMixer[key] !== "boolean" ||
        typeof before.ownerMixer[key] !== "boolean") throw new Error("Return mixer state invalid");
  } else if (args.snapshot.format === "cavi-device-chain-v6") {
    if (args.trackId !== "master" || !before.ownerMixer || !args.snapshot.ownerMixer) throw new Error("master mixer topology mismatch");
    for (const key of ["volume", "pan", "cueVolume", "crossfader"]) {
      const value = args.snapshot.ownerMixer[key], bounds = before.ownerMixer[key];
      if (!bounds || !Number.isFinite(value) || value < bounds.min || value > bounds.max)
        throw new Error("master mixer outside native range");
    }
    const routing = before.ownerMixer.outputRouting;
    if (routing?.supported ? !routing.availableChannels.some(channel => channel.id === args.snapshot.ownerMixer.outputChannelId)
      : args.snapshot.ownerMixer.outputChannelId !== null) throw new Error("master output channel is unavailable");
  } else if (args.snapshot.format !== "cavi-device-chain-v1" && !before.devices.some(device => Array.isArray(device.chains))) throw new Error("device chain topology mismatch");
  args.snapshot.devices.forEach((saved, index) => validateChainDevice(saved, before.devices[index], args.snapshot.format));
  const target = structuredClone(args.snapshot);
  const current = persistedChainSnapshot(before.devices, args.snapshot.format, before.ownerMixer);
  if (JSON.stringify(current) === JSON.stringify(target)) throw new Error("snapshot already matches; no device chain changes required");
  const plan = { method: "set_device_chain_snapshot", trackId: args.trackId,
    expectedStateVersion: args.expectedStateVersion, before, target };
  const issued = issueGuarded(confirmations, plan, args);
  if (issued) return issued;
  const observed = await bridge.request("set_device_chain_snapshot", plan);
  return { dryRun: false, requested: plan, observed, timestamp: new Date().toISOString(),
    rollback: "One Live undo step covers Return or master mixer and output, device names, exposed parameters, chain mixer and note routing; native rollback is attempted if recall fails." };
}

async function recallTrackStateSnapshot(bridge, confirmations, args) {
  requireExpectedState(args);
  const snapshot = args.snapshot;
  if (!["cavi-track-state-v1", "cavi-track-state-v2", "cavi-track-state-v3", "cavi-track-state-v4"].includes(snapshot?.format) || !snapshot.track || !snapshot.mixer || !snapshot.routing || !Array.isArray(snapshot.devices)) {
    throw new Error("invalid track snapshot format");
  }
  const before = await bridge.request("get_track_state_snapshot", { trackId: args.trackId });
  assertExpectedState(args, before);
  if (before.trackId !== args.trackId || before.track?.id !== args.trackId) throw new Error("track snapshot target mismatch");
  if (snapshot.track.type !== before.track.type || Boolean(snapshot.track.isGroup) !== Boolean(before.track.isGroup)) {
    throw new Error("snapshot track type is incompatible");
  }
  const hasGroupContext = Object.hasOwn(snapshot.track, "isGrouped") || Object.hasOwn(snapshot.track, "groupTrackId");
  if (hasGroupContext && (typeof snapshot.track.isGrouped !== "boolean" ||
      (snapshot.track.groupTrackId !== null && typeof snapshot.track.groupTrackId !== "string") ||
      snapshot.track.isGrouped !== Boolean(before.track.isGrouped) ||
      snapshot.track.groupTrackId !== (before.track.groupTrackId ?? null))) {
    throw new Error("snapshot group membership is incompatible");
  }
  if (typeof snapshot.track.name !== "string" || !snapshot.track.name.trim()) throw new Error("snapshot track name is invalid");
  for (const key of ["volume", "pan"]) {
    const value = snapshot.mixer[key], bounds = before.mixer[key];
    if (!Number.isFinite(value) || value < bounds.min || value > bounds.max) throw new Error(`snapshot mixer ${key} is outside native range`);
  }
  for (const key of ["mute", "solo"]) if (typeof snapshot.mixer[key] !== "boolean") throw new Error(`snapshot mixer ${key} is invalid`);
  if (!Array.isArray(snapshot.mixer.sends) || snapshot.mixer.sends.length !== before.mixer.sends.length) throw new Error("snapshot send layout mismatch");
  snapshot.mixer.sends.forEach((saved, index) => {
    const native = before.mixer.sends[index];
    if (saved.id !== native.id || saved.name !== native.name) throw new Error("snapshot send layout mismatch");
    if (!Number.isFinite(saved.value) || saved.value < native.min || saved.value > native.max) throw new Error("snapshot send value outside native range");
  });
  for (const [key, choices] of [["inputTypeId", before.routing.input.availableTypes], ["outputTypeId", before.routing.output.availableTypes]]) {
    const value = snapshot.routing[key];
    const side = key === "inputTypeId" ? "input" : "output";
    if (value !== null && value !== before.routing[side].type?.id && !choices.some(({ id }) => id === value))
      throw new Error(`snapshot routing ${key} is unavailable`);
  }
  for (const [key, typeKey, side] of [["inputChannelId", "inputTypeId", "input"], ["outputChannelId", "outputTypeId", "output"]]) {
    const value = snapshot.routing[key];
    if (snapshot.routing[typeKey] === before.routing[side].type?.id && value !== null &&
        !before.routing[side].availableChannels.some(({ id }) => id === value)) throw new Error(`snapshot routing ${key} is unavailable`);
  }
  if (snapshot.routing.monitoring !== null && !before.routing.monitoring?.choices.some(({ value }) => value === snapshot.routing.monitoring)) {
    throw new Error("snapshot routing monitoring is unavailable");
  }
  if (snapshot.devices.length !== before.devices.length) throw new Error("snapshot device topology mismatch");
  const nested = snapshot.format !== "cavi-track-state-v1";
  if (nested && !before.devices.some(device => Array.isArray(device.chains))) throw new Error("snapshot device topology mismatch");
  const deviceFormat = snapshot.format.replace("cavi-track-state", "cavi-device-chain");
  snapshot.devices.forEach((saved, index) => validateChainDevice(saved, before.devices[index], deviceFormat, "snapshot device"));
  const target = structuredClone(snapshot);
  const current = (await captureTrackStateSnapshot(bridge, args)).snapshot;
  if (current.format !== snapshot.format) {
    current.format = snapshot.format;
    current.devices = persistedChainSnapshot(before.devices, deviceFormat).devices;
  }
  if (!hasGroupContext) {
    delete current.track.isGrouped;
    delete current.track.groupTrackId;
  }
  if (JSON.stringify(current) === JSON.stringify(target)) throw new Error("snapshot already matches; no track changes required");
  const plan = { method: "set_track_state_snapshot", trackId: args.trackId,
    expectedStateVersion: args.expectedStateVersion, before, target };
  const issued = issueGuarded(confirmations, plan, args);
  if (issued) return issued;
  const observed = await bridge.request("set_track_state_snapshot", plan);
  return { dryRun: false, requested: plan, observed, timestamp: new Date().toISOString(),
    rollback: "One Live undo step restores the complete pre-recall track state; native rollback is also attempted if recall fails." };
}

export function isStateSnapshotTool(name) {
  return STATE_SNAPSHOT_TOOLS.has(name);
}

export async function callStateSnapshotTool(ctx, name, args) {
  const { bridge, confirmations, snapshotLibrary, deviceChainLibrary, groupSystemLibrary, midiFeelLibrary } = ctx;
  if (name === "list_saved_snapshots") {
    const library = { track: snapshotLibrary, "device-chain": deviceChainLibrary,
      "group-system": groupSystemLibrary,
      "midi-feel": midiFeelLibrary }[args.kind];
    if (!library) throw new Error("requested snapshot library is not configured");
    return { kind: args.kind, names: await library.list() };
  }
  if (name === "capture_device_chain_snapshot") return captureDeviceChainSnapshot(bridge, args);
  if (name === "save_device_chain_snapshot") {
    if (!deviceChainLibrary) throw new Error("device-chain snapshot library is not configured");
    const capture = await captureDeviceChainSnapshot(bridge, args);
    return { ...await deviceChainLibrary.save(args.name, capture.snapshot), trackId: args.trackId,
      stateVersion: capture.stateVersion, limitation: capture.limitation };
  }
  if (name === "load_device_chain_snapshot") {
    if (!deviceChainLibrary) throw new Error("device-chain snapshot library is not configured");
    return deviceChainLibrary.load(args.name);
  }
  if (name === "recall_device_chain_snapshot") return recallDeviceChainSnapshot(bridge, confirmations, args);
  if (name === "capture_track_state_snapshot") return captureTrackStateSnapshot(bridge, args);
  if (name === "capture_group_system_snapshot") return captureGroupSystemSnapshot(bridge, args);
  if (name === "save_group_system_snapshot") {
    if (!groupSystemLibrary) throw new Error("group-system snapshot library is not configured");
    const capture = await captureGroupSystemSnapshot(bridge, args);
    return { ...await groupSystemLibrary.save(args.name, capture.snapshot),
      busTrackId: args.busTrackId, stateVersion: capture.stateVersion, limitation: capture.limitation };
  }
  if (name === "load_group_system_snapshot") {
    if (!groupSystemLibrary) throw new Error("group-system snapshot library is not configured");
    return groupSystemLibrary.load(args.name);
  }
  if (name === "plan_group_system_recall") return planGroupSystemRecall(bridge, confirmations, groupSystemLibrary, args);
  if (name === "recall_group_system_snapshot") {
    requireExpectedState(args);
    const checked = await planGroupSystemRecall(bridge, confirmations, groupSystemLibrary, args);
    assertExpectedState(args, checked);
    if (checked.tracks.every(track => track.status === "unchanged"))
      throw new Error("group-system snapshot already matches; no changes required");
    const plan = { method: "set_group_system_snapshot", expectedStateVersion: args.expectedStateVersion,
      tracks: checked.tracks.map(track => ({ trackId: track.targetTrackId,
        before: track.before, target: track.target })) };
    return confirmedMutation(bridge, confirmations, plan, args);
  }
  if (name === "save_track_state_snapshot") {
    if (!snapshotLibrary) throw new Error("track snapshot library is not configured");
    const capture = await captureTrackStateSnapshot(bridge, args);
    return { ...await snapshotLibrary.save(args.name, capture.snapshot), trackId: args.trackId,
      stateVersion: capture.stateVersion, limitation: capture.limitation };
  }
  if (name === "load_track_state_snapshot") {
    if (!snapshotLibrary) throw new Error("track snapshot library is not configured");
    return snapshotLibrary.load(args.name);
  }
  if (name === "recall_track_state_snapshot") return recallTrackStateSnapshot(bridge, confirmations, args);
  throw new Error(`unknown tool ${name}`);
}
