import {armTrack} from './track-arming.mjs';
import {crossfaderState} from './crossfader.mjs';
import {mixerPanning,assertStereoPan} from './panning.mjs';
import {returnTracksToArrangement} from './arrangement-return.mjs';
import { auditionArrangementPassage } from "./arrangement-audition.mjs";

const TOOLS = new Set([
  "arm_track",
  "get_return_routing",
  "get_mixer_panning_context",
  "set_mixer_panning",
  "get_crossfader_context",
  "set_crossfader_state",
  "return_tracks_to_arrangement",
  "audition_arrangement_passage",
]);

export function isMixerPerformanceTool(name) {
  return TOOLS.has(name);
}

export async function callMixerPerformanceTool(ctx, name, args) {
  if (name === "arm_track") return armTrack(ctx.bridge,ctx.confirmations,args);
  if (name === "get_return_routing") return ctx.bridge.request("get_return_routing", {returnTrackId:args.returnTrackId});
  if (['get_mixer_panning_context','set_mixer_panning'].includes(name)) return mixerPanning(ctx.bridge,ctx.confirmations,name,args);
  if (['get_crossfader_context','set_crossfader_state'].includes(name)) return crossfaderState(ctx.bridge,ctx.confirmations,name,args);
  if (name === 'return_tracks_to_arrangement') return returnTracksToArrangement(ctx.bridge,ctx.confirmations,args);
  if (name === "audition_arrangement_passage") return auditionArrangementPassage(ctx.bridge,ctx.confirmations,args);
  throw new Error(`unknown tool ${name}`);
}
