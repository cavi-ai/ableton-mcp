"""Live device helpers."""
import math
import uuid

try:
    from .live_helpers import _device_type
except ImportError:
    from live_helpers import _device_type

_parameter_edit_song = None
_parameter_edit_identities = {}

def _parameter_edit_context(song, params, device):
    global _parameter_edit_song
    if _parameter_edit_song != song:
        _parameter_edit_song = song
        _parameter_edit_identities.clear()
    key = (params['trackId'], params['deviceId'])
    identity = (device, tuple(device.parameters))
    cached = _parameter_edit_identities.get(key)
    if cached is None or cached[0] != identity:
        if key not in _parameter_edit_identities and len(_parameter_edit_identities) >= 64:
            del _parameter_edit_identities[next(iter(_parameter_edit_identities))]
        cached = (identity, str(uuid.uuid4()))
        _parameter_edit_identities[key] = cached
    return {'identityToken': cached[1], 'deviceClass': device.class_name}

def _parameter_automation_state(parameter):
    state = getattr(parameter, 'automation_state', None)
    if state is None:
        return None
    value = int(state)
    return {'value': value, 'name': ('none', 'playing', 'overridden')[value] if 0 <= value <= 2 else 'unknown'}

def _parameter_record(parameter, index, include_native_choice_labels=False):
    record = {'id': f'parameter-{index}', 'name': parameter.name, 'originalName': parameter.original_name, 'min': parameter.min, 'max': parameter.max, 'value': parameter.value, 'displayValue': parameter.str_for_value(parameter.value), 'enabled': parameter.is_enabled, 'automationState': _parameter_automation_state(parameter), 'quantized': parameter.is_quantized, 'valueItems': list(parameter.value_items) if parameter.is_quantized else []}
    (low, high) = (parameter.min, parameter.max)
    if include_native_choice_labels and parameter.is_quantized and (not record['valueItems']) and math.isfinite(low) and math.isfinite(high) and float(low).is_integer() and float(high).is_integer() and (0 <= high - low <= 31):
        try:
            record['nativeChoiceLabels'] = [{'value': value, 'displayValue': parameter.str_for_value(value)} for value in range(int(low), int(high) + 1)]
        except Exception:
            pass
    return record

def _device_record(device, device_id):
    sample = getattr(device, 'sample', None)
    return {'id': device_id, 'name': device.name, 'className': device.class_name, 'classDisplayName': device.class_display_name, 'type': _device_type(device), 'active': bool(device.is_active), 'canHaveChains': bool(device.can_have_chains), 'canHaveDrumPads': bool(device.can_have_drum_pads), 'sampleSource': {'path': sample.file_path} if sample is not None else None, 'multiSampleMode': bool(device.multi_sample_mode) if hasattr(device, 'multi_sample_mode') else None}

def _chain_mixer(chain, audio=True):
    mixer = getattr(chain, 'mixer_device', None) if audio else None

    def parameter_state(name):
        parameter = getattr(mixer, name, None)
        return None if parameter is None else {'value': float(parameter.value), 'min': float(parameter.min), 'max': float(parameter.max), 'enabled': bool(parameter.is_enabled)}
    return {'volume': parameter_state('volume'), 'pan': parameter_state('panning'), 'sends': [{'index': index, 'value': float(send.value), 'min': float(send.min), 'max': float(send.max), 'enabled': bool(send.is_enabled)} for (index, send) in enumerate(getattr(mixer, 'sends', ()))], 'mute': bool(chain.mute) if hasattr(chain, 'mute') else None, 'solo': bool(chain.solo) if hasattr(chain, 'solo') else None}

def _device_tree(device, device_id):
    record = _device_record(device, device_id)
    if device.can_have_chains and all((hasattr(device, field) for field in ('has_macro_mappings', 'visible_macro_count', 'variation_count', 'selected_variation_index'))):
        record['rackMacros'] = {'hasMappings': bool(device.has_macro_mappings), 'visibleCount': int(device.visible_macro_count), 'variationCount': int(device.variation_count), 'selectedVariationIndex': int(device.selected_variation_index)}
        count = int(device.visible_macro_count)
        parameters = device.parameters
        if len(parameters) > count and all((parameters[index + 1].original_name == f'Macro {index + 1}' for index in range(count))):
            record['rackMacros']['controls'] = [{'macroIndex': index, 'name': str(parameters[index + 1].name)} for index in range(count)]
        if hasattr(device, 'macro_mappings'):
            record['rackMacros']['mappings'] = [{'macroIndex': int(mapping.index), 'targetPath': str(mapping.path), 'parameterName': str(mapping.parameter.name), 'parameterOriginalName': str(mapping.parameter.original_name), 'parameterMin': float(mapping.parameter.min), 'parameterMax': float(mapping.parameter.max), 'parameterQuantized': bool(mapping.parameter.is_quantized), 'min': float(mapping.mapping_min), 'max': float(mapping.mapping_max), 'minDisplay': str(mapping.mapping_min_string), 'maxDisplay': str(mapping.mapping_max_string)} for mapping in device.macro_mappings]
    chains = []
    chain_ids = []
    if device.can_have_chains:
        for (chain_index, chain) in enumerate(device.chains):
            chain_id = f'{device_id}/chain-{chain_index}'
            chain_ids.append((chain, chain_id))
            chains.append({'id': chain_id, 'name': chain.name, 'apiSupport': {'deleteDevice': callable(getattr(chain, 'delete_device', None))}, 'mixer': _chain_mixer(chain, audio=record['className'] != 'MidiEffectGroupDevice'), 'noteRouting': {'inputNote': getattr(chain, 'in_note', None), 'outputNote': getattr(chain, 'out_note', None)}, 'devices': [_device_tree(child, f'{chain_id}/device-{child_index}') for (child_index, child) in enumerate(chain.devices)]})
    record['chains'] = chains
    record['returnChains'] = [{'id': f'{device_id}/return-chain-{index}', 'name': chain.name, 'apiSupport': {'deleteDevice': callable(getattr(chain, 'delete_device', None))}, 'mixer': _chain_mixer(chain), 'devices': [_device_tree(child, f'{device_id}/return-chain-{index}/device-{child_index}') for (child_index, child) in enumerate(chain.devices)]} for (index, chain) in enumerate(getattr(device, 'return_chains', ()))] if device.can_have_chains else []
    record['drumPads'] = []
    if device.can_have_drum_pads:
        record['drumPads'] = [{'note': int(pad.note), 'name': pad.name, 'mute': bool(pad.mute), 'solo': bool(pad.solo), 'chainIds': [chain_id for chain in pad.chains for (candidate, chain_id) in chain_ids if chain == candidate]} for pad in device.drum_pads if pad.chains]
    return record
