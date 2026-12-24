"""Dispatch handlers for beat repeat."""

try:
    from .live_helpers import _beat_repeat_performance_context, _device
except ImportError:
    from live_helpers import _beat_repeat_performance_context, _device

def handle_get_beat_repeat_performance_context(song, method, params, state_version, application=None, fingerprint=None):
    if method == "get_beat_repeat_performance_context":
        return _beat_repeat_performance_context(song, params["trackId"], params["deviceId"], state_version)

def handle_set_beat_repeat_grid(song, method, params, state_version, application=None, fingerprint=None):
    if method == "set_beat_repeat_grid":
        if params.get("expectedStateVersion") != state_version:
            raise ValueError("Beat Repeat state version changed")
        before = _beat_repeat_performance_context(song, params["trackId"], params["deviceId"], state_version)
        if params.get("before") != before:
            raise ValueError("Beat Repeat performance context changed")
        grid_value = params.get("gridValue")
        grid_display = params.get("gridDisplayValue")
        matches = [choice for choice in before["gridChoices"]
                   if choice["value"] == grid_value and choice["displayValue"] == grid_display]
        label_matches = [choice for choice in before["gridChoices"]
                         if choice["displayValue"] == grid_display]
        if (type(grid_value) is not int or type(grid_display) is not str or
                len(matches) != 1 or len(label_matches) != 1):
            raise ValueError("exact native Beat Repeat grid choice is unavailable")
        grid = before["controls"]["Grid"]
        if grid_value == grid["value"]:
            raise ValueError("native Beat Repeat Grid is already selected")
        _, _, device = _device(song, params["trackId"], params["deviceId"])
        device.parameters[int(grid["id"].removeprefix("parameter-"))].value = grid_value
        observed = _beat_repeat_performance_context(song, params["trackId"], params["deviceId"], state_version + 1)
        observed["gridParameterMatchesTarget"] = (
            observed["controls"]["Grid"]["value"] == grid_value and
            observed["controls"]["Grid"]["displayValue"] == grid_display)
        observed["gridDisplayValue"] = grid_display
        return observed

def handle_set_beat_repeat_interval(song, method, params, state_version, application=None, fingerprint=None):
    if method == "set_beat_repeat_interval":
        if params.get("expectedStateVersion") != state_version:
            raise ValueError("Beat Repeat state version changed")
        before = _beat_repeat_performance_context(song, params["trackId"], params["deviceId"], state_version)
        if params.get("before") != before:
            raise ValueError("Beat Repeat performance context changed")
        interval_value = params.get("intervalValue")
        interval_display = params.get("intervalDisplayValue")
        matches = [choice for choice in before["intervalChoices"]
                   if choice["value"] == interval_value and choice["displayValue"] == interval_display]
        label_matches = [choice for choice in before["intervalChoices"]
                         if choice["displayValue"] == interval_display]
        if (type(interval_value) is not int or type(interval_display) is not str or
                len(matches) != 1 or len(label_matches) != 1):
            raise ValueError("exact native Beat Repeat interval choice is unavailable")
        interval = before["controls"].get("Interval")
        if interval is None or interval_value == interval["value"]:
            raise ValueError("native Beat Repeat Interval is unavailable or already selected")
        _, _, device = _device(song, params["trackId"], params["deviceId"])
        device.parameters[int(interval["id"].removeprefix("parameter-"))].value = interval_value
        observed = _beat_repeat_performance_context(song, params["trackId"], params["deviceId"], state_version + 1)
        observed["intervalParameterMatchesTarget"] = (
            observed["controls"]["Interval"]["value"] == interval_value and
            observed["controls"]["Interval"]["displayValue"] == interval_display)
        observed["intervalDisplayValue"] = interval_display
        return observed

def handle_set_beat_repeat_enabled(song, method, params, state_version, application=None, fingerprint=None):
    if method == "set_beat_repeat_enabled":
        if params.get("expectedStateVersion") != state_version:
            raise ValueError("Beat Repeat state version changed")
        before = _beat_repeat_performance_context(song, params["trackId"], params["deviceId"], state_version)
        if params.get("before") != before:
            raise ValueError("Beat Repeat performance context changed")
        enabled = params.get("enabled")
        if type(enabled) is not bool:
            raise ValueError("Beat Repeat enabled must be boolean")
        repeat = before["controls"]["Repeat"]
        target = "On" if enabled else "Off"
        if not repeat["enabled"] or not repeat["quantized"] or repeat["valueItems"].count(target) != 1:
            raise ValueError("native Beat Repeat Repeat control is unavailable")
        target_value = repeat["min"] + repeat["valueItems"].index(target)
        if target_value > repeat["max"] or target_value == repeat["value"]:
            raise ValueError("native Beat Repeat Repeat control is unavailable or already selected")
        _, _, device = _device(song, params["trackId"], params["deviceId"])
        device.parameters[int(repeat["id"].removeprefix("parameter-"))].value = target_value
        observed = _beat_repeat_performance_context(song, params["trackId"], params["deviceId"], state_version + 1)
        observed["enabled"] = enabled
        observed["repeatParameterMatchesTarget"] = observed["controls"]["Repeat"]["displayValue"] == target
        return observed

# Bridge dispatch for this domain.
def _dispatch_0(song, request, method, params, state_version, application, fingerprint):
    return handle_get_beat_repeat_performance_context(song, method, params, state_version, application, fingerprint)

def _dispatch_1(song, request, method, params, state_version, application, fingerprint):
    return handle_set_beat_repeat_enabled(song, method, params, state_version, application, fingerprint)

def _dispatch_2(song, request, method, params, state_version, application, fingerprint):
    return handle_set_beat_repeat_grid(song, method, params, state_version, application, fingerprint)

def _dispatch_3(song, request, method, params, state_version, application, fingerprint):
    return handle_set_beat_repeat_interval(song, method, params, state_version, application, fingerprint)

def dispatch(song, request, method, params, state_version, application, fingerprint):
    handlers = {
        "get_beat_repeat_performance_context": _dispatch_0,
        "set_beat_repeat_enabled": _dispatch_1,
        "set_beat_repeat_grid": _dispatch_2,
        "set_beat_repeat_interval": _dispatch_3,
    }
    return handlers[method](song, request, method, params, state_version, application, fingerprint)
