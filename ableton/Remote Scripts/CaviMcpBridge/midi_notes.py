"""Dispatch handlers for midi notes."""

try:
    from .live_helpers import _DECLARED_MIDI_TRANSFORMS, _clip_timing, _declared_midi_note_edits, _midi_clip, _midi_note_record, _midi_readback_matches, _new_midi_note, _song_musical_context, _undo_step, _validate_drum_variation_payload
except ImportError:
    from live_helpers import _DECLARED_MIDI_TRANSFORMS, _clip_timing, _declared_midi_note_edits, _midi_clip, _midi_note_record, _midi_readback_matches, _new_midi_note, _song_musical_context, _undo_step, _validate_drum_variation_payload

def handle_get_midi_clip_notes(song, method, params, state_version, application=None, fingerprint=None):
    if method == "get_midi_clip_notes":
        clip, timeline = _midi_clip(song, params["trackId"], params["clipId"])
        notes = clip.get_notes(0.0, 0, clip.length, 128)
        return {
            "stateVersion": state_version,
            "trackId": params["trackId"],
            "clipId": params["clipId"],
            "location": "arrangement" if timeline is not None else "session", "timeline": timeline,
            "lengthBeats": clip.length,
            "notes": [{
                "pitch": int(note[0]), "start": float(note[1]), "duration": float(note[2]),
                "velocity": int(note[3]), "mute": bool(note[4]),
            } for note in notes],
        }

def handle_get_midi_clip_notes_extended(song, method, params, state_version, application=None, fingerprint=None):
    if method in ("get_midi_clip_notes_extended", "set_midi_note_properties", "transform_midi_notes"):
        clip, timeline = _midi_clip(song, params["trackId"], params["clipId"])
        location = "arrangement" if timeline is not None else "session"
        if method in ("set_midi_note_properties", "transform_midi_notes"):
            guarded_properties = method == "set_midi_note_properties"
            guarded_basic = (method == "transform_midi_notes" and
                             isinstance(params.get("operation"), dict) and
                             params["operation"].get("type") in ("quantize", "legato", "duplicate"))
            if guarded_basic or guarded_properties:
                if params.get("expectedStateVersion") != state_version:
                    raise ValueError("MIDI clip state version changed")
                if params.get("clipTiming") != _clip_timing(song, params["trackId"], params["clipId"], state_version):
                    raise ValueError("MIDI clip timing changed")
                basic_current = {"stateVersion": state_version, "trackId": params["trackId"],
                                 "clipId": params["clipId"], "location": location, "timeline": timeline,
                                 "lengthBeats": float(clip.length),
                                 "notes": [_midi_note_record(note) for note in clip.get_all_notes_extended()]}
                if params.get("before") != basic_current:
                    raise ValueError("MIDI clip changed since observation")
                basic_notes = {note["noteId"]: note for note in basic_current["notes"]}
                for change in params["changes"]:
                    previous = change.get("previous")
                    current_note = basic_notes.get(change.get("noteId"))
                    if current_note is None or (guarded_properties and params.get("operation") == "correct_midi_clip_to_scale" and
                            (not isinstance(previous, dict) or current_note["pitch"] != previous.get("pitch"))) or \
                            ((guarded_basic or params.get("operation") != "correct_midi_clip_to_scale") and current_note != previous):
                        raise ValueError("MIDI transform target changed since observation")
            guarded_variation = method == "transform_midi_notes" and params.get("operation") == "apply_drum_variation"
            declared_fields = _DECLARED_MIDI_TRANSFORMS.get(params.get("operation")) \
                if method == "transform_midi_notes" and isinstance(params.get("operation"), str) else None
            guarded_declared = declared_fields is not None
            guarded_transform = guarded_variation or guarded_declared
            if method == "transform_midi_notes" and not (guarded_basic or guarded_transform):
                raise ValueError("unsupported MIDI transform operation")
            if guarded_transform:
                if params.get("expectedStateVersion") != state_version:
                    raise ValueError("MIDI clip state version changed")
                if params.get("clipTiming") != _clip_timing(song, params["trackId"], params["clipId"], state_version):
                    raise ValueError("MIDI clip timing changed since observation")
                grid_reference = params.get("gridReference", {})
                current_grid = {"tempoBpm": float(song.tempo), "timeSignature": {
                    "numerator": int(song.signature_numerator), "denominator": int(song.signature_denominator)}}
                planned_grid = {"tempoBpm": grid_reference.get("tempoBpm"),
                                "timeSignature": grid_reference.get("timeSignature")}
                if planned_grid != current_grid:
                    raise ValueError("song grid changed since observation")
                if grid_reference.get("setFingerprint") != fingerprint:
                    raise ValueError("Live set fingerprint changed since observation")
                current = {"stateVersion": state_version, "trackId": params["trackId"],
                           "clipId": params["clipId"], "location": location, "timeline": timeline,
                           "lengthBeats": float(clip.length),
                           "notes": [_midi_note_record(note) for note in clip.get_all_notes_extended()]}
                if params.get("before") != current:
                    raise ValueError("MIDI clip changed since observation")
                if params.get("operation") in ("apply_midi_diatonic_transposition", "apply_midi_scale_chord_remapping") and \
                        params.get("musicalContext") != _song_musical_context(song, state_version):
                    raise ValueError("song musical context changed since observation")
            note_ids = [int(change["noteId"]) for change in params["changes"]]
            if guarded_transform and (len(current["notes"]) > 4096 or len(note_ids) > 4096 or
                                      len(params.get("newNotes", [])) > 4096 or
                                      len(current["notes"]) + len(params.get("newNotes", [])) > 4096):
                raise ValueError("drum variation supports at most 4096 existing, changed, added, or final notes")
            if guarded_transform and len(note_ids) != len(set(note_ids)):
                raise ValueError("guarded MIDI transform note IDs must be unique")
            if guarded_variation:
                _validate_drum_variation_payload(clip, params)
            expected_declared = None
            if guarded_declared:
                if params.get("newNotes", []) and params["operation"] != "apply_midi_chord_arpeggiation":
                    raise ValueError("MIDI transform cannot add notes for this operation")
                expected_declared = _declared_midi_note_edits(current["notes"], params["changes"], declared_fields)
            notes = clip.get_notes_by_id(note_ids) if note_ids else []
            by_id = {int(note.note_id): note for note in notes}
            if len(by_id) != len(set(note_ids)):
                raise ValueError("one or more note IDs no longer exist")
            fields = {
                "pitch": "pitch", "start": "start_time", "duration": "duration", "velocity": "velocity",
                "velocityDeviation": "velocity_deviation", "releaseVelocity": "release_velocity",
                "probability": "probability", "mute": "mute",
            }
            originals = []
            for change in params["changes"]:
                note = by_id[int(change["noteId"])]
                originals.append((note, {target: getattr(note, target) for source, target in fields.items()
                                         if source in change}))
            added_note_ids = []
            new_note_specs = tuple(_new_midi_note(note) for note in params.get("newNotes", []))
            if guarded_declared:
                label = "MIDI " + params["operation"][len("apply_midi_"):].replace("_", " ")
                existing_ids = {int(note.note_id) for note in clip.get_all_notes_extended()}
                with _undo_step(song):
                    try:
                        for change in params["changes"]:
                            note = by_id[int(change["noteId"])]
                            for source in declared_fields:
                                if source in change:
                                    setattr(note, fields[source], change[source])
                        if notes:
                            clip.apply_note_modifications(notes)
                        added_note_ids = list(clip.add_new_notes(new_note_specs)) if new_note_specs else []
                        readback = [_midi_note_record(note) for note in clip.get_all_notes_extended()]
                        if not _midi_readback_matches(readback, expected_declared, added_note_ids, params.get("newNotes", [])):
                            raise ValueError("native %s readback does not match the signed plan" % label)
                        return {"stateVersion": state_version + 1, "trackId": params["trackId"],
                                "clipId": params["clipId"], "lengthBeats": float(clip.length),
                                "notes": readback, "addedNoteIds": added_note_ids}
                    except Exception as mutation_error:
                        rollback_errors = []
                        try:
                            cleanup_ids = tuple(added_note_ids)
                            if new_note_specs and not cleanup_ids:
                                current_ids = {int(note.note_id) for note in clip.get_all_notes_extended()}
                                cleanup_ids = tuple(sorted(current_ids - existing_ids))
                            if cleanup_ids:
                                clip.remove_notes_by_id(cleanup_ids)
                        except Exception as error:
                            rollback_errors.append("added-note cleanup failed: %s" % error)
                        for note, values in originals:
                            for target, value in values.items():
                                setattr(note, target, value)
                        try:
                            if originals:
                                clip.apply_note_modifications([note for note, _ in originals])
                        except Exception as error:
                            rollback_errors.append("existing-note restore failed: %s" % error)
                        if rollback_errors:
                            raise RuntimeError("%s failed and rollback was incomplete (%s); original error: %s" %
                                               (label, "; ".join(rollback_errors), mutation_error))
                        raise mutation_error
            if guarded_properties:
                if 'expectedNoteSelectionToken' in params:
                    try:
                        from .midi_note_selection import validate
                    except ImportError:
                        from midi_note_selection import validate
                    validate(song, params, state_version)
                with _undo_step(song):
                    if 'expectedNoteSelectionToken' in params:
                        validate(song, params, state_version)
                    try:
                        for change in params["changes"]:
                            note = by_id[int(change["noteId"])]
                            for source, target in fields.items():
                                if source in change:
                                    setattr(note, target, change[source])
                        if notes:
                            clip.apply_note_modifications(notes)
                        readback = [_midi_note_record(note) for note in clip.get_notes_by_id(note_ids)]
                        return {"stateVersion": state_version + 1, "trackId": params["trackId"],
                                "clipId": params["clipId"], "location": location, "timeline": timeline,
                                "lengthBeats": float(clip.length), "notes": readback}
                    except Exception as mutation_error:
                        for note, values in originals:
                            for target, value in values.items():
                                setattr(note, target, value)
                        try:
                            if originals:
                                clip.apply_note_modifications([note for note, _ in originals])
                        except Exception as rollback_error:
                            raise RuntimeError("MIDI note properties failed and rollback was incomplete (%s); original error: %s" %
                                               (rollback_error, mutation_error))
                        raise mutation_error
            if guarded_basic:
                existing_ids = {int(note.note_id) for note in clip.get_all_notes_extended()}
                with _undo_step(song):
                    try:
                        for change in params["changes"]:
                            note = by_id[int(change["noteId"])]
                            for source, target in fields.items():
                                if source in change:
                                    setattr(note, target, change[source])
                        if notes:
                            clip.apply_note_modifications(notes)
                        added_note_ids = list(clip.add_new_notes(new_note_specs)) if new_note_specs else []
                        readback = [_midi_note_record(note) for note in clip.get_all_notes_extended()]
                        return {"stateVersion": state_version + 1, "trackId": params["trackId"],
                                "clipId": params["clipId"], "location": location, "timeline": timeline,
                                "lengthBeats": float(clip.length), "notes": readback,
                                "addedNoteIds": added_note_ids}
                    except Exception as mutation_error:
                        rollback_errors = []
                        try:
                            current_ids = {int(note.note_id) for note in clip.get_all_notes_extended()}
                            cleanup_ids = tuple(sorted(current_ids - existing_ids))
                            if cleanup_ids:
                                clip.remove_notes_by_id(cleanup_ids)
                        except Exception as error:
                            rollback_errors.append("added-note cleanup failed: %s" % error)
                        for note, values in originals:
                            for target, value in values.items():
                                setattr(note, target, value)
                        try:
                            if originals:
                                clip.apply_note_modifications([note for note, _ in originals])
                        except Exception as error:
                            rollback_errors.append("existing-note restore failed: %s" % error)
                        if rollback_errors:
                            raise RuntimeError("basic MIDI transform failed and rollback was incomplete (%s); original error: %s" %
                                               ("; ".join(rollback_errors), mutation_error))
                        raise mutation_error
            if guarded_variation:
                existing_ids = {int(note.note_id) for note in clip.get_all_notes_extended()}
                with _undo_step(song):
                    try:
                        for change in params["changes"]:
                            note = by_id[int(change["noteId"])]
                            for source, target in fields.items():
                                if source in change:
                                    setattr(note, target, change[source])
                        added_note_ids = list(clip.add_new_notes(new_note_specs)) if new_note_specs else []
                        if notes:
                            clip.apply_note_modifications(notes)
                        readback = list(clip.get_all_notes_extended())
                        result = {
                            "stateVersion": state_version + 1, "trackId": params["trackId"],
                            "clipId": params["clipId"], "lengthBeats": float(clip.length),
                            "notes": [_midi_note_record(note) for note in readback],
                            "addedNoteIds": added_note_ids,
                        }
                    except Exception as mutation_error:
                        rollback_errors = []
                        try:
                            cleanup_ids = tuple(added_note_ids)
                            if new_note_specs and not cleanup_ids:
                                current_ids = {int(note.note_id) for note in clip.get_all_notes_extended()}
                                cleanup_ids = tuple(sorted(current_ids - existing_ids))
                            if cleanup_ids:
                                clip.remove_notes_by_id(cleanup_ids)
                        except Exception as error:
                            rollback_errors.append("added-note cleanup failed: %s" % error)
                        for note, values in originals:
                            for target, value in values.items():
                                setattr(note, target, value)
                        try:
                            if originals:
                                clip.apply_note_modifications([note for note, _ in originals])
                        except Exception as error:
                            rollback_errors.append("existing-note restore failed: %s" % error)
                        if rollback_errors:
                            raise RuntimeError("drum variation failed and rollback was incomplete (%s); original error: %s" %
                                               ("; ".join(rollback_errors), mutation_error))
                        raise mutation_error
                return result
            else:
                for change in params["changes"]:
                    note = by_id[int(change["noteId"])]
                    for source, target in fields.items():
                        if source in change:
                            setattr(note, target, change[source])
                if notes:
                    clip.apply_note_modifications(notes)
                if method == "transform_midi_notes" and new_note_specs:
                    added_note_ids = list(clip.add_new_notes(new_note_specs))
            notes = (list(clip.get_all_notes_extended()) if method == "transform_midi_notes"
                     else list(clip.get_notes_by_id(note_ids)))
        else:
            notes = list(clip.get_all_notes_extended())
            added_note_ids = []
        result = {
            "stateVersion": state_version + (1 if method != "get_midi_clip_notes_extended" else 0),
            "trackId": params["trackId"], "clipId": params["clipId"],
            "location": location, "timeline": timeline,
            "lengthBeats": float(clip.length), "notes": [_midi_note_record(note) for note in notes],
        }
        if method == "transform_midi_notes":
            result["addedNoteIds"] = added_note_ids
        return result

def handle_replace_midi_notes(song, method, params, state_version, application=None, fingerprint=None):
    if method == "replace_midi_notes":
        if params.get("expectedStateVersion") != state_version:
            raise ValueError("MIDI clip state version changed")
        clip, timeline = _midi_clip(song, params["trackId"], params["clipId"])
        location = "arrangement" if timeline is not None else "session"
        if params.get("clipTiming") != _clip_timing(song, params["trackId"], params["clipId"], state_version):
            raise ValueError("MIDI clip timing changed since observation")
        grid_reference = params.get("gridReference", {})
        current_song_grid = {
            "tempoBpm": float(song.tempo),
            "timeSignature": {"numerator": int(song.signature_numerator),
                              "denominator": int(song.signature_denominator)},
        }
        planned_song_grid = {"tempoBpm": grid_reference.get("tempoBpm"),
                             "timeSignature": grid_reference.get("timeSignature")}
        if planned_song_grid != current_song_grid:
            raise ValueError("song grid changed since observation")
        current = {
            "stateVersion": state_version, "trackId": params["trackId"], "clipId": params["clipId"],
            "location": location, "timeline": timeline, "lengthBeats": float(clip.length),
            "notes": [_midi_note_record(note) for note in clip.get_all_notes_extended()],
        }
        if params.get("before") != current:
            raise ValueError("MIDI clip changed since observation")
        guarded_ratchet = params.get("operation") == "apply_midi_ratchet_pattern"
        guarded_drum_edit = params.get("operation") == "edit_drum_pattern_clip"
        guarded_doubling = params.get("operation") == "apply_midi_chord_doubling"
        guarded_harmony = params.get("operation") == "apply_midi_diatonic_harmony"
        guarded_quality = params.get("operation") == "apply_midi_diatonic_chord_quality"
        if (guarded_ratchet or guarded_doubling or guarded_harmony or guarded_quality) and grid_reference.get("setFingerprint") != fingerprint:
            raise ValueError("Live set fingerprint changed since observation")
        if (guarded_harmony or guarded_quality) and params.get("musicalContext") != _song_musical_context(song, state_version):
            raise ValueError("song musical context changed since observation")
        remove_note_ids = [int(note_id) for note_id in params.get("removeNoteIds", [])]
        new_notes = params.get("newNotes", [])
        if (guarded_doubling or guarded_harmony) and remove_note_ids:
            raise ValueError("MIDI %s cannot remove notes" % ("chord doubling" if guarded_doubling else "diatonic harmony"))
        expected_quality = _declared_midi_note_edits(current["notes"], params.get("changes", []), ("pitch",),
                                                     remove_note_ids) if guarded_quality else None
        if len(current["notes"]) > 4096 or len(remove_note_ids) > 4096 or len(new_notes) > 4096 or \
                len(current["notes"]) - len(remove_note_ids) + len(new_notes) > 4096:
            raise ValueError("replace_midi_notes supports at most 4096 existing, removed, added, or final notes")
        if len(remove_note_ids) != len(set(remove_note_ids)):
            raise ValueError("removeNoteIds must be unique")
        existing_ids = {int(note.note_id) for note in clip.get_notes_by_id(remove_note_ids)}
        if existing_ids != set(remove_note_ids):
            raise ValueError("one or more note IDs no longer exist")
        new_note_specs = tuple(_new_midi_note(note) for note in new_notes)
        if guarded_quality:
            changed_ids = [change["noteId"] for change in params["changes"]]
            changed_notes = clip.get_notes_by_id(changed_ids)
            changed_by_id = {int(note.note_id): note for note in changed_notes}
            if set(changed_by_id) != set(changed_ids):
                raise ValueError("one or more MIDI chord-quality note IDs no longer exist")
            original_pitches = {note_id: changed_by_id[note_id].pitch for note_id in changed_ids}
            removed_set = set(remove_note_ids)
            removed_specs = tuple(_new_midi_note(note) for note in current["notes"]
                                  if note["noteId"] in removed_set)
            added_note_ids = []
            with _undo_step(song):
                try:
                    for change in params["changes"]:
                        changed_by_id[change["noteId"]].pitch = change["pitch"]
                    if changed_notes:
                        clip.apply_note_modifications(changed_notes)
                    if remove_note_ids:
                        clip.remove_notes_by_id(tuple(remove_note_ids))
                    added_note_ids = list(clip.add_new_notes(new_note_specs)) if new_note_specs else []
                    readback = [_midi_note_record(note) for note in clip.get_all_notes_extended()]
                    if not _midi_readback_matches(readback, expected_quality, added_note_ids, new_notes):
                        raise ValueError("native MIDI chord-quality readback does not match the signed plan")
                except Exception as mutation_error:
                    try:
                        if added_note_ids:
                            clip.remove_notes_by_id(tuple(added_note_ids))
                        for note_id, pitch in original_pitches.items():
                            changed_by_id[note_id].pitch = pitch
                        if changed_notes:
                            clip.apply_note_modifications(changed_notes)
                        if removed_specs:
                            clip.add_new_notes(removed_specs)
                    except Exception as rollback_error:
                        raise RuntimeError("MIDI chord quality failed and rollback was incomplete (%s); original error: %s" %
                                           (rollback_error, mutation_error))
                    raise mutation_error
            return {"stateVersion": state_version + 1, "trackId": params["trackId"],
                    "clipId": params["clipId"], "location": location, "timeline": timeline,
                    "lengthBeats": float(clip.length),
                    "removedNoteIds": remove_note_ids, "addedNoteIds": added_note_ids, "notes": readback}
        if guarded_ratchet or guarded_drum_edit or guarded_doubling or guarded_harmony:
            selected_ids = set(remove_note_ids)
            original_specs = tuple(_new_midi_note(note) for note in current["notes"] if note["noteId"] in selected_ids)
            expected_replacement = (
                [note for note in current["notes"] if note["noteId"] not in selected_ids],
                [{"velocityDeviation": 0, "releaseVelocity": 0, "probability": 1, **note} for note in new_notes])
            operation_label = "ratchet" if guarded_ratchet else "chord-doubling" if guarded_doubling else \
                "diatonic-harmony" if guarded_harmony else "drum edit"
            added_note_ids = []
            with _undo_step(song):
                if guarded_drum_edit:
                    resolved_clip, resolved_timeline = _midi_clip(song, params["trackId"], params["clipId"])
                    if resolved_clip != clip or resolved_timeline != timeline:
                        raise ValueError("drum edit target changed at undo entry")
                    immediate = {**current, "lengthBeats": float(clip.length),
                                 "notes": [_midi_note_record(note) for note in clip.get_all_notes_extended()]}
                    if immediate != current or params["clipTiming"] != _clip_timing(
                            song, params["trackId"], params["clipId"], state_version):
                        raise ValueError("drum edit content or timing changed at undo entry")
                    if planned_song_grid != {"tempoBpm": float(song.tempo), "timeSignature": {
                            "numerator": int(song.signature_numerator), "denominator": int(song.signature_denominator)}}:
                        raise ValueError("drum edit song grid changed at undo entry")
                try:
                    if remove_note_ids:
                        clip.remove_notes_by_id(tuple(remove_note_ids))
                    added_note_ids = list(clip.add_new_notes(new_note_specs)) if new_note_specs else []
                    readback = [_midi_note_record(note) for note in clip.get_all_notes_extended()]
                    by_readback_id = {note["noteId"]: note for note in readback}
                    exact = ("pitch", "velocity", "velocityDeviation", "releaseVelocity", "probability", "mute")
                    preserved_match = len(by_readback_id) == len(readback) and all(
                        expected["noteId"] in by_readback_id and
                        all(by_readback_id[expected["noteId"]][field] == expected[field] for field in exact) and
                        abs(by_readback_id[expected["noteId"]]["start"] - expected["start"]) <= 2e-7 and
                        abs(by_readback_id[expected["noteId"]]["duration"] - expected["duration"]) <= 2e-7
                        for expected in expected_replacement[0])
                    added = [by_readback_id.get(note_id) for note_id in added_note_ids]
                    additions_match = len(added_note_ids) == len(expected_replacement[1]) and \
                        len(set(added_note_ids)) == len(added_note_ids) and not any(note is None for note in added) and all(
                            all(actual[field] == expected[field] for field in exact) and
                            abs(actual["start"] - expected["start"]) <= 2e-7 and
                            abs(actual["duration"] - expected["duration"]) <= 2e-7
                            for actual, expected in zip(added, expected_replacement[1]))
                    if not preserved_match or not additions_match or \
                            len(readback) != len(expected_replacement[0]) + len(expected_replacement[1]):
                        raise ValueError("native MIDI %s readback does not match the signed plan" % operation_label)
                except Exception as mutation_error:
                    try:
                        if added_note_ids:
                            clip.remove_notes_by_id(tuple(added_note_ids))
                        if original_specs:
                            clip.add_new_notes(original_specs)
                    except Exception as rollback_error:
                        raise RuntimeError("MIDI %s failed and rollback was incomplete (%s); original error: %s" %
                                           (operation_label, rollback_error, mutation_error))
                    raise mutation_error
            return {
                "stateVersion": state_version + 1, "trackId": params["trackId"],
                "clipId": params["clipId"], "location": location, "timeline": timeline,
                "lengthBeats": float(clip.length),
                "removedNoteIds": remove_note_ids, "addedNoteIds": added_note_ids,
                "notes": readback,
            }
        with _undo_step(song):
            added_note_ids = list(clip.add_new_notes(new_note_specs)) if new_note_specs else []
            try:
                if remove_note_ids:
                    clip.remove_notes_by_id(tuple(remove_note_ids))
            except Exception:
                if added_note_ids:
                    clip.remove_notes_by_id(tuple(added_note_ids))
                raise
        return {
            "stateVersion": state_version + 1, "trackId": params["trackId"],
            "clipId": params["clipId"], "location": location, "timeline": timeline,
            "lengthBeats": float(clip.length),
            "removedNoteIds": remove_note_ids, "addedNoteIds": added_note_ids,
            "notes": [_midi_note_record(note) for note in clip.get_all_notes_extended()],
        }

# Bridge dispatch for this domain.
def _dispatch_0(song, request, method, params, state_version, application, fingerprint):
    return handle_get_midi_clip_notes(song, method, params, state_version, application, fingerprint)

def _dispatch_1(song, request, method, params, state_version, application, fingerprint):
    return handle_get_midi_clip_notes_extended(song, method, params, state_version, application, fingerprint)

def _dispatch_2(song, request, method, params, state_version, application, fingerprint):
    return handle_replace_midi_notes(song, method, params, state_version, application, fingerprint)

def dispatch(song, request, method, params, state_version, application, fingerprint):
    handlers = {
        "get_midi_clip_notes": _dispatch_0,
        "get_midi_clip_notes_extended": _dispatch_1,
        "set_midi_note_properties": _dispatch_1,
        "transform_midi_notes": _dispatch_1,
        "replace_midi_notes": _dispatch_2,
    }
    return handlers[method](song, request, method, params, state_version, application, fingerprint)
