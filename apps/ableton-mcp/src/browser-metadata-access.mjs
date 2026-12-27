import { relative, sep } from "node:path";
import { listConfiguredSpliceRoots, observeLocalSpliceSample } from "./splice-local-search.mjs";

export function canonicalLocalSpliceMetadataItem(item, configuredRoots) {
  const root = configuredRoots.roots.filter(candidate => candidate.available &&
    (item.uri === candidate.rootPath || item.uri.startsWith(`${candidate.rootPath}${sep}`)))
    .sort((left, right) => left.rootPath.length - right.rootPath.length)[0];
  if (!root) return item;
  return { ...item, path: [root.rootPath, relative(root.rootPath, item.uri).split(sep).join("/")] };
}

export function browserMetadataLibrary(ctx) {
  if (!ctx.browserMetadata) throw new Error("browser metadata library is not configured");
  return typeof ctx.browserMetadata === "function" ? ctx.browserMetadata() : ctx.browserMetadata;
}

export async function browserMetadataIdentity(ctx, item, configuredRoots) {
  if (item.root !== "user_folders" || !Array.isArray(item.path) || item.path.length < 2 ||
      item.path.slice(1).some(segment => typeof segment !== "string" || /[:#%]/u.test(segment)) ||
      typeof item.uri !== "string" || browserMetadataLibrary(ctx).get(item).revision > 0) return item;
  const roots = configuredRoots ?? await listConfiguredSpliceRoots(ctx.spliceRoots);
  for (const root of roots.roots) {
    if (!root.available || ![root.rootPath, root.configuredPath].some(path =>
      item.uri === `userfolder:${path}#${item.path.slice(1).join(":")}`)) continue;
    try {
      return canonicalLocalSpliceMetadataItem(
        await observeLocalSpliceSample(root.rootPath, item.path.slice(1).join("/")), roots);
    } catch { return item; }
  }
  return item;
}
