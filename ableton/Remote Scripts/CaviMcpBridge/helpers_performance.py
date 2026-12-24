"""Live performance helpers."""
import math
import os
import uuid

try:
    from .live_helpers import CLIP_QUANTIZATION_NAMES, _clip_reference, _device, _enum_record, _set_fingerprint, _track, _transport_context
except ImportError:
    from live_helpers import CLIP_QUANTIZATION_NAMES, _clip_reference, _device, _enum_record, _set_fingerprint, _track, _transport_context

class _CrossHelpers:
    # live_helpers re-exports this module, so cross-family names load at call time.
    def __getattr__(self, name):
        try:
            from . import live_helpers
        except ImportError:
            import live_helpers
        return getattr(live_helpers, name)

_cross = _CrossHelpers()

_groove_removal_song = None
_groove_removal_identities = {}

def _clip_groove_removal_context(song, params, state_version, application):
    global _groove_removal_song
    (_, track) = _track(song, params['trackId'])
    (clip, _) = _clip_reference(song, params['trackId'], params['clipId'])
    if bool(song.record_mode) or bool(song.session_record) or bool(getattr(clip, 'is_recording', False)):
        raise ValueError('groove removal is unavailable during recording')
    if bool(getattr(track, 'is_frozen', True)) or bool(getattr(clip, 'is_triggered', False)):
        raise ValueError('groove removal requires an unfrozen clip without a pending launch')
    if not callable(getattr(getattr(application, 'view', None), 'show_view', None)):
        raise ValueError('native Clip View is unavailable')
    if not getattr(song, 'file_path', None):
        raise ValueError('groove removal requires a saved Set')
    if not clip.name:
        raise ValueError('groove removal requires a unique clip name')
    same_name = 0
    visited = 0
    for owner in song.tracks:
        clips = [slot.clip for slot in owner.clip_slots if slot.has_clip]
        if not bool(getattr(owner, 'is_foldable', False)):
            clips.extend(getattr(owner, 'arrangement_clips', ()))
        for current in clips:
            visited += 1
            if visited > 16384:
                raise ValueError('groove removal clip identity scan exceeds its bound')
            if current.name == clip.name:
                same_name += 1
    if same_name != 1:
        raise ValueError('groove removal requires a unique clip name across the Set')
    try:
        from .clip_groove import context as groove_context
    except ImportError:
        from clip_groove import context as groove_context
    context = groove_context(song, params, state_version)
    if context['timing']['grooveId'] is None:
        raise ValueError('clip has no assigned native groove')
    if _groove_removal_song != song:
        _groove_removal_song = song
        _groove_removal_identities.clear()
    key = (params['trackId'], params['clipId'])
    identity = (track, clip, clip.groove, tuple(_cross._grooves(song)))
    cached = _groove_removal_identities.get(key)
    if cached is None or cached[0] != identity:
        if key not in _groove_removal_identities and len(_groove_removal_identities) >= 64:
            del _groove_removal_identities[next(iter(_groove_removal_identities))]
        cached = (identity, str(uuid.uuid4()))
        _groove_removal_identities[key] = cached
    return {'stateVersion': state_version, 'identityToken': cached[1], 'setFingerprint': _set_fingerprint(song), 'filePath': song.file_path, 'scriptDirectory': os.path.realpath(os.path.dirname(__file__)), 'clip': context}

def _looper_performance_context(song, track_id, device_id, state_version):
    (_, _, device) = _device(song, track_id, device_id)
    if device.class_name != 'Looper':
        raise ValueError('device is not a native Looper')
    parameters = [_cross._parameter_record(parameter, index) for (index, parameter) in enumerate(device.parameters)]
    controls = {}
    for name in ('State', 'Quantization', 'Monitor', 'Song Control', 'Tempo Control'):
        matches = [parameter for parameter in parameters if parameter['originalName'] == name]
        if len(matches) != 1:
            raise ValueError(f'native Looper {name} control is unavailable or ambiguous')
        controls[name] = matches[0]
    return {'stateVersion': state_version, 'trackId': track_id, 'deviceId': device_id, 'device': _cross._device_record(device, device_id), 'parameters': parameters, 'controls': controls, 'routing': _cross._track_routing(song, track_id, state_version), 'transport': _transport_context(song, state_version), 'globalLaunchQuantization': _enum_record(song.clip_trigger_quantization, CLIP_QUANTIZATION_NAMES)}

def _beat_repeat_performance_context(song, track_id, device_id, state_version):
    (_, _, device) = _device(song, track_id, device_id)
    if device.class_name != 'BeatRepeat':
        raise ValueError('device is not a native Beat Repeat')
    parameters = [_cross._parameter_record(parameter, index) for (index, parameter) in enumerate(device.parameters)]
    controls = {}
    for name in ('Repeat', 'Grid', 'Interval', 'Block Triplets', 'Mix Type'):
        matches = [parameter for parameter in parameters if parameter['originalName'] == name]
        if len(matches) == 1:
            controls[name] = matches[0]
        elif name in ('Repeat', 'Grid'):
            raise ValueError(f'native Beat Repeat {name} control is unavailable or ambiguous')
    grid = controls['Grid']
    (low, high) = (grid['min'], grid['max'])
    if not grid['enabled'] or not math.isfinite(low) or (not math.isfinite(high)) or (not float(low).is_integer()) or (not float(high).is_integer()) or (low < 0) or (high < low) or (high - low > 31):
        raise ValueError('native Beat Repeat Grid cannot be enumerated safely')
    grid_parameter = device.parameters[int(grid['id'].removeprefix('parameter-'))]
    try:
        grid_choices = [{'value': value, 'displayValue': grid_parameter.str_for_value(value)} for value in range(int(low), int(high) + 1)]
    except Exception as error:
        raise ValueError('native Beat Repeat Grid display mapping failed') from error
    interval_choices = []
    interval = controls.get('Interval')
    if interval is not None:
        (low, high) = (interval['min'], interval['max'])
        if not interval['enabled'] or not math.isfinite(low) or (not math.isfinite(high)) or (not float(low).is_integer()) or (not float(high).is_integer()) or (low < 0) or (high < low) or (high - low > 31):
            raise ValueError('native Beat Repeat Interval cannot be enumerated safely')
        interval_parameter = device.parameters[int(interval['id'].removeprefix('parameter-'))]
        try:
            interval_choices = [{'value': value, 'displayValue': interval_parameter.str_for_value(value)} for value in range(int(low), int(high) + 1)]
        except Exception as error:
            raise ValueError('native Beat Repeat Interval display mapping failed') from error
    return {'stateVersion': state_version, 'trackId': track_id, 'deviceId': device_id, 'device': _cross._device_record(device, device_id), 'parameters': parameters, 'controls': controls, 'gridChoices': grid_choices, 'intervalChoices': interval_choices, 'routing': _cross._track_routing(song, track_id, state_version), 'transport': _transport_context(song, state_version), 'globalLaunchQuantization': _enum_record(song.clip_trigger_quantization, CLIP_QUANTIZATION_NAMES)}
