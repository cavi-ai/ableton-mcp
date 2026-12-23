import { browserMetadataIdentity, browserMetadataLibrary, canonicalLocalSpliceMetadataItem } from "./browser-metadata-access.mjs";
import { browseLocalSpliceDirectory, listConfiguredSpliceRoots, observeLocalSpliceSample, searchLocalSpliceSamples } from "./splice-local-search.mjs";

const TOOLS = new Set([
  "list_local_splice_roots",
  "browse_local_splice_directory",
  "search_local_splice_samples",
]);

export function isSpliceLocalTool(name) {
  return TOOLS.has(name);
}

export async function callSpliceLocalTool(ctx, name, args) {
  if (name === "list_local_splice_roots") return listConfiguredSpliceRoots(ctx.spliceRoots);
  if (name === "browse_local_splice_directory") {
    if (args.includeMetadata !== undefined && typeof args.includeMetadata !== "boolean") throw new Error("includeMetadata must be boolean");
    const observed = await browseLocalSpliceDirectory(args, ctx.spliceRoots);
    if (!args.includeMetadata) return observed;
    const library = browserMetadataLibrary(ctx);
    const configuredRoots = await listConfiguredSpliceRoots(ctx.spliceRoots);
    return { ...observed, entries: observed.entries.map((entry) => entry.type === "audio_file" ? {
      ...entry, metadata: library.get(canonicalLocalSpliceMetadataItem({ root: "local_splice",
        path: [observed.rootPath, entry.name], uri: entry.sourcePath }, configuredRoots)),
    } : entry), metadataSource: "private_mcp" };
  }
  if (name === "search_local_splice_samples") {
    if (args.includeMetadata !== undefined && typeof args.includeMetadata !== "boolean") throw new Error("includeMetadata must be boolean");
    if (args.favorite !== undefined && typeof args.favorite !== "boolean") throw new Error("favorite must be boolean");
    if (args.tags !== undefined && (!Array.isArray(args.tags) || args.tags.length > 32 ||
        args.tags.some(tag => typeof tag !== "string" || !tag.trim() || tag.trim().length > 80)))
      throw new Error("tags must be an array of at most 32 non-empty strings of at most 80 characters");
    const requiredTags = args.tags?.map(tag => tag.trim().toLowerCase()) ?? [];
    const filtering = args.favorite !== undefined || requiredTags.length > 0;
    const library = args.includeMetadata || filtering ? browserMetadataLibrary(ctx) : null;
    const configuredRoots = library ? await listConfiguredSpliceRoots(ctx.spliceRoots) : null;
    const itemFor = (sample, rootPath) => canonicalLocalSpliceMetadataItem({ root: "local_splice",
      path: [rootPath, sample.relativePath], uri: sample.sourcePath }, configuredRoots);
    const observed = await searchLocalSpliceSamples({ ...args, matchSample: filtering ? sample => {
      const metadata = library.get(itemFor(sample, sample.rootPath));
      return (args.favorite === undefined || metadata.favorite === args.favorite) &&
        requiredTags.every(tag => metadata.tags.includes(tag));
    } : undefined });
    if (!args.includeMetadata && !filtering) return observed;
    return { ...observed, samples: observed.samples.map((sample) => ({ ...sample,
      metadata: library.get(itemFor(sample, observed.rootPath)) })),
      metadataSource: "private_mcp" };
  }
  throw new Error(`unknown tool ${name}`);
}
