import { confirmedMutation, consumeConfirmation, issueGuarded, observeDevice, requireExpectedState } from "./tool-write-helpers.mjs";
import { browserMetadataIdentity, browserMetadataLibrary, canonicalLocalSpliceMetadataItem } from "./browser-metadata-access.mjs";
import { browseLocalSpliceDirectory, listConfiguredSpliceRoots, observeLocalSpliceSample, searchLocalSpliceSamples } from "./splice-local-search.mjs";
import { GenerationQueue } from "../../../packages/nks-pipeline/src/generation-queue.mjs";
import { LIVE_BROWSER_ROOTS } from "./browser-roots.mjs";

const BROWSER_ROOTS = new Set(LIVE_BROWSER_ROOTS);

function normalizeBrowserPath(args) {
  if (!BROWSER_ROOTS.has(args.root)) throw new Error(`unknown Live browser root ${args.root}`);
  if (args.path !== undefined && !Array.isArray(args.path)) throw new Error("path must be an array");
  const path = args.path || [];
  if (path.some((part) => typeof part !== "string" || !part.trim())) throw new Error("path entries must be non-empty strings");
  return { root: args.root, path: path.map((part) => part.trim()) };
}

function enqueueNksGenerationJobs(ctx, args) {
  if (!ctx.generationQueuePath) throw new Error("preset catalog is not configured");
  const { productSlug, presetIds, eligible, fingerprint } = GenerationQueue.inspectSelection(
    ctx.generationQueuePath, args.productSlug, args.presetIds);
  const plan = { method: "enqueue_nks_generation_jobs", productSlug, presetIds, eligible, fingerprint };
  const issued = issueGuarded(ctx.confirmations, plan, args);
  if (issued) return issued;
  const queue = GenerationQueue.open(ctx.generationQueuePath);
  try {
    const enqueued = queue.enqueue(productSlug, presetIds, fingerprint);
    return { dryRun: false, enqueued, jobs: GenerationQueue.inspect(ctx.generationQueuePath, productSlug).jobs };
  } finally {
    queue.close();
  }
}

async function getBrowserItemMetadata(ctx, args) {
  const item = await observeBrowserMetadataItem(ctx, args);
  return { item, metadata: browserMetadataLibrary(ctx).get(await browserMetadataIdentity(ctx, item)), nativeLiveCollectionsModified: false };
}

function nksGenerationJob(ctx, name, args) {
  if (!ctx.generationQueuePath) throw new Error("preset catalog is not configured");
  if (typeof args.workerId !== "string" || !args.workerId.trim()) throw new Error("workerId is required");
  if (name === "claim_nks_generation_job") {
    if (typeof args.productSlug !== "string" || !args.productSlug.trim()) throw new Error("productSlug is required");
  } else if (typeof args.presetId !== "string" || !args.presetId.trim()) {
    throw new Error("presetId is required");
  }
  const queue = GenerationQueue.open(ctx.generationQueuePath);
  try {
    if (name === "claim_nks_generation_job") {
      const job = queue.claim(args.workerId, args.productSlug) ?? null;
      return { job, preset: job ? ctx.catalog.get(job.presetId) : null };
    }
    if (name === "heartbeat_nks_generation_job") return { job: queue.heartbeat(args.presetId, args.workerId) };
    if (name === "fail_nks_generation_job") return { job: queue.fail(args.presetId, args.workerId, args.reason) };
    return { job: queue.completeSaved(args.presetId, args.workerId) };
  } finally {
    queue.close();
  }
}

function nksGenerationStatus(ctx, args) {
  if (!ctx.generationQueuePath) throw new Error("preset catalog is not configured");
  return GenerationQueue.inspect(ctx.generationQueuePath, args.productSlug);
}

async function observeBrowserMetadataItem(ctx, args) {
  if (args.root === "local_splice") {
    if (!Array.isArray(args.path) || args.path.length !== 2)
      throw new Error("local_splice path must contain absolute rootPath and relativePath");
    const item = await observeLocalSpliceSample(args.path[0], args.path[1]);
    return canonicalLocalSpliceMetadataItem(item, await listConfiguredSpliceRoots(ctx.spliceRoots));
  }
  const target = normalizeBrowserPath(args);
  if (target.path.length === 0) throw new Error("a browser item path is required");
  const observed = await ctx.bridge.request("get_browser_items", { ...target, offset: 0, limit: 1 });
  const item = observed.item;
  if (!item || item.name !== target.path.at(-1) || typeof item.uri !== "string" || !item.uri)
    throw new Error("exact Live browser item identity is unavailable");
  return { ...target, uri: item.uri, stateVersion: observed.stateVersion };
}

async function setBrowserItemMetadata(ctx, args) {
  const item = await observeBrowserMetadataItem(ctx, args);
  const metadataIdentity = await browserMetadataIdentity(ctx, item);
  const changes = { favorite: args.favorite, tags: args.tags };
  const update = browserMetadataLibrary(ctx).plan(metadataIdentity, args.expectedMetadataRevision, changes);
  const plan = { method: "set_browser_item_metadata", item, metadataIdentity, expectedMetadataRevision: args.expectedMetadataRevision,
    before: update.before, after: update.after, nativeLiveCollectionsModified: false };
  const issued = issueGuarded(ctx.confirmations, plan, args);
  if (issued) return issued;
  const observed = browserMetadataLibrary(ctx).set(metadataIdentity, args.expectedMetadataRevision, changes);
  return { dryRun: false, requested: plan, observed, nativeLiveCollectionsModified: false, timestamp: new Date().toISOString() };
}

async function setPresetMetadata(ctx, args) {
  if (!Number.isInteger(args.expectedMetadataRevision) || args.expectedMetadataRevision < 0) {
    throw new Error("expectedMetadataRevision is required for preset metadata mutations");
  }
  if (args.favorite === undefined && args.tags === undefined) throw new Error("favorite or tags is required");
  const changes = {};
  if (args.favorite !== undefined) changes.favorite = args.favorite;
  if (args.tags !== undefined) changes.tags = args.tags;
  const update = ctx.catalog.planMetadataUpdate(args.presetId, args.expectedMetadataRevision, changes);
  const plan = {
    method: "set_preset_metadata", presetId: args.presetId,
    expectedMetadataRevision: args.expectedMetadataRevision,
    before: update.before, after: update.after
  };
  const issued = issueGuarded(ctx.confirmations, plan, args);
  if (issued) return issued;
  const observed = ctx.catalog.setMetadata(args.presetId, args.expectedMetadataRevision, changes);
  return { dryRun: false, requested: plan, observed, timestamp: new Date().toISOString() };
}

const TOOLS = new Set([
  "search_presets",
  "get_nks_generation_status",
  "get_nks_generation_job",
  "enqueue_nks_generation_jobs",
  "claim_nks_generation_job",
  "heartbeat_nks_generation_job",
  "fail_nks_generation_job",
  "complete_nks_generation_job",
  "get_preset",
  "get_preset_metadata",
  "set_preset_metadata",
  "get_browser_item_metadata",
  "set_browser_item_metadata",
  "search_browser_item_metadata",
]);

export function isCatalogTool(name) {
  return TOOLS.has(name);
}

export async function callCatalogTool(ctx, name, args) {
  if (name === "search_presets") {
    return { presets: ctx.catalog.search(args), catalog: ctx.catalog.status() };
  }
  if (name === "get_nks_generation_status") return nksGenerationStatus(ctx, args);
  if (name === "get_nks_generation_job") {
    if (!ctx.generationQueuePath) throw new Error("preset catalog is not configured");
    return GenerationQueue.inspectJob(ctx.generationQueuePath, args.presetId);
  }
  if (name === "enqueue_nks_generation_jobs") return enqueueNksGenerationJobs(ctx, args);
  if (["claim_nks_generation_job", "heartbeat_nks_generation_job", "fail_nks_generation_job",
    "complete_nks_generation_job"].includes(name)) return nksGenerationJob(ctx, name, args);
  if (name === "get_preset") return { preset: ctx.catalog.get(args.presetId) }
  if (name === "get_preset_metadata") return { presetId: args.presetId, metadata: ctx.catalog.metadata(args.presetId) }
  if (name === "set_preset_metadata") return setPresetMetadata(ctx, args);
  if (name === "get_browser_item_metadata") return getBrowserItemMetadata(ctx, args);
  if (name === "set_browser_item_metadata") return setBrowserItemMetadata(ctx, args);
  if (name === "search_browser_item_metadata") {
    return { items: browserMetadataLibrary(ctx).search(args), limitation: "Private MCP tags and favorites only; saved identities are not reverified against Live or the local filesystem in this search and do not change native collections." };
  }
  throw new Error(`unknown tool ${name}`);
}
