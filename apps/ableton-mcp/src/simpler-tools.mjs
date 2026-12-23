import { realpath, stat } from "node:fs/promises";
import { isAbsolute } from "node:path";
import { assertExpectedState } from "./bridge-protocol.mjs";
import { confirmedMutation, requireExpectedState } from "./tool-write-helpers.mjs";

const SIMPLER_TOOLS = new Set([
  "get_simpler_sample_state",
  "load_simpler_sample",
  "set_simpler_sample_region",
  "set_simpler_manual_slices",
]);

function assertInactiveSimpler(before) {
  const row=before.track, recording=before.recording;
  if (before.multiSampleMode !== false || row.frozen !== false || row.armed !== false || ![1,2].includes(row.monitoring) ||
    !Number.isInteger(row.firedSlotIndex) || row.firedSlotIndex >= 0 || recording.isPlaying !== false ||
    recording.arrangement?.record !== false || recording.session?.record !== false || before.playingPositionEnabled !== false) {
    throw Error('Simpler editing requires a single sample, stopped transport, no recording, and an inactive unarmed target without input monitoring or pending launches');
  }
}

async function readSimplerSampleState(bridge, args) {
  if (typeof args.trackId !== 'string' || !/^track-(0|[1-9][0-9]*)$/.test(args.trackId) ||
    typeof args.deviceId !== 'string' || !args.deviceId.startsWith(args.trackId) ||
    !/^:device-(?:0|[1-9][0-9]*)(?:\/(?:chain|return-chain)-(?:0|[1-9][0-9]*)\/device-(?:0|[1-9][0-9]*))*$/.test(args.deviceId.slice(args.trackId.length))) throw Error('canonical ordinary MIDI track and owned device path required');
  const before = await bridge.request('get_simpler_sample_state',{trackId:args.trackId,deviceId:args.deviceId});
  if (!Number.isInteger(before.stateVersion) || before.trackId !== args.trackId || before.deviceId !== args.deviceId ||
    typeof before.identityToken !== 'string' || !before.identityToken || before.device?.id !== args.deviceId || before.device?.className !== 'OriginalSimpler' ||
    before.track?.id !== args.trackId || !before.recording || !Array.isArray(before.parameters) || before.parameters.length > 512 ||
    before.sample !== null && (!before.sample || typeof before.sample.path !== 'string')) throw Error('updated bridge Simpler sample context required');
  return before;
}

async function loadSimplerSample(bridge, confirmations, args) {
  requireExpectedState(args);
  if (args.allowReplace !== undefined && typeof args.allowReplace !== 'boolean') throw Error('allowReplace must be boolean');
  const modes=['classic','one-shot','slicing'];
  if (args.playbackMode !== undefined && !modes.includes(args.playbackMode)) throw Error('playbackMode must be classic, one-shot or slicing');
  if (typeof args.sourcePath !== 'string' || !isAbsolute(args.sourcePath)) throw Error('sourcePath must be an absolute local audio-file path');
  const sourcePath=await realpath(args.sourcePath), info=await stat(sourcePath,{bigint:true});
  if (!info.isFile()) throw Error('sourcePath must reference a regular file');
  const sourceFile={size:String(info.size),mtimeNs:String(info.mtimeNs),device:String(info.dev),inode:String(info.ino)};
  const before=await readSimplerSampleState(bridge, args);assertExpectedState(args,before);
  if (before.multiSampleMode !== false || before.canReplaceSample !== true) throw Error('single-sample Simpler replacement is unavailable');
  if (before.sample !== null && args.allowReplace !== true) throw Error('allowReplace is required for an existing sample');
  assertInactiveSimpler(before);
  const result=await confirmedMutation(bridge, confirmations, {method:'load_simpler_sample',trackId:args.trackId,deviceId:args.deviceId,
    expectedStateVersion:args.expectedStateVersion,sourcePath,sourceFile,allowReplace:args.allowReplace??false,
    ...(args.playbackMode!==undefined?{playbackMode:modes.indexOf(args.playbackMode)}:{}),before,
    warning:'Replaces this Simpler sample and may reset sample-derived controls, markers, slices or warp settings. Preserve an existing part through a separate native comparison when needed. File metadata is guarded, not decoded bytes or cache identity. Failure can leave a partial replacement; no complete sample-state backup or automatic rollback is available.'},args);
  if (!result.dryRun) {
    const value=result.observed;
    let matchingPath=false;try {matchingPath=typeof value.sample?.path==='string' && await realpath(value.sample.path)===sourcePath;} catch {}
    if (value.stateVersion!==args.expectedStateVersion+1 || value.verified!==true || value.trackId!==args.trackId || value.deviceId!==args.deviceId || !matchingPath ||
      !Number.isSafeInteger(value.sample.lengthFrames) || value.sample.lengthFrames<=0 || !Number.isSafeInteger(value.sample.sampleRate) || value.sample.sampleRate<=0 ||
      !Number.isSafeInteger(value.sample.startMarkerFrames) || !Number.isSafeInteger(value.sample.endMarkerFrames) ||
      value.sample.startMarkerFrames<0 || value.sample.startMarkerFrames>=value.sample.endMarkerFrames || value.sample.endMarkerFrames>value.sample.lengthFrames ||
      args.playbackMode!==undefined && value.playbackMode?.value!==modes.indexOf(args.playbackMode)) throw Error('Simpler sample readback mismatch; inspect the device and file before retrying');
  }
  return result;
}

async function setSimplerSampleRegion(bridge, confirmations, args) {
  requireExpectedState(args);
  const keys=['startMarkerFrames','endMarkerFrames'];
  if (!keys.some(key=>args[key]!==undefined) || keys.some(key=>args[key]!==undefined && !Number.isSafeInteger(args[key]))) {
    throw Error('provide at least one integer sample-frame marker');
  }
  const before=await readSimplerSampleState(bridge, args);assertExpectedState(args,before);assertInactiveSimpler(before);
  const sample=before.sample;
  if (!sample || !Number.isSafeInteger(sample.lengthFrames) || sample.lengthFrames<=1 ||
    keys.some(key=>!Number.isSafeInteger(sample[key]))) throw Error('loaded Simpler sample with native frame bounds required');
  const region=Object.fromEntries(keys.map(key=>[key,args[key]??sample[key]]));
  if (region.startMarkerFrames<0 || region.startMarkerFrames>=region.endMarkerFrames || region.endMarkerFrames>=sample.lengthFrames ||
    keys.every(key=>region[key]===sample[key])) throw Error('a changed sample region requires integer frames: 0 <= start < end < lengthFrames');
  const result=await confirmedMutation(bridge, confirmations, {method:'set_simpler_sample_region',trackId:args.trackId,deviceId:args.deviceId,
    expectedStateVersion:args.expectedStateVersion,before,region,
    warning:'Changes this Simpler playback region without cropping the source file. Live may derive slices and normalized sample/loop controls from the new bounds. Preserve an existing part through native comparison when needed. A failed edit can leave partial markers; inspect before retrying. No automatic rollback or complete sample-state backup.'},args);
  if (!result.dryRun) {
    const value=result.observed;
    if (value.stateVersion!==args.expectedStateVersion+1 || value.verified!==true || value.identityToken!==before.identityToken ||
      value.trackId!==args.trackId || value.deviceId!==args.deviceId || value.sample?.path!==sample.path ||
      value.sample?.lengthFrames!==sample.lengthFrames || value.sample?.sampleRate!==sample.sampleRate ||
      keys.some(key=>value.region?.[key]!==region[key] || value.sample?.[key]!==region[key])) {
      throw Error('Simpler region readback mismatch; inspect the device before retrying');
    }
  }
  return result;
}

async function setSimplerManualSlices(bridge, confirmations, args) {
  requireExpectedState(args);
  const frames=args.slicesFrames, modes=['mono','poly','thru'];
  if (!Array.isArray(frames) || frames.length<1 || frames.length>64 || frames.some(frame=>!Number.isSafeInteger(frame)) ||
    frames.some((frame,index)=>index>0 && frame<=frames[index-1]) ||
    args.slicingPlaybackMode!==undefined && !modes.includes(args.slicingPlaybackMode)) throw Error('manual slices require 1-64 increasing integer sample frames and mono, poly or thru playback');
  const before=await readSimplerSampleState(bridge, args);assertExpectedState(args,before);assertInactiveSimpler(before);
  const sample=before.sample,playback=args.slicingPlaybackMode===undefined?before.nativeControls?.slicing_playback_mode:modes.indexOf(args.slicingPlaybackMode);
  if (before.canEditSlices!==true || !sample || !Array.isArray(sample.slicesFrames) || sample.nativeControls?.slicing_style==null ||
    typeof before.nativeControls?.pad_slicing!=='boolean' || ![0,1,2].includes(playback) ||
    !Number.isSafeInteger(sample.startMarkerFrames) || !Number.isSafeInteger(sample.endMarkerFrames) ||
    frames[0]!==sample.startMarkerFrames || frames.at(-1)>=sample.endMarkerFrames) throw Error('native manual-slice support and frames beginning at the loaded sample start, below its end, are required');
  if (before.playbackMode?.value===2 && sample.nativeControls.slicing_style===3 && before.nativeControls.pad_slicing===false &&
    before.nativeControls.slicing_playback_mode===playback && sample.slicesFrames.length===frames.length && frames.every((frame,index)=>frame===sample.slicesFrames[index])) throw Error('Simpler manual slice layout is unchanged');
  const result=await confirmedMutation(bridge, confirmations, {method:'set_simpler_manual_slices',trackId:args.trackId,deviceId:args.deviceId,
    expectedStateVersion:args.expectedStateVersion,before,slicesFrames:frames,slicingPlaybackMode:playback,
    warning:'Selects Slicing/Manual mode, disables Pad Slicing, clears all manual cuts including outside the active region and inserts this complete playable layout. Mode changes may alter parameters. Preserve an original through native comparison. Does not crop or reload the file. Partial failure requires inspection; no complete slice-state backup or automatic rollback.'},args);
  if (!result.dryRun) {
    const value=result.observed;
    if (value.stateVersion!==args.expectedStateVersion+1 || value.verified!==true || value.sampleIdentityRetained!==true || value.beforeIdentityToken!==before.identityToken ||
      value.trackId!==args.trackId || value.deviceId!==args.deviceId || value.playbackMode?.value!==2 || value.nativeControls?.pad_slicing!==false ||
      value.nativeControls?.slicing_playback_mode!==playback || value.sample?.nativeControls?.slicing_style!==3 ||
      ['path','lengthFrames','sampleRate','startMarkerFrames','endMarkerFrames'].some(key=>value.sample?.[key]!==sample[key]) ||
      !Array.isArray(value.sample?.slicesFrames) || value.sample.slicesFrames.length!==frames.length || frames.some((frame,index)=>frame!==value.sample.slicesFrames[index])) {
      throw Error('Simpler manual slice readback mismatch; inspect the device before retrying');
    }
  }
  return result;
}

export function isSimplerTool(name) {
  return SIMPLER_TOOLS.has(name);
}

export async function callSimplerTool(ctx, name, args) {
  if (name === "get_simpler_sample_state") return readSimplerSampleState(ctx.bridge, args);
  if (name === "load_simpler_sample") return loadSimplerSample(ctx.bridge, ctx.confirmations, args);
  if (name === "set_simpler_sample_region") return setSimplerSampleRegion(ctx.bridge, ctx.confirmations, args);
  if (name === "set_simpler_manual_slices") return setSimplerManualSlices(ctx.bridge, ctx.confirmations, args);
  throw new Error(`unknown tool ${name}`);
}
