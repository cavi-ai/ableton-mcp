import { confirmedMutation, consumeConfirmation, issueGuarded, observeDevice, requireExpectedState } from "./tool-write-helpers.mjs";
import {captureSessionScene} from './scene-capture.mjs';
import {removeClip} from './clip-removal.mjs';
import {renameArrangementClip,renameSessionClip} from './clip-names.mjs';
import {renameSessionObject as applyRenameSessionObject} from './session-names.mjs';
import { assertExpectedState } from "./bridge-protocol.mjs";
import {getLiveObjectColors,setLiveObjectColors} from './object-colors.mjs';
import {getSceneLaunchContext} from "./scene-context.mjs";

function normalizeChoice(value, field, choices) {
  const choice = typeof value === "string"
    ? choices.find((item) => item.name === value)
    : choices.find((item) => item.value === value);
  if (!choice) throw new Error(`${field} must be one of: ${choices.map(({ name }) => name).join(", ")}`);
  return choice.value;
}

function sessionName(value) {
  if (typeof value !== "string" || !value.trim()) throw new Error("name must be a non-empty string");
  if (value.length > 255) throw new Error("name must be 255 characters or fewer");
  return value.trim();
}

function insertionContext(items, index) {
  return { count: items.length, previous: index > 0 ? items[index - 1] : null, next: items[index] || null };
}

async function createReturnTrack(ctx, args) {
  requireExpectedState(args);
  const observed = await ctx.bridge.request("get_set_mixer", {});
  assertExpectedState(args, observed);
  return confirmedMutation(ctx.bridge, ctx.confirmations, {
    method: "create_return_track", expectedStateVersion: args.expectedStateVersion,
    name: sessionName(args.name), beforeReturns: observed.returns
  }, args);
}

async function createScene(ctx, args) {
  requireExpectedState(args);
  const observed = await ctx.bridge.request("list_scenes", {});
  assertExpectedState(args, observed);
  const index = args.index === undefined ? observed.scenes.length : Number(args.index);
  if (!Number.isInteger(index) || index < 0 || index > observed.scenes.length) throw new Error("index is outside the scene insertion range");
  return confirmedMutation(ctx.bridge, ctx.confirmations, {
    method: "create_scene", expectedStateVersion: args.expectedStateVersion,
    index, name: sessionName(args.name), before: insertionContext(observed.scenes, index)
  }, args);
}

async function createTrack(ctx, args) {
  requireExpectedState(args);
  if (!["midi", "audio"].includes(args.type)) throw new Error("type must be midi or audio");
  const observed = await ctx.bridge.request("list_tracks", {});
  assertExpectedState(args, observed);
  const index = args.index === undefined ? observed.tracks.length : Number(args.index);
  if (!Number.isInteger(index) || index < 0 || index > observed.tracks.length) throw new Error("index is outside the track insertion range");
  return confirmedMutation(ctx.bridge, ctx.confirmations, {
    method: "create_track", expectedStateVersion: args.expectedStateVersion,
    type: args.type, index, name: sessionName(args.name), before: insertionContext(observed.tracks, index)
  }, args);
}

async function deleteSessionObject(ctx, args) {
  requireExpectedState(args);
  if (args.targetType === "return") {
    const returnRemovalContext=await ctx.bridge.request("get_return_removal_context",{returnTrackId:args.targetId});
    assertExpectedState(args,returnRemovalContext);
    if(returnRemovalContext.returnTrackId!==args.targetId || !returnRemovalContext.identityToken || !Array.isArray(returnRemovalContext.target?.devices) || !Array.isArray(returnRemovalContext.affectedSends))
      throw Error("updated native Return removal identity, devices and complete send context required");
    if(args.allowContent!==true)throw Error("allowContent: true is required to delete a Return, its devices and every affected send lane");
    return confirmedMutation(ctx.bridge, ctx.confirmations, {method:"delete_session_object",expectedStateVersion:args.expectedStateVersion,allowContent:true,returnRemovalContext,
      target:{targetType:"return",targetId:args.targetId,...returnRemovalContext.target,
        affectedTrackSends:returnRemovalContext.affectedSends.filter(row=>row.ownerId.startsWith("track-")).map(row=>({trackId:row.ownerId,trackName:row.ownerName,send:{id:row.sendId,returnTrackId:row.returnTrackId,name:row.returnName,...row.send}}))}},args);
  }
  if (args.targetType === "clip") {
    return removeClip(ctx.bridge, ctx.confirmations, "delete_session_object", args);
  }
  if (args.targetType === "track") {
    const trackRemovalContext=await ctx.bridge.request('get_track_removal_context',{trackId:args.targetId});
    assertExpectedState(args,trackRemovalContext);
    const removed=trackRemovalContext.removedTracks;
    if(trackRemovalContext.trackId!==args.targetId || !trackRemovalContext.identityToken || !Array.isArray(removed) || !removed.length ||
       removed[0].trackId!==args.targetId || removed.some(row=>!Array.isArray(row.clips)||!Array.isArray(row.devices)||!Number.isInteger(row.sessionClipCount)||!Number.isInteger(row.arrangementClipCount)||!Number.isInteger(row.deviceCount)))
      throw Error('updated native track removal identity and complete Group/Session/Arrangement context required');
    if(args.allowContent!==true)throw Error('allowContent: true is required to delete tracks, including unexposed automation');
    return confirmedMutation(ctx.bridge, ctx.confirmations, {method:'delete_session_object',expectedStateVersion:args.expectedStateVersion,
      trackRemovalContext,allowContent:true,target:{targetType:'track',targetId:args.targetId,name:removed[0].name,
        clipCount:removed.reduce((sum,row)=>sum+row.sessionClipCount+row.arrangementClipCount,0),
        deviceCount:removed.reduce((sum,row)=>sum+row.deviceCount,0),
        clips:removed.flatMap(row=>row.clips.map(clip=>({id:clip.clipId,name:clip.name}))),devices:removed.flatMap(row=>row.devices)}},args);
  }
  if (args.targetType !== "scene") throw new Error("targetType must be track, return, scene, or clip");
  const observed = await ctx.bridge.request("list_scenes", {});
  assertExpectedState(args, observed);
  if (observed.scenes.length <= 1) throw new Error("cannot delete the last scene");
  const sceneIndex = observed.scenes.findIndex(({ id }) => id === args.targetId);
  if (sceneIndex === -1) throw new Error(`unknown scene ${args.targetId}`);
  const sceneRemovalContext=await ctx.bridge.request('get_scene_removal_context',{sceneId:args.targetId});
  assertExpectedState(args,sceneRemovalContext);
  if(sceneRemovalContext.sceneId!==args.targetId || !sceneRemovalContext.identityToken ||
     sceneRemovalContext.scenes?.[sceneIndex]?.name!==observed.scenes[sceneIndex].name ||
     !Array.isArray(sceneRemovalContext.tracks) || !Array.isArray(sceneRemovalContext.occupiedClips))
    throw Error('updated native scene removal identity and complete Session material context required');
  const occupiedClips=sceneRemovalContext.occupiedClips;
  if (occupiedClips.length && args.allowContent !== true) {
    throw new Error("allowContent: true is required to delete a scene containing clips");
  }
  const scene = observed.scenes[sceneIndex];
  return confirmedMutation(ctx.bridge, ctx.confirmations, { method: "delete_session_object",
    expectedStateVersion: args.expectedStateVersion,sceneRemovalContext,allowContent:args.allowContent===true,
    target: { targetType: "scene", targetId: scene.id, name: scene.name, occupiedClips }
  }, args);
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

async function duplicateSessionObject(ctx, args) {
  requireExpectedState(args);
  if (args.targetType === "track") {
    if(args.name!==undefined && (typeof args.name!=="string" || !args.name.trim() || args.name.length>128 || /[\x00-\x1f\x7f]/u.test(args.name)))throw Error("name must be a non-empty string of at most 128 characters without controls");
    const trackCopyContext=await ctx.bridge.request("get_track_copy_context",{trackId:args.targetId});
    assertExpectedState(args,trackCopyContext);
    if(trackCopyContext.trackId!==args.targetId || !trackCopyContext.identityToken || !Array.isArray(trackCopyContext.sourceTracks) || !trackCopyContext.sourceTracks.length || trackCopyContext.sourceTracks[0].trackId!==args.targetId || !/^track-(0|[1-9][0-9]*)$/u.test(trackCopyContext.destinationId??""))
      throw Error("updated native track copy identity, complete subtree and insertion context required");
    return confirmedMutation(ctx.bridge, ctx.confirmations, {method:"duplicate_session_object",expectedStateVersion:args.expectedStateVersion,trackCopyContext,explicitCopyName:args.name!==undefined,
      target:{targetType:"track",targetId:args.targetId,sourceName:trackCopyContext.sourceTracks[0].name,name:args.name?.trim()||trackCopyContext.sourceTracks[0].name,
        destinationId:trackCopyContext.destinationId,displaced:trackCopyContext.displaced}},args);
  }
  if (args.targetType === "clip") {
    const observed = await ctx.bridge.request("list_clips", { trackId: args.trackId });
    assertExpectedState(args, observed);
    const index = observed.clips.findIndex(({ id }) => id === args.targetId);
    if (index === -1) throw new Error(`unknown clip slot ${args.targetId}`);
    const source = observed.clips[index];
    if (!source.hasClip) throw new Error(`empty clip slot ${args.targetId}`);
    const destination = observed.clips[index + 1];
    if (!destination) throw new Error("clip duplication requires a following clip slot");
    if (destination.hasClip) throw new Error(`destination clip slot ${destination.id} is occupied`);
    return duplicateClip(ctx, {trackId:args.trackId,clipId:source.id,destinationClipId:destination.id,
      expectedStateVersion:args.expectedStateVersion,dryRun:args.dryRun,confirmationToken:args.confirmationToken,planHash:args.planHash}, "duplicate_session_object");
  }
  if (args.targetType !== "scene") throw new Error("targetType must be track, scene, or clip");
  const observed = await ctx.bridge.request("list_scenes", {});
  assertExpectedState(args, observed);
  const index = observed.scenes.findIndex(({ id }) => id === args.targetId);
  if (index === -1) throw new Error(`unknown scene ${args.targetId}`);
  const source = observed.scenes[index];
  const sceneCopyContext = await ctx.bridge.request('get_scene_duplication_context',{sceneId:source.id});
  assertExpectedState(args,sceneCopyContext);
  if(sceneCopyContext.sceneId!==source.id || sceneCopyContext.destinationId!==`scene-${index+1}` ||
     !sceneCopyContext.identityToken || sceneCopyContext.scenes?.[index]?.name!==source.name || !Array.isArray(sceneCopyContext.tracks))
    throw Error('updated native scene copy identity and complete Session material context required');
  return confirmedMutation(ctx.bridge, ctx.confirmations, {
    method: "duplicate_session_object", expectedStateVersion: args.expectedStateVersion, sceneCopyContext,
    target: { targetType: "scene", targetId: source.id, name: source.name,
      destinationId: `scene-${index + 1}`, displaced: observed.scenes[index + 1] || null }
  }, args);
}

async function renameSessionObject(ctx, args) {
  requireExpectedState(args);
  const name = sessionName(args.name);
  if (args.targetType === "clip") return renameSessionClip(ctx.bridge,ctx.confirmations,{...args,name});
  if (args.targetType !== "clip") return applyRenameSessionObject(ctx.bridge,ctx.confirmations,{...args,name});
}

async function setClipSlotStopButton(ctx, args) {
  requireExpectedState(args);
  if (typeof args.trackId !== 'string' || !/^track-(0|[1-9][0-9]*)$/.test(args.trackId) ||
    typeof args.clipId !== 'string' || !args.clipId.startsWith(`${args.trackId}:clip-`) ||
    !/^(0|[1-9][0-9]*)$/.test(args.clipId.slice(`${args.trackId}:clip-`.length))) throw Error('canonical trackId and owned clipId required');
  if (typeof args.hasStopButton !== 'boolean') throw Error('hasStopButton must be boolean');
  const sceneId = `scene-${args.clipId.split(':clip-')[1]}`;
  const {rowSummary, limitation, ...before} = await getSceneLaunchContext(ctx.bridge, {sceneId});
  assertExpectedState({expectedStateVersion:args.expectedStateVersion}, before);
  const row = before.tracks.find(track=>track.id===args.trackId);
  if (!row || row.slot.id !== args.clipId || row.isGroup || row.slot.hasClip) throw Error('stop-button edits require an empty ordinary track slot');
  if (typeof row.slot.hasStopButton !== 'boolean') throw Error('native stop button is unavailable');
  if (row.frozen !== false || row.slot.isTriggered !== false || !Number.isInteger(row.firedSlotIndex) || row.firedSlotIndex >= 0 ||
    before.recording.arrangement?.record !== false || before.recording.session?.record !== false || rowSummary.alreadyRecordingTrackIds.length) {
    throw Error('resolve frozen tracks, recording and pending target launches before editing the stop button');
  }
  if (row.slot.hasStopButton === args.hasStopButton) throw Error('stop button already has the requested value');
  const result = await confirmedMutation(ctx.bridge, ctx.confirmations, {method:'set_clip_slot_stop_button', trackId:args.trackId, clipId:args.clipId,
    sceneId, hasStopButton:args.hasStopButton, expectedStateVersion:args.expectedStateVersion, before,
    warning:'Changes future Session scene launch behavior only; does not launch or stop playback. An armed empty slot can record under Live preferences. Disabling its stop button is not proof that recording is impossible; re-read the entire row before a separately authorized launch.'}, args);
  if (!result.dryRun && (result.observed.stateVersion !== args.expectedStateVersion + 1 || result.observed.verified !== true ||
    result.observed.trackId !== args.trackId || result.observed.clipId !== args.clipId || result.observed.sceneId !== sceneId ||
    result.observed.hasStopButton !== args.hasStopButton)) throw Error('stop-button readback mismatch; inspect the slot before retrying');
  return result;
}

async function setSceneLaunchQuantization(ctx, args) {
  requireExpectedState(args);
  const observed = await ctx.bridge.request("list_scenes", {});
  assertExpectedState(args, observed);
  const scene = observed.scenes.find(({ id }) => id === args.sceneId);
  if (!scene) throw new Error(`unknown scene ${args.sceneId}`);
  if (!Array.isArray(scene.launchQuantization?.choices)) throw new Error("scene launch quantization is unavailable in this Live API");
  const value = normalizeChoice(args.launchQuantization, "launchQuantization", scene.launchQuantization.choices);
  if (value === scene.launchQuantization.value) throw new Error("scene launch quantization is already selected");
  return confirmedMutation(ctx.bridge, ctx.confirmations, { method: "set_scene_launch_quantization", sceneId: scene.id,
    expectedStateVersion: args.expectedStateVersion, before: scene, value }, args);
}

async function setSceneMusicalContext(ctx, args) {
  requireExpectedState(args);
  const observed = await ctx.bridge.request("list_scenes", {});
  assertExpectedState(args, observed);
  const scene = observed.scenes.find(({ id }) => id === args.sceneId);
  if (!scene) throw new Error(`unknown scene ${args.sceneId}`);
  const changes = {};
  if (args.tempoEnabled !== undefined) {
    if (typeof args.tempoEnabled !== "boolean" || scene.tempo?.supported === false || !scene.tempo) throw new Error("scene tempo is unavailable or invalid");
    if (args.tempoEnabled) {
      if (typeof args.tempo !== "number" || !Number.isFinite(args.tempo) || args.tempo < 20 || args.tempo > 999) throw new Error("invalid scene tempo");
      changes.tempo = { enabled: true, bpm: args.tempo };
    } else {
      if (args.tempo !== undefined) throw new Error("tempo must be omitted when disabling scene tempo");
      changes.tempo = { enabled: false };
    }
  } else if (args.tempo !== undefined) throw new Error("tempoEnabled is required with tempo");
  if (args.timeSignatureEnabled !== undefined) {
    if (typeof args.timeSignatureEnabled !== "boolean" || scene.timeSignature?.supported === false || !scene.timeSignature) throw new Error("scene time signature is unavailable or invalid");
    if (args.timeSignatureEnabled) {
      if (!Number.isInteger(args.numerator) || args.numerator < 1 || args.numerator > 99 ||
          ![1, 2, 4, 8, 16].includes(args.denominator)) throw new Error("invalid scene time signature numerator or denominator");
      changes.timeSignature = { enabled: true, numerator: args.numerator, denominator: args.denominator };
    } else {
      if (args.numerator !== undefined || args.denominator !== undefined) throw new Error("meter values must be omitted when disabling scene time signature");
      changes.timeSignature = { enabled: false };
    }
  } else if (args.numerator !== undefined || args.denominator !== undefined) throw new Error("timeSignatureEnabled is required with meter values");
  if (!Object.keys(changes).length) throw new Error("no scene musical changes requested");
  if (Object.entries(changes).every(([key, target]) => Object.entries(target).every(([field, value]) => scene[key][field] === value))) {
    throw new Error("scene musical context is already selected");
  }
  return confirmedMutation(ctx.bridge, ctx.confirmations, { method: "set_scene_musical_context", sceneId: scene.id,
    expectedStateVersion: args.expectedStateVersion, before: scene, changes }, args);
}

const TOOLS = new Set([
  "create_track",
  "create_return_track",
  "create_scene",
  "set_scene_launch_quantization",
  "set_clip_slot_stop_button",
  "set_scene_musical_context",
  "rename_session_object",
  "get_live_object_colors",
  "set_live_object_colors",
  "duplicate_session_object",
  "delete_session_object",
  "capture_session_scene",
]);

export function isSessionObjectTool(name) {
  return TOOLS.has(name);
}

export async function callSessionObjectTool(ctx, name, args) {
  if (name === "create_track") return createTrack(ctx, args);
  if (name === "create_return_track") return createReturnTrack(ctx, args);
  if (name === "create_scene") return createScene(ctx, args);
  if (name === "set_scene_launch_quantization") return setSceneLaunchQuantization(ctx, args);
  if (name === "set_clip_slot_stop_button") return setClipSlotStopButton(ctx, args);
  if (name === "set_scene_musical_context") return setSceneMusicalContext(ctx, args);
  if (name === "rename_session_object") return renameSessionObject(ctx, args);
  if (name === "get_live_object_colors") return getLiveObjectColors(ctx.bridge,args);
  if (name === "set_live_object_colors") return setLiveObjectColors(ctx.bridge,ctx.confirmations,args);
  if (name === "duplicate_session_object") return duplicateSessionObject(ctx, args);
  if (name === "delete_session_object") return deleteSessionObject(ctx, args);
  if (name === "capture_session_scene") return captureSessionScene(ctx.bridge,ctx.confirmations,args);
  throw new Error(`unknown tool ${name}`);
}
