"""Read-only transport, recording, overdub, and MIDI capture context."""


def read(song, state_version):
    return {
        "stateVersion": state_version, "currentSongTime": float(song.current_song_time),
        "isPlaying": bool(song.is_playing), "metronome": bool(song.metronome),
        "arrangement": {
            "record": bool(song.record_mode), "overdub": bool(song.arrangement_overdub),
            "punchIn": bool(song.punch_in), "punchOut": bool(song.punch_out),
            "backToArranger": bool(song.back_to_arranger),
        },
        "session": {"record": bool(song.session_record), "overdub": bool(song.overdub)},
        "automationArm": bool(song.session_automation_record),
        "midiCapture": {
            "available": bool(getattr(song, "can_capture_midi", False)),
            "midiTrackIds": [f"track-{index}" for index, track in enumerate(song.tracks)
                             if bool(getattr(track, "has_midi_input", False))],
        },
    }

# Bridge dispatch for this domain.
def dispatch(song, request, method, params, state_version, application, fingerprint):
    return read(song, state_version)
