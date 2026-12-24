"""Dispatch handlers for session write."""
import math

try:
    from .live_helpers import CLIP_QUANTIZATION_NAMES, _scene_launch_context, _scene_record, _track_record, _track_type, _undo_step
except ImportError:
    from live_helpers import CLIP_QUANTIZATION_NAMES, _scene_launch_context, _scene_record, _track_record, _track_type, _undo_step

def handle_create_track(song, method, params, state_version, application=None, fingerprint=None):
    if method == "create_track":
        index, kind, name = params.get("index"), params.get("type"), params.get("name")
        if type(index) is not int or not 0 <= index <= len(song.tracks) or kind not in ("midi", "audio") or \
                not isinstance(name, str) or not name.strip():
            raise ValueError("invalid track creation request")
        current = list(song.tracks)
        context = {"count": len(current),
                   "previous": _track_record(song, current[index - 1], index - 1) if index else None,
                   "next": _track_record(song, current[index], index) if index < len(current) else None}
        if params.get("before") != context:
            raise ValueError("track insertion context changed")
        with _undo_step(song):
            try:
                if kind == "midi":
                    song.create_midi_track(index)
                else:
                    song.create_audio_track(index)
                if len(song.tracks) != len(current) + 1 or list(song.tracks[:index]) != current[:index] or \
                        list(song.tracks[index + 1:]) != current[index:]:
                    raise RuntimeError("Live did not insert exactly one track at the requested index")
                song.tracks[index].name = name
                if _track_type(song.tracks[index]) != kind or song.tracks[index].name != name:
                    raise RuntimeError("Live did not create the requested track")
            except Exception as error:
                if len(song.tracks) == len(current) + 1 and list(song.tracks[:index]) == current[:index] and \
                        list(song.tracks[index + 1:]) == current[index:]:
                    try:
                        song.delete_track(index)
                    except Exception as rollback_error:
                        raise RuntimeError(f"track creation failed: {error}; rollback failed: {rollback_error}; use Live undo") from error
                raise
        return {"stateVersion": state_version + 1, "track": {
            "id": f"track-{index}", "name": song.tracks[index].name, "type": kind,
        }}

def handle_get_scene_launch_context(song, method, params, state_version, application=None, fingerprint=None):
    if method == "get_scene_launch_context":
        return _scene_launch_context(song, params, state_version)

def handle_create_scene(song, method, params, state_version, application=None, fingerprint=None):
    if method == "create_scene":
        index, name = params.get("index"), params.get("name")
        if type(index) is not int or not 0 <= index <= len(song.scenes) or \
                not isinstance(name, str) or not name.strip():
            raise ValueError("invalid scene creation request")
        current = list(song.scenes)
        context = {"count": len(current),
                   "previous": _scene_record(current[index - 1], index - 1) if index else None,
                   "next": _scene_record(current[index], index) if index < len(current) else None}
        if params.get("before") != context:
            raise ValueError("scene insertion context changed")
        with _undo_step(song):
            try:
                song.create_scene(index)
                if len(song.scenes) != len(current) + 1 or list(song.scenes[:index]) != current[:index] or \
                        list(song.scenes[index + 1:]) != current[index:]:
                    raise RuntimeError("Live did not insert exactly one scene at the requested index")
                song.scenes[index].name = name
                if song.scenes[index].name != name:
                    raise RuntimeError("Live did not create the requested scene")
            except Exception as error:
                if len(song.scenes) == len(current) + 1 and list(song.scenes[:index]) == current[:index] and \
                        list(song.scenes[index + 1:]) == current[index:]:
                    try:
                        song.delete_scene(index)
                    except Exception as rollback_error:
                        raise RuntimeError(f"scene creation failed: {error}; rollback failed: {rollback_error}; use Live undo") from error
                raise
        return {"stateVersion": state_version + 1, "scene": _scene_record(song.scenes[index], index)}

def handle_set_scene_launch_quantization(song, method, params, state_version, application=None, fingerprint=None):
    if method == "set_scene_launch_quantization":
        if params.get("expectedStateVersion") != state_version:
            raise ValueError("scene state version changed")
        scene_id = params["sceneId"]
        if not isinstance(scene_id, str) or not scene_id.startswith("scene-"):
            raise ValueError("invalid scene ID")
        suffix = scene_id.removeprefix("scene-")
        if not suffix.isascii() or not suffix.isdigit():
            raise ValueError("invalid scene ID")
        index = int(suffix)
        if str(index) != suffix or index >= len(song.scenes):
            raise ValueError("scene ID is noncanonical or unavailable")
        scene = song.scenes[index]
        quantization = getattr(scene, "launch_quantization", None)
        if quantization is None:
            raise ValueError("per-scene launch quantization is not exposed by this Live version")
        current = _scene_record(scene, index)
        if params.get("before") != current:
            raise ValueError("scene identity or launch quantization changed")
        value = params["value"]
        if type(value) is not int or value < 0 or value >= len(CLIP_QUANTIZATION_NAMES):
            raise ValueError("invalid launch quantization")
        if value == int(scene.launch_quantization):
            raise ValueError("scene launch quantization is already selected")
        with _undo_step(song):
            scene.launch_quantization = value
        return {"stateVersion": state_version + 1, "scene": _scene_record(scene, index)}

def handle_set_scene_musical_context(song, method, params, state_version, application=None, fingerprint=None):
    if method == "set_scene_musical_context":
        if params.get("expectedStateVersion") != state_version:
            raise ValueError("scene state version changed")
        scene_id = params["sceneId"]
        if not isinstance(scene_id, str) or not scene_id.startswith("scene-"):
            raise ValueError("invalid scene ID")
        suffix = scene_id.removeprefix("scene-")
        if not suffix.isascii() or not suffix.isdigit() or str(int(suffix)) != suffix or int(suffix) >= len(song.scenes):
            raise ValueError("scene ID is noncanonical or unavailable")
        index = int(suffix)
        scene = song.scenes[index]
        before = _scene_record(scene, index)
        if params.get("before") != before:
            raise ValueError("scene musical context changed")
        changes = params["changes"]
        if not isinstance(changes, dict) or not changes or set(changes) - {"tempo", "timeSignature"}:
            raise ValueError("invalid scene musical changes")
        if "tempo" in changes:
            target = changes["tempo"]
            if not isinstance(target, dict) or before["tempo"].get("supported") is False or type(target.get("enabled")) is not bool:
                raise ValueError("scene tempo is unavailable")
            if target["enabled"] and (type(target.get("bpm")) not in (int, float) or
                                      not math.isfinite(target["bpm"]) or not 20 <= target["bpm"] <= 999):
                raise ValueError("invalid scene tempo")
            if set(target) != ({"enabled", "bpm"} if target["enabled"] else {"enabled"}):
                raise ValueError("invalid scene tempo change")
        if "timeSignature" in changes:
            target = changes["timeSignature"]
            if not isinstance(target, dict) or before["timeSignature"].get("supported") is False or type(target.get("enabled")) is not bool:
                raise ValueError("scene time signature is unavailable")
            if target["enabled"] and (type(target.get("numerator")) is not int or
                                      not 1 <= target["numerator"] <= 99 or
                                      type(target.get("denominator")) is not int or
                                      target["denominator"] not in (1, 2, 4, 8, 16)):
                raise ValueError("invalid scene time signature")
            if set(target) != ({"enabled", "numerator", "denominator"} if target["enabled"] else {"enabled"}):
                raise ValueError("invalid scene time signature change")
        with _undo_step(song):
            if "tempo" in changes:
                target = changes["tempo"]
                scene.tempo_enabled = target["enabled"]
                if target["enabled"]:
                    scene.tempo = target["bpm"]
            if "timeSignature" in changes:
                target = changes["timeSignature"]
                scene.time_signature_enabled = target["enabled"]
                if target["enabled"]:
                    scene.time_signature_numerator = target["numerator"]
                    scene.time_signature_denominator = target["denominator"]
        return {"stateVersion": state_version + 1, "scene": _scene_record(scene, index)}

def handle_rename_session_object(song, method, params, state_version, application=None, fingerprint=None):
    if method == "rename_session_object":
        target = params["target"]
        if target["targetType"] == "clip":
            try:
                from . import clip_names
            except ImportError:
                import clip_names
            before=params.get("before")
            if not isinstance(before,dict):raise ValueError("guarded Session clip name context required")
            expected={"targetType":"clip","trackId":params.get("trackId"),"targetId":params.get("clipId"),
                      "previousName":before.get("clip",{}).get("name"),"name":params.get("name")}
            if target!=expected:raise ValueError("Session clip name target changed")
            result=clip_names.rename(song,{**params,"location":"session"},state_version)
            if result["verified"]:result["target"]={**target,"name":result["observed"]["clip"]["name"]}
            return result
        else:
            raise ValueError("unsupported rename targetType")

def handle_duplicate_session_object(song, method, params, state_version, application=None, fingerprint=None):
    if method == "duplicate_session_object":
        target = params["target"]
        if target["targetType"] == "clip":
            try:
                from .clip_duplication import duplicate
            except ImportError:
                from clip_duplication import duplicate
            if not params.get("before"):
                raise ValueError("guarded clip duplication context required")
            expected = {"targetType": "clip", "trackId": params.get("trackId"), "targetId": params.get("sourceClipId"),
                        "destinationId": params.get("targetClipId"), "name": params["before"].get("source", {}).get("name")}
            if target != expected or params.get("targetTrackId", params.get("trackId")) != params.get("trackId") or "name" in params:
                raise ValueError("clip duplication target changed")
            prefix = str(params.get("trackId")) + ":clip-"
            source_id = params.get("sourceClipId", "")
            if not source_id.startswith(prefix) or not source_id[len(prefix):].isdigit() or params.get("targetClipId") != prefix + str(int(source_id[len(prefix):]) + 1):
                raise ValueError("clip duplication requires the following empty slot")
            return duplicate(song, params, state_version)
        else:
            raise ValueError("unsupported duplication targetType")
        return {"stateVersion": state_version + 1, "target": {
            **target, "name": item.name,
        }}

def handle_delete_session_object(song, method, params, state_version, application=None, fingerprint=None):
    if method == "delete_session_object":
        raise ValueError("unsupported deletion targetType")

# Bridge dispatch for this domain.
def _dispatch_0(song, request, method, params, state_version, application, fingerprint):
    return handle_create_scene(song, method, params, state_version, application, fingerprint)

def _dispatch_1(song, request, method, params, state_version, application, fingerprint):
    return handle_create_track(song, method, params, state_version, application, fingerprint)

def _dispatch_2(song, request, method, params, state_version, application, fingerprint):
    return handle_get_scene_launch_context(song, method, params, state_version, application, fingerprint)

def _dispatch_3(song, request, method, params, state_version, application, fingerprint):
    return handle_set_scene_launch_quantization(song, method, params, state_version, application, fingerprint)

def _dispatch_4(song, request, method, params, state_version, application, fingerprint):
    return handle_set_scene_musical_context(song, method, params, state_version, application, fingerprint)

def _dispatch_5(song, request, method, params, state_version, application, fingerprint):
    return handle_rename_session_object(song, method, params, state_version, application, fingerprint)

def _dispatch_6(song, request, method, params, state_version, application, fingerprint):
    return handle_duplicate_session_object(song, method, params, state_version, application, fingerprint)

def _dispatch_7(song, request, method, params, state_version, application, fingerprint):
    return handle_delete_session_object(song, method, params, state_version, application, fingerprint)

def dispatch(song, request, method, params, state_version, application, fingerprint):
    handlers = {
        "create_scene": _dispatch_0,
        "create_track": _dispatch_1,
        "get_scene_launch_context": _dispatch_2,
        "set_scene_launch_quantization": _dispatch_3,
        "set_scene_musical_context": _dispatch_4,
        "rename_session_object": _dispatch_5,
        "duplicate_session_object": _dispatch_6,
        "delete_session_object": _dispatch_7,
    }
    return handlers[method](song, request, method, params, state_version, application, fingerprint)
