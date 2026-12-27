"""Dispatch handlers for browser write."""

try:
    from .live_helpers import BROWSER_ROOTS, _browser_item, _browser_item_record, _device_owner, _search_browser_items
    from .device_write import handle_list_devices
except ImportError:
    from live_helpers import BROWSER_ROOTS, _browser_item, _browser_item_record, _device_owner, _search_browser_items
    from device_write import handle_list_devices

def handle_list_browser_roots(song, method, params, state_version, application=None, fingerprint=None):
    if method == "list_browser_roots":
        roots = []
        for root in BROWSER_ROOTS:
            try:
                item = _browser_item(application, root, [])
            except (AttributeError, RuntimeError):
                roots.append({"root": root, "available": False, "item": None, "totalChildren": None})
            else:
                roots.append({"root": root, "available": True,
                              "item": _browser_item_record(item), "totalChildren": len(item.children)})
        return {"stateVersion": state_version, "roots": roots}

def handle_search_browser_roots(song, method, params, state_version, application=None, fingerprint=None):
    if method == "search_browser_roots":
        roots = params.get("roots", BROWSER_ROOTS)
        if (not isinstance(roots, (list, tuple)) or not roots
                or any(root not in BROWSER_ROOTS for root in roots) or len(set(roots)) != len(roots)):
            raise ValueError("browser roots must be unique known roots")
        query = params.get("query")
        max_depth = params.get("maxDepth")
        limit = params.get("limit")
        max_visited = params.get("maxVisited", 10000)
        if not isinstance(query, str) or not query.strip():
            raise ValueError("browser query must be nonempty")
        if not isinstance(max_depth, int) or isinstance(max_depth, bool) or not 1 <= max_depth <= 16:
            raise ValueError("browser depth must be an integer from 1 to 16")
        if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 200:
            raise ValueError("browser limit must be an integer from 1 to 200")
        if not isinstance(max_visited, int) or isinstance(max_visited, bool) or not 1 <= max_visited <= 50000:
            raise ValueError("browser scan budget must be an integer from 1 to 50000")
        results, searched, unavailable = [], [], []
        visited, reason = 0, None

        def visit(parent, path, depth, found, root):
            nonlocal visited, reason
            if depth >= max_depth:
                return
            for child in parent.children:
                if visited >= max_visited:
                    reason = "scan_limit"
                    return
                visited += 1
                child_path = path + [child.name]
                if query.casefold() in child.name.casefold():
                    found.append({"root": root, **_browser_item_record(child), "path": child_path})
                    if len(results) + len(found) > limit:
                        reason = "result_limit"
                        return
                if child.is_folder:
                    visit(child, child_path, depth + 1, found, root)
                    if reason:
                        return

        for root in roots:
            try:
                found = []
                visit(_browser_item(application, root, []), [], 0, found, root)
            except (AttributeError, RuntimeError):
                unavailable.append(root)
                continue
            searched.append(root)
            results.extend(found)
            if reason:
                break
        return {"stateVersion": state_version, "query": query, "searchedRoots": searched,
                "unavailableRoots": unavailable, "results": results[:limit],
                "visitedItems": visited, "truncated": reason is not None, "truncationReason": reason}

def handle_get_browser_items(song, method, params, state_version, application=None, fingerprint=None):
    if method in ("get_browser_items", "get_factory_browser_items"):
        item = _browser_item(application, params["root"], params.get("path", []))
        children = item.children
        total_children = len(children)
        offset = params.get("offset", 0)
        limit = params.get("limit")
        if not isinstance(offset, int) or isinstance(offset, bool) or offset < 0:
            raise ValueError("browser offset must be a non-negative integer")
        if limit is not None and (not isinstance(limit, int) or isinstance(limit, bool) or limit < 1 or limit > 200):
            raise ValueError("browser limit must be an integer from 1 to 200")
        end = total_children if limit is None else min(offset + limit, total_children)
        return {
            "stateVersion": state_version, "root": params["root"], "path": params.get("path", []),
            "item": _browser_item_record(item),
            "children": [_browser_item_record(child) for child in children[offset:end]],
            "totalChildren": total_children,
            "nextOffset": end if end < total_children else None,
        }

def handle_search_browser_items(song, method, params, state_version, application=None, fingerprint=None):
    if method == "search_browser_items":
        return {
            "stateVersion": state_version, "root": params["root"], "path": params.get("path", []),
            "query": params["query"],
            "results": _search_browser_items(
                application, params["root"], params.get("path", []), params["query"],
                params["maxDepth"], params["limit"],
            ),
        }

def handle_load_browser_item(song, method, params, state_version, application=None, fingerprint=None):
    if method in ("load_browser_item", "load_factory_browser_item"):
        try:
            from . import browser_load
        except ImportError:
            import browser_load
        browser_load.validate(song, application, params, state_version)
        item = _browser_item(application, params["root"], params["path"])
        if not item.is_loadable:
            raise ValueError("Live browser item is not loadable")
        _, track = _device_owner(song, params["trackId"])
        current_devices = handle_list_devices(song, "list_devices", {"trackId": params["trackId"]}, state_version)
        if current_devices != params["before"]:
            raise ValueError("target device chain changed")
        if params.get("beforeClipTopology") is not None:
            current_clips = [{"id": f"{params['trackId']}:clip-{index}",
                              "hasClip": bool(slot.has_clip),
                              "name": slot.clip.name if slot.has_clip else None}
                             for index, slot in enumerate(track.clip_slots)]
            if current_clips != params["beforeClipTopology"]:
                raise ValueError("target Session clips changed")
        before_objects = tuple(getattr(track, "devices", ()))
        before_clips = tuple(slot.clip if slot.has_clip else None for slot in track.clip_slots) if hasattr(track, "clip_slots") else None
        before_topology = browser_load.capture(song)
        previous_track = song.view.selected_track
        load_error, selection_restored = None, False
        try:
            song.view.selected_track = track
            application.browser.load_item(item)
        except Exception as error:
            load_error = str(error)
        finally:
            try:
                song.view.selected_track = previous_track
                selection_restored = song.view.selected_track == previous_track
            except Exception:
                pass
        try:
            track_effect = browser_load.effects(song, before_topology)
        except Exception as error:
            track_effect = {"kind": "unavailable", "inspectionError": str(error)}
        result_track_id = browser_load.owner_id(song, track)
        target_inspection_error = None
        try:
            if result_track_id is None:
                raise ValueError("browser load target was removed; re-read track identities")
            after_objects = tuple(getattr(track, "devices", ()))
            added = [index for index, device in enumerate(after_objects)
                     if not any(device == old for old in before_objects)]
            removed = [index for index, device in enumerate(before_objects)
                       if not any(device == new for new in after_objects)]
            survivors_before = [device for device in before_objects if any(device == new for new in after_objects)]
            survivors_after = [device for device in after_objects if any(device == old for old in before_objects)]
            old_order_preserved = len(survivors_before) == len(survivors_after) and all(
                old == new for old, new in zip(survivors_before, survivors_after))
            kind = "unconfirmed"
            if len(added) == 1 and not removed and old_order_preserved:
                kind = "inserted"
            elif len(added) == 1 and len(removed) == 1 and added[0] == removed[0] and old_order_preserved:
                kind = "replaced"
            elif added or removed or not old_order_preserved:
                kind = "complex_change"
            effect = {"kind": kind, "insertedIndex": added[0] if len(added) == 1 else None,
                      "deviceId": f"{result_track_id}:device-{added[0]}" if len(added) == 1 else None,
                      "removedIndices": removed, "oldOrderPreserved": old_order_preserved}
            clip_effect = None
            if before_clips is not None:
                after_clips = tuple(slot.clip if slot.has_clip else None for slot in track.clip_slots)
                clip_added = [index for index, clip in enumerate(after_clips)
                              if clip is not None and (index >= len(before_clips) or before_clips[index] is None
                                  or clip != before_clips[index])]
                clip_removed = [index for index, clip in enumerate(before_clips)
                                if clip is not None and (index >= len(after_clips) or after_clips[index] is None
                                    or clip != after_clips[index])]
                clip_kind = "unconfirmed"
                if len(clip_added) == 1 and not clip_removed:
                    clip_kind = "inserted"
                elif len(clip_added) == 1 and clip_removed == clip_added:
                    clip_kind = "replaced"
                elif clip_added or clip_removed or len(before_clips) != len(after_clips):
                    clip_kind = "complex_change"
                clip_effect = {"kind": clip_kind,
                               "clipId": f"{result_track_id}:clip-{clip_added[0]}" if len(clip_added) == 1 else None,
                               "insertedIndex": clip_added[0] if len(clip_added) == 1 else None,
                               "removedIndices": clip_removed}
            device_chain = handle_list_devices(song, "list_devices", {"trackId": result_track_id}, state_version + 1)
        except Exception as error:
            target_inspection_error = str(error)
            effect = {"kind": "unavailable", "deviceId": None}
            clip_effect = {"kind": "unavailable", "clipId": None}
            device_chain = None
        return {"stateVersion": state_version + 1, "trackId": result_track_id,
                "requestedTrackId": params["trackId"], "trackEffect": track_effect,
                "nativeLoadReturned": load_error is None, "loadError": load_error,
                "selectedTrackRestored": selection_restored,
                "loadedItem": _browser_item_record(item), "deviceChainEffect": effect,
                "clipEffect": clip_effect,
                "targetInspectionError": target_inspection_error, "deviceChain": device_chain}

# Bridge dispatch for this domain.
def _dispatch_0(song, request, method, params, state_version, application, fingerprint):
    return handle_get_browser_items(song, method, params, state_version, application, fingerprint)

def _dispatch_1(song, request, method, params, state_version, application, fingerprint):
    return handle_list_browser_roots(song, method, params, state_version, application, fingerprint)

def _dispatch_2(song, request, method, params, state_version, application, fingerprint):
    return handle_load_browser_item(song, method, params, state_version, application, fingerprint)

def _dispatch_3(song, request, method, params, state_version, application, fingerprint):
    return handle_search_browser_items(song, method, params, state_version, application, fingerprint)

def _dispatch_4(song, request, method, params, state_version, application, fingerprint):
    return handle_search_browser_roots(song, method, params, state_version, application, fingerprint)

def dispatch(song, request, method, params, state_version, application, fingerprint):
    handlers = {
        "get_browser_items": _dispatch_0,
        "get_factory_browser_items": _dispatch_0,
        "list_browser_roots": _dispatch_1,
        "load_browser_item": _dispatch_2,
        "load_factory_browser_item": _dispatch_2,
        "search_browser_items": _dispatch_3,
        "search_browser_roots": _dispatch_4,
    }
    return handlers[method](song, request, method, params, state_version, application, fingerprint)
