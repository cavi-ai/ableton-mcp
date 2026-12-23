import { assertExpectedState } from "./bridge-protocol.mjs";
import { confirmedMutation, requireExpectedState } from "./tool-write-helpers.mjs";

const RACK_TOOLS = new Set([
  "move_device_to_chain",
  "set_drum_pad_state",
  "set_rack_chain_mixer",
  "rename_rack_chain",
  "set_rack_chain_note_routing",
  "create_rack_chain",
  "adjust_rack_macro_count",
  "map_rack_macro_to_parameter",
  "set_rack_macro_mapping_edge",
  "rename_rack_macro",
  "store_rack_macro_variation",
  "recall_rack_macro_variation",
  "delete_rack_macro_variation",
  "randomize_rack_macros",
  "get_device_ab_context",
  "copy_device_ab_slot",
  "select_device_ab_slot",
]);

export function isRackTool(name) {
  return RACK_TOOLS.has(name);
}

export async function callRackTool(ctx, name, args) {
  if (name === "move_device_to_chain") {
    requireExpectedState(args);
    const match = typeof args.targetChainId === "string" && /^(.*)\/(?:return-)?chain-(\d+)$/.exec(args.targetChainId);
    if (!match) throw new Error("invalid target chain ID");
    if (args.targetChainId.startsWith(`${args.deviceId}/`)) throw new Error("cannot move a rack into its own descendant");
    const source = await ctx.bridge.request("get_device_hierarchy", { trackId: args.trackId, deviceId: args.deviceId });
    assertExpectedState({ expectedStateVersion: args.expectedStateVersion, trackId: args.trackId }, source);
    if (source.device?.id !== args.deviceId) throw new Error("source device identity mismatch");
    const target = await ctx.bridge.request("get_device_hierarchy", { trackId: args.targetTrackId, deviceId: match[1] });
    assertExpectedState({ expectedStateVersion: args.expectedStateVersion, trackId: args.targetTrackId }, target);
    if (target.device?.id !== match[1] || !target.device.canHaveChains) throw new Error("target rack identity mismatch");
    const chain = [...target.device.chains, ...(target.device.returnChains ?? [])].find((item) => item.id === args.targetChainId);
    if (!chain) throw new Error("unknown target chain");
    if (!Number.isSafeInteger(args.targetPosition) || args.targetPosition < 0 || args.targetPosition > chain.devices.length) throw new Error("invalid target chain insertion index");
    return confirmedMutation(ctx.bridge, ctx.confirmations, { method: name, trackId: args.trackId, deviceId: args.deviceId,
      targetTrackId: args.targetTrackId, targetChainId: args.targetChainId, targetPosition: args.targetPosition,
      warning: "Moving devices between rack chains may remove macro mappings. Moving the device back does not restore those mappings. Save a rack preset before moving mapped devices; reload that preset for full recall. Inspect parameter enabled states and macro behavior after movement.",
      expectedStateVersion: args.expectedStateVersion, beforeDevice: source.device, beforeTargetRack: target.device }, args);
  }
  if (name === "set_drum_pad_state") {
    requireExpectedState(args);
    const observed = await ctx.bridge.request("get_device_hierarchy", { trackId: args.trackId, deviceId: args.deviceId });
    assertExpectedState(args, { ...observed, deviceId: observed.device?.id });
    const rack = observed.device;
    if (rack?.id !== args.deviceId || !rack.canHaveDrumPads) throw new Error("device has no drum pads");
    if (!Number.isInteger(args.note) || args.note < 0 || args.note > 127) throw new Error("pad note must be an integer from 0 to 127");
    if (!rack.drumPads.some(pad => pad.note === args.note)) throw new Error("unknown populated drum pad");
    const changes = {};
    for (const key of ["mute", "solo"]) {
      if (args[key] === undefined) continue;
      if (typeof args[key] !== "boolean") throw new Error(`${key} must be boolean`);
      changes[key] = args[key];
    }
    if (!Object.keys(changes).length) throw new Error("no drum pad changes requested");
    if (changes.mute === true && changes.solo === true) throw new Error("a drum pad cannot be requested muted and soloed simultaneously");
    return confirmedMutation(ctx.bridge, ctx.confirmations, { method: name, trackId: args.trackId, deviceId: args.deviceId,
      note: args.note, expectedStateVersion: args.expectedStateVersion, beforeDevice: rack, changes,
      undoLimitation: "Do not rely on Live undo for pad solo; restore the observed pad state explicitly when needed." }, args);
  }
  if (name === "set_rack_chain_mixer" || name === "rename_rack_chain" || name === "set_rack_chain_note_routing") {
    requireExpectedState(args);
    const observed = await ctx.bridge.request("get_device_hierarchy", { trackId: args.trackId, deviceId: args.deviceId });
    assertExpectedState(args, { ...observed, deviceId: observed.device?.id });
    const rack = observed.device;
    if (rack?.id !== args.deviceId || !rack.canHaveChains) throw new Error("target rack identity mismatch");
    const availableChains = name === "set_rack_chain_note_routing"
      ? rack.chains : [...rack.chains, ...(rack.returnChains ?? [])];
    const chain = availableChains.find(item => item.id === args.chainId);
    if (!chain) throw new Error("unknown rack chain");
    if (name === "set_rack_chain_note_routing") {
      if (!rack.canHaveDrumPads) throw new Error("note routing requires a Drum Rack");
      const changes = {};
      for (const key of ["inputNote", "outputNote"]) {
        if (args[key] === undefined) continue;
        if (!Number.isInteger(args[key]) || args[key] < 0 || args[key] > 127 || !Number.isInteger(chain.noteRouting?.[key])) throw new Error("chain note routing requires available MIDI notes from 0 to 127");
        changes[key] = args[key];
      }
      if (!Object.keys(changes).length) throw new Error("no chain note routing changes requested");
      return confirmedMutation(ctx.bridge, ctx.confirmations, { method: name, trackId: args.trackId, deviceId: args.deviceId,
        chainId: args.chainId, expectedStateVersion: args.expectedStateVersion, beforeDevice: rack, changes,
        warning: "Reassigning onto an occupied pad layers chains; it does not replace or delete the destination sound." }, args);
    }
    if (name === "rename_rack_chain") {
      if (typeof args.name !== "string" || !args.name.trim()) throw new Error("chain name must not be empty");
      const isReturn = (rack.returnChains ?? []).some(item => item.id === args.chainId);
      return confirmedMutation(ctx.bridge, ctx.confirmations, { method: name, trackId: args.trackId, deviceId: args.deviceId,
        chainId: args.chainId, expectedStateVersion: args.expectedStateVersion, beforeDevice: rack, name: args.name,
        ...(isReturn ? { nameBehavior: "raw-return-label",
          warning: "Live adds the return letter prefix to the requested raw label. Read the observed name; do not restore a prefixed display name verbatim, or its prefix will be duplicated. Requested text is never stripped automatically." } : {}) }, args);
    }
    const changes = {};
    for (const key of ["volume", "pan", "mute", "solo"]) {
      if (args[key] === undefined) continue;
      const native = chain.mixer?.[key];
      if (key === "mute" || key === "solo") {
        if (typeof args[key] !== "boolean" || typeof native !== "boolean") throw new Error(`${key} is not writable`);
      } else if (!Number.isFinite(args[key]) || !native?.enabled || args[key] < native.min || args[key] > native.max) throw new Error(`${key} is outside the writable native range`);
      changes[key] = args[key];
    }
    if (args.sends !== undefined) {
      if (!Array.isArray(args.sends) || !args.sends.length) throw new Error("send changes must be a nonempty array");
      const seen = new Set();
      changes.sends = args.sends.map(change => {
        if (!change || typeof change !== "object" || Object.keys(change).sort().join(",") !== "index,value") throw new Error("invalid send change");
        const native = chain.mixer?.sends?.find(send => send.index === change.index);
        if (!Number.isSafeInteger(change.index) || change.index < 0 || seen.has(change.index) || !native) throw new Error("unknown or duplicate send index");
        seen.add(change.index);
        if (!native.enabled || !Number.isFinite(change.value) || change.value < native.min || change.value > native.max) throw new Error("send is outside the writable native range");
        return { index: change.index, value: change.value };
      });
    }
    if (!Object.keys(changes).length) throw new Error("no chain mixer changes requested");
    return confirmedMutation(ctx.bridge, ctx.confirmations, { method: name, trackId: args.trackId, deviceId: args.deviceId,
      chainId: args.chainId, expectedStateVersion: args.expectedStateVersion, beforeDevice: rack, changes,
      undoLimitation: "Live undo restores chain volume, pan, and mute, but not solo. Restore solo explicitly from beforeDevice when needed.",
      ...(changes.sends ? { warning: "Send indices follow native rack-return order. Return-to-return sends may create feedback; inspect the full return routing before confirming. Restore observed send values explicitly when needed." } : {}) }, args);
  }
  if (name === "create_rack_chain") {
    requireExpectedState(args);
    const observed = await ctx.bridge.request("get_device_hierarchy", { trackId: args.trackId, deviceId: args.deviceId });
    assertExpectedState(args, { ...observed, deviceId: observed.device?.id });
    const rack = observed.device;
    if (rack?.id !== args.deviceId || !rack.canHaveChains || !Array.isArray(rack.chains)) throw new Error("device does not support rack chain creation");
    const index = args.index === undefined ? rack.chains.length : args.index;
    if (!Number.isInteger(index) || index < 0 || index > rack.chains.length) throw new Error("invalid rack chain insertion index");
    if (typeof args.name !== "string" || !args.name.trim()) throw new Error("rack chain name must not be empty");
    return confirmedMutation(ctx.bridge, ctx.confirmations, { method: name, trackId: args.trackId, deviceId: args.deviceId,
      expectedStateVersion: args.expectedStateVersion, beforeDevice: rack, index, name: args.name }, args);
  }
  if (name === "adjust_rack_macro_count") {
    requireExpectedState(args);
    if (args.action !== "add" && args.action !== "remove") throw new Error("invalid rack macro action");
    const observed = await ctx.bridge.request("get_device_hierarchy", { trackId: args.trackId, deviceId: args.deviceId });
    assertExpectedState(args, { ...observed, deviceId: observed.device?.id });
    const rack = observed.device;
    if (rack?.id !== args.deviceId || !rack.canHaveChains || !rack.rackMacros) throw new Error("device does not expose rack macros");
    if (args.action === "remove" && rack.rackMacros.hasMappings) throw new Error("cannot remove a macro while any rack macro is mapped");
    return confirmedMutation(ctx.bridge, ctx.confirmations, { method: name, trackId: args.trackId, deviceId: args.deviceId,
      expectedStateVersion: args.expectedStateVersion, beforeDevice: rack, action: args.action,
      warning: "Live chooses the size of each native adjustment; inspect the returned visibleCount. Removing an unmapped visible macro may still change controller layout." }, args);
  }
  if (name === "map_rack_macro_to_parameter") {
    requireExpectedState(args);
    const observed = await ctx.bridge.request("get_device_hierarchy", { trackId: args.trackId, deviceId: args.deviceId });
    assertExpectedState(args, { ...observed, deviceId: observed.device?.id });
    const rack = observed.device;
    if (rack?.id !== args.deviceId || !rack.canHaveChains || !rack.rackMacros || !Array.isArray(rack.rackMacros.mappings)) {
      throw new Error("rack does not expose native macro mappings");
    }
    const descendants = (device) => (device.chains ?? []).concat(device.returnChains ?? [])
      .flatMap(chain => (chain.devices ?? []).flatMap(child => [child, ...descendants(child)]));
    if (typeof args.targetDeviceId !== "string" || !descendants(rack).some(device => device.id === args.targetDeviceId)) {
      throw new Error("target must be an exact descendant of the rack");
    }
    if (!Number.isSafeInteger(args.macroIndex) || args.macroIndex < 0 || args.macroIndex >= rack.rackMacros.visibleCount) {
      throw new Error("macro index is outside the visible range");
    }
    const target = await ctx.bridge.request("list_device_parameters", { trackId: args.trackId, deviceId: args.targetDeviceId });
    assertExpectedState({ ...args, deviceId: args.targetDeviceId }, target);
    if (target.deviceId !== args.targetDeviceId || !Array.isArray(target.parameters)) throw new Error("target parameter identity mismatch");
    const parameter = target.parameters.find(item => item.id === args.parameterId);
    if (!parameter || !parameter.enabled) throw new Error("target parameter is unavailable or disabled");
    return confirmedMutation(ctx.bridge, ctx.confirmations, { method: name, trackId: args.trackId, deviceId: args.deviceId,
      targetDeviceId: args.targetDeviceId, parameterId: args.parameterId, macroIndex: args.macroIndex,
      expectedStateVersion: args.expectedStateVersion, beforeDevice: rack,
      beforeTargetParameters: target.parameters,
      warning: "Live may apply its default mapping range. Inspect the returned mapping and parameter behavior after applying; native undo is the recovery path." }, args);
  }
  if (name === "set_rack_macro_mapping_edge") {
    requireExpectedState(args);
    const observed = await ctx.bridge.request("get_device_hierarchy", { trackId: args.trackId, deviceId: args.deviceId });
    assertExpectedState(args, { ...observed, deviceId: observed.device?.id });
    const rack = observed.device;
    if (rack?.id !== args.deviceId || !rack.canHaveChains || !Array.isArray(rack.rackMacros?.mappings)) {
      throw new Error("rack does not expose native macro mappings");
    }
    if (!Number.isSafeInteger(args.macroIndex) || args.macroIndex < 0 || args.macroIndex >= rack.rackMacros.visibleCount) {
      throw new Error("macro index is outside the visible range");
    }
    const mappings = rack.rackMacros.mappings.filter(mapping => mapping.macroIndex === args.macroIndex);
    if (mappings.length !== 1) throw new Error("range editing requires exactly one mapping on this macro");
    const mapping = mappings[0];
    if (mapping.parameterQuantized) throw new Error("quantized mapping range semantics are unavailable");
    if (args.edge !== "min" && args.edge !== "max") throw new Error("mapping edge must be min or max");
    if (!Number.isFinite(args.value) || args.value < mapping.parameterMin || args.value > mapping.parameterMax) {
      throw new Error("mapping edge is outside the native parameter range");
    }
    return confirmedMutation(ctx.bridge, ctx.confirmations, { method: name, trackId: args.trackId, deviceId: args.deviceId,
      macroIndex: args.macroIndex, edge: args.edge, value: args.value,
      expectedStateVersion: args.expectedStateVersion, beforeDevice: rack,
      warning: "This changes one endpoint of the only observed mapping on the macro. Reversed ranges are possible; inspect the returned range and parameter behavior. Live undo is the recovery path." }, args);
  }
  if (name === "rename_rack_macro") {
    requireExpectedState(args);
    const observed = await ctx.bridge.request("get_device_hierarchy", { trackId: args.trackId, deviceId: args.deviceId });
    assertExpectedState(args, { ...observed, deviceId: observed.device?.id });
    const rack = observed.device;
    if (rack?.id !== args.deviceId || !rack.canHaveChains || !Array.isArray(rack.rackMacros?.controls) ||
        !Number.isSafeInteger(args.macroIndex) || rack.rackMacros.controls[args.macroIndex]?.macroIndex !== args.macroIndex) {
      throw new Error("macro name readback is unavailable for this index");
    }
    if (typeof args.name !== "string" || !args.name.trim()) throw new Error("macro name must not be empty");
    return confirmedMutation(ctx.bridge, ctx.confirmations, { method: name, trackId: args.trackId, deviceId: args.deviceId,
      macroIndex: args.macroIndex, name: args.name,
      expectedStateVersion: args.expectedStateVersion, beforeDevice: rack }, args);
  }
  if (name === "store_rack_macro_variation") {
    requireExpectedState(args);
    const observed = await ctx.bridge.request("get_device_hierarchy", { trackId: args.trackId, deviceId: args.deviceId });
    assertExpectedState(args, { ...observed, deviceId: observed.device?.id });
    const rack = observed.device;
    if (rack?.id !== args.deviceId || !rack.canHaveChains || !rack.rackMacros?.hasMappings) {
      throw new Error("rack must expose at least one mapped macro");
    }
    const parameters = await ctx.bridge.request("list_device_parameters", { trackId: args.trackId, deviceId: args.deviceId });
    assertExpectedState(args, parameters);
    if (parameters.deviceId !== args.deviceId || !Array.isArray(parameters.parameters)) throw new Error("rack parameter identity mismatch");
    const result = await confirmedMutation(ctx.bridge, ctx.confirmations, { method: name, trackId: args.trackId, deviceId: args.deviceId,
      expectedStateVersion: args.expectedStateVersion, beforeDevice: rack, beforeParameters: parameters.parameters,
      limitation: "Live does not expose the stored variation's target values or mapping destinations." }, args);
    if (!result.dryRun) {
      const previousCount = rack.rackMacros.variationCount;
      result.observed.storedVariationIndex = result.observed.stored === true &&
        Number.isSafeInteger(previousCount) && previousCount >= 0 &&
        result.observed.device?.rackMacros?.variationCount === previousCount + 1 ? previousCount : null;
    }
    return result;
  }
  if (name === "recall_rack_macro_variation") {
    requireExpectedState(args);
    const observed = await ctx.bridge.request("get_device_hierarchy", { trackId: args.trackId, deviceId: args.deviceId });
    assertExpectedState(args, { ...observed, deviceId: observed.device?.id });
    const rack = observed.device;
    if (rack?.id !== args.deviceId || !rack.canHaveChains || !rack.rackMacros?.hasMappings) {
      throw new Error("rack must expose at least one mapped macro");
    }
    if (!Number.isInteger(args.variationIndex) || args.variationIndex < 0 || args.variationIndex >= rack.rackMacros.variationCount) {
      throw new Error("variation index is outside the available range");
    }
    const parameters = await ctx.bridge.request("list_device_parameters", { trackId: args.trackId, deviceId: args.deviceId });
    assertExpectedState(args, parameters);
    if (parameters.deviceId !== args.deviceId || !Array.isArray(parameters.parameters)) throw new Error("rack parameter identity mismatch");
    return confirmedMutation(ctx.bridge, ctx.confirmations, { method: name, trackId: args.trackId, deviceId: args.deviceId,
      expectedStateVersion: args.expectedStateVersion, beforeDevice: rack, beforeParameters: parameters.parameters,
      variationIndex: args.variationIndex,
      limitation: "Live does not expose saved variation contents before recall; inspect returned parameters." }, args);
  }
  if (name === "delete_rack_macro_variation") {
    requireExpectedState(args);
    const observed = await ctx.bridge.request("get_device_hierarchy", { trackId: args.trackId, deviceId: args.deviceId });
    assertExpectedState(args, { ...observed, deviceId: observed.device?.id });
    const rack = observed.device;
    if (rack?.id !== args.deviceId || !rack.canHaveChains || !rack.rackMacros) throw new Error("device does not expose rack variations");
    if (!Number.isInteger(args.variationIndex) || args.variationIndex < 0 || args.variationIndex >= rack.rackMacros.variationCount) {
      throw new Error("variation index is outside the available range");
    }
    const parameters = await ctx.bridge.request("list_device_parameters", { trackId: args.trackId, deviceId: args.deviceId });
    assertExpectedState(args, parameters);
    if (parameters.deviceId !== args.deviceId || !Array.isArray(parameters.parameters)) throw new Error("rack parameter identity mismatch");
    return confirmedMutation(ctx.bridge, ctx.confirmations, { method: name, trackId: args.trackId, deviceId: args.deviceId,
      expectedStateVersion: args.expectedStateVersion, beforeDevice: rack, beforeParameters: parameters.parameters,
      variationIndex: args.variationIndex,
      warning: "Saved variation contents are not exposed by Live; deleting this variation may not be reconstructable. Live undo behavior is unverified." }, args);
  }
  if (name === "randomize_rack_macros") {
    requireExpectedState(args);
    const observed = await ctx.bridge.request("get_device_hierarchy", { trackId: args.trackId, deviceId: args.deviceId });
    assertExpectedState(args, { ...observed, deviceId: observed.device?.id });
    const rack = observed.device;
    if (rack?.id !== args.deviceId || !rack.canHaveChains || !rack.rackMacros?.hasMappings) {
      throw new Error("rack must expose at least one mapped macro");
    }
    const parameters = await ctx.bridge.request("list_device_parameters", { trackId: args.trackId, deviceId: args.deviceId });
    assertExpectedState(args, parameters);
    if (parameters.deviceId !== args.deviceId || !Array.isArray(parameters.parameters)) throw new Error("rack parameter identity mismatch");
    return confirmedMutation(ctx.bridge, ctx.confirmations, { method: name, trackId: args.trackId, deviceId: args.deviceId,
      expectedStateVersion: args.expectedStateVersion, beforeDevice: rack, beforeParameters: parameters.parameters,
      limitation: "Live controls randomization; no seed or predictable target values are exposed. Inspect returned parameters." }, args);
  }
  if (name === "get_device_ab_context") return ctx.bridge.request(name,{trackId:args.trackId,deviceId:args.deviceId});
  if (name === "copy_device_ab_slot" || name === "select_device_ab_slot") {
    requireExpectedState(args);
    if(name==="copy_device_ab_slot"&&args.overwriteOtherSlot!==true)throw Error("overwriteOtherSlot: true is required to discard the other native A/B slot");
    if(name==="select_device_ab_slot"&&!["A","B"].includes(args.targetSlot))throw Error("targetSlot must be A or B");
    const before=await ctx.bridge.request("get_device_ab_context",{trackId:args.trackId,deviceId:args.deviceId});
    assertExpectedState(args,before);
    if(!before.supported||!["A","B"].includes(before.activeSlot)||typeof before.identityToken!=="string"||typeof before.parametersDigest!=="string")throw Error("updated bridge and a device with native A/B support required");
    if(name==="copy_device_ab_slot"&&!before.canCopy)throw Error("native other-slot copy is unavailable");
    return confirmedMutation(ctx.bridge, ctx.confirmations, {method:name,trackId:args.trackId,deviceId:args.deviceId,expectedStateVersion:args.expectedStateVersion,before,
      ...(name==="copy_device_ab_slot"?{overwriteOtherSlot:true}:{targetSlot:args.targetSlot}),
      warning:name==="copy_device_ab_slot"?"Overwrites the other native device A/B slot with the current state. Other-slot contents and automation are unavailable and are not backed up or independently verified. No automatic retry or rollback.":"Loads the chosen native A/B slot and may change exposed controls and hidden device state. Native switching can disable automation without re-enabling it on return. Slot readback is not preset equivalence, automation preservation or audible proof; playback continues."},args);
  }
  throw new Error(`unknown tool ${name}`);
}
