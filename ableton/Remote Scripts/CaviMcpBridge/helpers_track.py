"""Live track helpers."""
import re
import uuid

try:
    from .live_helpers import CLIP_QUANTIZATION_NAMES, _enum_record, _set_fingerprint, _track, _transport_recording_context
except ImportError:
    from live_helpers import CLIP_QUANTIZATION_NAMES, _enum_record, _set_fingerprint, _track, _transport_recording_context

def _track_record(song, track, index):
    is_group = bool(getattr(track, 'is_foldable', False))
    is_grouped = bool(getattr(track, 'is_grouped', False))
    group_track_id = None
    if is_grouped:
        group_track = getattr(track, 'group_track', None)
        group_index = next((i for (i, candidate) in enumerate(song.tracks) if candidate == group_track), None)
        if group_index is not None:
            group_track_id = f'track-{group_index}'
    return {'id': f'track-{index}', 'name': track.name, 'mute': bool(track.mute), 'solo': bool(track.solo), 'armed': bool(track.arm) if getattr(track, 'can_be_armed', True) else False, 'volume': track.mixer_device.volume.value, 'pan': track.mixer_device.panning.value, 'type': _track_type(track), 'isGroup': is_group, 'isGrouped': is_grouped, 'groupTrackId': group_track_id, 'foldState': int(track.fold_state) if is_group else None}

def _track_type(track):
    if bool(getattr(track, 'is_foldable', False)):
        return 'group'
    if bool(getattr(track, 'has_midi_input', False)):
        return 'midi'
    if bool(getattr(track, 'has_audio_input', False)):
        return 'audio'
    return 'unknown'

def _scene_record(scene, index):
    quantization = getattr(scene, 'launch_quantization', None)
    tempo_supported = hasattr(scene, 'tempo_enabled') and hasattr(scene, 'tempo')
    signature_supported = all((hasattr(scene, key) for key in ('time_signature_enabled', 'time_signature_numerator', 'time_signature_denominator')))
    return {'id': f'scene-{index}', 'name': scene.name, 'launchQuantization': _enum_record(quantization, CLIP_QUANTIZATION_NAMES) if quantization is not None else {'supported': False}, 'tempo': {'enabled': bool(scene.tempo_enabled), 'bpm': float(scene.tempo) if scene.tempo_enabled else None} if tempo_supported else {'supported': False}, 'timeSignature': {'enabled': bool(scene.time_signature_enabled), 'numerator': int(scene.time_signature_numerator) if scene.time_signature_enabled else None, 'denominator': int(scene.time_signature_denominator) if scene.time_signature_enabled else None} if signature_supported else {'supported': False}}
_scene_launch_song = None
_scene_launch_identities = {}

def _scene_launch_context(song, params, state_version):
    global _scene_launch_song
    key = params.get('sceneId')
    if not isinstance(key, str) or not re.fullmatch('scene-(0|[1-9][0-9]*)', key):
        raise ValueError('sceneId must be a canonical Session scene ID')
    index = int(key[6:])
    if index >= len(song.scenes):
        raise ValueError('unknown scene ID')
    if len(song.tracks) > 256:
        raise ValueError('scene launch supports at most 256 tracks')
    (scene, tracks, identities) = (song.scenes[index], [], [])
    for (track_index, track) in enumerate(song.tracks):
        if index >= len(track.clip_slots):
            raise ValueError('scene row is unavailable on a track')
        slot = track.clip_slots[index]
        clip = slot.clip if slot.has_clip else None
        row = _track_record(song, track, track_index)
        group = row['isGroup']
        active = None if group else int(track.playing_slot_index)
        row.update(playingSlotIndex=active, firedSlotIndex=None if group else int(track.fired_slot_index), arrangementOverride=bool(track.back_to_arranger) if hasattr(track, 'back_to_arranger') else None, monitoring=None if group else int(track.current_monitoring_state), frozen=bool(getattr(track, 'is_frozen', False)))
        active_clip = track.clip_slots[active].clip if active is not None and 0 <= active < len(track.clip_slots) and track.clip_slots[active].has_clip else None
        row['playingClip'] = {'id': f'track-{track_index}:clip-{active}', 'name': active_clip.name, 'isRecording': bool(active_clip.is_recording)} if active_clip is not None else None
        stop = bool(slot.has_stop_button) if hasattr(slot, 'has_stop_button') else None
        row['slot'] = {'id': f'track-{track_index}:clip-{index}', 'hasClip': bool(slot.has_clip), 'hasStopButton': stop, 'isTriggered': bool(slot.is_triggered) if hasattr(slot, 'is_triggered') else None, 'willRecordOnStart': bool(slot.will_record_on_start) if hasattr(slot, 'will_record_on_start') else None, 'action': 'group-slot' if group else 'launch-clip' if clip is not None else 'empty-stop' if stop is True else 'empty-no-stop' if stop is False else 'unknown-empty'}
        row['slot']['clip'] = {'name': clip.name, 'muted': bool(clip.muted) if hasattr(clip, 'muted') else None, 'isRecording': bool(clip.is_recording) if hasattr(clip, 'is_recording') else None, 'launchQuantization': int(clip.launch_quantization), 'launchMode': int(clip.launch_mode) if hasattr(clip, 'launch_mode') else None, 'legato': bool(clip.legato)} if clip is not None else None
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
    del recording['currentSongTime']
    return {'stateVersion': state_version, 'identityToken': cached[1], 'setFingerprint': _set_fingerprint(song), 'scene': _scene_record(scene, index), 'tracks': tracks, 'recording': recording, 'song': {'tempo': float(song.tempo), 'numerator': int(song.signature_numerator), 'denominator': int(song.signature_denominator), 'launchQuantization': int(song.clip_trigger_quantization)}}

def _track_freeze_state(song, track_id, state_version):
    (_, track) = _track(song, track_id)
    supported = hasattr(track, 'is_frozen')
    return {'stateVersion': state_version, 'trackId': track_id, 'freeze': {'supported': supported, 'frozen': bool(track.is_frozen) if supported else None}}
