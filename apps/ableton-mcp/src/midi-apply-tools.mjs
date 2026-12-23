import { confirmedMutation, consumeConfirmation, issueGuarded, observeDevice, requireExpectedState } from "./tool-write-helpers.mjs";
import { songGridReference } from "./song-grid-reference-read.mjs";
import { matchMidiHumanizationReadback, planMidiHumanization } from "./midi-humanization.mjs";
import { matchMidiVelocityCurveReadback, planMidiVelocityCurve } from "./midi-velocity-curve.mjs";
import { matchMidiGatePatternReadback, planMidiGatePattern } from "./midi-gate-pattern.mjs";
import { matchMidiProbabilityPatternReadback, planMidiProbabilityPattern } from "./midi-probability-pattern.mjs";
import { matchMidiRatchetReadback, planMidiRatchetPattern } from "./midi-ratchet-pattern.mjs";
import { matchMidiStrumReadback, planMidiStrumPattern } from "./midi-strum-pattern.mjs";
import { matchMidiChordInversionReadback, planMidiChordInversion } from "./midi-chord-inversion.mjs";
import { matchMidiDropVoicingReadback, planMidiDropVoicing } from "./midi-drop-voicing.mjs";
import { matchMidiChordVoiceLeadingReadback, planMidiChordVoiceLeading } from "./midi-chord-voice-leading.mjs";
import { matchMidiChordDoublingReadback, planMidiChordDoubling } from "./midi-chord-doubling.mjs";
import { matchMidiChordArpeggiationReadback, planMidiChordArpeggiation } from "./midi-chord-arpeggiation.mjs";
import { matchMidiTranspositionReadback, planMidiTransposition } from "./midi-transposition.mjs";
import { matchMidiDiatonicTranspositionReadback, planMidiDiatonicTransposition } from "./midi-diatonic-transposition.mjs";
import { matchMidiDiatonicHarmonyReadback, planMidiDiatonicHarmony } from "./midi-diatonic-harmony.mjs";
import { matchMidiScaleChordRemappingReadback, planMidiScaleChordRemapping } from "./midi-scale-chord-remapping.mjs";
import { matchMidiDiatonicChordQualityReadback, planMidiDiatonicChordQuality } from "./midi-diatonic-chord-quality.mjs";

const changeEdits = plan => ({ changes: plan.changes, newNotes: [] });
const additionEdits = plan => ({ removeNoteIds: [], newNotes: plan.newNotes });
const changeReadback = match => (beforeNotes, plan, observed) => match(beforeNotes, plan.changes, observed.notes);
const planReadback = match => (beforeNotes, plan, observed) => match(beforeNotes, plan, observed.notes);
const replacementReadback = match => (beforeNotes, plan, observed) => match(plan, observed, observed.notes);

const MIDI_TRANSFORMS = {
  humanization: { operation: "apply_midi_humanization", method: "transform_midi_notes", planKey: "humanization",
    planning: "MIDI humanization", label: "MIDI humanization", verification: "matchesRequestedChanges",
    plan: (before, args) => planMidiHumanization(before, args), edits: changeEdits,
    matches: changeReadback(matchMidiHumanizationReadback) },
  velocityCurve: { operation: "apply_midi_velocity_curve", method: "transform_midi_notes", planKey: "velocityCurve",
    planning: "MIDI velocity", label: "MIDI velocity curve", verification: "matchesRequestedChanges",
    plan: (before, args) => planMidiVelocityCurve(before, args), edits: changeEdits,
    matches: changeReadback(matchMidiVelocityCurveReadback) },
  gatePattern: { operation: "apply_midi_gate_pattern", method: "transform_midi_notes", planKey: "gatePattern",
    planning: "MIDI gate", label: "MIDI gate pattern", verification: "matchesRequestedChanges",
    plan: (before, args) => planMidiGatePattern(before, args), edits: changeEdits,
    matches: changeReadback(matchMidiGatePatternReadback) },
  probabilityPattern: { operation: "apply_midi_probability_pattern", method: "transform_midi_notes",
    planKey: "probabilityPattern", planning: "MIDI probability", label: "MIDI probability pattern",
    verification: "matchesRequestedChanges", plan: (before, args) => planMidiProbabilityPattern(before, args),
    edits: changeEdits, matches: changeReadback(matchMidiProbabilityPatternReadback) },
  ratchetPattern: { operation: "apply_midi_ratchet_pattern", method: "replace_midi_notes", planKey: "ratchet",
    planning: "MIDI ratchet", label: "MIDI ratchet", verification: "matchesExpectedNotes",
    plan: (before, args) => planMidiRatchetPattern(before, args),
    edits: plan => ({ removeNoteIds: plan.removeNoteIds, newNotes: plan.newNotes }),
    matches: replacementReadback(matchMidiRatchetReadback) },
  strumPattern: { operation: "apply_midi_strum_pattern", method: "transform_midi_notes", planKey: "strumPattern",
    planning: "MIDI strum", label: "MIDI strum pattern", verification: "matchesExpectedNotes",
    plan: (before, args) => planMidiStrumPattern(before, args), edits: changeEdits,
    matches: changeReadback(matchMidiStrumReadback) },
  chordInversion: { operation: "apply_midi_chord_inversion", method: "transform_midi_notes", planKey: "chordInversion",
    planning: "MIDI chord inversion", label: "MIDI chord inversion", verification: "matchesExpectedNotes",
    plan: (before, args) => planMidiChordInversion(before, args), edits: changeEdits,
    matches: changeReadback(matchMidiChordInversionReadback) },
  dropVoicing: { operation: "apply_midi_drop_voicing", method: "transform_midi_notes", planKey: "dropVoicing",
    planning: "MIDI drop voicing", label: "MIDI drop voicing", verification: "matchesExpectedNotes",
    plan: (before, args) => planMidiDropVoicing(before, args), edits: changeEdits,
    matches: changeReadback(matchMidiDropVoicingReadback) },
  chordVoiceLeading: { operation: "apply_midi_chord_voice_leading", method: "transform_midi_notes",
    planKey: "chordVoiceLeading", planning: "MIDI chord voice-leading", label: "MIDI chord voice-leading",
    verification: "matchesExpectedNotes", plan: (before, args) => planMidiChordVoiceLeading(before, args),
    edits: changeEdits, matches: changeReadback(matchMidiChordVoiceLeadingReadback) },
  chordDoubling: { operation: "apply_midi_chord_doubling", method: "replace_midi_notes", planKey: "chordDoubling",
    planning: "MIDI chord-doubling", label: "MIDI chord-doubling", verification: "matchesExpectedNotes",
    plan: (before, args) => planMidiChordDoubling(before, args), edits: additionEdits,
    matches: replacementReadback(matchMidiChordDoublingReadback) },
  chordArpeggiation: { operation: "apply_midi_chord_arpeggiation", method: "transform_midi_notes",
    planKey: "chordArpeggiation", planning: "MIDI chord-arpeggiation", label: "MIDI chord-arpeggiation",
    verification: "matchesExpectedNotes", plan: (before, args) => planMidiChordArpeggiation(before, args),
    edits: plan => ({ changes: plan.changes, newNotes: plan.newNotes }),
    matches: (beforeNotes, plan, observed) => matchMidiChordArpeggiationReadback(beforeNotes, plan, observed, observed.notes) },
  transposition: { operation: "apply_midi_transposition", method: "transform_midi_notes", planKey: "midiTransposition",
    planning: "MIDI transposition", label: "MIDI-transposition", verification: "matchesExpectedNotes",
    noAdditions: true, plan: (before, args) => planMidiTransposition(before, args), edits: changeEdits,
    matches: planReadback(matchMidiTranspositionReadback) },
  diatonicTransposition: { operation: "apply_midi_diatonic_transposition", method: "transform_midi_notes",
    planKey: "midiDiatonicTransposition", planning: "diatonic transposition", label: "MIDI diatonic-transposition",
    verification: "matchesExpectedNotes", musical: true, noAdditions: true,
    plan: (before, args, key) => planMidiDiatonicTransposition(before, key, args), edits: changeEdits,
    matches: planReadback(matchMidiDiatonicTranspositionReadback) },
  diatonicHarmony: { operation: "apply_midi_diatonic_harmony", method: "replace_midi_notes",
    planKey: "midiDiatonicHarmony", planning: "diatonic harmony", label: "MIDI diatonic-harmony",
    verification: "matchesExpectedNotes", musical: true,
    plan: (before, args, key) => planMidiDiatonicHarmony(before, key, args), edits: additionEdits,
    matches: replacementReadback(matchMidiDiatonicHarmonyReadback) },
  scaleChordRemapping: { operation: "apply_midi_scale_chord_remapping", method: "transform_midi_notes",
    planKey: "midiScaleChordRemapping", planning: "chord remapping", label: "MIDI scale-chord-remapping",
    verification: "matchesExpectedNotes", musical: true, noAdditions: true,
    plan: (before, args, key) => planMidiScaleChordRemapping(before, key, args), edits: changeEdits,
    matches: planReadback(matchMidiScaleChordRemappingReadback) },
  diatonicChordQuality: { operation: "apply_midi_diatonic_chord_quality", method: "replace_midi_notes",
    planKey: "midiDiatonicChordQuality", planning: "chord-quality", label: "MIDI diatonic-chord-quality",
    verification: "matchesExpectedNotes", musical: true,
    plan: (before, args, key) => planMidiDiatonicChordQuality(before, key, args),
    edits: plan => ({ changes: plan.changes, removeNoteIds: plan.removeNoteIds, newNotes: plan.newNotes }),
    matches: replacementReadback(matchMidiDiatonicChordQualityReadback) },
};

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

async function planMidiTransform(ctx, spec, args) {
  const target = { trackId: args.trackId, clipId: args.clipId };
  const musicalContext = spec.musical ? await ctx.bridge.request("get_song_musical_context", {}) : undefined;
  const before = await ctx.bridge.request("get_midi_clip_notes_extended", target);
  const clipTiming = await ctx.bridge.request("get_clip_timing", target);
  const gridReference = await songGridReference(ctx.bridge);
  const after = await ctx.bridge.request("get_midi_clip_notes_extended", target);
  const finalContext = spec.musical ? await ctx.bridge.request("get_song_musical_context", {}) : undefined;
  if (before.stateVersion !== clipTiming.stateVersion || before.stateVersion !== gridReference.stateVersion ||
      JSON.stringify(before) !== JSON.stringify(after) || before.trackId !== args.trackId ||
      before.clipId !== args.clipId || clipTiming.trackId !== args.trackId || clipTiming.clipId !== args.clipId ||
      (spec.musical && (musicalContext.stateVersion !== before.stateVersion ||
        JSON.stringify(musicalContext) !== JSON.stringify(finalContext))))
    throw new Error(`clip, ${spec.musical ? "scale, " : ""}timing, or song context changed during ${spec.planning} planning; retry`);
  const context = spec.musical ? { before, musicalContext, clipTiming, gridReference } : { before, clipTiming, gridReference };
  return { stateVersion: before.stateVersion, trackId: before.trackId, clipId: before.clipId,
    context, plan: spec.plan(before, args, musicalContext?.key) };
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
