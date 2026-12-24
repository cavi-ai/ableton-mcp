"""Dispatch handlers for clip launch write."""

try:
    from .live_helpers import CLIP_QUANTIZATION_NAMES, _clip_slot, _scene_launch_context, _set_clip_slot_stop_button
except ImportError:
    from live_helpers import CLIP_QUANTIZATION_NAMES, _clip_slot, _scene_launch_context, _set_clip_slot_stop_button

def handle_stop_all_clips(song, method, params, state_version, application=None, fingerprint=None):
    if method == "stop_all_clips":
        if params.get("expectedStateVersion") != state_version:
            raise ValueError("session state version changed")
        playing = []
        for index, track in enumerate(song.tracks):
            clip_ids = [f"track-{index}:clip-{slot_index}" for slot_index, slot in enumerate(getattr(track, "clip_slots", ()))
                        if slot.has_clip and slot.clip.is_playing]
            playing.append({"trackId": f"track-{index}", "clipIds": clip_ids})
        if playing != params["before"]:
            raise ValueError("session playback changed since observation")
        if not any(entry["clipIds"] for entry in playing):
            raise ValueError("no clips are playing")
        song.stop_all_clips()
        return {"stateVersion": state_version + 1, "stopped": playing}

def handle_set_clip_slot_stop_button(song, method, params, state_version, application=None, fingerprint=None):
    if method == "set_clip_slot_stop_button":
        return _set_clip_slot_stop_button(song, params, state_version)

def handle_launch_scene(song, method, params, state_version, application=None, fingerprint=None):
    if method == "launch_scene":
        force_legato = params.get("forceLegato", False)
        if type(force_legato) is not bool:
            raise ValueError("forceLegato must be boolean")
        before = _scene_launch_context(song, params, state_version)
        if type(params.get("expectedStateVersion")) is not int or params["expectedStateVersion"] != state_version or before != params.get("before"):
            raise ValueError("scene launch context changed; review a fresh plan")
        index = int(params["sceneId"][6:])
        song.scenes[index].fire(force_legato=force_legato)
        return {"stateVersion": state_version + 1, "sceneId": params["sceneId"], "forceLegato": force_legato,
                "launchRequested": True, "playbackVerified": False,
                "limitation": "Live accepted the scene fire request; inspect transport, clips, recording and musical context after launch. Quantization and follow actions can change subsequent playback."}

def handle_launch_clip(song, method, params, state_version, application=None, fingerprint=None):
    if method in ("launch_clip", "stop_clip"):
        track, _, slot = _clip_slot(song, params["trackId"], params["clipId"])
        if method == "launch_clip":
            if bool(getattr(track, "is_foldable", False)) and any(
                    bool(item.arm) for item in song.tracks if getattr(item, "can_be_armed", True)):
                raise ValueError("Group slot launch requires all tracks unarmed; record into an individual Session slot")
            recording = ("recordLengthBeats" in params or "beforeRecording" in params or
                         not slot.has_clip and getattr(track, "can_be_armed", True) and bool(track.arm))
            if recording:
                if type(params.get("expectedStateVersion")) is not int or params["expectedStateVersion"] != state_version:
                    raise ValueError("Session recording state version changed")
                try:
                    from .session_recording import source
                except ImportError:
                    from session_recording import source
                before = source(song, params, state_version)
                if before != params.get("beforeRecording"):
                    raise ValueError("Session recording context changed; review a fresh plan")
            fire_args = {}
            if "recordLengthBeats" in params:
                fire_args["record_length"] = params["recordLengthBeats"]
            if "launchQuantization" in params:
                value = params["launchQuantization"]
                if type(value) is not int or value < 0 or value >= len(CLIP_QUANTIZATION_NAMES):
                    raise ValueError("launchQuantization must be a native clip launch quantization value")
                # Clip.launch_quantization includes Global at zero; fire()
                # takes Song.Quantization, whose zero means no quantization.
                native_quantization = song.clip_trigger_quantization if value == 0 else value - 1
                fire_args["launch_quantization"] = native_quantization
            slot.fire(**fire_args)
        else:
            slot.stop()
        observed = {"stateVersion": state_version + 1, "trackId": params["trackId"], "clipId": params["clipId"],
                    "isPlaying": slot.clip.is_playing if slot.has_clip else False}
        if method == "launch_clip" and "launchQuantization" in params:
            observed["launchQuantizationOverride"] = params["launchQuantization"]
        if method == "launch_clip" and "recordLengthBeats" in params:
            observed["recordLengthBeats"] = params["recordLengthBeats"]
        if method == "launch_clip" and recording:
            observed.update(recordingRequested=True, recordingVerified=False,
                            limitation="Live accepted the recording request; inspect the clip's recording state, length and content before relying on the take.")
        return observed

# Bridge dispatch for this domain.
def _dispatch_0(song, request, method, params, state_version, application, fingerprint):
    return handle_launch_clip(song, method, params, state_version, application, fingerprint)

def _dispatch_1(song, request, method, params, state_version, application, fingerprint):
    return handle_launch_scene(song, method, params, state_version, application, fingerprint)

def _dispatch_2(song, request, method, params, state_version, application, fingerprint):
    return handle_set_clip_slot_stop_button(song, method, params, state_version, application, fingerprint)

def _dispatch_3(song, request, method, params, state_version, application, fingerprint):
    return handle_stop_all_clips(song, method, params, state_version, application, fingerprint)

def dispatch(song, request, method, params, state_version, application, fingerprint):
    handlers = {
        "launch_clip": _dispatch_0,
        "launch_scene": _dispatch_1,
        "set_clip_slot_stop_button": _dispatch_2,
        "stop_all_clips": _dispatch_3,
        "stop_clip": _dispatch_0,
    }
    return handlers[method](song, request, method, params, state_version, application, fingerprint)
