import errno
import fcntl
import hashlib
import json
import math
import os
import queue
import re
import socket
import stat
import threading
import uuid

try:
    import Live
except ImportError:
    Live = None

try:
    from .protocol import BRIDGE_PROTOCOL, ClientSession, QueuedRequest, decode_lines, drain_budget, encode_message, max_clients
except ImportError:
    from protocol import BRIDGE_PROTOCOL, ClientSession, QueuedRequest, decode_lines, drain_budget, encode_message, max_clients

try:
    from .live_helpers import (
        AUDIO_WARP_MODE_NAMES, CLIP_GRID_NAMES, CLIP_LAUNCH_MODE_NAMES, CLIP_QUANTIZATION_NAMES,
        _arrangement_clip_record, _arrangement_clips, _audio_clip, _audio_clip_state, _clip_reference,
        _clip_slot, _clip_timing, _enum_record, _groove_base_options, _groove_record, _grooves,
        _midi_clip, _set_fingerprint, _track, _undo_step,
    )
except ImportError:
    from live_helpers import (
        AUDIO_WARP_MODE_NAMES, CLIP_GRID_NAMES, CLIP_LAUNCH_MODE_NAMES, CLIP_QUANTIZATION_NAMES,
        _arrangement_clip_record, _arrangement_clips, _audio_clip, _audio_clip_state, _clip_reference,
        _clip_slot, _clip_timing, _enum_record, _groove_base_options, _groove_record, _grooves,
        _midi_clip, _set_fingerprint, _track, _undo_step,
    )

BRIDGE_VERSION = "0.4.0"
with open(os.path.join(os.path.dirname(__file__), "capabilities.json"), encoding="utf-8") as capability_file:
    CAPABILITIES = tuple(json.load(capability_file))

try:
    from .live_helpers import (
        BRIDGE_VERSION,  CAPABILITIES,  NOTE_NAMES,  SONG_QUANTIZATION_NAMES,
        RECORD_QUANTIZATION_NAMES,  COUNT_IN_DURATION_NAMES,  _device_owner,  _track_record,
        _track_type,  _device,  _clamp,  _change_value,  _arrangement_cue_points,  _clip_list,
        _arrangement_source_song,  _arrangement_source_identities,  _session_arrangement_placement,
        _session_clip_arrangement_source,  _scene_record,  _scene_launch_song,
        _scene_launch_identities,  _scene_launch_context,  _set_clip_slot_stop_button,
        _parameter_edit_song,  _parameter_edit_identities,  _parameter_edit_context,
        _parameter_automation_state,  _parameter_record,  _midi_note_record,  _new_midi_note,
        _send_records,  _routing_option,  _routing_id,  _current_routing_option,
        _device_sidechain_routing,  _track_routing,  _track_midi_routing,  _track_freeze_state,
        _value_record,  _pan_record,  _require_stereo_pan,  _write_stereo_pan,
        _restore_mixer_journal_entry,  _return_routing,  _master_output_routing,
        _track_state_snapshot,  _persisted_track_state,  _device_chain_snapshot,  _snapshot_device,
        _persisted_device_chain,  _validate_snapshot_chain_controls,
        _apply_snapshot_chain_controls,  _validate_snapshot_drum_pads,  _apply_snapshot_drum_pads,
        _restore_snapshot_drum_pads,  _GroupRecallContext,  _rollback_track_state_journal,
        _device_type,  _device_record,  _browser_item_record,  _BrowserRootCollection,
        BROWSER_ROOTS,  _browser_item,  _search_browser_items,  _chain_mixer,  _device_tree,
        _drum_random,  _validate_drum_variation_payload,  _basic_midi_note_records,
        _DECLARED_MIDI_TRANSFORMS,  _MIDI_NOTE_FIELDS,  _declared_midi_note_edits,
        _midi_readback_matches,  _validate_functional_progression_payload,
        _validate_scale_melody_payload,  _groove_removal_song,  _groove_removal_identities,
        _clip_groove_removal_context,  _midi_variation_source,  _midi_variation_context,
        _duplicate_midi_variations,  _clip_tonal_context,  _musical_parts_context
    )
except ImportError:
    from live_helpers import (
        BRIDGE_VERSION,  CAPABILITIES,  NOTE_NAMES,  SONG_QUANTIZATION_NAMES,
        RECORD_QUANTIZATION_NAMES,  COUNT_IN_DURATION_NAMES,  _device_owner,  _track_record,
        _track_type,  _device,  _clamp,  _change_value,  _arrangement_cue_points,  _clip_list,
        _arrangement_source_song,  _arrangement_source_identities,  _session_arrangement_placement,
        _session_clip_arrangement_source,  _scene_record,  _scene_launch_song,
        _scene_launch_identities,  _scene_launch_context,  _set_clip_slot_stop_button,
        _parameter_edit_song,  _parameter_edit_identities,  _parameter_edit_context,
        _parameter_automation_state,  _parameter_record,  _midi_note_record,  _new_midi_note,
        _send_records,  _routing_option,  _routing_id,  _current_routing_option,
        _device_sidechain_routing,  _track_routing,  _track_midi_routing,  _track_freeze_state,
        _value_record,  _pan_record,  _require_stereo_pan,  _write_stereo_pan,
        _restore_mixer_journal_entry,  _return_routing,  _master_output_routing,
        _track_state_snapshot,  _persisted_track_state,  _device_chain_snapshot,  _snapshot_device,
        _persisted_device_chain,  _validate_snapshot_chain_controls,
        _apply_snapshot_chain_controls,  _validate_snapshot_drum_pads,  _apply_snapshot_drum_pads,
        _restore_snapshot_drum_pads,  _GroupRecallContext,  _rollback_track_state_journal,
        _device_type,  _device_record,  _browser_item_record,  _BrowserRootCollection,
        BROWSER_ROOTS,  _browser_item,  _search_browser_items,  _chain_mixer,  _device_tree,
        _drum_random,  _validate_drum_variation_payload,  _basic_midi_note_records,
        _DECLARED_MIDI_TRANSFORMS,  _MIDI_NOTE_FIELDS,  _declared_midi_note_edits,
        _midi_readback_matches,  _validate_functional_progression_payload,
        _validate_scale_melody_payload,  _groove_removal_song,  _groove_removal_identities,
        _clip_groove_removal_context,  _midi_variation_source,  _midi_variation_context,
        _duplicate_midi_variations,  _clip_tonal_context,  _musical_parts_context
    )

try:
    from .live_helpers import (
        _looper_performance_context, _beat_repeat_performance_context,
        _return_mixer_record, _set_mixer, _song_musical_context, _transport_context,
    )
    from .clip_timing import _apply_clip_timing
except ImportError:
    from live_helpers import (
        _looper_performance_context, _beat_repeat_performance_context,
        _return_mixer_record, _set_mixer, _song_musical_context, _transport_context,
    )
    from clip_timing import _apply_clip_timing


def _song_musical_context(song, state_version):
    try:
        from . import song_musical_context
    except ImportError:
        import song_musical_context
    return song_musical_context.read(song, state_version)

def _transport_recording_context(song, state_version):
    try:
        from . import transport_recording_context
    except ImportError:
        import transport_recording_context
    return transport_recording_context.read(song, state_version)

def _transport_context(song, state_version):
    try:
        from . import transport_context
    except ImportError:
        import transport_context
    return transport_context.read(song, state_version)

def _selection_context(song, state_version):
    try:
        from . import selection_context
    except ImportError:
        import selection_context
    return selection_context.read(song, state_version)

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

def _apply_clip_timing(song, params, state_version, deferred_loop=False):
    try:
        from .clip_timing import _apply_clip_timing as apply
    except ImportError:
        from clip_timing import _apply_clip_timing as apply
    return apply(song, params, state_version, deferred_loop)

def dispatch_request(song, request, state_version, application=None):
    try:
        from .dispatch_table import dispatch
    except ImportError:
        from dispatch_table import dispatch
    return dispatch(song, request, state_version, application)


def _session_arrangement_module():
    try:
        from . import session_arrangement
    except ImportError:
        import session_arrangement
    return session_arrangement


def _socket_path_identity(path):
    try:
        entry = os.lstat(path)
    except FileNotFoundError:
        return None
    if not stat.S_ISSOCK(entry.st_mode):
        raise OSError(f"bridge socket path is not a socket: {path}")
    return entry.st_dev, entry.st_ino


def _unlink_owned_socket(path, identity):
    try:
        if identity is not None and _socket_path_identity(path) == identity:
            os.unlink(path)
    except OSError:
        pass


def _track_topology_signature(song):
    return (
        tuple((track, bool(getattr(track, "is_foldable", False)),
               getattr(track, "group_track", None) if bool(getattr(track, "is_grouped", False)) else None)
              for track in song.tracks),
        tuple(song.scenes),
    )


class SocketBridge:
    def __init__(self, control_surface, socket_path):
        self.control_surface = control_surface
        self.socket_path = socket_path
        self.requests = queue.Queue(maxsize=256)
        self.stopped = threading.Event()
        self.state_version = 1
        self._last_topology_signature = None
        self.deferred_request = False
        self._clients = 0
        self._clients_lock = threading.Lock()
        self._max_clients = max_clients()
        self._drain_budget = drain_budget()
        self.thread = threading.Thread(target=self._serve, name="CaviMcpBridge", daemon=True)

    def start(self):
        self.thread.start()

    def stop(self):
        self.stopped.set()
        try:
            _clip_hold_module().shutdown(self.control_surface.song())
            _arrangement_recording_module().shutdown(self.control_surface.song())
            _session_arrangement_module().shutdown(self.control_surface.song())
            fill = _beat_repeat_fill_module()
            fill.shutdown(self.control_surface.song())
            capture = _audio_capture_module()
            if capture.has_active():
                capture.shutdown(self.control_surface.song())
        finally:
            if self.thread.is_alive():
                self.thread.join()

    def _serve(self):
        try:
            lock = os.open(self.socket_path + ".lock",
                           os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
        except OSError:
            return
        try:
            entry = os.fstat(lock)
            if not stat.S_ISREG(entry.st_mode) or entry.st_uid != os.getuid():
                return
            # Keep the lock file in place so contenders always lock the same inode.
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self._serve_owned_socket()
        except OSError:
            return
        finally:
            os.close(lock)

    def _serve_owned_socket(self):
        path = self.socket_path
        existing = _socket_path_identity(path)
        if existing is not None:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as probe:
                probe.settimeout(0.2)
                try:
                    probe.connect(path)
                    return
                except OSError as error:
                    if error.errno not in (errno.ECONNREFUSED, errno.ENOENT):
                        return
            _unlink_owned_socket(path, existing)
        identity = None
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as server:
            try:
                server.bind(path)
                identity = _socket_path_identity(path)
                os.chmod(path, 0o600)
                server.listen(self.requests.maxsize)
                server.settimeout(0.5)
                while not self.stopped.is_set():
                    try:
                        client, _ = server.accept()
                    except socket.timeout:
                        continue
                    with self._clients_lock:
                        if self._clients >= self._max_clients:
                            client.close()
                            continue
                        self._clients += 1
                    threading.Thread(target=self._read_client_counted, args=(client,), daemon=True).start()
            finally:
                _unlink_owned_socket(path, identity)

    def _read_client_counted(self, client):
        try:
            self._read_client(client)
        finally:
            with self._clients_lock:
                self._clients -= 1

    def _read_client(self, client):
        buffer = b""
        session = ClientSession(client)
        with client:
            try:
                while not self.stopped.is_set():
                    chunk = client.recv(65536)
                    if not chunk:
                        return
                    messages, buffer = decode_lines(buffer + chunk)
                    replies = []
                    # A request and cancellation received in one packet are
                    # processed together before the main thread can claim it.
                    with session.lock:
                        for message in messages:
                            if not isinstance(message, dict):
                                raise ValueError("bridge frames must be objects")
                            if "cancelRequestIds" in message:
                                if isinstance(message["cancelRequestIds"], list):
                                    session.cancel(message["cancelRequestIds"])
                                continue
                            if message.get("method") == "get_bridge_protocol":
                                session.requires_deadline = True
                                replies.append({"id": message.get("id"), "result": dict(BRIDGE_PROTOCOL)})
                                continue
                            try:
                                record = QueuedRequest(session, message)
                                try:
                                    self.requests.put_nowait(record)
                                except queue.Full:
                                    record.finish()
                                    replies.append({"id": message.get("id"), "error": {"code": "BRIDGE_BUSY",
                                        "message": "bridge request queue is full", "outcome": "not_executed"}})
                            except ValueError as error:
                                replies.append({"id": message.get("id"), "error": {"code": "BRIDGE_PROTOCOL",
                                    "message": str(error), "outcome": "not_executed"}})
                    for reply in replies:
                        session.send(reply)
            except (OSError, ValueError, TypeError):
                # A broken connection invalidates every unclaimed request.
                pass
            finally:
                with session.lock:
                    session.cancel(list(session.pending), "BRIDGE_DISCONNECTED")

    @staticmethod
    def _reply(client, response, record=None):
        try:
            if record is None:
                client.sendall(encode_message(response))
            else:
                record.session.send(response)
        except OSError:
            pass
        finally:
            if record is not None:
                record.finish()

    def drain(self):
        hold = _clip_hold_module()
        if hold.has_active():
            self.state_version += hold.advance(self.control_surface.song())
        recording = _arrangement_recording_module()
        if recording.has_active():
            self.state_version += recording.advance(self.control_surface.song())
        performance = _session_arrangement_module()
        if performance.has_active():
            self.state_version += performance.advance(self.control_surface.song())
        fill = _beat_repeat_fill_module()
        if fill.has_active():
            self.state_version += fill.advance(self.control_surface.song())
        capture = _audio_capture_module()
        if capture.has_active():
            self.state_version += capture.advance(self.control_surface.song())
        if self.deferred_request:
            return
        handled = 0
        while handled < self._drain_budget:
            try:
                item = self.requests.get_nowait()
            except queue.Empty:
                return
            handled += 1
            record = item if isinstance(item, QueuedRequest) else None
            client, request = (record.client, record.request) if record is not None else item
            if record is not None:
                error = record.claim()
                if error is not None:
                    self._reply(client, {"id": request.get("id"), "error": error}, record)
                    continue
            if request.get("method") in ("create_arrangement_cue_point", "delete_arrangement_cue_point"):
                self._defer_cue_mutation(client, request, record)
                return
            try:
                song = self.control_surface.song()
                topology = _track_topology_signature(song)
                if self._last_topology_signature is not None and topology != self._last_topology_signature:
                    self.state_version += 1
                self._last_topology_signature = topology
                if request.get("method") == "prepare_instrument_comparison":
                    self._defer_instrument_comparison(client, request, song, record)
                    return
                if (request.get("method") == "set_transport_recording_context" and "currentSongTime" in request.get("params", {}).get("changes", {})) or request.get("method") in ("audition_arrangement_passage", "return_tracks_to_arrangement", "set_crossfader_state", "re_enable_parameter_automation", "override_parameter_automation", "set_mixer_panning", "jump_to_arrangement_cue_point", "arm_track", "set_track_routing", "set_device_sidechain_routing", "set_track_mixer", "set_bulk_track_mixer", "set_return_mixer", "set_master_mixer") or (
                        request.get("method") == "set_clip_timing" and "loop" in request.get("params", {}).get("changes", {})) or (
                        request.get("method") == "duplicate_session_object" and request.get("params", {}).get("target", {}).get("targetType") in ("scene", "track")) or (
                        request.get("method") == "delete_session_object" and request.get("params", {}).get("target", {}).get("targetType") in ("scene", "track", "return")):
                    self._defer_observed_mutation(client, request, song, record)
                    return
                result = dispatch_request(
                    song, request, self.state_version, self.control_surface.application()
                )
                self.state_version = result.get("stateVersion", self.state_version)
                self._last_topology_signature = _track_topology_signature(song)
                response = {"id": request.get("id"), "result": result}
            except Exception as error:
                response = {"id": request.get("id"), "error": {
                    "code": "BRIDGE_REQUEST_FAILED",
                    "message": str(error) or error.__class__.__name__,
                    "outcome": "unknown"}}
            self._reply(client, response, record)

    def _defer_instrument_comparison(self, client, request, song, record=None):
        try:
            try:
                from . import instrument_comparison
            except ImportError:
                import instrument_comparison
            operation = instrument_comparison.begin_prepare(song, request.get("params", {}), self.state_version)
        except Exception as error:
            self._last_topology_signature = _track_topology_signature(song)
            self._reply(client, {"id": request.get("id"), "error": {"message": str(error) or error.__class__.__name__}}, record)
            return
        self.state_version += 1
        self.deferred_request = True

        def observe():
            completing = False
            try:
                current = self.control_surface.song()
                completing = True
                result = instrument_comparison.complete_prepare(current, operation, self.state_version)
                response = {"id": request.get("id"), "result": result}
            except Exception as error:
                if not completing:
                    try:
                        instrument_comparison.abort_prepare(operation, error)
                    except Exception as failure:
                        error = failure
                response = {"id": request.get("id"), "error": {"message": str(error) or error.__class__.__name__}}
            finally:
                self.deferred_request = False
                try:
                    self._last_topology_signature = _track_topology_signature(self.control_surface.song())
                except Exception:
                    self._last_topology_signature = None
            self._reply(client, response, record)
        try:
            # Live applies duplicated mixer values after the component guard.
            # Insert once, then verify in the next callback with the queue held.
            self.control_surface.schedule_message(1, observe)
        except Exception as error:
            try:
                instrument_comparison.abort_prepare(operation, error)
            except Exception as failure:
                self.deferred_request = False
                self._last_topology_signature = _track_topology_signature(song)
                self._reply(client, {"id": request.get("id"), "error": {"message": str(failure) or failure.__class__.__name__}}, record)

    def _defer_observed_mutation(self, client, request, song, record=None):
        try:
            try:
                from . import arrangement_audition, arrangement_return, crossfader, parameter_automation, manual_override, panning, cue_jump, transport_seek, clip_loop_edit, scene_duplication, scene_removal, track_removal, return_removal, track_copy, track_arming, track_routing, sidechain_routing, track_mixer, return_mixer, master_mixer
            except ImportError:
                import arrangement_audition, arrangement_return, crossfader, parameter_automation, manual_override, panning, cue_jump, transport_seek, clip_loop_edit, scene_duplication, scene_removal, track_removal, return_removal, track_copy, track_arming, track_routing, sidechain_routing, track_mixer, return_mixer, master_mixer
            module, success_key = {
                'return_tracks_to_arrangement': (arrangement_return, 'returned'),
                'audition_arrangement_passage': (arrangement_audition, 'started'),
                'set_crossfader_state': (crossfader, 'verified'),
                're_enable_parameter_automation': (parameter_automation, 'verified'),
                'override_parameter_automation': (manual_override, 'verified'),
                'set_mixer_panning': (panning, 'verified'),
                'arm_track': (track_arming, 'verified'),
                'set_track_routing': (track_routing, 'verified'),
                'set_device_sidechain_routing': (sidechain_routing, 'verified'),
                'set_track_mixer': (track_mixer, 'verified'),
                'set_bulk_track_mixer': (track_mixer, 'verified'),
                'set_return_mixer': (return_mixer, 'verified'),
                'set_master_mixer': (master_mixer, 'verified'),
                'jump_to_arrangement_cue_point': (cue_jump, 'positionVerified'),
                'set_transport_recording_context': (transport_seek, 'nativeReturned'),
                'set_clip_timing': (clip_loop_edit, 'requestedChangesVerified'),
                'duplicate_session_object': (track_copy if request.get('params', {}).get('target', {}).get('targetType') == 'track' else scene_duplication, 'copyVerified'),
                'delete_session_object': (return_removal if request.get('params', {}).get('target', {}).get('targetType') == 'return' else track_removal if request.get('params', {}).get('target', {}).get('targetType') == 'track' else scene_removal, 'deletionVerified'),
            }[request['method']]
            operation = module.begin(song, request.get("params", {}), self.state_version)
            self.state_version += 1
        except Exception as error:
            self._reply(client, {"id": request.get("id"), "error": {"message": str(error) or error.__class__.__name__}}, record)
            return
        self.deferred_request = True

        def reply_unverified(error):
            try:
                if request["method"] in ("jump_to_arrangement_cue_point", "set_transport_recording_context", "arm_track", "set_track_routing", "set_device_sidechain_routing", "set_track_mixer", "set_bulk_track_mixer", "set_return_mixer", "set_master_mixer"):
                    result = module.unobserved(operation, self.state_version, error)
                else:
                    operation["error"] = f"Native readback failed: {error}"[:600]
                    result = module.complete(self.control_surface.song(), operation, self.state_version)
                response = {"id": request.get("id"), "result": result}
            except Exception as failure:
                if request['method'] in ('set_clip_timing', 'duplicate_session_object', 'delete_session_object'):
                    result = module.unobserved(operation, self.state_version, failure)
                    response = {"id": request.get("id"), "result": result}
                else:
                    response = {"id": request.get("id"), "error": {"message": str(failure) or failure.__class__.__name__}}
            self.deferred_request = False
            self._reply(client, response, record)

        def observe(attempt=0):
            try:
                current = self.control_surface.song()
                topology = _track_topology_signature(current)
                if topology != self._last_topology_signature:
                    self.state_version += 1
                self._last_topology_signature = topology
                result = module.complete(current, operation, self.state_version)
                checks = result.get("verification", {})
                if attempt < 2 and not result[success_key] and operation["error"] is None and \
                        (result.get("observed") is not None or result.get("observedContext") is not None) and checks.get("topologyStable") and checks.get("recordingOff"):
                    self.control_surface.schedule_message(1, lambda: observe(attempt + 1))
                    return
                self.deferred_request = False
                self._reply(client, {"id": request.get("id"), "result": result}, record)
            except Exception as error:
                reply_unverified(error)
        try:
            # Requests are issued once. Later callbacks only observe controls
            # after Live has applied the commands outside the component guard.
            self.control_surface.schedule_message(1, observe)
        except Exception as error:
            reply_unverified(error)

    def _defer_cue_mutation(self, client, request, record=None):
        song = self.control_surface.song()
        params = request.get("params", {})
        method = request["method"]
        previous_time = None
        try:
            if method == "create_arrangement_cue_point":
                time_beats = float(params["timeBeats"])
                if any(float(cue.time) == time_beats for cue in song.cue_points):
                    raise ValueError("cue point already exists at requested time")
            else:
                prefix, raw_index = params["cuePointId"].split("-", 1)
                if prefix != "cue" or not raw_index.isdigit() or int(raw_index) >= len(song.cue_points):
                    raise ValueError("unknown cue point")
                time_beats = float(song.cue_points[int(raw_index)].time)
            previous_time = float(song.current_song_time)
            song.current_song_time = time_beats
            self.deferred_request = True
            self.control_surface.schedule_message(
                1, lambda: self._complete_cue_mutation(client, request, previous_time, time_beats, record)
            )
        except Exception as error:
            self.deferred_request = False
            if previous_time is not None:
                song.current_song_time = previous_time
            self._reply(client, {"id": request.get("id"), "error": {"message": str(error) or error.__class__.__name__}}, record)

    def _complete_cue_mutation(self, client, request, previous_time, time_beats, record=None):
        song = self.control_surface.song()
        try:
            error = record.unavailable() if record is not None else None
            if error is not None:
                self._reply(client, {"id": request.get("id"), "error": error}, record)
                return
            song.set_or_delete_cue()
            if request["method"] == "create_arrangement_cue_point":
                cue = next(cue for cue in song.cue_points if float(cue.time) == time_beats)
                cue.name = request["params"]["name"]
            self.state_version += 1
            result = _arrangement_cue_points(song, self.state_version)
            if request["method"] == "create_arrangement_cue_point":
                result["cuePoint"] = next(record for record in result["cuePoints"] if record["timeBeats"] == time_beats)
            response = {"id": request.get("id"), "result": result}
        except Exception as error:
            response = {"id": request.get("id"), "error": {"message": str(error) or error.__class__.__name__}}
        finally:
            song.current_song_time = previous_time
            self.deferred_request = False
        self._reply(client, response, record)
