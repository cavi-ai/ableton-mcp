import { confirmedMutation, consumeConfirmation, issueGuarded, observeDevice, requireExpectedState } from "./tool-write-helpers.mjs";
import {jumpToCuePoint} from './cue-jump.mjs';
import {seekTransport} from './transport-seek.mjs';
import {isDeepStrictEqual} from 'node:util';
import {recordingSetup} from "./recording-setup.mjs";
import { assertExpectedState } from "./bridge-protocol.mjs";
import {removeClipGroove} from "./clip-groove-removal.mjs";
import { enrichSongScaleContext, getLiveScaleReference, listLiveScaleReferences } from "./live-scale-reference.mjs";

function normalizeChoice(value, field, choices) {
  const choice = typeof value === "string"
    ? choices.find((item) => item.name === value)
    : choices.find((item) => item.value === value);
  if (!choice) throw new Error(`${field} must be one of: ${choices.map(({ name }) => name).join(", ")}`);
  return choice.value;
}

function normalizeSignature(value, field) {
  if (value === undefined) return undefined;
  const numerator = Number(value.numerator);
  const denominator = Number(value.denominator);
  if (!Number.isInteger(numerator) || numerator < 1 || numerator > 99) throw new Error(`${field}.numerator must be an integer from 1 to 99`);
  if (![1, 2, 4, 8, 16].includes(denominator)) throw new Error(`${field}.denominator must be 1, 2, 4, 8, or 16`);
  return { numerator, denominator };
}

function finiteRange(value, field, min, max) {
  const number = Number(value);
  if (!Number.isFinite(number) || number < min || number > max) throw new Error(`${field} must be from ${min} to ${max}`);
  return number;
}

function sessionName(value) {
  if (typeof value !== "string" || !value.trim()) throw new Error("name must be a non-empty string");
  if (value.length > 255) throw new Error("name must be 255 characters or fewer");
  return value.trim();
}

function optionalBoolean(value, field) {
  if (value === undefined) return undefined;
  if (typeof value !== "boolean") throw new Error(`${field} must be boolean`);
  return value;
}

async function arrangementCuePointMutation(ctx, method, args) {
  requireExpectedState(args);
  const observed = await ctx.bridge.request("list_arrangement_cue_points", {});
  assertExpectedState(args, observed);
  const plan = { method, expectedStateVersion: args.expectedStateVersion, before: observed };
  if (method === "create_arrangement_cue_point") {
    plan.timeBeats = finiteRange(args.timeBeats, "timeBeats", 0, Number.MAX_SAFE_INTEGER);
    if (typeof args.name !== "string" || !args.name.trim()) throw new Error("name must be a non-empty string");
    plan.name = args.name.trim();
  } else {
    const cuePoint = observed.cuePoints.find(({ id }) => id === args.cuePointId);
    if (!cuePoint) throw new Error(`unknown cue point ${args.cuePointId}`);
    plan.cuePointId = args.cuePointId;
    plan.beforeCuePoint = cuePoint;
    if (method === "rename_arrangement_cue_point") {
      if (typeof args.name !== "string" || !args.name.trim()) throw new Error("name must be a non-empty string");
      plan.name = args.name.trim();
    }
  }
  return confirmedMutation(ctx.bridge, ctx.confirmations, plan, args);
}

async function captureMidiSession(ctx, args) {
  requireExpectedState(args);
  const before = await ctx.bridge.request("get_midi_capture_context", {});
  assertExpectedState(args, before);
  if (before.available !== true) throw new Error("no MIDI material is available to capture");
  if (before.overdubClipIds?.length && args.allowExistingClipChanges !== true)
    throw new Error("Capture MIDI may change a playing Session clip; explicit existing-clip scope required");
  return confirmedMutation(ctx.bridge, ctx.confirmations, {method:"capture_midi_session",destination:"session",
    expectedStateVersion:args.expectedStateVersion,before,allowExistingClipChanges:args.allowExistingClipChanges??false,
    warning:"Global capture of Live's current hidden MIDI buffer across armed/monitored tracks; not selected-track capture. May start playback, add scenes, change tempo or rebuild playing clips, including note IDs, repeated content and loop markers. Existing edits may fall outside the resulting loop. Buffer contents and the moving playhead are not reserved by this plan."},args);
}

async function createGroove(ctx, args) {
  requireExpectedState(args);
  const observed = await ctx.bridge.request("get_song_musical_context", {});
  assertExpectedState(args, observed);
  const plan = { method: "create_groove", expectedStateVersion: args.expectedStateVersion, before: observed };
  if (args.name !== undefined) plan.name = sessionName(args.name);
  return confirmedMutation(ctx.bridge, ctx.confirmations, plan, args);
}

async function setClipTiming(ctx, args) {
  if (args.grooveId === null) return removeClipGroove(ctx.bridge, ctx.confirmations, ctx.grooveRemovalHost, args);
  requireExpectedState(args);
  const observed = await ctx.bridge.request("get_clip_timing", { trackId: args.trackId, clipId: args.clipId });
  assertExpectedState(args, observed);
  const changes = {};
  let launchEditContext;
  let muteEditContext;
  if (args.launchMode !== undefined) {
    if (observed.location !== "session" || observed.launchMode?.supported !== true) throw new Error("Session clip launch mode is unavailable");
    changes.launchMode = normalizeChoice(args.launchMode, "launchMode", observed.launchMode.choices);
    launchEditContext = await ctx.bridge.request("get_clip_launch_edit_context", {trackId:args.trackId,clipId:args.clipId});
    assertExpectedState(args, launchEditContext);
    if (!launchEditContext.identityToken || launchEditContext.trackId !== args.trackId || launchEditContext.clipId !== args.clipId ||
        launchEditContext.launchMode !== observed.launchMode.value) throw new Error("updated native clip launch context required");
  }
  if (args.loop !== undefined) {
    if (observed.loop.unit === "seconds" && (args.loop.startBeats !== undefined || args.loop.endBeats !== undefined)) {
      throw new Error("beat-based loop positions cannot be applied to unwarped audio");
    }
    const loop = {};
    if (args.loop.enabled !== undefined) {
      if (typeof args.loop.enabled !== "boolean") throw new Error("loop.enabled must be boolean");
      if(observed.loop.unit==='seconds'&&args.loop.enabled)throw Error('unwarped audio cannot loop; do not enable warping implicitly');
      loop.enabled = args.loop.enabled;
    }
    const seconds = observed.loop.unit === "seconds";
    if (!seconds && (args.loop.startSeconds !== undefined || args.loop.endSeconds !== undefined)) throw new Error("seconds-based loop positions require unwarped audio");
    const startKey = seconds ? "startSeconds" : "startBeats";
    const endKey = seconds ? "endSeconds" : "endBeats";
    const start = args.loop[startKey] === undefined ? observed.loop[startKey] : finiteRange(args.loop[startKey], `loop.${startKey}`, 0, Number.MAX_SAFE_INTEGER);
    const end = args.loop[endKey] === undefined ? observed.loop[endKey] : finiteRange(args.loop[endKey], `loop.${endKey}`, 0, Number.MAX_SAFE_INTEGER);
    if (end <= start) throw new Error(`loop.${endKey} must be greater than loop.${startKey}`);
    if (args.loop[startKey] !== undefined) loop[startKey] = start;
    if (args.loop[endKey] !== undefined) loop[endKey] = end;
    if(loop.enabled!==undefined&&loop.enabled!==observed.loop.enabled){loop[startKey]=start;loop[endKey]=end;}
    if (Object.keys(loop).length) changes.loop = loop;
  }
  const signature = normalizeSignature(args.timeSignature, "timeSignature");
  if (signature) changes.timeSignature = signature;
  if (args.launchQuantization !== undefined) changes.launchQuantization = normalizeChoice(
    args.launchQuantization, "launchQuantization", observed.launchQuantization.choices
  );
  if (args.launchLegato !== undefined) {
    if (typeof args.launchLegato !== "boolean") throw new Error("launchLegato must be boolean");
    if (observed.launchLegato?.supported !== true) throw new Error("clip launch Legato is unavailable");
    changes.launchLegato = args.launchLegato;
  }
  if (args.mute !== undefined) {
    if (typeof args.mute !== "boolean") throw new Error("mute must be boolean");
    if (observed.mute?.supported !== true) throw new Error("clip mute is unavailable");
    changes.mute = args.mute;
    muteEditContext = await ctx.bridge.request("get_clip_mute_edit_context", {trackId:args.trackId,clipId:args.clipId});
    assertExpectedState(args, muteEditContext);
    if (typeof muteEditContext.identityToken !== 'string' || !muteEditContext.identityToken ||
        muteEditContext.trackId !== args.trackId || muteEditContext.clipId !== args.clipId ||
        muteEditContext.muted !== observed.mute.enabled) throw new Error('updated native clip mute context required');
  }
  if (args.editorGrid !== undefined) {
    if (!args.editorGrid || typeof args.editorGrid !== "object" || Array.isArray(args.editorGrid)) throw new Error("editorGrid must be an object");
    const editorGrid = {};
    if (args.editorGrid.quantization !== undefined) editorGrid.quantization = normalizeChoice(
      args.editorGrid.quantization, "editorGrid.quantization", observed.editorGrid.quantization.choices
    );
    if (args.editorGrid.isTriplet !== undefined) {
      if (typeof args.editorGrid.isTriplet !== "boolean") throw new Error("editorGrid.isTriplet must be boolean");
      editorGrid.isTriplet = args.editorGrid.isTriplet;
    }
    if (!Object.keys(editorGrid).length) throw new Error("editorGrid requires quantization or isTriplet");
    changes.editorGrid = editorGrid;
  }
  if (args.grooveId !== undefined) {
    if (args.grooveId !== null && typeof args.grooveId !== "string") throw new Error("grooveId must identify an available groove or be null");
    if (args.grooveId !== null && !observed.availableGrooves.some(({ id }) => id === args.grooveId)) throw new Error(`unknown groove ${args.grooveId}`);
    changes.grooveId = args.grooveId;
  }
  if (!Object.keys(changes).length) throw new Error("at least one clip timing change is required");
  let loopEditContext;
  if (changes.loop) {
    loopEditContext=await ctx.bridge.request('get_clip_loop_edit_context',{trackId:args.trackId,clipId:args.clipId,changes});
    assertExpectedState(args,loopEditContext);
    if(loopEditContext.trackId!==args.trackId||loopEditContext.clipId!==args.clipId||!loopEditContext.identityToken||
       !isDeepStrictEqual(loopEditContext.clipTiming,observed)||!loopEditContext.material||
       ['frozen','clipRecording','clipOverdubbing','pendingLaunch','arrangementRecord','sessionRecord','countingIn'].some(k=>loopEditContext.editContext?.[k]!==false))
      throw Error('updated native clip loop identity, material and safe recording/frozen/pending-launch context required');
  }
  return confirmedMutation(ctx.bridge, ctx.confirmations, {
    method: "set_clip_timing", trackId: args.trackId, clipId: args.clipId,
    expectedStateVersion: args.expectedStateVersion, before: observed, changes,
    ...(launchEditContext ? {launchEditContext} : {}),
    ...(muteEditContext ? {muteEditContext} : {}),
    ...(loopEditContext ? {loopEditContext,warning:'Loop edits can change playback markers; nonlooped Arrangement bounds can resize the occurrence. Unsafe intermediate overlap refuses. Inspect requestedChangesVerified, markersChanged, arrangementSpanChanged, actual timing and partial results. No automatic rollback or replay; stored notes do not prove audible equivalence.'} : {})
  }, args);
}

async function setGroove(ctx, args) {
  requireExpectedState(args);
  const before = await ctx.bridge.request("get_song_musical_context", {});
  assertExpectedState(args, before);
  const groove = before.groove.pool.find(item => item.id === args.grooveId);
  if (!groove) throw new Error(`unknown groove ${args.grooveId}`);
  const changes = {};
  if (args.baseGrid !== undefined) {
    const matches = (groove.baseGrid?.choices ?? []).filter(choice => choice.name === args.baseGrid || choice.value === args.baseGrid);
    if (matches.length !== 1) throw new Error("unknown groove base grid or native choices unavailable");
    changes.baseGrid = { previous: { value: groove.baseGrid.value, name: groove.baseGrid.name }, value: matches[0] };
  }
  for (const key of ["timingAmount", "quantizationAmount", "randomAmount", "velocityAmount"]) {
    if (args[key] !== undefined) changes[key] = { previous: groove[key], value: finiteRange(args[key], key, key === "velocityAmount" ? -100 : 0, 100) };
  }
  if (args.name !== undefined) {
    if (typeof args.name !== "string" || !args.name.trim()) throw new Error("groove name must be a non-empty string");
    changes.name = { previous: groove.name, value: args.name };
  }
  if (!Object.keys(changes).length) throw new Error("at least one groove change is required");
  return confirmedMutation(ctx.bridge, ctx.confirmations, { method: "set_groove", expectedStateVersion: args.expectedStateVersion,
    grooveId: args.grooveId, before, changes }, args);
}

async function setSongMusicalContext(ctx, args) {
  requireExpectedState(args);
  const observed = await ctx.bridge.request("get_song_musical_context", {});
  assertExpectedState(args, observed);
  const changes = {};
  const signature = normalizeSignature(args.timeSignature, "timeSignature");
  if (signature) changes.timeSignature = signature;
  if (args.key !== undefined) {
    const key = {};
    if (args.key.rootNote !== undefined) {
      const rootNote = Number(args.key.rootNote);
      if (!Number.isInteger(rootNote) || rootNote < 0 || rootNote > 11) throw new Error("key.rootNote must be an integer from 0 to 11");
      key.rootNote = rootNote;
    }
    if (args.key.scaleName !== undefined) {
      if (typeof args.key.scaleName !== "string" || !args.key.scaleName.trim()) throw new Error("key.scaleName must be a non-empty string");
      getLiveScaleReference(args.key.scaleName, args.key.rootNote ?? observed.key.rootNote);
      key.scaleName = args.key.scaleName;
    }
    if (args.key.scaleMode !== undefined) {
      if (typeof args.key.scaleMode !== "boolean") throw new Error("key.scaleMode must be boolean");
      key.scaleMode = args.key.scaleMode;
    }
    if (Object.keys(key).length) changes.key = key;
  }
  if (args.quantization !== undefined) {
    const quantization = {};
    if (args.quantization.clipTrigger !== undefined) quantization.clipTrigger = normalizeChoice(
      args.quantization.clipTrigger, "quantization.clipTrigger", observed.quantization.clipTrigger.choices
    );
    if (args.quantization.midiRecording !== undefined) quantization.midiRecording = normalizeChoice(
      args.quantization.midiRecording, "quantization.midiRecording", observed.quantization.midiRecording.choices
    );
    if (Object.keys(quantization).length) changes.quantization = quantization;
  }
  if (args.groove !== undefined) {
    const groove = {};
    if (args.groove.amount !== undefined) groove.amount = finiteRange(args.groove.amount, "groove.amount", 0, 1.3125);
    if (args.groove.swingAmount !== undefined) groove.swingAmount = finiteRange(args.groove.swingAmount, "groove.swingAmount", 0, 1);
    if (Object.keys(groove).length) changes.groove = groove;
  }
  if (args.loop !== undefined) {
    const loop = {};
    if (args.loop.enabled !== undefined) {
      if (typeof args.loop.enabled !== "boolean") throw new Error("loop.enabled must be boolean");
      loop.enabled = args.loop.enabled;
    }
    if (args.loop.startBeats !== undefined) loop.startBeats = finiteRange(args.loop.startBeats, "loop.startBeats", 0, Number.MAX_SAFE_INTEGER);
    if (args.loop.lengthBeats !== undefined) loop.lengthBeats = finiteRange(args.loop.lengthBeats, "loop.lengthBeats", Number.EPSILON, Number.MAX_SAFE_INTEGER);
    if (Object.keys(loop).length) changes.loop = loop;
  }
  if (!Object.keys(changes).length) throw new Error("at least one musical context change is required");
  return confirmedMutation(ctx.bridge, ctx.confirmations, { method: "set_song_musical_context", expectedStateVersion: args.expectedStateVersion, before: observed, changes }, args);
}

async function setTransportContext(ctx, args) {
  requireExpectedState(args);
  const observed = await ctx.bridge.request("get_transport_context", {});
  assertExpectedState(args, observed);
  const changes = {};
  if (args.metronome !== undefined) {
    if (typeof args.metronome !== "boolean") throw new Error("metronome must be boolean");
    changes.metronome = { previous: observed.metronome, value: args.metronome };
  }
  if (args.countInDuration !== undefined) changes.countInDuration = {
    previous: observed.countInDuration.value,
    value: normalizeChoice(args.countInDuration, "countInDuration", observed.countInDuration.choices)
  };
  if (!Object.keys(changes).length) throw new Error("at least one transport context change is required");
  if (args.countInDuration!==undefined) return recordingSetup(ctx.bridge,ctx.confirmations,ctx.recordingSetupHost,args,{observed,changes});
  return confirmedMutation(ctx.bridge, ctx.confirmations, {
    method: "set_transport_context", expectedStateVersion: args.expectedStateVersion,
    before: observed, changes
  }, args);
}

async function setTransportRecordingContext(ctx, args) {
  requireExpectedState(args);
  const changes = {};
  if (args.currentSongTime !== undefined) changes.currentSongTime = finiteRange(args.currentSongTime, "currentSongTime", 0, Number.MAX_SAFE_INTEGER);
  const metronome = optionalBoolean(args.metronome, "metronome");
  const automationArm = optionalBoolean(args.automationArm, "automationArm");
  if (metronome !== undefined) changes.metronome = metronome;
  if (automationArm !== undefined) changes.automationArm = automationArm;
  for (const [group, fields] of Object.entries({
    arrangement: ["record", "overdub", "punchIn", "punchOut", "backToArranger"],
    session: ["record", "overdub"]
  })) {
    if (args[group] === undefined) continue;
    const values = {};
    for (const field of fields) {
      const value = optionalBoolean(args[group][field], `${group}.${field}`);
      if (value !== undefined) values[field] = value;
    }
    if (Object.keys(values).length) changes[group] = values;
  }
  if (!Object.keys(changes).length) throw new Error("at least one transport recording context change is required");
  if (changes.currentSongTime !== undefined) return seekTransport(ctx.bridge,ctx.confirmations,args,changes);
  const observed = await ctx.bridge.request("get_transport_recording_context", {});
  assertExpectedState(args, observed);
  const before = { ...observed };
  // Playback advances between planning, confirmation and native execution.
  if (observed.isPlaying === true && changes.currentSongTime === undefined) delete before.currentSongTime;
  const result = await confirmedMutation(ctx.bridge, ctx.confirmations, {
    method: "set_transport_recording_context", expectedStateVersion: args.expectedStateVersion,
    before, changes
  }, args);
  if (result.dryRun) return result;
  try {
    const readback = await ctx.bridge.request("get_transport_recording_context", {});
    const mismatches = [];
    if (readback.stateVersion !== result.observed.stateVersion) mismatches.push("stateVersion");
    for (const [key, value] of Object.entries(changes)) {
      if (key === "arrangement" || key === "session") {
        for (const [field, requested] of Object.entries(value)) {
          if (readback[key]?.[field] !== requested) mismatches.push(`${key}.${field}`);
        }
      } else if (readback[key] !== value) mismatches.push(key);
    }
    return { ...result, immediateObserved: result.observed, observed: readback,
      verification: { controlsConfirmed: mismatches.length === 0, mismatches,
        scope: "separate native control readback; recorded content is not verified" } };
  } catch (error) {
    return { ...result, verification: { controlsConfirmed: false, mismatches: ["readback"],
      readbackError: error.message, scope: "recorded content is not verified" } };
  }
}

const TOOLS = new Set([
  "set_song_musical_context",
  "set_groove",
  "create_groove",
  "set_transport_recording_context",
  "capture_midi_session",
  "jump_to_arrangement_cue_point",
  "create_arrangement_cue_point",
  "rename_arrangement_cue_point",
  "delete_arrangement_cue_point",
  "set_transport_context",
  "set_clip_timing",
  "seek_transport",
]);

export function isGrooveTransportTool(name) {
  return TOOLS.has(name);
}

export async function callGrooveTransportTool(ctx, name, args) {
  if (name === "set_song_musical_context") return setSongMusicalContext(ctx, args);
  if (name === "set_groove") return setGroove(ctx, args);
  if (name === "create_groove") return createGroove(ctx, args);
  if (name === "set_transport_recording_context") return setTransportRecordingContext(ctx, args);
  if (name === "capture_midi_session") return captureMidiSession(ctx, args);
  if (name === "jump_to_arrangement_cue_point") return jumpToCuePoint(ctx.bridge, ctx.confirmations, args);
  if (["create_arrangement_cue_point", "rename_arrangement_cue_point", "delete_arrangement_cue_point"].includes(name)) {
    return arrangementCuePointMutation(ctx, name, args);
  }
  if (name === "set_transport_context") return setTransportContext(ctx, args);
  if (name === "set_clip_timing") return setClipTiming(ctx, args);
  throw new Error(`unknown tool ${name}`);
}
