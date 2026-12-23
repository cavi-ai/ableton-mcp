import { confirmedMutation, consumeConfirmation, issueGuarded, observeDevice, requireExpectedState } from "./tool-write-helpers.mjs";
import { assertExpectedState } from "./bridge-protocol.mjs";

function normalizeChoice(value, field, choices) {
  const choice = typeof value === "string"
    ? choices.find((item) => item.name === value)
    : choices.find((item) => item.value === value);
  if (!choice) throw new Error(`${field} must be one of: ${choices.map(({ name }) => name).join(", ")}`);
  return choice.value;
}

async function genericMutation(ctx, name, args) {
  requireExpectedState(args);
  if (name === "launch_scene") {
    if (typeof args.sceneId !== "string" || !/^scene-(0|[1-9][0-9]*)$/.test(args.sceneId)) throw new Error("sceneId must be a canonical Session scene ID");
    if (args.forceLegato !== undefined && typeof args.forceLegato !== "boolean") throw new Error("forceLegato must be boolean");
    const before = await ctx.bridge.request("get_scene_launch_context", {sceneId:args.sceneId});
    assertExpectedState(args, before);
    return confirmedMutation(ctx.bridge, ctx.confirmations, {method:name,sceneId:args.sceneId,forceLegato:args.forceLegato??false,
      expectedStateVersion:args.expectedStateVersion,before,
      warning:"Scene launch affects the entire row: clips can replace playback, empty stop buttons can stop tracks, armed empty tracks may start recording, and scene overrides can change global tempo or meter. Live's launch preference is not exposed. Review all tracks, Group slots and recording context. The request may start global playback and select the scene; its receipt does not prove playback or recording completed."},args);
  }
  let recording = name === "launch_clip" && args.recordLengthBeats !== undefined;
  if (recording && (typeof args.recordLengthBeats !== "number" || !Number.isFinite(args.recordLengthBeats) || args.recordLengthBeats <= 0)) {
    throw new Error("recordLengthBeats must be a positive finite number");
  }
  const clipOverride = name === "launch_clip" && args.launchQuantization !== undefined;
  let slots;
  if (name === "launch_clip" && !recording) {
    slots = await ctx.bridge.request("list_clips", { trackId: args.trackId });
    assertExpectedState({ expectedStateVersion: args.expectedStateVersion, trackId: args.trackId }, slots);
    if (slots.groupLaunchRecordingRisk) throw new Error("Group slot launch requires all tracks unarmed; record into an individual Session slot");
    const slot = slots.clips.find((item) => item.id === args.clipId);
    if (!slot) throw new Error("unknown clip slot");
    recording = !slot.hasClip && slots.armed;
  }
  const sourceArgs = { trackId: args.trackId, clipId: args.clipId };
  if (args.recordLengthBeats !== undefined) sourceArgs.recordLengthBeats = args.recordLengthBeats;
  const current = recording
    ? await ctx.bridge.request("get_session_recording_source", sourceArgs)
    : clipOverride
    ? await ctx.bridge.request("get_clip_timing", { trackId: args.trackId, clipId: args.clipId })
    : slots ?? await ctx.bridge.request("get_live_state", {});
  assertExpectedState(recording || clipOverride ? args : { expectedStateVersion: args.expectedStateVersion }, current);
  if (recording) {
    if (!current.identityToken) throw new Error("updated bridge Session recording context required");
    const slot = current.slot?.id === args.clipId ? current.slot : null;
    if (!slot) throw new Error("unknown clip slot");
    if (slot.hasClip) throw new Error("fixed-length recording requires an empty clip slot");
    if (!current.canBeArmed || !current.armed) throw new Error("fixed-length recording requires an armed track");
    if (current.isFrozen) throw new Error("fixed-length recording is unavailable on a frozen track");
  }
  if (!recording && clipOverride && current.clipId !== args.clipId) throw new Error("clipId mismatch");
  const plan = { method: name, ...args };
  if (recording) {
    plan.beforeRecording = current;
    plan.warning = "Records the observed input into the empty armed Session slot and may start global playback or replace this track's playing clip. Count-in and launch quantization can delay the start. Arms remain unchanged; the immediate receipt does not prove a complete take.";
    if (args.recordLengthBeats === undefined) plan.warning += " This recording is open-ended; explicitly stop this clip to finish the take.";
  }
  if (clipOverride) {
    plan.launchQuantization = normalizeChoice(args.launchQuantization, "launchQuantization",
      recording ? current.launchQuantizationChoices : current.launchQuantization.choices);
  }
  delete plan.dryRun;
  delete plan.confirmationToken;
  delete plan.planHash;
  const issued = issueGuarded(ctx.confirmations, plan, args);
  if (issued) return issued;
  const observed = await ctx.bridge.request(name, plan);
  return { dryRun: false, requested: plan, observed, timestamp: new Date().toISOString() };
}

const TOOLS = new Set([
  "panic",
  "transport_play",
  "transport_stop",
  "set_tempo",
  "launch_scene",
  "launch_clip",
  "stop_clip",
]);

export function isGenericMutationTool(name) {
  return TOOLS.has(name);
}

export async function callGenericMutationTool(ctx, name, args) {
  if ([
    "panic",
    "transport_play", "transport_stop", "set_tempo",
    "launch_scene", "launch_clip", "stop_clip"
  ].includes(name)) {
    return genericMutation(ctx, name, args);
  }
  throw new Error(`unknown tool ${name}`);
}
