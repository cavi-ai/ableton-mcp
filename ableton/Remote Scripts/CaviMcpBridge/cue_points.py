"""Dispatch handlers for cue points."""

try:
    from .live_helpers import _arrangement_cue_points
except ImportError:
    from live_helpers import _arrangement_cue_points

def handle_list_arrangement_cue_points(song, method, params, state_version, application=None, fingerprint=None):
    if method == "list_arrangement_cue_points":
        return _arrangement_cue_points(song, state_version)

def handle_create_arrangement_cue_point(song, method, params, state_version, application=None, fingerprint=None):
    if method == "create_arrangement_cue_point":
        time_beats = float(params["timeBeats"])
        if any(float(cue.time) == time_beats for cue in song.cue_points):
            raise ValueError("cue point already exists at requested time")
        previous_time = song.current_song_time
        try:
            song.current_song_time = time_beats
            song.set_or_delete_cue()
        finally:
            song.current_song_time = previous_time
        cue = next(cue for cue in song.cue_points if float(cue.time) == time_beats)
        cue.name = params["name"]
        result = _arrangement_cue_points(song, state_version + 1)
        result["cuePoint"] = next(record for record in result["cuePoints"] if record["timeBeats"] == time_beats)
        return result

def handle_rename_arrangement_cue_point(song, method, params, state_version, application=None, fingerprint=None):
    if method in ("rename_arrangement_cue_point", "delete_arrangement_cue_point"):
        prefix, raw_index = params["cuePointId"].split("-", 1)
        if prefix != "cue" or not raw_index.isdigit():
            raise ValueError("unknown cue point")
        index = int(raw_index)
        if index >= len(song.cue_points):
            raise ValueError("unknown cue point")
        cue = song.cue_points[index]
        if method == "rename_arrangement_cue_point":
            cue.name = params["name"]
        elif method == "delete_arrangement_cue_point":
            previous_time = song.current_song_time
            try:
                song.current_song_time = float(cue.time)
                song.set_or_delete_cue()
            finally:
                song.current_song_time = previous_time
        return _arrangement_cue_points(song, state_version + 1)

# Bridge dispatch for this domain.
def _dispatch_0(song, request, method, params, state_version, application, fingerprint):
    return handle_create_arrangement_cue_point(song, method, params, state_version, application, fingerprint)

def _dispatch_1(song, request, method, params, state_version, application, fingerprint):
    return handle_rename_arrangement_cue_point(song, method, params, state_version, application, fingerprint)

def _dispatch_2(song, request, method, params, state_version, application, fingerprint):
    return handle_list_arrangement_cue_points(song, method, params, state_version, application, fingerprint)

def dispatch(song, request, method, params, state_version, application, fingerprint):
    handlers = {
        "create_arrangement_cue_point": _dispatch_0,
        "delete_arrangement_cue_point": _dispatch_1,
        "list_arrangement_cue_points": _dispatch_2,
        "rename_arrangement_cue_point": _dispatch_1,
    }
    return handlers[method](song, request, method, params, state_version, application, fingerprint)
