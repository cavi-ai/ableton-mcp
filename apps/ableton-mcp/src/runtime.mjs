import { Catalog } from "../../../packages/nks-pipeline/src/catalog.mjs";
import { UnixBridgeClient } from "./bridge-client.mjs";
import { ToolService } from "./tool-service.mjs";
import { resolveRuntimeConfig } from "./paths.mjs";
import { FileConfirmationStore } from "./confirmation-store.mjs";
import { SnapshotLibrary } from "./snapshot-library.mjs";
import { join } from "node:path";
import { BrowserMetadataLibrary } from "./browser-metadata-library.mjs";
import { MacLiveSetHost } from "./live-set-host.mjs";
import { bridgeLaunchLimits } from "./runtime-limits.mjs";

const emptyCatalog = {
  configured: false,
  search: () => [],
  get: () => undefined,
  products: () => [],
  getArtwork: () => undefined,
  artworkForPreset: () => undefined,
  metadata: () => { throw new Error("preset catalog is not configured"); },
  planMetadataUpdate: () => { throw new Error("preset catalog is not configured"); },
  setMetadata: () => { throw new Error("preset catalog is not configured"); },
  close: () => {}
};

export function createConfiguredService(environment = process.env, { persistentConfirmations = false } = {}) {
  const { catalogPath, socketPath, confirmationDirectory, snapshotDirectory, browserMetadataPath, spliceRoots,
    liveAppPath, confirmationMismatch, maxFrameBytes } = resolveRuntimeConfig(environment);
  const bridgeLimits = bridgeLaunchLimits(environment, maxFrameBytes);
  const catalog = catalogPath ? Catalog.open(catalogPath) : emptyCatalog;
  const bridge = new UnixBridgeClient(socketPath, { maxBytes: maxFrameBytes });
  const confirmations = persistentConfirmations
    ? new FileConfirmationStore({ directory: confirmationDirectory, mismatchPolicy: confirmationMismatch })
    : undefined;
  let browserLibrary;
  const browserMetadata = () => (browserLibrary ??= new BrowserMetadataLibrary({ path: browserMetadataPath }));
  const service = new ToolService({ bridge, catalog, confirmations, spliceRoots, generationQueuePath: catalogPath,
      liveSetHost: new MacLiveSetHost({ appPath: liveAppPath, bridgeSocketPath: socketPath, bridgeLimits }),
      snapshotLibrary: new SnapshotLibrary({ directory: snapshotDirectory }),
      groupSystemLibrary: new SnapshotLibrary({ directory: join(snapshotDirectory, "group-systems"),
        formats: ["cavi-group-system-v1"] }),
      deviceChainLibrary: new SnapshotLibrary({ directory: join(snapshotDirectory, "device-chains"),
        formats: ["cavi-device-chain-v1", "cavi-device-chain-v2", "cavi-device-chain-v3", "cavi-device-chain-v4", "cavi-device-chain-v5", "cavi-device-chain-v6"] }),
      midiFeelLibrary: new SnapshotLibrary({ directory: join(snapshotDirectory, "midi-feel"),
        formats: ["cavi-midi-feel-v1"] }), browserMetadata });
  return {
    service,
    close: () => { bridge.close(); browserLibrary?.close(); catalog.close(); }
  };
}
