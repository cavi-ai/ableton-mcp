import { analyzeMidiFeel, planMidiFeelTransfer, midiFeelClipEndBeats } from "./midi-feel-analysis.mjs";
import { issueGuarded, requireExpectedState } from "./tool-write-helpers.mjs";

const MIDI_FEEL_TOOLS = new Set([
  "analyze_midi_feel",
  "save_midi_feel_template",
  "load_midi_feel_template",
  "apply_midi_feel_template",
]);

const midiNotePropertyRanges = {
  pitch: [0, 127, true], start: [0, Infinity, false], duration: [Number.MIN_VALUE, Infinity, false],
  velocity: [1, 127, true], velocityDeviation: [-127, 127, true],
  releaseVelocity: [0, 127, true], probability: [0, 1, false]
};

function normalizeMidiNoteChange(change, index, current, clipLengthBeats) {
  const allowed = new Set(["noteId", "pitch", "start", "duration", "velocity", "velocityDeviation", "releaseVelocity", "probability", "mute"]);
  const unsupported = Object.keys(change).filter((key) => !allowed.has(key));
  if (unsupported.length) throw new Error(`unsupported per-note properties: ${unsupported.join(", ")}`);
  const normalized = { noteId: change.noteId, previous: current };
  if (!Number.isInteger(change.noteId)) throw new Error(`changes[${index}].noteId must be an integer`);
  for (const [key, [min, max, integer]] of Object.entries(midiNotePropertyRanges)) {
    if (change[key] === undefined) continue;
    const value = Number(change[key]);
    if (!Number.isFinite(value) || (integer && !Number.isInteger(value)) || value < min || value > max) {
      throw new Error(`changes[${index}].${key} is outside its supported range`);
    }
    normalized[key] = value;
  }
  if (change.mute !== undefined) {
    if (typeof change.mute !== "boolean") throw new Error(`changes[${index}].mute must be boolean`);
    normalized.mute = change.mute;
  }
  const start = normalized.start ?? current.start;
  const duration = normalized.duration ?? current.duration;
  if (start + duration > clipLengthBeats) throw new Error(`changes[${index}] extends beyond the clip`);
  if (Object.keys(normalized).length === 2) throw new Error(`changes[${index}] has no properties to update`);
  return normalized;
}

async function analyzeMidiFeelTool(bridge, args) {
  const target = { trackId: args.trackId, clipId: args.clipId };
  const before = await bridge.request("get_midi_clip_notes_extended", target);
  const timing = await bridge.request("get_clip_timing", target);
  const after = await bridge.request("get_midi_clip_notes_extended", target);
  if (before.stateVersion !== timing.stateVersion || JSON.stringify(before) !== JSON.stringify(after) ||
      before.trackId !== args.trackId || before.clipId !== args.clipId ||
      timing.trackId !== args.trackId || timing.clipId !== args.clipId)
    throw new Error("MIDI clip changed during feel analysis; retry");
  return analyzeMidiFeel(before, timing, args);
}

async function saveMidiFeelTemplate(ctx, args) {
  if (!ctx.midiFeelLibrary) throw new Error("MIDI feel template library is not configured");
  const analysis = await ctx.call("analyze_midi_feel", args);
  if (analysis.template.nativeGrooveId !== null)
    throw new Error("an assigned native groove cannot be captured as a stored-note feel template");
  if (!analysis.template.slots.length) throw new Error("source clip has no stored MIDI notes to capture");
  return { ...await ctx.midiFeelLibrary.save(args.name, analysis.template), template: analysis.template };
}

async function loadMidiFeelTemplate(midiFeelLibrary, args) {
  if (!midiFeelLibrary) throw new Error("MIDI feel template library is not configured");
  const { snapshot, ...entry } = await midiFeelLibrary.load(args.name);
  return { ...entry, template: snapshot };
}

async function applyMidiFeelTemplate(bridge, confirmations, args) {
  requireExpectedState(args);
  const target = { trackId: args.trackId, clipId: args.clipId };
  const before = await bridge.request("get_midi_clip_notes_extended", target);
  const clipTiming = await bridge.request("get_clip_timing", target);
  const after = await bridge.request("get_midi_clip_notes_extended", target);
  if (before.stateVersion !== args.expectedStateVersion || clipTiming.stateVersion !== args.expectedStateVersion ||
      JSON.stringify(before) !== JSON.stringify(after) || before.trackId !== args.trackId ||
      before.clipId !== args.clipId || clipTiming.trackId !== args.trackId || clipTiming.clipId !== args.clipId)
    throw new Error("MIDI clip changed during feel transfer planning; retry");
  const requested = planMidiFeelTransfer(before, clipTiming, args);
  const notes = new Map(before.notes.map(note => [note.noteId, note]));
  const changes = requested.map((change, index) =>
    normalizeMidiNoteChange(change, index, notes.get(change.noteId), midiFeelClipEndBeats(before, clipTiming)));
  const plan = { method: "set_midi_note_properties", operation: "apply_midi_feel_template",
    ...target, expectedStateVersion: args.expectedStateVersion, before, clipTiming,
    template: args.template, originBeats: args.originBeats ?? 0, changes };
  const issued = issueGuarded(confirmations, plan, args);
  if (issued) return issued;
  const observed = await bridge.request("set_midi_note_properties", plan);
  const readback = new Map(observed.notes.map(note => [note.noteId, note]));
  if (observed.stateVersion !== args.expectedStateVersion + 1 || changes.some(change => {
    const note = readback.get(change.noteId);
    return !note || (change.start !== undefined && Math.abs(note.start - change.start) > 2e-7) ||
      (change.velocity !== undefined && note.velocity !== change.velocity);
  })) throw new Error("MIDI feel transfer readback does not match the signed plan");
  return { dryRun: false, requested: plan, observed, timestamp: new Date().toISOString() };
}

export function isMidiFeelTool(name) {
  return MIDI_FEEL_TOOLS.has(name);
}

export async function callMidiFeelTool(ctx, name, args) {
  if (name === "analyze_midi_feel") return analyzeMidiFeelTool(ctx.bridge, args);
  if (name === "save_midi_feel_template") return saveMidiFeelTemplate(ctx, args);
  if (name === "load_midi_feel_template") return loadMidiFeelTemplate(ctx.midiFeelLibrary, args);
  if (name === "apply_midi_feel_template") return applyMidiFeelTemplate(ctx.bridge, ctx.confirmations, args);
  throw new Error(`unknown tool ${name}`);
}
