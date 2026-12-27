"""Live browser helpers."""

def _browser_item_record(item):
    return {
        "name": item.name, "uri": getattr(item, "uri", None),
        "loadable": bool(item.is_loadable), "folder": bool(item.is_folder),
    }

class _BrowserRootCollection:
    def __init__(self, name, items):
        self.name = name
        self.uri = None
        self.is_loadable = False
        self.is_folder = True
        self.children = items

BROWSER_ROOTS = (
    "audio_effects", "clips", "current_project", "drums", "instruments",
    "legacy_libraries", "max_for_live", "midi_effects", "packs", "plugins", "samples", "sounds",
    "splice", "user_folders", "user_library",
)

def _browser_item(application, root, path):
    if root not in BROWSER_ROOTS and root != "hotswap_target":
        raise ValueError("unknown Live browser root")
    item = getattr(application.browser, root)
    if root in ("user_folders", "legacy_libraries") and not hasattr(item, "children"):
        item = _BrowserRootCollection(
            "User Folders" if root == "user_folders" else "Legacy Libraries", item)
    for name in path:
        matches = [child for child in item.children if child.name == name]
        if len(matches) != 1:
            raise ValueError("Live browser path is missing or ambiguous")
        item = matches[0]
    return item

def _search_browser_items(application, root, path, query, max_depth, limit):
    item = _browser_item(application, root, path)
    needle = query.casefold()
    results = []

    def visit(parent, parent_path, depth):
        if depth >= max_depth or len(results) >= limit:
            return
        for child in parent.children:
            child_path = parent_path + [child.name]
            if needle in child.name.casefold():
                results.append({**_browser_item_record(child), "path": child_path})
                if len(results) >= limit:
                    return
            if child.is_folder:
                visit(child, child_path, depth + 1)
                if len(results) >= limit:
                    return

    visit(item, list(path), 0)
    return results

def _browser_item_record(item):
    return {'name': item.name, 'uri': getattr(item, 'uri', None), 'loadable': bool(item.is_loadable), 'folder': bool(item.is_folder)}

class _BrowserRootCollection:

    def __init__(self, name, items):
        self.name = name
        self.uri = None
        self.is_loadable = False
        self.is_folder = True
        self.children = items
BROWSER_ROOTS = ('audio_effects', 'clips', 'current_project', 'drums', 'instruments', 'legacy_libraries', 'max_for_live', 'midi_effects', 'packs', 'plugins', 'samples', 'sounds', 'splice', 'user_folders', 'user_library')

def _browser_item(application, root, path):
    if root not in BROWSER_ROOTS and root != 'hotswap_target':
        raise ValueError('unknown Live browser root')
    item = getattr(application.browser, root)
    if root in ('user_folders', 'legacy_libraries') and (not hasattr(item, 'children')):
        item = _BrowserRootCollection('User Folders' if root == 'user_folders' else 'Legacy Libraries', item)
    for name in path:
        matches = [child for child in item.children if child.name == name]
        if len(matches) != 1:
            raise ValueError('Live browser path is missing or ambiguous')
        item = matches[0]
    return item

def _search_browser_items(application, root, path, query, max_depth, limit):
    item = _browser_item(application, root, path)
    needle = query.casefold()
    results = []

    def visit(parent, parent_path, depth):
        if depth >= max_depth or len(results) >= limit:
            return
        for child in parent.children:
            child_path = parent_path + [child.name]
            if needle in child.name.casefold():
                results.append({**_browser_item_record(child), 'path': child_path})
                if len(results) >= limit:
                    return
            if child.is_folder:
                visit(child, child_path, depth + 1)
                if len(results) >= limit:
                    return
    visit(item, list(path), 0)
    return results
