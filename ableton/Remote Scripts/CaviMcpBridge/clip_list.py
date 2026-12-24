"""Dispatch handlers for clip list."""
import math

try:
    from .live_helpers import _arrangement_clip_record, _arrangement_clips, _clip_list, _clip_slot, _session_clip_arrangement_source, _undo_step
except ImportError:
    from live_helpers import _arrangement_clip_record, _arrangement_clips, _clip_list, _clip_slot, _session_clip_arrangement_source, _undo_step

def handle_list_clips(song, method, params, state_version, application=None, fingerprint=None):
    if method == "list_clips":
        return _clip_list(song, params["trackId"], state_version)

def handle_list_arrangement_clips(song, method, params, state_version, application=None, fingerprint=None):
    if method == "list_arrangement_clips":
        return _arrangement_clips(song, params["trackId"], state_version)

def handle_get_session_clip_arrangement_source(song, method, params, state_version, application=None, fingerprint=None):
    if method == "get_session_clip_arrangement_source":
        return _session_clip_arrangement_source(song, params, state_version)

def handle_place_session_clip_in_arrangement(song, method, params, state_version, application=None, fingerprint=None):
    if method == "place_session_clip_in_arrangement":
        before = _session_clip_arrangement_source(song, params, state_version)
        if len(before['beforeArrangement']) >= 4096:
            raise ValueError('Arrangement placement needs capacity below 4096 clips')
        if "sourceGuard" in params:
            if params.get("expectedStateVersion") != state_version:
                raise ValueError("Arrangement placement state version changed")
            if before["sourceGuard"] != params["sourceGuard"]:
                raise ValueError("Arrangement placement source context changed after planning")
        track, _, slot = _clip_slot(song, params["trackId"], params["clipId"])
        if params.get("source") != before["source"]:
            raise ValueError("source clip changed after planning")
        if params.get("beforeArrangement") != before["beforeArrangement"]:
            raise ValueError("Arrangement changed after planning")
        if "placement" in params and params["placement"] != before["placement"]:
            raise ValueError("Arrangement placement range changed after planning")
        start = float(params["startBeats"])
        end = start + before["placement"]["lengthBeats"]
        if not math.isfinite(start) or start < 0 or not math.isfinite(end) or end <= start:
            raise ValueError("startBeats and source range must define a finite positive interval")
        if params.get("endBeats") != end:
            raise ValueError("placement end changed after planning")
        if any(start < clip.end_time and end > clip.start_time for clip in track.arrangement_clips):
            raise ValueError("placement would overlap existing Arrangement clips")
        old_clips = tuple(track.arrangement_clips)
        placed, attempted, returned, error = None, False, False, None
        try:
            with _undo_step(song):
                if (_session_clip_arrangement_source(song, params, state_version) != before
                        or tuple(track.arrangement_clips) != old_clips):
                    raise ValueError("Arrangement placement context changed before copy")
                attempted = True
                placed = track.duplicate_clip_to_arrangement(slot.clip, start)
                returned = True
        except Exception as failure:
            if not attempted: raise
            error = str(failure)
        result = {"stateVersion": state_version + 1, "trackId": params["trackId"], "clips": None}
        placed_record, source_unchanged, retained_intervals, span_matches = None, None, None, False
        try:
            result = _arrangement_clips(song, params["trackId"], state_version + 1)
            after = tuple(track.arrangement_clips)
            index = next((i for i, clip in enumerate(after) if placed is not None and clip == placed), None)
            if index is not None:
                placed_record = _arrangement_clip_record(placed, params["trackId"], index)
                span_matches = (math.isclose(placed_record["startBeats"], start, rel_tol=0.0, abs_tol=1e-8)
                                and math.isclose(placed_record["endBeats"], end, rel_tol=0.0, abs_tol=1e-8))
                retained = tuple(clip for clip in after if clip != placed)
                retained_intervals = (retained == old_clips and
                    [_arrangement_clip_record(clip, params["trackId"], i) for i, clip in enumerate(retained)]
                    == before["beforeArrangement"])
                if not span_matches and error is None:
                    error = "Live changed the placed clip interval: expected [%s, %s], observed [%s, %s]" % (
                        start, end, placed_record["startBeats"], placed_record["endBeats"])
            current = _session_clip_arrangement_source(song, params, state_version + 1)
            source_unchanged = current["sourceGuard"] == before["sourceGuard"]
        except Exception as failure:
            error = f"{error}; readback: {failure}" if error else f"readback: {failure}"
        verified = returned and error is None and span_matches and retained_intervals is True and source_unchanged is True
        if not verified and error is None: error = "native Arrangement placement readback differs from the plan"
        result.update(placedClip=placed_record, copyRequested=attempted, nativeReturned=returned,
                      placementVerified=verified, sourceContextUnchanged=source_unchanged,
                      existingIntervalsPreserved=retained_intervals, placement=before["placement"], error=error)
        return result

# Bridge dispatch for this domain.
def _dispatch_0(song, request, method, params, state_version, application, fingerprint):
    return handle_get_session_clip_arrangement_source(song, method, params, state_version, application, fingerprint)

def _dispatch_1(song, request, method, params, state_version, application, fingerprint):
    return handle_list_arrangement_clips(song, method, params, state_version, application, fingerprint)

def _dispatch_2(song, request, method, params, state_version, application, fingerprint):
    return handle_list_clips(song, method, params, state_version, application, fingerprint)

def _dispatch_3(song, request, method, params, state_version, application, fingerprint):
    return handle_place_session_clip_in_arrangement(song, method, params, state_version, application, fingerprint)

def dispatch(song, request, method, params, state_version, application, fingerprint):
    handlers = {
        "get_session_clip_arrangement_source": _dispatch_0,
        "list_arrangement_clips": _dispatch_1,
        "list_clips": _dispatch_2,
        "place_session_clip_in_arrangement": _dispatch_3,
    }
    return handlers[method](song, request, method, params, state_version, application, fingerprint)
