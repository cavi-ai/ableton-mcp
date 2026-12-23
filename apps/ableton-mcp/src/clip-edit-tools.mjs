import { confirmedMutation, consumeConfirmation, issueGuarded, observeDevice, requireExpectedState } from "./tool-write-helpers.mjs";
import { songGridReference } from "./song-grid-reference-read.mjs";
import {reverseMidiPhrase} from './midi-retrograde.mjs';
import {removeClip} from './clip-removal.mjs';
import { assertExpectedState } from "./bridge-protocol.mjs";
import {midiNoteRemoval} from './midi-note-removal.mjs';
import {midiInsertion} from './midi-insertion.mjs';
import {scaleMidiTime} from './midi-time-scaling.mjs';
import {createClipParameterEnvelope,createClipMixerEnvelope,replaceClipParameterEnvelope} from "./clip-envelope.mjs";
import { buildSongGridReference, planGridEnvelopePattern } from "./song-grid-reference.mjs";
import { analyzeMidiNotesAgainstScale, planMidiScaleCorrections } from "./midi-scale-analysis.mjs";
import { analyzeMidiChordEvents } from "./midi-chord-analysis.mjs";
import { matchMidiNoteReadback, planScaleChordProgression } from "./scale-chord-progression.mjs";
import { planScaleBassline } from "./scale-bassline.mjs";
import { planScaleMelody } from "./scale-melody.mjs";
import { matchDrumPatternEditReadback, planDrumPattern, planDrumPatternEdit as buildDrumPatternEdit } from "./drum-pattern.mjs";
import { matchDrumVariationReadback, planDrumVariation as buildDrumVariation } from "./drum-variation.mjs";

const midiNotePropertyRanges = {
  pitch: [0, 127, true], start: [0, Infinity, false], duration: [Number.MIN_VALUE, Infinity, false],
  velocity: [1, 127, true], velocityDeviation: [-127, 127, true],
  releaseVelocity: [0, 127, true], probability: [0, 1, false]
};

function finiteRange(value, field, min, max) {
  const number = Number(value);
  if (!Number.isFinite(number) || number < min || number > max) throw new Error(`${field} must be from ${min} to ${max}`);
  return number;
}

function normalizeMidiNote(note, index, lengthBeats) {
  const pitch = Number(note.pitch);
  const start = Number(note.start);
  const duration = Number(note.duration);
  const velocity = Number(note.velocity);
  if (!Number.isInteger(pitch) || pitch < 0 || pitch > 127) throw new Error(`notes[${index}].pitch must be an integer from 0 to 127`);
  if (!Number.isFinite(start) || start < 0) throw new Error(`notes[${index}].start must be zero or greater`);
  if (!Number.isFinite(duration) || duration <= 0) throw new Error(`notes[${index}].duration must be greater than zero`);
  if (start + duration > lengthBeats) throw new Error(`notes[${index}] extends beyond lengthBeats`);
  if (!Number.isInteger(velocity) || velocity < 1 || velocity > 127) throw new Error(`notes[${index}].velocity must be an integer from 1 to 127`);
  return { pitch, start, duration, velocity, mute: note.mute === true };
}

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

function planTransformMidiNotes(observed, noteIds, operation) {
  if (!Array.isArray(noteIds) || noteIds.length === 0) throw new Error("noteIds must be a non-empty array");
  if (new Set(noteIds).size !== noteIds.length) throw new Error("duplicate noteId in noteIds");
  const byId = new Map(observed.notes.map((note) => [note.noteId, note]));
  const selected = noteIds.map((noteId) => {
    if (!Number.isInteger(noteId)) throw new Error("noteIds must contain integers");
    const note = byId.get(noteId);
    if (!note) throw new Error(`unknown noteId ${noteId}`);
    return note;
  });
  if (!operation || typeof operation.type !== "string") throw new Error("operation.type is required");

  if (operation.type === "quantize") {
    const grid = Number(operation.gridBeats);
    const strength = operation.strength === undefined ? 1 : Number(operation.strength);
    if (!Number.isFinite(grid) || grid <= 0) throw new Error("operation.gridBeats must be greater than zero");
    if (!Number.isFinite(strength) || strength < 0 || strength > 1) throw new Error("operation.strength must be from 0 to 1");
    if (operation.quantizeDuration !== undefined && typeof operation.quantizeDuration !== "boolean") {
      throw new Error("operation.quantizeDuration must be boolean");
    }
    const target = operation.target ?? "start";
    if (!["start", "end", "both"].includes(target)) throw new Error("operation.target must be start, end, or both");
    if (target !== "start" && operation.quantizeDuration === true) throw new Error("end targets cannot combine with quantizeDuration");
    const changes = selected.map((note) => {
      const targetStart = Math.round(note.start / grid) * grid;
      const start = target === "end" ? note.start : note.start + (targetStart - note.start) * strength;
      const change = { noteId: note.noteId, previous: note, start };
      if (target !== "start") {
        const end = note.start + note.duration;
        change.duration = end + (Math.round(end / grid) * grid - end) * strength - start;
        if (change.duration <= 0) throw new Error(`noteId ${note.noteId} quantizes to non-positive duration`);
      } else if (operation.quantizeDuration === true) {
        const targetDuration = Math.max(grid, Math.round(note.duration / grid) * grid);
        change.duration = note.duration + (targetDuration - note.duration) * strength;
      }
      if (change.start + (change.duration ?? note.duration) > observed.lengthBeats) {
        throw new Error(`noteId ${note.noteId} extends beyond clip length`);
      }
      return change;
    });
    return { changes, newNotes: [] };
  }

  if (operation.type === "legato") {
    const gap = operation.gapBeats === undefined ? 0 : Number(operation.gapBeats);
    if (!Number.isFinite(gap) || gap < 0) throw new Error("operation.gapBeats must be zero or greater");
    const onsets = [...new Set(selected.map((note) => note.start))].sort((a, b) => a - b);
    const nextOnset = new Map(onsets.slice(0, -1).map((onset, index) => [onset, onsets[index + 1]]));
    const changes = selected.filter((note) => nextOnset.has(note.start)).map((note) => {
      const duration = nextOnset.get(note.start) - note.start - gap;
      if (duration <= 0) throw new Error("operation.gapBeats leaves no positive note duration");
      return { noteId: note.noteId, previous: note, duration };
    });
    if (changes.length === 0) throw new Error("legato requires notes at two or more distinct onsets");
    return { changes, newNotes: [] };
  }

  if (operation.type === "duplicate") {
    const offset = Number(operation.offsetBeats);
    const repeats = operation.repeats === undefined ? 1 : Number(operation.repeats);
    if (!Number.isFinite(offset) || offset <= 0) throw new Error("operation.offsetBeats must be greater than zero");
    if (!Number.isInteger(repeats) || repeats < 1 || repeats > 16) throw new Error("operation.repeats must be an integer from 1 to 16");
    const occupied = new Set(observed.notes.map((note) => `${note.pitch}:${note.start.toFixed(9)}`));
    const newNotes = [];
    for (let repeat = 1; repeat <= repeats; repeat += 1) {
      for (const note of selected) {
        const start = note.start + offset * repeat;
        if (start + note.duration > observed.lengthBeats) throw new Error(`noteId ${note.noteId} duplicate extends beyond clip length`);
        const key = `${note.pitch}:${start.toFixed(9)}`;
        if (occupied.has(key)) throw new Error(`duplicate collision for noteId ${note.noteId}`);
        occupied.add(key);
        newNotes.push({ sourceNoteId: note.noteId, pitch: note.pitch, start, duration: note.duration,
          velocity: note.velocity, velocityDeviation: note.velocityDeviation,
          releaseVelocity: note.releaseVelocity, probability: note.probability, mute: note.mute });
      }
    }
    return { changes: [], newNotes };
  }
  throw new Error("operation.type must be quantize, legato, or duplicate");
}

async function applyDrumVariation(ctx, args) {
  requireExpectedState(args);
  const planned = await planDrumVariation(ctx, args);
  if (planned.stateVersion !== args.expectedStateVersion)
    throw new Error(`state version mismatch: expected ${args.expectedStateVersion}, observed ${planned.stateVersion}`);
  const plan = { method: "transform_midi_notes", operation: "apply_drum_variation",
    trackId: args.trackId, clipId: args.clipId, expectedStateVersion: args.expectedStateVersion,
    changes: planned.variation.changes, newNotes: planned.variation.newNotes,
    variation: planned.variation, gridReference: planned.gridReference,
    clipTiming: planned.clipTiming, before: planned.before };
  const issued = issueGuarded(ctx.confirmations, plan, args);
  if (issued) return issued;
  const observed = await ctx.bridge.request("transform_midi_notes", plan);
  if (observed.stateVersion !== args.expectedStateVersion + 1 || observed.trackId !== args.trackId ||
      observed.clipId !== args.clipId || !Array.isArray(observed.notes) ||
      !matchDrumVariationReadback(planned.variation, observed, observed.notes))
    throw new Error("drum variation verification mismatch");
  return { dryRun: false, requested: plan, observed,
    verification: { matchesExpectedNotes: true, notes: observed }, timestamp: new Date().toISOString() };
}

async function correctMidiClipToScale(ctx, args) {
  requireExpectedState(args);
  const before = await ctx.bridge.request("get_song_musical_context", {});
  if (before.stateVersion !== args.expectedStateVersion)
    throw new Error(`state version mismatch: expected ${args.expectedStateVersion}, observed ${before.stateVersion}`);
  const clip = await ctx.bridge.request("get_midi_clip_notes_extended", {
    trackId: args.trackId, clipId: args.clipId
  });
  const clipTiming = await ctx.bridge.request("get_clip_timing", {
    trackId: args.trackId, clipId: args.clipId
  });
  const refreshed = await ctx.bridge.request("get_midi_clip_notes_extended", {
    trackId: args.trackId, clipId: args.clipId
  });
  const after = await ctx.bridge.request("get_song_musical_context", {});
  if (before.stateVersion !== clip.stateVersion || clip.stateVersion !== clipTiming.stateVersion ||
      clipTiming.stateVersion !== after.stateVersion || JSON.stringify(before) !== JSON.stringify(after) ||
      JSON.stringify(clip) !== JSON.stringify(refreshed) || clip.trackId !== args.trackId ||
      clip.clipId !== args.clipId || clipTiming.trackId !== args.trackId || clipTiming.clipId !== args.clipId)
    throw new Error("song or clip changed during scale correction; retry");

  const analysis = analyzeMidiNotesAgainstScale(clip.notes, before.key);
  const changes = planMidiScaleCorrections(analysis, args.noteIds, args.direction, args.tieBreak);
  const plan = {
    method: "set_midi_note_properties",
    operation: "correct_midi_clip_to_scale",
    trackId: args.trackId,
    clipId: args.clipId,
    expectedStateVersion: args.expectedStateVersion,
    before: clip,
    clipTiming,
    scale: { ...analysis.scale, scaleName: analysis.scale.name },
    direction: args.direction,
    tieBreak: args.tieBreak ?? null,
    changes
  };
  const issued = issueGuarded(ctx.confirmations, plan, args);
  if (issued) return issued;
  const observed = await ctx.bridge.request("set_midi_note_properties", plan);
  if (observed.stateVersion !== args.expectedStateVersion + 1)
    throw new Error("scale correction readback has an unexpected state version");
  const observedNotes = new Map(observed.notes.map(note => [note.noteId, note]));
  for (const change of changes) {
    if (observedNotes.get(change.noteId)?.pitch !== change.pitch)
      throw new Error(`scale correction readback mismatch for noteId ${change.noteId}`);
  }
  return { dryRun: false, requested: plan, observed, timestamp: new Date().toISOString() };
}

async function createArrangementMidiClip(ctx, args) {
  requireExpectedState(args);
  const startBeats=finiteRange(args.startBeats,'startBeats',0,1576800),lengthBeats=finiteRange(args.lengthBeats,'lengthBeats',Number.MIN_VALUE,1576800);
  if(startBeats+lengthBeats>1576800||startBeats+lengthBeats<=startBeats)throw Error('Arrangement interval exceeds supported range');
  if(typeof args.name!=='string'||!args.name.trim()||args.name.length>128||/[\x00-\x1f\x7f]/u.test(args.name))throw Error('explicit name of 1 to 128 characters without controls required');
  if(!Array.isArray(args.notes)||args.notes.length>4096)throw Error('at most 4096 MIDI notes required');
  const notes=args.notes.map((note,index)=>normalizeMidiNote(note,index,lengthBeats));
  const ids={trackId:args.trackId,startBeats,lengthBeats},before=await ctx.bridge.request('get_arrangement_creation_target',ids);
  assertExpectedState(args,before);
  if(!before.identityToken||before.startBeats!==startBeats||before.lengthBeats!==lengthBeats)throw Error('updated native Arrangement creation context required');
  return confirmedMutation(ctx.bridge, ctx.confirmations, {method:'create_arrangement_midi_clip',...ids,name:args.name,notes,expectedStateVersion:args.expectedStateVersion,before},args);
}

async function createDrumPatternClip(ctx, args) {
  return createSessionMidiClip(ctx, {
    operation: "create_drum_pattern_clip", planKey: "pattern", label: "drum pattern",
    mismatch: (observed, input) => createdSessionClipMismatch(ctx, observed, input),
    prepare: async function (input) {
      const beforeReference = await songGridReference(ctx.bridge);
      if (beforeReference.stateVersion !== input.expectedStateVersion)
        throw new Error(`state version mismatch: expected ${input.expectedStateVersion}, observed ${beforeReference.stateVersion}`);
      const pattern = planDrumPattern(beforeReference, input);
      return { lengthBeats: pattern.lengthBeats, notes: pattern.notes, detail: pattern,
        context: { gridReference: beforeReference }, beforeReference };
    },
    stable: async function (prepared) {
      const afterReference = await songGridReference(ctx.bridge);
      if (JSON.stringify(prepared.beforeReference) !== JSON.stringify(afterReference))
        throw new Error("song grid context changed during drum pattern creation; retry");
    },
    readback: async function ({ args: input, plan, prepared, observed }) {
      const notes = await ctx.bridge.request("get_midi_clip_notes_extended", { trackId: input.trackId, clipId: input.clipId });
      const finalReference = await songGridReference(ctx.bridge);
      const withoutState = ({ stateVersion, ...value }) => value;
      if (notes.stateVersion !== observed.stateVersion || finalReference.stateVersion !== observed.stateVersion ||
          notes.trackId !== input.trackId || notes.clipId !== input.clipId ||
          JSON.stringify(withoutState(finalReference)) !== JSON.stringify(withoutState(prepared.beforeReference)))
        throw new Error("drum pattern clip verification context mismatch");
      if (!matchMidiNoteReadback(plan.notes.map(note => projectMidiNote(ctx, note)), notes.notes.map(note => projectMidiNote(ctx, note))))
        throw new Error("drum pattern clip note readback mismatch");
      return { matchesRequestedNotes: true, notes };
    }
  }, args);
}

async function createMidiClip(ctx, args) {
  requireExpectedState(args);
  const lengthBeats = Number(args.lengthBeats);
  if (!Number.isFinite(lengthBeats) || lengthBeats <= 0) throw new Error("lengthBeats must be greater than zero");
  if (!Array.isArray(args.notes)) throw new Error("notes must be an array");
  if (args.name !== undefined && typeof args.name !== "string") throw new Error("name must be a string");
  const observed = await ctx.bridge.request("list_clips", { trackId: args.trackId });
  assertExpectedState(args, observed);
  const slot = observed.clips.find((clip) => clip.id === args.clipId);
  if (!slot) throw new Error(`unknown clip slot ${args.clipId}`);
  if (slot.hasClip) throw new Error(`clip slot ${args.clipId} already contains a clip`);
  const plan = {
    method: "create_midi_clip",
    trackId: args.trackId,
    clipId: args.clipId,
    expectedStateVersion: args.expectedStateVersion,
    lengthBeats,
    notes: args.notes.map((note, index) => normalizeMidiNote(note, index, lengthBeats))
  };
  if (args.name !== undefined) plan.name = args.name;
  const issued = issueGuarded(ctx.confirmations, plan, args);
  if (issued) return issued;
  const result = await ctx.bridge.request("create_midi_clip", plan);
  return { dryRun: false, requested: plan, observed: result, timestamp: new Date().toISOString() };
}

async function createScaleBasslineClip(ctx, args) {
  return createSessionMidiClip(ctx, {
    operation: "create_scale_bassline_clip", planKey: "bassline", label: "bassline",
    mismatch: (observed, input) => createdSessionClipMismatch(ctx, observed, input),
    prepare: async function (input) {
      const beforeContext = await ctx.bridge.request("get_song_musical_context", {});
      if (beforeContext.stateVersion !== input.expectedStateVersion)
        throw new Error(`state version mismatch: expected ${input.expectedStateVersion}, observed ${beforeContext.stateVersion}`);
      const bassline = planScaleBassline(beforeContext.key, input);
      return { lengthBeats: bassline.lengthBeats, notes: bassline.notes, detail: bassline,
        context: { musicalContext: beforeContext }, beforeContext };
    },
    stable: async function (prepared) {
      const afterContext = await ctx.bridge.request("get_song_musical_context", {});
      if (JSON.stringify(prepared.beforeContext) !== JSON.stringify(afterContext))
        throw new Error("musical context changed during bassline creation; retry");
    },
    readback: async function ({ args: input, plan, observed }) {
      const notes = await ctx.bridge.request("get_midi_clip_notes_extended", { trackId: input.trackId, clipId: input.clipId });
      const finalContext = await ctx.bridge.request("get_song_musical_context", {});
      if (notes.stateVersion !== observed.stateVersion || finalContext.stateVersion !== observed.stateVersion ||
          notes.trackId !== input.trackId || notes.clipId !== input.clipId ||
          JSON.stringify(finalContext.key) !== JSON.stringify(plan.musicalContext.key))
        throw new Error("bassline clip verification context mismatch");
      if (!matchMidiNoteReadback(plan.notes.map(note => projectMidiNote(ctx, note)), notes.notes.map(note => projectMidiNote(ctx, note))))
        throw new Error("bassline clip note readback mismatch");
      return { matchesRequestedNotes: true, notes };
    }
  }, args);
}

async function createScaleChordProgressionClip(ctx, args) {
  return createSessionMidiClip(ctx, {
    operation: "create_scale_chord_progression_clip", planKey: "progression", label: "progression",
    mismatch: (observed, input) => createdSessionClipMismatch(ctx, observed, input),
    prepare: async function (input) {
      const beforeContext = await ctx.bridge.request("get_song_musical_context", {});
      if (beforeContext.stateVersion !== input.expectedStateVersion)
        throw new Error(`state version mismatch: expected ${input.expectedStateVersion}, observed ${beforeContext.stateVersion}`);
      const progression = planScaleChordProgression(beforeContext.key, input);
      return { lengthBeats: progression.lengthBeats, notes: progression.notes, detail: progression,
        context: { musicalContext: beforeContext }, beforeContext };
    },
    stable: async function (prepared) {
      const afterContext = await ctx.bridge.request("get_song_musical_context", {});
      if (JSON.stringify(prepared.beforeContext) !== JSON.stringify(afterContext))
        throw new Error("musical context changed during chord progression creation; retry");
    },
    readback: async function ({ args: input, plan, observed }) {
      const notes = await ctx.bridge.request("get_midi_clip_notes_extended", { trackId: input.trackId, clipId: input.clipId });
      const finalContext = await ctx.bridge.request("get_song_musical_context", {});
      if (notes.stateVersion !== observed.stateVersion || finalContext.stateVersion !== observed.stateVersion ||
          notes.trackId !== input.trackId || notes.clipId !== input.clipId ||
          JSON.stringify(finalContext.key) !== JSON.stringify(plan.musicalContext.key))
        throw new Error("progression clip verification context mismatch");
      if (!matchMidiNoteReadback(plan.notes.map(note => projectMidiNote(ctx, note)), notes.notes.map(note => projectMidiNote(ctx, note))))
        throw new Error("progression clip note readback mismatch");
      const progression = plan.progression;
      const harmonicReadbackSupported = ["block", "pulse"].includes(progression.articulation.mode);
      const harmonicNotes = harmonicReadbackSupported ? notes.notes.filter(note => {
        const chordIndex = Math.floor((note.start - progression.startBeats + 1e-9) / progression.chordBeats);
        const chord = progression.chords[chordIndex];
        return !chord || chord.targetBassPitch === null || note.pitch !== chord.targetBassPitch;
      }) : notes.notes;
      const analysis = analyzeMidiChordEvents(harmonicNotes, finalContext.key);
      const expectedEventCount = progression.chords.length *
        (progression.articulation.mode === "pulse" ? progression.articulation.stepsPerChord : 1);
      const rootsMatch = analysis.events.length === expectedEventCount && analysis.events.every(event => {
        const chordIndex = Math.floor((event.startBeats - progression.startBeats + 1e-9) / progression.chordBeats);
        const expectedRoot = progression.chords[chordIndex]?.rootPitchClass;
        return expectedRoot !== undefined && event.candidates.some(candidate => candidate.rootPitchClass === expectedRoot);
      });
      if (harmonicReadbackSupported && !rootsMatch) throw new Error("progression clip chord readback mismatch");
      return { matchesRequestedNotes: true, harmonicReadbackSupported, notes, analysis };
    }
  }, args);
}

async function createScaleMelodyClip(ctx, args) {
  return createSessionMidiClip(ctx, {
    operation: "create_scale_melody_clip", planKey: "melody", label: "melody",
    mismatch: (observed, input) => !Number.isInteger(observed.stateVersion) || observed.stateVersion <= input.expectedStateVersion ||
      observed.trackId !== input.trackId || observed.clip?.id !== input.clipId || !observed.clip?.hasClip || !Array.isArray(observed.notes),
    prepare: async function (input) {
      const beforeContext = await ctx.bridge.request("get_song_musical_context", {});
      const beforeGrid = await songGridReference(ctx.bridge);
      if (beforeContext.stateVersion !== input.expectedStateVersion || beforeGrid.stateVersion !== input.expectedStateVersion)
        throw new Error(`state version mismatch: expected ${input.expectedStateVersion}, observed ${beforeContext.stateVersion}`);
      const melody = planScaleMelody(beforeContext.key, beforeGrid, input);
      return { lengthBeats: melody.lengthBeats, notes: melody.notes, detail: melody,
        context: { musicalContext: beforeContext, gridReference: beforeGrid }, beforeContext, beforeGrid };
    },
    stable: async function (prepared) {
      const afterContext = await ctx.bridge.request("get_song_musical_context", {});
      const afterGrid = await songGridReference(ctx.bridge);
      if (JSON.stringify(prepared.beforeContext) !== JSON.stringify(afterContext) ||
          JSON.stringify(prepared.beforeGrid) !== JSON.stringify(afterGrid))
        throw new Error("musical or grid context changed during melody creation; retry");
    },
    readback: async function ({ plan, observed }) {
      if (!matchMidiNoteReadback(plan.notes.map(note => projectMidiNote(ctx, note)), observed.notes.map(note => projectMidiNote(ctx, note)), 2e-7))
        throw new Error("melody clip note readback mismatch");
      return { matchesRequestedNotes: true, notes: observed };
    }
  }, args);
}

async function createSessionMidiClip(ctx, spec, args) {
  requireExpectedState(args);
  const prepared = await spec.prepare(args);
  const slot = await emptySessionSlot(ctx, args);
  await spec.stable(prepared);
  const plan = {
    method: "create_midi_clip", operation: spec.operation,
    trackId: args.trackId, clipId: args.clipId, expectedStateVersion: args.expectedStateVersion,
    name: args.name, lengthBeats: prepared.lengthBeats, notes: prepared.notes,
    [spec.planKey]: prepared.detail, ...prepared.context, before: slot
  };
  const issued = issueGuarded(ctx.confirmations, plan, args);
  if (issued) return issued;
  const observed = await ctx.bridge.request("create_midi_clip", plan);
  if (spec.mismatch(observed, args)) throw new Error(`${spec.label} clip creation readback mismatch`);
  const verification = await spec.readback({ args, plan, prepared, observed });
  return { dryRun: false, requested: plan, observed, verification, timestamp: new Date().toISOString() };
}

function createdSessionClipMismatch(ctx, observed, args) {
  return observed.stateVersion !== args.expectedStateVersion + 1 || observed.trackId !== args.trackId ||
    observed.clip?.id !== args.clipId || !observed.clip?.hasClip;
}

async function deleteClip(ctx, args) {
  return removeClip(ctx.bridge, ctx.confirmations, "delete_clip", args);
}

async function duplicateClip(ctx, args, method = "duplicate_clip") {
  requireExpectedState(args);
  const sourceClipId = args.clipId ?? args.sourceClipId;
  const targetClipId = args.destinationClipId ?? args.targetClipId;
  const targetTrackId = args.destinationTrackId ?? args.trackId;
  if (args.name !== undefined && (typeof args.name !== "string" || !args.name.trim() || args.name.length > 128)) throw new Error("name must contain 1 to 128 characters");
  const observed = await ctx.bridge.request("get_clip_duplication_source", { trackId: args.trackId, sourceClipId, targetTrackId, targetClipId });
  assertExpectedState({ expectedStateVersion: args.expectedStateVersion, trackId: args.trackId }, observed);
  if (observed.copyGuardVersion !== 2 || !observed.identityToken || observed.sourceClipId !== sourceClipId || observed.targetClipId !== targetClipId || observed.targetTrackId !== targetTrackId) throw new Error("updated bridge clip duplication context required");
  const result = await confirmedMutation(ctx.bridge, ctx.confirmations, {
    method, trackId: args.trackId,
    sourceClipId, targetTrackId, targetClipId, ...(args.name !== undefined ? { name: args.name } : {}),
    ...(method === "duplicate_session_object" ? {target:{targetType:"clip",trackId:args.trackId,targetId:sourceClipId,destinationId:targetClipId,name:observed.source.name}} : {}),
    expectedStateVersion: args.expectedStateVersion, before: observed
  }, args);
  if (!result.dryRun && (result.observed.stateVersion !== args.expectedStateVersion + 1 || typeof result.observed.copyVerified !== "boolean" ||
    result.observed.trackId !== targetTrackId || result.observed.sourceTrackId !== args.trackId || result.observed.sourceClipId !== sourceClipId || result.observed.copiedClipId !== targetClipId)) {
    throw new Error("clip copy readback mismatch; inspect both tracks before retrying");
  }
  return result;
}

async function duplicateClipLoop(ctx, args) {
  requireExpectedState(args);
  const observed = await ctx.bridge.request("get_clip_timing", { trackId: args.trackId, clipId: args.clipId });
  assertExpectedState(args, observed);
  if (!observed.loop.enabled) throw new Error("clip looping must be enabled before duplicating its loop");
  return confirmedMutation(ctx.bridge, ctx.confirmations, {
    method: "duplicate_clip_loop", trackId: args.trackId, clipId: args.clipId,
    expectedStateVersion: args.expectedStateVersion, before: observed
  }, args);
}

async function editDrumPatternClip(ctx, args) {
  requireExpectedState(args);
  const planned = await planDrumPatternEdit(ctx, args);
  if (planned.stateVersion !== args.expectedStateVersion)
    throw new Error(`state version mismatch: expected ${args.expectedStateVersion}, observed ${planned.stateVersion}`);
  const plan = { method: "replace_midi_notes", operation: "edit_drum_pattern_clip",
    trackId: args.trackId, clipId: args.clipId, expectedStateVersion: args.expectedStateVersion,
    removeNoteIds: planned.edit.removeNoteIds, newNotes: planned.edit.newNotes,
    edit: planned.edit, gridReference: planned.gridReference, clipTiming: planned.clipTiming, before: planned.before };
  const issued = issueGuarded(ctx.confirmations, plan, args);
  if (issued) return issued;
  const observed = await ctx.bridge.request("replace_midi_notes", plan);
  if (observed.stateVersion !== args.expectedStateVersion + 1 || observed.trackId !== args.trackId ||
      observed.clipId !== args.clipId) throw new Error("drum edit readback mismatch");
  const notes = await ctx.bridge.request("get_midi_clip_notes_extended", {
    trackId: args.trackId, clipId: args.clipId
  });
  const finalReference = await songGridReference(ctx.bridge);
  const finalClipTiming = await ctx.bridge.request("get_clip_timing", {
    trackId: args.trackId, clipId: args.clipId
  });
  const withoutState = ({ stateVersion, ...value }) => value;
  if (notes.stateVersion !== observed.stateVersion || finalReference.stateVersion !== observed.stateVersion ||
      notes.trackId !== args.trackId || notes.clipId !== args.clipId ||
      finalClipTiming.stateVersion !== observed.stateVersion ||
      JSON.stringify(withoutState(finalReference)) !== JSON.stringify(withoutState(planned.gridReference)) ||
      JSON.stringify(withoutState(finalClipTiming)) !== JSON.stringify(withoutState(planned.clipTiming)))
    throw new Error("drum edit verification context mismatch");
  if (!matchDrumPatternEditReadback(planned.edit, observed, notes.notes))
    throw new Error("drum edit note readback mismatch");
  return { dryRun: false, requested: plan, observed,
    verification: { matchesExpectedNotes: true, notes }, timestamp: new Date().toISOString() };
}

async function emptySessionSlot(ctx, args) {
  const clips = await ctx.bridge.request("list_clips", { trackId: args.trackId });
  assertExpectedState(args, clips);
  const slot = clips.clips.find(clip => clip.id === args.clipId);
  if (!slot) throw new Error(`unknown clip slot ${args.clipId}`);
  if (slot.hasClip) throw new Error(`clip slot ${args.clipId} already contains a clip`);
  return slot;
}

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

function projectMidiNote(ctx, note) {
  return { pitch: note.pitch, start: note.start, duration: note.duration, velocity: note.velocity, mute: note.mute };
}

async function setMidiNoteProperties(ctx, args) {
  requireExpectedState(args);
  if (!Array.isArray(args.changes) || !args.changes.length || args.changes.length > 4096) throw new Error("1–4096 explicit note-property changes required");
  if (new Set(args.changes.map(change=>change.noteId)).size !== args.changes.length) throw Error('duplicate noteId in changes');
  const observed = await ctx.bridge.request("get_midi_clip_notes_extended", {
    trackId: args.trackId, clipId: args.clipId
  });
  assertExpectedState(args, observed);
  const clipTiming = await ctx.bridge.request("get_clip_timing", {
    trackId: args.trackId, clipId: args.clipId
  });
  assertExpectedState(args, clipTiming);
  const refreshed = await ctx.bridge.request("get_midi_clip_notes_extended", {
    trackId: args.trackId, clipId: args.clipId
  });
  if (JSON.stringify(observed) !== JSON.stringify(refreshed) || observed.trackId !== args.trackId ||
      observed.clipId !== args.clipId || clipTiming.trackId !== args.trackId || clipTiming.clipId !== args.clipId)
    throw new Error("MIDI clip changed during note-property planning; retry");
  const propertyEditContext = await ctx.bridge.request('get_midi_note_edit_context', {trackId:args.trackId,clipId:args.clipId});
  assertExpectedState(args,propertyEditContext);
  const ordered = notes=>JSON.stringify([...notes].sort((a,b)=>a.noteId-b.noteId));
  if (typeof propertyEditContext.identityToken !== 'string' || !propertyEditContext.identityToken || propertyEditContext.modifySupported !== true ||
      propertyEditContext.trackId !== args.trackId || propertyEditContext.clipId !== args.clipId ||
      propertyEditContext.lengthBeats !== observed.lengthBeats ||
      !Array.isArray(propertyEditContext.notes) || ordered(propertyEditContext.notes) !== ordered(observed.notes) ||
      JSON.stringify(propertyEditContext.clipTiming) !== JSON.stringify(clipTiming) ||
      ['frozen','clipRecording','clipOverdubbing','pendingLaunch','arrangementRecord','sessionRecord','countingIn'].some(k=>propertyEditContext.editContext?.[k]!==false))
    throw Error('resolve native identity, complete notes, timing, modification support and edit context before note-property edits');
  const notes = new Map(observed.notes.map((note) => [note.noteId, note]));
  let selectionToken;
  if (args.expectedNoteSelectionToken !== undefined) {
    const selection = await ctx.bridge.request("get_midi_note_selection", {trackId: args.trackId, clipId: args.clipId});
    assertExpectedState(args, selection);
    if (typeof args.expectedNoteSelectionToken !== "string" || !args.expectedNoteSelectionToken ||
        selection.trackId !== args.trackId || selection.clipId !== args.clipId || selection.status !== "selected" ||
        selection.selectionToken !== args.expectedNoteSelectionToken || !Array.isArray(selection.noteIds) ||
        args.changes.some(change => !selection.noteIds.includes(change.noteId)))
      throw new Error("MIDI note selection changed or changes include unselected notes");
    if (["frozen", "clipRecording", "arrangementRecord", "sessionRecord", "countingIn"]
        .some(key => selection.editContext?.[key] !== false))
      throw new Error("resolve frozen state, recording and count-in before selected-note edits");
    selectionToken = args.expectedNoteSelectionToken;
  }
  const plan = {
    method: "set_midi_note_properties", trackId: args.trackId, clipId: args.clipId,
    ...(selectionToken !== undefined ? {expectedNoteSelectionToken: selectionToken} : {}),
    expectedStateVersion: args.expectedStateVersion, before: observed, clipTiming, propertyEditContext,
    changes: args.changes.map((change, index) => {
      const current = notes.get(change.noteId);
      if (!current) throw new Error(`unknown noteId ${change.noteId}`);
      return normalizeMidiNoteChange(change, index, current, observed.lengthBeats);
    })
  };
  const issued = issueGuarded(ctx.confirmations, plan, args);
  if (issued) return issued;
  const result = await ctx.bridge.request("set_midi_note_properties", plan);
  return { dryRun: false, requested: plan, observed: result, timestamp: new Date().toISOString() };
}

async function transformMidiNotes(ctx, args) {
  requireExpectedState(args);
  if (args.operation?.type === 'scaleTime') return scaleMidiTime(ctx.bridge, ctx.confirmations, args);
  const observed = await ctx.bridge.request("get_midi_clip_notes_extended", {
    trackId: args.trackId, clipId: args.clipId
  });
  assertExpectedState(args, observed);
  const clipTiming = await ctx.bridge.request("get_clip_timing", {
    trackId: args.trackId, clipId: args.clipId
  });
  assertExpectedState(args, clipTiming);
  const refreshed = await ctx.bridge.request("get_midi_clip_notes_extended", {
    trackId: args.trackId, clipId: args.clipId
  });
  if (JSON.stringify(observed) !== JSON.stringify(refreshed) || observed.trackId !== args.trackId ||
      observed.clipId !== args.clipId || clipTiming.trackId !== args.trackId || clipTiming.clipId !== args.clipId)
    throw new Error("MIDI clip changed during transform planning; retry");
  const transformed = planTransformMidiNotes(observed, args.noteIds, args.operation);
  const plan = {
    method: "transform_midi_notes", trackId: args.trackId, clipId: args.clipId,
    expectedStateVersion: args.expectedStateVersion, operation: args.operation,
    before: observed, clipTiming,
    changes: transformed.changes, newNotes: transformed.newNotes
  };
  const issued = issueGuarded(ctx.confirmations, plan, args);
  if (issued) return issued;
  const result = await ctx.bridge.request("transform_midi_notes", plan);
  return { dryRun: false, requested: plan, observed: result, timestamp: new Date().toISOString() };
}

const TOOLS = new Set([
  "crop_midi_clip",
  "set_midi_clip_markers",
  "duplicate_clip",
  "delete_clip",
  "duplicate_clip_loop",
  "create_arrangement_midi_clip",
  "create_midi_clip",
  "create_scale_chord_progression_clip",
  "create_scale_bassline_clip",
  "create_scale_melody_clip",
  "create_drum_pattern_clip",
  "edit_drum_pattern_clip",
  "apply_drum_variation",
  "set_clip_parameter_envelope",
  "create_clip_parameter_envelope",
  "create_clip_mixer_envelope",
  "set_midi_note_properties",
  "correct_midi_clip_to_scale",
  "transform_midi_notes",
  "get_midi_note_removal_context",
  "remove_midi_notes",
  "get_midi_note_insertion_context",
  "insert_midi_notes",
]);

export function isClipEditTool(name) {
  return TOOLS.has(name);
}

export async function callClipEditTool(ctx, name, args) {
  if (name === 'crop_midi_clip') {
    requireExpectedState(args);
    const before = await ctx.bridge.request('get_midi_crop_context', {trackId:args.trackId,clipId:args.clipId});
    assertExpectedState(args,before);
    const region = before.selectedRegion;
    if (before.trackId !== args.trackId || before.clipId !== args.clipId || typeof before.identityToken !== 'string' || !before.identityToken ||
        before.cropSupported !== true || !Array.isArray(before.notes) || !before.clipTiming ||
        !region || typeof region.fromLoop !== 'boolean' || !Number.isFinite(region.startBeats) || !Number.isFinite(region.endBeats) || region.startBeats < 0 || region.endBeats <= region.startBeats ||
        ['frozen','clipRecording','clipOverdubbing','pendingLaunch','arrangementRecord','sessionRecord','countingIn'].some(k=>before.editContext?.[k]!==false))
      throw Error('resolve native MIDI crop interval, identity, complete notes, modification support and edit context');
    return confirmedMutation(ctx.bridge, ctx.confirmations, {method:'crop_midi_clip',trackId:args.trackId,clipId:args.clipId,
      expectedStateVersion:args.expectedStateVersion,before,
      warning:'Native crop can retain pre-loop pickup material, shorten crossing notes, select the target clip, discard notes/expression/envelopes, shift clip-beat coordinates and change note IDs. It uses the observed loop or marker interval; it is not a note-selection crop. Preserve the original through a separate named copy by default. Inspect complete readback; no automatic rollback or replay.'},args);
  }
  if (name === 'set_midi_clip_markers') {
    requireExpectedState(args);
    const fields=['startBeats','endBeats'].filter(key=>args[key]!==undefined);
    if(!fields.length)throw Error('at least one MIDI start/end marker required');
    if(fields.some(key=>!Number.isFinite(args[key])||args[key]<0))throw Error('finite nonnegative clip-beat markers required');
    const before=await ctx.bridge.request('get_midi_clip_marker_context',{trackId:args.trackId,clipId:args.clipId});
    assertExpectedState(args,before);
    if(before.trackId!==args.trackId||before.clipId!==args.clipId||typeof before.identityToken!=='string'||!before.identityToken||before.markersSupported!==true||!Array.isArray(before.notes)||
      !before.clipTiming?.markers||['frozen','clipRecording','clipOverdubbing','pendingLaunch','arrangementRecord','sessionRecord','countingIn'].some(key=>before.editContext?.[key]!==false))
      throw Error('resolve native MIDI markers, identity, complete notes and recording/frozen/pending-launch context');
    if(before.clipTiming.loop?.enabled!==true)throw Error('MIDI marker edits require a loop-enabled clip; use separately scoped clip timing for finite phrases');
    const markers={startBeats:args.startBeats??before.clipTiming.markers.startBeats,endBeats:args.endBeats??before.clipTiming.markers.endBeats};
    if(!Number.isFinite(markers.startBeats)||!Number.isFinite(markers.endBeats)||markers.startBeats<0||markers.endBeats<=markers.startBeats)throw Error('increasing clip-beat marker range required');
    return confirmedMutation(ctx.bridge, ctx.confirmations, {method:'set_midi_clip_markers',trackId:args.trackId,clipId:args.clipId,expectedStateVersion:args.expectedStateVersion,before,markers,
      warning:'Changes playback bounds only; stored notes remain, including material outside the markers. Loop settings are preserved. Partial writes require inspection without automatic rollback or replay; hidden expression is not verified. Continued playback does not prove a seamless or equivalent audible phrase.'},args);
  }
  if (name === "duplicate_clip") return duplicateClip(ctx, args);
  if (name === "delete_clip") return deleteClip(ctx, args);
  if (name === "duplicate_clip_loop") return duplicateClipLoop(ctx, args);
  if (name === "create_arrangement_midi_clip") return createArrangementMidiClip(ctx, args);
  if (name === "create_midi_clip") return createMidiClip(ctx, args);
  if (name === "create_scale_chord_progression_clip") return createScaleChordProgressionClip(ctx, args);
  if (name === "create_scale_bassline_clip") return createScaleBasslineClip(ctx, args);
  if (name === "create_scale_melody_clip") return createScaleMelodyClip(ctx, args);
  if (name === "create_drum_pattern_clip") return createDrumPatternClip(ctx, args);
  if (name === "edit_drum_pattern_clip") return editDrumPatternClip(ctx, args);
  if (name === "apply_drum_variation") return applyDrumVariation(ctx, args);
  if (name === "set_clip_parameter_envelope") return replaceClipParameterEnvelope(ctx.bridge,ctx.confirmations,args);
  if (name === "create_clip_parameter_envelope") return createClipParameterEnvelope(ctx.bridge,ctx.confirmations,args);
  if (name === "create_clip_mixer_envelope") return createClipMixerEnvelope(ctx.bridge,ctx.confirmations,args);
  if (name === "set_midi_note_properties") return setMidiNoteProperties(ctx, args);
  if (name === "correct_midi_clip_to_scale") return correctMidiClipToScale(ctx, args);
  if (name === "transform_midi_notes" && args.operation?.type === 'reverseTime') return reverseMidiPhrase(ctx.bridge,ctx.confirmations,args);
  if (name === "transform_midi_notes") return transformMidiNotes(ctx, args);
  if (['get_midi_note_removal_context','remove_midi_notes'].includes(name)) return midiNoteRemoval(ctx.bridge,ctx.confirmations,name,args);
  if (['get_midi_note_insertion_context','insert_midi_notes'].includes(name)) return midiInsertion(ctx.bridge,ctx.confirmations,name,args);
  throw new Error(`unknown tool ${name}`);
}
