"""Live mixer helpers."""

try:
    from .live_helpers import _device, _device_owner, _enum_record, _track
except ImportError:
    from live_helpers import _device, _device_owner, _enum_record, _track

class _CrossHelpers:
    # live_helpers re-exports this module, so cross-family names load at call time.
    def __getattr__(self, name):
        try:
            from . import live_helpers
        except ImportError:
            import live_helpers
        return getattr(live_helpers, name)

_cross = _CrossHelpers()

def _send_records(song, track):
    return [{'id': f'send-{i}', 'returnTrackId': f'return-{i}', 'name': song.return_tracks[i].name, 'value': send.value, 'min': send.min, 'max': send.max} for (i, send) in enumerate(track.mixer_device.sends)]

def _routing_option(option):
    name = str(getattr(option, 'display_name', option))
    identifier = getattr(option, 'identifier', None)
    return {'id': str(identifier) if isinstance(identifier, (str, int, float)) else name, 'name': name}

def _routing_id(option):
    return _routing_option(option)['id']

def _current_routing_option(current, available):
    current_record = _routing_option(current)
    identifier_matches = [option for option in available if _routing_option(option)['id'] == current_record['id']]
    if len(identifier_matches) == 1:
        return _routing_option(identifier_matches[0])
    aliases = {current_record['name']}
    if current_record['name'].startswith('Ext: '):
        aliases.add(current_record['name'].removeprefix('Ext: '))
    if current_record['name'] == 'Master':
        aliases.add('Main')
    if current_record['name'] == '':
        aliases.add('All Channels')
    label_matches = [option for option in available if _routing_option(option)['name'] in aliases]
    if len(label_matches) > 1:
        raise ValueError('ambiguous current routing label')
    return _routing_option(label_matches[0] if label_matches else current)

def _device_sidechain_routing(song, track_id, device_id, state_version):
    (_, _, device) = _device(song, track_id, device_id)
    supported = all((hasattr(device, attribute) for attribute in ('available_input_routing_types', 'available_input_routing_channels', 'input_routing_type', 'input_routing_channel')))
    return {'stateVersion': state_version, 'trackId': track_id, 'deviceId': device_id, 'device': _cross._device_record(device, device_id), 'sidechain': {'supported': supported, 'type': _routing_option(device.input_routing_type) if supported else None, 'channel': _routing_option(device.input_routing_channel) if supported else None, 'availableTypes': [_routing_option(option) for option in device.available_input_routing_types] if supported else [], 'availableChannels': [_routing_option(option) for option in device.available_input_routing_channels] if supported else []}}

def _track_routing(song, track_id, state_version):
    (_, track) = _track(song, track_id)
    input_types = list(track.available_input_routing_types)
    input_channels = list(track.available_input_routing_channels)
    output_types = list(track.available_output_routing_types)
    output_channels = list(track.available_output_routing_channels)
    return {'stateVersion': state_version, 'trackId': track_id, 'input': {'type': _current_routing_option(getattr(track, 'input_routing_type') if hasattr(track, 'input_routing_type') else track.current_input_routing, input_types), 'channel': _current_routing_option(getattr(track, 'input_routing_channel') if hasattr(track, 'input_routing_channel') else track.current_input_sub_routing, input_channels), 'availableTypes': [_routing_option(option) for option in input_types], 'availableChannels': [_routing_option(option) for option in input_channels]}, 'output': {'type': _current_routing_option(getattr(track, 'output_routing_type') if hasattr(track, 'output_routing_type') else track.current_output_routing, output_types), 'channel': _current_routing_option(getattr(track, 'output_routing_channel') if hasattr(track, 'output_routing_channel') else track.current_output_sub_routing, output_channels), 'availableTypes': [_routing_option(option) for option in output_types], 'availableChannels': [_routing_option(option) for option in output_channels]}, 'monitoring': None if bool(getattr(track, 'is_foldable', False)) else _enum_record(track.current_monitoring_state, ('in', 'auto', 'off'))}

def _track_midi_routing(song, track_id, state_version):
    (_, track) = _track(song, track_id)
    midi_map = getattr(track, 'midi_map', None)
    supported = midi_map is not None and all((hasattr(midi_map, attribute) for attribute in ('in_note', 'out_note', 'in_scale', 'out_scale')))
    return {'stateVersion': state_version, 'trackId': track_id, 'midiRouting': {'supported': supported, 'inNote': int(midi_map.in_note) if supported else None, 'outNote': int(midi_map.out_note) if supported else None, 'inScale': bool(midi_map.in_scale) if supported else None, 'outScale': bool(midi_map.out_scale) if supported else None}}

def _value_record(parameter):
    return {'value': parameter.value, 'min': parameter.min, 'max': parameter.max}

def _pan_record(mixer):
    try:
        from .panning import mode_record
    except ImportError:
        from panning import mode_record
    return {**_value_record(mixer.panning), 'panningMode': mode_record(mixer)}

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
        (song, owner_id, owner) = pan_owner
        if _device_owner(song, owner_id)[1] != owner or owner.mixer_device != mixer:
            raise ValueError('pan write refused: native owner or mixer changed')
    _require_stereo_pan(mixer)
    if write is None:
        mixer.panning.value = value
    else:
        if pan_owner is None:
            raise ValueError('pan rollback requires native ownership binding')
        write(mixer.panning, 'value', value, (*pan_owner, mixer, mixer.panning))

def _restore_mixer_journal_entry(entry):
    (target, attribute, previous) = entry[:3]
    if len(entry) == 4:
        (song, owner_id, owner, mixer, parameter) = entry[3]
        (_, current_owner) = _device_owner(song, owner_id)
        if current_owner != owner or owner.mixer_device != mixer or mixer.panning != parameter or (target != parameter):
            raise ValueError('pan restoration skipped: native owner, mixer or parameter changed')
        _write_stereo_pan(mixer, previous)
    else:
        setattr(target, attribute, previous)

def _return_routing(song, return_id, state_version):
    if not isinstance(return_id, str) or not return_id.startswith('return-'):
        raise ValueError('canonical Return Track ID required')
    (_, track) = _device_owner(song, return_id)
    supported = all((hasattr(track, name) for name in ('output_routing_type', 'output_routing_channel', 'available_output_routing_types', 'available_output_routing_channels')))
    legacy = not supported and all((hasattr(track, name) for name in ('current_output_routing', 'current_output_sub_routing', 'available_output_routing_types', 'available_output_routing_channels')))
    supported = supported or legacy
    types = list(track.available_output_routing_types) if supported else []
    channels = list(track.available_output_routing_channels) if supported else []
    if len(types) > 512 or len(channels) > 512:
        raise ValueError('Return routing supports at most 512 choices per field')
    return {'stateVersion': state_version, 'returnTrackId': return_id, 'name': str(track.name), 'output': {'supported': supported, 'type': _current_routing_option(getattr(track, 'output_routing_type') if hasattr(track, 'output_routing_type') else track.current_output_routing, types) if legacy else _routing_option(track.output_routing_type) if supported else None, 'channel': _current_routing_option(getattr(track, 'output_routing_channel') if hasattr(track, 'output_routing_channel') else track.current_output_sub_routing, channels) if legacy else _routing_option(track.output_routing_channel) if supported else None, 'availableTypes': [_routing_option(option) for option in types], 'availableChannels': [_routing_option(option) for option in channels]}}

def _master_output_routing(master):
    attribute = 'output_routing_channel' if hasattr(master, 'output_routing_channel') else 'current_output_sub_routing'
    supported = hasattr(master, attribute) and hasattr(master, 'available_output_routing_channels')
    choices = tuple(master.available_output_routing_channels) if supported else ()
    return {'supported': supported, 'channel': _routing_option(getattr(master, attribute)) if supported else None, 'availableChannels': [_routing_option(option) for option in choices]}

def _return_mixer_record(track, index):
    try:
        from .track_volume import volume_record
    except ImportError:
        from track_volume import volume_record
    return {'id': f'return-{index}', 'name': track.name, 'volume': volume_record(track.mixer_device.volume), 'pan': _pan_record(track.mixer_device), 'mute': bool(track.mute), 'solo': bool(track.solo), 'devices': [_cross._device_tree(device, f'return-{index}:device-{device_index}') for (device_index, device) in enumerate(getattr(track, 'devices', ()))]}

def _set_mixer(song, state_version):
    try:
        from .track_volume import volume_record
    except ImportError:
        from track_volume import volume_record
    mixer = song.master_track.mixer_device
    master = song.master_track
    return {'stateVersion': state_version, 'master': {'volume': volume_record(mixer.volume), 'pan': _pan_record(mixer), 'cueVolume': _value_record(mixer.cue_volume), 'crossfader': _value_record(mixer.crossfader), 'outputRouting': _master_output_routing(master)}, 'returns': [_return_mixer_record(track, index) for (index, track) in enumerate(song.return_tracks)]}
