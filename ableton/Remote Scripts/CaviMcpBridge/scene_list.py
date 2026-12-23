"""Read-only scene listing."""
try:
    from .live_helpers import _scene_record
except ImportError:
    from live_helpers import _scene_record


def read(song, state_version):
    return {"stateVersion": state_version, "scenes": [_scene_record(scene, index) for index, scene in enumerate(song.scenes)]}
