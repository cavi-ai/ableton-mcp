"""Method table for Live bridge dispatch."""
import importlib

try:
    from .live_helpers import _set_fingerprint
except ImportError:
    from live_helpers import _set_fingerprint


def _load(module_name):
    if __package__:
        return importlib.import_module("." + module_name, __package__)
    return importlib.import_module(module_name)


def _call(module_name, handler_name, song, request, method, params, state_version, application, fingerprint):
    return getattr(_load(module_name), handler_name)(
        song, request, method, params, state_version, application, fingerprint)


def _dispatch_delete_session_object(song, request, method, params, state_version, application, fingerprint):
    if request.get("method") in ("get_clip_removal_source", "delete_clip", "delete_arrangement_clip") or (request.get("method") == "delete_session_object" and request.get("params", {}).get("target", {}).get("targetType") == "clip"):
        return _call('clip_removal', 'dispatch', song, request, method, params, state_version, application, fingerprint)
    if method == 'get_scene_removal_context' or method == 'delete_session_object' and params.get('target',{}).get('targetType') == 'scene':
        return _call('scene_removal', 'dispatch', song, request, method, params, state_version, application, fingerprint)
    if method == 'get_track_removal_context' or method == 'delete_session_object' and params.get('target',{}).get('targetType') == 'track':
        return _call('track_removal', 'dispatch', song, request, method, params, state_version, application, fingerprint)
    if method == "get_return_removal_context" or method == "delete_session_object" and params.get("target",{}).get("targetType") == "return":
        return _call('return_removal', 'dispatch', song, request, method, params, state_version, application, fingerprint)
    if method == "delete_session_object":
        return _call('session_write', 'dispatch', song, request, method, params, state_version, application, fingerprint)
    raise ValueError(f"unsupported method {method}")

def _dispatch_duplicate_session_object(song, request, method, params, state_version, application, fingerprint):
    if method == 'get_scene_duplication_context' or method == 'duplicate_session_object' and params.get('target',{}).get('targetType') == 'scene':
        return _call('scene_duplication', 'dispatch', song, request, method, params, state_version, application, fingerprint)
    if method == "get_track_copy_context" or method == "duplicate_session_object" and params.get("target",{}).get("targetType") == "track":
        return _call('track_copy', 'dispatch', song, request, method, params, state_version, application, fingerprint)
    if method == "duplicate_session_object":
        return _call('session_write', 'dispatch', song, request, method, params, state_version, application, fingerprint)
    raise ValueError(f"unsupported method {method}")

def _dispatch_rename_session_object(song, request, method, params, state_version, application, fingerprint):
    if method == "get_session_object_name_context" or (method == "rename_session_object" and params.get("target", {}).get("targetType") in ("track", "return", "scene")):
        return _call('session_names', 'dispatch', song, request, method, params, state_version, application, fingerprint)
    if method == "rename_session_object":
        return _call('session_write', 'dispatch', song, request, method, params, state_version, application, fingerprint)
    raise ValueError(f"unsupported method {method}")

def _dispatch_set_midi_note_properties(song, request, method, params, state_version, application, fingerprint):
    if method == 'get_midi_note_edit_context' or (method == 'set_midi_note_properties' and params.get('operation') is None):
        return _call('midi_note_edit', 'dispatch', song, request, method, params, state_version, application, fingerprint)
    if method in ("get_midi_clip_notes_extended", "set_midi_note_properties", "transform_midi_notes"):
        return _call('midi_notes', 'dispatch', song, request, method, params, state_version, application, fingerprint)
    raise ValueError(f"unsupported method {method}")

def _dispatch_set_transport_recording_context(song, request, method, params, state_version, application, fingerprint):
    if method == "get_transport_seek_context" or (method == "set_transport_recording_context" and "currentSongTime" in params.get("changes", {})):
        return _call('transport_seek', 'dispatch', song, request, method, params, state_version, application, fingerprint)
    if method == "set_transport_recording_context":
        return _call('transport_write', 'dispatch', song, request, method, params, state_version, application, fingerprint)
    raise ValueError(f"unsupported method {method}")

def _dispatch_transform_midi_notes(song, request, method, params, state_version, application, fingerprint):
    if method == 'transform_midi_notes' and isinstance(params.get('operation'), dict) and params['operation'].get('type') == 'scaleTime':
        return _call('midi_time_scaling', 'dispatch', song, request, method, params, state_version, application, fingerprint)
    if method == "get_midi_retrograde_context" or (method == "transform_midi_notes" and isinstance(params.get("operation"), dict) and params["operation"].get("type") == "reverseTime"):
        return _call('midi_retrograde', 'dispatch', song, request, method, params, state_version, application, fingerprint)
    if method in ("get_midi_clip_notes_extended", "set_midi_note_properties", "transform_midi_notes"):
        return _call('midi_notes', 'dispatch', song, request, method, params, state_version, application, fingerprint)
    raise ValueError(f"unsupported method {method}")

DISPATCH = {
    "add_audio_warp_marker": ("audio_clip_write", "dispatch"),
    "adjust_rack_macro_count": ("device_write", "dispatch"),
    "adopt_instrument_comparison": ("performance_write", "dispatch"),
    "analyze_arrangement_section": ("arrangement_section", "dispatch"),
    "analyze_midi_parts": ("midi_parts_write", "dispatch"),
    "arm_track": ("track_arming", "dispatch"),
    "audition_arrangement_passage": ("arrangement_audition", "dispatch"),
    "capture_live_audio": ("audio_capture", "dispatch"),
    "capture_midi_session": ("midi_capture", "dispatch"),
    "capture_session_scene": ("scene_capture", "dispatch"),
    "copy_arrangement_clip_to_track": ("arrangement_copy", "dispatch"),
    "copy_device_ab_slot": ("device_ab", "dispatch"),
    "create_arrangement_audio_clip": ("arrangement_audio", "dispatch"),
    "create_arrangement_cue_point": ("cue_points", "dispatch"),
    "create_arrangement_midi_clip": ("arrangement_creation", "dispatch"),
    "create_audio_clip": ("audio_clip_write", "dispatch"),
    "create_clip_mixer_envelope": ("clip_envelope", "dispatch"),
    "create_clip_parameter_envelope": ("clip_envelope", "dispatch"),
    "create_groove": ("clip_groove", "dispatch"),
    "create_midi_clip": ("midi_import_write", "dispatch"),
    "create_midi_import_clip": ("midi_import_write", "dispatch"),
    "create_rack_chain": ("device_write", "dispatch"),
    "create_return_track": ("mixer_write", "dispatch"),
    "create_scene": ("session_write", "dispatch"),
    "create_track": ("session_write", "dispatch"),
    "crop_audio_clip": ("audio_clip_write", "dispatch"),
    "crop_midi_clip": ("midi_crop", "dispatch"),
    "delete_arrangement_clip": ("clip_removal", "dispatch"),
    "delete_arrangement_cue_point": ("cue_points", "dispatch"),
    "delete_clip": ("clip_removal", "dispatch"),
    "delete_device": ("device_write", "dispatch"),
    "delete_rack_macro_variation": ("device_write", "dispatch"),
    "delete_session_object": _dispatch_delete_session_object,
    "duplicate_arrangement_clip": ("arrangement_copy", "dispatch"),
    "duplicate_clip": ("clip_duplication", "dispatch"),
    "duplicate_clip_loop": ("clip_timing_write", "dispatch"),
    "duplicate_midi_clip_variations": ("midi_parts_write", "dispatch"),
    "duplicate_session_object": _dispatch_duplicate_session_object,
    "export_looper_clip": ("looper_export", "dispatch"),
    "finish_arrangement_take": ("arrangement_recording", "dispatch"),
    "finish_beat_repeat_fill": ("beat_repeat_fill", "dispatch"),
    "finish_live_audio_capture": ("audio_capture", "dispatch"),
    "finish_session_arrangement_recording": ("session_arrangement", "dispatch"),
    "finish_session_clip_hold": ("clip_hold", "dispatch"),
    "get_arrangement_audio_import_target": ("arrangement_audio", "dispatch"),
    "get_arrangement_audition_source": ("arrangement_audition", "dispatch"),
    "get_arrangement_clip_name_context": ("clip_names", "dispatch"),
    "get_arrangement_copy_source": ("arrangement_copy", "dispatch"),
    "get_arrangement_creation_target": ("arrangement_creation", "dispatch"),
    "get_arrangement_cue_jump_context": ("cue_jump", "dispatch"),
    "get_arrangement_duplicate_source": ("arrangement_copy", "dispatch"),
    "get_arrangement_move_source": ("arrangement_move", "dispatch"),
    "get_arrangement_recording_source": ("arrangement_recording", "dispatch"),
    "get_arrangement_return_source": ("arrangement_return", "dispatch"),
    "get_arrangement_take": ("arrangement_recording", "dispatch"),
    "get_audio_capture_source": ("audio_capture", "dispatch"),
    "get_audio_clip_reverse_source": ("audio_reverse", "dispatch"),
    "get_audio_clip_state": ("audio_clip_write", "dispatch"),
    "get_audio_export_source": ("audio_export", "dispatch"),
    "get_audio_midi_sketch_source": ("audio_midi_sketch", "dispatch"),
    "get_audio_source_beat_times": ("audio_clip_write", "dispatch"),
    "get_beat_repeat_fill": ("beat_repeat_fill", "dispatch"),
    "get_beat_repeat_fill_source": ("beat_repeat_fill", "dispatch"),
    "get_beat_repeat_performance_context": ("beat_repeat", "dispatch"),
    "get_bridge_protocol": ("bridge_protocol_read", "dispatch"),
    "get_browser_items": ("browser_write", "dispatch"),
    "get_browser_load_context": ("browser_load", "dispatch"),
    "get_browser_preview_context": ("browser_preview", "dispatch"),
    "get_clip_duplication_source": ("clip_duplication", "dispatch"),
    "get_clip_envelope_creation_context": ("clip_envelope", "dispatch"),
    "get_clip_envelope_replacement_context": ("clip_envelope", "dispatch"),
    "get_clip_groove_context": ("clip_groove", "dispatch"),
    "get_clip_groove_removal_context": ("clip_groove", "dispatch"),
    "get_clip_launch_edit_context": ("clip_launch", "dispatch"),
    "get_clip_loop_edit_context": ("clip_loop_edit", "dispatch"),
    "get_clip_mixer_envelope": ("clip_envelope", "dispatch"),
    "get_clip_mixer_envelope_creation_context": ("clip_envelope", "dispatch"),
    "get_clip_mute_edit_context": ("clip_mute", "dispatch"),
    "get_clip_parameter_envelope": ("clip_envelope_read", "dispatch"),
    "get_clip_removal_source": ("clip_removal", "dispatch"),
    "get_clip_timing": ("clip_timing_write", "dispatch"),
    "get_crossfader_context": ("crossfader", "dispatch"),
    "get_device_ab_context": ("device_ab", "dispatch"),
    "get_device_activation_context": ("device_bypass", "dispatch"),
    "get_device_activation_edit_context": ("device_bypass", "dispatch"),
    "get_device_chain_snapshot": ("state_snapshot_write", "dispatch"),
    "get_device_hierarchy": ("device_write", "dispatch"),
    "get_device_parameter_display_context": ("parameter_display", "dispatch"),
    "get_device_parameter_edit_context": ("device_write", "dispatch"),
    "get_device_preset_source": ("device_preset", "dispatch"),
    "get_device_sidechain_edit_context": ("sidechain_routing", "dispatch"),
    "get_device_sidechain_routing": ("mixer_write", "dispatch"),
    "get_factory_browser_items": ("browser_write", "dispatch"),
    "get_history_state": ("history", "dispatch"),
    "get_instrument_comparison": ("performance_write", "dispatch"),
    "get_instrument_comparison_adoption_source": ("performance_write", "dispatch"),
    "get_instrument_comparison_source": ("performance_write", "dispatch"),
    "get_live_audio_capture": ("audio_capture", "dispatch"),
    "get_live_navigation_context": ("live_navigation", "dispatch"),
    "get_live_object_colors": ("object_colors", "dispatch"),
    "get_live_state": ("live_state", "dispatch"),
    "get_looper_export_context": ("looper_export", "dispatch"),
    "get_looper_performance_context": ("looper", "dispatch"),
    "get_master_mixer_edit_context": ("master_mixer", "dispatch"),
    "get_midi_capture_context": ("midi_capture", "dispatch"),
    "get_midi_clip_marker_context": ("midi_clip_markers", "dispatch"),
    "get_midi_clip_notes": ("midi_notes", "dispatch"),
    "get_midi_clip_notes_extended": ("midi_notes", "dispatch"),
    "get_midi_clip_variation_context": ("midi_parts_write", "dispatch"),
    "get_midi_crop_context": ("midi_crop", "dispatch"),
    "get_midi_export_source": ("midi_export", "dispatch"),
    "get_midi_import_target": ("midi_import", "dispatch"),
    "get_midi_note_edit_context": ("midi_note_edit", "dispatch"),
    "get_midi_note_insertion_context": ("midi_insertion", "dispatch"),
    "get_midi_note_removal_context": ("midi_note_removal", "dispatch"),
    "get_midi_note_selection": ("midi_note_selection", "dispatch"),
    "get_midi_retrograde_context": ("midi_retrograde", "dispatch"),
    "get_mixer_panning_context": ("panning", "dispatch"),
    "get_parameter_automation_context": ("parameter_automation", "dispatch"),
    "get_parameter_override_context": ("manual_override", "dispatch"),
    "get_rack_performance_context": ("rack_performance", "dispatch"),
    "get_recording_setup_source": ("recording_setup", "dispatch"),
    "get_return_mixer_edit_context": ("return_mixer", "dispatch"),
    "get_return_removal_context": ("return_removal", "dispatch"),
    "get_return_routing": ("mixer_write", "dispatch"),
    "get_scene_duplication_context": ("scene_duplication", "dispatch"),
    "get_scene_launch_context": ("session_write", "dispatch"),
    "get_scene_removal_context": ("scene_removal", "dispatch"),
    "get_selected_parameter_context": ("selected_control", "dispatch"),
    "get_selected_parameter_edit_context": ("selected_control", "dispatch"),
    "get_selection_context": ("selection_context", "dispatch"),
    "get_session_arrangement_recording": ("session_arrangement", "dispatch"),
    "get_session_arrangement_source": ("session_arrangement", "dispatch"),
    "get_session_clip_arrangement_source": ("clip_list", "dispatch"),
    "get_session_clip_entry_context": ("clip_entry", "dispatch"),
    "get_session_clip_hold": ("clip_hold", "dispatch"),
    "get_session_clip_hold_source": ("clip_hold", "dispatch"),
    "get_session_clip_name_context": ("clip_names", "dispatch"),
    "get_session_midi_overdub_context": ("session_overdub", "dispatch"),
    "get_session_object_name_context": ("session_names", "dispatch"),
    "get_session_orientation": ("session_orientation", "dispatch"),
    "get_session_recording_source": ("session_recording", "dispatch"),
    "get_session_scene_capture_context": ("scene_capture", "dispatch"),
    "get_set_mixer": ("mixer_write", "dispatch"),
    "get_simpler_sample_state": ("simpler_sample", "dispatch"),
    "get_song_musical_context": ("song_musical_context", "dispatch"),
    "get_take_lane_context": ("take_lanes", "dispatch"),
    "get_track_arm_context": ("track_arming", "dispatch"),
    "get_track_bounce_source": ("track_bounce", "dispatch"),
    "get_track_copy_context": ("track_copy", "dispatch"),
    "get_track_freeze_source": ("track_freeze", "dispatch"),
    "get_track_freeze_state": ("track_structure", "dispatch"),
    "get_track_grouping_source": ("track_grouping", "dispatch"),
    "get_track_grouping_status": ("track_grouping", "dispatch"),
    "get_track_midi_routing": ("track_routing_write", "dispatch"),
    "get_track_mixer": ("track_mixer", "dispatch"),
    "get_track_mixer_edit_context": ("track_mixer", "dispatch"),
    "get_track_removal_context": ("track_removal", "dispatch"),
    "get_track_routing": ("track_routing_write", "dispatch"),
    "get_track_routing_edit_context": ("track_routing", "dispatch"),
    "get_track_send_edit_context": ("track_send", "dispatch"),
    "get_track_signal_activity": ("signal_activity", "dispatch"),
    "get_track_state_snapshot": ("state_snapshot_write", "dispatch"),
    "get_track_ungrouping_source": ("track_grouping", "dispatch"),
    "get_track_ungrouping_status": ("track_grouping", "dispatch"),
    "get_track_volume_edit_context": ("track_volume", "dispatch"),
    "get_transport_context": ("transport_context", "dispatch"),
    "get_transport_recording_context": ("transport_recording_context", "dispatch"),
    "get_transport_seek_context": ("transport_seek", "dispatch"),
    "hold_session_clip": ("clip_hold", "dispatch"),
    "insert_midi_notes": ("midi_insertion", "dispatch"),
    "inspect_midi_import": ("midi_import", "dispatch"),
    "jump_to_arrangement_cue_point": ("cue_jump", "dispatch"),
    "launch_clip": ("clip_launch_write", "dispatch"),
    "launch_scene": ("clip_launch_write", "dispatch"),
    "list_arrangement_clips": ("clip_list", "dispatch"),
    "list_arrangement_cue_points": ("cue_points", "dispatch"),
    "list_browser_roots": ("browser_write", "dispatch"),
    "list_clips": ("clip_list", "dispatch"),
    "list_device_parameters": ("device_write", "dispatch"),
    "list_devices": ("device_write", "dispatch"),
    "list_scenes": ("scene_list", "dispatch"),
    "list_tracks": ("track_list", "dispatch"),
    "load_browser_item": ("browser_write", "dispatch"),
    "load_factory_browser_item": ("browser_write", "dispatch"),
    "load_simpler_sample": ("simpler_sample", "dispatch"),
    "map_rack_macro_to_parameter": ("device_write", "dispatch"),
    "move_arrangement_clip": ("arrangement_move", "dispatch"),
    "move_audio_warp_marker": ("audio_clip_write", "dispatch"),
    "move_device": ("device_write", "dispatch"),
    "move_device_to_chain": ("device_write", "dispatch"),
    "override_parameter_automation": ("manual_override", "dispatch"),
    "panic": ("transport_write", "dispatch"),
    "perform_beat_repeat_fill": ("beat_repeat_fill", "dispatch"),
    "place_session_clip_in_arrangement": ("clip_list", "dispatch"),
    "prepare_clip_groove_removal": ("clip_groove", "dispatch"),
    "prepare_instrument_comparison": ("performance_write", "dispatch"),
    "quantize_audio_clip": ("audio_clip_write", "dispatch"),
    "randomize_rack_macros": ("device_write", "dispatch"),
    "re_enable_parameter_automation": ("parameter_automation", "dispatch"),
    "recall_rack_macro_variation": ("device_write", "dispatch"),
    "record_arrangement_take": ("arrangement_recording", "dispatch"),
    "record_session_arrangement": ("session_arrangement", "dispatch"),
    "redo": ("history", "dispatch"),
    "remove_audio_warp_marker": ("audio_clip_write", "dispatch"),
    "remove_midi_notes": ("midi_note_removal", "dispatch"),
    "rename_arrangement_clip": ("clip_names", "dispatch"),
    "rename_arrangement_cue_point": ("cue_points", "dispatch"),
    "rename_rack_chain": ("device_write", "dispatch"),
    "rename_rack_macro": ("device_write", "dispatch"),
    "rename_session_object": _dispatch_rename_session_object,
    "replace_midi_notes": ("midi_notes", "dispatch"),
    "return_tracks_to_arrangement": ("arrangement_return", "dispatch"),
    "route_tracks_to_bus": ("track_routing_write", "dispatch"),
    "route_tracks_to_return_bus": ("track_routing_write", "dispatch"),
    "search_browser_items": ("browser_write", "dispatch"),
    "search_browser_roots": ("browser_write", "dispatch"),
    "select_audio_clip_reverse_source": ("audio_reverse", "dispatch"),
    "select_device_ab_slot": ("device_ab", "dispatch"),
    "select_device_preset_source": ("device_preset", "dispatch"),
    "select_instrument_comparison": ("performance_write", "dispatch"),
    "select_midi_export_source": ("midi_export", "dispatch"),
    "select_midi_import_target": ("midi_import", "dispatch"),
    "set_audio_clip_state": ("audio_clip_write", "dispatch"),
    "set_beat_repeat_enabled": ("beat_repeat", "dispatch"),
    "set_beat_repeat_grid": ("beat_repeat", "dispatch"),
    "set_beat_repeat_interval": ("beat_repeat", "dispatch"),
    "set_browser_preview": ("browser_preview", "dispatch"),
    "set_bulk_track_mixer": ("track_mixer", "dispatch"),
    "set_clip_parameter_envelope": ("clip_envelope", "dispatch"),
    "set_clip_slot_stop_button": ("clip_launch_write", "dispatch"),
    "set_clip_timing": ("clip_timing_write", "dispatch"),
    "set_crossfader_state": ("crossfader", "dispatch"),
    "set_device_active": ("device_bypass", "dispatch"),
    "set_device_chain_snapshot": ("state_snapshot_write", "dispatch"),
    "set_device_parameter_display": ("parameter_display", "dispatch"),
    "set_device_parameters": ("device_write", "dispatch"),
    "set_device_sidechain_routing": ("sidechain_routing", "dispatch"),
    "set_drum_pad_state": ("device_write", "dispatch"),
    "set_groove": ("clip_groove", "dispatch"),
    "set_group_fold_state": ("track_structure", "dispatch"),
    "set_group_system_snapshot": ("state_snapshot_write", "dispatch"),
    "set_live_object_colors": ("object_colors", "dispatch"),
    "set_looper_state": ("looper", "dispatch"),
    "set_master_mixer": ("master_mixer", "dispatch"),
    "set_midi_clip_markers": ("midi_clip_markers", "dispatch"),
    "set_midi_note_properties": _dispatch_set_midi_note_properties,
    "set_mixer_panning": ("panning", "dispatch"),
    "set_rack_chain_mixer": ("device_write", "dispatch"),
    "set_rack_chain_note_routing": ("device_write", "dispatch"),
    "set_rack_macro_mapping_edge": ("device_write", "dispatch"),
    "set_return_mixer": ("return_mixer", "dispatch"),
    "set_scene_launch_quantization": ("session_write", "dispatch"),
    "set_scene_musical_context": ("session_write", "dispatch"),
    "set_selected_parameter": ("selected_control", "dispatch"),
    "set_session_clip_entry": ("clip_entry", "dispatch"),
    "set_session_midi_overdub": ("session_overdub", "dispatch"),
    "set_simpler_manual_slices": ("simpler_sample", "dispatch"),
    "set_simpler_sample_region": ("simpler_sample", "dispatch"),
    "set_song_musical_context": ("song_musical_write", "dispatch"),
    "set_tempo": ("transport_write", "dispatch"),
    "set_track_freeze_state": ("track_structure", "dispatch"),
    "set_track_midi_routing": ("track_routing_write", "dispatch"),
    "set_track_mixer": ("track_mixer", "dispatch"),
    "set_track_routing": ("track_routing", "dispatch"),
    "set_track_send_db": ("track_send", "dispatch"),
    "set_track_state_snapshot": ("state_snapshot_write", "dispatch"),
    "set_track_volume_db": ("track_volume", "dispatch"),
    "set_transport_context": ("transport_write", "dispatch"),
    "set_transport_recording_context": _dispatch_set_transport_recording_context,
    "show_live_object": ("live_navigation", "dispatch"),
    "stop_all_clips": ("clip_launch_write", "dispatch"),
    "stop_clip": ("clip_launch_write", "dispatch"),
    "store_rack_macro_variation": ("device_write", "dispatch"),
    "transform_midi_notes": _dispatch_transform_midi_notes,
    "transport_play": ("transport_write", "dispatch"),
    "transport_stop": ("transport_write", "dispatch"),
    "undo": ("history", "dispatch"),
}

SKIP_FINGERPRINT = {
    "capture_session_scene",
    "copy_arrangement_clip_to_track",
    "create_arrangement_audio_clip",
    "create_arrangement_midi_clip",
    "delete_arrangement_clip",
    "delete_clip",
    "duplicate_arrangement_clip",
    "finish_session_arrangement_recording",
    "finish_session_clip_hold",
    "get_arrangement_audio_import_target",
    "get_arrangement_copy_source",
    "get_arrangement_creation_target",
    "get_arrangement_duplicate_source",
    "get_arrangement_move_source",
    "get_clip_removal_source",
    "get_device_preset_source",
    "get_session_arrangement_recording",
    "get_session_arrangement_source",
    "get_session_clip_hold",
    "get_session_clip_hold_source",
    "get_session_midi_overdub_context",
    "get_session_scene_capture_context",
    "hold_session_clip",
    "move_arrangement_clip",
    "record_session_arrangement",
    "select_device_preset_source",
    "set_session_midi_overdub",
}

def dispatch(song, request, state_version, application=None):
    method = request.get("method")
    params = request.get("params", {})
    if method is None:
        request["method"]
    handler = DISPATCH.get(method)
    skip_fingerprint = method in SKIP_FINGERPRINT or (
        method == "delete_session_object" and isinstance(params, dict)
        and params.get("target", {}).get("targetType") == "clip")
    fingerprint = None if skip_fingerprint else _set_fingerprint(song)
    if handler is None:
        raise ValueError(f"unsupported method {method}")
    if isinstance(handler, tuple):
        module_name, handler_name = handler
        handler = getattr(_load(module_name), handler_name)
    return handler(song, request, method, params, state_version, application, fingerprint)
