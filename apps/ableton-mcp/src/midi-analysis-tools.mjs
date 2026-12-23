import { songGridReference } from "./song-grid-reference-read.mjs";
import { analyzeMidiNotesAgainstScale, planMidiScaleCorrections } from "./midi-scale-analysis.mjs";
import { analyzeMidiChordEvents } from "./midi-chord-analysis.mjs";
import { planScaleChordProgression } from "./scale-chord-progression.mjs";
import { planScaleBassline } from "./scale-bassline.mjs";
import { planScaleMelody } from "./scale-melody.mjs";
import { MIDI_TRANSFORMS, planMidiTransform } from "./midi-transform-planner.mjs";

const TOOLS = new Set([
  "analyze_midi_clip_scale",
  "analyze_midi_clip_chords",
  "plan_scale_chord_progression",
  "plan_scale_bassline",
  "plan_scale_melody",
  "plan_midi_humanization",
  "plan_midi_velocity_curve",
  "plan_midi_gate_pattern",
  "plan_midi_probability_pattern",
  "plan_midi_ratchet_pattern",
  "plan_midi_strum_pattern",
  "plan_midi_chord_inversion",
  "plan_midi_drop_voicing",
  "plan_midi_chord_voice_leading",
  "plan_midi_chord_doubling",
  "plan_midi_chord_arpeggiation",
  "plan_midi_transposition",
  "plan_midi_diatonic_transposition",
  "plan_midi_diatonic_harmony",
  "plan_midi_scale_chord_remapping",
  "plan_midi_diatonic_chord_quality",
]);

export function isMidiAnalysisTool(name) {
  return TOOLS.has(name);
}

export async function callMidiAnalysisTool(ctx, name, args) {
  if (name === "analyze_midi_clip_scale") {
    const before = await ctx.bridge.request("get_song_musical_context", {});
    const clip = await ctx.bridge.request("get_midi_clip_notes_extended", args);
    const after = await ctx.bridge.request("get_song_musical_context", {});
    if (before.stateVersion !== clip.stateVersion || clip.stateVersion !== after.stateVersion ||
        JSON.stringify(before) !== JSON.stringify(after) || clip.trackId !== args.trackId || clip.clipId !== args.clipId)
      throw new Error("song or clip changed during scale analysis; retry");
    return { stateVersion: clip.stateVersion, trackId: clip.trackId, clipId: clip.clipId,
      lengthBeats: clip.lengthBeats, analysis: analyzeMidiNotesAgainstScale(clip.notes, before.key) };
  }
  if (name === "analyze_midi_clip_chords") {
    const before = await ctx.bridge.request("get_song_musical_context", {});
    const clip = await ctx.bridge.request("get_midi_clip_notes_extended", args);
    const after = await ctx.bridge.request("get_song_musical_context", {});
    if (before.stateVersion !== clip.stateVersion || clip.stateVersion !== after.stateVersion ||
        JSON.stringify(before) !== JSON.stringify(after) || clip.trackId !== args.trackId || clip.clipId !== args.clipId)
      throw new Error("song or clip changed during chord analysis; retry");
    return { stateVersion: clip.stateVersion, trackId: clip.trackId, clipId: clip.clipId,
      lengthBeats: clip.lengthBeats, analysis: analyzeMidiChordEvents(clip.notes, before.key) };
  }
  if (name === "plan_scale_chord_progression") {
    const before = await ctx.bridge.request("get_song_musical_context", {});
    const plan = planScaleChordProgression(before.key, args);
    const after = await ctx.bridge.request("get_song_musical_context", {});
    if (JSON.stringify(before) !== JSON.stringify(after))
      throw new Error("musical context changed during chord progression planning; retry");
    return { stateVersion: before.stateVersion, musicalContext: before, plan };
  }
  if (name === "plan_scale_bassline") {
    const before = await ctx.bridge.request("get_song_musical_context", {});
    const plan = planScaleBassline(before.key, args);
    const after = await ctx.bridge.request("get_song_musical_context", {});
    if (JSON.stringify(before) !== JSON.stringify(after))
      throw new Error("musical context changed during bassline planning; retry");
    return { stateVersion: before.stateVersion, musicalContext: before, plan };
  }
  if (name === "plan_scale_melody") {
    const beforeContext = await ctx.bridge.request("get_song_musical_context", {});
    const beforeGrid = await songGridReference(ctx.bridge);
    if (beforeContext.stateVersion !== beforeGrid.stateVersion)
      throw new Error("musical and grid context changed during melody planning; retry");
    const plan = planScaleMelody(beforeContext.key, beforeGrid, args);
    const afterContext = await ctx.bridge.request("get_song_musical_context", {});
    const afterGrid = await songGridReference(ctx.bridge);
    if (JSON.stringify(beforeContext) !== JSON.stringify(afterContext) ||
        JSON.stringify(beforeGrid) !== JSON.stringify(afterGrid))
      throw new Error("musical or grid context changed during melody planning; retry");
    return { stateVersion: beforeContext.stateVersion, musicalContext: beforeContext,
      gridReference: beforeGrid, plan };
  }
  if (name === "plan_midi_humanization") return planMidiTransform(ctx, MIDI_TRANSFORMS.humanization, args);
  if (name === "plan_midi_velocity_curve") return planMidiTransform(ctx, MIDI_TRANSFORMS.velocityCurve, args);
  if (name === "plan_midi_gate_pattern") return planMidiTransform(ctx, MIDI_TRANSFORMS.gatePattern, args);
  if (name === "plan_midi_probability_pattern") return planMidiTransform(ctx, MIDI_TRANSFORMS.probabilityPattern, args);
  if (name === "plan_midi_ratchet_pattern") return planMidiTransform(ctx, MIDI_TRANSFORMS.ratchetPattern, args);
  if (name === "plan_midi_strum_pattern") return planMidiTransform(ctx, MIDI_TRANSFORMS.strumPattern, args);
  if (name === "plan_midi_chord_inversion") return planMidiTransform(ctx, MIDI_TRANSFORMS.chordInversion, args);
  if (name === "plan_midi_drop_voicing") return planMidiTransform(ctx, MIDI_TRANSFORMS.dropVoicing, args);
  if (name === "plan_midi_chord_voice_leading") return planMidiTransform(ctx, MIDI_TRANSFORMS.chordVoiceLeading, args);
  if (name === "plan_midi_chord_doubling") return planMidiTransform(ctx, MIDI_TRANSFORMS.chordDoubling, args);
  if (name === "plan_midi_chord_arpeggiation") return planMidiTransform(ctx, MIDI_TRANSFORMS.chordArpeggiation, args);
  if (name === "plan_midi_transposition") return planMidiTransform(ctx, MIDI_TRANSFORMS.transposition, args);
  if (name === "plan_midi_diatonic_transposition") return planMidiTransform(ctx, MIDI_TRANSFORMS.diatonicTransposition, args);
  if (name === "plan_midi_diatonic_harmony") return planMidiTransform(ctx, MIDI_TRANSFORMS.diatonicHarmony, args);
  if (name === "plan_midi_scale_chord_remapping") return planMidiTransform(ctx, MIDI_TRANSFORMS.scaleChordRemapping, args);
  if (name === "plan_midi_diatonic_chord_quality") return planMidiTransform(ctx, MIDI_TRANSFORMS.diatonicChordQuality, args);
  throw new Error(`unknown tool ${name}`);
}
