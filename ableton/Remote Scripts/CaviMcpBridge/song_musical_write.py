"""Dispatch handlers for song musical write."""

try:
    from .live_helpers import _song_musical_context, _undo_step
except ImportError:
    from live_helpers import _song_musical_context, _undo_step

def handle_set_song_musical_context(song, method, params, state_version, application=None, fingerprint=None):
    if method == "set_song_musical_context":
        if _song_musical_context(song, state_version) != params["before"]:
            raise ValueError("song musical context changed after planning")
        changes = params["changes"]
        writes = []
        def write(attribute, value):
            previous = getattr(song, attribute)
            if previous != value:
                writes.append((attribute, previous))
                setattr(song, attribute, value)
        unchanged_type = lambda value: value
        with _undo_step(song):
            try:
                for section, fields in (
                    ("timeSignature", (("numerator", "signature_numerator", int),
                                       ("denominator", "signature_denominator", int))),
                    ("key", (("rootNote", "root_note", unchanged_type), ("scaleName", "scale_name", unchanged_type),
                             ("scaleMode", "scale_mode", unchanged_type))),
                    ("quantization", (("clipTrigger", "clip_trigger_quantization", int),
                                      ("midiRecording", "midi_recording_quantization", int))),
                    ("groove", (("amount", "groove_amount", float),
                                ("swingAmount", "swing_amount", float))),
                    ("loop", (("enabled", "loop", unchanged_type), ("startBeats", "loop_start", unchanged_type),
                              ("lengthBeats", "loop_length", unchanged_type))),
                ):
                    requested = changes.get(section, {})
                    for source, target, convert in fields:
                        if source in requested:
                            write(target, convert(requested[source]))
            except Exception as error:
                try:
                    for attribute, previous in reversed(writes):
                        setattr(song, attribute, previous)
                except Exception as rollback_error:
                    raise RuntimeError(f"song musical context edit failed: {error}; rollback failed: {rollback_error}; use Live undo") from error
                raise
        return _song_musical_context(song, state_version + 1)

# Bridge dispatch for this domain.
def dispatch(song, request, method, params, state_version, application, fingerprint):
    return handle_set_song_musical_context(song, method, params, state_version, application, fingerprint)
