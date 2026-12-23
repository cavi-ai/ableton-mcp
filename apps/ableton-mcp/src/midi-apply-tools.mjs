import { issueGuarded, requireExpectedState } from "./tool-write-helpers.mjs";
import { MIDI_TRANSFORMS, planMidiTransform } from "./midi-transform-planner.mjs";

async function applyMidiTransform(ctx, spec, args) {
  requireExpectedState(args);
  const planned = await planMidiTransform(ctx, spec, args);
  if (planned.stateVersion !== args.expectedStateVersion)
    throw new Error(`state version mismatch: expected ${args.expectedStateVersion}, observed ${planned.stateVersion}`);
  const plan = { method: spec.method, operation: spec.operation,
    trackId: args.trackId, clipId: args.clipId, expectedStateVersion: args.expectedStateVersion,
    ...planned.context, [spec.planKey]: planned.plan, ...spec.edits(planned.plan) };
  const issued = issueGuarded(ctx.confirmations, plan, args);
  if (issued) return issued;
  const observed = await ctx.bridge.request(spec.method, plan);
  if (!Number.isInteger(observed.stateVersion) || observed.stateVersion <= args.expectedStateVersion ||
      observed.trackId !== args.trackId || observed.clipId !== args.clipId ||
      (spec.noAdditions && observed.addedNoteIds?.length !== 0) ||
      !spec.matches(planned.context.before.notes, planned.plan, observed))
    throw new Error(`${spec.label} native readback mismatch`);
  return { dryRun: false, requested: plan, observed,
    verification: { [spec.verification]: true }, timestamp: new Date().toISOString() };
}

const TOOLS = new Set([
  "humanize_midi_notes",
  "apply_midi_velocity_curve",
  "apply_midi_gate_pattern",
  "apply_midi_probability_pattern",
  "apply_midi_ratchet_pattern",
  "apply_midi_strum_pattern",
  "apply_midi_chord_inversion",
  "apply_midi_drop_voicing",
  "apply_midi_chord_voice_leading",
  "apply_midi_chord_doubling",
  "apply_midi_chord_arpeggiation",
  "apply_midi_transposition",
  "apply_midi_diatonic_transposition",
  "apply_midi_diatonic_harmony",
  "apply_midi_scale_chord_remapping",
  "apply_midi_diatonic_chord_quality",
]);

export function isMidiApplyTool(name) {
  return TOOLS.has(name);
}

export async function callMidiApplyTool(ctx, name, args) {
  if (name === "humanize_midi_notes") return applyMidiTransform(ctx, MIDI_TRANSFORMS.humanization, args);
  if (name === "apply_midi_velocity_curve") return applyMidiTransform(ctx, MIDI_TRANSFORMS.velocityCurve, args);
  if (name === "apply_midi_gate_pattern") return applyMidiTransform(ctx, MIDI_TRANSFORMS.gatePattern, args);
  if (name === "apply_midi_probability_pattern") return applyMidiTransform(ctx, MIDI_TRANSFORMS.probabilityPattern, args);
  if (name === "apply_midi_ratchet_pattern") return applyMidiTransform(ctx, MIDI_TRANSFORMS.ratchetPattern, args);
  if (name === "apply_midi_strum_pattern") return applyMidiTransform(ctx, MIDI_TRANSFORMS.strumPattern, args);
  if (name === "apply_midi_chord_inversion") return applyMidiTransform(ctx, MIDI_TRANSFORMS.chordInversion, args);
  if (name === "apply_midi_drop_voicing") return applyMidiTransform(ctx, MIDI_TRANSFORMS.dropVoicing, args);
  if (name === "apply_midi_chord_voice_leading") return applyMidiTransform(ctx, MIDI_TRANSFORMS.chordVoiceLeading, args);
  if (name === "apply_midi_chord_doubling") return applyMidiTransform(ctx, MIDI_TRANSFORMS.chordDoubling, args);
  if (name === "apply_midi_chord_arpeggiation") return applyMidiTransform(ctx, MIDI_TRANSFORMS.chordArpeggiation, args);
  if (name === "apply_midi_transposition") return applyMidiTransform(ctx, MIDI_TRANSFORMS.transposition, args);
  if (name === "apply_midi_diatonic_transposition") return applyMidiTransform(ctx, MIDI_TRANSFORMS.diatonicTransposition, args);
  if (name === "apply_midi_diatonic_harmony") return applyMidiTransform(ctx, MIDI_TRANSFORMS.diatonicHarmony, args);
  if (name === "apply_midi_scale_chord_remapping") return applyMidiTransform(ctx, MIDI_TRANSFORMS.scaleChordRemapping, args);
  if (name === "apply_midi_diatonic_chord_quality") return applyMidiTransform(ctx, MIDI_TRANSFORMS.diatonicChordQuality, args);
  throw new Error(`unknown tool ${name}`);
}
