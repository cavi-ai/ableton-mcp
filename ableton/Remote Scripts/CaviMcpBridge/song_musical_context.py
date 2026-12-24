"""Read-only song timing, key, quantization, groove, and loop context."""
try:
    from .live_helpers import NOTE_NAMES, RECORD_QUANTIZATION_NAMES, SONG_QUANTIZATION_NAMES
    from .live_helpers import _enum_record, _groove_record, _grooves
except ImportError:
    from live_helpers import NOTE_NAMES, RECORD_QUANTIZATION_NAMES, SONG_QUANTIZATION_NAMES
    from live_helpers import _enum_record, _groove_record, _grooves


def read(song, state_version):
    return {
        "stateVersion": state_version,
        "timeSignature": {"numerator": int(song.signature_numerator), "denominator": int(song.signature_denominator)},
        "key": {
            "rootNote": int(song.root_note), "rootName": NOTE_NAMES[int(song.root_note) % 12],
            "scaleName": song.scale_name, "scaleMode": bool(song.scale_mode),
            "scaleIntervals": [int(interval) for interval in song.scale_intervals],
        },
        "quantization": {
            "clipTrigger": _enum_record(song.clip_trigger_quantization, SONG_QUANTIZATION_NAMES),
            "midiRecording": _enum_record(song.midi_recording_quantization, RECORD_QUANTIZATION_NAMES),
        },
        "groove": {
            "amount": float(song.groove_amount), "swingAmount": float(song.swing_amount),
            "pool": [_groove_record(groove, index) for index, groove in enumerate(_grooves(song))],
        },
        "loop": {
            "enabled": bool(song.loop), "startBeats": float(song.loop_start),
            "lengthBeats": float(song.loop_length),
        },
    }

# Bridge dispatch for this domain.
def dispatch(song, request, method, params, state_version, application, fingerprint):
    return read(song, state_version)
