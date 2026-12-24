"""Dispatch handlers for midi import write."""

try:
    from .live_helpers import _basic_midi_note_records, _clip_list, _clip_slot, _set_fingerprint, _undo_step, _validate_functional_progression_payload, _validate_scale_melody_payload
except ImportError:
    from live_helpers import _basic_midi_note_records, _clip_list, _clip_slot, _set_fingerprint, _undo_step, _validate_functional_progression_payload, _validate_scale_melody_payload

def handle_create_midi_clip(song, method, params, state_version, application=None, fingerprint=None):
    if method in ("create_midi_clip", "create_midi_import_clip"):
        guarded_import = method == "create_midi_import_clip"
        if guarded_import and (type(params.get("expectedStateVersion")) is not int
                               or params["expectedStateVersion"] != state_version
                               or params.get("expectedSetFingerprint") != _set_fingerprint(song)):
            return {"stateVersion": state_version, "importRequested": False,
                    "verificationError": "MIDI import Set or state changed before clip creation"}
        track, slot_index, slot = _clip_slot(song, params["trackId"], params["clipId"])
        if guarded_import:
            current_slot = _clip_list(song, params["trackId"], state_version)["clips"][slot_index]
            if (current_slot != params.get("before") or slot.has_clip
                    or not track.has_midi_input or bool(getattr(track, "is_frozen", False))):
                return {"stateVersion": state_version, "importRequested": False,
                        "verificationError": "MIDI import destination changed before clip creation"}
        if not getattr(track, "has_midi_input", True):
            raise ValueError("track cannot host MIDI clips")
        if slot.has_clip:
            raise ValueError("clip slot already contains a clip")
        notes = tuple((
            int(note["pitch"]), float(note["start"]), float(note["duration"]),
            int(note["velocity"]), bool(note.get("mute", False))
        ) for note in params["notes"])
        guarded_melody = not guarded_import and params.get("operation") == "create_scale_melody_clip"
        guarded_progression = not guarded_import and params.get("operation") == "create_scale_chord_progression_clip"
        if guarded_progression:
            current_slot = _clip_list(song, params["trackId"], state_version)["clips"][slot_index]
            if params.get("before") != current_slot:
                raise ValueError("functional progression destination slot changed since observation")
            _validate_functional_progression_payload(song, params, state_version)
            with _undo_step(song):
                try:
                    slot.create_clip(float(params["lengthBeats"]))
                    clip = slot.clip
                    clip.set_notes(notes)
                    if "name" in params:
                        clip.name = params["name"]
                    readback = _basic_midi_note_records(clip)
                    expected = params["notes"]
                    note_key = lambda note: (note["pitch"], note["start"], note["duration"],
                                             note["velocity"], note["mute"])
                    if len(readback) != len(expected) or any(
                            left["pitch"] != right["pitch"] or left["velocity"] != right["velocity"] or
                            left["mute"] != right["mute"] or abs(left["start"] - right["start"]) > 2e-7 or
                            abs(left["duration"] - right["duration"]) > 2e-7
                            for left, right in zip(sorted(readback, key=note_key), sorted(expected, key=note_key))):
                        raise ValueError("native functional progression note readback mismatch")
                    return {
                        "stateVersion": state_version + 1, "trackId": params["trackId"],
                        "clip": {"id": params["clipId"], "name": clip.name, "hasClip": True,
                                 "lengthBeats": float(clip.length), "noteCount": len(notes),
                                 "isPlaying": bool(clip.is_playing)},
                        "notes": readback,
                    }
                except Exception as mutation_error:
                    try:
                        if slot.has_clip:
                            slot.delete_clip()
                    except Exception as rollback_error:
                        raise RuntimeError("functional progression creation failed and rollback was incomplete (%s); original error: %s" %
                                           (rollback_error, mutation_error))
                    raise mutation_error
        if guarded_melody:
            current_slot = _clip_list(song, params["trackId"], state_version)["clips"][slot_index]
            if params.get("before") != current_slot:
                raise ValueError("melody destination slot changed since observation")
            _validate_scale_melody_payload(song, params, state_version, fingerprint)
            with _undo_step(song):
                try:
                    slot.create_clip(float(params["lengthBeats"]))
                    clip = slot.clip
                    clip.set_notes(notes)
                    if "name" in params:
                        clip.name = params["name"]
                    readback = _basic_midi_note_records(clip)
                    expected = params["notes"]
                    if len(readback) != len(expected):
                        raise ValueError("native melody note readback count %d does not match signed count %d" %
                                         (len(readback), len(expected)))
                    note_key = lambda note: (note["pitch"], note["start"], note["duration"],
                                             note["velocity"], note["mute"])
                    for index, (left, right) in enumerate(zip(
                            sorted(readback, key=note_key), sorted(expected, key=note_key))):
                        if left["pitch"] != right["pitch"] or left["velocity"] != right["velocity"] or \
                                left["mute"] != right["mute"] or abs(left["start"] - right["start"]) > 2e-7 or \
                                abs(left["duration"] - right["duration"]) > 2e-7:
                            raise ValueError("native melody note readback mismatch at index %d: expected %r, observed %r" %
                                             (index, right, left))
                    return {
                        "stateVersion": state_version + 1, "trackId": params["trackId"],
                        "clip": {"id": params["clipId"], "name": clip.name, "hasClip": True,
                                 "lengthBeats": float(clip.length), "noteCount": len(notes),
                                 "isPlaying": bool(clip.is_playing)},
                        "notes": readback,
                    }
                except Exception as mutation_error:
                    try:
                        if slot.has_clip:
                            slot.delete_clip()
                    except Exception as rollback_error:
                        raise RuntimeError("melody creation failed and rollback was incomplete (%s); original error: %s" %
                                           (rollback_error, mutation_error))
                    raise mutation_error
        slot.create_clip(float(params["lengthBeats"]))
        clip = slot.clip
        clip.set_notes(notes)
        if "name" in params:
            clip.name = params["name"]
        return {"stateVersion": state_version + 1, "trackId": params["trackId"],
                "clip": {"id": params["clipId"], "name": clip.name, "hasClip": True,
                         "lengthBeats": clip.length, "noteCount": len(notes), "isPlaying": clip.is_playing}}

# Bridge dispatch for this domain.
def dispatch(song, request, method, params, state_version, application, fingerprint):
    return handle_create_midi_clip(song, method, params, state_version, application, fingerprint)
