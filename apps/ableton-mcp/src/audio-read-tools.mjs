import { analyzeAudioFile } from "./audio-analysis.mjs";
import {compareAudioReference} from "./audio-reference.mjs";
import {planAudioMidiSketch} from "./audio-midi-sketch.mjs";
import { planClipPitchAdjustment } from "./audio-tuning.mjs";

const TOOLS = new Set([
  "get_audio_source_beat_times",
  "propose_audio_transient_warp",
  "compare_audio_reference",
  "plan_audio_midi_sketch",
  "analyze_audio_file",
  "analyze_audio_clip",
]);

export function isAudioReadTool(name) {
  return TOOLS.has(name);
}

export async function callAudioReadTool(ctx, name, args) {
  if (name === "get_audio_source_beat_times") {
    const result = await ctx.bridge.request("get_audio_source_beat_times", args);
    if (result.trackId !== args.trackId || result.clipId !== args.clipId) throw new Error("audio clip identity mismatch");
    if (result.conversion !== "native" || result.points?.length !== args.sourceSeconds.length ||
      result.points.some((point, index) => point.sourceSeconds !== args.sourceSeconds[index] || !Number.isFinite(point.beatTime))) {
      throw new Error("invalid native source-time conversion response");
    }
    return result;
  }
  if (name === "propose_audio_transient_warp") {
    const target = { trackId: args.trackId, clipId: args.clipId };
    const before = await ctx.bridge.request("get_audio_clip_state", target);
    if (before.trackId !== target.trackId || before.clipId !== target.clipId) throw new Error("audio clip identity mismatch");
    if (!before.warping || !before.warpMarkers?.supported || before.markers?.unit !== "beats") throw new Error("warped audio marker API required");
    if (typeof before.source?.path !== "string" || !before.source.path) throw new Error("clip source file is unavailable");
    const measurement = await analyzeAudioFile(before.source.path, { startSeconds: args.startSeconds,
      durationSeconds: args.durationSeconds, channelIndex: args.channelIndex, includeTransients: true });
    const candidates = measurement.transients.candidates;
    const converted = candidates.length ? await ctx.bridge.request("get_audio_source_beat_times", {
      ...target, sourceSeconds: candidates.map(candidate => candidate.sourceSeconds)
    }) : null;
    if (converted && (converted.trackId !== target.trackId || converted.clipId !== target.clipId ||
      converted.stateVersion !== before.stateVersion || converted.sourcePath !== before.source.path ||
      converted.conversion !== "native" || converted.points?.length !== candidates.length ||
      converted.points.some((point, index) => point.sourceSeconds !== candidates[index].sourceSeconds || !Number.isFinite(point.beatTime)))) {
      throw new Error("native conversion does not match the observed audio clip");
    }
    const hopSeconds = measurement.transients.hopSize / measurement.transients.sampleRate;
    const precedingSeconds = candidates.map(candidate => Math.max(0,
      Math.round((candidate.sourceSeconds - hopSeconds) * 1e9) / 1e9));
    const preceding = candidates.length ? await ctx.bridge.request("get_audio_source_beat_times", {
      ...target, sourceSeconds: precedingSeconds
    }) : null;
    if (preceding && (preceding.trackId !== target.trackId || preceding.clipId !== target.clipId ||
      preceding.stateVersion !== before.stateVersion || preceding.sourcePath !== before.source.path ||
      preceding.conversion !== "native" || preceding.points?.length !== candidates.length ||
      preceding.points.some((point, index) => point.sourceSeconds !== precedingSeconds[index] || !Number.isFinite(point.beatTime))))
      throw new Error("native detector-resolution conversion does not match the observed audio clip");
    let meter;
    if (args.feelBars !== undefined && (!Number.isInteger(args.feelBars) || args.feelBars < 1 || args.feelBars > 8))
      throw new Error("feelBars must be an integer from one to eight");
    if (args.includeMusicalRoles || args.feelBars !== undefined) {
      const timing = await ctx.bridge.request("get_clip_timing", target);
      if (timing.trackId !== target.trackId || timing.clipId !== target.clipId || timing.stateVersion !== before.stateVersion)
        throw new Error("clip timing changed during transient proposal");
      if (args.feelBars !== undefined && timing.grooveId != null)
        throw new Error("assigned native groove playback cannot be captured as source-audio feel");
      const { numerator, denominator } = timing.timeSignature ?? {};
      const barBeats = numerator * 4 / denominator;
      const slotsPerBar = Math.round(barBeats / args.gridBeats);
      if (!Number.isInteger(numerator) || numerator < 1 || ![1, 2, 4, 8, 16].includes(denominator) ||
        !Number.isFinite(slotsPerBar) || slotsPerBar < 1 || slotsPerBar * (args.feelBars ?? 1) > 4096 ||
        Math.abs(slotsPerBar * args.gridBeats - barBeats) > 1e-6)
        throw new Error("clip meter is unavailable or grid does not divide a bar");
      meter = { numerator, denominator, barBeats, slotsPerBar };
    }
    const after = await ctx.bridge.request("get_audio_clip_state", target);
    if (JSON.stringify(before) !== JSON.stringify(after)) throw new Error("audio clip changed during transient proposal; retry against current state");
    const preferredBySlot = new Map();
    for (let index = 0; index < candidates.length; index++) {
      const beatTime = converted.points[index].beatTime;
      if (beatTime < before.markers.startBeats || beatTime > before.markers.endBeats) continue;
      const slot = Math.round(beatTime / args.gridBeats);
      const offset = Math.abs(beatTime - slot * args.gridBeats);
      const previous = preferredBySlot.get(slot);
      if (!previous || offset < previous.offset - 1e-9 ||
        (Math.abs(offset - previous.offset) <= 1e-9 && candidates[index].strength > previous.strength))
        preferredBySlot.set(slot, { index, offset, strength: candidates[index].strength });
    }
    const actions = [], gridAlignment = [];
    for (let index = 0; index < candidates.length; index++) {
      const candidate = candidates[index], currentBeatTime = converted.points[index].beatTime;
      const targetBeatTime = Math.round(currentBeatTime / args.gridBeats) * args.gridBeats;
      const inClipRegion = currentBeatTime >= before.markers.startBeats && currentBeatTime <= before.markers.endBeats;
      const slotIndex = Math.round(targetBeatTime / args.gridBeats);
      const slotInBar = meter ? ((slotIndex % meter.slotsPerBar) + meter.slotsPerBar) % meter.slotsPerBar : null;
      const detectorResolutionBeats = Math.abs(currentBeatTime - preceding.points[index].beatTime);
      const withinDetectorResolution = Math.abs(targetBeatTime - currentBeatTime) <= detectorResolutionBeats + 1e-9;
      gridAlignment.push({ sourceSeconds: candidate.sourceSeconds, strength: candidate.strength,
        currentBeatTime, nearestGridBeatTime: targetBeatTime,
        signedOffsetBeats: Math.round((currentBeatTime - targetBeatTime) * 1e6) / 1e6,
        detectorResolutionBeats, withinDetectorResolution, inClipRegion,
        ...(meter ? { barIndex: Math.floor(slotIndex / meter.slotsPerBar), slotInBar,
          barDownbeat: slotInBar === 0,
          quarterPulse: Math.abs(targetBeatTime - Math.round(targetBeatTime)) < 1e-6,
          halfBeatUpbeat: Math.abs(targetBeatTime - Math.floor(targetBeatTime) - 0.5) < 1e-6 } : {}) });
      if (!inClipRegion || withinDetectorResolution || preferredBySlot.get(slotIndex)?.index !== index ||
        targetBeatTime <= before.markers.startBeats || targetBeatTime >= before.markers.endBeats ||
        Math.abs(targetBeatTime - currentBeatTime) < 1e-6 ||
        before.warpMarkers.markers.some(marker => Math.abs(marker.beatTime - targetBeatTime) < 1e-6) ||
        actions.some(action => Math.abs(action.targetBeatTime - targetBeatTime) < 1e-6)) continue;
      const existing = before.warpMarkers.markers.find(marker => Math.abs(marker.sampleTime - candidate.sourceSeconds) < 1e-6);
      if (existing) {
        const index = before.warpMarkers.markers.indexOf(existing);
        if (index === before.warpMarkers.markers.length - 1 ||
          (index > 0 && targetBeatTime <= before.warpMarkers.markers[index - 1].beatTime) ||
          (index < before.warpMarkers.markers.length - 2 && targetBeatTime >= before.warpMarkers.markers[index + 1].beatTime)) continue;
      }
      actions.push({ sourceSeconds: candidate.sourceSeconds, strength: candidate.strength, currentBeatTime,
        targetBeatTime, method: existing ? "move_audio_warp_marker" : "add_audio_warp_marker",
        ...(existing ? { beatTime: existing.beatTime } : { beatTime: targetBeatTime, sampleTime: candidate.sourceSeconds }) });
    }
    let feelSummary;
    if (args.feelBars !== undefined) {
      const cycleBeats = meter.barBeats * args.feelBars;
      const slotCount = meter.slotsPerBar * args.feelBars;
      const buckets = new Map();
      for (let index = 0; index < gridAlignment.length; index++) {
        const hit = gridAlignment[index];
        const absoluteSlot = Math.round(hit.nearestGridBeatTime / args.gridBeats);
        if (!hit.inClipRegion || preferredBySlot.get(absoluteSlot)?.index !== index) continue;
        const slot = ((absoluteSlot % slotCount) + slotCount) % slotCount;
        const bucket = buckets.get(slot) ?? [];
        bucket.push(hit);
        buckets.set(slot, bucket);
      }
      feelSummary = { format: "cavi-audio-feel-v1", gridBeats: args.gridBeats, bars: args.feelBars, barBeats: meter.barBeats,
        nativeGrooveId: null,
        cycleBeats, slotCount, source: { ...target, stateVersion: after.stateVersion,
          sourcePath: before.source.path },
        slots: [...buckets].sort(([left], [right]) => left - right).map(([slot, hits]) => {
          const reliable = hits.filter(hit => !hit.withinDetectorResolution);
          return { slot, hitCount: hits.length, reliableTimingHits: reliable.length,
            meanOffsetBeats: reliable.length ? reliable.reduce((sum, hit) => sum + hit.signedOffsetBeats, 0) / reliable.length : null,
            meanStrength: hits.reduce((sum, hit) => sum + hit.strength, 0) / hits.length };
        }),
        limitation: "Source-audio onset feel from the measured window only. Offsets within one detector hop are unresolvable and excluded from timing means; strength is not MIDI velocity. Not native Groove Pool extraction, playback-groove measurement, or an applied template." };
    }
    return { ...target, stateVersion: after.stateVersion, gridBeats: args.gridBeats,
      ...(meter ? { meter } : {}),
      ...(feelSummary ? { feelSummary } : {}),
      nativeConversion: true, sourcePath: before.source.path, sourceWindow: measurement.window,
      candidateCount: candidates.length, gridAlignment, actions,
      limitation: "Heuristic source-only candidates and review-only actions. Offsets no larger than one 10-ms detector hop in native beat coordinates are reported but not proposed as marker edits. Each remaining marker must be dry-run against fresh Live state; neighbor/BPM constraints may reject it. Does not modify or audibly validate the clip." };
  }
  if (name === "compare_audio_reference") return compareAudioReference(args);
  if (name === "plan_audio_midi_sketch") return planAudioMidiSketch(ctx.bridge,args);
  if (name === "analyze_audio_file") return analyzeAudioFile(args.sourcePath, args);
  if (name === "analyze_audio_clip") {
    const target = { trackId: args.trackId, clipId: args.clipId };
    const before = await ctx.bridge.request("get_audio_clip_state", target);
    if (before.trackId !== target.trackId || before.clipId !== target.clipId) throw new Error("audio clip identity mismatch");
    if (typeof before.source?.path !== "string" || !before.source.path) throw new Error("clip source file is unavailable; update the bridge or locate the missing sample");
    const measurement = await analyzeAudioFile(before.source.path, args);
    const after = await ctx.bridge.request("get_audio_clip_state", target);
    if (JSON.stringify(before) !== JSON.stringify(after)) throw new Error("audio clip changed during analysis; retry against current state");
    return { ...target, stateVersion: after.stateVersion, measurement,
      ...(args.targetMidiNote !== undefined ? { clipPitchAdjustment: planClipPitchAdjustment(measurement.tuningMeasurement, after.pitch) } : {}),
      limitation: "The measurement is source audio only; it excludes clip gain, transposition, warp, envelopes, and device processing. The separate review-only pitch adjustment reads the current clip pitch but does not audibly validate the result." };
  }
  throw new Error(`unknown tool ${name}`);
}
