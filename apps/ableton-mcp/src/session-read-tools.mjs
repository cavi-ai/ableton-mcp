import {planArrangementRepeat} from './arrangement-repeat.mjs';
import {arrangementRecording} from "./arrangement-recording.mjs";
import {sessionArrangementRecording} from './session-arrangement.mjs';
import { enrichArrangementSection, assertArrangementRange } from "./arrangement-section.mjs";
import { enrichSessionOrientation, enrichMidiPartsContext } from "./session-orientation.mjs";
import { instrumentComparison } from "./instrument-comparison.mjs";
import { liveAudioCapture } from "./live-audio-capture.mjs";
import {beatRepeatFill} from "./beat-repeat-fill.mjs";
import {sessionOverdub} from './session-overdub.mjs';
import {sessionClipHold} from './session-clip-hold.mjs';
import { duplicateMidiClipVariations } from "./midi-clip-variations.mjs";

const TOOLS = new Set([
  "plan_arrangement_repeat",
  "get_session_orientation",
  "analyze_arrangement_section",
  "analyze_midi_parts",
  "record_arrangement_take",
  "get_arrangement_take",
  "finish_arrangement_take",
  "record_session_arrangement",
  "get_session_arrangement_recording",
  "finish_session_arrangement_recording",
  "capture_live_audio",
  "get_live_audio_capture",
  "finish_live_audio_capture",
  "perform_beat_repeat_fill",
  "get_beat_repeat_fill",
  "finish_beat_repeat_fill",
  "get_session_midi_overdub_context",
  "set_session_midi_overdub",
  "hold_session_clip",
  "get_session_clip_hold",
  "finish_session_clip_hold",
  "get_instrument_comparison",
  "prepare_instrument_comparison",
  "adopt_instrument_comparison",
  "select_instrument_comparison",
  "duplicate_midi_clip_variations",
]);

export function isSessionReadTool(name) {
  return TOOLS.has(name);
}

export async function callSessionReadTool(ctx, name, args) {
  if (name === "plan_arrangement_repeat") return planArrangementRepeat(ctx.bridge,args);
  if (name === "get_session_orientation") return enrichSessionOrientation(await ctx.bridge.request(name, {}));
  if (name === "analyze_arrangement_section") {
    assertArrangementRange(args);
    return enrichArrangementSection(await ctx.bridge.request(name, args), {includeHarmony: args.includeHarmony ?? false});
  }
  if (name === "analyze_midi_parts") return enrichMidiPartsContext(await ctx.bridge.request(name, args));
  if (["record_arrangement_take", "get_arrangement_take", "finish_arrangement_take"].includes(name)) return arrangementRecording(ctx.bridge,ctx.confirmations,name,args);
  if (['record_session_arrangement','get_session_arrangement_recording','finish_session_arrangement_recording'].includes(name))
    return sessionArrangementRecording(ctx.bridge,ctx.confirmations,name,args);
  if (["capture_live_audio", "get_live_audio_capture", "finish_live_audio_capture"].includes(name))
    return liveAudioCapture(ctx.bridge, ctx.confirmations, name, args);
  if (["perform_beat_repeat_fill", "get_beat_repeat_fill", "finish_beat_repeat_fill"].includes(name))
    return beatRepeatFill(ctx.bridge,ctx.confirmations,name,args);
  if (['get_session_midi_overdub_context','set_session_midi_overdub'].includes(name))
    return sessionOverdub(ctx.bridge,ctx.confirmations,name,args);
  if (['hold_session_clip','get_session_clip_hold','finish_session_clip_hold'].includes(name))
    return sessionClipHold(ctx.bridge,ctx.confirmations,name,args);
  if (["get_instrument_comparison", "prepare_instrument_comparison", "adopt_instrument_comparison", "select_instrument_comparison"].includes(name))
    return instrumentComparison(ctx.bridge, ctx.confirmations, name, args);
  if (name === "duplicate_midi_clip_variations") return duplicateMidiClipVariations(ctx.bridge, ctx.confirmations, args);
  throw new Error(`unknown tool ${name}`);
}
