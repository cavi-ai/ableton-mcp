"""Dispatch handlers for track routing write."""

try:
    from .live_helpers import _device_owner, _return_mixer_record, _routing_id, _routing_option, _track, _track_midi_routing, _track_record, _track_routing, _undo_step
    from . import track_mixer
except ImportError:
    from live_helpers import _device_owner, _return_mixer_record, _routing_id, _routing_option, _track, _track_midi_routing, _track_record, _track_routing, _undo_step
    import track_mixer

def handle_get_track_routing(song, method, params, state_version, application=None, fingerprint=None):
    if method == "get_track_routing":
        return _track_routing(song, params["trackId"], state_version)

def handle_get_track_midi_routing(song, method, params, state_version, application=None, fingerprint=None):
    if method == "get_track_midi_routing":
        return _track_midi_routing(song, params["trackId"], state_version)

def handle_set_track_midi_routing(song, method, params, state_version, application=None, fingerprint=None):
    if method == "set_track_midi_routing":
        if params.get("expectedStateVersion") != state_version:
            raise ValueError("track MIDI routing state version changed")
        current = _track_midi_routing(song, params["trackId"], state_version)
        if not current["midiRouting"]["supported"]:
            raise ValueError("track MIDI note routing is not exposed by this Live version")
        if params.get("before") != current["midiRouting"]:
            raise ValueError("track MIDI routing changed")
        changes = params.get("changes", {})
        if not isinstance(changes, dict) or not changes or not set(changes).issubset({"inNote", "outNote", "inScale", "outScale"}):
            raise ValueError("invalid MIDI routing changes")
        for key in ("inNote", "outNote"):
            if key in changes and (type(changes[key]) is not int or changes[key] < 0 or changes[key] > 127):
                raise ValueError(f"{key} must be a MIDI note from 0 to 127")
        for key in ("inScale", "outScale"):
            if key in changes and type(changes[key]) is not bool:
                raise ValueError(f"{key} must be boolean")
        _, track = _track(song, params["trackId"])
        with _undo_step(song):
            if "inNote" in changes:
                track.midi_map.in_note = int(changes["inNote"])
            if "outNote" in changes:
                track.midi_map.out_note = int(changes["outNote"])
            if "inScale" in changes:
                track.midi_map.in_scale = bool(changes["inScale"])
            if "outScale" in changes:
                track.midi_map.out_scale = bool(changes["outScale"])
        return _track_midi_routing(song, params["trackId"], state_version + 1)

def handle_route_tracks_to_bus(song, method, params, state_version, application=None, fingerprint=None):
    if method == "route_tracks_to_bus":
        if params.get("expectedStateVersion") != state_version:
            raise ValueError("bus routing state version changed")
        _, bus = _track(song, params["busTrackId"])
        if not bool(getattr(bus, "is_foldable", False)):
            raise ValueError("bus track is not a group")
        if params.get("bus") != _track_record(song, bus, int(params["busTrackId"].removeprefix("track-"))):
            raise ValueError("bus track changed")
        destinations, seen = [], set()
        for route_change in params["routes"]:
            track_id = route_change["trackId"]
            if track_id in seen or track_id == params["busTrackId"]:
                raise ValueError("duplicate source track or bus routed to itself")
            seen.add(track_id)
            _, track = _track(song, track_id)
            current = _track_routing(song, track_id, state_version)["output"]["type"]
            if route_change.get("before") != current:
                raise ValueError("source routing changed")
            matches = [option for option in track.available_output_routing_types
                       if _routing_id(option) == route_change["outputTypeId"]]
            if len(matches) != 1:
                raise ValueError("bus output routing is missing or ambiguous")
            previous_name = current["name"]
            if current["id"] == "Group":
                parent = getattr(track, "group_track", None) if bool(getattr(track, "is_grouped", False)) else None
                parent_choices = [option for option in track.available_output_routing_types
                                  if _routing_option(option)["name"] == getattr(parent, "name", None)]
                if parent is None or len(parent_choices) != 1:
                    raise ValueError("current Group route cannot be restored unambiguously")
                previous_name = _routing_option(parent_choices[0])["name"]
            destinations.append((track_id, track, _routing_option(matches[0])["name"], previous_name))
        if not destinations:
            raise ValueError("no source tracks")
        applied = []
        with _undo_step(song):
            try:
                for _, track, name, previous in destinations:
                    track.current_output_routing = name
                    applied.append((track, previous))
                for route_change in params["routes"]:
                    _, track = _track(song, route_change["trackId"])
                    observed = _track_routing(song, route_change["trackId"], state_version)["output"]["type"]
                    grouped_to_bus = (observed["id"] == "Group"
                                      and bool(getattr(track, "is_grouped", False))
                                      and getattr(track, "group_track", None) == bus)
                    if observed["id"] != route_change["outputTypeId"] and not grouped_to_bus:
                        raise ValueError("native bus routing did not match the requested destination")
            except Exception as error:
                try:
                    for track, previous in reversed(applied):
                        track.current_output_routing = previous
                except Exception as rollback_error:
                    raise RuntimeError(f"bus routing failed: {error}; rollback failed: {rollback_error}; use Live undo") from error
                raise
        routes = [_track_routing(song, track_id, state_version + 1) for track_id, _, _, _ in destinations]
        return {"stateVersion": state_version + 1, "busTrackId": params["busTrackId"], "routes": routes}

def handle_route_tracks_to_return_bus(song, method, params, state_version, application=None, fingerprint=None):
    if method == "route_tracks_to_return_bus":
        if params.get("expectedStateVersion") != state_version:
            raise ValueError("Return-bus routing state version changed")
        return_id = params["returnTrackId"]
        if not isinstance(return_id, str) or not return_id.startswith("return-"):
            raise ValueError("invalid Return-bus ID")
        _, return_track = _device_owner(song, return_id)
        return_index = int(return_id.removeprefix("return-"))
        if params.get("beforeReturn") != _return_mixer_record(return_track, return_index):
            raise ValueError("Return bus changed")
        value = params.get("sendValue")
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 1:
            raise ValueError("invalid send value")
        changes, seen = [], set()
        for route in params["routes"]:
            track_id = route["trackId"]
            if track_id in seen:
                raise ValueError("duplicate source track")
            seen.add(track_id)
            _, track = _track(song, track_id)
            before_mixer = track_mixer.read(song, {"trackId": track_id}, state_version)
            before_routing = _track_routing(song, track_id, state_version)
            if route.get("beforeMixer") != before_mixer or route.get("beforeRouting") != before_routing:
                raise ValueError("source mixer or routing changed")
            sends = [send for send in before_mixer["sends"] if send["id"] == route["sendId"] and send["returnTrackId"] == return_id]
            choices = [choice for choice in before_routing["output"]["availableTypes"]
                       if choice["id"] == route["outputTypeId"] and choice["name"] == "Sends Only"]
            if len(sends) != 1 or len(choices) != 1 or not sends[0]["min"] <= value <= sends[0]["max"]:
                raise ValueError("Return send or Sends Only routing unavailable")
            send_index = int(route["sendId"].removeprefix("send-"))
            changes.append((track_id, track, track.mixer_device.sends[send_index], choices[0]["name"]))
        if not changes:
            raise ValueError("no source tracks")
        with _undo_step(song):
            for _, track, send, output_name in changes:
                send.value = value
                track.current_output_routing = output_name
        observed_routes = []
        for track_id, _, _, _ in changes:
            mixer = track_mixer.read(song, {"trackId": track_id}, state_version + 1)
            routing = _track_routing(song, track_id, state_version + 1)
            observed_routes.append({"trackId": track_id, "mixer": mixer, "routing": routing})
        return {"stateVersion": state_version + 1, "returnTrackId": return_id, "routes": observed_routes}

# Bridge dispatch for this domain.
def _dispatch_0(song, request, method, params, state_version, application, fingerprint):
    return handle_get_track_midi_routing(song, method, params, state_version, application, fingerprint)

def _dispatch_1(song, request, method, params, state_version, application, fingerprint):
    return handle_get_track_routing(song, method, params, state_version, application, fingerprint)

def _dispatch_2(song, request, method, params, state_version, application, fingerprint):
    return handle_route_tracks_to_bus(song, method, params, state_version, application, fingerprint)

def _dispatch_3(song, request, method, params, state_version, application, fingerprint):
    return handle_route_tracks_to_return_bus(song, method, params, state_version, application, fingerprint)

def _dispatch_4(song, request, method, params, state_version, application, fingerprint):
    return handle_set_track_midi_routing(song, method, params, state_version, application, fingerprint)

def dispatch(song, request, method, params, state_version, application, fingerprint):
    handlers = {
        "get_track_midi_routing": _dispatch_0,
        "get_track_routing": _dispatch_1,
        "route_tracks_to_bus": _dispatch_2,
        "route_tracks_to_return_bus": _dispatch_3,
        "set_track_midi_routing": _dispatch_4,
    }
    return handlers[method](song, request, method, params, state_version, application, fingerprint)
