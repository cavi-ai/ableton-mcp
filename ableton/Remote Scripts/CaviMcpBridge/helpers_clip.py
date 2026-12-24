"""Live clip helpers."""
import hashlib
import json
import math
import uuid

try:
    from .live_helpers import AUDIO_WARP_MODE_NAMES, CLIP_GRID_NAMES, CLIP_LAUNCH_MODE_NAMES, CLIP_QUANTIZATION_NAMES, _audio_clip, _clip_reference, _clip_slot, _enum_record, _midi_clip, _track, _undo_step
except ImportError:
    from live_helpers import AUDIO_WARP_MODE_NAMES, CLIP_GRID_NAMES, CLIP_LAUNCH_MODE_NAMES, CLIP_QUANTIZATION_NAMES, _audio_clip, _clip_reference, _clip_slot, _enum_record, _midi_clip, _track, _undo_step

class _CrossHelpers:
    # live_helpers re-exports this module, so cross-family names load at call time.
    def __getattr__(self, name):
        try:
            from . import live_helpers
        except ImportError:
            import live_helpers
        return getattr(live_helpers, name)

_cross = _CrossHelpers()

def _grooves(song):
    pool = getattr(song, 'groove_pool', None)
    return list(getattr(pool, 'grooves', ()))

def _groove_base_options(groove):
    enum = type(groove.base)
    names = (('1_4', 'gb_four'), ('1_8', 'gb_eight'), ('1_8_triplet', 'gb_eight_triplet'), ('1_16', 'gb_sixteen'), ('1_16_triplet', 'gb_sixteen_triplet'), ('1_32', 'gb_thirtytwo'))
    return [(name, getattr(enum, attribute)) for (name, attribute) in names if hasattr(enum, attribute)]

def _groove_record(groove, index):
    choices = [{'value': int(value), 'name': name} for (name, value) in _groove_base_options(groove)]
    return {'id': f'groove-{index}', 'name': getattr(groove, 'name', f'Groove {index + 1}'), 'base': int(groove.base), 'timingAmount': float(groove.timing_amount), 'quantizationAmount': float(groove.quantization_amount), 'randomAmount': float(groove.random_amount), 'velocityAmount': float(groove.velocity_amount), 'baseGrid': {'value': int(groove.base), 'name': next((choice['name'] for choice in choices if choice['value'] == int(groove.base)), 'unknown'), 'choices': choices}}

def _clip_timing(song, track_id, clip_id, state_version):
    (clip, timeline) = _clip_reference(song, track_id, clip_id)
    grooves = _grooves(song)
    groove_id = next((f'groove-{index}' for (index, groove) in enumerate(grooves) if groove == clip.groove), None)
    unwarped_audio = bool(getattr(clip, 'is_audio_clip', False)) and (not bool(clip.warping))
    loop = {'enabled': bool(clip.looping)}
    if unwarped_audio:
        loop.update(unit='seconds', startSeconds=float(clip.loop_start), endSeconds=float(clip.loop_end))
    else:
        loop.update(startBeats=float(clip.loop_start), endBeats=float(clip.loop_end))
    return {'stateVersion': state_version, 'trackId': track_id, 'clipId': clip_id, 'location': 'arrangement' if timeline is not None else 'session', 'timeline': timeline, 'loop': loop, 'markers': {'supported': True, 'unit': 'seconds' if unwarped_audio else 'beats', 'startSeconds' if unwarped_audio else 'startBeats': float(clip.loop_start if unwarped_audio else clip.start_marker), 'endSeconds' if unwarped_audio else 'endBeats': float(clip.loop_end if unwarped_audio else clip.end_marker)} if hasattr(clip, 'start_marker') and hasattr(clip, 'end_marker') else {'supported': False}, 'timeSignature': {'numerator': int(clip.signature_numerator), 'denominator': int(clip.signature_denominator)}, 'launchQuantization': _enum_record(clip.launch_quantization, CLIP_QUANTIZATION_NAMES), 'launchMode': {'supported': True, **_enum_record(clip.launch_mode, CLIP_LAUNCH_MODE_NAMES)} if timeline is None and hasattr(clip, 'launch_mode') and (int(clip.launch_mode) in range(4)) else {'supported': False}, 'editorGrid': {'quantization': _enum_record(clip.view.grid_quantization, CLIP_GRID_NAMES), 'isTriplet': bool(clip.view.grid_is_triplet)}, 'launchLegato': {'supported': True, 'enabled': bool(clip.legato)} if timeline is None and hasattr(clip, 'legato') else {'supported': False}, 'mute': {'supported': True, 'enabled': bool(clip.muted)} if hasattr(clip, 'muted') else {'supported': False}, 'grooveId': groove_id, 'availableGrooves': [_groove_record(groove, index) for (index, groove) in enumerate(grooves)]}

def _audio_clip_state(song, track_id, clip_id, state_version):
    (clip, timeline) = _audio_clip(song, track_id, clip_id)
    return {'stateVersion': state_version, 'trackId': track_id, 'clipId': clip_id, 'location': 'arrangement' if timeline is not None else 'session', 'timeline': timeline, 'source': {'path': getattr(clip, 'file_path', None), 'lengthSamples': getattr(clip, 'sample_length', None)}, 'gain': {'value': float(clip.gain), 'min': 0.0, 'max': 1.0, 'displayValue': clip.gain_display_string}, 'pitch': {'coarse': int(clip.pitch_coarse), 'fine': int(clip.pitch_fine)}, 'warping': bool(clip.warping), 'warpMode': _enum_record(clip.warp_mode, AUDIO_WARP_MODE_NAMES), 'fades': {'supported': hasattr(clip, 'fades'), 'enabled': bool(clip.fades) if hasattr(clip, 'fades') else None}, 'warpMarkers': {'supported': hasattr(clip, 'warp_markers'), 'markers': [{'sampleTime': float(marker.sample_time), 'beatTime': float(marker.beat_time)} for marker in getattr(clip, 'warp_markers', ())]}, 'markers': {'unit': 'beats' if clip.warping else 'seconds', 'startBeats' if clip.warping else 'startSeconds': float(clip.start_marker if clip.warping else clip.loop_start), 'endBeats' if clip.warping else 'endSeconds': float(clip.end_marker if clip.warping else clip.loop_end)}, 'loop': {'enabled': bool(clip.looping), 'unit': 'beats' if clip.warping else 'seconds', 'startBeats' if clip.warping else 'startSeconds': float(clip.loop_start), 'endBeats' if clip.warping else 'endSeconds': float(clip.loop_end)}}

def _arrangement_clip_record(clip, track_id, index):
    return {'id': f'{track_id}:arrangement-clip-{index}', 'name': clip.name, 'startBeats': float(clip.start_time), 'endBeats': float(clip.end_time), 'lengthBeats': float(clip.end_time - clip.start_time), 'type': 'audio' if clip.is_audio_clip else 'midi'}

def _arrangement_clips(song, track_id, state_version):
    (_, track) = _track(song, track_id)
    return {'stateVersion': state_version, 'trackId': track_id, 'clips': [_arrangement_clip_record(clip, track_id, index) for (index, clip) in enumerate(track.arrangement_clips)]}

def _arrangement_cue_points(song, state_version):
    return {'stateVersion': state_version, 'cuePoints': [{'id': f'cue-{i}', 'name': cue.name, 'timeBeats': float(cue.time)} for (i, cue) in enumerate(song.cue_points)]}

def _clip_list(song, track_id, state_version):
    (index, track) = _track(song, track_id)
    return {'stateVersion': state_version, 'trackId': track_id, 'isGroup': bool(getattr(track, 'is_foldable', False)), 'groupLaunchRecordingRisk': bool(getattr(track, 'is_foldable', False)) and any((bool(item.arm) for item in song.tracks if getattr(item, 'can_be_armed', True))), 'armed': bool(track.arm) if getattr(track, 'can_be_armed', True) else False, 'canBeArmed': bool(getattr(track, 'can_be_armed', True)), 'isFrozen': bool(getattr(track, 'is_frozen', False)), 'launchQuantizationChoices': [{'value': value, 'name': name} for (value, name) in enumerate(CLIP_QUANTIZATION_NAMES)], 'clips': [{'id': f'track-{index}:clip-{slot_index}', 'name': slot.clip.name if slot.has_clip else None, 'hasClip': bool(slot.has_clip), 'durationUnit': ('seconds' if getattr(slot.clip, 'is_audio_clip', False) and (not slot.clip.warping) else 'beats') if slot.has_clip else None, 'lengthBeats': float(slot.clip.length) if slot.has_clip and (not (getattr(slot.clip, 'is_audio_clip', False) and (not slot.clip.warping))) else None, 'lengthSeconds': float(slot.clip.loop_end - slot.clip.loop_start) if slot.has_clip and getattr(slot.clip, 'is_audio_clip', False) and (not slot.clip.warping) else None, 'isPlaying': bool(slot.clip.is_playing) if slot.has_clip else False, 'isRecording': bool(getattr(slot.clip, 'is_recording', False)) if slot.has_clip else False, 'isTriggered': bool(getattr(slot, 'is_triggered', False)) or (bool(getattr(slot.clip, 'is_triggered', False)) if slot.has_clip else False)} for (slot_index, slot) in enumerate(track.clip_slots)]}
_arrangement_source_song = None
_arrangement_source_identities = {}

def _session_arrangement_placement(timing):
    (markers, loop) = (timing['markers'], timing['loop'])
    if not markers.get('supported') or markers.get('unit') != 'beats':
        raise ValueError('Arrangement placement requires native beat markers')
    (start, end) = (markers['startBeats'], markers['endBeats'])
    if not all((math.isfinite(value) for value in (start, end, loop['startBeats'], loop['endBeats']))) or end <= start:
        raise ValueError('Arrangement placement marker range is invalid')
    period = loop['endBeats'] - loop['startBeats']
    lead_in = max(0.0, loop['startBeats'] - start) if loop['enabled'] else 0.0
    length = period + lead_in if loop['enabled'] else end - start
    if not math.isfinite(length) or length <= 0 or (loop['enabled'] and period <= 0):
        raise ValueError('Arrangement placement range must be finite and positive')
    return {'unit': 'beats', 'lengthBeats': length, 'leadInBeats': lead_in, 'loopLengthBeats': period if loop['enabled'] else None, 'basis': 'loop-plus-lead-in' if loop['enabled'] else 'markers'}

def _session_clip_arrangement_source(song, params, state_version):
    global _arrangement_source_song
    (track_id, clip_id) = (params['trackId'], params['clipId'])
    (track, _, slot) = _clip_slot(song, track_id, clip_id)
    if not slot.has_clip:
        raise ValueError('source clip is empty')
    if bool(getattr(track, 'is_frozen', False)):
        raise ValueError('Arrangement placement source track is frozen')
    clip = slot.clip
    if bool(getattr(clip, 'is_recording', False)) or bool(getattr(slot, 'is_triggered', False)):
        raise ValueError('resolve source recording or pending clip launch before placement')
    audio = bool(getattr(clip, 'is_audio_clip', False))
    if audio and (not clip.warping):
        raise ValueError('unwarped placement requires tempo-map duration conversion')
    source = next((row for row in _clip_list(song, track_id, state_version)['clips'] if row['id'] == clip_id))
    timing = _clip_timing(song, track_id, clip_id, state_version)
    for key in ('stateVersion', 'trackId', 'clipId', 'location', 'timeline'):
        timing.pop(key, None)
    placement = _session_arrangement_placement(timing)
    content = {'source': source, 'timing': timing, 'placement': placement, 'startMarker': float(getattr(clip, 'start_marker', clip.loop_start)), 'endMarker': float(getattr(clip, 'end_marker', clip.loop_end)), 'color': getattr(clip, 'color', None)}
    note_count = None
    if audio:
        audio_state = _audio_clip_state(song, track_id, clip_id, state_version)
        for key in ('stateVersion', 'trackId', 'clipId', 'location', 'timeline'):
            audio_state.pop(key, None)
        content['audio'] = audio_state
    else:
        notes = list(clip.get_all_notes_extended())
        if len(notes) > 4096:
            raise ValueError('Arrangement placement supports at most 4096 source MIDI notes')
        content['notes'] = sorted([_cross._midi_note_record(note) for note in notes], key=lambda note: note['noteId'])
        note_count = len(notes)
    if len(track.arrangement_clips) > 4096:
        raise ValueError('Arrangement placement supports at most 4096 existing clips per track')
    if _arrangement_source_song != song:
        _arrangement_source_song = song
        _arrangement_source_identities.clear()
    (key, identity) = ((track_id, clip_id), (track, slot, clip))
    cached = _arrangement_source_identities.get(key)
    if cached is None or cached[0] != identity:
        if key not in _arrangement_source_identities and len(_arrangement_source_identities) >= 64:
            del _arrangement_source_identities[next(iter(_arrangement_source_identities))]
        cached = (identity, str(uuid.uuid4()))
        _arrangement_source_identities[key] = cached
    digest = hashlib.sha256(json.dumps(content, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()
    return {'stateVersion': state_version, 'trackId': track_id, 'clipId': clip_id, 'source': source, 'placement': placement, 'beforeArrangement': _arrangement_clips(song, track_id, state_version)['clips'], 'sourceGuard': {'identityToken': cached[1], 'contentSha256': digest, 'type': 'audio' if audio else 'midi', 'noteCount': note_count}}

def _set_clip_slot_stop_button(song, params, state_version):
    if type(params.get('expectedStateVersion')) is not int or params['expectedStateVersion'] != state_version:
        raise ValueError('stop-button state version changed')
    value = params.get('hasStopButton')
    if type(value) is not bool:
        raise ValueError('hasStopButton must be boolean')
    (track, index, slot) = _clip_slot(song, params['trackId'], params['clipId'])
    if params.get('sceneId') != f'scene-{index}':
        raise ValueError('sceneId does not match the target slot')
    before = _cross._scene_launch_context(song, params, state_version)
    if before != params.get('before'):
        raise ValueError('stop-button context changed; review a fresh plan')
    row = next((item for item in before['tracks'] if item['id'] == params['trackId']))
    if row['isGroup'] or row['slot']['hasClip']:
        raise ValueError('stop-button edits require an empty ordinary track slot')
    previous = row['slot']['hasStopButton']
    if type(previous) is not bool:
        raise ValueError('native stop button is unavailable')
    recording = before['recording']
    if row['frozen'] or row['slot']['isTriggered'] is not False or row['firedSlotIndex'] >= 0 or recording['arrangement']['record'] or recording['session']['record'] or any(((item['playingClip'] or {}).get('isRecording') or (item['slot']['clip'] or {}).get('isRecording') for item in before['tracks'])):
        raise ValueError('resolve frozen tracks, recording and pending target launches before editing the stop button')
    if previous == value:
        raise ValueError('stop button already has the requested value')

    def owned(context):
        return context['identityToken'] == before['identityToken'] and (not slot.has_clip)
    with _undo_step(song):
        try:
            slot.has_stop_button = value
            after = _cross._scene_launch_context(song, params, state_version + 1)
            if not owned(after):
                raise RuntimeError('stop-button ownership is unconfirmed')
            if bool(slot.has_stop_button) != value:
                raise RuntimeError('stop-button readback mismatch')
        except Exception as error:
            try:
                current = _cross._scene_launch_context(song, params, state_version)
                confirmed = owned(current)
            except Exception:
                confirmed = False
            if not confirmed:
                raise RuntimeError(f'stop-button edit failed: {error}; rollback skipped because ownership is unconfirmed; inspect the slot') from error
            try:
                if bool(slot.has_stop_button) != previous:
                    slot.has_stop_button = previous
                restored = _cross._scene_launch_context(song, params, state_version)
                if not owned(restored) or bool(slot.has_stop_button) != previous:
                    raise RuntimeError('original stop button was not restored')
            except Exception as rollback_error:
                raise RuntimeError(f'stop-button edit failed: {error}; rollback failed: {rollback_error}') from error
            raise
    return {'stateVersion': state_version + 1, 'trackId': params['trackId'], 'clipId': params['clipId'], 'sceneId': params['sceneId'], 'hasStopButton': bool(slot.has_stop_button), 'verified': True, 'sceneContext': after, 'limitation': 'Stop-button readback only. Does not launch, stop playback or prove armed-empty recording behavior; inspect the entire row before launching.'}

def _midi_clip_notes_extended(song, params, state_version):
    (clip, timeline) = _midi_clip(song, params['trackId'], params['clipId'])
    location = 'arrangement' if timeline is not None else 'session'
    notes = list(clip.get_all_notes_extended())
    return {'stateVersion': state_version, 'trackId': params['trackId'], 'clipId': params['clipId'], 'location': location, 'timeline': timeline, 'lengthBeats': float(clip.length), 'notes': [_cross._midi_note_record(note) for note in notes]}
