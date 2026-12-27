import { confirmedMutation, consumeConfirmation, issueGuarded, observeDevice, requireExpectedState } from "./tool-write-helpers.mjs";
import { assertExpectedState } from "./bridge-protocol.mjs";
import {setDeviceParameterDisplay} from "./parameter-display.mjs";

async function deviceLifecycle(ctx, method, args) {
  requireExpectedState(args);
  if (method === "set_device_active" && typeof args.active !== "boolean") throw new Error("active must be boolean");
  if (method === "set_device_active") {
    const before = await ctx.bridge.request("get_device_activation_edit_context", {trackId: args.trackId, deviceId: args.deviceId});
    assertExpectedState(args, before);
    if (!before.supported) throw Error("unique native binary Device On control is unavailable");
    return confirmedMutation(ctx.bridge, ctx.confirmations, {method, trackId: args.trackId, deviceId: args.deviceId,
      expectedStateVersion: args.expectedStateVersion, active: args.active, beforeDevice: before.device, before,
      warning: "Changes only this device's local Device On control, preserving focus/playback. An enclosing rack can keep the device effectively inactive. Active or unknown Device On automation refuses. Partial work remains without rollback or replay; readback does not prove audible bypass or equal loudness."}, args);
  }
  const observed = await observeDevice(ctx.bridge, args);
  assertExpectedState({ expectedStateVersion: args.expectedStateVersion, trackId: args.trackId }, observed);
  const device = observed.device;
  const plan = {
    method, trackId: args.trackId, deviceId: args.deviceId,
    expectedStateVersion: args.expectedStateVersion, beforeDevice: device
  };
  if (method === "move_device") {
    if (!Number.isSafeInteger(args.targetPosition) || args.targetPosition < 0) throw new Error("targetPosition must be a nonnegative integer");
    plan.targetPosition = args.targetPosition;
  }
  return confirmedMutation(ctx.bridge, ctx.confirmations, plan, args);
}

async function setDeviceSidechainRouting(ctx, args) {
  requireExpectedState(args);
  const keys = ["sourceTypeId", "sourceChannelId"].filter(key => args[key] !== undefined);
  if (keys.length !== 1) throw new Error("exactly one sidechain source type or channel change is required");
  const key = keys[0];
  if (typeof args[key] !== "string") throw new Error(`${key} must be a string`);
  const before = await ctx.bridge.request("get_device_sidechain_edit_context", { trackId: args.trackId, deviceId: args.deviceId });
  assertExpectedState(args, before);
  if (!before.identityToken || before.trackId !== args.trackId || before.deviceId !== args.deviceId) {
    throw new Error("native sidechain context required; update the Live bridge");
  }
  if (!before.sidechain.supported) throw new Error("device sidechain routing is unsupported");
  if (before.frozen !== false || !before.recordingOff || !before.launchesClear) {
    throw new Error("sidechain routing requires known inactive recording, count-in and pending launches and an unfrozen owner");
  }
  const isType = key === "sourceTypeId";
  const matches = before.sidechain[isType ? "availableTypes" : "availableChannels"].filter(option => option.id === args[key]);
  if (!matches.length) throw new Error(`unknown ${key} ${args[key]}`);
  if (matches.length !== 1) throw new Error(`ambiguous ${key} ${args[key]}`);
  return confirmedMutation(ctx.bridge, ctx.confirmations, { method: "set_device_sidechain_routing", trackId: args.trackId,
    deviceId: args.deviceId, expectedStateVersion: args.expectedStateVersion, before,
    changes: { [key]: { previous: before.sidechain[isType ? "type" : "channel"], value: matches[0] } } }, args);
}

const TOOLS = new Set([
  "set_device_parameter_display",
  "get_device_activation_context",
  "set_device_active",
  "delete_device",
  "move_device",
  "set_device_sidechain_routing",
]);

export function isDeviceLifecycleTool(name) {
  return TOOLS.has(name);
}

export async function callDeviceLifecycleTool(ctx, name, args) {
  if (name === "set_device_parameter_display") return setDeviceParameterDisplay(ctx.bridge,ctx.confirmations,args);
  if (name === "get_device_activation_context") return ctx.bridge.request(name, {trackId: args.trackId, deviceId: args.deviceId});
  if (name === "set_device_active" || name === "delete_device" || name === "move_device") return deviceLifecycle(ctx, name, args);
  if (name === "set_device_sidechain_routing") return setDeviceSidechainRouting(ctx, args);
  throw new Error(`unknown tool ${name}`);
}
