"""Live snapshot helpers."""
import math
import re

try:
    from .live_helpers import _device_owner, _track
except ImportError:
    from live_helpers import _device_owner, _track

class _CrossHelpers:
    # live_helpers re-exports this module, so cross-family names load at call time.
    def __getattr__(self, name):
        try:
            from . import live_helpers
        except ImportError:
            import live_helpers
        return getattr(live_helpers, name)

_cross = _CrossHelpers()

def _track_state_snapshot(song, track_id, state_version):
    (track_index, track) = _track(song, track_id)
    routing = _cross._track_routing(song, track_id, state_version)
    return {'stateVersion': state_version, 'trackId': track_id, 'track': {**_cross._track_record(song, track, track_index), 'type': _cross._track_type(track)}, 'mixer': {'volume': _cross._value_record(track.mixer_device.volume), 'pan': _cross._pan_record(track.mixer_device), 'mute': bool(track.mute), 'solo': bool(track.solo), 'sends': _cross._send_records(song, track)}, 'routing': {'input': routing['input'], 'output': routing['output'], 'monitoring': routing['monitoring']}, 'devices': [_snapshot_device(device, f'{track_id}:device-{index}') for (index, device) in enumerate(track.devices)]}

def _persisted_track_state(record, format_name=None):
    chain_format = format_name.replace('cavi-track-state', 'cavi-device-chain') if format_name else None
    device_chain = _persisted_device_chain(record, chain_format)
    if format_name is None:
        format_name = device_chain['format'].replace('cavi-device-chain', 'cavi-track-state')
    return {'format': format_name, 'track': {'name': record['track']['name'], 'type': record['track']['type'], 'isGroup': record['track']['isGroup']}, 'mixer': {'volume': record['mixer']['volume']['value'], 'pan': record['mixer']['pan']['value'], 'mute': record['mixer']['mute'], 'solo': record['mixer']['solo'], 'sends': [{'id': item['id'], 'name': item['name'], 'value': item['value']} for item in record['mixer']['sends']]}, 'routing': {'inputTypeId': record['routing']['input']['type']['id'], 'inputChannelId': record['routing']['input']['channel']['id'], 'outputTypeId': record['routing']['output']['type']['id'], 'outputChannelId': record['routing']['output']['channel']['id'], 'monitoring': record['routing']['monitoring']['value'] if record['routing']['monitoring'] else None}, 'devices': device_chain['devices']}

def _device_chain_snapshot(song, owner_id, state_version):
    (owner_id, owner) = _device_owner(song, owner_id)
    return {'stateVersion': state_version, 'trackId': owner_id, **({'ownerMixer': {'volume': _cross._value_record(owner.mixer_device.volume), 'pan': _cross._pan_record(owner.mixer_device), 'mute': bool(owner.mute), 'solo': bool(owner.solo)}} if owner_id.startswith('return-') else {}), **({'ownerMixer': {'volume': _cross._value_record(owner.mixer_device.volume), 'pan': _cross._pan_record(owner.mixer_device), 'cueVolume': _cross._value_record(owner.mixer_device.cue_volume), 'crossfader': _cross._value_record(owner.mixer_device.crossfader), 'outputRouting': _cross._set_mixer(song, state_version)['master']['outputRouting']}} if owner_id == 'master' else {}), 'devices': [_snapshot_device(device, f'{owner_id}:device-{index}') for (index, device) in enumerate(owner.devices)]}

def _snapshot_device(device, device_id):
    record = {**_cross._device_record(device, device_id), 'parameters': [_cross._parameter_record(parameter, index) for (index, parameter) in enumerate(device.parameters)]}
    if device.can_have_drum_pads:
        record['drumPads'] = [{'note': int(pad.note), 'mute': bool(pad.mute), 'solo': bool(pad.solo)} for pad in device.drum_pads if pad.chains]
    if device.can_have_chains:
        for (key, chains) in (('chains', device.chains), ('returnChains', getattr(device, 'return_chains', ()))):
            prefix = 'chain' if key == 'chains' else 'return-chain'
            record[key] = [{'name': chain.name, 'mixer': _cross._chain_mixer(chain, audio=key == 'returnChains' or device.class_name != 'MidiEffectGroupDevice'), 'noteRouting': {'inputNote': getattr(chain, 'in_note', None) if key == 'chains' and device.can_have_drum_pads else None, 'outputNote': getattr(chain, 'out_note', None) if key == 'chains' and device.can_have_drum_pads else None}, 'devices': [_snapshot_device(child, f'{device_id}/{prefix}-{chain_index}/device-{child_index}') for (child_index, child) in enumerate(chain.devices)]} for (chain_index, chain) in enumerate(chains)]
    return record

def _persisted_device_chain(record, format_name=None):

    def has_drum_pads(device):
        return bool(device.get('drumPads')) or any((has_drum_pads(child) for key in ('chains', 'returnChains') for chain in device.get(key, ()) for child in chain['devices']))

    def has_chain_controls(device):
        for key in ('chains', 'returnChains'):
            for chain in device.get(key, ()):
                (mixer, routing) = (chain.get('mixer', {}), chain.get('noteRouting', {}))
                if mixer.get('volume') is not None or mixer.get('pan') is not None or mixer.get('sends') or (mixer.get('mute') is not None) or (mixer.get('solo') is not None) or (routing.get('inputNote') is not None) or (routing.get('outputNote') is not None) or any((has_chain_controls(child) for child in chain['devices'])):
                    return True
        return False
    if format_name is None:
        format_name = 'cavi-device-chain-v6' if record['trackId'] == 'master' else 'cavi-device-chain-v5' if 'ownerMixer' in record else 'cavi-device-chain-v4' if any((has_drum_pads(device) for device in record['devices'])) else 'cavi-device-chain-v3' if any((has_chain_controls(device) for device in record['devices'])) else 'cavi-device-chain-v2' if any(('chains' in device for device in record['devices'])) else 'cavi-device-chain-v1'

    def persisted_device(device):
        result = {'name': device['name'], 'className': device['className'], 'type': device['type'], 'parameters': [{'originalName': parameter['originalName'], 'min': parameter['min'], 'max': parameter['max'], 'quantized': parameter['quantized'], 'valueItems': parameter['valueItems'], 'value': parameter['value']} for parameter in device['parameters']]}
        if format_name != 'cavi-device-chain-v1':
            for key in ('chains', 'returnChains'):
                if key in device:
                    chains = []
                    for chain in device[key]:
                        saved = {'name': chain['name'], 'devices': [persisted_device(child) for child in chain['devices']]}
                        if format_name in ('cavi-device-chain-v3', 'cavi-device-chain-v4', 'cavi-device-chain-v5', 'cavi-device-chain-v6'):
                            mixer = chain['mixer']
                            saved['mixer'] = {'volume': mixer['volume']['value'] if mixer['volume'] else None, 'pan': mixer['pan']['value'] if mixer['pan'] else None, 'sends': [send['value'] for send in mixer['sends']], 'mute': mixer['mute'], 'solo': mixer['solo']}
                            saved['noteRouting'] = dict(chain['noteRouting'])
                        chains.append(saved)
                    result[key] = chains
        if format_name in ('cavi-device-chain-v4', 'cavi-device-chain-v5', 'cavi-device-chain-v6') and 'drumPads' in device:
            result['drumPads'] = [dict(pad) for pad in device['drumPads']]
        return result
    return {'format': format_name, **({'ownerMixer': {'volume': record['ownerMixer']['volume']['value'], 'pan': record['ownerMixer']['pan']['value'], 'mute': record['ownerMixer']['mute'], 'solo': record['ownerMixer']['solo']}} if format_name == 'cavi-device-chain-v5' else {}), **({'ownerMixer': {'volume': record['ownerMixer']['volume']['value'], 'pan': record['ownerMixer']['pan']['value'], 'cueVolume': record['ownerMixer']['cueVolume']['value'], 'crossfader': record['ownerMixer']['crossfader']['value'], 'outputChannelId': record['ownerMixer']['outputRouting']['channel']['id'] if record['ownerMixer']['outputRouting']['supported'] else None}} if format_name == 'cavi-device-chain-v6' else {}), 'devices': [persisted_device(device) for device in record['devices']]}

def _validate_snapshot_chain_controls(saved, native):
    (saved_mixer, native_mixer) = (saved.get('mixer'), native.get('mixer'))
    (saved_routing, native_routing) = (saved.get('noteRouting'), native.get('noteRouting'))
    if not isinstance(saved_mixer, dict) or not isinstance(saved_routing, dict) or native_mixer is None or (native_routing is None):
        raise ValueError('device chain control layout mismatch')
    for key in ('volume', 'pan'):
        (value, bounds) = (saved_mixer.get(key), native_mixer[key])
        if bounds is None:
            if value is not None:
                raise ValueError('device chain control layout mismatch')
        elif type(value) not in (int, float) or not math.isfinite(value) or (not bounds['min'] <= value <= bounds['max']) or (value != bounds['value'] and (not bounds['enabled'])):
            raise ValueError('device chain control outside native range')
    sends = saved_mixer.get('sends')
    if not isinstance(sends, list) or len(sends) != len(native_mixer['sends']):
        raise ValueError('device chain send layout mismatch')
    for (value, bounds) in zip(sends, native_mixer['sends']):
        if type(value) not in (int, float) or not math.isfinite(value) or (not bounds['min'] <= value <= bounds['max']) or (value != bounds['value'] and (not bounds['enabled'])):
            raise ValueError('device chain send outside native range')
    for key in ('solo', 'mute'):
        (value, observed) = (saved_mixer.get(key), native_mixer[key])
        if observed is None and value is not None or (observed is not None and type(value) is not bool):
            raise ValueError('device chain control layout mismatch')
    for key in ('inputNote', 'outputNote'):
        (value, observed) = (saved_routing.get(key), native_routing[key])
        if observed is None and value is not None or (observed is not None and (type(value) is not int or not 0 <= value <= 127)):
            raise ValueError('device chain note routing outside native range')

def _apply_snapshot_chain_controls(chain, saved, write):
    mixer = saved['mixer']
    for (key, attribute) in (('volume', 'volume'), ('pan', 'panning')):
        if mixer[key] is not None:
            write(getattr(chain.mixer_device, attribute), 'value', mixer[key])
    for (send, value) in zip(getattr(getattr(chain, 'mixer_device', None), 'sends', ()), mixer['sends']):
        write(send, 'value', value)
    for key in ('solo', 'mute'):
        if mixer[key] is not None:
            write(chain, key, mixer[key])
    for (key, attribute) in (('inputNote', 'in_note'), ('outputNote', 'out_note')):
        if saved['noteRouting'][key] is not None:
            write(chain, attribute, saved['noteRouting'][key])

def _validate_snapshot_drum_pads(saved, native):
    (expected, observed) = (saved.get('drumPads'), native.get('drumPads'))
    if observed is None:
        if expected is not None:
            raise ValueError('drum pad topology mismatch')
        return
    if not isinstance(expected, list) or len(expected) != len(observed):
        raise ValueError('drum pad topology mismatch')
    for (target, current) in zip(expected, observed):
        if type(target.get('note')) is not int or target['note'] != current['note'] or type(target.get('mute')) is not bool or (type(target.get('solo')) is not bool) or (target['mute'] and target['solo']):
            raise ValueError('drum pad state or topology is invalid')

def _apply_snapshot_drum_pads(device, saved, restore):
    if 'drumPads' not in saved:
        return
    pads = [pad for pad in device.drum_pads if pad.chains]
    restore.extend(((pad, bool(pad.solo), bool(pad.mute)) for pad in pads))
    for (pad, target) in zip(pads, saved['drumPads']):
        pad.solo = target['solo']
    for (pad, target) in zip(pads, saved['drumPads']):
        pad.mute = target['mute']

def _restore_snapshot_drum_pads(restore):
    errors = []
    for (attribute, index) in (('solo', 1), ('mute', 2)):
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
    (track, writes, pad_restore, route_previous) = journal
    errors = []
    for entry in reversed(writes):
        try:
            _cross._restore_mixer_journal_entry(entry)
        except Exception as error:
            errors.append(error)
    errors.extend(_restore_snapshot_drum_pads(pad_restore))
    for attribute in ('current_input_routing', 'current_output_routing', 'current_input_sub_routing', 'current_output_sub_routing'):
        if attribute in route_previous:
            try:
                setattr(track, attribute, route_previous[attribute])
            except Exception as error:
                errors.append(error)
    return errors
