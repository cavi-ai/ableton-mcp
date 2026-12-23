import {getSceneLaunchContext} from "./scene-context.mjs";
import {readTakeLaneContext} from "./take-lanes.mjs";
import {takeLaneAudition} from "./take-lane-audition.mjs";

const TOOLS = new Set([
  "get_take_lane_audition_context",
  "show_take_lanes",
  "select_take_lane_audition",
  "get_take_lane_context",
  "get_scene_launch_context",
]);

export function isTakeSceneTool(name) {
  return TOOLS.has(name);
}

export async function callTakeSceneTool(ctx, name, args) {
  if (['get_take_lane_audition_context','show_take_lanes','select_take_lane_audition'].includes(name)) return takeLaneAudition(name,ctx.bridge,ctx.confirmations,ctx.takeLaneAuditionHost,args);
  if (name === "get_take_lane_context") return readTakeLaneContext(ctx.bridge,args);
  if (name === "get_scene_launch_context") return getSceneLaunchContext(ctx.bridge,args);
  throw new Error(`unknown tool ${name}`);
}
