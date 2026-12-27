import { hashPlan } from "./confirmation-store.mjs";
import { beginGuardedWrite, consumeConfirmation as consumeGuardedConfirmation, guardedWrite } from "./guarded-write.mjs";

export const observedPlanChanged = "confirmation plan hash mismatch: observed plan changed";

export function requireExpectedState(args) {
  if (!Number.isInteger(args.expectedStateVersion)) {
    throw new Error("expectedStateVersion is required for mutations");
  }
}

export function confirmationArgs(plan, args) {
  return args.planHash === undefined ? { ...args, planHash: hashPlan(plan) } : args;
}

export function consumeConfirmation(confirmations, plan, args) {
  return consumeGuardedConfirmation(confirmations, plan, confirmationArgs(plan, args), observedPlanChanged);
}

export function issueGuarded(confirmations, plan, args, preview) {
  return beginGuardedWrite(confirmations, plan, confirmationArgs(plan, args), { mismatch: observedPlanChanged, preview });
}

export async function confirmedMutation(bridge, confirmations, plan, args) {
  return guardedWrite(confirmations, plan, confirmationArgs(plan, args),
    { mismatch: observedPlanChanged, execute: () => bridge.request(plan.method, plan) });
}

export async function observeDevice(bridge, args, observation) {
  if (typeof args.deviceId === "string" && args.deviceId.includes("/")) {
    const observed = observation ?? await bridge.request("get_device_hierarchy", { trackId: args.trackId, deviceId: args.deviceId });
    if (observed.device?.id !== args.deviceId) throw new Error(`unknown device ${args.deviceId}`);
    return observed;
  }
  const observed = observation ?? await bridge.request("list_devices", { trackId: args.trackId });
  const device = observed.devices.find(({ id }) => id === args.deviceId);
  if (!device) throw new Error(`unknown device ${args.deviceId}`);
  return { ...observed, device };
}
