import { assertExpectedState } from "./bridge-protocol.mjs";
import { issueGuarded, observeDevice, requireExpectedState } from "./tool-write-helpers.mjs";

const DEVICE_PARAMETER_TOOLS = new Set([
  "capture_device_parameter_snapshot",
  "recall_device_parameter_snapshot",
  "set_device_parameters",
]);

function targetDisplayValue(parameter, value) {
  if (!parameter.quantized) return null;
  const native = parameter.nativeChoiceLabels?.find(choice => choice.value === value);
  if (native) return native.displayValue;
  if (!Array.isArray(parameter.valueItems)) return null;
  const index = Math.round(value - parameter.min);
  if (Math.abs(parameter.min + index - value) > Number.EPSILON) return null;
  return parameter.valueItems[index] ?? null;
}

function resolveParameterValue(parameter, requested) {
  if (typeof requested !== "string") return Math.max(parameter.min, Math.min(parameter.max, Number(requested)));
  if (!parameter.quantized) throw new Error(`parameter ${parameter.id} is not quantized`);
  const choices = parameter.valueItems?.length
    ? parameter.valueItems.map((label, index) => ({ value: parameter.min + index, label }))
    : (parameter.nativeChoiceLabels || []).map(choice => ({ value: choice.value, label: choice.displayValue }));
  const matches = choices.filter(choice => choice.label === requested);
  if (!matches.length) throw new Error(`unknown choice label for parameter ${parameter.id}`);
  if (matches.length !== 1) throw new Error(`ambiguous choice label for parameter ${parameter.id}`);
  return matches[0].value;
}


async function setDeviceParameters(bridge, confirmations, args, snapshot) {
  requireExpectedState(args);
  const observed = await bridge.request("get_device_parameter_edit_context", {
    trackId: args.trackId,
    deviceId: args.deviceId
  });
  assertExpectedState(args, observed);
  let beforeDevice;
  let requestedChanges = args.changes;
  if (snapshot !== undefined) {
    if (snapshot?.format !== "cavi-device-parameters-v1" || !Array.isArray(snapshot.parameters)) throw new Error("invalid parameter snapshot format");
    const identity = await observeDevice(bridge, args);
    assertExpectedState({ expectedStateVersion: args.expectedStateVersion, trackId: args.trackId }, identity);
    beforeDevice = identity.device;
    if (beforeDevice.className !== snapshot.deviceClass) throw new Error("snapshot device class mismatch");
    if (snapshot.parameters.length !== observed.parameters.length) throw new Error("snapshot parameter layout mismatch");
    requestedChanges = snapshot.parameters.flatMap((saved, index) => {
      const native = observed.parameters[index];
      for (const field of ["originalName", "min", "max", "quantized", "valueItems"]) {
        if (JSON.stringify(saved[field]) !== JSON.stringify(native[field])) throw new Error("snapshot parameter layout mismatch");
      }
      if (!Number.isFinite(saved.value) || saved.value < native.min || saved.value > native.max ||
          (native.quantized && !Number.isInteger(saved.value))) throw new Error("snapshot parameter value outside native range");
      if (saved.value === native.value) return [];
      if (!native.enabled) throw new Error(`parameter ${native.id} is disabled`);
      return [{ id: native.id, value: saved.value }];
    });
    if (!requestedChanges.length) throw new Error("snapshot already matches; no parameter changes required");
  }
  const allowed = new Map(observed.parameters.map((parameter) => [parameter.id, parameter]));
  const changes = requestedChanges.map((change) => {
    const parameter = allowed.get(change.id);
    if (!parameter) throw new Error(`parameter ${change.id} is not allowlisted`);
    if (!parameter.enabled) throw new Error(`parameter ${change.id} is disabled`);
    const value = resolveParameterValue(parameter, change.value);
    return {
      id: change.id,
      name: parameter.name,
      originalName: parameter.originalName,
      previousValue: parameter.value,
      previousDisplayValue: parameter.displayValue,
      previousAutomationState: parameter.automationState ?? null,
      requestedValue: change.value,
      value,
      targetDisplayValue: targetDisplayValue(parameter, value)
    };
  });
  const recordingCandidate = changes.find(change =>
    (change.originalName || change.name)?.trim().toLowerCase() === "state" &&
    ["Record", "Overdub"].includes(change.targetDisplayValue));
  let contentMutationRisk;
  if (recordingCandidate) {
    const identity = beforeDevice ? { stateVersion: observed.stateVersion, device: beforeDevice }
      : await observeDevice(bridge, args);
    assertExpectedState({ expectedStateVersion: args.expectedStateVersion, trackId: args.trackId }, identity);
    if (identity.device.className === "Looper") {
      contentMutationRisk = { kind: "recorded_loop_content",
        targetState: recordingCandidate.targetDisplayValue,
        parameterRollbackRestoresContent: false };
    }
  }
  const plan = {
    method: "set_device_parameters",
    trackId: args.trackId,
    deviceId: args.deviceId,
    expectedStateVersion: args.expectedStateVersion,
    ...(beforeDevice ? { beforeDevice, beforeParameters: observed.parameters } : {}),
    ...(observed.editContext ? { beforeEditContext: observed.editContext } : {}),
    changes,
    automationWarning: "A parameter write may override automation. Automation state is current ownership, not envelope contents; null means unavailable. Restoring a value does not restore automation playback or history.",
    ...(contentMutationRisk ? { contentMutationRisk } : {})
  };
  const issued = issueGuarded(confirmations, plan, args);
  if (issued) return issued;
  const result = await bridge.request("set_device_parameters", plan);
  if (result.stateVersion !== args.expectedStateVersion + 1 || result.trackId !== args.trackId ||
      result.deviceId !== args.deviceId || !Array.isArray(result.observedChanges) ||
      result.observedChanges.length !== changes.length ||
      changes.some((change, index) => result.observedChanges[index]?.id !== change.id ||
        !Number.isFinite(result.observedChanges[index]?.value) ||
        Math.abs(result.observedChanges[index].value - change.value) > 1e-6)) {
    throw new Error("parameter readback mismatch; write may have applied; re-read device parameters before retrying");
  }
  return {
    dryRun: false,
    requested: plan,
    observed: result,
    timestamp: new Date().toISOString(),
    rollback: contentMutationRisk
      ? "No automatic rollback for recorded loop content; changing the State parameter back does not restore captured audio."
      : "Re-read before restoring only the requested values; preserve intervening edits. Restoring a value does not restore automation playback, envelope contents or hidden plug-in state."
  };
}

async function captureDeviceParameterSnapshot(ctx, args) {
  const target = { trackId: args.trackId, deviceId: args.deviceId };
  const before = await observeDevice(ctx.bridge, target);
  const parameters = await ctx.bridge.request("list_device_parameters", target);
  const after = await observeDevice(ctx.bridge, target);
  if (JSON.stringify(before) !== JSON.stringify(after) || before.stateVersion !== parameters.stateVersion ||
      parameters.trackId !== args.trackId || parameters.deviceId !== args.deviceId) throw new Error("device changed during capture");
  if (!before.device.className) throw new Error("device class is unavailable");
  return { ...target, stateVersion: parameters.stateVersion, snapshot: {
    format: "cavi-device-parameters-v1", deviceClass: before.device.className,
    parameters: parameters.parameters.map(p => ({ originalName: p.originalName, min: p.min, max: p.max,
      quantized: p.quantized, valueItems: p.valueItems, value: p.value })),
  }, limitation: "Exposed parameters only. Not a native preset: excludes hidden plugin state, samples, macro mappings and automation. Persist the snapshot JSON in your own local file." };
}

export function isDeviceParameterTool(name) {
  return DEVICE_PARAMETER_TOOLS.has(name);
}

export async function callDeviceParameterTool(ctx, name, args) {
  if (name === "capture_device_parameter_snapshot") return captureDeviceParameterSnapshot(ctx, args);
  if (name === "recall_device_parameter_snapshot") return setDeviceParameters(ctx.bridge, ctx.confirmations, args, args.snapshot);
  if (name === "set_device_parameters") return setDeviceParameters(ctx.bridge, ctx.confirmations, args);
  throw new Error(`unknown tool ${name}`);
}
