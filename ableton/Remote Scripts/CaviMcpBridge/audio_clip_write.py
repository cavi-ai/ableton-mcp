"""Dispatch handlers for audio clip write."""
import math
import os
try:
    import Live
except ImportError:
    Live = None

try:
    from .live_helpers import _audio_clip, _audio_clip_state, _change_value, _clip_list, _clip_slot, _undo_step
except ImportError:
    from live_helpers import _audio_clip, _audio_clip_state, _change_value, _clip_list, _clip_slot, _undo_step

def handle_get_audio_clip_state(song, method, params, state_version, application=None, fingerprint=None):
    if method == "get_audio_clip_state":
        return _audio_clip_state(song, params["trackId"], params["clipId"], state_version)

def handle_get_audio_source_beat_times(song, method, params, state_version, application=None, fingerprint=None):
    if method == "get_audio_source_beat_times":
        track_id, clip_id = params["trackId"], params["clipId"]
        clip, _ = _audio_clip(song, track_id, clip_id)
        if not clip.warping:
            raise ValueError("warped audio clip required for source-time conversion")
        convert = getattr(clip, "sample_to_beat_time", None)
        rate = getattr(clip, "sample_rate", None)
        length = getattr(clip, "sample_length", None)
        if not callable(convert) or not isinstance(rate, (int, float)) or not math.isfinite(rate) or rate <= 0:
            raise ValueError("native audio source-to-beat conversion unavailable")
        if not isinstance(length, (int, float)) or not math.isfinite(length) or length <= 0:
            raise ValueError("native audio source length unavailable")
        seconds = params.get("sourceSeconds")
        if not isinstance(seconds, list) or not 1 <= len(seconds) <= 256:
            raise ValueError("sourceSeconds must contain one to 256 positions")
        points = []
        for source in seconds:
            if isinstance(source, bool) or not isinstance(source, (int, float)) or not math.isfinite(source) or not 0 <= source * rate <= length:
                raise ValueError("sourceSeconds position is outside the audio source")
            beat = convert(source * rate)
            if isinstance(beat, bool) or not isinstance(beat, (int, float)) or not math.isfinite(beat):
                raise ValueError("native source-to-beat conversion returned an invalid position")
            points.append({"sourceSeconds": source, "beatTime": float(beat)})
        return {"stateVersion": state_version, "trackId": track_id, "clipId": clip_id,
                "sourcePath": getattr(clip, "file_path", None), "conversion": "native", "points": points}

def handle_set_audio_clip_state(song, method, params, state_version, application=None, fingerprint=None):
    if method == "set_audio_clip_state":
        track_id, clip_id = params["trackId"], params["clipId"]
        clip, _ = _audio_clip(song, track_id, clip_id)
        if _audio_clip_state(song, track_id, clip_id, state_version) != params["before"]:
            raise ValueError("audio clip identity or state changed")
        changes = params["changes"]
        marker_keys = {"startMarkerBeats", "endMarkerBeats", "startMarkerSeconds", "endMarkerSeconds"}
        requested_markers = marker_keys.intersection(changes)
        suffix = "Beats" if clip.warping else "Seconds"
        if requested_markers:
            if "warping" in changes or not requested_markers.issubset({"startMarker" + suffix, "endMarker" + suffix}):
                raise ValueError("marker units must match current warping; change warping separately")
            start = _change_value(changes["startMarker" + suffix]) if "startMarker" + suffix in changes else (clip.start_marker if clip.warping else clip.loop_start)
            end = _change_value(changes["endMarker" + suffix]) if "endMarker" + suffix in changes else (clip.end_marker if clip.warping else clip.loop_end)
            if not math.isfinite(start) or not math.isfinite(end) or start < 0 or end <= start:
                raise ValueError("invalid audio marker interval")
        writes = []
        def write(attribute, value):
            previous = getattr(clip, attribute)
            if previous != value:
                setattr(clip, attribute, value)
                writes.append((attribute, previous))
        with _undo_step(song):
            try:
                for source, target in (("gain", "gain"), ("pitchCoarse", "pitch_coarse"),
                                       ("pitchFine", "pitch_fine"), ("warping", "warping"),
                                       ("warpMode", "warp_mode")):
                    if source in changes:
                        write(target, _change_value(changes[source]))
                if requested_markers:
                    if not clip.looping:
                        if start >= clip.loop_end:
                            write("loop_end", end)
                            write("loop_start", start)
                        else:
                            write("loop_start", start)
                            write("loop_end", end)
                    if clip.warping:
                        if start >= clip.end_marker:
                            write("end_marker", end)
                            write("start_marker", start)
                        else:
                            write("start_marker", start)
                            write("end_marker", end)
            except Exception as error:
                try:
                    for attribute, previous in reversed(writes):
                        setattr(clip, attribute, previous)
                except Exception as rollback_error:
                    raise RuntimeError(f"audio clip edit failed: {error}; rollback failed: {rollback_error}; use Live undo") from error
                raise
        return _audio_clip_state(song, track_id, clip_id, state_version + 1)

def handle_crop_audio_clip(song, method, params, state_version, application=None, fingerprint=None):
    if method == "crop_audio_clip":
        track_id, clip_id = params["trackId"], params["clipId"]
        clip, _ = _audio_clip(song, track_id, clip_id)
        if _audio_clip_state(song, track_id, clip_id, state_version) != params["before"]:
            raise ValueError("audio clip identity or state changed")
        if not callable(getattr(clip, "crop", None)):
            raise ValueError("native audio crop API required")
        start, end = (clip.loop_start, clip.loop_end) if clip.looping or not clip.warping else (clip.start_marker, clip.end_marker)
        if not math.isfinite(start) or not math.isfinite(end) or end <= start:
            raise ValueError("invalid audio crop interval")
        with _undo_step(song):
            clip.crop()
        return _audio_clip_state(song, track_id, clip_id, state_version + 1)

def handle_quantize_audio_clip(song, method, params, state_version, application=None, fingerprint=None):
    if method == "quantize_audio_clip":
        track_id, clip_id = params["trackId"], params["clipId"]
        clip, _ = _audio_clip(song, track_id, clip_id)
        if _audio_clip_state(song, track_id, clip_id, state_version) != params["before"]:
            raise ValueError("audio clip identity or state changed")
        if float(song.swing_amount) != params["beforeSwingAmount"]:
            raise ValueError("song swing amount changed")
        if not clip.warping or not callable(getattr(clip, "quantize", None)):
            raise ValueError("warped audio quantization API required")
        grids = {
            "1_4": "rec_q_quarter", "1_8": "rec_q_eight", "1_8_triplet": "rec_q_eight_triplet",
            "1_8_and_triplet": "rec_q_eight_eight_triplet", "1_16": "rec_q_sixtenth",
            "1_16_triplet": "rec_q_sixtenth_triplet", "1_16_and_triplet": "rec_q_sixtenth_sixtenth_triplet",
            "1_32": "rec_q_thirtysecond",
        }
        if params["grid"] not in grids:
            raise ValueError("unsupported audio quantization grid")
        amount = params["amount"]
        if isinstance(amount, bool) or not isinstance(amount, (int, float)) or not math.isfinite(amount) or not 0 <= amount <= 1:
            raise ValueError("amount must be a finite number from zero to one")
        native_grid = getattr(getattr(getattr(Live, "Song", None), "RecordingQuantization", None), grids[params["grid"]], None)
        if native_grid is None:
            raise ValueError("native audio quantization grid unavailable")
        with _undo_step(song):
            clip.quantize(native_grid, amount)
        return _audio_clip_state(song, track_id, clip_id, state_version + 1)

def handle_add_audio_warp_marker(song, method, params, state_version, application=None, fingerprint=None):
    if method == "add_audio_warp_marker":
        track_id, clip_id = params["trackId"], params["clipId"]
        clip, _ = _audio_clip(song, track_id, clip_id)
        before = _audio_clip_state(song, track_id, clip_id, state_version)
        if before != params["before"]:
            raise ValueError("audio clip identity or state changed")
        if not clip.warping or not callable(getattr(clip, "add_warp_marker", None)):
            raise ValueError("warped audio marker creation API required")
        beat = params["beatTime"]
        if isinstance(beat, bool) or not isinstance(beat, (int, float)) or not math.isfinite(beat):
            raise ValueError("marker beat time must be a finite number")
        if any(marker["beatTime"] == beat for marker in before["warpMarkers"]["markers"]):
            raise ValueError("warp marker already exists at beat time")
        marker = {"beat_time": beat}
        if "sampleTime" in params:
            sample = params["sampleTime"]
            if isinstance(sample, bool) or not isinstance(sample, (int, float)) or not math.isfinite(sample) or sample < 0:
                raise ValueError("sampleTime must be a finite nonnegative number")
            marker["sample_time"] = sample
        else:
            convert_time = getattr(clip, "beat_to_sample_time", None)
            if not callable(convert_time):
                raise ValueError("native beat-to-sample conversion API required")
            sample_rate = getattr(clip, "sample_rate", None)
            if not isinstance(sample_rate, (int, float)) or not math.isfinite(sample_rate) or sample_rate <= 0:
                raise ValueError("native source sample rate unavailable")
            marker["sample_time"] = convert_time(beat) / sample_rate
        native_markers = clip.warp_markers
        if not native_markers:
            raise ValueError("native warp marker specification type unavailable")
        specification = type(native_markers[0])(**marker)
        with _undo_step(song):
            clip.add_warp_marker(specification)
        return _audio_clip_state(song, track_id, clip_id, state_version + 1)

def handle_remove_audio_warp_marker(song, method, params, state_version, application=None, fingerprint=None):
    if method == "remove_audio_warp_marker":
        track_id, clip_id = params["trackId"], params["clipId"]
        clip, _ = _audio_clip(song, track_id, clip_id)
        before = _audio_clip_state(song, track_id, clip_id, state_version)
        if before != params["before"]:
            raise ValueError("audio clip identity or state changed")
        if not clip.warping or not callable(getattr(clip, "remove_warp_marker", None)):
            raise ValueError("warped audio marker removal API required")
        beat = params["beatTime"]
        if isinstance(beat, bool) or not isinstance(beat, (int, float)) or not math.isfinite(beat):
            raise ValueError("marker beat time must be a finite number")
        markers = before["warpMarkers"]["markers"]
        index = next((i for i, marker in enumerate(markers) if marker["beatTime"] == beat), -1)
        if index < 0 or index == len(markers) - 1:
            raise ValueError("unknown or hidden terminal warp marker")
        with _undo_step(song):
            clip.remove_warp_marker(beat)
        return _audio_clip_state(song, track_id, clip_id, state_version + 1)

def handle_move_audio_warp_marker(song, method, params, state_version, application=None, fingerprint=None):
    if method == "move_audio_warp_marker":
        track_id, clip_id = params["trackId"], params["clipId"]
        clip, _ = _audio_clip(song, track_id, clip_id)
        before = _audio_clip_state(song, track_id, clip_id, state_version)
        if before != params["before"]:
            raise ValueError("audio clip identity or state changed")
        if not clip.warping or not callable(getattr(clip, "move_warp_marker", None)):
            raise ValueError("warped audio marker movement API required")
        beat, target = params["beatTime"], params["targetBeatTime"]
        if isinstance(beat, bool) or isinstance(target, bool) or not isinstance(beat, (int, float)) or not isinstance(target, (int, float)) or not math.isfinite(beat) or not math.isfinite(target):
            raise ValueError("marker beat times must be finite numbers")
        markers = before["warpMarkers"]["markers"]
        index = next((i for i, marker in enumerate(markers) if marker["beatTime"] == beat), -1)
        if index < 0 or index == len(markers) - 1:
            raise ValueError("unknown or hidden terminal warp marker")
        if (index > 0 and target <= markers[index - 1]["beatTime"]) or (index < len(markers) - 2 and target >= markers[index + 1]["beatTime"]):
            raise ValueError("warp marker cannot cross or overlap a neighbor")
        if beat == target:
            raise ValueError("warp marker movement must change beat time")
        with _undo_step(song):
            clip.move_warp_marker(beat, target - beat)
        return _audio_clip_state(song, track_id, clip_id, state_version + 1)

def handle_create_audio_clip(song, method, params, state_version, application=None, fingerprint=None):
    if method == "create_audio_clip":
        track, _, slot = _clip_slot(song, params["trackId"], params["clipId"])
        if not track.has_audio_input or track.is_frozen:
            raise ValueError("track cannot host imported audio clips")
        if slot.has_clip:
            raise ValueError("clip slot already contains a clip")
        path = params["sourcePath"]
        if not os.path.isabs(path) or not os.path.isfile(path):
            raise ValueError("sourcePath must reference an absolute regular audio file")
        source = os.stat(path)
        descriptor = {"size": str(source.st_size), "mtimeNs": str(source.st_mtime_ns),
                      "device": str(source.st_dev), "inode": str(source.st_ino)}
        if descriptor != params["sourceFile"]:
            raise ValueError("source file changed after planning")
        song.begin_undo_step()
        try:
            slot.create_audio_clip(path)
            if "name" in params:
                slot.clip.name = params["name"]
        finally:
            song.end_undo_step()
        result = _clip_list(song, params["trackId"], state_version + 1)
        result["importedFile"] = {"path": path, **descriptor}
        return result

# Bridge dispatch for this domain.
def _dispatch_0(song, request, method, params, state_version, application, fingerprint):
    return handle_add_audio_warp_marker(song, method, params, state_version, application, fingerprint)

def _dispatch_1(song, request, method, params, state_version, application, fingerprint):
    return handle_create_audio_clip(song, method, params, state_version, application, fingerprint)

def _dispatch_2(song, request, method, params, state_version, application, fingerprint):
    return handle_crop_audio_clip(song, method, params, state_version, application, fingerprint)

def _dispatch_3(song, request, method, params, state_version, application, fingerprint):
    return handle_get_audio_clip_state(song, method, params, state_version, application, fingerprint)

def _dispatch_4(song, request, method, params, state_version, application, fingerprint):
    return handle_get_audio_source_beat_times(song, method, params, state_version, application, fingerprint)

def _dispatch_5(song, request, method, params, state_version, application, fingerprint):
    return handle_move_audio_warp_marker(song, method, params, state_version, application, fingerprint)

def _dispatch_6(song, request, method, params, state_version, application, fingerprint):
    return handle_quantize_audio_clip(song, method, params, state_version, application, fingerprint)

def _dispatch_7(song, request, method, params, state_version, application, fingerprint):
    return handle_remove_audio_warp_marker(song, method, params, state_version, application, fingerprint)

def _dispatch_8(song, request, method, params, state_version, application, fingerprint):
    return handle_set_audio_clip_state(song, method, params, state_version, application, fingerprint)

def dispatch(song, request, method, params, state_version, application, fingerprint):
    handlers = {
        "add_audio_warp_marker": _dispatch_0,
        "create_audio_clip": _dispatch_1,
        "crop_audio_clip": _dispatch_2,
        "get_audio_clip_state": _dispatch_3,
        "get_audio_source_beat_times": _dispatch_4,
        "move_audio_warp_marker": _dispatch_5,
        "quantize_audio_clip": _dispatch_6,
        "remove_audio_warp_marker": _dispatch_7,
        "set_audio_clip_state": _dispatch_8,
    }
    return handlers[method](song, request, method, params, state_version, application, fingerprint)
