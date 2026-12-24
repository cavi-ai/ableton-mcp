"""Read-only transport play, metronome, and count-in context."""
try:
    from .live_helpers import COUNT_IN_DURATION_NAMES
    from .live_helpers import _enum_record
except ImportError:
    from live_helpers import COUNT_IN_DURATION_NAMES
    from live_helpers import _enum_record


def read(song, state_version):
    return {
        "stateVersion": state_version, "isPlaying": bool(song.is_playing),
        "metronome": bool(song.metronome),
        "countInDuration": _enum_record(song.count_in_duration, COUNT_IN_DURATION_NAMES),
    }

# Bridge dispatch for this domain.
def dispatch(song, request, method, params, state_version, application, fingerprint):
    return read(song, state_version)
