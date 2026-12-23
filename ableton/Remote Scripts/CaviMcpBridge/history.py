"""Dispatch handlers for history."""

def handle_get_history_state(song, method, params, state_version, application=None, fingerprint=None):
    if method == "get_history_state":
        return {"stateVersion": state_version, "canUndo": bool(song.can_undo), "canRedo": bool(song.can_redo)}

def handle_undo(song, method, params, state_version, application=None, fingerprint=None):
    if method in ("undo", "redo"):
        if method == "undo":
            if not song.can_undo:
                raise ValueError("undo is not available")
            song.undo()
        else:
            if not song.can_redo:
                raise ValueError("redo is not available")
            song.redo()
        return {"stateVersion": state_version + 1, "canUndo": bool(song.can_undo), "canRedo": bool(song.can_redo)}
