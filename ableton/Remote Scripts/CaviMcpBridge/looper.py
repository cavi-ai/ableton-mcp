"""Dispatch handlers for looper."""

try:
    from .live_helpers import _device, _looper_performance_context
except ImportError:
    from live_helpers import _device, _looper_performance_context

def handle_get_looper_performance_context(song, method, params, state_version, application=None, fingerprint=None):
    if method == "get_looper_performance_context":
        return _looper_performance_context(song, params["trackId"], params["deviceId"], state_version)

def handle_set_looper_state(song, method, params, state_version, application=None, fingerprint=None):
    if method == "set_looper_state":
        if params.get("expectedStateVersion") != state_version:
            raise ValueError("Looper state version changed")
        before = _looper_performance_context(song, params["trackId"], params["deviceId"], state_version)
        if params.get("before") != before:
            raise ValueError("Looper performance context changed")
        target_state = params["targetState"]
        if target_state not in ("Stop", "Record", "Play", "Overdub"):
            raise ValueError("unknown Looper target state")
        state_record = before["controls"]["State"]
        if not state_record["enabled"] or not state_record["quantized"]:
            raise ValueError("Looper State control is unavailable")
        choices = state_record["valueItems"]
        if choices.count(target_state) != 1:
            raise ValueError("Looper target state is not an exact native choice")
        target_value = state_record["min"] + choices.index(target_state)
        if target_value > state_record["max"] or target_value == state_record["value"]:
            raise ValueError("Looper target state is unavailable or already selected")
        _, _, device = _device(song, params["trackId"], params["deviceId"])
        device.parameters[int(state_record["id"].removeprefix("parameter-"))].value = target_value
        observed = _looper_performance_context(song, params["trackId"], params["deviceId"], state_version + 1)
        observed["targetState"] = target_state
        observed["stateParameterMatchesTarget"] = observed["controls"]["State"]["displayValue"] == target_state
        return observed

# Bridge dispatch for this domain.
def _dispatch_0(song, request, method, params, state_version, application, fingerprint):
    return handle_get_looper_performance_context(song, method, params, state_version, application, fingerprint)

def _dispatch_1(song, request, method, params, state_version, application, fingerprint):
    return handle_set_looper_state(song, method, params, state_version, application, fingerprint)

def dispatch(song, request, method, params, state_version, application, fingerprint):
    handlers = {
        "get_looper_performance_context": _dispatch_0,
        "set_looper_state": _dispatch_1,
    }
    return handlers[method](song, request, method, params, state_version, application, fingerprint)
