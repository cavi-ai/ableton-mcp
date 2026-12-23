import { confirmedMutation, consumeConfirmation, issueGuarded, observeDevice, requireExpectedState } from "./tool-write-helpers.mjs";
import { assertExpectedState } from "./bridge-protocol.mjs";
import { realpath, stat } from "node:fs/promises";
import { createReadStream } from "node:fs";
import { createHash } from "node:crypto";
import { isAbsolute, relative, sep, dirname } from "node:path";
import { analyzeAudioFile } from "./audio-analysis.mjs";
import { planClipPitchAdjustment } from "./audio-tuning.mjs";

function summarizeWarpMarkerChanges(before, after) {
  const previous = before.warpMarkers?.markers, current = after.warpMarkers?.markers;
  if (!Array.isArray(previous) || !Array.isArray(current)) throw new Error("audio quantization readback lacks warp markers");
  const bySampleTime = new Map();
  for (const marker of previous) {
    const matches = bySampleTime.get(marker.sampleTime) ?? [];
    matches.push(marker);
    bySampleTime.set(marker.sampleTime, matches);
  }
  let retainedCount = 0, insertedCount = 0;
  const shifts = [];
  for (const marker of current) {
    const matches = bySampleTime.get(marker.sampleTime);
    if (!matches?.length) {
      insertedCount++;
      continue;
    }
    const prior = matches.shift();
    retainedCount++;
    shifts.push({ sampleTime: marker.sampleTime, beforeBeatTime: prior.beatTime,
      afterBeatTime: marker.beatTime, deltaBeats: marker.beatTime - prior.beatTime });
  }
  shifts.sort((a, b) => Math.abs(b.deltaBeats) - Math.abs(a.deltaBeats));
  return { beforeCount: previous.length, afterCount: current.length, retainedCount, insertedCount,
    removedCount: previous.length - retainedCount,
    maxAbsRetainedBeatShift: shifts.length ? Math.abs(shifts[0].deltaBeats) : null,
    largestRetainedBeatShifts: shifts.slice(0, 8) };
}

function normalizeChoice(value, field, choices) {
  const choice = typeof value === "string"
    ? choices.find((item) => item.name === value)
    : choices.find((item) => item.value === value);
  if (!choice) throw new Error(`${field} must be one of: ${choices.map(({ name }) => name).join(", ")}`);
  return choice.value;
}

function finiteRange(value, field, min, max) {
  const number = Number(value);
  if (!Number.isFinite(number) || number < min || number > max) throw new Error(`${field} must be from ${min} to ${max}`);
  return number;
}

async function audioImportSource(path) {
  if(typeof path!=='string'||!isAbsolute(path))throw Error('sourcePath must be an absolute local audio-file path');
  const sourcePath=await realpath(path),source=await stat(sourcePath,{bigint:true});
  if(!source.isFile())throw Error('sourcePath must reference a regular file');
  return {sourcePath,sourceFile:{size:String(source.size),mtimeNs:String(source.mtimeNs),device:String(source.dev),inode:String(source.ino)}};
}

async function addAudioWarpMarker(ctx, args) {
  requireExpectedState(args);
  const before = await ctx.bridge.request("get_audio_clip_state", { trackId: args.trackId, clipId: args.clipId });
  assertExpectedState(args, before);
  if (!before.warping || !before.warpMarkers?.supported) throw new Error("warped audio marker API required");
  if (!Number.isFinite(args.beatTime)) throw new Error("marker beat time must be a finite number");
  if (before.warpMarkers.markers.some(marker => marker.beatTime === args.beatTime)) throw new Error("warp marker already exists at beat time");
  const plan = { method: "add_audio_warp_marker", trackId: args.trackId, clipId: args.clipId,
    expectedStateVersion: args.expectedStateVersion, before, beatTime: args.beatTime };
  if (args.sampleTime !== undefined) {
    if (!Number.isFinite(args.sampleTime) || args.sampleTime < 0) throw new Error("sampleTime must be a finite nonnegative number");
    plan.sampleTime = args.sampleTime;
  }
  return confirmedMutation(ctx.bridge, ctx.confirmations, plan, args);
}

async function applyMonophonicAudioTuning(ctx, args) {
  requireExpectedState(args);
  if (!Number.isInteger(args.targetMidiNote) || args.targetMidiNote < 0 || args.targetMidiNote > 127)
    throw new Error("targetMidiNote must be a MIDI note from 0 to 127");
  const target = { trackId: args.trackId, clipId: args.clipId };
  const before = await ctx.bridge.request("get_audio_clip_state", target);
  assertExpectedState(args, before);
  if (before.clipId !== args.clipId || typeof before.source?.path !== "string" || !before.source.path)
    throw new Error("exact audio clip source is unavailable");
  const first = await analyzeAudioFile(before.source.path, { startSeconds: 0, durationSeconds: 60,
    targetMidiNote: args.targetMidiNote, channelIndex: 0 });
  if (first.durationSeconds - first.window.durationSeconds > 0.001)
    throw new Error("full-source tuning supports audio files of at most 60 seconds");
  if (![1, 2].includes(first.channels)) throw new Error("full-source tuning requires mono or stereo audio");
  const analyses = [first];
  if (first.channels === 2) analyses.push(await analyzeAudioFile(before.source.path, {
    startSeconds: 0, durationSeconds: 60, targetMidiNote: args.targetMidiNote, channelIndex: 1 }));
  const adjustments = analyses.map(result => planClipPitchAdjustment(result.tuningMeasurement, before.pitch));
  if (adjustments.some(adjustment => !adjustment.eligible))
    throw new Error("full-source tuning requires stable monophonic pitch in every channel");
  const cents = analyses.map(result => result.tuningMeasurement.medianCentsFromTarget);
  if (Math.max(...cents) - Math.min(...cents) > 15)
    throw new Error("stereo channels disagree on the source fundamental");
  const shiftCents = Math.round(-cents.reduce((sum, value) => sum + value, 0) / cents.length);
  const coarse = Math.round(shiftCents / 100) || 0, fine = shiftCents - coarse * 100;
  if (coarse < -48 || coarse > 48 || fine < -50 || fine > 50)
    throw new Error("measured tuning offset is outside Live clip pitch range");
  if (before.pitch.coarse === coarse && before.pitch.fine === fine)
    throw new Error("audio clip already has the proposed whole-source tuning offset");
  const hash = createHash("sha256");
  for await (const chunk of createReadStream(first.sourcePath)) hash.update(chunk);
  const sourceSha256 = hash.digest("hex");
  const after = await ctx.bridge.request("get_audio_clip_state", target);
  if (JSON.stringify(before) !== JSON.stringify(after))
    throw new Error("audio clip changed during full-source tuning analysis; retry");
  const plan = { method: "set_audio_clip_state", operation: "apply_monophonic_audio_tuning",
    ...target, expectedStateVersion: args.expectedStateVersion, before,
    measurement: { sourcePath: first.sourcePath, sourceSha256, targetMidiNote: args.targetMidiNote,
      durationSeconds: first.durationSeconds,
      channels: analyses.map((result, channelIndex) => ({ channelIndex,
        medianCentsFromTarget: result.tuningMeasurement.medianCentsFromTarget,
        measuredFrameFraction: result.tuningMeasurement.measuredFrameFraction,
        maximumSpreadCents: result.tuningMeasurement.wholeClipTuningProposal.maximumSpreadCents })) },
    changes: { pitchCoarse: { previous: before.pitch.coarse, value: coarse },
      pitchFine: { previous: before.pitch.fine, value: fine } },
    limitation: "Whole-clip pitch offset from stable full-source periodicity, not note-level vocal correction or audible validation. Warp, envelopes and downstream devices may affect the heard result." };
  const issued = issueGuarded(ctx.confirmations, plan, args);
  if (issued) return issued;
  const observed = await ctx.bridge.request("set_audio_clip_state", plan);
  if (observed.stateVersion !== args.expectedStateVersion + 1 || observed.trackId !== args.trackId ||
      observed.clipId !== args.clipId || observed.pitch?.coarse !== coarse || observed.pitch?.fine !== fine)
    throw new Error("audio tuning readback does not match the confirmed plan");
  return { dryRun: false, requested: plan, observed, timestamp: new Date().toISOString() };
}

async function createArrangementAudioClip(ctx, args) {
  requireExpectedState(args);
  const startBeats=finiteRange(args.startBeats,'startBeats',0,1576800);
  if(typeof args.name!=='string'||!args.name.trim()||args.name.length>128||/[\x00-\x1f\x7f]/u.test(args.name))throw Error('explicit name of 1 to 128 characters without controls required');
  const source=await audioImportSource(args.sourcePath),ids={trackId:args.trackId,startBeats};
  const before=await ctx.bridge.request('get_arrangement_audio_import_target',ids);assertExpectedState(args,before);
  if(!before.identityToken||before.startBeats!==startBeats)throw Error('updated native Arrangement audio import context required');
  return confirmedMutation(ctx.bridge, ctx.confirmations, {method:'create_arrangement_audio_clip',...ids,...source,name:args.name,expectedStateVersion:args.expectedStateVersion,before},args);
}

async function createAudioClip(ctx, args) {
  requireExpectedState(args);
  const {sourcePath,sourceFile}=await audioImportSource(args.sourcePath);
  const observed = await ctx.bridge.request("list_clips", { trackId: args.trackId });
  assertExpectedState(args, observed);
  const slot = observed.clips.find(({ id }) => id === args.clipId);
  if (!slot) throw new Error(`unknown clip slot ${args.clipId}`);
  if (slot.hasClip) throw new Error("clip slot already contains a clip");
  const plan = { method: "create_audio_clip", trackId: args.trackId, clipId: args.clipId,
    expectedStateVersion: args.expectedStateVersion, sourcePath, sourceFile };
  if (args.name !== undefined) plan.name = args.name;
  return confirmedMutation(ctx.bridge, ctx.confirmations, plan, args);
}

async function cropAudioClip(ctx, args) {
  requireExpectedState(args);
  const before = await ctx.bridge.request("get_audio_clip_state", { trackId: args.trackId, clipId: args.clipId });
  assertExpectedState(args, before);
  if (!before.loop || !before.markers) throw new Error("native audio crop interval unavailable");
  const fromLoop = before.loop.enabled;
  const region = fromLoop ? before.loop : before.markers;
  if (!["beats", "seconds"].includes(region.unit)) throw new Error("unknown audio crop units");
  const suffix = region.unit === "beats" ? "Beats" : "Seconds";
  const start = region[`start${suffix}`], end = region[`end${suffix}`];
  if (!Number.isFinite(start) || !Number.isFinite(end) || end <= start) throw new Error("invalid audio crop interval");
  return confirmedMutation(ctx.bridge, ctx.confirmations, { method: "crop_audio_clip", trackId: args.trackId, clipId: args.clipId,
    expectedStateVersion: args.expectedStateVersion, before,
    selectedRegion: { unit: region.unit, start, end, fromLoop } }, args);
}

async function moveAudioWarpMarker(ctx, args) {
  requireExpectedState(args);
  const before = await ctx.bridge.request("get_audio_clip_state", { trackId: args.trackId, clipId: args.clipId });
  assertExpectedState(args, before);
  if (!before.warping || !before.warpMarkers?.supported) throw new Error("warped audio marker API required");
  const beatTime = args.beatTime, targetBeatTime = args.targetBeatTime;
  if (!Number.isFinite(beatTime) || !Number.isFinite(targetBeatTime)) throw new Error("marker beat times must be finite numbers");
  const markers = before.warpMarkers.markers;
  const index = markers.findIndex(marker => marker.beatTime === beatTime);
  if (index < 0 || index === markers.length - 1) throw new Error("unknown or hidden terminal warp marker");
  if ((index > 0 && targetBeatTime <= markers[index - 1].beatTime) || (index < markers.length - 2 && targetBeatTime >= markers[index + 1].beatTime)) {
    throw new Error("warp marker cannot cross or overlap a neighbor");
  }
  if (beatTime === targetBeatTime) throw new Error("warp marker movement must change beat time");
  return confirmedMutation(ctx.bridge, ctx.confirmations, { method: "move_audio_warp_marker", trackId: args.trackId, clipId: args.clipId,
    expectedStateVersion: args.expectedStateVersion, before, beatTime, targetBeatTime }, args);
}

async function quantizeAudioClip(ctx, args) {
  requireExpectedState(args);
  const before = await ctx.bridge.request("get_audio_clip_state", { trackId: args.trackId, clipId: args.clipId });
  assertExpectedState(args, before);
  if (!before.warping || !before.warpMarkers?.supported) throw new Error("warped audio marker API required");
  if (!["1_4", "1_8", "1_8_triplet", "1_8_and_triplet", "1_16", "1_16_triplet", "1_16_and_triplet", "1_32"].includes(args.grid)) {
    throw new Error("unsupported audio quantization grid");
  }
  const amount = finiteRange(args.amount, "amount", 0, 1);
  const context = await ctx.bridge.request("get_song_musical_context", {});
  assertExpectedState({ expectedStateVersion: args.expectedStateVersion }, context);
  const beforeSwingAmount = finiteRange(context.groove?.swingAmount, "observed swing amount", 0, 1);
  const result = await confirmedMutation(ctx.bridge, ctx.confirmations, { method: "quantize_audio_clip", trackId: args.trackId, clipId: args.clipId,
    expectedStateVersion: args.expectedStateVersion, before, beforeSwingAmount, grid: args.grid, amount,
    impactWarning: "Live quantization may insert many warp markers and move existing source start/end anchors. Duplicate the clip first when the original edit must be preserved; inspect warpMarkerChanges after applying." }, args);
  if (result.dryRun) return result;
  return { ...result, warpMarkerChanges: summarizeWarpMarkerChanges(before, result.observed) };
}

async function removeAudioWarpMarker(ctx, args) {
  requireExpectedState(args);
  const before = await ctx.bridge.request("get_audio_clip_state", { trackId: args.trackId, clipId: args.clipId });
  assertExpectedState(args, before);
  if (!before.warping || !before.warpMarkers?.supported) throw new Error("warped audio marker API required");
  if (!Number.isFinite(args.beatTime)) throw new Error("marker beat time must be a finite number");
  const markers = before.warpMarkers.markers;
  const index = markers.findIndex(marker => marker.beatTime === args.beatTime);
  if (index < 0 || index === markers.length - 1) throw new Error("unknown or hidden terminal warp marker");
  return confirmedMutation(ctx.bridge, ctx.confirmations, { method: "remove_audio_warp_marker", trackId: args.trackId, clipId: args.clipId,
    expectedStateVersion: args.expectedStateVersion, before, beatTime: args.beatTime }, args);
}

async function setAudioClipState(ctx, args) {
  requireExpectedState(args);
  const observed = await ctx.bridge.request("get_audio_clip_state", { trackId: args.trackId, clipId: args.clipId });
  assertExpectedState(args, observed);
  const changes = {};
  if (args.gain !== undefined) {
    const requested = Number(args.gain);
    if (!Number.isFinite(requested)) throw new Error("gain must be finite");
    changes.gain = { previous: observed.gain.value, requested, value: Math.max(observed.gain.min, Math.min(observed.gain.max, requested)) };
  }
  for (const [argument, field, min, max] of [
    ["pitchCoarse", "coarse", -48, 48], ["pitchFine", "fine", -50, 50]
  ]) {
    if (args[argument] === undefined) continue;
    const value = Number(args[argument]);
    if (!Number.isInteger(value) || value < min || value > max) throw new Error(`${argument} must be an integer from ${min} to ${max}`);
    changes[argument] = { previous: observed.pitch[field], value };
  }
  if (args.warping !== undefined) {
    if (typeof args.warping !== "boolean") throw new Error("warping must be boolean");
    changes.warping = { previous: observed.warping, value: args.warping };
  }
  if (args.warpMode !== undefined) changes.warpMode = {
    previous: observed.warpMode.value,
    value: normalizeChoice(args.warpMode, "warpMode", observed.warpMode.choices)
  };
  const markerKeys = ["startMarkerBeats", "endMarkerBeats", "startMarkerSeconds", "endMarkerSeconds"];
  const requested = markerKeys.filter((key) => args[key] !== undefined);
  let markerBounds;
  if (requested.length) {
    const suffix = observed.warping ? "Beats" : "Seconds";
    const startKey = `startMarker${suffix}`, endKey = `endMarker${suffix}`;
    if (args.warping !== undefined || requested.some((key) => key !== startKey && key !== endKey)) {
      throw new Error("marker units must match current warping; change warping separately");
    }
    if (!observed.warping && (observed.loop?.enabled !== false || observed.loop.unit !== 'seconds' ||
        observed.markers?.unit !== 'seconds' || observed.markers.startSeconds !== observed.loop.startSeconds ||
        observed.markers.endSeconds !== observed.loop.endSeconds)) throw new Error('updated native unwarped playback range required; reload the packaged bridge');
    const start = args[startKey] === undefined ? observed.markers[`start${suffix}`] : finiteRange(args[startKey], startKey, 0, Number.MAX_SAFE_INTEGER);
    const end = args[endKey] === undefined ? observed.markers[`end${suffix}`] : finiteRange(args[endKey], endKey, 0, Number.MAX_SAFE_INTEGER);
    if (!Number.isFinite(start) || !Number.isFinite(end) || end <= start) throw new Error(`${endKey} must be greater than ${startKey}`);
    if (args[startKey] !== undefined) changes[startKey] = { previous: observed.markers[`start${suffix}`], value: start };
    if (args[endKey] !== undefined) changes[endKey] = { previous: observed.markers[`end${suffix}`], value: end };
    markerBounds = {suffix,start,end,warping:observed.warping};
  }
  if (!Object.keys(changes).length) throw new Error("at least one audio clip change is required");
  const result = await confirmedMutation(ctx.bridge, ctx.confirmations, {
    method: "set_audio_clip_state", trackId: args.trackId, clipId: args.clipId,
    expectedStateVersion: args.expectedStateVersion, before: observed, changes
  }, args);
  if (!markerBounds || result.dryRun) return result;
  const scope = 'separate native playback bounds readback; other edits, file bytes and hidden state are not verified';
  try {
    const readback = await ctx.bridge.request('get_audio_clip_state',{trackId:args.trackId,clipId:args.clipId}),mismatches=[];
    for (const [key,value] of [['trackId',args.trackId],['clipId',args.clipId],['stateVersion',args.expectedStateVersion+1],['warping',markerBounds.warping]])
      if (readback[key] !== value) mismatches.push(key);
    for (const [edge,value] of [['start',markerBounds.start],['end',markerBounds.end]]) {
      if (readback.markers?.[`${edge}${markerBounds.suffix}`] !== value ||
          (!markerBounds.warping && (readback.loop?.enabled !== false || readback.loop.unit !== 'seconds' || readback.loop[`${edge}Seconds`] !== value)))
        mismatches.push(`${edge}Marker${markerBounds.suffix}`);
    }
    if (readback.markers?.unit !== (markerBounds.warping?'beats':'seconds')) mismatches.push('markerUnits');
    return {...result,immediateObserved:result.observed,observed:readback,
      verification:{markerBoundsConfirmed:mismatches.length===0,mismatches,
        warpMarkersChanged:JSON.stringify(readback.warpMarkers)!==JSON.stringify(observed.warpMarkers),
        arrangementContextChanged:JSON.stringify(readback.timeline)!==JSON.stringify(observed.timeline),scope}};
  } catch (error) {
    return {...result,verification:{markerBoundsConfirmed:false,mismatches:['readback'],error:String(error.message||error).slice(0,600),scope}};
  }
}

const TOOLS = new Set([
  "set_audio_clip_state",
  "apply_monophonic_audio_tuning",
  "move_audio_warp_marker",
  "remove_audio_warp_marker",
  "add_audio_warp_marker",
  "quantize_audio_clip",
  "crop_audio_clip",
  "create_arrangement_audio_clip",
  "create_audio_clip",
]);

export function isAudioClipTool(name) {
  return TOOLS.has(name);
}

export async function callAudioClipTool(ctx, name, args) {
  if (name === "set_audio_clip_state") return setAudioClipState(ctx, args);
  if (name === "apply_monophonic_audio_tuning") return applyMonophonicAudioTuning(ctx, args);
  if (name === "move_audio_warp_marker") return moveAudioWarpMarker(ctx, args);
  if (name === "remove_audio_warp_marker") return removeAudioWarpMarker(ctx, args);
  if (name === "add_audio_warp_marker") return addAudioWarpMarker(ctx, args);
  if (name === "quantize_audio_clip") return quantizeAudioClip(ctx, args);
  if (name === "crop_audio_clip") return cropAudioClip(ctx, args);
  if (name === "create_arrangement_audio_clip") return createArrangementAudioClip(ctx, args);
  if (name === "create_audio_clip") return createAudioClip(ctx, args);
  throw new Error(`unknown tool ${name}`);
}
