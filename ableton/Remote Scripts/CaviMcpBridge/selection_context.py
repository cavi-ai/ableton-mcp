"""Read-only selected track, scene, device, displayed clip, and highlighted slot."""
try:
    from .live_helpers import _track_type
    from .live_helpers import _set_fingerprint
except ImportError:
    from live_helpers import _track_type
    from live_helpers import _set_fingerprint


def read(song, state_version):
    view = song.view
    selected_track = getattr(view, "selected_track", None)
    selected_scene = getattr(view, "selected_scene", None)
    detail_clip = getattr(view, "detail_clip", None)
    highlighted_slot = getattr(view, "highlighted_clip_slot", None)
    result = {"stateVersion": state_version, "setFingerprint": _set_fingerprint(song),
              "selectedTrack": None, "selectedScene": None, "selectedDevice": None,
              "detailClip": None, "highlightedClipSlot": None}
    owners = [(f"track-{index}", track, _track_type(track)) for index, track in enumerate(song.tracks)]
    owners += [(f"return-{index}", track, "return") for index, track in enumerate(song.return_tracks)]
    owners.append(("master", song.master_track, "master"))

    def selected_device(devices, prefix, selected):
        for index, device in enumerate(devices):
            device_id = f"{prefix}{index}"
            if device == selected:
                return {"deviceId": device_id, "name": device.name}
            if not bool(getattr(device, "can_have_chains", False)):
                continue
            for kind, chains in (("chain", getattr(device, "chains", ())),
                                 ("return-chain", getattr(device, "return_chains", ()))):
                for chain_index, chain in enumerate(chains):
                    found = selected_device(chain.devices, f"{device_id}/{kind}-{chain_index}/device-", selected)
                    if found:
                        return found
        return None

    for owner_id, track, kind in owners:
        if track == selected_track:
            result["selectedTrack"] = {"id": owner_id, "name": getattr(track, "name", "Main"), "type": kind}
            selected = getattr(getattr(track, "view", None), "selected_device", None)
            if selected is not None:
                found = selected_device(getattr(track, "devices", ()), f"{owner_id}:device-", selected)
                if found:
                    result["selectedDevice"] = {"trackId": owner_id, **found}
        if not owner_id.startswith("track-"):
            continue
        for index, slot in enumerate(getattr(track, "clip_slots", ())):
            clip_id = f"{owner_id}:clip-{index}"
            if slot == highlighted_slot:
                result["highlightedClipSlot"] = {"trackId": owner_id, "clipId": clip_id, "hasClip": bool(slot.has_clip)}
            if slot.has_clip and slot.clip == detail_clip:
                result["detailClip"] = {"trackId": owner_id, "clipId": clip_id, "name": slot.clip.name,
                                        "location": "session", "type": "audio" if getattr(slot.clip, "is_audio_clip", False) else "midi"}
        if kind == "group":
            continue
        for index, clip in enumerate(getattr(track, "arrangement_clips", ())):
            if clip == detail_clip:
                result["detailClip"] = {"trackId": owner_id, "clipId": f"{owner_id}:arrangement-clip-{index}",
                                        "name": clip.name, "location": "arrangement",
                                        "type": "audio" if getattr(clip, "is_audio_clip", False) else "midi"}
    for index, scene in enumerate(song.scenes):
        if scene == selected_scene:
            result["selectedScene"] = {"id": f"scene-{index}", "name": scene.name}
            break
    return result

# Bridge dispatch for this domain.
def dispatch(song, request, method, params, state_version, application, fingerprint):
    return read(song, state_version)
