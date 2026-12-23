import {saveMidiClip} from './midi-export.mjs';
import {renameArrangementClip,renameSessionClip} from './clip-names.mjs';
import {reverseAudioClip} from './audio-reverse.mjs';
import {trackBounce} from "./track-bounce.mjs";
import {importMidiFile} from './midi-import.mjs';
import {saveNativeDevicePreset} from './device-preset.mjs';
import {collectProjectMedia,projectMediaInventory} from './project-media.mjs';
import {groupTracks,getTrackGroupingStatus,ungroupTracks,getTrackUngroupingStatus} from './track-grouping.mjs';
import {exportAudioMix,exportAudioTrack,cancelLiveExportDialog,savePromptKinds} from "./audio-export.mjs";

const TOOLS = new Set([
  "export_midi_clip",
  "rename_arrangement_clip",
  "reverse_audio_clip",
  "bounce_track_in_place",
  "import_midi_file",
  "save_native_device_preset",
  "get_project_media",
  "collect_project_media",
  "export_audio_mix",
  "export_audio_track",
  "group_tracks",
  "get_track_grouping_status",
  "ungroup_tracks",
  "get_track_ungrouping_status",
]);

export function isHostFileTool(name) {
  return TOOLS.has(name);
}

export async function callHostFileTool(ctx, name, args) {
  if(name === "export_midi_clip")return saveMidiClip(ctx.bridge,ctx.confirmations,ctx.midiExportHost,args);
  if(name === "rename_arrangement_clip")return renameArrangementClip(ctx.bridge,ctx.confirmations,args);
  if(name === "reverse_audio_clip")return reverseAudioClip(ctx.bridge,ctx.confirmations,ctx.audioReverseHost,args);
  if(name === "bounce_track_in_place")return trackBounce(ctx.bridge,ctx.confirmations,ctx.trackBounceHost,args);
  if(name==='import_midi_file')return importMidiFile(ctx.bridge,ctx.confirmations,ctx.midiImportHost,args);
  if(name==='save_native_device_preset')return saveNativeDevicePreset(ctx.bridge,ctx.confirmations,ctx.devicePresetHost,args);
  if(name==='get_project_media')return projectMediaInventory(ctx.bridge,ctx.projectMediaHost);
  if(name==='collect_project_media')return collectProjectMedia(ctx.bridge,ctx.confirmations,ctx.projectMediaHost,args);
  if(name === "export_audio_mix")return exportAudioMix(ctx.bridge,ctx.confirmations,ctx.audioExportHost,args);
  if(name === "export_audio_track")return exportAudioTrack(ctx.bridge,ctx.confirmations,ctx.audioExportHost,args);
  if(name === "group_tracks")return groupTracks(ctx.bridge,ctx.confirmations,ctx.trackGroupingHost,args);
  if(name === "get_track_grouping_status")return getTrackGroupingStatus(ctx.bridge,args);
  if(name === "ungroup_tracks")return ungroupTracks(ctx.bridge,ctx.confirmations,ctx.trackGroupingHost,args);
  if(name === "get_track_ungrouping_status")return getTrackUngroupingStatus(ctx.bridge,args);
  throw new Error(`unknown tool ${name}`);
}
