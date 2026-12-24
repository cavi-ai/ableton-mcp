"""Dispatch handlers for state snapshot write."""
import math

try:
    from .live_helpers import _GroupRecallContext, _apply_snapshot_chain_controls, _apply_snapshot_drum_pads, _device_chain_snapshot, _device_owner, _persisted_device_chain, _persisted_track_state, _require_stereo_pan, _restore_mixer_journal_entry, _restore_snapshot_drum_pads, _rollback_track_state_journal, _routing_option, _track, _track_state_snapshot, _validate_snapshot_chain_controls, _validate_snapshot_drum_pads, _write_stereo_pan
except ImportError:
    from live_helpers import _GroupRecallContext, _apply_snapshot_chain_controls, _apply_snapshot_drum_pads, _device_chain_snapshot, _device_owner, _persisted_device_chain, _persisted_track_state, _require_stereo_pan, _restore_mixer_journal_entry, _restore_snapshot_drum_pads, _rollback_track_state_journal, _routing_option, _track, _track_state_snapshot, _validate_snapshot_chain_controls, _validate_snapshot_drum_pads, _write_stereo_pan

def handle_get_track_state_snapshot(song, method, params, state_version, application=None, fingerprint=None):
    if method == "get_track_state_snapshot":
        return _track_state_snapshot(song, params["trackId"], state_version)

def handle_get_device_chain_snapshot(song, method, params, state_version, application=None, fingerprint=None):
    if method == "get_device_chain_snapshot":
        return _device_chain_snapshot(song, params["trackId"], state_version)

def handle_set_device_chain_snapshot(song, method, params, state_version, application=None, fingerprint=None):
    if method == "set_device_chain_snapshot":
        owner_id, owner = _device_owner(song, params["trackId"])
        panning_mixer = owner.mixer_device
        current = _device_chain_snapshot(song, owner_id, state_version)
        if current != params["before"]:
            raise ValueError("device chain changed after planning")
        target = params["target"]
        format_name = target.get("format")
        if target.get("ownerMixer", {}).get("pan") != current.get("ownerMixer", {}).get("pan", {}).get("value") and target.get("ownerMixer"):
            _require_stereo_pan(owner.mixer_device)
        if format_name not in ("cavi-device-chain-v1", "cavi-device-chain-v2", "cavi-device-chain-v3", "cavi-device-chain-v4", "cavi-device-chain-v5", "cavi-device-chain-v6") or not isinstance(target.get("devices"), list) or len(target["devices"]) != len(current["devices"]):
            raise ValueError("device chain topology mismatch")
        if format_name == "cavi-device-chain-v5":
            native_mixer, saved_mixer = current.get("ownerMixer"), target.get("ownerMixer")
            if native_mixer is None or not isinstance(saved_mixer, dict) or set(saved_mixer) != {"volume", "pan", "mute", "solo"}:
                raise ValueError("return bus mixer layout mismatch")
            for key in ("volume", "pan"):
                value, bounds = saved_mixer[key], native_mixer[key]
                if type(value) not in (int, float) or not math.isfinite(value) or not bounds["min"] <= value <= bounds["max"]:
                    raise ValueError("return bus mixer value outside native range")
            if type(saved_mixer["mute"]) is not bool or type(saved_mixer["solo"]) is not bool:
                raise ValueError("return bus mixer state is invalid")
        if format_name == "cavi-device-chain-v6":
            native_mixer, saved_mixer = current.get("ownerMixer"), target.get("ownerMixer")
            if owner_id != "master" or native_mixer is None or not isinstance(saved_mixer, dict) or set(saved_mixer) != {"volume", "pan", "cueVolume", "crossfader", "outputChannelId"}:
                raise ValueError("master mixer layout mismatch")
            for key in ("volume", "pan", "cueVolume", "crossfader"):
                value, bounds = saved_mixer[key], native_mixer[key]
                if type(value) not in (int, float) or not math.isfinite(value) or not bounds["min"] <= value <= bounds["max"]:
                    raise ValueError("master mixer value outside native range")
            routing = native_mixer["outputRouting"]
            channel_id = saved_mixer["outputChannelId"]
            if routing["supported"]:
                if not isinstance(channel_id, str) or not any(option["id"] == channel_id for option in routing["availableChannels"]):
                    raise ValueError("master output channel is unavailable")
            elif channel_id is not None:
                raise ValueError("master output routing is unavailable")
        if format_name not in ("cavi-device-chain-v1", "cavi-device-chain-v5", "cavi-device-chain-v6") and not any("chains" in device for device in current["devices"]):
            raise ValueError("device chain topology mismatch")
        def validate_device(saved_device, native_device):
            if (saved_device.get("className") != native_device["className"] or
                    saved_device.get("type") != native_device["type"] or
                    not isinstance(saved_device.get("name"), str) or not saved_device["name"].strip() or
                    not isinstance(saved_device.get("parameters"), list) or
                    len(saved_device["parameters"]) != len(native_device["parameters"])):
                raise ValueError("device chain topology mismatch")
            if native_device["className"] == "PluginDevice" and saved_device["name"] != native_device["name"]:
                raise ValueError("plug-in device name cannot be changed by snapshot recall in Live")
            for saved, native in zip(saved_device["parameters"], native_device["parameters"]):
                if any(saved.get(field) != native[field] for field in ("originalName", "min", "max", "quantized", "valueItems")):
                    raise ValueError("device parameter layout mismatch")
                value = saved.get("value")
                if (type(value) not in (int, float) or not math.isfinite(value) or not native["min"] <= value <= native["max"] or
                        (native["quantized"] and not float(value).is_integer())):
                    raise ValueError("device parameter value outside native range")
                if value != native["value"] and not native["enabled"]:
                    raise ValueError(f"parameter {native['id']} is disabled")
            if format_name in ("cavi-device-chain-v4", "cavi-device-chain-v5", "cavi-device-chain-v6"):
                _validate_snapshot_drum_pads(saved_device, native_device)
            if format_name != "cavi-device-chain-v1":
                for key in ("chains", "returnChains"):
                    native_chains = native_device.get(key)
                    saved_chains = saved_device.get(key)
                    if native_chains is None and saved_chains is None:
                        continue
                    if not isinstance(saved_chains, list) or native_chains is None or len(saved_chains) != len(native_chains):
                        raise ValueError("device chain topology mismatch")
                    for saved_chain, native_chain in zip(saved_chains, native_chains):
                        if (not isinstance(saved_chain.get("name"), str) or not saved_chain["name"].strip() or
                                not isinstance(saved_chain.get("devices"), list) or
                                len(saved_chain["devices"]) != len(native_chain["devices"])):
                            raise ValueError("device chain topology mismatch")
                        if format_name in ("cavi-device-chain-v3", "cavi-device-chain-v4", "cavi-device-chain-v5", "cavi-device-chain-v6"):
                            _validate_snapshot_chain_controls(saved_chain, native_chain)
                        for saved_child, native_child in zip(saved_chain["devices"], native_chain["devices"]):
                            validate_device(saved_child, native_child)
        for saved_device, native_device in zip(target["devices"], current["devices"]):
            validate_device(saved_device, native_device)
        writes, pad_restore = [], []
        def write(target_object, attribute, value, pan_binding=None):
            previous = getattr(target_object, attribute)
            if previous != value:
                writes.append((target_object, attribute, previous) + ((pan_binding,) if pan_binding is not None else ()))
                setattr(target_object, attribute, value)
        song.begin_undo_step()
        try:
            if target.get("ownerMixer") and target["ownerMixer"]["pan"] != current["ownerMixer"]["pan"]["value"]:
                _require_stereo_pan(owner.mixer_device)
            if format_name == "cavi-device-chain-v5":
                write(owner.mixer_device.volume, "value", target["ownerMixer"]["volume"])
                _write_stereo_pan(panning_mixer, target["ownerMixer"]["pan"], write, (song, owner_id, owner))
                write(owner, "mute", target["ownerMixer"]["mute"])
                write(owner, "solo", target["ownerMixer"]["solo"])
            if format_name == "cavi-device-chain-v6":
                saved_mixer = target["ownerMixer"]
                for key, attribute in (("volume", "volume"), ("pan", "panning"),
                                       ("cueVolume", "cue_volume"), ("crossfader", "crossfader")):
                    if key == "pan":
                        _write_stereo_pan(panning_mixer, saved_mixer[key], write, (song, owner_id, owner))
                    else:
                        write(getattr(owner.mixer_device, attribute), "value", saved_mixer[key])
                routing = current["ownerMixer"]["outputRouting"]
                if routing["supported"]:
                    selected = next(option for option in routing["availableChannels"]
                                    if option["id"] == saved_mixer["outputChannelId"])
                    write(owner, "current_output_sub_routing", selected["name"])
            def apply_device(device, saved_device):
                write(device, "name", saved_device["name"])
                for parameter, saved in zip(device.parameters, saved_device["parameters"]):
                    write(parameter, "value", saved["value"])
                if format_name != "cavi-device-chain-v1":
                    for key, native_chains in (("chains", device.chains), ("returnChains", getattr(device, "return_chains", ()))) if device.can_have_chains else ():
                        for chain, saved_chain in zip(native_chains, saved_device[key]):
                            write(chain, "name", saved_chain["name"])
                            if format_name in ("cavi-device-chain-v3", "cavi-device-chain-v4", "cavi-device-chain-v5", "cavi-device-chain-v6"):
                                _apply_snapshot_chain_controls(chain, saved_chain, write)
                            for child, saved_child in zip(chain.devices, saved_chain["devices"]):
                                apply_device(child, saved_child)
                if format_name in ("cavi-device-chain-v4", "cavi-device-chain-v5", "cavi-device-chain-v6"):
                    _apply_snapshot_drum_pads(device, saved_device, pad_restore)
            for device, saved_device in zip(owner.devices, target["devices"]):
                apply_device(device, saved_device)
            result = _device_chain_snapshot(song, owner_id, state_version + 1)
            observed = _persisted_device_chain(result, format_name)
            if observed != target:
                raise ValueError("Live did not apply the complete device chain snapshot")
        except Exception as error:
            rollback_errors = []
            for entry in reversed(writes):
                try:
                    _restore_mixer_journal_entry(entry)
                except Exception as rollback_error:
                    rollback_errors.append(rollback_error)
            rollback_errors.extend(_restore_snapshot_drum_pads(pad_restore))
            if rollback_errors:
                details = "; ".join(str(item) for item in rollback_errors)
                raise RuntimeError(f"device chain recall failed: {error}; rollback failed: {details}; use Live undo") from error
            raise
        finally:
            song.end_undo_step()
        return result

def handle_set_group_system_snapshot(song, method, params, state_version, application=None, fingerprint=None):
    if method == "set_group_system_snapshot":
        records = params.get("tracks")
        if (params.get("expectedStateVersion") != state_version or not isinstance(records, list) or
                not 1 <= len(records) <= 128):
            raise ValueError("invalid group-system recall request or state version")
        track_ids = [record.get("trackId") for record in records if isinstance(record, dict)]
        if (len(track_ids) != len(records) or not all(isinstance(track_id, str) for track_id in track_ids) or
                len(set(track_ids)) != len(track_ids)):
            raise ValueError("group-system track mapping is invalid")
        root_id = track_ids[0]
        _, root = _track(song, root_id)
        if not bool(getattr(root, "is_foldable", False)):
            raise ValueError("group-system root is not a Group Track")
        for record in records:
            if _track_state_snapshot(song, record["trackId"], state_version) != record.get("before"):
                raise ValueError("group system state changed after planning")
            _, target_track = _track(song, record["trackId"])
            if record["target"]["mixer"]["pan"] != record["before"]["mixer"]["pan"]["value"]:
                _require_stereo_pan(target_track.mixer_device)
        def belongs_to_root(track):
            seen = set()
            parent = getattr(track, "group_track", None) if bool(getattr(track, "is_grouped", False)) else None
            while parent is not None:
                if parent == root:
                    return True
                if parent in seen:
                    raise ValueError("group-system hierarchy contains a cycle")
                seen.add(parent)
                parent = getattr(parent, "group_track", None) if bool(getattr(parent, "is_grouped", False)) else None
            return False
        actual_ids = [f"track-{index}" for index, track in enumerate(song.tracks)
                      if track == root or belongs_to_root(track)]
        if actual_ids != track_ids:
            raise ValueError(f"group-system target topology changed after planning: expected {track_ids}, found {actual_ids}")
        context = _GroupRecallContext()
        song.begin_undo_step()
        try:
            results = [None] * len(records)
            for index in reversed(range(len(records))):
                results[index] = handle_set_track_state_snapshot(song, "set_track_state_snapshot", {
                    **records[index], "_groupRecallContext": context}, state_version, application)
            return {"stateVersion": state_version + 1, "tracks": results}
        except Exception as error:
            rollback_errors = []
            for journal in reversed(context.journals):
                rollback_errors.extend(_rollback_track_state_journal(journal))
            if rollback_errors:
                details = "; ".join(str(item) for item in rollback_errors)
                raise RuntimeError(f"group-system recall failed: {error}; rollback failed: {details}; use Live undo") from error
            raise
        finally:
            song.end_undo_step()

def handle_set_track_state_snapshot(song, method, params, state_version, application=None, fingerprint=None):
    if method == "set_track_state_snapshot":
        group_context = params.get("_groupRecallContext")
        if group_context is not None and not isinstance(group_context, _GroupRecallContext):
            raise ValueError("invalid group-system recall context")
        track_id, target = params["trackId"], params["target"]
        current = _track_state_snapshot(song, track_id, state_version)
        if current != params["before"]:
            raise ValueError("track state changed after planning")
        _, pan_owner = _track(song, track_id)
        if target["mixer"]["pan"] != current["mixer"]["pan"]["value"]:
            _require_stereo_pan(pan_owner.mixer_device)
        if target.get("format") not in ("cavi-track-state-v1", "cavi-track-state-v2", "cavi-track-state-v3", "cavi-track-state-v4"):
            raise ValueError("invalid track snapshot format")
        nested = target["format"] != "cavi-track-state-v1"
        persisted = _persisted_track_state(current, target["format"])
        if nested and not any("chains" in device for device in current["devices"]):
            raise ValueError("snapshot device topology mismatch")
        if target["track"]["type"] != persisted["track"]["type"] or target["track"]["isGroup"] != persisted["track"]["isGroup"]:
            raise ValueError("snapshot track type is incompatible")
        if "isGrouped" in target["track"] or "groupTrackId" in target["track"]:
            if ("isGrouped" not in target["track"] or "groupTrackId" not in target["track"] or
                    not isinstance(target["track"].get("isGrouped"), bool) or
                    target["track"].get("groupTrackId") != current["track"]["groupTrackId"] or
                    target["track"]["isGrouped"] != current["track"]["isGrouped"]):
                raise ValueError("snapshot group membership is incompatible")
        if len(target["mixer"]["sends"]) != len(current["mixer"]["sends"]):
            raise ValueError("snapshot send layout mismatch")
        for saved, native in zip(target["mixer"]["sends"], current["mixer"]["sends"]):
            if saved["id"] != native["id"] or saved["name"] != native["name"]:
                raise ValueError("snapshot send layout mismatch")
            if not math.isfinite(saved["value"]) or not native["min"] <= saved["value"] <= native["max"]:
                raise ValueError("snapshot send value outside native range")
        for key in ("volume", "pan"):
            value, native = target["mixer"][key], current["mixer"][key]
            if not math.isfinite(value) or not native["min"] <= value <= native["max"]:
                raise ValueError(f"snapshot mixer {key} outside native range")
        routing_specs = (
            ("inputTypeId", current["routing"]["input"]["availableTypes"]),
            ("outputTypeId", current["routing"]["output"]["availableTypes"]),
        )
        selected_routes = {}
        for key, choices in routing_specs:
            identifier = target["routing"][key]
            selected = next((choice for choice in choices if choice["id"] == identifier), None) if identifier is not None else None
            side = "input" if key == "inputTypeId" else "output"
            current_option = current["routing"][side]["type"]
            if identifier is not None and selected is None and (current_option is None or current_option["id"] != identifier):
                raise ValueError(f"snapshot routing {key} is unavailable")
            if selected is not None and sum(choice["name"] == selected["name"] for choice in choices) > 1:
                raise ValueError(f"snapshot routing {key} has an ambiguous routing label")
            selected_routes[key] = selected
        monitoring = current["routing"]["monitoring"]
        if target["routing"]["monitoring"] is not None and (monitoring is None or not any(
                choice["value"] == target["routing"]["monitoring"] for choice in monitoring["choices"])):
            raise ValueError("snapshot routing monitoring is unavailable")
        if len(target["devices"]) != len(current["devices"]):
            raise ValueError("snapshot device topology mismatch")
        def validate_device(saved_device, native_device):
            if saved_device["className"] != native_device["className"] or saved_device["type"] != native_device["type"] or len(saved_device["parameters"]) != len(native_device["parameters"]):
                raise ValueError("snapshot device topology mismatch")
            if native_device["className"] == "PluginDevice" and saved_device["name"] != native_device["name"]:
                raise ValueError("plug-in device name cannot be changed by snapshot recall in Live")
            for saved, native in zip(saved_device["parameters"], native_device["parameters"]):
                if any(saved[field] != native[field] for field in ("originalName", "min", "max", "quantized", "valueItems")):
                    raise ValueError("snapshot parameter layout mismatch")
                if not math.isfinite(saved["value"]) or not native["min"] <= saved["value"] <= native["max"] or (native["quantized"] and not float(saved["value"]).is_integer()):
                    raise ValueError("snapshot parameter value outside native range")
                if saved["value"] != native["value"] and not native["enabled"]:
                    raise ValueError(f"parameter {native['id']} is disabled")
            if target["format"] == "cavi-track-state-v4":
                _validate_snapshot_drum_pads(saved_device, native_device)
            if nested:
                for key in ("chains", "returnChains"):
                    native_chains, saved_chains = native_device.get(key), saved_device.get(key)
                    if native_chains is None and saved_chains is None:
                        continue
                    if not isinstance(saved_chains, list) or native_chains is None or len(saved_chains) != len(native_chains):
                        raise ValueError("snapshot device topology mismatch")
                    for saved_chain, native_chain in zip(saved_chains, native_chains):
                        if (not isinstance(saved_chain.get("name"), str) or not saved_chain["name"].strip() or
                                not isinstance(saved_chain.get("devices"), list) or
                                len(saved_chain["devices"]) != len(native_chain["devices"])):
                            raise ValueError("snapshot device topology mismatch")
                        if target["format"] in ("cavi-track-state-v3", "cavi-track-state-v4"):
                            _validate_snapshot_chain_controls(saved_chain, native_chain)
                        for saved_child, native_child in zip(saved_chain["devices"], native_chain["devices"]):
                            validate_device(saved_child, native_child)
        for saved_device, native_device in zip(target["devices"], current["devices"]):
            validate_device(saved_device, native_device)
        _, track = _track(song, track_id)
        writes, pad_restore = [], []
        panning_mixer = track.mixer_device
        route_previous = {}
        def write(owner, attribute, value, pan_binding=None):
            previous = getattr(owner, attribute)
            if previous != value:
                writes.append((owner, attribute, previous) + ((pan_binding,) if pan_binding is not None else ()))
                setattr(owner, attribute, value)
        def write_route(attribute, value):
            previous = getattr(track, attribute)
            if previous != value:
                route_previous.setdefault(attribute, previous)
                setattr(track, attribute, value)
        if group_context is None:
            song.begin_undo_step()
        try:
            if target["mixer"]["pan"] != current["mixer"]["pan"]["value"]:
                _require_stereo_pan(track.mixer_device)
            write(track, "name", target["track"]["name"])
            write(track.mixer_device.volume, "value", target["mixer"]["volume"])
            _write_stereo_pan(panning_mixer, target["mixer"]["pan"], write, (song, track_id, track))
            write(track, "mute", target["mixer"]["mute"])
            write(track, "solo", target["mixer"]["solo"])
            for send, saved in zip(track.mixer_device.sends, target["mixer"]["sends"]):
                write(send, "value", saved["value"])
            route_attributes = {"inputTypeId": "current_input_routing", "outputTypeId": "current_output_routing"}
            for key, attribute in route_attributes.items():
                selected = selected_routes[key]
                if selected is not None:
                    write_route(attribute, selected["name"])
            channel_specs = (
                ("inputChannelId", "current_input_sub_routing", track.available_input_routing_channels),
                ("outputChannelId", "current_output_sub_routing", track.available_output_routing_channels),
            )
            for key, attribute, native_choices in channel_specs:
                choices = [_routing_option(choice) for choice in native_choices]
                identifier = target["routing"][key]
                selected = next((choice for choice in choices if choice["id"] == identifier), None) if identifier is not None else None
                if identifier is not None and selected is None:
                    raise ValueError(f"snapshot routing {key} is unavailable after changing routing type")
                if selected is not None and sum(choice["name"] == selected["name"] for choice in choices) > 1:
                    raise ValueError(f"snapshot routing {key} has an ambiguous routing label")
                if selected is not None:
                    write_route(attribute, selected["name"])
            if target["routing"]["monitoring"] is not None:
                write(track, "current_monitoring_state", target["routing"]["monitoring"])
            def apply_device(device, saved_device):
                write(device, "name", saved_device["name"])
                for parameter, saved in zip(device.parameters, saved_device["parameters"]):
                    write(parameter, "value", saved["value"])
                if nested and device.can_have_chains:
                    for key, native_chains in (("chains", device.chains), ("returnChains", getattr(device, "return_chains", ()))):
                        for chain, saved_chain in zip(native_chains, saved_device[key]):
                            write(chain, "name", saved_chain["name"])
                            if target["format"] in ("cavi-track-state-v3", "cavi-track-state-v4"):
                                _apply_snapshot_chain_controls(chain, saved_chain, write)
                            for child, saved_child in zip(chain.devices, saved_chain["devices"]):
                                apply_device(child, saved_child)
                if target["format"] == "cavi-track-state-v4":
                    _apply_snapshot_drum_pads(device, saved_device, pad_restore)
            for device, saved_device in zip(track.devices, target["devices"]):
                apply_device(device, saved_device)
            result = _track_state_snapshot(song, track_id, state_version + 1)
            observed_target = _persisted_track_state(result, target["format"])
            if "isGrouped" in target["track"] or "groupTrackId" in target["track"]:
                observed_target["track"].update({"isGrouped": result["track"]["isGrouped"],
                                                 "groupTrackId": result["track"]["groupTrackId"]})
            if observed_target != target:
                raise ValueError("Live did not apply the complete track snapshot")
        except Exception as error:
            rollback_errors = _rollback_track_state_journal((track, writes, pad_restore, route_previous))
            if rollback_errors:
                details = "; ".join(str(item) for item in rollback_errors)
                raise RuntimeError(f"track recall failed: {error}; rollback failed: {details}; use Live undo") from error
            raise
        finally:
            if group_context is None:
                song.end_undo_step()
        if group_context is not None:
            group_context.journals.append((track, writes, pad_restore, route_previous))
        return result

# Bridge dispatch for this domain.
def _dispatch_0(song, request, method, params, state_version, application, fingerprint):
    return handle_get_device_chain_snapshot(song, method, params, state_version, application, fingerprint)

def _dispatch_1(song, request, method, params, state_version, application, fingerprint):
    return handle_get_track_state_snapshot(song, method, params, state_version, application, fingerprint)

def _dispatch_2(song, request, method, params, state_version, application, fingerprint):
    return handle_set_device_chain_snapshot(song, method, params, state_version, application, fingerprint)

def _dispatch_3(song, request, method, params, state_version, application, fingerprint):
    return handle_set_group_system_snapshot(song, method, params, state_version, application, fingerprint)

def _dispatch_4(song, request, method, params, state_version, application, fingerprint):
    return handle_set_track_state_snapshot(song, method, params, state_version, application, fingerprint)

def dispatch(song, request, method, params, state_version, application, fingerprint):
    handlers = {
        "get_device_chain_snapshot": _dispatch_0,
        "get_track_state_snapshot": _dispatch_1,
        "set_device_chain_snapshot": _dispatch_2,
        "set_group_system_snapshot": _dispatch_3,
        "set_track_state_snapshot": _dispatch_4,
    }
    return handlers[method](song, request, method, params, state_version, application, fingerprint)
