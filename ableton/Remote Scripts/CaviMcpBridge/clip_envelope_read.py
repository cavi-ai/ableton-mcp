"""Dispatch handlers for clip envelope read."""

try:
    from .live_helpers import _clip_slot, _device, _parameter_record
except ImportError:
    from live_helpers import _clip_slot, _device, _parameter_record

def handle_get_clip_parameter_envelope(song, method, params, state_version, application=None, fingerprint=None):
    if method == "get_clip_parameter_envelope":
        _, _, slot = _clip_slot(song, params["trackId"], params["clipId"])
        if not slot.has_clip:
            raise ValueError("clip slot is empty")
        clip = slot.clip
        _, _, device = _device(song, params["trackId"], params["deviceId"])
        parameter_index = int(params["parameterId"].removeprefix("parameter-"))
        parameter = device.parameters[parameter_index]
        envelope = clip.automation_envelope(parameter)
        sample_times = [float(time) for time in params.get("sampleTimes", [])]
        return {
            "stateVersion": state_version,
            "trackId": params["trackId"], "clipId": params["clipId"],
            "deviceId": params["deviceId"], "parameterId": params["parameterId"],
            "clipLengthBeats": float(clip.length), "parameter": _parameter_record(parameter, parameter_index),
            "exists": envelope is not None, "replaced": False,
            "samples": [] if envelope is None else [
                {"time": time, "value": float(envelope.value_at_time(time))} for time in sample_times
            ],
        }

# Bridge dispatch for this domain.
def dispatch(song, request, method, params, state_version, application, fingerprint):
    return handle_get_clip_parameter_envelope(song, method, params, state_version, application, fingerprint)
