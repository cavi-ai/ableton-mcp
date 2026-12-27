"""Read-only Live set identity, bridge metadata, and native API support."""
import os

try:
    from .live_helpers import BRIDGE_VERSION, CAPABILITIES
except ImportError:
    from live_helpers import BRIDGE_VERSION, CAPABILITIES


def read(song, state_version, application, fingerprint):
    groove_pool = getattr(song, "groove_pool", None)
    return {"stateVersion": state_version, "setFingerprint": fingerprint, "tempo": song.tempo, "isPlaying": song.is_playing,
            "filePath": getattr(song, "file_path", None), "isDirty": getattr(song, "is_dirty", None),
            "bridgeVersion": BRIDGE_VERSION,
            "scriptDirectory": os.path.realpath(os.path.dirname(__file__)), "capabilities": list(CAPABILITIES),
            "nativeApiSupport": {"groupTracks": callable(getattr(song, "group_tracks", None)),
                                 "ungroupTrack": callable(getattr(song, "ungroup_track", None)),
                                 "groovePoolCreate": groove_pool is not None and callable(getattr(groove_pool, "create_groove", None)),
                                 "openDocument": callable(getattr(application, "open_document", None)),
                                 "saveDocument": callable(getattr(application, "save_document", None)),
                                 "saveDocumentAs": callable(getattr(application, "save_document_as", None))}}

# Bridge dispatch for this domain.
def dispatch(song, request, method, params, state_version, application, fingerprint):
    return read(song, state_version, application, fingerprint)
