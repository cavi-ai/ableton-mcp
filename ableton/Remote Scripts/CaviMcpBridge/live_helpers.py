"""Cross-domain Live primitives and compatibility re-exports."""
import hashlib
import importlib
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

def _set_fingerprint(song):
    identity = (getattr(song, "file_path", ""), len(song.tracks),
                tuple(getattr(track, "name", "") for track in song.tracks),
                tuple(getattr(scene, "name", "") for scene in song.scenes),
                float(song.tempo))
    return hashlib.sha256(repr(identity).encode()).hexdigest()[:16]

BRIDGE_VERSION = "0.5.0"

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

def _device_type(device):
    if Live is None:
        return "unknown"
    enum = Live.Device.DeviceType
    return {enum.audio_effect: "audio_effect", enum.instrument: "instrument",
            enum.midi_effect: "midi_effect"}.get(device.type, "unknown")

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

_FAMILY_EXPORTS = {
    "BROWSER_ROOTS": "helpers_browser",
    "_BrowserRootCollection": "helpers_browser",
    "_DECLARED_MIDI_TRANSFORMS": "helpers_midi",
    "_GroupRecallContext": "helpers_snapshot",
    "_MIDI_NOTE_FIELDS": "helpers_midi",
    "_apply_snapshot_chain_controls": "helpers_snapshot",
    "_apply_snapshot_drum_pads": "helpers_snapshot",
    "_arrangement_clip_record": "helpers_clip",
    "_arrangement_clips": "helpers_clip",
    "_arrangement_cue_points": "helpers_clip",
    "_arrangement_source_identities": "helpers_clip",
    "_arrangement_source_song": "helpers_clip",
    "_audio_clip_state": "helpers_clip",
    "_basic_midi_note_records": "helpers_midi",
    "_beat_repeat_performance_context": "helpers_performance",
    "_browser_item": "helpers_browser",
    "_browser_item_record": "helpers_browser",
    "_chain_mixer": "helpers_device",
    "_clip_groove_removal_context": "helpers_performance",
    "_clip_list": "helpers_clip",
    "_clip_timing": "helpers_clip",
    "_clip_tonal_context": "helpers_midi",
    "_current_routing_option": "helpers_mixer",
    "_declared_midi_note_edits": "helpers_midi",
    "_device_chain_snapshot": "helpers_snapshot",
    "_device_record": "helpers_device",
    "_device_sidechain_routing": "helpers_mixer",
    "_device_tree": "helpers_device",
    "_drum_random": "helpers_midi",
    "_duplicate_midi_variations": "helpers_midi",
    "_groove_base_options": "helpers_clip",
    "_groove_record": "helpers_clip",
    "_groove_removal_identities": "helpers_performance",
    "_groove_removal_song": "helpers_performance",
    "_grooves": "helpers_clip",
    "_looper_performance_context": "helpers_performance",
    "_master_output_routing": "helpers_mixer",
    "_midi_clip_notes_extended": "helpers_clip",
    "_midi_note_record": "helpers_midi",
    "_midi_readback_matches": "helpers_midi",
    "_midi_variation_context": "helpers_midi",
    "_midi_variation_source": "helpers_midi",
    "_musical_parts_context": "helpers_midi",
    "_pan_record": "helpers_mixer",
    "_parameter_automation_state": "helpers_device",
    "_parameter_edit_context": "helpers_device",
    "_parameter_edit_identities": "helpers_device",
    "_parameter_edit_song": "helpers_device",
    "_parameter_record": "helpers_device",
    "_persisted_device_chain": "helpers_snapshot",
    "_persisted_track_state": "helpers_snapshot",
    "_require_stereo_pan": "helpers_mixer",
    "_restore_mixer_journal_entry": "helpers_mixer",
    "_restore_snapshot_drum_pads": "helpers_snapshot",
    "_return_mixer_record": "helpers_mixer",
    "_return_routing": "helpers_mixer",
    "_rollback_track_state_journal": "helpers_snapshot",
    "_routing_id": "helpers_mixer",
    "_routing_option": "helpers_mixer",
    "_scene_launch_context": "helpers_track",
    "_scene_launch_identities": "helpers_track",
    "_scene_launch_song": "helpers_track",
    "_scene_record": "helpers_track",
    "_search_browser_items": "helpers_browser",
    "_send_records": "helpers_mixer",
    "_session_arrangement_placement": "helpers_clip",
    "_session_clip_arrangement_source": "helpers_clip",
    "_set_clip_slot_stop_button": "helpers_clip",
    "_set_mixer": "helpers_mixer",
    "_snapshot_device": "helpers_snapshot",
    "_track_freeze_state": "helpers_track",
    "_track_midi_routing": "helpers_mixer",
    "_track_record": "helpers_track",
    "_track_routing": "helpers_mixer",
    "_track_state_snapshot": "helpers_snapshot",
    "_track_type": "helpers_track",
    "_validate_drum_variation_payload": "helpers_midi",
    "_validate_functional_progression_payload": "helpers_midi",
    "_validate_scale_melody_payload": "helpers_midi",
    "_validate_snapshot_chain_controls": "helpers_snapshot",
    "_validate_snapshot_drum_pads": "helpers_snapshot",
    "_value_record": "helpers_mixer",
    "_write_stereo_pan": "helpers_mixer",
}

def __getattr__(name):
    module_name = _FAMILY_EXPORTS.get(name)
    if module_name is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    if __package__:
        module = importlib.import_module("." + module_name, __package__)
    else:
        module = importlib.import_module(module_name)
    value = getattr(module, name)
    globals()[name] = value
    return value
