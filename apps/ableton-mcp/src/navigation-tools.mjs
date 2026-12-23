import {showLiveObject} from "./live-navigation.mjs";

const TOOLS = new Set([
  "show_live_object",
]);

export function isNavigationTool(name) {
  return TOOLS.has(name);
}

export async function callNavigationTool(ctx, name, args) {
  if (name === 'show_live_object') return showLiveObject(ctx.bridge, ctx.confirmations, args);
  throw new Error(`unknown tool ${name}`);
}
