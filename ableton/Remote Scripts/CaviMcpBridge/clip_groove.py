"""Read-only clip groove, timing, and source-content context."""
import math

try:
    from .live_helpers import (
        _audio_clip_state, _clip_groove_removal_context, _clip_reference, _clip_timing,
        _groove_base_options, _grooves, _midi_clip_notes_extended, _song_musical_context,
        _track, _undo_step,
    )
except ImportError:
    from live_helpers import (
        _audio_clip_state, _clip_groove_removal_context, _clip_reference, _clip_timing,
        _groove_base_options, _grooves, _midi_clip_notes_extended, _song_musical_context,
        _track, _undo_step,
    )


def context(song, params, state_version):
    _, track = _track(song, params["trackId"])
    clip, _ = _clip_reference(song, params["trackId"], params["clipId"])
    audio = bool(getattr(clip, "is_audio_clip", False))
    content = (_audio_clip_state(song, params["trackId"], params["clipId"], state_version) if audio
               else _midi_clip_notes_extended(song, params, state_version))
    return {"stateVersion": state_version, "trackId": params["trackId"], "clipId": params["clipId"],
            "trackName": track.name, "clipName": clip.name,
            "source": {"type": "audio" if audio else "midi", "content": content},
            "timing": _clip_timing(song, params["trackId"], params["clipId"], state_version),
            "musicalContext": _song_musical_context(song, state_version)}


def handle_get_clip_groove_removal_context(song, method, params, state_version, application=None, fingerprint=None):
    if method in ("get_clip_groove_removal_context", "prepare_clip_groove_removal"):
        before = _clip_groove_removal_context(song, params, state_version, application)
        if method == "get_clip_groove_removal_context":
            return before
        if params.get("expectedStateVersion") != state_version or params.get("before") != before:
            raise ValueError("groove removal context changed; review a fresh plan")
        _, track = _track(song, params["trackId"])
        clip, _ = _clip_reference(song, params["trackId"], params["clipId"])
        song.view.selected_track = track
        song.view.detail_clip = clip
        application.view.show_view("Detail/Clip")
        if song.view.detail_clip != clip:
            raise RuntimeError("exact Clip View selection was not observed")
        return {"stateVersion": state_version + 1, "prepared": True,
                "clipName": clip.name, "trackId": params["trackId"], "clipId": params["clipId"]}

def handle_set_groove(song, method, params, state_version, application=None, fingerprint=None):
    if method == "set_groove":
        if _song_musical_context(song, state_version) != params["before"]:
            raise ValueError("groove pool or musical context changed")
        grooves = _grooves(song)
        matches = [groove for index, groove in enumerate(grooves) if f"groove-{index}" == params["grooveId"]]
        if len(matches) != 1:
            raise ValueError("unknown groove")
        groove = matches[0]
        properties = {"baseGrid": "base", "name": "name", "timingAmount": "timing_amount", "quantizationAmount": "quantization_amount",
            "randomAmount": "random_amount", "velocityAmount": "velocity_amount"}
        changes = params["changes"]
        if not changes or not set(changes).issubset(properties):
            raise ValueError("invalid groove changes")
        values = {}
        for key, change in changes.items():
            value = change["value"]
            if key == "baseGrid":
                matches = [native for name, native in _groove_base_options(groove) if {"value": int(native), "name": name} == value]
                if len(matches) != 1:
                    raise ValueError("unknown or unavailable native groove base grid")
                value = matches[0]
            elif key == "name":
                if not isinstance(value, str) or not value.strip():
                    raise ValueError("invalid groove name")
            else:
                if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not (-100 if key == "velocityAmount" else 0) <= value <= 100:
                    raise ValueError("invalid groove percentage")
                value = float(value)
            values[properties[key]] = value
        with _undo_step(song):
            for attribute, value in values.items():
                setattr(groove, attribute, value)
        return _song_musical_context(song, state_version + 1)

def handle_create_groove(song, method, params, state_version, application=None, fingerprint=None):
    if method == "create_groove":
        if _song_musical_context(song, state_version) != params["before"]:
            raise ValueError("groove pool or musical context changed")
        groove_pool = getattr(song, "groove_pool", None)
        if groove_pool is None or not callable(getattr(groove_pool, "create_groove", None)):
            raise ValueError("groove pool creation is not exposed by this Live version")
        name = params.get("name")
        if name is not None and (not isinstance(name, str) or not name.strip()):
            raise ValueError("invalid groove name")
        with _undo_step(song):
            groove = groove_pool.create_groove()
            if name is not None:
                groove.name = name.strip()
        return _song_musical_context(song, state_version + 1)

# Bridge dispatch for this domain.
def _dispatch_0(song, request, method, params, state_version, application, fingerprint):
    return handle_create_groove(song, method, params, state_version, application, fingerprint)

def _dispatch_1(song, request, method, params, state_version, application, fingerprint):
    return context(song, params, state_version)

def _dispatch_2(song, request, method, params, state_version, application, fingerprint):
    return handle_get_clip_groove_removal_context(song, method, params, state_version, application, fingerprint)

def _dispatch_3(song, request, method, params, state_version, application, fingerprint):
    return handle_set_groove(song, method, params, state_version, application, fingerprint)

def dispatch(song, request, method, params, state_version, application, fingerprint):
    handlers = {
        "create_groove": _dispatch_0,
        "get_clip_groove_context": _dispatch_1,
        "get_clip_groove_removal_context": _dispatch_2,
        "prepare_clip_groove_removal": _dispatch_2,
        "set_groove": _dispatch_3,
    }
    return handlers[method](song, request, method, params, state_version, application, fingerprint)
