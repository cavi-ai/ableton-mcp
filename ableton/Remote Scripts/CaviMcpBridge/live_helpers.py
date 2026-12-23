"""Shared Live object helpers used by bridge dispatch and domain modules."""
import hashlib
import json
import math
import os
import re
import uuid
from contextlib import contextmanager

try:
    import Live
except ImportError:
    Live = None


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


BRIDGE_VERSION = "0.4.0"
with open(os.path.join(os.path.dirname(__file__), "capabilities.json"), encoding="utf-8") as capability_file:
    CAPABILITIES = tuple(json.load(capability_file))

NOTE_NAMES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")

SONG_QUANTIZATION_NAMES = (
    "none", "8_bars", "4_bars", "2_bars", "1_bar", "1_2", "1_2_triplet",
    "1_4", "1_4_triplet", "1_8", "1_8_triplet", "1_16", "1_16_triplet", "1_32",
)

RECORD_QUANTIZATION_NAMES = (
    "none", "1_4", "1_8", "1_8_triplet", "1_8_and_triplet", "1_16",
    "1_16_triplet", "1_16_and_triplet", "1_32",
)

COUNT_IN_DURATION_NAMES = ("none", "one_bar", "two_bars", "four_bars")

def _device_owner(song, owner_id):
    if owner_id == "master":
        return "master", song.master_track
    if isinstance(owner_id, str) and owner_id.startswith("return-"):
        suffix = owner_id.removeprefix("return-")
        if not suffix.isascii() or not suffix.isdigit():
            raise ValueError("invalid device owner ID")
        index = int(suffix)
        if str(index) != suffix or index >= len(song.return_tracks):
            raise ValueError("device owner ID is noncanonical or unavailable")
        return owner_id, song.return_tracks[index]
    index, track = _track(song, owner_id)
    return f"track-{index}", track

def _track_record(song, track, index):
    is_group = bool(getattr(track, "is_foldable", False))
    is_grouped = bool(getattr(track, "is_grouped", False))
    group_track_id = None
    if is_grouped:
        group_track = getattr(track, "group_track", None)
        group_index = next((i for i, candidate in enumerate(song.tracks) if candidate == group_track), None)
        if group_index is not None:
            group_track_id = f"track-{group_index}"
    return {
        "id": f"track-{index}", "name": track.name, "mute": bool(track.mute),
        "solo": bool(track.solo), "armed": bool(track.arm) if getattr(track, "can_be_armed", True) else False,
        "volume": track.mixer_device.volume.value, "pan": track.mixer_device.panning.value,
        "type": _track_type(track),
        "isGroup": is_group, "isGrouped": is_grouped, "groupTrackId": group_track_id,
        "foldState": int(track.fold_state) if is_group else None,
    }

def _track_type(track):
    if bool(getattr(track, "is_foldable", False)):
        return "group"
    if bool(getattr(track, "has_midi_input", False)):
        return "midi"
    if bool(getattr(track, "has_audio_input", False)):
        return "audio"
    return "unknown"

def _device(song, track_id, device_id):
    owner_id, track = _device_owner(song, track_id)
    expected = f"{owner_id}:device-"
    if not device_id.startswith(expected):
        raise ValueError("deviceId does not belong to trackId")
    parts = device_id.removeprefix(expected).split("/")
    if not parts[0].isdigit() or len(parts) % 2 != 1:
        raise ValueError("invalid device path")
    index = int(parts[0])
    owner = track
    try:
        device = owner.devices[index]
        for position in range(1, len(parts), 2):
            chain_part, device_part = parts[position:position + 2]
            chain_prefix = "return-chain-" if chain_part.startswith("return-chain-") else "chain-"
            if not chain_part.startswith(chain_prefix) or not device_part.startswith("device-"):
                raise ValueError("invalid device path")
            chain_index = chain_part.removeprefix(chain_prefix)
            child_index = device_part.removeprefix("device-")
            if not chain_index.isdigit() or not child_index.isdigit():
                raise ValueError("invalid device path")
            if not device.can_have_chains:
                raise ValueError("device has no chains")
            chains = device.return_chains if chain_prefix == "return-chain-" else device.chains
            owner = chains[int(chain_index)]
            index = int(child_index)
            device = owner.devices[index]
    except (IndexError, AttributeError):
        raise ValueError("unknown device path") from None
    return owner, index, device

def _clamp(value, target):
    return max(target.min, min(target.max, float(value)))

def _change_value(change):
    return change.get("value") if isinstance(change, dict) else change

def _arrangement_cue_points(song, state_version):
    return {
        "stateVersion": state_version,
        "cuePoints": [{"id": f"cue-{i}", "name": cue.name, "timeBeats": float(cue.time)} for i, cue in enumerate(song.cue_points)],
    }

def _clip_list(song, track_id, state_version):
    index, track = _track(song, track_id)
    return {
        "stateVersion": state_version, "trackId": track_id,
        "isGroup": bool(getattr(track, "is_foldable", False)),
        "groupLaunchRecordingRisk": bool(getattr(track, "is_foldable", False)) and any(
            bool(item.arm) for item in song.tracks if getattr(item, "can_be_armed", True)),
        "armed": bool(track.arm) if getattr(track, "can_be_armed", True) else False,
        "canBeArmed": bool(getattr(track, "can_be_armed", True)),
        "isFrozen": bool(getattr(track, "is_frozen", False)),
        "launchQuantizationChoices": [{"value": value, "name": name}
                                      for value, name in enumerate(CLIP_QUANTIZATION_NAMES)],
        "clips": [{
            "id": f"track-{index}:clip-{slot_index}",
            "name": slot.clip.name if slot.has_clip else None,
            "hasClip": bool(slot.has_clip),
            "durationUnit": ("seconds" if getattr(slot.clip, "is_audio_clip", False) and not slot.clip.warping else "beats") if slot.has_clip else None,
            "lengthBeats": float(slot.clip.length) if slot.has_clip and not (getattr(slot.clip, "is_audio_clip", False) and not slot.clip.warping) else None,
            "lengthSeconds": float(slot.clip.loop_end - slot.clip.loop_start) if slot.has_clip and getattr(slot.clip, "is_audio_clip", False) and not slot.clip.warping else None,
            "isPlaying": bool(slot.clip.is_playing) if slot.has_clip else False,
            "isRecording": bool(getattr(slot.clip, "is_recording", False)) if slot.has_clip else False,
            "isTriggered": bool(getattr(slot, "is_triggered", False)) or
                           (bool(getattr(slot.clip, "is_triggered", False)) if slot.has_clip else False),
        } for slot_index, slot in enumerate(track.clip_slots)],
    }

_arrangement_source_song = None

_arrangement_source_identities = {}

def _session_arrangement_placement(timing):
    markers, loop = timing['markers'], timing['loop']
    if not markers.get('supported') or markers.get('unit') != 'beats':
        raise ValueError('Arrangement placement requires native beat markers')
    start, end = markers['startBeats'], markers['endBeats']
    if not all(math.isfinite(value) for value in (start, end, loop['startBeats'], loop['endBeats'])) or end <= start:
        raise ValueError('Arrangement placement marker range is invalid')
    period = loop['endBeats'] - loop['startBeats']
    lead_in = max(0.0, loop['startBeats'] - start) if loop['enabled'] else 0.0
    length = period + lead_in if loop['enabled'] else end - start
    if not math.isfinite(length) or length <= 0 or (loop['enabled'] and period <= 0):
        raise ValueError('Arrangement placement range must be finite and positive')
    return {'unit': 'beats', 'lengthBeats': length, 'leadInBeats': lead_in,
            'loopLengthBeats': period if loop['enabled'] else None,
            'basis': 'loop-plus-lead-in' if loop['enabled'] else 'markers'}

def _session_clip_arrangement_source(song, params, state_version):
    global _arrangement_source_song
    track_id, clip_id = params["trackId"], params["clipId"]
    track, _, slot = _clip_slot(song, track_id, clip_id)
    if not slot.has_clip:
        raise ValueError("source clip is empty")
    if bool(getattr(track, "is_frozen", False)):
        raise ValueError("Arrangement placement source track is frozen")
    clip = slot.clip
    if bool(getattr(clip, "is_recording", False)) or bool(getattr(slot, "is_triggered", False)):
        raise ValueError("resolve source recording or pending clip launch before placement")
    audio = bool(getattr(clip, "is_audio_clip", False))
    if audio and not clip.warping:
        raise ValueError("unwarped placement requires tempo-map duration conversion")
    source = next(row for row in _clip_list(song, track_id, state_version)["clips"] if row["id"] == clip_id)
    timing = _clip_timing(song, track_id, clip_id, state_version)
    for key in ("stateVersion", "trackId", "clipId", "location", "timeline"):
        timing.pop(key, None)
    placement = _session_arrangement_placement(timing)
    content = {"source": source, "timing": timing, 'placement': placement,
               "startMarker": float(getattr(clip, "start_marker", clip.loop_start)),
               "endMarker": float(getattr(clip, "end_marker", clip.loop_end)),
               "color": getattr(clip, "color", None)}
    note_count = None
    if audio:
        audio_state = _audio_clip_state(song, track_id, clip_id, state_version)
        for key in ("stateVersion", "trackId", "clipId", "location", "timeline"):
            audio_state.pop(key, None)
        content["audio"] = audio_state
    else:
        notes = list(clip.get_all_notes_extended())
        if len(notes) > 4096:
            raise ValueError("Arrangement placement supports at most 4096 source MIDI notes")
        content["notes"] = sorted([_midi_note_record(note) for note in notes], key=lambda note: note["noteId"])
        note_count = len(notes)
    if len(track.arrangement_clips) > 4096:
        raise ValueError("Arrangement placement supports at most 4096 existing clips per track")
    if _arrangement_source_song != song:
        _arrangement_source_song = song
        _arrangement_source_identities.clear()
    key, identity = (track_id, clip_id), (track, slot, clip)
    cached = _arrangement_source_identities.get(key)
    if cached is None or cached[0] != identity:
        if key not in _arrangement_source_identities and len(_arrangement_source_identities) >= 64:
            del _arrangement_source_identities[next(iter(_arrangement_source_identities))]
        cached = (identity, str(uuid.uuid4()))
        _arrangement_source_identities[key] = cached
    digest = hashlib.sha256(json.dumps(content, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()
    return {"stateVersion": state_version, "trackId": track_id, "clipId": clip_id,
            "source": source, 'placement': placement, "beforeArrangement": _arrangement_clips(song, track_id, state_version)["clips"],
            "sourceGuard": {"identityToken": cached[1], "contentSha256": digest,
                            "type": "audio" if audio else "midi", "noteCount": note_count}}

def _scene_record(scene, index):
    quantization = getattr(scene, "launch_quantization", None)
    tempo_supported = hasattr(scene, "tempo_enabled") and hasattr(scene, "tempo")
    signature_supported = all(hasattr(scene, key) for key in (
        "time_signature_enabled", "time_signature_numerator", "time_signature_denominator"))
    return {"id": f"scene-{index}", "name": scene.name,
            "launchQuantization": _enum_record(quantization, CLIP_QUANTIZATION_NAMES)
            if quantization is not None else {"supported": False},
            "tempo": {"enabled": bool(scene.tempo_enabled),
                      "bpm": float(scene.tempo) if scene.tempo_enabled else None}
            if tempo_supported else {"supported": False},
            "timeSignature": {"enabled": bool(scene.time_signature_enabled),
                              "numerator": int(scene.time_signature_numerator) if scene.time_signature_enabled else None,
                              "denominator": int(scene.time_signature_denominator) if scene.time_signature_enabled else None}
            if signature_supported else {"supported": False}}

_scene_launch_song = None

_scene_launch_identities = {}

def _scene_launch_context(song, params, state_version):
    global _scene_launch_song
    key = params.get("sceneId")
    if not isinstance(key, str) or not re.fullmatch(r"scene-(0|[1-9][0-9]*)", key):
        raise ValueError("sceneId must be a canonical Session scene ID")
    index = int(key[6:])
    if index >= len(song.scenes):
        raise ValueError("unknown scene ID")
    if len(song.tracks) > 256:
        raise ValueError("scene launch supports at most 256 tracks")
    scene, tracks, identities = song.scenes[index], [], []
    for track_index, track in enumerate(song.tracks):
        if index >= len(track.clip_slots):
            raise ValueError("scene row is unavailable on a track")
        slot = track.clip_slots[index]
        clip = slot.clip if slot.has_clip else None
        row = _track_record(song, track, track_index)
        group = row["isGroup"]
        active = None if group else int(track.playing_slot_index)
        row.update(playingSlotIndex=active, firedSlotIndex=None if group else int(track.fired_slot_index),
                   arrangementOverride=bool(track.back_to_arranger) if hasattr(track, "back_to_arranger") else None,
                   monitoring=None if group else int(track.current_monitoring_state),
                   frozen=bool(getattr(track, "is_frozen", False)))
        active_clip = track.clip_slots[active].clip if active is not None and 0 <= active < len(track.clip_slots) and track.clip_slots[active].has_clip else None
        row["playingClip"] = {"id": f"track-{track_index}:clip-{active}", "name": active_clip.name,
                              "isRecording": bool(active_clip.is_recording)} if active_clip is not None else None
        stop = bool(slot.has_stop_button) if hasattr(slot, "has_stop_button") else None
        row["slot"] = {"id": f"track-{track_index}:clip-{index}", "hasClip": bool(slot.has_clip),
                       "hasStopButton": stop, "isTriggered": bool(slot.is_triggered) if hasattr(slot, "is_triggered") else None,
                       "willRecordOnStart": bool(slot.will_record_on_start) if hasattr(slot, "will_record_on_start") else None,
                       "action": "group-slot" if group else "launch-clip" if clip is not None else
                       "empty-stop" if stop is True else "empty-no-stop" if stop is False else "unknown-empty"}
        row["slot"]["clip"] = {"name": clip.name, "muted": bool(clip.muted) if hasattr(clip, "muted") else None,
                               "isRecording": bool(clip.is_recording) if hasattr(clip, "is_recording") else None,
                               "launchQuantization": int(clip.launch_quantization),
                               "launchMode": int(clip.launch_mode) if hasattr(clip, "launch_mode") else None,
                               "legato": bool(clip.legato)} if clip is not None else None
        tracks.append(row)
        identities.append((track, slot, clip, active_clip))
    if _scene_launch_song != song:
        _scene_launch_song = song
        _scene_launch_identities.clear()
    identity = (scene, tuple(identities))
    cached = _scene_launch_identities.get(index)
    if cached is None or cached[0] != identity:
        if index not in _scene_launch_identities and len(_scene_launch_identities) >= 64:
            del _scene_launch_identities[next(iter(_scene_launch_identities))]
        cached = (identity, str(uuid.uuid4()))
        _scene_launch_identities[index] = cached
    recording = _transport_recording_context(song, state_version)
    del recording["currentSongTime"]
    return {"stateVersion": state_version, "identityToken": cached[1], "setFingerprint": _set_fingerprint(song),
            "scene": _scene_record(scene, index), "tracks": tracks, "recording": recording,
            "song": {"tempo": float(song.tempo), "numerator": int(song.signature_numerator),
                     "denominator": int(song.signature_denominator), "launchQuantization": int(song.clip_trigger_quantization)}}

def _set_clip_slot_stop_button(song, params, state_version):
    if type(params.get("expectedStateVersion")) is not int or params["expectedStateVersion"] != state_version:
        raise ValueError("stop-button state version changed")
    value = params.get("hasStopButton")
    if type(value) is not bool:
        raise ValueError("hasStopButton must be boolean")
    track, index, slot = _clip_slot(song, params["trackId"], params["clipId"])
    if params.get("sceneId") != f"scene-{index}":
        raise ValueError("sceneId does not match the target slot")
    before = _scene_launch_context(song, params, state_version)
    if before != params.get("before"):
        raise ValueError("stop-button context changed; review a fresh plan")
    row = next(item for item in before["tracks"] if item["id"] == params["trackId"])
    if row["isGroup"] or row["slot"]["hasClip"]:
        raise ValueError("stop-button edits require an empty ordinary track slot")
    previous = row["slot"]["hasStopButton"]
    if type(previous) is not bool:
        raise ValueError("native stop button is unavailable")
    recording = before["recording"]
    if (row["frozen"] or row["slot"]["isTriggered"] is not False or row["firedSlotIndex"] >= 0 or
            recording["arrangement"]["record"] or recording["session"]["record"] or
            any((item["playingClip"] or {}).get("isRecording") or
                (item["slot"]["clip"] or {}).get("isRecording") for item in before["tracks"])):
        raise ValueError("resolve frozen tracks, recording and pending target launches before editing the stop button")
    if previous == value:
        raise ValueError("stop button already has the requested value")

    def owned(context):
        return context["identityToken"] == before["identityToken"] and not slot.has_clip

    with _undo_step(song):
        try:
            slot.has_stop_button = value
            after = _scene_launch_context(song, params, state_version + 1)
            if not owned(after):
                raise RuntimeError("stop-button ownership is unconfirmed")
            if bool(slot.has_stop_button) != value:
                raise RuntimeError("stop-button readback mismatch")
        except Exception as error:
            try:
                current = _scene_launch_context(song, params, state_version)
                confirmed = owned(current)
            except Exception:
                confirmed = False
            if not confirmed:
                raise RuntimeError(f"stop-button edit failed: {error}; rollback skipped because ownership is unconfirmed; inspect the slot") from error
            try:
                if bool(slot.has_stop_button) != previous:
                    slot.has_stop_button = previous
                restored = _scene_launch_context(song, params, state_version)
                if not owned(restored) or bool(slot.has_stop_button) != previous:
                    raise RuntimeError("original stop button was not restored")
            except Exception as rollback_error:
                raise RuntimeError(f"stop-button edit failed: {error}; rollback failed: {rollback_error}") from error
            raise
    return {"stateVersion": state_version + 1, "trackId": params["trackId"], "clipId": params["clipId"],
            "sceneId": params["sceneId"], "hasStopButton": bool(slot.has_stop_button), "verified": True,
            "sceneContext": after,
            "limitation": "Stop-button readback only. Does not launch, stop playback or prove armed-empty recording behavior; inspect the entire row before launching."}

_parameter_edit_song = None

_parameter_edit_identities = {}

def _parameter_edit_context(song, params, device):
    global _parameter_edit_song
    if _parameter_edit_song != song:
        _parameter_edit_song = song
        _parameter_edit_identities.clear()
    key = (params["trackId"], params["deviceId"])
    identity = (device, tuple(device.parameters))
    cached = _parameter_edit_identities.get(key)
    if cached is None or cached[0] != identity:
        if key not in _parameter_edit_identities and len(_parameter_edit_identities) >= 64:
            del _parameter_edit_identities[next(iter(_parameter_edit_identities))]
        cached = (identity, str(uuid.uuid4()))
        _parameter_edit_identities[key] = cached
    return {"identityToken": cached[1], "deviceClass": device.class_name}

def _parameter_automation_state(parameter):
    state = getattr(parameter, "automation_state", None)
    if state is None:
        return None
    value = int(state)
    return {"value": value, "name": ("none", "playing", "overridden")[value] if 0 <= value <= 2 else "unknown"}

def _parameter_record(parameter, index, include_native_choice_labels=False):
    record = {
        "id": f"parameter-{index}",
        "name": parameter.name,
        "originalName": parameter.original_name,
        "min": parameter.min,
        "max": parameter.max,
        "value": parameter.value,
        "displayValue": parameter.str_for_value(parameter.value),
        "enabled": parameter.is_enabled,
        "automationState": _parameter_automation_state(parameter),
        "quantized": parameter.is_quantized,
        "valueItems": list(parameter.value_items) if parameter.is_quantized else [],
    }
    low, high = parameter.min, parameter.max
    if (include_native_choice_labels and parameter.is_quantized and not record["valueItems"] and
            math.isfinite(low) and math.isfinite(high) and
            float(low).is_integer() and float(high).is_integer() and
            0 <= high - low <= 31):
        try:
            record["nativeChoiceLabels"] = [
                {"value": value, "displayValue": parameter.str_for_value(value)}
                for value in range(int(low), int(high) + 1)]
        except Exception:
            pass
    return record

def _midi_note_record(note):
    return {
        "noteId": int(note.note_id), "pitch": int(note.pitch), "start": float(note.start_time),
        "duration": float(note.duration), "velocity": int(note.velocity),
        "velocityDeviation": int(note.velocity_deviation), "releaseVelocity": int(note.release_velocity),
        "probability": float(note.probability), "mute": bool(note.mute),
    }

def _new_midi_note(spec):
    spec = {"velocityDeviation": 0, "releaseVelocity": 0, "probability": 1.0,
            "mute": False, **spec}
    if Live is None:
        return spec
    return Live.Clip.MidiNoteSpecification(
        pitch=int(spec["pitch"]), start_time=float(spec["start"]), duration=float(spec["duration"]),
        velocity=int(spec["velocity"]), velocity_deviation=int(spec["velocityDeviation"]),
        release_velocity=int(spec["releaseVelocity"]), probability=float(spec["probability"]),
        mute=bool(spec["mute"]),
    )

def _send_records(song, track):
    return [{
        "id": f"send-{i}", "returnTrackId": f"return-{i}", "name": song.return_tracks[i].name,
        "value": send.value, "min": send.min, "max": send.max,
    } for i, send in enumerate(track.mixer_device.sends)]

def _routing_option(option):
    name = str(getattr(option, "display_name", option))
    identifier = getattr(option, "identifier", None)
    return {
        "id": str(identifier) if isinstance(identifier, (str, int, float)) else name,
        "name": name,
    }

def _routing_id(option):
    return _routing_option(option)["id"]

def _current_routing_option(current, available):
    current_record = _routing_option(current)
    identifier_matches = [option for option in available if _routing_option(option)["id"] == current_record["id"]]
    if len(identifier_matches) == 1:
        return _routing_option(identifier_matches[0])
    aliases = {current_record["name"]}
    if current_record["name"].startswith("Ext: "):
        aliases.add(current_record["name"].removeprefix("Ext: "))
    if current_record["name"] == "Master":
        aliases.add("Main")
    if current_record["name"] == "":
        aliases.add("All Channels")
    label_matches = [option for option in available if _routing_option(option)["name"] in aliases]
    if len(label_matches) > 1:
        raise ValueError("ambiguous current routing label")
    return _routing_option(label_matches[0] if label_matches else current)

def _device_sidechain_routing(song, track_id, device_id, state_version):
    _, _, device = _device(song, track_id, device_id)
    supported = all(hasattr(device, attribute) for attribute in (
        "available_input_routing_types", "available_input_routing_channels", "input_routing_type", "input_routing_channel"))
    return {
        "stateVersion": state_version, "trackId": track_id, "deviceId": device_id,
        "device": _device_record(device, device_id),
        "sidechain": {
            "supported": supported,
            "type": _routing_option(device.input_routing_type) if supported else None,
            "channel": _routing_option(device.input_routing_channel) if supported else None,
            "availableTypes": [_routing_option(option) for option in device.available_input_routing_types] if supported else [],
            "availableChannels": [_routing_option(option) for option in device.available_input_routing_channels] if supported else [],
        },
    }

def _track_routing(song, track_id, state_version):
    _, track = _track(song, track_id)
    input_types = list(track.available_input_routing_types)
    input_channels = list(track.available_input_routing_channels)
    output_types = list(track.available_output_routing_types)
    output_channels = list(track.available_output_routing_channels)
    return {
        "stateVersion": state_version, "trackId": track_id,
        "input": {
            "type": _current_routing_option(getattr(track, "input_routing_type") if hasattr(track, "input_routing_type") else track.current_input_routing, input_types),
            "channel": _current_routing_option(getattr(track, "input_routing_channel") if hasattr(track, "input_routing_channel") else track.current_input_sub_routing, input_channels),
            "availableTypes": [_routing_option(option) for option in input_types],
            "availableChannels": [_routing_option(option) for option in input_channels],
        },
        "output": {
            "type": _current_routing_option(getattr(track, "output_routing_type") if hasattr(track, "output_routing_type") else track.current_output_routing, output_types),
            "channel": _current_routing_option(getattr(track, "output_routing_channel") if hasattr(track, "output_routing_channel") else track.current_output_sub_routing, output_channels),
            "availableTypes": [_routing_option(option) for option in output_types],
            "availableChannels": [_routing_option(option) for option in output_channels],
        },
        "monitoring": None if bool(getattr(track, "is_foldable", False)) else _enum_record(track.current_monitoring_state, ("in", "auto", "off")),
    }

def _track_midi_routing(song, track_id, state_version):
    _, track = _track(song, track_id)
    midi_map = getattr(track, "midi_map", None)
    supported = midi_map is not None and all(hasattr(midi_map, attribute) for attribute in ("in_note", "out_note", "in_scale", "out_scale"))
    return {
        "stateVersion": state_version, "trackId": track_id,
        "midiRouting": {
            "supported": supported,
            "inNote": int(midi_map.in_note) if supported else None,
            "outNote": int(midi_map.out_note) if supported else None,
            "inScale": bool(midi_map.in_scale) if supported else None,
            "outScale": bool(midi_map.out_scale) if supported else None,
        },
    }

def _track_freeze_state(song, track_id, state_version):
    _, track = _track(song, track_id)
    supported = hasattr(track, "is_frozen")
    return {
        "stateVersion": state_version, "trackId": track_id,
        "freeze": {"supported": supported, "frozen": bool(track.is_frozen) if supported else None},
    }

def _value_record(parameter):
    return {"value": parameter.value, "min": parameter.min, "max": parameter.max}

def _pan_record(mixer):
    try:
        from .panning import mode_record
    except ImportError:
        from panning import mode_record
    return {**_value_record(mixer.panning), "panningMode": mode_record(mixer)}

def _require_stereo_pan(mixer):
    try:
        from .panning import require_stereo
    except ImportError:
        from panning import require_stereo
    require_stereo(mixer)

def _write_stereo_pan(mixer, value, write=None, pan_owner=None):
    if write is not None and mixer.panning.value == value:
        return
    if pan_owner is not None:
        song, owner_id, owner = pan_owner
        if _device_owner(song, owner_id)[1] != owner or owner.mixer_device != mixer:
            raise ValueError('pan write refused: native owner or mixer changed')
    _require_stereo_pan(mixer)
    if write is None:
        mixer.panning.value = value
    else:
        if pan_owner is None:
            raise ValueError('pan rollback requires native ownership binding')
        write(mixer.panning, "value", value, (*pan_owner, mixer, mixer.panning))

def _restore_mixer_journal_entry(entry):
    target, attribute, previous = entry[:3]
    if len(entry) == 4:
        song, owner_id, owner, mixer, parameter = entry[3]
        _, current_owner = _device_owner(song, owner_id)
        if current_owner != owner or owner.mixer_device != mixer or mixer.panning != parameter or target != parameter:
            raise ValueError('pan restoration skipped: native owner, mixer or parameter changed')
        _write_stereo_pan(mixer, previous)
    else:
        setattr(target, attribute, previous)

def _return_routing(song, return_id, state_version):
    if not isinstance(return_id, str) or not return_id.startswith('return-'):
        raise ValueError('canonical Return Track ID required')
    _, track = _device_owner(song, return_id)
    supported = all(hasattr(track, name) for name in ('output_routing_type', 'output_routing_channel',
                    'available_output_routing_types', 'available_output_routing_channels'))
    legacy = not supported and all(hasattr(track, name) for name in ('current_output_routing', 'current_output_sub_routing',
                                  'available_output_routing_types', 'available_output_routing_channels'))
    supported = supported or legacy
    types = list(track.available_output_routing_types) if supported else []
    channels = list(track.available_output_routing_channels) if supported else []
    if len(types) > 512 or len(channels) > 512:
        raise ValueError('Return routing supports at most 512 choices per field')
    return {'stateVersion': state_version, 'returnTrackId': return_id, 'name': str(track.name),
            'output': {'supported': supported,
                       'type': _current_routing_option(getattr(track, "output_routing_type") if hasattr(track, "output_routing_type") else track.current_output_routing, types) if legacy else
                               _routing_option(track.output_routing_type) if supported else None,
                       'channel': _current_routing_option(getattr(track, "output_routing_channel") if hasattr(track, "output_routing_channel") else track.current_output_sub_routing, channels) if legacy else
                                  _routing_option(track.output_routing_channel) if supported else None,
                       'availableTypes': [_routing_option(option) for option in types],
                       'availableChannels': [_routing_option(option) for option in channels]}}

def _master_output_routing(master):
    attribute = 'output_routing_channel' if hasattr(master,'output_routing_channel') else 'current_output_sub_routing'
    supported = hasattr(master,attribute) and hasattr(master,'available_output_routing_channels')
    choices = tuple(master.available_output_routing_channels) if supported else ()
    return {'supported':supported,'channel':_routing_option(getattr(master,attribute)) if supported else None,
            'availableChannels':[_routing_option(option) for option in choices]}

def _track_state_snapshot(song, track_id, state_version):
    track_index, track = _track(song, track_id)
    routing = _track_routing(song, track_id, state_version)
    return {
        "stateVersion": state_version, "trackId": track_id,
        "track": {**_track_record(song, track, track_index), "type": _track_type(track)},
        "mixer": {"volume": _value_record(track.mixer_device.volume), "pan": _pan_record(track.mixer_device),
                  "mute": bool(track.mute), "solo": bool(track.solo), "sends": _send_records(song, track)},
        "routing": {"input": routing["input"], "output": routing["output"], "monitoring": routing["monitoring"]},
        "devices": [_snapshot_device(device, f"{track_id}:device-{index}")
                    for index, device in enumerate(track.devices)],
    }

def _persisted_track_state(record, format_name=None):
    chain_format = format_name.replace("cavi-track-state", "cavi-device-chain") if format_name else None
    device_chain = _persisted_device_chain(record, chain_format)
    if format_name is None:
        format_name = device_chain["format"].replace("cavi-device-chain", "cavi-track-state")
    return {
        "format": format_name,
        "track": {"name": record["track"]["name"], "type": record["track"]["type"], "isGroup": record["track"]["isGroup"]},
        "mixer": {"volume": record["mixer"]["volume"]["value"], "pan": record["mixer"]["pan"]["value"],
                  "mute": record["mixer"]["mute"], "solo": record["mixer"]["solo"],
                  "sends": [{"id": item["id"], "name": item["name"], "value": item["value"]} for item in record["mixer"]["sends"]]},
        "routing": {"inputTypeId": record["routing"]["input"]["type"]["id"],
                    "inputChannelId": record["routing"]["input"]["channel"]["id"],
                    "outputTypeId": record["routing"]["output"]["type"]["id"],
                    "outputChannelId": record["routing"]["output"]["channel"]["id"],
                    "monitoring": record["routing"]["monitoring"]["value"] if record["routing"]["monitoring"] else None},
        "devices": device_chain["devices"],
    }

def _device_chain_snapshot(song, owner_id, state_version):
    owner_id, owner = _device_owner(song, owner_id)
    return {
        "stateVersion": state_version, "trackId": owner_id,
        **({"ownerMixer": {"volume": _value_record(owner.mixer_device.volume),
                            "pan": _pan_record(owner.mixer_device),
                            "mute": bool(owner.mute), "solo": bool(owner.solo)}}
           if owner_id.startswith("return-") else {}),
        **({"ownerMixer": {"volume": _value_record(owner.mixer_device.volume),
                            "pan": _pan_record(owner.mixer_device),
                            "cueVolume": _value_record(owner.mixer_device.cue_volume),
                            "crossfader": _value_record(owner.mixer_device.crossfader),
                            "outputRouting": _set_mixer(song, state_version)["master"]["outputRouting"]}}
           if owner_id == "master" else {}),
        "devices": [_snapshot_device(device, f"{owner_id}:device-{index}")
                    for index, device in enumerate(owner.devices)],
    }

def _snapshot_device(device, device_id):
    record = {**_device_record(device, device_id),
              "parameters": [_parameter_record(parameter, index)
                             for index, parameter in enumerate(device.parameters)]}
    if device.can_have_drum_pads:
        record["drumPads"] = [{"note": int(pad.note), "mute": bool(pad.mute), "solo": bool(pad.solo)}
                              for pad in device.drum_pads if pad.chains]
    if device.can_have_chains:
        for key, chains in (("chains", device.chains), ("returnChains", getattr(device, "return_chains", ()))):
            prefix = "chain" if key == "chains" else "return-chain"
            record[key] = [{"name": chain.name,
                            "mixer": _chain_mixer(chain, audio=key == "returnChains" or device.class_name != "MidiEffectGroupDevice"),
                            "noteRouting": {"inputNote": getattr(chain, "in_note", None) if key == "chains" and device.can_have_drum_pads else None,
                                            "outputNote": getattr(chain, "out_note", None) if key == "chains" and device.can_have_drum_pads else None},
                            "devices": [_snapshot_device(child, f"{device_id}/{prefix}-{chain_index}/device-{child_index}")
                                        for child_index, child in enumerate(chain.devices)]}
                           for chain_index, chain in enumerate(chains)]
    return record

def _persisted_device_chain(record, format_name=None):
    def has_drum_pads(device):
        return bool(device.get("drumPads")) or any(has_drum_pads(child) for key in ("chains", "returnChains")
                                                    for chain in device.get(key, ()) for child in chain["devices"])
    def has_chain_controls(device):
        for key in ("chains", "returnChains"):
            for chain in device.get(key, ()):
                mixer, routing = chain.get("mixer", {}), chain.get("noteRouting", {})
                if (mixer.get("volume") is not None or mixer.get("pan") is not None or mixer.get("sends") or
                        mixer.get("mute") is not None or mixer.get("solo") is not None or
                        routing.get("inputNote") is not None or routing.get("outputNote") is not None or
                        any(has_chain_controls(child) for child in chain["devices"])):
                    return True
        return False
    if format_name is None:
        format_name = ("cavi-device-chain-v6" if record["trackId"] == "master"
                       else "cavi-device-chain-v5" if "ownerMixer" in record
                       else "cavi-device-chain-v4" if any(has_drum_pads(device) for device in record["devices"])
                       else "cavi-device-chain-v3" if any(has_chain_controls(device) for device in record["devices"])
                       else "cavi-device-chain-v2" if any("chains" in device for device in record["devices"])
                       else "cavi-device-chain-v1")
    def persisted_device(device):
        result = {"name": device["name"], "className": device["className"], "type": device["type"],
                  "parameters": [{"originalName": parameter["originalName"], "min": parameter["min"],
                                  "max": parameter["max"], "quantized": parameter["quantized"],
                                  "valueItems": parameter["valueItems"], "value": parameter["value"]}
                                 for parameter in device["parameters"]]}
        if format_name != "cavi-device-chain-v1":
            for key in ("chains", "returnChains"):
                if key in device:
                    chains = []
                    for chain in device[key]:
                        saved = {"name": chain["name"], "devices": [persisted_device(child) for child in chain["devices"]]}
                        if format_name in ("cavi-device-chain-v3", "cavi-device-chain-v4", "cavi-device-chain-v5", "cavi-device-chain-v6"):
                            mixer = chain["mixer"]
                            saved["mixer"] = {"volume": mixer["volume"]["value"] if mixer["volume"] else None,
                                              "pan": mixer["pan"]["value"] if mixer["pan"] else None,
                                              "sends": [send["value"] for send in mixer["sends"]],
                                              "mute": mixer["mute"], "solo": mixer["solo"]}
                            saved["noteRouting"] = dict(chain["noteRouting"])
                        chains.append(saved)
                    result[key] = chains
        if format_name in ("cavi-device-chain-v4", "cavi-device-chain-v5", "cavi-device-chain-v6") and "drumPads" in device:
            result["drumPads"] = [dict(pad) for pad in device["drumPads"]]
        return result
    return {
        "format": format_name,
        **({"ownerMixer": {"volume": record["ownerMixer"]["volume"]["value"],
                           "pan": record["ownerMixer"]["pan"]["value"],
                           "mute": record["ownerMixer"]["mute"], "solo": record["ownerMixer"]["solo"]}}
           if format_name == "cavi-device-chain-v5" else {}),
        **({"ownerMixer": {"volume": record["ownerMixer"]["volume"]["value"],
                           "pan": record["ownerMixer"]["pan"]["value"],
                           "cueVolume": record["ownerMixer"]["cueVolume"]["value"],
                           "crossfader": record["ownerMixer"]["crossfader"]["value"],
                           "outputChannelId": record["ownerMixer"]["outputRouting"]["channel"]["id"]
                           if record["ownerMixer"]["outputRouting"]["supported"] else None}}
           if format_name == "cavi-device-chain-v6" else {}),
        "devices": [persisted_device(device) for device in record["devices"]],
    }

def _validate_snapshot_chain_controls(saved, native):
    saved_mixer, native_mixer = saved.get("mixer"), native.get("mixer")
    saved_routing, native_routing = saved.get("noteRouting"), native.get("noteRouting")
    if not isinstance(saved_mixer, dict) or not isinstance(saved_routing, dict) or native_mixer is None or native_routing is None:
        raise ValueError("device chain control layout mismatch")
    for key in ("volume", "pan"):
        value, bounds = saved_mixer.get(key), native_mixer[key]
        if bounds is None:
            if value is not None:
                raise ValueError("device chain control layout mismatch")
        elif (type(value) not in (int, float) or not math.isfinite(value) or
              not bounds["min"] <= value <= bounds["max"] or
              (value != bounds["value"] and not bounds["enabled"])):
            raise ValueError("device chain control outside native range")
    sends = saved_mixer.get("sends")
    if not isinstance(sends, list) or len(sends) != len(native_mixer["sends"]):
        raise ValueError("device chain send layout mismatch")
    for value, bounds in zip(sends, native_mixer["sends"]):
        if (type(value) not in (int, float) or not math.isfinite(value) or
                not bounds["min"] <= value <= bounds["max"] or
                (value != bounds["value"] and not bounds["enabled"])):
            raise ValueError("device chain send outside native range")
    for key in ("solo", "mute"):
        value, observed = saved_mixer.get(key), native_mixer[key]
        if (observed is None and value is not None) or (observed is not None and type(value) is not bool):
            raise ValueError("device chain control layout mismatch")
    for key in ("inputNote", "outputNote"):
        value, observed = saved_routing.get(key), native_routing[key]
        if (observed is None and value is not None) or (observed is not None and (type(value) is not int or not 0 <= value <= 127)):
            raise ValueError("device chain note routing outside native range")

def _apply_snapshot_chain_controls(chain, saved, write):
    mixer = saved["mixer"]
    for key, attribute in (("volume", "volume"), ("pan", "panning")):
        if mixer[key] is not None:
            write(getattr(chain.mixer_device, attribute), "value", mixer[key])
    for send, value in zip(getattr(getattr(chain, "mixer_device", None), "sends", ()), mixer["sends"]):
        write(send, "value", value)
    for key in ("solo", "mute"):
        if mixer[key] is not None:
            write(chain, key, mixer[key])
    for key, attribute in (("inputNote", "in_note"), ("outputNote", "out_note")):
        if saved["noteRouting"][key] is not None:
            write(chain, attribute, saved["noteRouting"][key])

def _validate_snapshot_drum_pads(saved, native):
    expected, observed = saved.get("drumPads"), native.get("drumPads")
    if observed is None:
        if expected is not None:
            raise ValueError("drum pad topology mismatch")
        return
    if not isinstance(expected, list) or len(expected) != len(observed):
        raise ValueError("drum pad topology mismatch")
    for target, current in zip(expected, observed):
        if (type(target.get("note")) is not int or target["note"] != current["note"] or
                type(target.get("mute")) is not bool or type(target.get("solo")) is not bool or
                (target["mute"] and target["solo"])):
            raise ValueError("drum pad state or topology is invalid")

def _apply_snapshot_drum_pads(device, saved, restore):
    if "drumPads" not in saved:
        return
    pads = [pad for pad in device.drum_pads if pad.chains]
    restore.extend((pad, bool(pad.solo), bool(pad.mute)) for pad in pads)
    for pad, target in zip(pads, saved["drumPads"]):
        pad.solo = target["solo"]
    for pad, target in zip(pads, saved["drumPads"]):
        pad.mute = target["mute"]

def _restore_snapshot_drum_pads(restore):
    errors = []
    for attribute, index in (("solo", 1), ("mute", 2)):
        for record in restore:
            try:
                setattr(record[0], attribute, record[index])
            except Exception as error:
                errors.append(error)
    return errors

class _GroupRecallContext:
    def __init__(self):
        self.journals = []

def _rollback_track_state_journal(journal):
    track, writes, pad_restore, route_previous = journal
    errors = []
    for entry in reversed(writes):
        try:
            _restore_mixer_journal_entry(entry)
        except Exception as error:
            errors.append(error)
    errors.extend(_restore_snapshot_drum_pads(pad_restore))
    for attribute in ("current_input_routing", "current_output_routing",
                      "current_input_sub_routing", "current_output_sub_routing"):
        if attribute in route_previous:
            try:
                setattr(track, attribute, route_previous[attribute])
            except Exception as error:
                errors.append(error)
    return errors

def _device_type(device):
    if Live is None:
        return "unknown"
    enum = Live.Device.DeviceType
    return {enum.audio_effect: "audio_effect", enum.instrument: "instrument",
            enum.midi_effect: "midi_effect"}.get(device.type, "unknown")

def _device_record(device, device_id):
    sample = getattr(device, "sample", None)
    return {
        "id": device_id, "name": device.name,
        "className": device.class_name, "classDisplayName": device.class_display_name,
        "type": _device_type(device), "active": bool(device.is_active),
        "canHaveChains": bool(device.can_have_chains),
        "canHaveDrumPads": bool(device.can_have_drum_pads),
        "sampleSource": {"path": sample.file_path} if sample is not None else None,
        "multiSampleMode": bool(device.multi_sample_mode) if hasattr(device, "multi_sample_mode") else None,
    }

def _browser_item_record(item):
    return {
        "name": item.name, "uri": getattr(item, "uri", None),
        "loadable": bool(item.is_loadable), "folder": bool(item.is_folder),
    }

class _BrowserRootCollection:
    def __init__(self, name, items):
        self.name = name
        self.uri = None
        self.is_loadable = False
        self.is_folder = True
        self.children = items

BROWSER_ROOTS = (
    "audio_effects", "clips", "current_project", "drums", "instruments",
    "legacy_libraries", "max_for_live", "midi_effects", "packs", "plugins", "samples", "sounds",
    "splice", "user_folders", "user_library",
)

def _browser_item(application, root, path):
    if root not in BROWSER_ROOTS and root != "hotswap_target":
        raise ValueError("unknown Live browser root")
    item = getattr(application.browser, root)
    if root in ("user_folders", "legacy_libraries") and not hasattr(item, "children"):
        item = _BrowserRootCollection(
            "User Folders" if root == "user_folders" else "Legacy Libraries", item)
    for name in path:
        matches = [child for child in item.children if child.name == name]
        if len(matches) != 1:
            raise ValueError("Live browser path is missing or ambiguous")
        item = matches[0]
    return item

def _search_browser_items(application, root, path, query, max_depth, limit):
    item = _browser_item(application, root, path)
    needle = query.casefold()
    results = []

    def visit(parent, parent_path, depth):
        if depth >= max_depth or len(results) >= limit:
            return
        for child in parent.children:
            child_path = parent_path + [child.name]
            if needle in child.name.casefold():
                results.append({**_browser_item_record(child), "path": child_path})
                if len(results) >= limit:
                    return
            if child.is_folder:
                visit(child, child_path, depth + 1)
                if len(results) >= limit:
                    return

    visit(item, list(path), 0)
    return results

def _chain_mixer(chain, audio=True):
    mixer = getattr(chain, "mixer_device", None) if audio else None
    def parameter_state(name):
        parameter = getattr(mixer, name, None)
        return None if parameter is None else {
            "value": float(parameter.value), "min": float(parameter.min),
            "max": float(parameter.max), "enabled": bool(parameter.is_enabled),
        }
    return {"volume": parameter_state("volume"), "pan": parameter_state("panning"),
            "sends": [{"index": index, "value": float(send.value), "min": float(send.min),
                       "max": float(send.max), "enabled": bool(send.is_enabled)}
                      for index, send in enumerate(getattr(mixer, "sends", ()))],
            "mute": bool(chain.mute) if hasattr(chain, "mute") else None,
            "solo": bool(chain.solo) if hasattr(chain, "solo") else None}

def _device_tree(device, device_id):
    record = _device_record(device, device_id)
    if device.can_have_chains and all(hasattr(device, field) for field in (
        "has_macro_mappings", "visible_macro_count", "variation_count", "selected_variation_index"
    )):
        record["rackMacros"] = {
            "hasMappings": bool(device.has_macro_mappings),
            "visibleCount": int(device.visible_macro_count),
            "variationCount": int(device.variation_count),
            "selectedVariationIndex": int(device.selected_variation_index),
        }
        count = int(device.visible_macro_count)
        parameters = device.parameters
        if len(parameters) > count and all(
            parameters[index + 1].original_name == f"Macro {index + 1}"
            for index in range(count)
        ):
            record["rackMacros"]["controls"] = [
                {"macroIndex": index, "name": str(parameters[index + 1].name)}
                for index in range(count)
            ]
        if hasattr(device, "macro_mappings"):
            record["rackMacros"]["mappings"] = [{
                "macroIndex": int(mapping.index), "targetPath": str(mapping.path),
                "parameterName": str(mapping.parameter.name),
                "parameterOriginalName": str(mapping.parameter.original_name),
                "parameterMin": float(mapping.parameter.min),
                "parameterMax": float(mapping.parameter.max),
                "parameterQuantized": bool(mapping.parameter.is_quantized),
                "min": float(mapping.mapping_min), "max": float(mapping.mapping_max),
                "minDisplay": str(mapping.mapping_min_string),
                "maxDisplay": str(mapping.mapping_max_string),
            } for mapping in device.macro_mappings]
    chains = []
    chain_ids = []
    if device.can_have_chains:
        for chain_index, chain in enumerate(device.chains):
            chain_id = f"{device_id}/chain-{chain_index}"
            chain_ids.append((chain, chain_id))
            chains.append({
                "id": chain_id, "name": chain.name,
                "apiSupport": {"deleteDevice": callable(getattr(chain, "delete_device", None))},
                "mixer": _chain_mixer(chain, audio=record["className"] != "MidiEffectGroupDevice"),
                "noteRouting": {"inputNote": getattr(chain, "in_note", None),
                                "outputNote": getattr(chain, "out_note", None)},
                "devices": [_device_tree(child, f"{chain_id}/device-{child_index}")
                            for child_index, child in enumerate(chain.devices)],
            })
    record["chains"] = chains
    record["returnChains"] = [{
        "id": f"{device_id}/return-chain-{index}", "name": chain.name,
        "apiSupport": {"deleteDevice": callable(getattr(chain, "delete_device", None))},
        "mixer": _chain_mixer(chain),
        "devices": [_device_tree(child, f"{device_id}/return-chain-{index}/device-{child_index}")
                    for child_index, child in enumerate(chain.devices)],
    } for index, chain in enumerate(getattr(device, "return_chains", ())) ] if device.can_have_chains else []
    record["drumPads"] = []
    if device.can_have_drum_pads:
        record["drumPads"] = [{
            "note": int(pad.note), "name": pad.name, "mute": bool(pad.mute), "solo": bool(pad.solo),
            "chainIds": [chain_id for chain in pad.chains for candidate, chain_id in chain_ids if chain == candidate],
        } for pad in device.drum_pads if pad.chains]
    return record

def _drum_random(seed):
    state = seed & 0xffffffff
    while True:
        state = (state + 0x6D2B79F5) & 0xffffffff
        value = ((state ^ (state >> 15)) * (1 | state)) & 0xffffffff
        value = ((value + (((value ^ (value >> 7)) * (61 | value)) & 0xffffffff)) ^ value) & 0xffffffff
        yield ((value ^ (value >> 14)) & 0xffffffff) / 4294967296.0

def _validate_drum_variation_payload(clip, params):
    variation = params.get("variation")
    if not isinstance(variation, dict) or params.get("changes") != variation.get("changes") or \
            params.get("newNotes", []) != variation.get("newNotes"):
        raise ValueError("drum variation payload does not match its signed plan")
    note_range = variation.get("range", {})
    start_beat, end_beat = note_range.get("startBeat"), note_range.get("endBeat")
    if not all(isinstance(value, (int, float)) and math.isfinite(value) for value in (start_beat, end_beat)) or \
            start_beat < 0 or end_beat <= start_beat or end_beat > float(clip.length):
        raise ValueError("drum variation range is invalid")
    lane_notes = variation.get("laneNotes")
    threshold = variation.get("preserveAccentsAbove")
    if not isinstance(lane_notes, list) or not lane_notes or any(type(pitch) is not int or pitch < 0 or pitch > 127 for pitch in lane_notes) or \
            len(lane_notes) != len(set(lane_notes)) or type(threshold) is not int or threshold < 1 or threshold > 127:
        raise ValueError("drum variation lanes or accent threshold are invalid")
    grid_steps = {"straight16": 4, "eighthTriplet": 3, "sixteenthTriplet": 6}
    grid = variation.get("grid")
    start_bar, bars, seed = variation.get("startBar"), variation.get("bars"), variation.get("seed")
    timing_amount, velocity_amount = variation.get("timingAmount"), variation.get("velocityAmount")
    if grid not in grid_steps or type(start_bar) is not int or start_bar < 0 or start_bar > 4095 or \
            type(bars) is not int or bars < 1 or bars > 16 or \
            type(seed) is not int or seed < 0 or seed > 0xffffffff or \
            not isinstance(timing_amount, (int, float)) or not math.isfinite(timing_amount) or timing_amount < 0 or timing_amount > .49 or \
            type(velocity_amount) is not int or velocity_amount < 0 or velocity_amount > 32:
        raise ValueError("drum variation deterministic options are invalid")
    signature = params["clipTiming"]["timeSignature"]
    bar_length = signature["numerator"] * 4 / signature["denominator"]
    step_beats = 1 / grid_steps[grid]
    if not float(bar_length * grid_steps[grid]).is_integer():
        raise ValueError("drum variation grid must be bar-aligned for the current time signature")
    if start_beat != start_bar * bar_length or end_beat != start_beat + bars * bar_length or \
            variation.get("stepBeats") != step_beats:
        raise ValueError("drum variation range or grid does not match its deterministic options")
    before_notes = params["before"]["notes"]
    before_by_id = {note["noteId"]: note for note in before_notes}
    changed_before = variation.get("changedBefore")
    preserved = variation.get("preservedNotes")
    if not isinstance(changed_before, list) or not isinstance(preserved, list) or \
            sorted(changed_before + preserved, key=lambda note: note["noteId"]) != sorted(before_notes, key=lambda note: note["noteId"]):
        raise ValueError("drum variation note partition does not match the observed clip")
    changed_ids = set()
    final_notes = [dict(note) for note in before_notes]
    final_by_id = {note["noteId"]: note for note in final_notes}
    allowed = {"noteId", "start", "velocity"}
    random_values = _drum_random(seed)
    expected_changes = []
    expected_changed_before = []
    for note in before_notes:
        if note["pitch"] in lane_notes and ((note["start"] < start_beat < note["start"] + note["duration"]) or
                                             (note["start"] < end_beat < note["start"] + note["duration"])):
            raise ValueError("target-lane note crosses the variation boundary")
    expected_preserved = [note for note in before_notes if note["pitch"] not in lane_notes or
                          not (start_beat <= note["start"] < end_beat)]
    selected = [note for note in before_notes if note["pitch"] in lane_notes and
                start_beat <= note["start"] < end_beat]
    for note in selected:
        if note["start"] + note["duration"] > end_beat:
            raise ValueError("target-lane note crosses the variation boundary")
        expected = {"noteId": note["noteId"]}
        if timing_amount > 0:
            magnitude = (next(random_values) * 2 - 1) * step_beats * timing_amount
            moved = note["start"] + magnitude
            if moved < start_beat:
                moved = note["start"] + abs(magnitude)
            if moved + note["duration"] > end_beat:
                moved = note["start"] - abs(magnitude)
            moved = max(start_beat, min(end_beat - note["duration"], moved))
            if moved != note["start"]:
                expected["start"] = moved
        if velocity_amount > 0 and note["velocity"] < threshold:
            delta = math.floor((next(random_values) * 2 - 1) * velocity_amount + .5)
            velocity = max(1, min(127, note["velocity"] + delta))
            if velocity != note["velocity"]:
                expected["velocity"] = velocity
        if len(expected) > 1:
            expected_changes.append(expected)
            expected_changed_before.append(note)
        else:
            expected_preserved.append(note)
    if params["changes"] != expected_changes or changed_before != expected_changed_before or \
            sorted(preserved, key=lambda note: note["noteId"]) != sorted(expected_preserved, key=lambda note: note["noteId"]):
        raise ValueError("drum variation changes do not match its deterministic plan")
    for change in params["changes"]:
        if set(change) - allowed:
            raise ValueError("drum variation contains unsupported change fields")
        note_id = change.get("noteId")
        before = before_by_id.get(note_id)
        if before is None or before not in changed_before or before["pitch"] not in lane_notes or note_id in changed_ids:
            raise ValueError("drum variation change target is invalid")
        changed_ids.add(note_id)
        if "velocity" in change and before["velocity"] >= threshold:
            raise ValueError("drum variation cannot alter a protected accent")
        if "velocity" in change and (type(change["velocity"]) is not int or change["velocity"] < 1 or change["velocity"] > 127):
            raise ValueError("drum variation velocity is outside its supported range")
        start = change.get("start", before["start"])
        if not isinstance(start, (int, float)) or not math.isfinite(start) or start < start_beat or start + before["duration"] > end_beat:
            raise ValueError("drum variation start is outside its selected range")
        final_by_id[note_id].update(change)
    if changed_ids != {note["noteId"] for note in changed_before}:
        raise ValueError("drum variation changed-note partition is incomplete")
    final_bar_start = end_beat - signature["numerator"] * 4 / signature["denominator"]
    fill = variation.get("fill")
    expected_new_notes = []
    if fill is not None:
        fill_grid = fill.get("grid") if isinstance(fill, dict) else None
        fill_steps = grid_steps.get(fill_grid)
        active_steps = fill.get("activeSteps") if isinstance(fill, dict) else None
        fill_note, fill_velocity, gate = fill.get("note"), fill.get("velocity"), fill.get("gate")
        steps_per_bar = bar_length * fill_steps if fill_steps else None
        if fill_steps is None or not float(steps_per_bar).is_integer() or type(fill_note) is not int or not 0 <= fill_note <= 127 or \
                type(fill_velocity) is not int or not 1 <= fill_velocity <= 127 or \
                not isinstance(gate, (int, float)) or not math.isfinite(gate) or not 0 < gate <= 1 or \
                not isinstance(active_steps, list) or not active_steps or len(active_steps) != len(set(active_steps)) or \
                any(type(step) is not int or step < 1 or step > steps_per_bar for step in active_steps):
            raise ValueError("drum variation fill options are invalid")
        fill_step_beats = 1 / fill_steps
        expected_new_notes = [{"pitch": fill_note, "start": final_bar_start + (step - 1) * fill_step_beats,
                               "duration": fill_step_beats * gate, "velocity": fill_velocity,
                               "velocityDeviation": 0, "releaseVelocity": 0, "probability": 1, "mute": False}
                              for step in sorted(active_steps)]
    if params.get("newNotes", []) != expected_new_notes:
        raise ValueError("drum variation fill notes do not match its deterministic plan")
    if not params["changes"] and not expected_new_notes:
        raise ValueError("drum variation would not change any notes")
    for note in params.get("newNotes", []):
        required = {"pitch", "start", "duration", "velocity", "velocityDeviation",
                    "releaseVelocity", "probability", "mute"}
        if set(note) != required or not isinstance(fill, dict) or note["pitch"] != fill.get("note"):
            raise ValueError("drum variation fill contains unsupported fields")
        if not all(isinstance(note[field], (int, float)) and math.isfinite(note[field])
                   for field in ("start", "duration")) or note["duration"] <= 0 or \
                note["start"] < final_bar_start or note["start"] + note["duration"] > end_beat:
            raise ValueError("drum variation fill is outside the final selected bar")
        final_notes.append(dict(note))
    for left_index, left in enumerate(final_notes):
        for right_index in range(left_index + 1, len(final_notes)):
            right = final_notes[right_index]
            involves_change = left.get("noteId") in changed_ids or right.get("noteId") in changed_ids or \
                "noteId" not in left or "noteId" not in right
            if involves_change and left["pitch"] == right["pitch"] and \
                    left["start"] < right["start"] + right["duration"] and \
                    right["start"] < left["start"] + left["duration"]:
                raise ValueError("drum variation would create a same-lane note collision")

def _basic_midi_note_records(clip):
    return [{"pitch": int(note[0]), "start": float(note[1]), "duration": float(note[2]),
             "velocity": int(note[3]), "mute": bool(note[4])}
            for note in clip.get_notes(0.0, 0, float(clip.length), 128)]

_DECLARED_MIDI_TRANSFORMS = {
    "apply_midi_humanization": ("start", "velocity"),
    "apply_midi_velocity_curve": ("velocity",),
    "apply_midi_gate_pattern": ("duration",),
    "apply_midi_probability_pattern": ("probability",),
    "apply_midi_strum_pattern": ("start", "duration"),
    "apply_midi_chord_inversion": ("pitch",),
    "apply_midi_drop_voicing": ("pitch",),
    "apply_midi_chord_voice_leading": ("pitch",),
    "apply_midi_chord_arpeggiation": ("start", "duration"),
    "apply_midi_transposition": ("pitch",),
    "apply_midi_diatonic_transposition": ("pitch",),
    "apply_midi_scale_chord_remapping": ("pitch",),
}

_MIDI_NOTE_FIELDS = ("pitch", "start", "duration", "velocity", "velocityDeviation",
                     "releaseVelocity", "probability", "mute")

def _declared_midi_note_edits(current, changes, editable, removed=()):
    by_id = {note["noteId"]: note for note in current}
    final = {note["noteId"]: dict(note) for note in current}
    for change in changes:
        note_id = change.get("noteId") if isinstance(change, dict) else None
        if note_id not in by_id or change.get("previous") != by_id[note_id]:
            raise ValueError("MIDI transform target changed since observation")
        edited = [field for field in _MIDI_NOTE_FIELDS if field in change]
        if any(field not in editable for field in edited):
            raise ValueError("MIDI transform change edits an unsupported note field")
        final[note_id].update({field: change[field] for field in edited})
    for note_id in removed:
        if note_id not in final:
            raise ValueError("one or more note IDs no longer exist")
        del final[note_id]
    return final

def _midi_readback_matches(readback, expected_existing, added_note_ids, new_notes):
    observed = {note["noteId"]: note for note in readback}
    expected = dict(expected_existing)
    if len(observed) != len(readback) or len(added_note_ids) != len(new_notes) or \
            len(set(added_note_ids)) != len(added_note_ids) or any(note_id in expected for note_id in added_note_ids):
        return False
    expected.update((note_id, {"velocityDeviation": 0, "releaseVelocity": 0, "probability": 1, "mute": False, **note})
                    for note_id, note in zip(added_note_ids, new_notes))
    return set(observed) == set(expected) and all(
        all(observed[note_id][field] == wanted[field]
            for field in ("pitch", "velocity", "velocityDeviation", "releaseVelocity", "mute")) and
        all(abs(observed[note_id][field] - wanted[field]) <= 2e-7 for field in ("start", "duration", "probability"))
        for note_id, wanted in expected.items())

def _validate_functional_progression_payload(song, params, state_version):
    if params.get("expectedStateVersion") != state_version or \
            params.get("musicalContext") != _song_musical_context(song, state_version):
        raise ValueError("functional progression context changed since observation")
    progression = params.get("progression")
    if not isinstance(progression, dict) or params.get("notes") != progression.get("notes") or \
            params.get("lengthBeats") != progression.get("lengthBeats"):
        raise ValueError("functional progression payload does not match its signed plan")
    degrees = [chord.get("degree") for chord in progression.get("chords", [])]
    recipes = progression.get("chordRecipes")
    functions = progression.get("harmonicFunctions")
    bass_degrees = progression.get("bassDegrees")
    chords = progression.get("chords")
    scale_voices = {"triad": 3, "seventh": 4, "ninth": 5}
    chromatic = {
        "dominant7": [0, 4, 7, 10], "dominant9": [0, 4, 7, 10, 14],
        "dominant7_b9": [0, 4, 7, 10, 13], "dominant7_sharp9": [0, 4, 7, 10, 15],
        "dominant7_sharp11": [0, 4, 7, 10, 18], "dominant7_b13": [0, 4, 7, 10, 20],
        "dominant13": [0, 4, 7, 10, 14, 21],
    }
    if not isinstance(chords, list) or not chords or len(chords) > 64 or \
            not isinstance(recipes, list) or len(recipes) != len(chords) or \
            not isinstance(functions, list) or len(functions) != len(chords) or \
            not isinstance(bass_degrees, list) or len(bass_degrees) != len(chords) or \
            any(recipe not in scale_voices and recipe not in chromatic for recipe in recipes) or \
            any(function not in ("diatonic", "secondary_dominant", "borrowed_parallel_minor")
                for function in functions) or \
            any(bass_degree is not None and (type(bass_degree) is not int or
                not 1 <= bass_degree <= len(params.get("musicalContext", {}).get("key", {}).get("scaleIntervals", [])))
                for bass_degree in bass_degrees):
        raise ValueError("functional progression chord options are invalid")
    key = params["musicalContext"]["key"]
    root, intervals = key["rootNote"], key["scaleIntervals"]
    scale = progression.get("scale", {})
    if scale.get("rootNote") != root or scale.get("intervals") != intervals or \
            progression.get("scaleSize") != len(intervals) or \
            any(type(degree) is not int or not 1 <= degree <= len(intervals) for degree in degrees):
        raise ValueError("functional progression scale does not match Live's current scale")
    start_beats, chord_beats = progression.get("startBeats"), progression.get("chordBeats")
    velocity, min_pitch, max_pitch = progression.get("velocity"), progression.get("minPitch"), progression.get("maxPitch")
    voice_leading = progression.get("voiceLeading")
    if not isinstance(start_beats, (int, float)) or not math.isfinite(start_beats) or start_beats < 0 or \
            not isinstance(chord_beats, (int, float)) or not math.isfinite(chord_beats) or chord_beats <= 0 or \
            type(velocity) is not int or not 1 <= velocity <= 127 or \
            any(type(value) is not int or not 0 <= value <= 127 for value in (min_pitch, max_pitch)) or \
            min_pitch > max_pitch or voice_leading not in ("closest", "root_position"):
        raise ValueError("functional progression deterministic options are invalid")

    def movement(previous, pitches):
        if previous is None:
            return 0
        shared = min(len(previous), len(pitches))
        return sum(abs(pitches[index] - previous[index]) for index in range(shared)) + \
            abs(len(previous) - len(pitches)) * 12

    expected_chords, previous = [], None
    parallel_minor = [0, 2, 3, 5, 7, 8, 10]
    for index, (degree, recipe, function, bass_degree, supplied) in enumerate(
            zip(degrees, recipes, functions, bass_degrees, chords)):
        if function == "secondary_dominant" and not recipe.startswith("dominant"):
            raise ValueError("functional progression secondary dominant requires a dominant recipe")
        if function == "borrowed_parallel_minor" and recipe not in scale_voices:
            raise ValueError("functional progression borrowed harmony requires a scale-stacked recipe")
        function_intervals = parallel_minor if function == "borrowed_parallel_minor" else intervals
        target_class = (root + function_intervals[degree - 1]) % 12
        root_class = (target_class + 7) % 12 if function == "secondary_dominant" else target_class
        if recipe in chromatic:
            offsets = chromatic[recipe]
        else:
            root_interval = function_intervals[degree - 1]
            offsets = []
            for voice in range(scale_voices[recipe]):
                scale_index = degree - 1 + voice * 2
                octave, degree_index = divmod(scale_index, len(function_intervals))
                offsets.append(function_intervals[degree_index] + octave * 12 - root_interval)
        candidates = []
        for chord_root in range(root_class, 128, 12):
            root_pitches = [chord_root + offset for offset in offsets]
            for inversion in range(len(offsets)):
                if voice_leading == "root_position" and inversion:
                    break
                pitches = root_pitches[inversion:] + [pitch + 12 for pitch in root_pitches[:inversion]]
                if pitches[0] >= min_pitch and pitches[-1] <= max_pitch:
                    candidates.append({"pitches": pitches, "inversion": inversion})
        if not candidates:
            raise ValueError("functional progression chord cannot fit within the signed MIDI range")
        center = (min_pitch + max_pitch) / 2
        selected = min(candidates, key=lambda candidate: (
            movement(previous, candidate["pitches"]),
            0 if previous is not None else candidate["inversion"],
            abs(sum(candidate["pitches"]) / len(candidate["pitches"]) - center),
            candidate["inversion"], candidate["pitches"][0]))
        target_bass_pitch = None
        if bass_degree is not None:
            bass_class = (root + intervals[bass_degree - 1]) % 12
            bass_candidates = [pitch for pitch in range(bass_class, 128, 12)
                               if min_pitch <= pitch < selected["pitches"][0]]
            if not bass_candidates:
                raise ValueError("functional progression bass cannot fit below its chord within the signed MIDI range")
            target_bass_pitch = bass_candidates[-1]
        pitches = selected["pitches"] if target_bass_pitch is None else [target_bass_pitch] + selected["pitches"]
        critical = {"index": index, "degree": degree, "recipe": recipe, "harmonicFunction": function,
                    "bassDegree": bass_degree, "targetBassPitch": target_bass_pitch,
                    "rootPitchClass": root_class, "pitches": pitches}
        if any(supplied.get(field) != value for field, value in critical.items()):
            raise ValueError("functional progression chords do not match the signed options")
        expected_chords.append(pitches)
        previous = selected["pitches"]
    articulation = progression.get("articulation", {})
    mode, step_beats, gate, steps_per_chord = (articulation.get(field) for field in
                                               ("mode", "stepBeats", "gate", "stepsPerChord"))
    if mode not in ("block", "pulse", "arpeggio_up", "arpeggio_down") or \
            not isinstance(step_beats, (int, float)) or step_beats <= 0 or \
            not isinstance(gate, (int, float)) or not 0 < gate <= 1 or \
            type(steps_per_chord) is not int or steps_per_chord < 1 or \
            abs(steps_per_chord * step_beats - chord_beats) > 1e-9:
        raise ValueError("functional progression articulation is invalid")
    expected_notes = []
    for chord_index, pitches in enumerate(expected_chords):
        chord_start = start_beats + chord_index * chord_beats
        if mode == "block":
            expected_notes.extend({"pitch": pitch, "start": chord_start, "duration": chord_beats,
                                   "velocity": velocity, "mute": False} for pitch in pitches)
            continue
        ordered = list(reversed(pitches)) if mode == "arpeggio_down" else pitches
        for step in range(steps_per_chord):
            event_pitches = ordered if mode == "pulse" else [ordered[step % len(ordered)]]
            expected_notes.extend({"pitch": pitch, "start": chord_start + step * step_beats,
                                   "duration": step_beats * gate, "velocity": velocity, "mute": False}
                                  for pitch in event_pitches)
    if params.get("notes") != expected_notes or progression.get("notes") != expected_notes or \
            progression.get("lengthBeats") != start_beats + len(chords) * chord_beats or len(expected_notes) > 4096:
        raise ValueError("functional progression notes do not match the signed harmony")

def _validate_scale_melody_payload(song, params, state_version, fingerprint):
    if params.get("expectedStateVersion") != state_version:
        raise ValueError("melody state version changed")
    if params.get("musicalContext") != _song_musical_context(song, state_version):
        raise ValueError("melody musical context changed since observation")
    grid_reference = params.get("gridReference", {})
    current_grid = {"tempoBpm": float(song.tempo), "timeSignature": {
        "numerator": int(song.signature_numerator), "denominator": int(song.signature_denominator)}}
    if {"tempoBpm": grid_reference.get("tempoBpm"),
            "timeSignature": grid_reference.get("timeSignature")} != current_grid or \
            grid_reference.get("setFingerprint") != fingerprint:
        raise ValueError("melody song grid changed since observation")
    melody = params.get("melody")
    if not isinstance(melody, dict) or params.get("notes") != melody.get("notes") or \
            params.get("lengthBeats") != melody.get("lengthBeats"):
        raise ValueError("melody payload does not match its signed plan")
    steps = {"straight16": 4, "eighthTriplet": 3, "sixteenthTriplet": 6}
    grid = melody.get("grid")
    motif_bars, repeats = melody.get("motifBars"), melody.get("repeats")
    gate, velocity = melody.get("gate"), melody.get("velocity")
    base_pitch, min_pitch, max_pitch = melody.get("basePitch"), melody.get("minPitch"), melody.get("maxPitch")
    if grid not in steps or type(motif_bars) is not int or not 1 <= motif_bars <= 16 or \
            type(repeats) is not int or not 1 <= repeats <= 16 or \
            not isinstance(gate, (int, float)) or not math.isfinite(gate) or not 0 < gate <= 1 or \
            type(velocity) is not int or not 1 <= velocity <= 127 or \
            any(type(value) is not int or not 0 <= value <= 127 for value in (base_pitch, min_pitch, max_pitch)) or \
            min_pitch > max_pitch or not min_pitch <= base_pitch <= max_pitch or base_pitch % 12 != int(song.root_note):
        raise ValueError("melody deterministic options are invalid")
    bar_length = int(song.signature_numerator) * 4 / int(song.signature_denominator)
    steps_per_bar = bar_length * steps[grid]
    if not float(steps_per_bar).is_integer():
        raise ValueError("melody grid must land on every bar boundary")
    steps_per_motif = int(steps_per_bar) * motif_bars
    step_beats = 1 / steps[grid]
    motif_length = bar_length * motif_bars
    if melody.get("stepsPerMotif") != steps_per_motif or melody.get("stepBeats") != step_beats or \
            melody.get("motifLengthBeats") != motif_length or melody.get("lengthBeats") != motif_length * repeats:
        raise ValueError("melody timing does not match its deterministic grid")
    key = params["musicalContext"]["key"]
    intervals = key["scaleIntervals"]
    scale = melody.get("scale", {})
    if scale.get("rootNote") != key["rootNote"] or scale.get("intervals") != intervals:
        raise ValueError("melody scale does not match the observed Live key")
    motif = melody.get("motif")
    if not isinstance(motif, list) or not motif or len(motif) * repeats > 4096:
        raise ValueError("melody motif is empty or exceeds 4096 MIDI notes")
    expected_motif = []
    seen = set()
    for event in motif:
        step, degree = event.get("step"), event.get("degree")
        octave, event_velocity = event.get("octaveOffset"), event.get("velocity")
        if type(step) is not int or not 0 <= step < steps_per_motif or step in seen or \
                type(degree) is not int or not 1 <= degree <= 9 or \
                type(octave) is not int or not -4 <= octave <= 4 or \
                type(event_velocity) is not int or not 1 <= event_velocity <= 127:
            raise ValueError("melody event is invalid")
        seen.add(step)
        degree_index = degree - 1
        scale_index = degree_index % len(intervals)
        pitch = base_pitch + intervals[scale_index] + 12 * (degree_index // len(intervals) + octave)
        if pitch < min_pitch or pitch > max_pitch:
            raise ValueError("melody event pitch is outside the requested range")
        expected_motif.append({"step": step, "degree": degree, "octaveOffset": octave,
                               "velocity": event_velocity, "pitch": pitch, "pitchClass": pitch % 12,
                               "noteName": scale["noteNames"][scale_index]})
    expected_motif.sort(key=lambda event: event["step"])
    if motif != expected_motif:
        raise ValueError("melody motif does not match its deterministic scale plan")
    duration = step_beats * gate
    expected_notes = [{"pitch": event["pitch"], "start": repeat * motif_length + event["step"] * step_beats,
                       "duration": duration, "velocity": event["velocity"], "mute": False}
                      for repeat in range(repeats) for event in expected_motif]
    if params["notes"] != expected_notes:
        raise ValueError("melody notes do not match its deterministic motif")

_groove_removal_song = None

_groove_removal_identities = {}

def _clip_groove_removal_context(song, params, state_version, application):
    global _groove_removal_song
    _, track = _track(song, params["trackId"])
    clip, _ = _clip_reference(song, params["trackId"], params["clipId"])
    if bool(song.record_mode) or bool(song.session_record) or bool(getattr(clip, "is_recording", False)):
        raise ValueError("groove removal is unavailable during recording")
    if bool(getattr(track, "is_frozen", True)) or bool(getattr(clip, "is_triggered", False)):
        raise ValueError("groove removal requires an unfrozen clip without a pending launch")
    if not callable(getattr(getattr(application, "view", None), "show_view", None)):
        raise ValueError("native Clip View is unavailable")
    if not getattr(song, "file_path", None):
        raise ValueError("groove removal requires a saved Set")
    if not clip.name:
        raise ValueError("groove removal requires a unique clip name")
    same_name = 0
    visited = 0
    for owner in song.tracks:
        clips = [slot.clip for slot in owner.clip_slots if slot.has_clip]
        if not bool(getattr(owner, "is_foldable", False)):
            clips.extend(getattr(owner, "arrangement_clips", ()))
        for current in clips:
            visited += 1
            if visited > 16384:
                raise ValueError("groove removal clip identity scan exceeds its bound")
            if current.name == clip.name:
                same_name += 1
    if same_name != 1:
        raise ValueError("groove removal requires a unique clip name across the Set")
    try:
        from .clip_groove import context as groove_context
    except ImportError:
        from clip_groove import context as groove_context
    context = groove_context(song, params, state_version)
    if context["timing"]["grooveId"] is None:
        raise ValueError("clip has no assigned native groove")
    if _groove_removal_song != song:
        _groove_removal_song = song
        _groove_removal_identities.clear()
    key = (params["trackId"], params["clipId"])
    identity = (track, clip, clip.groove, tuple(_grooves(song)))
    cached = _groove_removal_identities.get(key)
    if cached is None or cached[0] != identity:
        if key not in _groove_removal_identities and len(_groove_removal_identities) >= 64:
            del _groove_removal_identities[next(iter(_groove_removal_identities))]
        cached = (identity, str(uuid.uuid4()))
        _groove_removal_identities[key] = cached
    return {"stateVersion": state_version, "identityToken": cached[1], "setFingerprint": _set_fingerprint(song),
            "filePath": song.file_path, "scriptDirectory": os.path.realpath(os.path.dirname(__file__)),
            "clip": context}

def _midi_variation_source(song, track_id, clip_id, state_version):
    clip, timeline = _midi_clip(song, track_id, clip_id)
    if timeline is not None:
        raise ValueError("MIDI variations require a Session source clip")
    if getattr(clip, "is_recording", False) or getattr(clip, "is_triggered", False):
        raise ValueError("source clip is recording or has a pending launch")
    notes = [_midi_note_record(note) for note in clip.get_all_notes_extended()]
    if len(notes) > 4096:
        raise ValueError("MIDI variations support at most 4096 source notes")
    timing = _clip_timing(song, track_id, clip_id, state_version)
    for key in ("stateVersion", "trackId", "clipId"):
        timing.pop(key)
    return {"name": clip.name, "lengthBeats": float(clip.length), "timing": timing,
            "startMarker": float(getattr(clip, "start_marker", clip.loop_start)),
            "endMarker": float(getattr(clip, "end_marker", clip.loop_end)),
            "color": getattr(clip, "color", None),
            "notes": sorted(notes, key=lambda note: note["noteId"])}

def _midi_variation_context(song, params, state_version):
    track_id, source_id = params["trackId"], params["sourceClipId"]
    _, track = _track(song, track_id)
    if bool(getattr(track, "is_frozen", False)):
        raise ValueError("MIDI variations are unavailable on a frozen track")
    if bool(song.record_mode) or bool(song.session_record):
        raise ValueError("stop recording before creating MIDI variations")
    return {"stateVersion": state_version, "setFingerprint": _set_fingerprint(song),
            "trackId": track_id, "sourceClipId": source_id,
            "source": _midi_variation_source(song, track_id, source_id, state_version),
            "slots": [{"id": f"{track_id}:clip-{index}", "hasClip": bool(slot.has_clip),
                       "isTriggered": bool(getattr(slot, "is_triggered", False))}
                      for index, slot in enumerate(track.clip_slots)]}

def _duplicate_midi_variations(song, params, state_version):
    if params.get("expectedStateVersion") != state_version:
        raise ValueError("MIDI variation state version changed")
    before = _midi_variation_context(song, params, state_version)
    if before != params.get("before"):
        raise ValueError("MIDI variation source or destinations changed")
    variants = params.get("variants")
    if not isinstance(variants, list) or not 1 <= len(variants) <= 4:
        raise ValueError("supply one to four named variations")
    track_id = params["trackId"]
    _, _, source_slot = _clip_slot(song, track_id, params["sourceClipId"])
    targets, ids = [], set()
    for variant in variants:
        clip_id, name = variant.get("clipId"), variant.get("name")
        if not isinstance(name, str) or not name.strip() or len(name) > 128 or clip_id in ids:
            raise ValueError("variation names and destinations must be valid and unique")
        ids.add(clip_id)
        _, _, slot = _clip_slot(song, track_id, clip_id)
        if slot.has_clip or getattr(slot, "is_triggered", False) or slot == source_slot:
            raise ValueError("variation destination must be empty with no pending launch")
        targets.append((slot, variant))

    def comparable(source):
        value = {key: value for key, value in source.items() if key not in ("name", "notes")}
        value["notes"] = sorted((
            {key: value for key, value in note.items() if key != "noteId"} for note in source["notes"]
        ), key=lambda note: json.dumps(note, sort_keys=True))
        return value

    created, observed = [], []
    with _undo_step(song):
        try:
            for slot, variant in targets:
                created.append(slot)
                source_slot.duplicate_clip_to(slot)
                slot.clip.name = variant["name"]
                copied = _midi_variation_source(song, track_id, variant["clipId"], state_version)
                if copied["name"] != variant["name"] or comparable(copied) != comparable(before["source"]):
                    raise RuntimeError("MIDI variation copied content readback mismatch")
                observed.append({**variant, "source": copied})
            if _midi_variation_source(song, track_id, params["sourceClipId"], state_version) != before["source"]:
                raise RuntimeError("original MIDI clip changed while copying")
        except Exception as mutation_error:
            rollback_errors = []
            for slot in reversed(created):
                try:
                    if slot.has_clip:
                        slot.delete_clip()
                    if slot.has_clip:
                        raise RuntimeError("new copy remains in destination")
                except Exception as error:
                    rollback_errors.append(str(error))
            if rollback_errors:
                raise RuntimeError("MIDI variation copy failed and cleanup was incomplete (%s); original error: %s" %
                                   ("; ".join(rollback_errors), mutation_error))
            raise
    return {"stateVersion": state_version + 1, "trackId": track_id,
            "sourceClipId": params["sourceClipId"], "source": before["source"], "variants": observed,
            "verification": "Exposed notes and clip timing match; hidden expression and envelopes are not independently inspected."}

def _clip_tonal_context(song, track_id, clip_id):
    index, owner = _track(song, track_id)
    clip, timeline = _clip_reference(song, track_id, clip_id)
    result = {"trackId": track_id, "clipId": clip_id, "name": clip.name,
              "location": "arrangement" if timeline is not None else "session",
              "type": "audio" if getattr(clip, "is_audio_clip", False) else "midi",
              "track": _track_record(song, owner, index), "timeline": timeline,
              "devices": [_device_record(device, f"{track_id}:device-{i}") for i, device in enumerate(owner.devices)],
              "isFrozen": bool(getattr(owner, "is_frozen", False)),
              "clipMuted": bool(getattr(clip, "muted", False))}

    def has_drums(devices):
        for device in devices:
            if bool(getattr(device, "can_have_drum_pads", False)):
                return True
            if bool(getattr(device, "can_have_chains", False)):
                for chain in getattr(device, "chains", ()):
                    if has_drums(chain.devices):
                        return True
        return False

    if result["type"] == "audio":
        result["status"] = "audio"
    elif bool(getattr(clip, "is_recording", False)):
        result["status"] = "recording"
    elif has_drums(owner.devices):
        result["status"] = "drums"
    else:
        notes = list(clip.get_all_notes_extended())
        result["totalNotes"] = len(notes)
        result["status"] = "note_limit" if len(notes) > 4096 else "available"
        if result["status"] == "available":
            result["notes"] = [_midi_note_record(note) for note in notes]
            result["range"] = {"startBeats": float(clip.loop_start if clip.looping else getattr(clip, "start_marker", 0)),
                               "endBeats": float(clip.loop_end if clip.looping else getattr(clip, "end_marker", clip.length))}
            result["rangeBasis"] = "clip-loop" if clip.looping else "clip-markers"
    return result

def _musical_parts_context(song, params, state_version):
    requested = params.get("parts")
    if not isinstance(requested, list) or not 1 <= len(requested) <= 8:
        raise ValueError("supply one to eight explicit clip references")
    seen, parts, total = set(), [], 0
    for part in requested:
        if not isinstance(part, dict) or not isinstance(part.get("trackId"), str) or not isinstance(part.get("clipId"), str):
            raise ValueError("each part requires trackId and clipId")
        identity = (part["trackId"], part["clipId"])
        if identity in seen:
            raise ValueError("musical parts must be unique")
        seen.add(identity)
        observed = _clip_tonal_context(song, *identity)
        total += len(observed.get("notes", ()))
        if total > 16384:
            raise ValueError("musical parts support at most 16384 analyzed notes per request; choose fewer parts")
        parts.append(observed)
    return {"stateVersion": state_version, "setFingerprint": _set_fingerprint(song),
            "musicalContext": _song_musical_context(song, state_version), "parts": parts,
            "scope": "Explicit stored clip loop or marker ranges sampled in one Live callback; not simultaneous playback or whole-Set evidence."}

def _song_musical_context(song, state_version):
    try:
        from .song_musical_context import read
    except ImportError:
        from song_musical_context import read
    return read(song, state_version)


def _transport_context(song, state_version):
    try:
        from .transport_context import read
    except ImportError:
        from transport_context import read
    return read(song, state_version)


def _transport_recording_context(song, state_version):
    try:
        from .transport_recording_context import read
    except ImportError:
        from transport_recording_context import read
    return read(song, state_version)


def _midi_clip_notes_extended(song, params, state_version):
    clip, timeline = _midi_clip(song, params["trackId"], params["clipId"])
    location = "arrangement" if timeline is not None else "session"
    notes = list(clip.get_all_notes_extended())
    return {
        "stateVersion": state_version,
        "trackId": params["trackId"], "clipId": params["clipId"],
        "location": location, "timeline": timeline,
        "lengthBeats": float(clip.length), "notes": [_midi_note_record(note) for note in notes],
    }


def _looper_performance_context(song, track_id, device_id, state_version):
    _, _, device = _device(song, track_id, device_id)
    if device.class_name != "Looper":
        raise ValueError("device is not a native Looper")
    parameters = [_parameter_record(parameter, index) for index, parameter in enumerate(device.parameters)]
    controls = {}
    for name in ("State", "Quantization", "Monitor", "Song Control", "Tempo Control"):
        matches = [parameter for parameter in parameters if parameter["originalName"] == name]
        if len(matches) != 1:
            raise ValueError(f"native Looper {name} control is unavailable or ambiguous")
        controls[name] = matches[0]
    return {
        "stateVersion": state_version, "trackId": track_id, "deviceId": device_id,
        "device": _device_record(device, device_id), "parameters": parameters,
        "controls": controls, "routing": _track_routing(song, track_id, state_version),
        "transport": _transport_context(song, state_version),
        "globalLaunchQuantization": _enum_record(song.clip_trigger_quantization, CLIP_QUANTIZATION_NAMES),
    }

def _beat_repeat_performance_context(song, track_id, device_id, state_version):
    _, _, device = _device(song, track_id, device_id)
    if device.class_name != "BeatRepeat":
        raise ValueError("device is not a native Beat Repeat")
    parameters = [_parameter_record(parameter, index) for index, parameter in enumerate(device.parameters)]
    controls = {}
    for name in ("Repeat", "Grid", "Interval", "Block Triplets", "Mix Type"):
        matches = [parameter for parameter in parameters if parameter["originalName"] == name]
        if len(matches) == 1:
            controls[name] = matches[0]
        elif name in ("Repeat", "Grid"):
            raise ValueError(f"native Beat Repeat {name} control is unavailable or ambiguous")
    grid = controls["Grid"]
    low, high = grid["min"], grid["max"]
    if (not grid["enabled"] or not math.isfinite(low) or not math.isfinite(high) or
            not float(low).is_integer() or not float(high).is_integer() or
            low < 0 or high < low or high - low > 31):
        raise ValueError("native Beat Repeat Grid cannot be enumerated safely")
    grid_parameter = device.parameters[int(grid["id"].removeprefix("parameter-"))]
    try:
        grid_choices = [{"value": value, "displayValue": grid_parameter.str_for_value(value)}
                        for value in range(int(low), int(high) + 1)]
    except Exception as error:
        raise ValueError("native Beat Repeat Grid display mapping failed") from error
    interval_choices = []
    interval = controls.get("Interval")
    if interval is not None:
        low, high = interval["min"], interval["max"]
        if (not interval["enabled"] or not math.isfinite(low) or not math.isfinite(high) or
                not float(low).is_integer() or not float(high).is_integer() or
                low < 0 or high < low or high - low > 31):
            raise ValueError("native Beat Repeat Interval cannot be enumerated safely")
        interval_parameter = device.parameters[int(interval["id"].removeprefix("parameter-"))]
        try:
            interval_choices = [{"value": value, "displayValue": interval_parameter.str_for_value(value)}
                                for value in range(int(low), int(high) + 1)]
        except Exception as error:
            raise ValueError("native Beat Repeat Interval display mapping failed") from error
    return {
        "stateVersion": state_version, "trackId": track_id, "deviceId": device_id,
        "device": _device_record(device, device_id), "parameters": parameters,
        "controls": controls, "gridChoices": grid_choices, "intervalChoices": interval_choices,
        "routing": _track_routing(song, track_id, state_version),
        "transport": _transport_context(song, state_version),
        "globalLaunchQuantization": _enum_record(song.clip_trigger_quantization, CLIP_QUANTIZATION_NAMES),
    }

def _return_mixer_record(track, index):
    try:
        from .track_volume import volume_record
    except ImportError:
        from track_volume import volume_record
    return {
        "id": f"return-{index}", "name": track.name,
        "volume": volume_record(track.mixer_device.volume),
        "pan": _pan_record(track.mixer_device),
        "mute": bool(track.mute), "solo": bool(track.solo),
        "devices": [_device_tree(device, f"return-{index}:device-{device_index}")
                    for device_index, device in enumerate(getattr(track, "devices", ()))],
    }

def _set_mixer(song, state_version):
    try:
        from .track_volume import volume_record
    except ImportError:
        from track_volume import volume_record
    mixer = song.master_track.mixer_device
    master = song.master_track
    return {
        "stateVersion": state_version,
        "master": {
            "volume": volume_record(mixer.volume), "pan": _pan_record(mixer),
            "cueVolume": _value_record(mixer.cue_volume), "crossfader": _value_record(mixer.crossfader),
            "outputRouting": _master_output_routing(master),
        },
        "returns": [_return_mixer_record(track, index) for index, track in enumerate(song.return_tracks)],
    }
