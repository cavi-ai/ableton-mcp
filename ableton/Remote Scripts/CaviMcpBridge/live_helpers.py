"""Shared Live object helpers used by bridge dispatch and domain modules."""
import hashlib
from contextlib import contextmanager

CLIP_QUANTIZATION_NAMES = (
    "global", "none", "8_bars", "4_bars", "2_bars", "1_bar", "1_2", "1_2_triplet",
    "1_4", "1_4_triplet", "1_8", "1_8_triplet", "1_16", "1_16_triplet", "1_32",
)
CLIP_GRID_NAMES = ("none", "8_bars", "4_bars", "2_bars", "1_bar", "1_2", "1_4", "1_8", "1_16", "1_32")
CLIP_LAUNCH_MODE_NAMES = ("trigger", "gate", "toggle", "repeat")
AUDIO_WARP_MODE_NAMES = ("beats", "tones", "texture", "re_pitch", "complex", "rex", "complex_pro")


@contextmanager
def _undo_step(song):
    song.begin_undo_step()
    try:
        yield
    finally:
        song.end_undo_step()


def _track(song, track_id):
    if not isinstance(track_id, str) or not track_id.startswith("track-"):
        raise ValueError("invalid track ID")
    suffix = track_id.removeprefix("track-")
    if not suffix.isascii() or not suffix.isdigit():
        raise ValueError("invalid track ID")
    index = int(suffix)
    if str(index) != suffix or index >= len(song.tracks):
        raise ValueError("track ID is noncanonical or unavailable")
    return index, song.tracks[index]


def _clip_slot(song, track_id, clip_id):
    track_index, track = _track(song, track_id)
    expected = f"track-{track_index}:clip-"
    if not isinstance(clip_id, str) or not clip_id.startswith(expected):
        raise ValueError("clipId does not belong to trackId")
    suffix = clip_id.removeprefix(expected)
    if not suffix.isascii() or not suffix.isdigit():
        raise ValueError("invalid clip slot ID")
    index = int(suffix)
    if str(index) != suffix or index >= len(track.clip_slots):
        raise ValueError("clip slot ID is noncanonical or unavailable")
    return track, index, track.clip_slots[index]


def _enum_record(value, names):
    number = int(value)
    return {
        "value": number,
        "name": names[number] if 0 <= number < len(names) else "unknown",
        "choices": [{"value": index, "name": name} for index, name in enumerate(names)],
    }


def _grooves(song):
    pool = getattr(song, "groove_pool", None)
    return list(getattr(pool, "grooves", ()))


def _groove_base_options(groove):
    enum = type(groove.base)
    names = (("1_4", "gb_four"), ("1_8", "gb_eight"), ("1_8_triplet", "gb_eight_triplet"),
        ("1_16", "gb_sixteen"), ("1_16_triplet", "gb_sixteen_triplet"), ("1_32", "gb_thirtytwo"))
    return [(name, getattr(enum, attribute)) for name, attribute in names if hasattr(enum, attribute)]


def _groove_record(groove, index):
    choices = [{"value": int(value), "name": name} for name, value in _groove_base_options(groove)]
    return {
        "id": f"groove-{index}", "name": getattr(groove, "name", f"Groove {index + 1}"),
        "base": int(groove.base), "timingAmount": float(groove.timing_amount),
        "quantizationAmount": float(groove.quantization_amount),
        "randomAmount": float(groove.random_amount),
        "velocityAmount": float(groove.velocity_amount),
        "baseGrid": {"value": int(groove.base), "name": next((choice["name"] for choice in choices if choice["value"] == int(groove.base)), "unknown"), "choices": choices},
    }


def _clip_timing(song, track_id, clip_id, state_version):
    clip, timeline = _clip_reference(song, track_id, clip_id)
    grooves = _grooves(song)
    groove_id = next((f"groove-{index}" for index, groove in enumerate(grooves) if groove == clip.groove), None)
    unwarped_audio = bool(getattr(clip, "is_audio_clip", False)) and not bool(clip.warping)
    loop = {"enabled": bool(clip.looping)}
    if unwarped_audio:
        loop.update(unit="seconds", startSeconds=float(clip.loop_start), endSeconds=float(clip.loop_end))
    else:
        loop.update(startBeats=float(clip.loop_start), endBeats=float(clip.loop_end))
    return {
        "stateVersion": state_version, "trackId": track_id, "clipId": clip_id,
        "location": "arrangement" if timeline is not None else "session", "timeline": timeline,
        "loop": loop,
        "markers": {"supported": True, "unit": "seconds" if unwarped_audio else "beats",
                    "startSeconds" if unwarped_audio else "startBeats": float(clip.loop_start if unwarped_audio else clip.start_marker),
                    "endSeconds" if unwarped_audio else "endBeats": float(clip.loop_end if unwarped_audio else clip.end_marker)}
        if hasattr(clip, "start_marker") and hasattr(clip, "end_marker") else {"supported": False},
        "timeSignature": {"numerator": int(clip.signature_numerator), "denominator": int(clip.signature_denominator)},
        "launchQuantization": _enum_record(clip.launch_quantization, CLIP_QUANTIZATION_NAMES),
        "launchMode": {"supported": True, **_enum_record(clip.launch_mode, CLIP_LAUNCH_MODE_NAMES)}
        if timeline is None and hasattr(clip, "launch_mode") and int(clip.launch_mode) in range(4) else {"supported": False},
        "editorGrid": {
            "quantization": _enum_record(clip.view.grid_quantization, CLIP_GRID_NAMES),
            "isTriplet": bool(clip.view.grid_is_triplet),
        },
        "launchLegato": {"supported": True, "enabled": bool(clip.legato)}
        if timeline is None and hasattr(clip, "legato") else {"supported": False},
        "mute": {"supported": True, "enabled": bool(clip.muted)}
        if hasattr(clip, "muted") else {"supported": False},
        "grooveId": groove_id,
        "availableGrooves": [_groove_record(groove, index) for index, groove in enumerate(grooves)],
    }


def _clip_reference(song, track_id, clip_id):
    if not isinstance(clip_id, str):
        raise ValueError("invalid clip ID")
    if ":arrangement-clip-" in clip_id:
        _, track = _track(song, track_id)
        prefix = f"{track_id}:arrangement-clip-"
        suffix = clip_id[len(prefix):] if clip_id.startswith(prefix) else ""
        if not suffix.isascii() or not suffix.isdigit() or str(int(suffix)) != suffix or int(suffix) >= len(track.arrangement_clips):
            raise ValueError("unknown Arrangement clip ID")
        index = int(suffix)
        clip = track.arrangement_clips[index]
        return clip, _arrangement_clip_record(clip, track_id, index)
    _, _, slot = _clip_slot(song, track_id, clip_id)
    if not slot.has_clip:
        raise ValueError("clip slot is empty")
    return slot.clip, None


def _audio_clip(song, track_id, clip_id):
    clip, timeline = _clip_reference(song, track_id, clip_id)
    if not getattr(clip, "is_audio_clip", False):
        raise ValueError("clip is not an audio clip")
    return clip, timeline


def _midi_clip(song, track_id, clip_id):
    clip, timeline = _clip_reference(song, track_id, clip_id)
    if hasattr(clip, "is_midi_clip") and not clip.is_midi_clip:
        raise ValueError("clip is not a MIDI clip")
    return clip, timeline


def _audio_clip_state(song, track_id, clip_id, state_version):
    clip, timeline = _audio_clip(song, track_id, clip_id)
    return {
        "stateVersion": state_version, "trackId": track_id, "clipId": clip_id,
        "location": "arrangement" if timeline is not None else "session", "timeline": timeline,
        "source": {"path": getattr(clip, "file_path", None), "lengthSamples": getattr(clip, "sample_length", None)},
        "gain": {"value": float(clip.gain), "min": 0.0, "max": 1.0, "displayValue": clip.gain_display_string},
        "pitch": {"coarse": int(clip.pitch_coarse), "fine": int(clip.pitch_fine)},
        "warping": bool(clip.warping), "warpMode": _enum_record(clip.warp_mode, AUDIO_WARP_MODE_NAMES),
        "fades": {"supported": hasattr(clip, "fades"),
                  "enabled": bool(clip.fades) if hasattr(clip, "fades") else None},
        "warpMarkers": {"supported": hasattr(clip, "warp_markers"), "markers": [
            {"sampleTime": float(marker.sample_time), "beatTime": float(marker.beat_time)}
            for marker in getattr(clip, "warp_markers", ())
        ]},
        "markers": {"unit": "beats" if clip.warping else "seconds",
                    "startBeats" if clip.warping else "startSeconds": float(clip.start_marker if clip.warping else clip.loop_start),
                    "endBeats" if clip.warping else "endSeconds": float(clip.end_marker if clip.warping else clip.loop_end)},
        "loop": {"enabled": bool(clip.looping), "unit": "beats" if clip.warping else "seconds",
                 "startBeats" if clip.warping else "startSeconds": float(clip.loop_start),
                 "endBeats" if clip.warping else "endSeconds": float(clip.loop_end)},
    }


def _arrangement_clip_record(clip, track_id, index):
    return {"id": f"{track_id}:arrangement-clip-{index}", "name": clip.name,
            "startBeats": float(clip.start_time), "endBeats": float(clip.end_time),
            "lengthBeats": float(clip.end_time - clip.start_time),
            "type": "audio" if clip.is_audio_clip else "midi"}


def _arrangement_clips(song, track_id, state_version):
    _, track = _track(song, track_id)
    return {"stateVersion": state_version, "trackId": track_id,
            "clips": [_arrangement_clip_record(clip, track_id, index)
                      for index, clip in enumerate(track.arrangement_clips)]}


def _set_fingerprint(song):
    identity = (getattr(song, "file_path", ""), len(song.tracks),
                tuple(getattr(track, "name", "") for track in song.tracks),
                tuple(getattr(scene, "name", "") for scene in song.scenes),
                float(song.tempo))
    return hashlib.sha256(repr(identity).encode()).hexdigest()[:16]
