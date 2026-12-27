"""Dispatch handlers for transport write."""

try:
    from .live_helpers import _change_value, _transport_context, _transport_recording_context, _undo_step
except ImportError:
    from live_helpers import _change_value, _transport_context, _transport_recording_context, _undo_step

def handle_set_transport_context(song, method, params, state_version, application=None, fingerprint=None):
    if method == "set_transport_context":
        changes = params["changes"]
        if "countInDuration" in changes:
            raise ValueError("count-in is read-only in the native API; use the guarded native UI path")
        if "metronome" in changes:
            song.metronome = bool(_change_value(changes["metronome"]))
        return _transport_context(song, state_version + 1)

def handle_set_transport_recording_context(song, method, params, state_version, application=None, fingerprint=None):
    if method == "set_transport_recording_context":
        changes = params["changes"]
        before = _transport_recording_context(song, state_version)
        if before["isPlaying"] and "currentSongTime" not in changes:
            del before["currentSongTime"]
        if before != params["before"]:
            raise ValueError("transport recording context changed after planning")
        writes = []
        recording_command_applied = False
        def write(attribute, value):
            nonlocal recording_command_applied
            previous = getattr(song, attribute)
            if previous != value:
                writes.append((attribute, previous))
                setattr(song, attribute, value)
                if attribute in ("record_mode", "session_record"):
                    recording_command_applied = True
        with _undo_step(song):
            try:
                for section, fields in (
                    (changes, (("currentSongTime", "current_song_time"), ("metronome", "metronome"),
                               ("automationArm", "session_automation_record"))),
                    (changes.get("arrangement", {}), (("overdub", "arrangement_overdub"),
                                                       ("punchIn", "punch_in"), ("punchOut", "punch_out"),
                                                       ("backToArranger", "back_to_arranger"))),
                    (changes.get("session", {}), (("overdub", "overdub"),)),
                    (changes.get("arrangement", {}), (("record", "record_mode"),)),
                    (changes.get("session", {}), (("record", "session_record"),)),
                ):
                    for source, target in fields:
                        if source in section:
                            write(target, section[source])
            except Exception as error:
                try:
                    for attribute, previous in reversed(writes):
                        setattr(song, attribute, previous)
                except Exception as rollback_error:
                    raise RuntimeError(f"transport recording edit failed: {error}; rollback failed: {rollback_error}; use Live undo") from error
                if recording_command_applied:
                    raise RuntimeError(f"transport recording edit failed: {error}; recording may have captured content despite control rollback") from error
                raise
        return _transport_recording_context(song, state_version + 1)

def handle_transport_play(song, method, params, state_version, application=None, fingerprint=None):
    if method == "transport_play":
        song.start_playing()
        return {"stateVersion": state_version + 1, "isPlaying": song.is_playing}

def handle_transport_stop(song, method, params, state_version, application=None, fingerprint=None):
    if method == "transport_stop":
        song.stop_playing()
        return {"stateVersion": state_version + 1, "isPlaying": song.is_playing}

def handle_set_tempo(song, method, params, state_version, application=None, fingerprint=None):
    if method == "set_tempo":
        song.tempo = max(20.0, min(999.0, float(params["tempo"])))
        return {"stateVersion": state_version + 1, "tempo": song.tempo}

def handle_panic(song, method, params, state_version, application=None, fingerprint=None):
    if method == "panic":
        song.stop_playing()
        return {"stateVersion": state_version + 1, "isPlaying": song.is_playing}

# Bridge dispatch for this domain.
def _dispatch_0(song, request, method, params, state_version, application, fingerprint):
    return handle_panic(song, method, params, state_version, application, fingerprint)

def _dispatch_1(song, request, method, params, state_version, application, fingerprint):
    return handle_set_tempo(song, method, params, state_version, application, fingerprint)

def _dispatch_2(song, request, method, params, state_version, application, fingerprint):
    return handle_set_transport_context(song, method, params, state_version, application, fingerprint)

def _dispatch_3(song, request, method, params, state_version, application, fingerprint):
    return handle_transport_play(song, method, params, state_version, application, fingerprint)

def _dispatch_4(song, request, method, params, state_version, application, fingerprint):
    return handle_transport_stop(song, method, params, state_version, application, fingerprint)

def _dispatch_5(song, request, method, params, state_version, application, fingerprint):
    return handle_set_transport_recording_context(song, method, params, state_version, application, fingerprint)

def dispatch(song, request, method, params, state_version, application, fingerprint):
    handlers = {
        "panic": _dispatch_0,
        "set_tempo": _dispatch_1,
        "set_transport_context": _dispatch_2,
        "transport_play": _dispatch_3,
        "transport_stop": _dispatch_4,
        "set_transport_recording_context": _dispatch_5,
    }
    return handlers[method](song, request, method, params, state_version, application, fingerprint)
