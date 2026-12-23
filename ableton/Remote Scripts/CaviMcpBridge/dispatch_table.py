"""Method table for Live bridge dispatch."""
try:
    from .live_helpers import _set_fingerprint
except ImportError:
    from live_helpers import _set_fingerprint

def _arrangement_recording_module():
    try:
        from . import arrangement_recording
    except ImportError:
        import arrangement_recording
    return arrangement_recording

def _audio_capture_module():
    try:
        from . import audio_capture
    except ImportError:
        import audio_capture
    return audio_capture

def _beat_repeat_fill_module():
    try:
        from . import beat_repeat_fill
    except ImportError:
        import beat_repeat_fill
    return beat_repeat_fill

def _clip_hold_module():
    try:
        from . import clip_hold
    except ImportError:
        import clip_hold
    return clip_hold

def _session_arrangement_module():
    try:
        from . import session_arrangement
    except ImportError:
        import session_arrangement
    return session_arrangement

def _block_0(song, request, method, params, state_version, application, fingerprint):
    try:
        from .session_overdub import context, change
    except ImportError:
        from session_overdub import context, change
    return (context if request["method"] == "get_session_midi_overdub_context" else change)(song, request.get("params", {}), state_version)

def _block_1(song, request, method, params, state_version, application, fingerprint):
    module = _session_arrangement_module()
    return {'get_session_arrangement_source': module.source, 'record_session_arrangement': module.start,
            'get_session_arrangement_recording': module.read, 'finish_session_arrangement_recording': module.finish}[request['method']](song, request.get('params', {}), state_version)

def _block_2(song, request, method, params, state_version, application, fingerprint):
    try:
        from .arrangement_audio import target, create
    except ImportError:
        from arrangement_audio import target, create
    return (target if request["method"] == "get_arrangement_audio_import_target" else create)(song, request.get("params", {}), state_version)

def _block_3(song, request, method, params, state_version, application, fingerprint):
    try:
        from .arrangement_creation import target, create
    except ImportError:
        from arrangement_creation import target, create
    return (target if request["method"] == "get_arrangement_creation_target" else create)(song, request.get("params", {}), state_version)

def _block_4(song, request, method, params, state_version, application, fingerprint):
    try:
        from .scene_capture import context, capture
    except ImportError:
        from scene_capture import context, capture
    return (context if request["method"] == "get_session_scene_capture_context" else capture)(song, request.get("params", {}), state_version)

def _block_5(song, request, method, params, state_version, application, fingerprint):
    try:
        from .arrangement_move import source, move
    except ImportError:
        from arrangement_move import source, move
    return (source if request["method"] == "get_arrangement_move_source" else move)(song, request.get("params", {}), state_version)

def _block_6(song, request, method, params, state_version, application, fingerprint):
    try:
        from .clip_removal import source, remove
    except ImportError:
        from clip_removal import source, remove
    method, params = request["method"], request.get("params", {})
    if method == "get_clip_removal_source":
        return source(song, params, state_version)
    if method == "delete_session_object":
        target = params["target"]
        if params.get("trackId", target.get("trackId")) != target.get("trackId") or params.get("clipId", target.get("targetId")) != target.get("targetId"):
            raise ValueError("clip removal target changed")
        params = {**params, "trackId": target.get("trackId"), "clipId": target.get("targetId")}
    params = {**params, "location": "arrangement" if method == "delete_arrangement_clip" else "session"}
    return remove(song, params, state_version)

def _block_7(song, request, method, params, state_version, application, fingerprint):
    try:
        from .arrangement_copy import source, duplicate
    except ImportError:
        from arrangement_copy import source, duplicate
    method, params = request["method"], request.get("params", {})
    same_track = method in ("get_arrangement_duplicate_source", "duplicate_arrangement_clip")
    if same_track:
        params = {**params, "destinationTrackId": params.get("trackId")}
    return (source if method.startswith("get_") else duplicate)(song, params, state_version, same_track=same_track)

def _block_8(song, request, method, params, state_version, application, fingerprint):
    try:
        from .device_preset import source, select
    except ImportError:
        from device_preset import source, select
    if request['method'] == 'get_device_preset_source':
        return source(song, request.get('params', {}), state_version)
    return select(song, request.get('params', {}), state_version, application)

def _block_11(song, request, method, params, state_version, application, fingerprint):
    hold = _clip_hold_module()
    return {"get_session_clip_hold_source": hold.source, "hold_session_clip": hold.start,
            "get_session_clip_hold": hold.read, "finish_session_clip_hold": hold.finish}[method](song, params, state_version)

def _block_13(song, request, method, params, state_version, application, fingerprint):
    try:
        from .bridge_protocol_read import handle_get_bridge_protocol
    except ImportError:
        from bridge_protocol_read import handle_get_bridge_protocol
    return handle_get_bridge_protocol(song, method, params, state_version, application, fingerprint)

def _block_14(song, request, method, params, state_version, application, fingerprint):
    try:
        from . import selection_context
    except ImportError:
        import selection_context
    return selection_context.read(song, state_version)

def _block_15(song, request, method, params, state_version, application, fingerprint):
    try:
        from . import track_grouping
    except ImportError:
        import track_grouping
    handler = {"get_track_grouping_source": track_grouping.source, "get_track_grouping_status": track_grouping.status,
               "get_track_ungrouping_source": track_grouping.ungroup_source, "get_track_ungrouping_status": track_grouping.ungroup_status}[method]
    return handler(song, params, state_version)

def _block_16(song, request, method, params, state_version, application, fingerprint):
    try:
        from . import object_colors
    except ImportError:
        import object_colors
    return (object_colors.source if method == "get_live_object_colors" else object_colors.write)(song, params, state_version)

def _block_17(song, request, method, params, state_version, application, fingerprint):
    try:
        from . import session_orientation
    except ImportError:
        import session_orientation
    return session_orientation.read(song, state_version, application)

def _block_18(song, request, method, params, state_version, application, fingerprint):
    try:
        from . import panning
    except ImportError:
        import panning
    return (panning.context if method == "get_mixer_panning_context" else panning.apply)(song, params, state_version)

def _block_19(song, request, method, params, state_version, application, fingerprint):
    try:
        from . import crossfader
    except ImportError:
        import crossfader
    return (crossfader.context if method == "get_crossfader_context" else crossfader.apply)(song, params, state_version)

def _block_20(song, request, method, params, state_version, application, fingerprint):
    try:
        from . import arrangement_return
    except ImportError:
        import arrangement_return
    return (arrangement_return.source if method == "get_arrangement_return_source" else arrangement_return.start)(song, params, state_version)

def _block_21(song, request, method, params, state_version, application, fingerprint):
    try:
        from . import arrangement_audition
    except ImportError:
        import arrangement_audition
    return (arrangement_audition.source if method == "get_arrangement_audition_source" else arrangement_audition.start)(song, params, state_version)

def _block_22(song, request, method, params, state_version, application, fingerprint):
    try:
        from . import arrangement_section
    except ImportError:
        import arrangement_section
    return arrangement_section.read(song, params, state_version)

def _block_23(song, request, method, params, state_version, application, fingerprint):
    try:
        from . import manual_override
    except ImportError:
        import manual_override
    return (manual_override.source if method == 'get_parameter_override_context' else manual_override.apply)(song, params, state_version)

def _block_24(song, request, method, params, state_version, application, fingerprint):
    try:
        from . import parameter_automation
    except ImportError:
        import parameter_automation
    return (parameter_automation.context if method == 'get_parameter_automation_context' else parameter_automation.apply)(song, params, state_version)

def _block_25(song, request, method, params, state_version, application, fingerprint):
    try:
        from .midi_parts_write import handle_analyze_midi_parts
    except ImportError:
        from midi_parts_write import handle_analyze_midi_parts
    return handle_analyze_midi_parts(song, method, params, state_version, application, fingerprint)

def _block_26(song, request, method, params, state_version, application, fingerprint):
    recording = _arrangement_recording_module()
    return {"get_arrangement_recording_source": recording.source, "record_arrangement_take": recording.start,
            "get_arrangement_take": recording.read, "finish_arrangement_take": recording.finish}[method](song, params, state_version)

def _block_27(song, request, method, params, state_version, application, fingerprint):
    capture = _audio_capture_module()
    return {"get_audio_capture_source": capture.source, "capture_live_audio": capture.start,
            "get_live_audio_capture": capture.read, "finish_live_audio_capture": capture.finish}[method](song, params, state_version)

def _block_28(song, request, method, params, state_version, application, fingerprint):
    fill = _beat_repeat_fill_module()
    return {"get_beat_repeat_fill_source": fill.source, "perform_beat_repeat_fill": fill.start,
            "get_beat_repeat_fill": fill.read, "finish_beat_repeat_fill": fill.finish}[method](song, params, state_version)

def _block_29(song, request, method, params, state_version, application, fingerprint):
    try:
        from .performance_write import handle_get_instrument_comparison_adoption_source
    except ImportError:
        from performance_write import handle_get_instrument_comparison_adoption_source
    return handle_get_instrument_comparison_adoption_source(song, method, params, state_version, application, fingerprint)

def _block_30(song, request, method, params, state_version, application, fingerprint):
    try:
        from .midi_parts_write import handle_get_midi_clip_variation_context
    except ImportError:
        from midi_parts_write import handle_get_midi_clip_variation_context
    return handle_get_midi_clip_variation_context(song, method, params, state_version, application, fingerprint)

def _block_31(song, request, method, params, state_version, application, fingerprint):
    try:
        from .midi_parts_write import handle_duplicate_midi_clip_variations
    except ImportError:
        from midi_parts_write import handle_duplicate_midi_clip_variations
    return handle_duplicate_midi_clip_variations(song, method, params, state_version, application, fingerprint)

def _block_32(song, request, method, params, state_version, application, fingerprint):
    try:
        from . import live_state
    except ImportError:
        import live_state
    return live_state.read(song, state_version, application, fingerprint)

def _block_33(song, request, method, params, state_version, application, fingerprint):
    try:
        from . import midi_export
    except ImportError:
        import midi_export
    return midi_export.source(song, params, state_version) if method == "get_midi_export_source" else midi_export.select(song, params, state_version, application)

def _block_34(song, request, method, params, state_version, application, fingerprint):
    try:
        from .audio_export import source
    except ImportError:
        from audio_export import source
    return source(song, state_version)

def _block_35(song, request, method, params, state_version, application, fingerprint):
    try:
        from .recording_setup import source
    except ImportError:
        from recording_setup import source
    return source(song, params, state_version)

def _block_36(song, request, method, params, state_version, application, fingerprint):
    try:
        from . import transport_context
    except ImportError:
        import transport_context
    return transport_context.read(song, state_version)

def _block_37(song, request, method, params, state_version, application, fingerprint):
    try:
        from .midi_capture import context, capture
    except ImportError:
        from midi_capture import context, capture
    return context(song, state_version) if method == "get_midi_capture_context" else capture(song, params, state_version)

def _block_38(song, request, method, params, state_version, application, fingerprint):
    try:
        from .rack_performance import context
    except ImportError:
        from rack_performance import context
    return context(song, params, state_version)

def _block_39(song, request, method, params, state_version, application, fingerprint):
    try:
        from . import looper_export
    except ImportError:
        import looper_export
    return (looper_export.context if method == "get_looper_export_context" else looper_export.export)(song, params, state_version)

def _block_40(song, request, method, params, state_version, application, fingerprint):
    try:
        from .looper import handle_get_looper_performance_context
    except ImportError:
        from looper import handle_get_looper_performance_context
    return handle_get_looper_performance_context(song, method, params, state_version, application, fingerprint)

def _block_41(song, request, method, params, state_version, application, fingerprint):
    try:
        from .beat_repeat import handle_get_beat_repeat_performance_context
    except ImportError:
        from beat_repeat import handle_get_beat_repeat_performance_context
    return handle_get_beat_repeat_performance_context(song, method, params, state_version, application, fingerprint)

def _block_42(song, request, method, params, state_version, application, fingerprint):
    try:
        from .beat_repeat import handle_set_beat_repeat_grid
    except ImportError:
        from beat_repeat import handle_set_beat_repeat_grid
    return handle_set_beat_repeat_grid(song, method, params, state_version, application, fingerprint)

def _block_43(song, request, method, params, state_version, application, fingerprint):
    try:
        from .beat_repeat import handle_set_beat_repeat_interval
    except ImportError:
        from beat_repeat import handle_set_beat_repeat_interval
    return handle_set_beat_repeat_interval(song, method, params, state_version, application, fingerprint)

def _block_44(song, request, method, params, state_version, application, fingerprint):
    try:
        from .beat_repeat import handle_set_beat_repeat_enabled
    except ImportError:
        from beat_repeat import handle_set_beat_repeat_enabled
    return handle_set_beat_repeat_enabled(song, method, params, state_version, application, fingerprint)

def _block_45(song, request, method, params, state_version, application, fingerprint):
    try:
        from .looper import handle_set_looper_state
    except ImportError:
        from looper import handle_set_looper_state
    return handle_set_looper_state(song, method, params, state_version, application, fingerprint)

def _block_46(song, request, method, params, state_version, application, fingerprint):
    try:
        from .transport_write import handle_set_transport_context
    except ImportError:
        from transport_write import handle_set_transport_context
    return handle_set_transport_context(song, method, params, state_version, application, fingerprint)

def _block_47(song, request, method, params, state_version, application, fingerprint):
    try:
        from .history import handle_get_history_state
    except ImportError:
        from history import handle_get_history_state
    return handle_get_history_state(song, method, params, state_version, application, fingerprint)

def _block_48(song, request, method, params, state_version, application, fingerprint):
    try:
        from .history import handle_undo
    except ImportError:
        from history import handle_undo
    return handle_undo(song, method, params, state_version, application, fingerprint)

def _block_49(song, request, method, params, state_version, application, fingerprint):
    try:
        from . import song_musical_context
    except ImportError:
        import song_musical_context
    return song_musical_context.read(song, state_version)

def _block_50(song, request, method, params, state_version, application, fingerprint):
    try:
        from . import clip_groove
    except ImportError:
        import clip_groove
    return clip_groove.context(song, params, state_version)

def _block_51(song, request, method, params, state_version, application, fingerprint):
    try:
        from .clip_groove import handle_get_clip_groove_removal_context
    except ImportError:
        from clip_groove import handle_get_clip_groove_removal_context
    return handle_get_clip_groove_removal_context(song, method, params, state_version, application, fingerprint)

def _block_52(song, request, method, params, state_version, application, fingerprint):
    try:
        from .clip_groove import handle_set_groove
    except ImportError:
        from clip_groove import handle_set_groove
    return handle_set_groove(song, method, params, state_version, application, fingerprint)

def _block_53(song, request, method, params, state_version, application, fingerprint):
    try:
        from .clip_groove import handle_create_groove
    except ImportError:
        from clip_groove import handle_create_groove
    return handle_create_groove(song, method, params, state_version, application, fingerprint)

def _block_54(song, request, method, params, state_version, application, fingerprint):
    try:
        from . import transport_recording_context
    except ImportError:
        import transport_recording_context
    return transport_recording_context.read(song, state_version)

def _block_55(song, request, method, params, state_version, application, fingerprint):
    try:
        from . import transport_seek
    except ImportError:
        import transport_seek
    return (transport_seek.context if method == "get_transport_seek_context" else transport_seek.seek)(song, params, state_version)

def _block_56(song, request, method, params, state_version, application, fingerprint):
    try:
        from .transport_write import handle_set_transport_recording_context
    except ImportError:
        from transport_write import handle_set_transport_recording_context
    return handle_set_transport_recording_context(song, method, params, state_version, application, fingerprint)

def _block_57(song, request, method, params, state_version, application, fingerprint):
    try:
        from .cue_points import handle_list_arrangement_cue_points
    except ImportError:
        from cue_points import handle_list_arrangement_cue_points
    return handle_list_arrangement_cue_points(song, method, params, state_version, application, fingerprint)

def _block_58(song, request, method, params, state_version, application, fingerprint):
    try:
        from .cue_points import handle_create_arrangement_cue_point
    except ImportError:
        from cue_points import handle_create_arrangement_cue_point
    return handle_create_arrangement_cue_point(song, method, params, state_version, application, fingerprint)

def _block_59(song, request, method, params, state_version, application, fingerprint):
    try:
        from . import cue_jump
    except ImportError:
        import cue_jump
    return (cue_jump.context if method == "get_arrangement_cue_jump_context" else cue_jump.jump)(song, params, state_version)

def _block_60(song, request, method, params, state_version, application, fingerprint):
    try:
        from .cue_points import handle_rename_arrangement_cue_point
    except ImportError:
        from cue_points import handle_rename_arrangement_cue_point
    return handle_rename_arrangement_cue_point(song, method, params, state_version, application, fingerprint)

def _block_61(song, request, method, params, state_version, application, fingerprint):
    try:
        from .track_routing_write import handle_get_track_routing
    except ImportError:
        from track_routing_write import handle_get_track_routing
    return handle_get_track_routing(song, method, params, state_version, application, fingerprint)

def _block_62(song, request, method, params, state_version, application, fingerprint):
    try:
        from . import track_routing
    except ImportError:
        import track_routing
    return (track_routing.context if method == "get_track_routing_edit_context" else track_routing.apply)(song, params, state_version)

def _block_63(song, request, method, params, state_version, application, fingerprint):
    try:
        from .track_routing_write import handle_get_track_midi_routing
    except ImportError:
        from track_routing_write import handle_get_track_midi_routing
    return handle_get_track_midi_routing(song, method, params, state_version, application, fingerprint)

def _block_64(song, request, method, params, state_version, application, fingerprint):
    try:
        from .track_routing_write import handle_set_track_midi_routing
    except ImportError:
        from track_routing_write import handle_set_track_midi_routing
    return handle_set_track_midi_routing(song, method, params, state_version, application, fingerprint)

def _block_65(song, request, method, params, state_version, application, fingerprint):
    try:
        from .track_structure import handle_get_track_freeze_state
    except ImportError:
        from track_structure import handle_get_track_freeze_state
    return handle_get_track_freeze_state(song, method, params, state_version, application, fingerprint)

def _block_66(song, request, method, params, state_version, application, fingerprint):
    try:
        from .track_bounce import source
    except ImportError:
        from track_bounce import source
    return source(song, params, state_version)

def _block_67(song, request, method, params, state_version, application, fingerprint):
    try:
        from .track_freeze import source
    except ImportError:
        from track_freeze import source
    return source(song, params, state_version)

def _block_68(song, request, method, params, state_version, application, fingerprint):
    try:
        from .track_structure import handle_set_track_freeze_state
    except ImportError:
        from track_structure import handle_set_track_freeze_state
    return handle_set_track_freeze_state(song, method, params, state_version, application, fingerprint)

def _block_69(song, request, method, params, state_version, application, fingerprint):
    try:
        from .track_structure import handle_set_group_fold_state
    except ImportError:
        from track_structure import handle_set_group_fold_state
    return handle_set_group_fold_state(song, method, params, state_version, application, fingerprint)

def _block_70(song, request, method, params, state_version, application, fingerprint):
    try:
        from .track_routing_write import handle_route_tracks_to_bus
    except ImportError:
        from track_routing_write import handle_route_tracks_to_bus
    return handle_route_tracks_to_bus(song, method, params, state_version, application, fingerprint)

def _block_71(song, request, method, params, state_version, application, fingerprint):
    try:
        from .track_routing_write import handle_route_tracks_to_return_bus
    except ImportError:
        from track_routing_write import handle_route_tracks_to_return_bus
    return handle_route_tracks_to_return_bus(song, method, params, state_version, application, fingerprint)

def _block_72(song, request, method, params, state_version, application, fingerprint):
    try:
        from .browser_write import handle_list_browser_roots
    except ImportError:
        from browser_write import handle_list_browser_roots
    return handle_list_browser_roots(song, method, params, state_version, application, fingerprint)

def _block_73(song, request, method, params, state_version, application, fingerprint):
    try:
        from .browser_write import handle_search_browser_roots
    except ImportError:
        from browser_write import handle_search_browser_roots
    return handle_search_browser_roots(song, method, params, state_version, application, fingerprint)

def _block_74(song, request, method, params, state_version, application, fingerprint):
    try:
        from . import selected_control
    except ImportError:
        import selected_control
    if method == "get_selected_parameter_context":
        return selected_control.context(song, state_version)
    if method == "get_selected_parameter_edit_context":
        return selected_control.prepare(song, params, state_version)
    return selected_control.apply(song, params, state_version)

def _block_75(song, request, method, params, state_version, application, fingerprint):
    try:
        from . import midi_note_removal
    except ImportError:
        import midi_note_removal
    if method == "get_midi_note_removal_context":
        return midi_note_removal.context(song, params, state_version)
    return midi_note_removal.apply(song, params, state_version)

def _block_76(song, request, method, params, state_version, application, fingerprint):
    try:
        from . import midi_insertion
    except ImportError:
        import midi_insertion
    if method == "get_midi_note_insertion_context":
        return midi_insertion.context(song, params, state_version)
    return midi_insertion.apply(song, params, state_version)

def _block_77(song, request, method, params, state_version, application, fingerprint):
    try:
        from . import browser_preview
    except ImportError:
        import browser_preview
    if method == "get_browser_preview_context":
        return browser_preview.context(song, application, params, state_version)
    return browser_preview.apply(song, application, params, state_version)

def _block_78(song, request, method, params, state_version, application, fingerprint):
    try:
        from .browser_write import handle_get_browser_items
    except ImportError:
        from browser_write import handle_get_browser_items
    return handle_get_browser_items(song, method, params, state_version, application, fingerprint)

def _block_79(song, request, method, params, state_version, application, fingerprint):
    try:
        from .browser_write import handle_search_browser_items
    except ImportError:
        from browser_write import handle_search_browser_items
    return handle_search_browser_items(song, method, params, state_version, application, fingerprint)

def _block_80(song, request, method, params, state_version, application, fingerprint):
    try:
        from . import midi_import
    except ImportError:
        import midi_import
    if method == "get_midi_import_target":
        return midi_import.source(song, params, state_version)
    if method == "select_midi_import_target":
        return midi_import.select(song, params, state_version, application)
    return midi_import.inspect(song, params["identityToken"], state_version)

def _block_81(song, request, method, params, state_version, application, fingerprint):
    try:
        from .browser_load import context
    except ImportError:
        from browser_load import context
    return context(song, application, params, state_version)

def _block_82(song, request, method, params, state_version, application, fingerprint):
    try:
        from .browser_write import handle_load_browser_item
    except ImportError:
        from browser_write import handle_load_browser_item
    return handle_load_browser_item(song, method, params, state_version, application, fingerprint)

def _block_83(song, request, method, params, state_version, application, fingerprint):
    try:
        from .mixer_write import handle_get_set_mixer
    except ImportError:
        from mixer_write import handle_get_set_mixer
    return handle_get_set_mixer(song, method, params, state_version, application, fingerprint)

def _block_84(song, request, method, params, state_version, application, fingerprint):
    try:
        from .mixer_write import handle_get_return_routing
    except ImportError:
        from mixer_write import handle_get_return_routing
    return handle_get_return_routing(song, method, params, state_version, application, fingerprint)

def _block_85(song, request, method, params, state_version, application, fingerprint):
    try:
        from .mixer_write import handle_create_return_track
    except ImportError:
        from mixer_write import handle_create_return_track
    return handle_create_return_track(song, method, params, state_version, application, fingerprint)

def _block_86(song, request, method, params, state_version, application, fingerprint):
    try:
        from . import master_mixer
    except ImportError:
        import master_mixer
    return (master_mixer.context if method == "get_master_mixer_edit_context" else master_mixer.apply)(song, params, state_version)

def _block_87(song, request, method, params, state_version, application, fingerprint):
    try:
        from . import return_mixer
    except ImportError:
        import return_mixer
    return (return_mixer.context if method == "get_return_mixer_edit_context" else return_mixer.apply)(song, params, state_version)

def _block_88(song, request, method, params, state_version, application, fingerprint):
    try:
        from .mixer_write import handle_get_device_sidechain_routing
    except ImportError:
        from mixer_write import handle_get_device_sidechain_routing
    return handle_get_device_sidechain_routing(song, method, params, state_version, application, fingerprint)

def _block_89(song, request, method, params, state_version, application, fingerprint):
    try:
        from . import sidechain_routing
    except ImportError:
        import sidechain_routing
    return (sidechain_routing.context if method == "get_device_sidechain_edit_context" else sidechain_routing.apply)(song, params, state_version)

def _block_90(song, request, method, params, state_version, application, fingerprint):
    try:
        from .audio_midi_sketch import source
    except ImportError:
        from audio_midi_sketch import source
    return source(song, params, state_version)

def _block_91(song, request, method, params, state_version, application, fingerprint):
    try:
        from .audio_clip_write import handle_get_audio_clip_state
    except ImportError:
        from audio_clip_write import handle_get_audio_clip_state
    return handle_get_audio_clip_state(song, method, params, state_version, application, fingerprint)

def _block_92(song, request, method, params, state_version, application, fingerprint):
    try:
        from . import audio_reverse
    except ImportError:
        import audio_reverse
    return (audio_reverse.source(song, params, state_version) if method == "get_audio_clip_reverse_source" else
            audio_reverse.select(song, params, state_version, application))

def _block_93(song, request, method, params, state_version, application, fingerprint):
    try:
        from .audio_clip_write import handle_get_audio_source_beat_times
    except ImportError:
        from audio_clip_write import handle_get_audio_source_beat_times
    return handle_get_audio_source_beat_times(song, method, params, state_version, application, fingerprint)

def _block_94(song, request, method, params, state_version, application, fingerprint):
    try:
        from .audio_clip_write import handle_set_audio_clip_state
    except ImportError:
        from audio_clip_write import handle_set_audio_clip_state
    return handle_set_audio_clip_state(song, method, params, state_version, application, fingerprint)

def _block_95(song, request, method, params, state_version, application, fingerprint):
    try:
        from . import midi_crop
    except ImportError:
        import midi_crop
    return (midi_crop.context if method == 'get_midi_crop_context' else midi_crop.apply)(song, params, state_version)

def _block_96(song, request, method, params, state_version, application, fingerprint):
    try:
        from .audio_clip_write import handle_crop_audio_clip
    except ImportError:
        from audio_clip_write import handle_crop_audio_clip
    return handle_crop_audio_clip(song, method, params, state_version, application, fingerprint)

def _block_97(song, request, method, params, state_version, application, fingerprint):
    try:
        from .audio_clip_write import handle_quantize_audio_clip
    except ImportError:
        from audio_clip_write import handle_quantize_audio_clip
    return handle_quantize_audio_clip(song, method, params, state_version, application, fingerprint)

def _block_98(song, request, method, params, state_version, application, fingerprint):
    try:
        from .audio_clip_write import handle_add_audio_warp_marker
    except ImportError:
        from audio_clip_write import handle_add_audio_warp_marker
    return handle_add_audio_warp_marker(song, method, params, state_version, application, fingerprint)

def _block_99(song, request, method, params, state_version, application, fingerprint):
    try:
        from .audio_clip_write import handle_remove_audio_warp_marker
    except ImportError:
        from audio_clip_write import handle_remove_audio_warp_marker
    return handle_remove_audio_warp_marker(song, method, params, state_version, application, fingerprint)

def _block_100(song, request, method, params, state_version, application, fingerprint):
    try:
        from .audio_clip_write import handle_move_audio_warp_marker
    except ImportError:
        from audio_clip_write import handle_move_audio_warp_marker
    return handle_move_audio_warp_marker(song, method, params, state_version, application, fingerprint)

def _block_101(song, request, method, params, state_version, application, fingerprint):
    try:
        from .song_musical_write import handle_set_song_musical_context
    except ImportError:
        from song_musical_write import handle_set_song_musical_context
    return handle_set_song_musical_context(song, method, params, state_version, application, fingerprint)

def _block_102(song, request, method, params, state_version, application, fingerprint):
    try:
        from . import track_list
    except ImportError:
        import track_list
    return track_list.read(song, state_version)

def _block_103(song, request, method, params, state_version, application, fingerprint):
    try:
        from .state_snapshot_write import handle_get_track_state_snapshot
    except ImportError:
        from state_snapshot_write import handle_get_track_state_snapshot
    return handle_get_track_state_snapshot(song, method, params, state_version, application, fingerprint)

def _block_104(song, request, method, params, state_version, application, fingerprint):
    try:
        from .state_snapshot_write import handle_get_device_chain_snapshot
    except ImportError:
        from state_snapshot_write import handle_get_device_chain_snapshot
    return handle_get_device_chain_snapshot(song, method, params, state_version, application, fingerprint)

def _block_105(song, request, method, params, state_version, application, fingerprint):
    try:
        from .state_snapshot_write import handle_set_device_chain_snapshot
    except ImportError:
        from state_snapshot_write import handle_set_device_chain_snapshot
    return handle_set_device_chain_snapshot(song, method, params, state_version, application, fingerprint)

def _block_106(song, request, method, params, state_version, application, fingerprint):
    try:
        from .state_snapshot_write import handle_set_group_system_snapshot
    except ImportError:
        from state_snapshot_write import handle_set_group_system_snapshot
    return handle_set_group_system_snapshot(song, method, params, state_version, application, fingerprint)

def _block_107(song, request, method, params, state_version, application, fingerprint):
    try:
        from .state_snapshot_write import handle_set_track_state_snapshot
    except ImportError:
        from state_snapshot_write import handle_set_track_state_snapshot
    return handle_set_track_state_snapshot(song, method, params, state_version, application, fingerprint)

def _block_108(song, request, method, params, state_version, application, fingerprint):
    try:
        from .session_write import handle_create_track
    except ImportError:
        from session_write import handle_create_track
    return handle_create_track(song, method, params, state_version, application, fingerprint)

def _block_109(song, request, method, params, state_version, application, fingerprint):
    try:
        from .session_recording import source
    except ImportError:
        from session_recording import source
    return source(song, params, state_version)

def _block_110(song, request, method, params, state_version, application, fingerprint):
    try:
        from . import track_volume
    except ImportError:
        import track_volume
    return (track_volume.source if method == "get_track_volume_edit_context" else track_volume.apply)(song, params, state_version)

def _block_111(song, request, method, params, state_version, application, fingerprint):
    try:
        from . import track_send
    except ImportError:
        import track_send
    return (track_send.source if method == "get_track_send_edit_context" else track_send.apply)(song, params, state_version)

def _block_112(song, request, method, params, state_version, application, fingerprint):
    try:
        from . import track_mixer
    except ImportError:
        import track_mixer
    return track_mixer.read(song, params, state_version)

def _block_113(song, request, method, params, state_version, application, fingerprint):
    try:
        from .signal_activity import snapshot
    except ImportError:
        from signal_activity import snapshot
    return snapshot(song, params, state_version)

def _block_114(song, request, method, params, state_version, application, fingerprint):
    try:
        from . import scene_list
    except ImportError:
        import scene_list
    return scene_list.read(song, state_version)

def _block_115(song, request, method, params, state_version, application, fingerprint):
    try:
        from . import take_lanes
    except ImportError:
        import take_lanes
    return take_lanes.context(song, params, state_version)

def _block_116(song, request, method, params, state_version, application, fingerprint):
    try:
        from .session_write import handle_get_scene_launch_context
    except ImportError:
        from session_write import handle_get_scene_launch_context
    return handle_get_scene_launch_context(song, method, params, state_version, application, fingerprint)

def _block_117(song, request, method, params, state_version, application, fingerprint):
    try:
        from . import simpler_sample
    except ImportError:
        import simpler_sample
    handler = {"get_simpler_sample_state": simpler_sample.source, "load_simpler_sample": simpler_sample.load,
               "set_simpler_sample_region": simpler_sample.set_region, "set_simpler_manual_slices": simpler_sample.set_manual_slices}[method]
    return handler(song, params, state_version)

def _block_118(song, request, method, params, state_version, application, fingerprint):
    try:
        from .session_write import handle_create_scene
    except ImportError:
        from session_write import handle_create_scene
    return handle_create_scene(song, method, params, state_version, application, fingerprint)

def _block_119(song, request, method, params, state_version, application, fingerprint):
    try:
        from .session_write import handle_set_scene_launch_quantization
    except ImportError:
        from session_write import handle_set_scene_launch_quantization
    return handle_set_scene_launch_quantization(song, method, params, state_version, application, fingerprint)

def _block_120(song, request, method, params, state_version, application, fingerprint):
    try:
        from .session_write import handle_set_scene_musical_context
    except ImportError:
        from session_write import handle_set_scene_musical_context
    return handle_set_scene_musical_context(song, method, params, state_version, application, fingerprint)

def _block_121(song, request, method, params, state_version, application, fingerprint):
    try:
        from . import session_names
    except ImportError:
        import session_names
    return (session_names.context if method == "get_session_object_name_context" else session_names.rename)(song, params, state_version)

def _block_122(song, request, method, params, state_version, application, fingerprint):
    try:
        from .session_write import handle_rename_session_object
    except ImportError:
        from session_write import handle_rename_session_object
    return handle_rename_session_object(song, method, params, state_version, application, fingerprint)

def _block_123(song, request, method, params, state_version, application, fingerprint):
    try:
        from . import scene_duplication
    except ImportError:
        import scene_duplication
    return scene_duplication.context(song,params,state_version) if method == 'get_scene_duplication_context' else scene_duplication.duplicate(song,params,state_version)

def _block_124(song, request, method, params, state_version, application, fingerprint):
    try:
        from . import track_copy
    except ImportError:
        import track_copy
    return track_copy.context(song,params,state_version) if method == "get_track_copy_context" else track_copy.duplicate(song,params,state_version)

def _block_125(song, request, method, params, state_version, application, fingerprint):
    try:
        from .session_write import handle_duplicate_session_object
    except ImportError:
        from session_write import handle_duplicate_session_object
    return handle_duplicate_session_object(song, method, params, state_version, application, fingerprint)

def _block_126(song, request, method, params, state_version, application, fingerprint):
    try:
        from . import scene_removal
    except ImportError:
        import scene_removal
    return scene_removal.context(song,params,state_version) if method == 'get_scene_removal_context' else scene_removal.remove(song,params,state_version)

def _block_127(song, request, method, params, state_version, application, fingerprint):
    try:
        from . import track_removal
    except ImportError:
        import track_removal
    return track_removal.context(song,params,state_version) if method == 'get_track_removal_context' else track_removal.remove(song,params,state_version)

def _block_128(song, request, method, params, state_version, application, fingerprint):
    try:
        from . import return_removal
    except ImportError:
        import return_removal
    return return_removal.context(song,params,state_version) if method == "get_return_removal_context" else return_removal.remove(song,params,state_version)

def _block_129(song, request, method, params, state_version, application, fingerprint):
    try:
        from .session_write import handle_delete_session_object
    except ImportError:
        from session_write import handle_delete_session_object
    return handle_delete_session_object(song, method, params, state_version, application, fingerprint)

def _block_130(song, request, method, params, state_version, application, fingerprint):
    try:
        from .clip_list import handle_list_clips
    except ImportError:
        from clip_list import handle_list_clips
    return handle_list_clips(song, method, params, state_version, application, fingerprint)

def _block_131(song, request, method, params, state_version, application, fingerprint):
    try:
        from .clip_list import handle_list_arrangement_clips
    except ImportError:
        from clip_list import handle_list_arrangement_clips
    return handle_list_arrangement_clips(song, method, params, state_version, application, fingerprint)

def _block_132(song, request, method, params, state_version, application, fingerprint):
    try:
        from .clip_list import handle_get_session_clip_arrangement_source
    except ImportError:
        from clip_list import handle_get_session_clip_arrangement_source
    return handle_get_session_clip_arrangement_source(song, method, params, state_version, application, fingerprint)

def _block_133(song, request, method, params, state_version, application, fingerprint):
    try:
        from .clip_list import handle_place_session_clip_in_arrangement
    except ImportError:
        from clip_list import handle_place_session_clip_in_arrangement
    return handle_place_session_clip_in_arrangement(song, method, params, state_version, application, fingerprint)

def _block_134(song, request, method, params, state_version, application, fingerprint):
    try:
        from .clip_duplication import duplicate
    except ImportError:
        from clip_duplication import duplicate
    return duplicate(song, params, state_version)

def _block_135(song, request, method, params, state_version, application, fingerprint):
    try:
        from .clip_duplication import source
    except ImportError:
        from clip_duplication import source
    return source(song, params, state_version)

def _block_136(song, request, method, params, state_version, application, fingerprint):
    try:
        from .clip_timing_write import handle_get_clip_timing
    except ImportError:
        from clip_timing_write import handle_get_clip_timing
    return handle_get_clip_timing(song, method, params, state_version, application, fingerprint)

def _block_137(song, request, method, params, state_version, application, fingerprint):
    try:
        from .clip_mute import source
    except ImportError:
        from clip_mute import source
    return source(song, params, state_version)

def _block_138(song, request, method, params, state_version, application, fingerprint):
    try:
        from . import clip_entry
    except ImportError:
        import clip_entry
    return (clip_entry.context if method == "get_session_clip_entry_context" else clip_entry.set_start)(song, params, state_version)

def _block_139(song, request, method, params, state_version, application, fingerprint):
    try:
        from .clip_launch import source
    except ImportError:
        from clip_launch import source
    return source(song, params, state_version)

def _block_140(song, request, method, params, state_version, application, fingerprint):
    try:
        from . import midi_clip_markers
    except ImportError:
        import midi_clip_markers
    return (midi_clip_markers.context if method == 'get_midi_clip_marker_context' else midi_clip_markers.apply)(song, params, state_version)

def _block_141(song, request, method, params, state_version, application, fingerprint):
    try:
        from .clip_loop_edit import plan_context
    except ImportError:
        from clip_loop_edit import plan_context
    return plan_context(song, params, state_version)

def _block_142(song, request, method, params, state_version, application, fingerprint):
    try:
        from .clip_timing_write import handle_set_clip_timing
    except ImportError:
        from clip_timing_write import handle_set_clip_timing
    return handle_set_clip_timing(song, method, params, state_version, application, fingerprint)

def _block_143(song, request, method, params, state_version, application, fingerprint):
    try:
        from .clip_timing_write import handle_duplicate_clip_loop
    except ImportError:
        from clip_timing_write import handle_duplicate_clip_loop
    return handle_duplicate_clip_loop(song, method, params, state_version, application, fingerprint)

def _block_144(song, request, method, params, state_version, application, fingerprint):
    try:
        from .midi_notes import handle_get_midi_clip_notes
    except ImportError:
        from midi_notes import handle_get_midi_clip_notes
    return handle_get_midi_clip_notes(song, method, params, state_version, application, fingerprint)

def _block_145(song, request, method, params, state_version, application, fingerprint):
    try:
        from .midi_note_selection import context
    except ImportError:
        from midi_note_selection import context
    return context(song, params, state_version)

def _block_146(song, request, method, params, state_version, application, fingerprint):
    try:
        from .midi_time_scaling import apply
    except ImportError:
        from midi_time_scaling import apply
    return apply(song, params, state_version)

def _block_147(song, request, method, params, state_version, application, fingerprint):
    try:
        from . import midi_retrograde
    except ImportError:
        import midi_retrograde
    return (midi_retrograde.context if method == "get_midi_retrograde_context" else midi_retrograde.apply)(song, params, state_version)

def _block_148(song, request, method, params, state_version, application, fingerprint):
    try:
        from . import midi_note_edit
    except ImportError:
        import midi_note_edit
    return (midi_note_edit.context if method == 'get_midi_note_edit_context' else midi_note_edit.apply)(song, params, state_version)

def _block_149(song, request, method, params, state_version, application, fingerprint):
    try:
        from .midi_notes import handle_get_midi_clip_notes_extended
    except ImportError:
        from midi_notes import handle_get_midi_clip_notes_extended
    return handle_get_midi_clip_notes_extended(song, method, params, state_version, application, fingerprint)

def _block_150(song, request, method, params, state_version, application, fingerprint):
    try:
        from .midi_notes import handle_replace_midi_notes
    except ImportError:
        from midi_notes import handle_replace_midi_notes
    return handle_replace_midi_notes(song, method, params, state_version, application, fingerprint)

def _block_151(song, request, method, params, state_version, application, fingerprint):
    try:
        from . import clip_envelope
    except ImportError:
        import clip_envelope
    if method == "get_clip_mixer_envelope":
        return clip_envelope.read_mixer(song, params, state_version)
    return (clip_envelope.source if method == "get_clip_mixer_envelope_creation_context" else clip_envelope.create)(song, params, state_version, mixer=True)

def _block_152(song, request, method, params, state_version, application, fingerprint):
    try:
        from . import clip_envelope
    except ImportError:
        import clip_envelope
    return (clip_envelope.source if method == "get_clip_envelope_creation_context" else clip_envelope.create)(song, params, state_version)

def _block_153(song, request, method, params, state_version, application, fingerprint):
    try:
        from . import clip_envelope
    except ImportError:
        import clip_envelope
    return (clip_envelope.replacement_source if method == "get_clip_envelope_replacement_context" else clip_envelope.replace)(song, params, state_version)

def _block_154(song, request, method, params, state_version, application, fingerprint):
    try:
        from .clip_envelope_read import handle_get_clip_parameter_envelope
    except ImportError:
        from clip_envelope_read import handle_get_clip_parameter_envelope
    return handle_get_clip_parameter_envelope(song, method, params, state_version, application, fingerprint)

def _block_155(song, request, method, params, state_version, application, fingerprint):
    try:
        from .device_write import handle_list_devices
    except ImportError:
        from device_write import handle_list_devices
    return handle_list_devices(song, method, params, state_version, application, fingerprint)

def _block_156(song, request, method, params, state_version, application, fingerprint):
    try:
        from . import clip_names
    except ImportError:
        import clip_names
    params={**params,"location":"session" if method=="get_session_clip_name_context" else "arrangement"}
    return (clip_names.rename(song, params, state_version) if method=="rename_arrangement_clip" else
            clip_names.context(song, params, state_version))

def _block_157(song, request, method, params, state_version, application, fingerprint):
    try:
        from . import device_bypass
    except ImportError:
        import device_bypass
    if method != "set_device_active":
        result = device_bypass.context(song, params, state_version)
        if method == "get_device_activation_edit_context": device_bypass._safe(result)
        return result
    return device_bypass.apply(song, params, state_version)

def _block_158(song, request, method, params, state_version, application, fingerprint):
    try:
        from .device_write import handle_delete_device
    except ImportError:
        from device_write import handle_delete_device
    return handle_delete_device(song, method, params, state_version, application, fingerprint)

def _block_159(song, request, method, params, state_version, application, fingerprint):
    try:
        from .device_write import handle_move_device_to_chain
    except ImportError:
        from device_write import handle_move_device_to_chain
    return handle_move_device_to_chain(song, method, params, state_version, application, fingerprint)

def _block_160(song, request, method, params, state_version, application, fingerprint):
    try:
        from .device_write import handle_set_drum_pad_state
    except ImportError:
        from device_write import handle_set_drum_pad_state
    return handle_set_drum_pad_state(song, method, params, state_version, application, fingerprint)

def _block_161(song, request, method, params, state_version, application, fingerprint):
    try:
        from .device_write import handle_set_rack_chain_mixer
    except ImportError:
        from device_write import handle_set_rack_chain_mixer
    return handle_set_rack_chain_mixer(song, method, params, state_version, application, fingerprint)

def _block_162(song, request, method, params, state_version, application, fingerprint):
    try:
        from .device_write import handle_create_rack_chain
    except ImportError:
        from device_write import handle_create_rack_chain
    return handle_create_rack_chain(song, method, params, state_version, application, fingerprint)

def _block_163(song, request, method, params, state_version, application, fingerprint):
    try:
        from .device_write import handle_get_device_hierarchy
    except ImportError:
        from device_write import handle_get_device_hierarchy
    return handle_get_device_hierarchy(song, method, params, state_version, application, fingerprint)

def _block_164(song, request, method, params, state_version, application, fingerprint):
    try:
        from .device_write import handle_map_rack_macro_to_parameter
    except ImportError:
        from device_write import handle_map_rack_macro_to_parameter
    return handle_map_rack_macro_to_parameter(song, method, params, state_version, application, fingerprint)

def _block_165(song, request, method, params, state_version, application, fingerprint):
    try:
        from .device_write import handle_set_rack_macro_mapping_edge
    except ImportError:
        from device_write import handle_set_rack_macro_mapping_edge
    return handle_set_rack_macro_mapping_edge(song, method, params, state_version, application, fingerprint)

def _block_166(song, request, method, params, state_version, application, fingerprint):
    try:
        from .device_write import handle_rename_rack_macro
    except ImportError:
        from device_write import handle_rename_rack_macro
    return handle_rename_rack_macro(song, method, params, state_version, application, fingerprint)

def _block_167(song, request, method, params, state_version, application, fingerprint):
    try:
        from .device_write import handle_adjust_rack_macro_count
    except ImportError:
        from device_write import handle_adjust_rack_macro_count
    return handle_adjust_rack_macro_count(song, method, params, state_version, application, fingerprint)

def _block_168(song, request, method, params, state_version, application, fingerprint):
    try:
        from .device_write import handle_store_rack_macro_variation
    except ImportError:
        from device_write import handle_store_rack_macro_variation
    return handle_store_rack_macro_variation(song, method, params, state_version, application, fingerprint)

def _block_169(song, request, method, params, state_version, application, fingerprint):
    try:
        from .device_write import handle_recall_rack_macro_variation
    except ImportError:
        from device_write import handle_recall_rack_macro_variation
    return handle_recall_rack_macro_variation(song, method, params, state_version, application, fingerprint)

def _block_170(song, request, method, params, state_version, application, fingerprint):
    try:
        from .device_write import handle_delete_rack_macro_variation
    except ImportError:
        from device_write import handle_delete_rack_macro_variation
    return handle_delete_rack_macro_variation(song, method, params, state_version, application, fingerprint)

def _block_171(song, request, method, params, state_version, application, fingerprint):
    try:
        from .device_write import handle_randomize_rack_macros
    except ImportError:
        from device_write import handle_randomize_rack_macros
    return handle_randomize_rack_macros(song, method, params, state_version, application, fingerprint)

def _block_172(song, request, method, params, state_version, application, fingerprint):
    try:
        from . import live_navigation
    except ImportError:
        import live_navigation
    return (live_navigation.source if method == "get_live_navigation_context" else live_navigation.show)(song, params, state_version, application)

def _block_173(song, request, method, params, state_version, application, fingerprint):
    try:
        from . import device_ab
    except ImportError:
        import device_ab
    return (device_ab.context(song, params, state_version) if method == "get_device_ab_context" else
            device_ab.apply(song, params, state_version, copy_other=method == "copy_device_ab_slot"))

def _block_174(song, request, method, params, state_version, application, fingerprint):
    try:
        from . import parameter_display
    except ImportError:
        import parameter_display
    return (parameter_display.source if method == "get_device_parameter_display_context" else parameter_display.apply)(song, params, state_version)

def _block_175(song, request, method, params, state_version, application, fingerprint):
    try:
        from .device_write import handle_list_device_parameters
    except ImportError:
        from device_write import handle_list_device_parameters
    return handle_list_device_parameters(song, method, params, state_version, application, fingerprint)

def _block_176(song, request, method, params, state_version, application, fingerprint):
    try:
        from .device_write import handle_set_device_parameters
    except ImportError:
        from device_write import handle_set_device_parameters
    return handle_set_device_parameters(song, method, params, state_version, application, fingerprint)

def _block_177(song, request, method, params, state_version, application, fingerprint):
    try:
        from .midi_import_write import handle_create_midi_clip
    except ImportError:
        from midi_import_write import handle_create_midi_clip
    return handle_create_midi_clip(song, method, params, state_version, application, fingerprint)

def _block_178(song, request, method, params, state_version, application, fingerprint):
    try:
        from .audio_clip_write import handle_create_audio_clip
    except ImportError:
        from audio_clip_write import handle_create_audio_clip
    return handle_create_audio_clip(song, method, params, state_version, application, fingerprint)

def _block_179(song, request, method, params, state_version, application, fingerprint):
    try:
        from .transport_write import handle_transport_play
    except ImportError:
        from transport_write import handle_transport_play
    return handle_transport_play(song, method, params, state_version, application, fingerprint)

def _block_180(song, request, method, params, state_version, application, fingerprint):
    try:
        from .transport_write import handle_transport_stop
    except ImportError:
        from transport_write import handle_transport_stop
    return handle_transport_stop(song, method, params, state_version, application, fingerprint)

def _block_181(song, request, method, params, state_version, application, fingerprint):
    try:
        from .transport_write import handle_set_tempo
    except ImportError:
        from transport_write import handle_set_tempo
    return handle_set_tempo(song, method, params, state_version, application, fingerprint)

def _block_182(song, request, method, params, state_version, application, fingerprint):
    try:
        from . import track_mixer
    except ImportError:
        import track_mixer
    return (track_mixer.context if method == "get_track_mixer_edit_context" else track_mixer.apply)(song, params, state_version)

def _block_183(song, request, method, params, state_version, application, fingerprint):
    try:
        from .clip_launch_write import handle_stop_all_clips
    except ImportError:
        from clip_launch_write import handle_stop_all_clips
    return handle_stop_all_clips(song, method, params, state_version, application, fingerprint)

def _block_184(song, request, method, params, state_version, application, fingerprint):
    try:
        from .track_arming import apply
    except ImportError:
        from track_arming import apply
    return apply(song, params, state_version)

def _block_185(song, request, method, params, state_version, application, fingerprint):
    try:
        from .track_arming import context
    except ImportError:
        from track_arming import context
    return context(song, params, state_version)

def _block_186(song, request, method, params, state_version, application, fingerprint):
    try:
        from .clip_launch_write import handle_set_clip_slot_stop_button
    except ImportError:
        from clip_launch_write import handle_set_clip_slot_stop_button
    return handle_set_clip_slot_stop_button(song, method, params, state_version, application, fingerprint)

def _block_187(song, request, method, params, state_version, application, fingerprint):
    try:
        from .clip_launch_write import handle_launch_scene
    except ImportError:
        from clip_launch_write import handle_launch_scene
    return handle_launch_scene(song, method, params, state_version, application, fingerprint)

def _block_188(song, request, method, params, state_version, application, fingerprint):
    try:
        from .clip_launch_write import handle_launch_clip
    except ImportError:
        from clip_launch_write import handle_launch_clip
    return handle_launch_clip(song, method, params, state_version, application, fingerprint)

def _block_189(song, request, method, params, state_version, application, fingerprint):
    try:
        from .transport_write import handle_panic
    except ImportError:
        from transport_write import handle_panic
    return handle_panic(song, method, params, state_version, application, fingerprint)

def _dispatch_delete_session_object(song, request, method, params, state_version, application, fingerprint):
    if request.get("method") in ("get_clip_removal_source", "delete_clip", "delete_arrangement_clip") or (request.get("method") == "delete_session_object" and request.get("params", {}).get("target", {}).get("targetType") == "clip"):
        return _block_6(song, request, method, params, state_version, application, fingerprint)
    if method == 'get_scene_removal_context' or method == 'delete_session_object' and params.get('target',{}).get('targetType') == 'scene':
        return _block_126(song, request, method, params, state_version, application, fingerprint)
    if method == 'get_track_removal_context' or method == 'delete_session_object' and params.get('target',{}).get('targetType') == 'track':
        return _block_127(song, request, method, params, state_version, application, fingerprint)
    if method == "get_return_removal_context" or method == "delete_session_object" and params.get("target",{}).get("targetType") == "return":
        return _block_128(song, request, method, params, state_version, application, fingerprint)
    if method == "delete_session_object":
        return _block_129(song, request, method, params, state_version, application, fingerprint)
    raise ValueError(f"unsupported method {method}")

def _dispatch_duplicate_session_object(song, request, method, params, state_version, application, fingerprint):
    if method == 'get_scene_duplication_context' or method == 'duplicate_session_object' and params.get('target',{}).get('targetType') == 'scene':
        return _block_123(song, request, method, params, state_version, application, fingerprint)
    if method == "get_track_copy_context" or method == "duplicate_session_object" and params.get("target",{}).get("targetType") == "track":
        return _block_124(song, request, method, params, state_version, application, fingerprint)
    if method == "duplicate_session_object":
        return _block_125(song, request, method, params, state_version, application, fingerprint)
    raise ValueError(f"unsupported method {method}")

def _dispatch_rename_session_object(song, request, method, params, state_version, application, fingerprint):
    if method == "get_session_object_name_context" or (method == "rename_session_object" and params.get("target", {}).get("targetType") in ("track", "return", "scene")):
        return _block_121(song, request, method, params, state_version, application, fingerprint)
    if method == "rename_session_object":
        return _block_122(song, request, method, params, state_version, application, fingerprint)
    raise ValueError(f"unsupported method {method}")

def _dispatch_set_midi_note_properties(song, request, method, params, state_version, application, fingerprint):
    if method == 'get_midi_note_edit_context' or (method == 'set_midi_note_properties' and params.get('operation') is None):
        return _block_148(song, request, method, params, state_version, application, fingerprint)
    if method in ("get_midi_clip_notes_extended", "set_midi_note_properties", "transform_midi_notes"):
        return _block_149(song, request, method, params, state_version, application, fingerprint)
    raise ValueError(f"unsupported method {method}")

def _dispatch_set_transport_recording_context(song, request, method, params, state_version, application, fingerprint):
    if method == "get_transport_seek_context" or (method == "set_transport_recording_context" and "currentSongTime" in params.get("changes", {})):
        return _block_55(song, request, method, params, state_version, application, fingerprint)
    if method == "set_transport_recording_context":
        return _block_56(song, request, method, params, state_version, application, fingerprint)
    raise ValueError(f"unsupported method {method}")

def _dispatch_transform_midi_notes(song, request, method, params, state_version, application, fingerprint):
    if method == 'transform_midi_notes' and isinstance(params.get('operation'), dict) and params['operation'].get('type') == 'scaleTime':
        return _block_146(song, request, method, params, state_version, application, fingerprint)
    if method == "get_midi_retrograde_context" or (method == "transform_midi_notes" and isinstance(params.get("operation"), dict) and params["operation"].get("type") == "reverseTime"):
        return _block_147(song, request, method, params, state_version, application, fingerprint)
    if method in ("get_midi_clip_notes_extended", "set_midi_note_properties", "transform_midi_notes"):
        return _block_149(song, request, method, params, state_version, application, fingerprint)
    raise ValueError(f"unsupported method {method}")

DISPATCH = {
    "add_audio_warp_marker": _block_98,
    "adjust_rack_macro_count": _block_167,
    "adopt_instrument_comparison": _block_29,
    "analyze_arrangement_section": _block_22,
    "analyze_midi_parts": _block_25,
    "arm_track": _block_184,
    "audition_arrangement_passage": _block_21,
    "capture_live_audio": _block_27,
    "capture_midi_session": _block_37,
    "capture_session_scene": _block_4,
    "copy_arrangement_clip_to_track": _block_7,
    "copy_device_ab_slot": _block_173,
    "create_arrangement_audio_clip": _block_2,
    "create_arrangement_cue_point": _block_58,
    "create_arrangement_midi_clip": _block_3,
    "create_audio_clip": _block_178,
    "create_clip_mixer_envelope": _block_151,
    "create_clip_parameter_envelope": _block_152,
    "create_groove": _block_53,
    "create_midi_clip": _block_177,
    "create_midi_import_clip": _block_177,
    "create_rack_chain": _block_162,
    "create_return_track": _block_85,
    "create_scene": _block_118,
    "create_track": _block_108,
    "crop_audio_clip": _block_96,
    "crop_midi_clip": _block_95,
    "delete_arrangement_clip": _block_6,
    "delete_arrangement_cue_point": _block_60,
    "delete_clip": _block_6,
    "delete_device": _block_158,
    "delete_rack_macro_variation": _block_170,
    "delete_session_object": _dispatch_delete_session_object,
    "duplicate_arrangement_clip": _block_7,
    "duplicate_clip": _block_134,
    "duplicate_clip_loop": _block_143,
    "duplicate_midi_clip_variations": _block_31,
    "duplicate_session_object": _dispatch_duplicate_session_object,
    "export_looper_clip": _block_39,
    "finish_arrangement_take": _block_26,
    "finish_beat_repeat_fill": _block_28,
    "finish_live_audio_capture": _block_27,
    "finish_session_arrangement_recording": _block_1,
    "finish_session_clip_hold": _block_11,
    "get_arrangement_audio_import_target": _block_2,
    "get_arrangement_audition_source": _block_21,
    "get_arrangement_clip_name_context": _block_156,
    "get_arrangement_copy_source": _block_7,
    "get_arrangement_creation_target": _block_3,
    "get_arrangement_cue_jump_context": _block_59,
    "get_arrangement_duplicate_source": _block_7,
    "get_arrangement_move_source": _block_5,
    "get_arrangement_recording_source": _block_26,
    "get_arrangement_return_source": _block_20,
    "get_arrangement_take": _block_26,
    "get_audio_capture_source": _block_27,
    "get_audio_clip_reverse_source": _block_92,
    "get_audio_clip_state": _block_91,
    "get_audio_export_source": _block_34,
    "get_audio_midi_sketch_source": _block_90,
    "get_audio_source_beat_times": _block_93,
    "get_beat_repeat_fill": _block_28,
    "get_beat_repeat_fill_source": _block_28,
    "get_beat_repeat_performance_context": _block_41,
    "get_bridge_protocol": _block_13,
    "get_browser_items": _block_78,
    "get_browser_load_context": _block_81,
    "get_browser_preview_context": _block_77,
    "get_clip_duplication_source": _block_135,
    "get_clip_envelope_creation_context": _block_152,
    "get_clip_envelope_replacement_context": _block_153,
    "get_clip_groove_context": _block_50,
    "get_clip_groove_removal_context": _block_51,
    "get_clip_launch_edit_context": _block_139,
    "get_clip_loop_edit_context": _block_141,
    "get_clip_mixer_envelope": _block_151,
    "get_clip_mixer_envelope_creation_context": _block_151,
    "get_clip_mute_edit_context": _block_137,
    "get_clip_parameter_envelope": _block_154,
    "get_clip_removal_source": _block_6,
    "get_clip_timing": _block_136,
    "get_crossfader_context": _block_19,
    "get_device_ab_context": _block_173,
    "get_device_activation_context": _block_157,
    "get_device_activation_edit_context": _block_157,
    "get_device_chain_snapshot": _block_104,
    "get_device_hierarchy": _block_163,
    "get_device_parameter_display_context": _block_174,
    "get_device_parameter_edit_context": _block_175,
    "get_device_preset_source": _block_8,
    "get_device_sidechain_edit_context": _block_89,
    "get_device_sidechain_routing": _block_88,
    "get_factory_browser_items": _block_78,
    "get_history_state": _block_47,
    "get_instrument_comparison": _block_29,
    "get_instrument_comparison_adoption_source": _block_29,
    "get_instrument_comparison_source": _block_29,
    "get_live_audio_capture": _block_27,
    "get_live_navigation_context": _block_172,
    "get_live_object_colors": _block_16,
    "get_live_state": _block_32,
    "get_looper_export_context": _block_39,
    "get_looper_performance_context": _block_40,
    "get_master_mixer_edit_context": _block_86,
    "get_midi_capture_context": _block_37,
    "get_midi_clip_marker_context": _block_140,
    "get_midi_clip_notes": _block_144,
    "get_midi_clip_notes_extended": _block_149,
    "get_midi_clip_variation_context": _block_30,
    "get_midi_crop_context": _block_95,
    "get_midi_export_source": _block_33,
    "get_midi_import_target": _block_80,
    "get_midi_note_edit_context": _block_148,
    "get_midi_note_insertion_context": _block_76,
    "get_midi_note_removal_context": _block_75,
    "get_midi_note_selection": _block_145,
    "get_midi_retrograde_context": _block_147,
    "get_mixer_panning_context": _block_18,
    "get_parameter_automation_context": _block_24,
    "get_parameter_override_context": _block_23,
    "get_rack_performance_context": _block_38,
    "get_recording_setup_source": _block_35,
    "get_return_mixer_edit_context": _block_87,
    "get_return_removal_context": _block_128,
    "get_return_routing": _block_84,
    "get_scene_duplication_context": _block_123,
    "get_scene_launch_context": _block_116,
    "get_scene_removal_context": _block_126,
    "get_selected_parameter_context": _block_74,
    "get_selected_parameter_edit_context": _block_74,
    "get_selection_context": _block_14,
    "get_session_arrangement_recording": _block_1,
    "get_session_arrangement_source": _block_1,
    "get_session_clip_arrangement_source": _block_132,
    "get_session_clip_entry_context": _block_138,
    "get_session_clip_hold": _block_11,
    "get_session_clip_hold_source": _block_11,
    "get_session_clip_name_context": _block_156,
    "get_session_midi_overdub_context": _block_0,
    "get_session_object_name_context": _block_121,
    "get_session_orientation": _block_17,
    "get_session_recording_source": _block_109,
    "get_session_scene_capture_context": _block_4,
    "get_set_mixer": _block_83,
    "get_simpler_sample_state": _block_117,
    "get_song_musical_context": _block_49,
    "get_take_lane_context": _block_115,
    "get_track_arm_context": _block_185,
    "get_track_bounce_source": _block_66,
    "get_track_copy_context": _block_124,
    "get_track_freeze_source": _block_67,
    "get_track_freeze_state": _block_65,
    "get_track_grouping_source": _block_15,
    "get_track_grouping_status": _block_15,
    "get_track_midi_routing": _block_63,
    "get_track_mixer": _block_112,
    "get_track_mixer_edit_context": _block_182,
    "get_track_removal_context": _block_127,
    "get_track_routing": _block_61,
    "get_track_routing_edit_context": _block_62,
    "get_track_send_edit_context": _block_111,
    "get_track_signal_activity": _block_113,
    "get_track_state_snapshot": _block_103,
    "get_track_ungrouping_source": _block_15,
    "get_track_ungrouping_status": _block_15,
    "get_track_volume_edit_context": _block_110,
    "get_transport_context": _block_36,
    "get_transport_recording_context": _block_54,
    "get_transport_seek_context": _block_55,
    "hold_session_clip": _block_11,
    "insert_midi_notes": _block_76,
    "inspect_midi_import": _block_80,
    "jump_to_arrangement_cue_point": _block_59,
    "launch_clip": _block_188,
    "launch_scene": _block_187,
    "list_arrangement_clips": _block_131,
    "list_arrangement_cue_points": _block_57,
    "list_browser_roots": _block_72,
    "list_clips": _block_130,
    "list_device_parameters": _block_175,
    "list_devices": _block_155,
    "list_scenes": _block_114,
    "list_tracks": _block_102,
    "load_browser_item": _block_82,
    "load_factory_browser_item": _block_82,
    "load_simpler_sample": _block_117,
    "map_rack_macro_to_parameter": _block_164,
    "move_arrangement_clip": _block_5,
    "move_audio_warp_marker": _block_100,
    "move_device": _block_158,
    "move_device_to_chain": _block_159,
    "override_parameter_automation": _block_23,
    "panic": _block_189,
    "perform_beat_repeat_fill": _block_28,
    "place_session_clip_in_arrangement": _block_133,
    "prepare_clip_groove_removal": _block_51,
    "prepare_instrument_comparison": _block_29,
    "quantize_audio_clip": _block_97,
    "randomize_rack_macros": _block_171,
    "re_enable_parameter_automation": _block_24,
    "recall_rack_macro_variation": _block_169,
    "record_arrangement_take": _block_26,
    "record_session_arrangement": _block_1,
    "redo": _block_48,
    "remove_audio_warp_marker": _block_99,
    "remove_midi_notes": _block_75,
    "rename_arrangement_clip": _block_156,
    "rename_arrangement_cue_point": _block_60,
    "rename_rack_chain": _block_161,
    "rename_rack_macro": _block_166,
    "rename_session_object": _dispatch_rename_session_object,
    "replace_midi_notes": _block_150,
    "return_tracks_to_arrangement": _block_20,
    "route_tracks_to_bus": _block_70,
    "route_tracks_to_return_bus": _block_71,
    "search_browser_items": _block_79,
    "search_browser_roots": _block_73,
    "select_audio_clip_reverse_source": _block_92,
    "select_device_ab_slot": _block_173,
    "select_device_preset_source": _block_8,
    "select_instrument_comparison": _block_29,
    "select_midi_export_source": _block_33,
    "select_midi_import_target": _block_80,
    "set_audio_clip_state": _block_94,
    "set_beat_repeat_enabled": _block_44,
    "set_beat_repeat_grid": _block_42,
    "set_beat_repeat_interval": _block_43,
    "set_browser_preview": _block_77,
    "set_bulk_track_mixer": _block_182,
    "set_clip_parameter_envelope": _block_153,
    "set_clip_slot_stop_button": _block_186,
    "set_clip_timing": _block_142,
    "set_crossfader_state": _block_19,
    "set_device_active": _block_157,
    "set_device_chain_snapshot": _block_105,
    "set_device_parameter_display": _block_174,
    "set_device_parameters": _block_176,
    "set_device_sidechain_routing": _block_89,
    "set_drum_pad_state": _block_160,
    "set_groove": _block_52,
    "set_group_fold_state": _block_69,
    "set_group_system_snapshot": _block_106,
    "set_live_object_colors": _block_16,
    "set_looper_state": _block_45,
    "set_master_mixer": _block_86,
    "set_midi_clip_markers": _block_140,
    "set_midi_note_properties": _dispatch_set_midi_note_properties,
    "set_mixer_panning": _block_18,
    "set_rack_chain_mixer": _block_161,
    "set_rack_chain_note_routing": _block_161,
    "set_rack_macro_mapping_edge": _block_165,
    "set_return_mixer": _block_87,
    "set_scene_launch_quantization": _block_119,
    "set_scene_musical_context": _block_120,
    "set_selected_parameter": _block_74,
    "set_session_clip_entry": _block_138,
    "set_session_midi_overdub": _block_0,
    "set_simpler_manual_slices": _block_117,
    "set_simpler_sample_region": _block_117,
    "set_song_musical_context": _block_101,
    "set_tempo": _block_181,
    "set_track_freeze_state": _block_68,
    "set_track_midi_routing": _block_64,
    "set_track_mixer": _block_182,
    "set_track_routing": _block_62,
    "set_track_send_db": _block_111,
    "set_track_state_snapshot": _block_107,
    "set_track_volume_db": _block_110,
    "set_transport_context": _block_46,
    "set_transport_recording_context": _dispatch_set_transport_recording_context,
    "show_live_object": _block_172,
    "stop_all_clips": _block_183,
    "stop_clip": _block_188,
    "store_rack_macro_variation": _block_168,
    "transform_midi_notes": _dispatch_transform_midi_notes,
    "transport_play": _block_179,
    "transport_stop": _block_180,
    "undo": _block_48,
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
    return handler(song, request, method, params, state_version, application, fingerprint)

