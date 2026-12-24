"""Read-only Set, selection, recording, and displayed-clip orientation."""
try:
    from .selection_context import read as _selection_context
    from .song_musical_context import read as _song_musical_context
    from .transport_recording_context import read as _transport_recording_context
    from .live_state import read as _live_state
    from .live_helpers import _clip_tonal_context, _device_owner, _device_record, _set_fingerprint, _track_record
except ImportError:
    from selection_context import read as _selection_context
    from song_musical_context import read as _song_musical_context
    from transport_recording_context import read as _transport_recording_context
    from live_state import read as _live_state
    from live_helpers import _clip_tonal_context, _device_owner, _device_record, _set_fingerprint, _track_record


def read(song, state_version, application=None):
    selection = _selection_context(song, state_version)
    displayed = selection["detailClip"]
    focus = {"status": "no_clip", "devices": []}
    owner_id = displayed["trackId"] if displayed else (selection["selectedTrack"] or {}).get("id")
    if owner_id:
        _, owner = _device_owner(song, owner_id)
        focus.update(trackId=owner_id, devices=[_device_record(device, f"{owner_id}:device-{i}")
                                              for i, device in enumerate(owner.devices)],
                     isFrozen=bool(getattr(owner, "is_frozen", False)))
    if displayed:
        focus = {**displayed, **_clip_tonal_context(song, displayed["trackId"], displayed["clipId"])}
    return {"stateVersion": state_version, "setFingerprint": _set_fingerprint(song),
            "live": _live_state(song, state_version, application, _set_fingerprint(song)),
            "musicalContext": _song_musical_context(song, state_version),
            "recording": _transport_recording_context(song, state_version),
            "history": {"canUndo": bool(song.can_undo), "canRedo": bool(song.can_redo)},
            "tracks": [_track_record(song, track, i) for i, track in enumerate(song.tracks)],
            "sceneCount": len(song.scenes), "selection": selection, "focus": focus,
            "scope": "Set metadata and displayed clip sampled in one Live callback; tonal evidence is limited to that clip."}

# Bridge dispatch for this domain.
def dispatch(song, request, method, params, state_version, application, fingerprint):
    return read(song, state_version, application)
