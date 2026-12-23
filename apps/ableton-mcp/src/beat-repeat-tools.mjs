import { assertExpectedState } from "./bridge-protocol.mjs";
import { confirmedMutation, requireExpectedState } from "./tool-write-helpers.mjs";

const BEAT_REPEAT_TOOLS = new Set([
  "set_beat_repeat_enabled",
  "set_beat_repeat_grid",
  "set_beat_repeat_interval",
]);

async function setBeatRepeatEnabled(bridge, confirmations, args) {
  requireExpectedState(args);
  const before = await bridge.request("get_beat_repeat_performance_context", {
    trackId: args.trackId, deviceId: args.deviceId
  });
  assertExpectedState(args, before);
  const repeat = before.controls?.Repeat;
  const target = args.enabled ? "On" : "Off";
  if (before.device?.className !== "BeatRepeat" || typeof args.enabled !== "boolean" ||
      !repeat?.enabled || !repeat.quantized || !Array.isArray(repeat.valueItems) ||
      repeat.valueItems.filter(label => label === target).length !== 1) {
    throw new Error("native Beat Repeat control is unavailable or ambiguous");
  }
  if (repeat.displayValue === target) throw new Error("native Beat Repeat control is already selected");
  const plan = { method: "set_beat_repeat_enabled", trackId: args.trackId, deviceId: args.deviceId,
    expectedStateVersion: args.expectedStateVersion, enabled: args.enabled, before };
  return confirmedMutation(bridge, confirmations, plan, args);
}

async function setBeatRepeatGrid(bridge, confirmations, args) {
  requireExpectedState(args);
  const before = await bridge.request("get_beat_repeat_performance_context", {
    trackId: args.trackId, deviceId: args.deviceId
  });
  assertExpectedState(args, before);
  const grid = before.controls?.Grid;
  const matches = before.gridChoices?.filter(choice => choice.displayValue === args.gridDisplayValue) ?? [];
  if (before.device?.className !== "BeatRepeat" || !grid?.enabled ||
      !Number.isInteger(grid.min) || !Number.isInteger(grid.max) ||
      matches.length !== 1 || !Number.isInteger(matches[0].value) ||
      matches[0].value < grid.min || matches[0].value > grid.max) {
    throw new Error("exact native Beat Repeat grid choice is unavailable or ambiguous");
  }
  if (matches[0].value === grid.value) throw new Error("native Beat Repeat Grid is already selected");
  const plan = { method: "set_beat_repeat_grid", trackId: args.trackId, deviceId: args.deviceId,
    expectedStateVersion: args.expectedStateVersion, gridDisplayValue: args.gridDisplayValue,
    gridValue: matches[0].value, before };
  return confirmedMutation(bridge, confirmations, plan, args);
}

async function setBeatRepeatInterval(bridge, confirmations, args) {
  requireExpectedState(args);
  const before = await bridge.request("get_beat_repeat_performance_context", {
    trackId: args.trackId, deviceId: args.deviceId
  });
  assertExpectedState(args, before);
  const interval = before.controls?.Interval;
  const matches = before.intervalChoices?.filter(choice => choice.displayValue === args.intervalDisplayValue) ?? [];
  if (before.device?.className !== "BeatRepeat" || !interval?.enabled ||
      !Number.isInteger(interval.min) || !Number.isInteger(interval.max) ||
      matches.length !== 1 || !Number.isInteger(matches[0].value) ||
      matches[0].value < interval.min || matches[0].value > interval.max) {
    throw new Error("exact native Beat Repeat interval choice is unavailable or ambiguous");
  }
  if (matches[0].value === interval.value) throw new Error("native Beat Repeat Interval is already selected");
  const plan = { method: "set_beat_repeat_interval", trackId: args.trackId, deviceId: args.deviceId,
    expectedStateVersion: args.expectedStateVersion, intervalDisplayValue: args.intervalDisplayValue,
    intervalValue: matches[0].value, before };
  return confirmedMutation(bridge, confirmations, plan, args);
}

export function isBeatRepeatTool(name) {
  return BEAT_REPEAT_TOOLS.has(name);
}

export async function callBeatRepeatTool(ctx, name, args) {
  if (name === "set_beat_repeat_enabled") return setBeatRepeatEnabled(ctx.bridge, ctx.confirmations, args);
  if (name === "set_beat_repeat_grid") return setBeatRepeatGrid(ctx.bridge, ctx.confirmations, args);
  if (name === "set_beat_repeat_interval") return setBeatRepeatInterval(ctx.bridge, ctx.confirmations, args);
  throw new Error(`unknown tool ${name}`);
}
