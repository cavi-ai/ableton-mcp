"""Dispatch handlers for device write."""
import math

try:
    from .live_helpers import _chain_mixer, _device, _device_owner, _device_record, _device_tree, _parameter_automation_state, _parameter_edit_context, _parameter_record
except ImportError:
    from live_helpers import _chain_mixer, _device, _device_owner, _device_record, _device_tree, _parameter_automation_state, _parameter_edit_context, _parameter_record

def handle_list_devices(song, method, params, state_version, application=None, fingerprint=None):
    if method == "list_devices":
        owner_id, track = _device_owner(song, params["trackId"])
        return {"stateVersion": state_version, "trackId": owner_id, "devices": [_device_tree(device, f"{owner_id}:device-{i}") for i, device in enumerate(track.devices)]}

def handle_delete_device(song, method, params, state_version, application=None, fingerprint=None):
    if method in ("delete_device", "move_device"):
        track, index, device = _device(song, params["trackId"], params["deviceId"])
        before = params["beforeDevice"]
        if device.name != before["name"] or device.class_name != before["className"]:
            raise ValueError("device identity changed")
        deleted = _device_record(device, params["deviceId"])
        if method == "move_device":
            position = params["targetPosition"]
            if isinstance(position, bool) or not isinstance(position, int) or not 0 <= position <= len(track.devices):
                raise ValueError("targetPosition must be a valid device-chain insertion index")
            actual = song.move_device(device, track, position)
            if "/" in params["deviceId"]:
                new_id = params["deviceId"].rsplit("/device-", 1)[0] + f"/device-{actual}"
            else:
                new_id = f"{params['trackId']}:device-{actual}"
            return {"stateVersion": state_version + 1, "trackId": params["trackId"],
                    "requestedPosition": position, "actualPosition": actual,
                    "device": _device_record(device, new_id)}
        if not callable(getattr(track, "delete_device", None)):
            raise ValueError("device owner has no native deletion API")
        track.delete_device(index)
        owner_path = params["deviceId"].rsplit("/device-", 1)[0] + "/device-" if "/" in params["deviceId"] else f"{params['trackId']}:device-"
        return {
            "stateVersion": state_version + 1, "trackId": params["trackId"],
            "deletedDevice": deleted,
            "devices": [_device_record(item, f"{owner_path}{i}") for i, item in enumerate(track.devices)],
        }

def handle_move_device_to_chain(song, method, params, state_version, application=None, fingerprint=None):
    if method == "move_device_to_chain":
        owner, _, device = _device(song, params["trackId"], params["deviceId"])
        chain_id = params["targetChainId"]
        chain_kind = "return-chain" if chain_id.rsplit("/", 1)[-1].startswith("return-chain-") else "chain"
        rack_id, separator, suffix = chain_id.rpartition("/" + chain_kind + "-")
        if not separator or not suffix.isdigit():
            raise ValueError("invalid target chain ID")
        _, _, rack = _device(song, params["targetTrackId"], rack_id)
        chains = getattr(rack, "return_chains", ()) if chain_kind == "return-chain" else rack.chains
        if not rack.can_have_chains or int(suffix) >= len(chains):
            raise ValueError("unknown target chain")
        if _device_tree(device, params["deviceId"]) != params["beforeDevice"]:
            raise ValueError("source device state changed")
        if _device_tree(rack, rack_id) != params["beforeTargetRack"]:
            raise ValueError("target rack state changed")
        if chain_id.startswith(params["deviceId"] + "/"):
            raise ValueError("cannot move a rack into its own descendant")
        target = chains[int(suffix)]
        position = params["targetPosition"]
        if type(position) is not int or not 0 <= position <= len(target.devices):
            raise ValueError("invalid target chain insertion index")
        song.begin_undo_step()
        try:
            actual = song.move_device(device, target, position)
        finally:
            song.end_undo_step()
        # Moving a sibling can change the rack's positional ID. Resolve its current
        # location from the target track rather than returning the pre-move path.
        _, target_track = _device_owner(song, params["targetTrackId"])
        def find_rack(devices, prefix):
            for index, candidate in enumerate(devices):
                candidate_id = f"{prefix}{index}"
                if candidate == rack:
                    return candidate_id
                if candidate.can_have_chains:
                    for kind, children in (("chain", candidate.chains), ("return-chain", getattr(candidate, "return_chains", ()))):
                        for chain_index, chain in enumerate(children):
                            found = find_rack(chain.devices, f"{candidate_id}/{kind}-{chain_index}/device-")
                            if found is not None:
                                return found
            return None
        current_rack_id = find_rack(target_track.devices, params["targetTrackId"] + ":device-")
        if current_rack_id is None:
            raise RuntimeError("moved device target rack could not be resolved; use Live undo")
        new_id = f"{current_rack_id}/{chain_kind}-{int(suffix)}/device-{actual}"
        return {"stateVersion": state_version + 1, "trackId": params["targetTrackId"],
                "requestedPosition": position, "actualPosition": actual,
                "device": _device_tree(device, new_id),
                "targetRack": _device_tree(rack, current_rack_id)}

def handle_set_drum_pad_state(song, method, params, state_version, application=None, fingerprint=None):
    if method == "set_drum_pad_state":
        _, _, rack = _device(song, params["trackId"], params["deviceId"])
        if not rack.can_have_drum_pads:
            raise ValueError("device has no drum pads")
        if _device_tree(rack, params["deviceId"]) != params["beforeDevice"]:
            raise ValueError("rack state changed")
        note = params["note"]
        if type(note) is not int or not 0 <= note <= 127:
            raise ValueError("pad note must be an integer from 0 to 127")
        pad = next((pad for pad in rack.drum_pads if pad.note == note and pad.chains), None)
        if pad is None:
            raise ValueError("unknown populated drum pad")
        changes = params["changes"]
        if not changes or set(changes) - {"mute", "solo"} or any(type(value) is not bool for value in changes.values()):
            raise ValueError("invalid drum pad changes")
        if changes.get("mute") is True and changes.get("solo") is True:
            raise ValueError("a drum pad cannot be requested muted and soloed simultaneously")
        # Solo transitions can restore native mute state. Apply explicit mute last.
        for key in ("solo", "mute"):
            if key in changes:
                setattr(pad, key, changes[key])
        device = _device_tree(rack, params["deviceId"])
        return {"stateVersion": state_version + 1, "trackId": params["trackId"],
                "pad": next(pad for pad in device["drumPads"] if pad["note"] == note), "device": device}

def handle_set_rack_chain_mixer(song, method, params, state_version, application=None, fingerprint=None):
    if method in ("set_rack_chain_mixer", "rename_rack_chain", "set_rack_chain_note_routing"):
        _, _, rack = _device(song, params["trackId"], params["deviceId"])
        if _device_tree(rack, params["deviceId"]) != params["beforeDevice"]:
            raise ValueError("rack state changed")
        chain_id = params["chainId"]
        is_return = chain_id.startswith(params["deviceId"] + "/return-chain-")
        if is_return and method == "set_rack_chain_note_routing":
            raise ValueError("note routing is not available for return chains")
        prefix = params["deviceId"] + ("/return-chain-" if is_return else "/chain-")
        chains = getattr(rack, "return_chains", ()) if is_return else rack.chains
        suffix = chain_id.removeprefix(prefix)
        if not chain_id.startswith(prefix) or not suffix.isdigit() or int(suffix) >= len(chains):
            raise ValueError("unknown rack chain")
        chain = chains[int(suffix)]
        if method == "set_rack_chain_note_routing":
            if not rack.can_have_drum_pads:
                raise ValueError("note routing requires a Drum Rack")
            changes = params["changes"]
            attributes = {"inputNote": "in_note", "outputNote": "out_note"}
            if not changes or set(changes) - set(attributes):
                raise ValueError("invalid chain note routing changes")
            for key, value in changes.items():
                if type(value) is not int or not 0 <= value <= 127 or not hasattr(chain, attributes[key]):
                    raise ValueError("chain note routing requires available MIDI notes from 0 to 127")
            for key, value in changes.items():
                setattr(chain, attributes[key], value)
            return {"stateVersion": state_version + 1, "trackId": params["trackId"], "chainId": chain_id,
                    "noteRouting": {"inputNote": chain.in_note, "outputNote": chain.out_note},
                    "device": _device_tree(rack, params["deviceId"])}
        if method == "rename_rack_chain":
            name = params["name"]
            if not isinstance(name, str) or not name.strip():
                raise ValueError("chain name must not be empty")
            chain.name = name
            return {"stateVersion": state_version + 1, "trackId": params["trackId"],
                    "chainId": chain_id, "name": chain.name, "device": _device_tree(rack, params["deviceId"])}
        changes = params["changes"]
        if not changes or set(changes) - {"volume", "pan", "mute", "solo", "sends"}:
            raise ValueError("invalid chain mixer changes")
        state = _chain_mixer(chain)
        for key, value in changes.items():
            if key == "sends":
                if not isinstance(value, list) or not value:
                    raise ValueError("send changes must be a nonempty list")
                seen = set()
                for change in value:
                    if not isinstance(change, dict) or set(change) != {"index", "value"}:
                        raise ValueError("invalid send change")
                    index, level = change["index"], change["value"]
                    if type(index) is not int or index < 0 or index >= len(state["sends"]) or index in seen:
                        raise ValueError("unknown or duplicate send index")
                    seen.add(index)
                    native = state["sends"][index]
                    if type(level) not in (int, float) or not math.isfinite(level) or not native["enabled"] or not native["min"] <= level <= native["max"]:
                        raise ValueError("send is outside the writable native range")
            elif key in ("mute", "solo"):
                if type(value) is not bool or state[key] is None:
                    raise ValueError(f"{key} is not writable")
            elif type(value) not in (int, float) or not math.isfinite(value) or state[key] is None or not state[key]["enabled"] or not state[key]["min"] <= value <= state[key]["max"]:
                raise ValueError(f"{key} is outside the writable native range")
        song.begin_undo_step()
        try:
            for key, value in changes.items():
                if key == "sends":
                    for change in value:
                        chain.mixer_device.sends[change["index"]].value = change["value"]
                elif key in ("mute", "solo"):
                    setattr(chain, key, value)
                else:
                    getattr(chain.mixer_device, "panning" if key == "pan" else "volume").value = value
        finally:
            song.end_undo_step()
        return {"stateVersion": state_version + 1, "trackId": params["trackId"],
                "chainId": chain_id, "mixer": _chain_mixer(chain), "device": _device_tree(rack, params["deviceId"])}

def handle_create_rack_chain(song, method, params, state_version, application=None, fingerprint=None):
    if method == "create_rack_chain":
        _, _, device = _device(song, params["trackId"], params["deviceId"])
        if not device.can_have_chains or not callable(getattr(device, "insert_chain", None)):
            raise ValueError("device does not support rack chain creation")
        if _device_tree(device, params["deviceId"]) != params["beforeDevice"]:
            raise ValueError("rack state changed")
        index, name = params["index"], params["name"]
        if type(index) is not int or index < 0 or index > len(device.chains):
            raise ValueError("invalid rack chain insertion index")
        if not isinstance(name, str) or not name.strip():
            raise ValueError("rack chain name must not be empty")
        song.begin_undo_step()
        try:
            device.insert_chain(index)
            device.chains[index].name = name
        finally:
            song.end_undo_step()
        return {"stateVersion": state_version + 1, "trackId": params["trackId"],
                "device": _device_tree(device, params["deviceId"]),
                "createdChainId": f"{params['deviceId']}/chain-{index}"}

def handle_get_device_hierarchy(song, method, params, state_version, application=None, fingerprint=None):
    if method == "get_device_hierarchy":
        _, _, device = _device(song, params["trackId"], params["deviceId"])
        return {
            "stateVersion": state_version, "trackId": params["trackId"],
            "device": _device_tree(device, params["deviceId"]),
        }

def handle_map_rack_macro_to_parameter(song, method, params, state_version, application=None, fingerprint=None):
    if method == "map_rack_macro_to_parameter":
        rack_id = params["deviceId"]
        _, _, rack = _device(song, params["trackId"], rack_id)
        if not rack.can_have_chains or _device_tree(rack, rack_id) != params["beforeDevice"]:
            raise ValueError("rack state changed")
        target_id = params["targetDeviceId"]
        if not isinstance(target_id, str) or not target_id.startswith(rack_id + "/"):
            raise ValueError("target must be a descendant of the rack")
        _, _, target = _device(song, params["trackId"], target_id)
        current_parameters = [_parameter_record(parameter, index, include_native_choice_labels=True)
                              for index, parameter in enumerate(target.parameters)]
        if current_parameters != params["beforeTargetParameters"]:
            raise ValueError("target parameter state changed")
        parameter_id = params["parameterId"]
        if not isinstance(parameter_id, str) or not parameter_id.startswith("parameter-"):
            raise ValueError("invalid parameter ID")
        suffix = parameter_id.removeprefix("parameter-")
        if not suffix.isascii() or not suffix.isdigit() or str(int(suffix)) != suffix or int(suffix) >= len(target.parameters):
            raise ValueError("unknown parameter ID")
        parameter = target.parameters[int(suffix)]
        if not parameter.is_enabled:
            raise ValueError("target parameter is not enabled")
        macro_index = params["macroIndex"]
        if type(macro_index) is not int or not 0 <= macro_index < rack.visible_macro_count:
            raise ValueError("macro index is outside the visible range")
        if not hasattr(rack, "macro_mappings") or not callable(getattr(rack, "macro_map", None)):
            raise ValueError("native rack macro mapping is unavailable")
        if any(mapping.index == macro_index and mapping.parameter == parameter for mapping in rack.macro_mappings):
            raise ValueError("target parameter is already mapped to this macro")
        song.begin_undo_step()
        try:
            rack.macro_map(macro_index, parameter)
        finally:
            song.end_undo_step()
        if not any(mapping.index == macro_index and mapping.parameter == parameter for mapping in rack.macro_mappings):
            raise RuntimeError("native mapping was not observed; inspect the rack before retrying")
        return {"stateVersion": state_version + 1, "trackId": params["trackId"],
                "device": _device_tree(rack, rack_id)}

def handle_set_rack_macro_mapping_edge(song, method, params, state_version, application=None, fingerprint=None):
    if method == "set_rack_macro_mapping_edge":
        rack_id = params["deviceId"]
        _, _, rack = _device(song, params["trackId"], rack_id)
        if not rack.can_have_chains or _device_tree(rack, rack_id) != params["beforeDevice"]:
            raise ValueError("rack state changed")
        macro_index = params["macroIndex"]
        if type(macro_index) is not int or not 0 <= macro_index < rack.visible_macro_count:
            raise ValueError("macro index is outside the visible range")
        if not hasattr(rack, "macro_mappings"):
            raise ValueError("native rack macro mappings are unavailable")
        mappings = [mapping for mapping in rack.macro_mappings if mapping.index == macro_index]
        if len(mappings) != 1:
            raise ValueError("range editing requires exactly one mapping on this macro")
        mapping = mappings[0]
        if mapping.parameter.is_quantized:
            raise ValueError("quantized mapping range semantics are unavailable")
        value = params["value"]
        if type(value) not in (int, float) or not math.isfinite(value) or not mapping.parameter.min <= value <= mapping.parameter.max:
            raise ValueError("mapping edge is outside the native parameter range")
        edge = params["edge"]
        native = getattr(rack, "set_mapping_min" if edge == "min" else "set_mapping_max", None)
        if edge not in ("min", "max") or not callable(native):
            raise ValueError("native mapping edge setter is unavailable")
        song.begin_undo_step()
        try:
            native(macro_index, value)
        finally:
            song.end_undo_step()
        actual = mapping.mapping_min if edge == "min" else mapping.mapping_max
        if not math.isclose(actual, value, rel_tol=0, abs_tol=1e-6):
            raise RuntimeError("native mapping range did not match the request; inspect the rack before retrying")
        return {"stateVersion": state_version + 1, "trackId": params["trackId"],
                "device": _device_tree(rack, rack_id)}

def handle_rename_rack_macro(song, method, params, state_version, application=None, fingerprint=None):
    if method == "rename_rack_macro":
        rack_id = params["deviceId"]
        _, _, rack = _device(song, params["trackId"], rack_id)
        before = _device_tree(rack, rack_id)
        if not rack.can_have_chains or before != params["beforeDevice"]:
            raise ValueError("rack state changed")
        macro_index, name = params["macroIndex"], params["name"]
        controls = before.get("rackMacros", {}).get("controls")
        if (type(macro_index) is not int or not isinstance(controls, list) or
                not 0 <= macro_index < len(controls) or controls[macro_index]["macroIndex"] != macro_index):
            raise ValueError("macro name readback is unavailable for this index")
        if not isinstance(name, str) or not name.strip():
            raise ValueError("macro name must not be empty")
        native = getattr(rack, "rename_macro", None)
        if not callable(native):
            raise ValueError("native macro rename is unavailable")
        song.begin_undo_step()
        try:
            native(macro_index, name)
        finally:
            song.end_undo_step()
        after = _device_tree(rack, rack_id)
        controls_after = after.get("rackMacros", {}).get("controls", [])
        if len(controls_after) <= macro_index or controls_after[macro_index]["name"] != name:
            raise RuntimeError("native macro name did not match the request; inspect the rack before retrying")
        return {"stateVersion": state_version + 1, "trackId": params["trackId"], "device": after}

def handle_adjust_rack_macro_count(song, method, params, state_version, application=None, fingerprint=None):
    if method == "adjust_rack_macro_count":
        _, _, device = _device(song, params["trackId"], params["deviceId"])
        if not device.can_have_chains or _device_tree(device, params["deviceId"]) != params["beforeDevice"]:
            raise ValueError("rack state changed")
        action = params["action"]
        if action not in ("add", "remove"):
            raise ValueError("invalid rack macro action")
        if action == "remove" and device.has_macro_mappings:
            raise ValueError("cannot remove a macro while any rack macro is mapped")
        native = getattr(device, "add_macro" if action == "add" else "remove_macro", None)
        if not callable(native):
            raise ValueError("rack macro adjustment is unavailable")
        song.begin_undo_step()
        try:
            native()
        finally:
            song.end_undo_step()
        return {"stateVersion": state_version + 1, "trackId": params["trackId"],
                "device": _device_tree(device, params["deviceId"])}

def handle_store_rack_macro_variation(song, method, params, state_version, application=None, fingerprint=None):
    if method == "store_rack_macro_variation":
        _, _, device = _device(song, params["trackId"], params["deviceId"])
        if not device.can_have_chains or _device_tree(device, params["deviceId"]) != params["beforeDevice"]:
            raise ValueError("rack state changed")
        if not getattr(device, "has_macro_mappings", False) or not callable(getattr(device, "store_variation", None)):
            raise ValueError("rack has no mapped macro or variation storage is unavailable")
        before_parameters = [_parameter_record(parameter, i, include_native_choice_labels=True)
                             for i, parameter in enumerate(device.parameters)]
        if before_parameters != params["beforeParameters"]:
            raise ValueError("rack parameter state changed")
        before_count = int(device.variation_count)
        song.begin_undo_step()
        try:
            device.store_variation()
        finally:
            song.end_undo_step()
        after_device = _device_tree(device, params["deviceId"])
        return {"stateVersion": state_version + 1, "trackId": params["trackId"],
                "stored": after_device["rackMacros"]["variationCount"] == before_count + 1,
                "device": after_device,
                "parameters": [_parameter_record(parameter, i, include_native_choice_labels=True)
                               for i, parameter in enumerate(device.parameters)]}

def handle_recall_rack_macro_variation(song, method, params, state_version, application=None, fingerprint=None):
    if method == "recall_rack_macro_variation":
        _, _, device = _device(song, params["trackId"], params["deviceId"])
        if not device.can_have_chains or _device_tree(device, params["deviceId"]) != params["beforeDevice"]:
            raise ValueError("rack state changed")
        if not getattr(device, "has_macro_mappings", False) or not callable(getattr(device, "recall_selected_variation", None)):
            raise ValueError("rack has no mapped macro or variation recall is unavailable")
        index = params["variationIndex"]
        if type(index) is not int or index < 0 or index >= int(device.variation_count):
            raise ValueError("variation index is outside the available range")
        before_parameters = [_parameter_record(parameter, i, include_native_choice_labels=True)
                             for i, parameter in enumerate(device.parameters)]
        if before_parameters != params["beforeParameters"]:
            raise ValueError("rack parameter state changed")
        song.begin_undo_step()
        try:
            device.selected_variation_index = index
            device.recall_selected_variation()
        finally:
            song.end_undo_step()
        return {"stateVersion": state_version + 1, "trackId": params["trackId"],
                "variationIndex": index, "device": _device_tree(device, params["deviceId"]),
                "parameters": [_parameter_record(parameter, i, include_native_choice_labels=True)
                               for i, parameter in enumerate(device.parameters)]}

def handle_delete_rack_macro_variation(song, method, params, state_version, application=None, fingerprint=None):
    if method == "delete_rack_macro_variation":
        _, _, device = _device(song, params["trackId"], params["deviceId"])
        if not device.can_have_chains or _device_tree(device, params["deviceId"]) != params["beforeDevice"]:
            raise ValueError("rack state changed")
        native = getattr(device, "delete_selected_variation", None)
        if not callable(native):
            raise ValueError("rack variation deletion is unavailable")
        index = params["variationIndex"]
        before_count = int(device.variation_count)
        if type(index) is not int or index < 0 or index >= before_count:
            raise ValueError("variation index is outside the available range")
        before_parameters = [_parameter_record(parameter, i, include_native_choice_labels=True)
                             for i, parameter in enumerate(device.parameters)]
        if before_parameters != params["beforeParameters"]:
            raise ValueError("rack parameter state changed")
        song.begin_undo_step()
        try:
            device.selected_variation_index = index
            native()
        finally:
            song.end_undo_step()
        after_device = _device_tree(device, params["deviceId"])
        return {"stateVersion": state_version + 1, "trackId": params["trackId"],
                "variationIndex": index,
                "deleted": after_device["rackMacros"]["variationCount"] == before_count - 1,
                "device": after_device,
                "parameters": [_parameter_record(parameter, i, include_native_choice_labels=True)
                               for i, parameter in enumerate(device.parameters)]}

def handle_randomize_rack_macros(song, method, params, state_version, application=None, fingerprint=None):
    if method == "randomize_rack_macros":
        _, _, device = _device(song, params["trackId"], params["deviceId"])
        if not device.can_have_chains or _device_tree(device, params["deviceId"]) != params["beforeDevice"]:
            raise ValueError("rack state changed")
        native = getattr(device, "randomize_macros", None)
        if not getattr(device, "has_macro_mappings", False) or not callable(native):
            raise ValueError("rack has no mapped macro or randomization is unavailable")
        before_parameters = [_parameter_record(parameter, i, include_native_choice_labels=True)
                             for i, parameter in enumerate(device.parameters)]
        if before_parameters != params["beforeParameters"]:
            raise ValueError("rack parameter state changed")
        song.begin_undo_step()
        try:
            native()
        finally:
            song.end_undo_step()
        return {"stateVersion": state_version + 1, "trackId": params["trackId"],
                "device": _device_tree(device, params["deviceId"]),
                "parameters": [_parameter_record(parameter, i, include_native_choice_labels=True)
                               for i, parameter in enumerate(device.parameters)]}

def handle_list_device_parameters(song, method, params, state_version, application=None, fingerprint=None):
    if method in ("list_device_parameters", "get_device_parameter_edit_context"):
        _, _, device = _device(song, params["trackId"], params["deviceId"])
        parameters = [_parameter_record(parameter, i, include_native_choice_labels=True)
                      for i, parameter in enumerate(device.parameters)]
        names = {}
        for parameter in parameters:
            names.setdefault(parameter["name"], []).append(parameter["id"])
        ambiguities = [{"name": name, "parameterIds": identifiers}
                       for name, identifiers in names.items() if len(identifiers) > 1]
        return {"stateVersion": state_version, "trackId": params["trackId"], "deviceId": params["deviceId"],
                "parameters": parameters, "nameAmbiguities": ambiguities,
                **({"editContext": _parameter_edit_context(song, params, device)} if method == "get_device_parameter_edit_context" else {})}

def handle_set_device_parameters(song, method, params, state_version, application=None, fingerprint=None):
    if method == "set_device_parameters":
        _, _, device = _device(song, params["trackId"], params["deviceId"])
        if "beforeEditContext" in params and _parameter_edit_context(song, params, device) != params["beforeEditContext"]:
            raise ValueError("device edit context changed before parameter write")
        if ("expectedStateVersion" in params and
                params["expectedStateVersion"] != state_version):
            raise ValueError("parameter state version changed before write")
        if "beforeDevice" in params or "beforeParameters" in params:
            current_parameters = [_parameter_record(p, i) for i, p in enumerate(device.parameters)]
            if (_device_tree(device, params["deviceId"]) != params.get("beforeDevice") or
                    current_parameters != params.get("beforeParameters")):
                raise ValueError("snapshot target changed before parameter write")
        # Validate the whole batch before writing. Recheck enabled state below,
        # since changing a mode may disable a later control during execution.
        for change in params["changes"]:
            index = int(change["id"].removeprefix("parameter-"))
            parameter = device.parameters[index]
            if not parameter.is_enabled:
                raise ValueError("parameter is disabled")
            if "previousAutomationState" in change and _parameter_automation_state(parameter) != change["previousAutomationState"]:
                raise ValueError("parameter automation state changed before write")
            if ("previousValue" in change and
                    float(parameter.value) != float(change["previousValue"])):
                raise ValueError("parameter value changed before write")
            if ("originalName" in change and
                    parameter.original_name != change["originalName"]):
                raise ValueError("parameter identity changed before write")
        observed = []
        for change in params["changes"]:
            index = int(change["id"].removeprefix("parameter-"))
            parameter = device.parameters[index]
            if not parameter.is_enabled:
                raise ValueError("parameter is disabled")
            if "previousAutomationState" in change and _parameter_automation_state(parameter) != change["previousAutomationState"]:
                raise ValueError("parameter automation state changed during batch")
            parameter.value = max(parameter.min, min(parameter.max, float(change["value"])))
            observed.append(_parameter_record(parameter, index))
        return {"stateVersion": state_version + 1, "trackId": params["trackId"], "deviceId": params["deviceId"], "observedChanges": observed}

# Bridge dispatch for this domain.
def _dispatch_0(song, request, method, params, state_version, application, fingerprint):
    return handle_adjust_rack_macro_count(song, method, params, state_version, application, fingerprint)

def _dispatch_1(song, request, method, params, state_version, application, fingerprint):
    return handle_create_rack_chain(song, method, params, state_version, application, fingerprint)

def _dispatch_2(song, request, method, params, state_version, application, fingerprint):
    return handle_delete_device(song, method, params, state_version, application, fingerprint)

def _dispatch_3(song, request, method, params, state_version, application, fingerprint):
    return handle_delete_rack_macro_variation(song, method, params, state_version, application, fingerprint)

def _dispatch_4(song, request, method, params, state_version, application, fingerprint):
    return handle_get_device_hierarchy(song, method, params, state_version, application, fingerprint)

def _dispatch_5(song, request, method, params, state_version, application, fingerprint):
    return handle_list_device_parameters(song, method, params, state_version, application, fingerprint)

def _dispatch_6(song, request, method, params, state_version, application, fingerprint):
    return handle_list_devices(song, method, params, state_version, application, fingerprint)

def _dispatch_7(song, request, method, params, state_version, application, fingerprint):
    return handle_map_rack_macro_to_parameter(song, method, params, state_version, application, fingerprint)

def _dispatch_8(song, request, method, params, state_version, application, fingerprint):
    return handle_move_device_to_chain(song, method, params, state_version, application, fingerprint)

def _dispatch_9(song, request, method, params, state_version, application, fingerprint):
    return handle_randomize_rack_macros(song, method, params, state_version, application, fingerprint)

def _dispatch_10(song, request, method, params, state_version, application, fingerprint):
    return handle_recall_rack_macro_variation(song, method, params, state_version, application, fingerprint)

def _dispatch_11(song, request, method, params, state_version, application, fingerprint):
    return handle_set_rack_chain_mixer(song, method, params, state_version, application, fingerprint)

def _dispatch_12(song, request, method, params, state_version, application, fingerprint):
    return handle_rename_rack_macro(song, method, params, state_version, application, fingerprint)

def _dispatch_13(song, request, method, params, state_version, application, fingerprint):
    return handle_set_device_parameters(song, method, params, state_version, application, fingerprint)

def _dispatch_14(song, request, method, params, state_version, application, fingerprint):
    return handle_set_drum_pad_state(song, method, params, state_version, application, fingerprint)

def _dispatch_15(song, request, method, params, state_version, application, fingerprint):
    return handle_set_rack_macro_mapping_edge(song, method, params, state_version, application, fingerprint)

def _dispatch_16(song, request, method, params, state_version, application, fingerprint):
    return handle_store_rack_macro_variation(song, method, params, state_version, application, fingerprint)

def dispatch(song, request, method, params, state_version, application, fingerprint):
    handlers = {
        "adjust_rack_macro_count": _dispatch_0,
        "create_rack_chain": _dispatch_1,
        "delete_device": _dispatch_2,
        "delete_rack_macro_variation": _dispatch_3,
        "get_device_hierarchy": _dispatch_4,
        "get_device_parameter_edit_context": _dispatch_5,
        "list_device_parameters": _dispatch_5,
        "list_devices": _dispatch_6,
        "map_rack_macro_to_parameter": _dispatch_7,
        "move_device": _dispatch_2,
        "move_device_to_chain": _dispatch_8,
        "randomize_rack_macros": _dispatch_9,
        "recall_rack_macro_variation": _dispatch_10,
        "rename_rack_chain": _dispatch_11,
        "rename_rack_macro": _dispatch_12,
        "set_device_parameters": _dispatch_13,
        "set_drum_pad_state": _dispatch_14,
        "set_rack_chain_mixer": _dispatch_11,
        "set_rack_chain_note_routing": _dispatch_11,
        "set_rack_macro_mapping_edge": _dispatch_15,
        "store_rack_macro_variation": _dispatch_16,
    }
    return handlers[method](song, request, method, params, state_version, application, fingerprint)
