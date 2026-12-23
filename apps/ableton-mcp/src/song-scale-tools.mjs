import { songGridReference } from "./song-grid-reference-read.mjs";
import { buildSongGridReference, planGridEnvelopePattern } from "./song-grid-reference.mjs";
import { inspectGroovePostconditions } from "./groove-workflow.mjs";
import { enrichSongScaleContext, getLiveScaleReference, listLiveScaleReferences } from "./live-scale-reference.mjs";
import { matchDrumPatternEditReadback, planDrumPattern, planDrumPatternEdit as buildDrumPatternEdit } from "./drum-pattern.mjs";
import { matchDrumVariationReadback, planDrumVariation as buildDrumVariation } from "./drum-variation.mjs";

async function planDrumPatternEdit(ctx, args) {
  const beforeReference = await songGridReference(ctx.bridge);
  const clipTiming = await ctx.bridge.request("get_clip_timing", {
    trackId: args.trackId, clipId: args.clipId
  });
  const before = await ctx.bridge.request("get_midi_clip_notes_extended", {
    trackId: args.trackId, clipId: args.clipId
  });
  if (clipTiming.stateVersion !== beforeReference.stateVersion || before.stateVersion !== beforeReference.stateVersion ||
      clipTiming.trackId !== args.trackId || clipTiming.clipId !== args.clipId || before.trackId !== args.trackId ||
      before.clipId !== args.clipId) throw new Error("drum edit target changed during inspection; retry");
  const clipReference = { ...buildSongGridReference(clipTiming.timeSignature, beforeReference.tempoBpm),
    stateVersion: beforeReference.stateVersion };
  const edit = buildDrumPatternEdit(clipReference, before, args);
  const afterReference = await songGridReference(ctx.bridge);
  const afterClipTiming = await ctx.bridge.request("get_clip_timing", {
    trackId: args.trackId, clipId: args.clipId
  });
  if (JSON.stringify(beforeReference) !== JSON.stringify(afterReference))
    throw new Error("song grid context changed during drum edit planning; retry");
  if (JSON.stringify(clipTiming) !== JSON.stringify(afterClipTiming))
    throw new Error("clip timing changed during drum edit planning; retry");
  return { stateVersion: before.stateVersion, gridReference: beforeReference, clipTiming, before, edit };
}

async function planDrumVariation(ctx, args) {
  const gridReference = await songGridReference(ctx.bridge);
  const clipTiming = await ctx.bridge.request("get_clip_timing", {
    trackId: args.trackId, clipId: args.clipId
  });
  const before = await ctx.bridge.request("get_midi_clip_notes_extended", {
    trackId: args.trackId, clipId: args.clipId
  });
  if (clipTiming.stateVersion !== gridReference.stateVersion || before.stateVersion !== gridReference.stateVersion ||
      clipTiming.trackId !== args.trackId || clipTiming.clipId !== args.clipId ||
      before.trackId !== args.trackId || before.clipId !== args.clipId)
    throw new Error("drum variation target changed during inspection; retry");
  const clipReference = { ...buildSongGridReference(clipTiming.timeSignature, gridReference.tempoBpm),
    stateVersion: gridReference.stateVersion };
  const variation = buildDrumVariation(clipReference, before, args);
  const afterGrid = await songGridReference(ctx.bridge);
  const afterTiming = await ctx.bridge.request("get_clip_timing", {
    trackId: args.trackId, clipId: args.clipId
  });
  if (JSON.stringify(gridReference) !== JSON.stringify(afterGrid) ||
      JSON.stringify(clipTiming) !== JSON.stringify(afterTiming))
    throw new Error("drum variation context changed during planning; retry");
  return { stateVersion: before.stateVersion, gridReference, clipTiming, before, variation };
}

const TOOLS = new Set([
  "get_song_musical_context",
  "get_live_scale_reference",
  "list_live_scales",
  "get_song_grid_reference",
  "plan_grid_envelope_pattern",
  "plan_drum_pattern",
  "plan_drum_pattern_edit",
  "plan_drum_variation",
  "inspect_clip_groove_postconditions",
]);

export function isSongScaleTool(name) {
  return TOOLS.has(name);
}

export async function callSongScaleTool(ctx, name, args) {
  if (name === "get_song_musical_context") {
    return enrichSongScaleContext(await ctx.bridge.request("get_song_musical_context", {}));
  }
  if (name === "get_live_scale_reference") {
    return { scale: getLiveScaleReference(args.scaleName, args.rootNote) };
  }
  if (name === "list_live_scales") return { scales: listLiveScaleReferences() }
  if (name === "get_song_grid_reference") return songGridReference(ctx.bridge);
  if (name === "plan_grid_envelope_pattern") {
    const reference = await songGridReference(ctx.bridge);
    return planGridEnvelopePattern(reference, args);
  }
  if (name === "plan_drum_pattern") {
    const reference = await songGridReference(ctx.bridge);
    return { stateVersion: reference.stateVersion, gridReference: reference,
      plan: planDrumPattern(reference, args) };
  }
  if (name === "plan_drum_pattern_edit") return planDrumPatternEdit(ctx, args);
  if (name === "plan_drum_variation") return planDrumVariation(ctx, args);
  if (name === "inspect_clip_groove_postconditions") {
    if (args.before?.trackId !== args.trackId || args.before?.clipId !== args.clipId) throw new Error("before snapshot does not match target");
    const observed = await ctx.bridge.request("get_clip_groove_context", { trackId: args.trackId, clipId: args.clipId });
    return { ...inspectGroovePostconditions(args.operation, args.before, observed), observed };
  }
  throw new Error(`unknown tool ${name}`);
}
