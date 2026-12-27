import { confirmedMutation, consumeConfirmation, issueGuarded, observeDevice, requireExpectedState } from "./tool-write-helpers.mjs";
import {copyArrangementClip} from './arrangement-copy.mjs';
import {moveArrangementClip} from './arrangement-move.mjs';
import {removeClip} from './clip-removal.mjs';
import { assertExpectedState } from "./bridge-protocol.mjs";

function finiteRange(value, field, min, max) {
  const number = Number(value);
  if (!Number.isFinite(number) || number < min || number > max) throw new Error(`${field} must be from ${min} to ${max}`);
  return number;
}

async function mutateArrangementClip(ctx, method, args) {
  if (method === "delete_arrangement_clip") return removeClip(ctx.bridge, ctx.confirmations, method, args);
  requireExpectedState(args);
  const observed = await ctx.bridge.request("list_arrangement_clips", { trackId: args.trackId });
  assertExpectedState(args, observed);
  const before = observed.clips.find(({ id }) => id === args.clipId);
  if (!before) throw new Error(`unknown Arrangement clip ID ${args.clipId}`);
  const plan = { method, trackId: args.trackId, clipId: args.clipId, expectedStateVersion: args.expectedStateVersion, before };
  if (method === "move_arrangement_clip") {
    plan.startBeats = finiteRange(args.startBeats, "startBeats", 0, Number.MAX_SAFE_INTEGER);
    const end = plan.startBeats + before.lengthBeats;
    if (!Number.isFinite(end) || end > Number.MAX_SAFE_INTEGER || before.lengthBeats <= 0) throw new Error(`${method === "move_arrangement_clip" ? "move" : "duplication"} interval is invalid`);
    if (observed.clips.some((clip) => (method !== "move_arrangement_clip" || clip.id !== before.id) && plan.startBeats < clip.endBeats && end > clip.startBeats)) throw new Error(`${method === "move_arrangement_clip" ? "move" : "duplication"} would overlap another Arrangement clip`);
    plan.beforeArrangement = observed.clips;
  }
  return confirmedMutation(ctx.bridge, ctx.confirmations, plan, args);
}

async function placeSessionClipInArrangement(ctx, args) {
  requireExpectedState(args);
  const before = await ctx.bridge.request("get_session_clip_arrangement_source", { trackId: args.trackId, clipId: args.clipId });
  assertExpectedState(args, before);
  const source = before.source;
  if (!source?.hasClip) throw new Error("source clip is empty or unknown");
  if (!before.sourceGuard?.identityToken || !before.sourceGuard?.contentSha256) throw new Error("updated bridge Arrangement source context required");
  const startBeats = finiteRange(args.startBeats, "startBeats", 0, Number.MAX_SAFE_INTEGER);
  const placement = before.placement;
  if (placement?.unit !== 'beats' || !Number.isFinite(placement.lengthBeats) || placement.lengthBeats <= 0)
    throw new Error('updated bridge placement range required; reload the bridge with this server');
  const endBeats = startBeats + placement.lengthBeats;
  if (!Number.isSafeInteger(Math.ceil(endBeats))) throw new Error("placement end exceeds supported beat range");
  if (before.beforeArrangement.length >= 4096) throw new Error('Arrangement placement needs capacity below 4096 clips');
  if (before.beforeArrangement.some((clip) => startBeats < clip.endBeats && endBeats > clip.startBeats)) throw new Error("placement would overlap existing Arrangement clips");
  return confirmedMutation(ctx.bridge, ctx.confirmations, { method: "place_session_clip_in_arrangement", trackId: args.trackId,
    clipId: args.clipId, expectedStateVersion: args.expectedStateVersion, startBeats, endBeats, source, placement,
    beforeArrangement: before.beforeArrangement, sourceGuard: before.sourceGuard }, args);
}

const TOOLS = new Set([
  "place_session_clip_in_arrangement",
  "duplicate_arrangement_clip",
  "move_arrangement_clip",
  "delete_arrangement_clip",
  "copy_arrangement_clip_to_track",
]);

export function isArrangementClipTool(name) {
  return TOOLS.has(name);
}

export async function callArrangementClipTool(ctx, name, args) {
  if (name === "place_session_clip_in_arrangement") return placeSessionClipInArrangement(ctx, args);
  if (name === "duplicate_arrangement_clip") return copyArrangementClip(ctx.bridge, ctx.confirmations, args, {sameTrack: true});
  if (name === "move_arrangement_clip") return moveArrangementClip(ctx.bridge, ctx.confirmations, args);
  if (name === "delete_arrangement_clip") return mutateArrangementClip(ctx, name, args);
  if (name === "copy_arrangement_clip_to_track") return copyArrangementClip(ctx.bridge,ctx.confirmations,args);
  throw new Error(`unknown tool ${name}`);
}
