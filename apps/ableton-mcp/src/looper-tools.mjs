import { assertExpectedState } from "./bridge-protocol.mjs";
import { confirmedMutation, requireExpectedState } from "./tool-write-helpers.mjs";

const LOOPER_TOOLS = new Set([
  "get_looper_export_context",
  "export_looper_clip",
  "set_looper_state",
]);

async function readLooperExport(bridge, args) {
  const owner = /^(?:(?:track|return)-(?:0|[1-9][0-9]*)|master)$/;
  if (!owner.test(args.trackId ?? '') || typeof args.deviceId !== 'string' || !args.deviceId.startsWith(args.trackId + ':device-') ||
    !/^:device-(?:0|[1-9][0-9]*)(?:\/(?:chain|return-chain)-(?:0|[1-9][0-9]*)\/device-(?:0|[1-9][0-9]*))*$/.test(args.deviceId.slice(args.trackId.length)) ||
    !/^track-(?:0|[1-9][0-9]*)$/.test(args.destinationTrackId ?? '') || typeof args.destinationClipId !== 'string' ||
    !args.destinationClipId.startsWith(args.destinationTrackId + ':clip-') ||
    !/^:clip-(?:0|[1-9][0-9]*)$/.test(args.destinationClipId.slice(args.destinationTrackId.length))) {
    throw Error('canonical Looper device and ordinary destination audio slot required');
  }
  const target = Object.fromEntries(['trackId','deviceId','destinationTrackId','destinationClipId'].map(key=>[key,args[key]]));
  const before = await bridge.request('get_looper_export_context', target);
  if (!Number.isInteger(before.stateVersion) || Object.entries(target).some(([key,value])=>before[key]!==value) ||
    typeof before.identityToken !== 'string' || !before.identityToken || !Array.isArray(before.parameters) ||
    before.parameters.length > 512 || !before.destination || !before.recording || before.bufferContentAvailable !== false) {
    throw Error('updated bridge Looper export context required');
  }
  return before;
}

async function exportLooperClip(bridge, confirmations, args) {
  requireExpectedState(args);
  if (args.name !== undefined && (typeof args.name !== 'string' || !args.name.trim() || args.name.length > 128)) throw Error('name must contain 1 to 128 characters');
  const before = await readLooperExport(bridge, args); assertExpectedState(args,before);
  const target = before.destination;
  if (before.canExport !== true || !Number.isFinite(before.loopLength) || before.loopLength <= 0 || !['Stop','Play'].includes(before.state) ||
    before.sourceFrozen !== false || before.recording.arrangement !== false || before.recording.session !== false ||
    target.hasClip !== false || target.audioTrack !== true || target.frozen !== false || target.armed !== false ||
    !Number.isInteger(target.firedSlotIndex) || target.firedSlotIndex >= 0 || target.isTriggered !== false) {
    throw Error('Looper export requires a fixed nonempty buffer, Stop/Play state, no recording and an empty inactive unarmed audio destination');
  }
  const result = await confirmedMutation(bridge, confirmations, {method:'export_looper_clip',
    ...Object.fromEntries(['trackId','deviceId','destinationTrackId','destinationClipId','expectedStateVersion'].map(key=>[key,args[key]])),
    ...(args.name !== undefined ? {name:args.name} : {}), before,
    warning:'Creates a Session audio clip without launching it or clearing Looper. Buffer bytes and edits that preserve exposed controls/length cannot be compared. The audio engine must be enabled. A partial export is retained for inspection; never retry blindly.'},args);
  if (!result.dryRun && (result.observed.stateVersion !== args.expectedStateVersion + 1 ||
    ['trackId','deviceId','destinationTrackId','destinationClipId'].some(key=>result.observed[key]!==args[key]) ||
    result.observed.exportRequested !== true || typeof result.observed.clipCreatedVerified !== 'boolean' || result.observed.bufferContentVerified !== false)) {
    throw Error('Looper export receipt mismatch; inspect the destination before retrying');
  }
  return result;
}

async function setLooperState(bridge, confirmations, args) {
  requireExpectedState(args);
  const before = await bridge.request("get_looper_performance_context", {
    trackId: args.trackId, deviceId: args.deviceId
  });
  assertExpectedState(args, before);
  if (before.device?.className !== "Looper") throw new Error("device is not a native Looper");
  const state = before.controls?.State;
  if (!state?.enabled || !state.quantized || !Array.isArray(state.valueItems) ||
      !["Stop", "Record", "Play", "Overdub"].includes(args.targetState) ||
      state.valueItems.filter(label => label === args.targetState).length !== 1) {
    throw new Error("targetState must be an available native Looper state choice");
  }
  if (state.displayValue === args.targetState) throw new Error("Looper target state is already selected");
  const contentMutationRisk = ["Record", "Overdub"].includes(args.targetState)
    ? { kind: "recorded_loop_content", targetState: args.targetState,
      parameterRollbackRestoresContent: false } : null;
  const plan = { method: "set_looper_state", trackId: args.trackId, deviceId: args.deviceId,
    expectedStateVersion: args.expectedStateVersion, targetState: args.targetState, before,
    ...(contentMutationRisk ? { contentMutationRisk } : {}) };
  const result = await confirmedMutation(bridge, confirmations, plan, args);
  if (result.dryRun) return result;
  return { ...result, rollback: contentMutationRisk
    ? "No automatic rollback for recorded loop content; changing State back does not restore captured audio."
    : "Changing State back changes playback only; it does not recover recorded loop content." };
}

export function isLooperTool(name) {
  return LOOPER_TOOLS.has(name);
}

export async function callLooperTool(ctx, name, args) {
  if (name === "get_looper_export_context") return readLooperExport(ctx.bridge, args);
  if (name === "export_looper_clip") return exportLooperClip(ctx.bridge, ctx.confirmations, args);
  if (name === "set_looper_state") return setLooperState(ctx.bridge, ctx.confirmations, args);
  throw new Error(`unknown tool ${name}`);
}
