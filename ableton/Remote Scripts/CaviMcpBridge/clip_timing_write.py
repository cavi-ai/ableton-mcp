"""Dispatch handlers for clip timing write."""

try:
    from .live_helpers import _clip_slot, _clip_timing
except ImportError:
    from live_helpers import _clip_slot, _clip_timing

try:
    from .clip_timing import _apply_clip_timing
except ImportError:
    from clip_timing import _apply_clip_timing

def handle_get_clip_timing(song, method, params, state_version, application=None, fingerprint=None):
    if method == "get_clip_timing":
        return _clip_timing(song, params["trackId"], params["clipId"], state_version)

def handle_set_clip_timing(song, method, params, state_version, application=None, fingerprint=None):
    if method == "set_clip_timing":
        return _apply_clip_timing(song, params, state_version)

def handle_duplicate_clip_loop(song, method, params, state_version, application=None, fingerprint=None):
    if method == "duplicate_clip_loop":
        track_id, clip_id = params["trackId"], params["clipId"]
        _, _, slot = _clip_slot(song, track_id, clip_id)
        if not slot.has_clip:
            raise ValueError("clip slot is empty")
        if not slot.clip.looping:
            raise ValueError("clip looping must be enabled")
        slot.clip.duplicate_loop()
        return _clip_timing(song, track_id, clip_id, state_version + 1)
