"""Dispatch handlers for track structure."""

try:
    from .live_helpers import _track, _track_freeze_state, _track_record
except ImportError:
    from live_helpers import _track, _track_freeze_state, _track_record

def handle_get_track_freeze_state(song, method, params, state_version, application=None, fingerprint=None):
    if method == "get_track_freeze_state":
        return _track_freeze_state(song, params["trackId"], state_version)

def handle_set_track_freeze_state(song, method, params, state_version, application=None, fingerprint=None):
    if method == "set_track_freeze_state":
        raise ValueError("track freeze is read-only in the native API; use the guarded native UI path")

def handle_set_group_fold_state(song, method, params, state_version, application=None, fingerprint=None):
    if method == "set_group_fold_state":
        track_index, track = _track(song, params["trackId"])
        if not bool(getattr(track, "is_foldable", False)):
            raise ValueError("track is not a group")
        track.fold_state = 1 if params["folded"] else 0
        return {"stateVersion": state_version + 1, "track": _track_record(song, track, track_index)}

# Bridge dispatch for this domain.
def _dispatch_0(song, request, method, params, state_version, application, fingerprint):
    return handle_get_track_freeze_state(song, method, params, state_version, application, fingerprint)

def _dispatch_1(song, request, method, params, state_version, application, fingerprint):
    return handle_set_group_fold_state(song, method, params, state_version, application, fingerprint)

def _dispatch_2(song, request, method, params, state_version, application, fingerprint):
    return handle_set_track_freeze_state(song, method, params, state_version, application, fingerprint)

def dispatch(song, request, method, params, state_version, application, fingerprint):
    handlers = {
        "get_track_freeze_state": _dispatch_0,
        "set_group_fold_state": _dispatch_1,
        "set_track_freeze_state": _dispatch_2,
    }
    return handlers[method](song, request, method, params, state_version, application, fingerprint)
