"""Read-only ordinary track listing."""
try:
    from .bridge import _track_record
except ImportError:
    from bridge import _track_record


def read(song, state_version):
    return {"stateVersion": state_version, "tracks": [_track_record(song, track, i) for i, track in enumerate(song.tracks)]}
