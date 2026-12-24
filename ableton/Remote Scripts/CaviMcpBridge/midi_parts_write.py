"""Dispatch handlers for midi parts write."""

try:
    from .live_helpers import _duplicate_midi_variations, _midi_variation_context, _musical_parts_context
except ImportError:
    from live_helpers import _duplicate_midi_variations, _midi_variation_context, _musical_parts_context

def handle_analyze_midi_parts(song, method, params, state_version, application=None, fingerprint=None):
    if method == "analyze_midi_parts":
        return _musical_parts_context(song, params, state_version)

def handle_get_midi_clip_variation_context(song, method, params, state_version, application=None, fingerprint=None):
    if method == "get_midi_clip_variation_context":
        return _midi_variation_context(song, params, state_version)

def handle_duplicate_midi_clip_variations(song, method, params, state_version, application=None, fingerprint=None):
    if method == "duplicate_midi_clip_variations":
        return _duplicate_midi_variations(song, params, state_version)

# Bridge dispatch for this domain.
def _dispatch_0(song, request, method, params, state_version, application, fingerprint):
    return handle_analyze_midi_parts(song, method, params, state_version, application, fingerprint)

def _dispatch_1(song, request, method, params, state_version, application, fingerprint):
    return handle_duplicate_midi_clip_variations(song, method, params, state_version, application, fingerprint)

def _dispatch_2(song, request, method, params, state_version, application, fingerprint):
    return handle_get_midi_clip_variation_context(song, method, params, state_version, application, fingerprint)

def dispatch(song, request, method, params, state_version, application, fingerprint):
    handlers = {
        "analyze_midi_parts": _dispatch_0,
        "duplicate_midi_clip_variations": _dispatch_1,
        "get_midi_clip_variation_context": _dispatch_2,
    }
    return handlers[method](song, request, method, params, state_version, application, fingerprint)
