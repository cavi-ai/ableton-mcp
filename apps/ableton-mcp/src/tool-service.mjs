import { isBridgeRead, readBridgeContext } from "./bridge-reads.mjs";
import {setSessionClipEntry} from './clip-entry.mjs';
import {withMutationOutcome} from './mutation-outcomes.mjs';
import {MacMidiExportHost} from './midi-export.mjs';
import {MacAudioReverseHost} from './audio-reverse.mjs';
import {MacTrackBounceHost} from "./track-bounce.mjs";
import {MacTrackFreezeHost} from "./track-freeze.mjs";
import {MacRecordingSetupHost} from "./recording-setup.mjs";
import {MacMidiImportHost} from './midi-import.mjs';
import {MacDevicePresetHost} from './device-preset.mjs';
import {MacProjectMediaHost} from './project-media.mjs';
import {MacTrackGroupingHost} from './track-grouping.mjs';
import {MacTakeLaneAuditionHost} from "./take-lane-audition.mjs";
import { MacClipGrooveHost} from "./clip-groove-removal.mjs";
import { ConfirmationStore } from "./confirmation-store.mjs";
import { MacLiveSetHost } from "./live-set-host.mjs";
import {MacAudioExportHost} from "./audio-export.mjs";
import { CatalogService } from "./catalog-service.mjs";
import { discoverExamples } from "./discovery-examples.mjs";
import { requestSignal } from "./request-context.mjs";
import { enrichSongScaleContext } from "./live-scale-reference.mjs";
import { isStateSnapshotTool, callStateSnapshotTool } from "./state-snapshots.mjs";
import { isLooperTool, callLooperTool } from "./looper-tools.mjs";
import { isSimplerTool, callSimplerTool } from "./simpler-tools.mjs";
import { isBeatRepeatTool, callBeatRepeatTool } from "./beat-repeat-tools.mjs";
import { isMidiFeelTool, callMidiFeelTool } from "./midi-feel-tools.mjs";
import { isRackTool, callRackTool } from "./rack-tools.mjs";
import { isDeviceParameterTool, callDeviceParameterTool } from "./device-parameter-tools.mjs";
import { isHostFileTool, callHostFileTool } from "./host-file-tools.mjs";
import { isSpliceLocalTool, callSpliceLocalTool } from "./splice-local-tools.mjs";
import { isCatalogTool, callCatalogTool } from "./catalog-tools.mjs";
import { isSessionReadTool, callSessionReadTool } from "./session-read-tools.mjs";
import { isLiveSetTool, callLiveSetTool } from "./live-set-tools.mjs";
import { isSongScaleTool, callSongScaleTool } from "./song-scale-tools.mjs";
import { isTakeSceneTool, callTakeSceneTool } from "./take-scene-tools.mjs";
import { isArrangementClipTool, callArrangementClipTool } from "./arrangement-clip-tools.mjs";
import { isMidiAnalysisTool, callMidiAnalysisTool } from "./midi-analysis-tools.mjs";
import { isMixerPerformanceTool, callMixerPerformanceTool } from "./mixer-performance-tools.mjs";
import { isProducerTool, callProducerTool } from "./producer-tools.mjs";
import { isFactoryBrowserTool, callFactoryBrowserTool } from "./factory-browser-tools.mjs";
import { isAudioReadTool, callAudioReadTool } from "./audio-read-tools.mjs";
import { isDeviceLifecycleTool, callDeviceLifecycleTool } from "./device-lifecycle-tools.mjs";
import { isGrooveTransportTool, callGrooveTransportTool } from "./groove-transport-tools.mjs";
import { isSessionObjectTool, callSessionObjectTool } from "./session-object-tools.mjs";
import { isAudioClipTool, callAudioClipTool } from "./audio-clip-tools.mjs";
import { isClipEditTool, callClipEditTool } from "./clip-edit-tools.mjs";
import { isMidiApplyTool, callMidiApplyTool } from "./midi-apply-tools.mjs";
import { isTrackMixerTool, callTrackMixerTool } from "./track-mixer-tools.mjs";
import { isGenericMutationTool, callGenericMutationTool } from "./generic-mutation-tools.mjs";
import { isNavigationTool, callNavigationTool } from "./navigation-tools.mjs";

export class ToolService {
  constructor({ bridge, catalog, confirmations = new ConfirmationStore(), snapshotLibrary, deviceChainLibrary, groupSystemLibrary, midiFeelLibrary, browserMetadata, spliceRoots = [], generationQueuePath,
    liveSetHost = new MacLiveSetHost(), audioExportHost, projectMediaHost, devicePresetHost, trackGroupingHost, liveSetOpenTimeoutMs = 15000, liveSetSaveTimeoutMs = 5000, liveSetLaunchTimeoutMs = 45000, midiExportHost, trackFreezeHost, trackBounceHost, recordingSetupHost, midiImportHost, takeLaneAuditionHost, grooveRemovalHost, audioReverseHost }) {
    this.bridge = bridge;
    this.catalog = new CatalogService(catalog);
    this.confirmations = confirmations;
    this.snapshotLibrary = snapshotLibrary;
    this.deviceChainLibrary = deviceChainLibrary;
    this.groupSystemLibrary = groupSystemLibrary;
    this.midiFeelLibrary = midiFeelLibrary;
    this.browserMetadata = browserMetadata;
    this.spliceRoots = spliceRoots;
    this.generationQueuePath = generationQueuePath;
    this.liveSetHost = liveSetHost;
    this.midiExportHost=midiExportHost??new MacMidiExportHost({liveSetHost});
    this.audioReverseHost=audioReverseHost??new MacAudioReverseHost({liveSetHost});
    this.trackBounceHost=trackBounceHost??new MacTrackBounceHost({liveSetHost});
    this.trackFreezeHost=trackFreezeHost??new MacTrackFreezeHost({liveSetHost});
    this.recordingSetupHost=recordingSetupHost??new MacRecordingSetupHost({liveSetHost});
    this.midiImportHost=midiImportHost??new MacMidiImportHost({liveSetHost});
    this.devicePresetHost=devicePresetHost??new MacDevicePresetHost({liveSetHost});
    this.projectMediaHost=projectMediaHost??new MacProjectMediaHost({liveSetHost});
    this.audioExportHost = audioExportHost ?? new MacAudioExportHost({liveSetHost});
    this.trackGroupingHost = trackGroupingHost ?? new MacTrackGroupingHost({liveSetHost});
    this.takeLaneAuditionHost=takeLaneAuditionHost??new MacTakeLaneAuditionHost({liveSetHost});
    this.grooveRemovalHost = grooveRemovalHost ?? new MacClipGrooveHost({liveSetHost});
    this.liveSetOpenTimeoutMs = liveSetOpenTimeoutMs;
    this.liveSetSaveTimeoutMs = liveSetSaveTimeoutMs;
    this.liveSetLaunchTimeoutMs = liveSetLaunchTimeoutMs;
  }

  discoveryExamples(readNames) {
    return discoverExamples((name, args) => this.call(name, args),
      typeof this.bridge?.requestMany === "function" ? requests => this.bridge.requestMany(requests) : undefined,
      readNames);
  }

  async call(name, args = {}) {
    return withMutationOutcome(name, args, await this.#call(name, args));
  }

  async #call(name, args) {
    if (name === 'set_session_clip_entry') return setSessionClipEntry(this.bridge,this.confirmations,args);
    requestSignal()?.throwIfAborted();
    if (isBridgeRead(name)) return readBridgeContext(this.bridge, name, args);
    if (isNavigationTool(name)) return callNavigationTool(this, name, args);
    if (isHostFileTool(name)) return callHostFileTool(this, name, args);
    if (isSpliceLocalTool(name)) return callSpliceLocalTool(this, name, args);
    if (isMidiFeelTool(name)) return callMidiFeelTool(this, name, args);
    if (isStateSnapshotTool(name)) return callStateSnapshotTool(this, name, args);
    if (isDeviceParameterTool(name)) return callDeviceParameterTool(this, name, args);
    if (isCatalogTool(name)) return callCatalogTool(this, name, args);
    if (isSessionReadTool(name)) return callSessionReadTool(this, name, args);
    if (isLiveSetTool(name)) return callLiveSetTool(this, name, args);
    if (isLooperTool(name)) return callLooperTool(this, name, args);
    if (isSongScaleTool(name)) return callSongScaleTool(this, name, args);
    if (isTakeSceneTool(name)) return callTakeSceneTool(this, name, args);
    if (isSimplerTool(name)) return callSimplerTool(this, name, args);
    if (isArrangementClipTool(name)) return callArrangementClipTool(this, name, args);
    if (isMidiAnalysisTool(name)) return callMidiAnalysisTool(this, name, args);
    if (isMixerPerformanceTool(name)) return callMixerPerformanceTool(this, name, args);
    if (isProducerTool(name)) return callProducerTool(this, name, args);
    if (isFactoryBrowserTool(name)) return callFactoryBrowserTool(this, name, args);
    if (isAudioReadTool(name)) return callAudioReadTool(this, name, args);
    if (isRackTool(name)) return callRackTool(this, name, args);
    if (isBeatRepeatTool(name)) return callBeatRepeatTool(this, name, args);
    if (isDeviceLifecycleTool(name)) return callDeviceLifecycleTool(this, name, args);
    if (isGrooveTransportTool(name)) return callGrooveTransportTool(this, name, args);
    if (isSessionObjectTool(name)) return callSessionObjectTool(this, name, args);
    if (isAudioClipTool(name)) return callAudioClipTool(this, name, args);
    if (isClipEditTool(name)) return callClipEditTool(this, name, args);
    if (isMidiApplyTool(name)) return callMidiApplyTool(this, name, args);
    if (isTrackMixerTool(name)) return callTrackMixerTool(this, name, args);
    if (isGenericMutationTool(name)) return callGenericMutationTool(this, name, args);
    throw new Error(`unknown tool ${name}`);
  }

  async readResource(uri) {
    if (uri === "nks://catalog/products") return { products: this.catalog.products(), catalog: this.catalog.status() };
    if (uri.startsWith("nks://catalog/presets/")) {
      return { preset: this.catalog.get(decodeURIComponent(uri.slice("nks://catalog/presets/".length))) };
    }
    if (uri.startsWith("nks://catalog/artwork/")) {
      return {
        artwork: this.catalog.artwork(
          decodeURIComponent(uri.slice("nks://catalog/artwork/".length))
        )
      };
    }
    if (uri === "ableton://live/status") return this.bridge.request("get_live_state", {});
    if (uri === "ableton://live/transport") return this.bridge.request("get_transport_context", {});
    if (uri === "ableton://live/history") return this.bridge.request("get_history_state", {});
    if (uri === "ableton://set/history") return this.bridge.request("get_history_state", {});
    if (uri === "ableton://set/musical-context") {
      return enrichSongScaleContext(await this.bridge.request("get_song_musical_context", {}));
    }
    if (uri === "ableton://set/mixer") return this.bridge.request("get_set_mixer", {});
    if (uri === "ableton://set/tracks") return this.bridge.request("list_tracks", {});
    if (uri === "ableton://set/scenes") return this.bridge.request("list_scenes", {});
    const trackClips = uri.match(/^ableton:\/\/track\/([^/]+)\/clips$/);
    if (trackClips) return this.bridge.request("list_clips", { trackId: decodeURIComponent(trackClips[1]) });
    const arrangementClips = uri.match(/^ableton:\/\/track\/([^/]+)\/arrangement-clips$/);
    if (arrangementClips) return this.bridge.request("list_arrangement_clips", { trackId: decodeURIComponent(arrangementClips[1]) });
    const trackMixer = uri.match(/^ableton:\/\/track\/([^/]+)\/mixer$/);
    if (trackMixer) return this.bridge.request("get_track_mixer", { trackId: decodeURIComponent(trackMixer[1]) });
    const trackMidiRouting = uri.match(/^ableton:\/\/track\/([^/]+)\/midi-routing$/);
    if (trackMidiRouting) return this.bridge.request("get_track_midi_routing", { trackId: decodeURIComponent(trackMidiRouting[1]) });
    const trackFreeze = uri.match(/^ableton:\/\/track\/([^/]+)\/freeze$/);
    if (trackFreeze) return this.bridge.request("get_track_freeze_state", { trackId: decodeURIComponent(trackFreeze[1]) });
    const clipTiming = uri.match(/^ableton:\/\/track\/([^/]+)\/clip\/([^/]+)\/timing$/);
    if (clipTiming) return this.bridge.request("get_clip_timing", {
      trackId: decodeURIComponent(clipTiming[1]), clipId: decodeURIComponent(clipTiming[2])
    });
    const clipNotes = uri.match(/^ableton:\/\/track\/([^/]+)\/clip\/([^/]+)\/notes$/);
    if (clipNotes) return this.bridge.request("get_midi_clip_notes", {
      trackId: decodeURIComponent(clipNotes[1]), clipId: decodeURIComponent(clipNotes[2])
    });
    const trackRouting = uri.match(/^ableton:\/\/track\/([^/]+)\/routing$/);
    if (trackRouting) return this.bridge.request("get_track_routing", { trackId: decodeURIComponent(trackRouting[1]) });
    const audioClip = uri.match(/^ableton:\/\/track\/([^/]+)\/clip\/([^/]+)\/audio$/);
    if (audioClip) return this.bridge.request("get_audio_clip_state", {
      trackId: decodeURIComponent(audioClip[1]), clipId: decodeURIComponent(audioClip[2])
    });
    const trackDevices = uri.match(/^ableton:\/\/track\/([^/]+)\/devices$/);
    if (trackDevices) return this.bridge.request("list_devices", { trackId: decodeURIComponent(trackDevices[1]) });
    const deviceParameters = uri.match(/^ableton:\/\/device\/([^/]+)\/parameters$/);
    if (deviceParameters) {
      const deviceId = decodeURIComponent(deviceParameters[1]);
      const trackId = deviceId.split(":device-")[0];
      return this.bridge.request("list_device_parameters", { trackId, deviceId });
    }
    throw new Error(`unknown resource ${uri}`);
  }
}
