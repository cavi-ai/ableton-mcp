"""Read-only scene listing."""
try:
    from .bridge import _scene_record
except ImportError:
    from bridge import _scene_record


def read(song, state_version):
    return {"stateVersion": state_version, "scenes": [_scene_record(scene, index) for index, scene in enumerate(song.scenes)]}
