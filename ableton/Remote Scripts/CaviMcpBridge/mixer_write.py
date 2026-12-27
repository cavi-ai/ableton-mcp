"""Dispatch handlers for mixer write."""

try:
    from .live_helpers import _device_sidechain_routing, _return_routing, _set_mixer
except ImportError:
    from live_helpers import _device_sidechain_routing, _return_routing, _set_mixer

def handle_get_set_mixer(song, method, params, state_version, application=None, fingerprint=None):
    if method == "get_set_mixer":
        return _set_mixer(song, state_version)

def handle_get_return_routing(song, method, params, state_version, application=None, fingerprint=None):
    if method == "get_return_routing":
        return _return_routing(song, params["returnTrackId"], state_version)

def handle_create_return_track(song, method, params, state_version, application=None, fingerprint=None):
    if method == "create_return_track":
        before = _set_mixer(song, state_version)["returns"]
        if before != params["beforeReturns"]:
            raise ValueError("return tracks changed")
        name = params["name"]
        if not isinstance(name, str) or not name.strip():
            raise ValueError("return track name must not be empty")
        if not callable(getattr(song, "create_return_track", None)):
            raise ValueError("Live does not expose return track creation")
        index = len(song.return_tracks)
        song.begin_undo_step()
        try:
            song.create_return_track()
            if len(song.return_tracks) != index + 1:
                raise RuntimeError("Live did not append exactly one return track")
            song.return_tracks[index].name = name
        except Exception:
            if len(song.return_tracks) == index + 1 and callable(getattr(song, "delete_return_track", None)):
                song.delete_return_track(index)
            raise
        finally:
            song.end_undo_step()
        return {"stateVersion": state_version + 1,
                "return": {"id": f"return-{index}", "name": song.return_tracks[index].name}}

def handle_get_device_sidechain_routing(song, method, params, state_version, application=None, fingerprint=None):
    if method == "get_device_sidechain_routing":
        return _device_sidechain_routing(song, params["trackId"], params["deviceId"], state_version)

# Bridge dispatch for this domain.
def _dispatch_0(song, request, method, params, state_version, application, fingerprint):
    return handle_create_return_track(song, method, params, state_version, application, fingerprint)

def _dispatch_1(song, request, method, params, state_version, application, fingerprint):
    return handle_get_device_sidechain_routing(song, method, params, state_version, application, fingerprint)

def _dispatch_2(song, request, method, params, state_version, application, fingerprint):
    return handle_get_return_routing(song, method, params, state_version, application, fingerprint)

def _dispatch_3(song, request, method, params, state_version, application, fingerprint):
    return handle_get_set_mixer(song, method, params, state_version, application, fingerprint)

def dispatch(song, request, method, params, state_version, application, fingerprint):
    handlers = {
        "create_return_track": _dispatch_0,
        "get_device_sidechain_routing": _dispatch_1,
        "get_return_routing": _dispatch_2,
        "get_set_mixer": _dispatch_3,
    }
    return handlers[method](song, request, method, params, state_version, application, fingerprint)
