"""Dispatch handlers for bridge protocol read."""

try:
    from .protocol import BRIDGE_PROTOCOL
except ImportError:
    from protocol import BRIDGE_PROTOCOL

def handle_get_bridge_protocol(song, method, params, state_version, application=None, fingerprint=None):
    if method == "get_bridge_protocol":
        return dict(BRIDGE_PROTOCOL)

# Bridge dispatch for this domain.
def dispatch(song, request, method, params, state_version, application, fingerprint):
    return handle_get_bridge_protocol(song, method, params, state_version, application, fingerprint)
