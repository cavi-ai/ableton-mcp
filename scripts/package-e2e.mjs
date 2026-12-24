import assert from "node:assert/strict";
import { execFileSync, spawn } from "node:child_process";
import { copyFileSync, existsSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { createRuntimeIdentity } from "../apps/ableton-mcp/src/runtime-identity.mjs";

const repoRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const work = mkdtempSync(path.join(tmpdir(), "ableton-mcp-package-"));
const consumer = path.join(work, "consumer");

function npm(args, cwd) {
  return execFileSync("npm", args, { cwd, encoding: "utf8", stdio: ["ignore", "pipe", "inherit"] });
}

function exchange(command, args, env, requests) {
  return new Promise((resolve, reject) => {
    const merged = { ...process.env, ...env };
    for (const [key, value] of Object.entries(env)) if (value == null) delete merged[key];
    const child = spawn(command, args, { env: merged, stdio: ["pipe", "pipe", "pipe"] });
    let stdout = "";
    let stderr = "";
    child.stdout.on("data", (chunk) => { stdout += chunk; });
    child.stderr.on("data", (chunk) => { stderr += chunk; });
    child.on("error", reject);
    child.on("exit", (code) => {
      if (code !== 0) reject(new Error(`${path.basename(args[0] ?? command)} exited ${code}: ${stderr}`));
      else resolve(stdout.trim().split("\n").map((line) => JSON.parse(line)));
    });
    child.stdin.end(requests.map((request) => JSON.stringify({ jsonrpc: "2.0", ...request })).join("\n") + "\n");
  });
}

const sourceLock = JSON.parse(readFileSync(path.join(repoRoot, "package-lock.json"), "utf8"));
const coreLockPath = "node_modules/@cavi-ai/mcp-core";
const coreSha = sourceLock.packages[coreLockPath]?.resolved?.split("#").at(-1);
assert.match(coreSha ?? "", /^[0-9a-f]{40}$/u, "the source lockfile must resolve mcp-core to a commit");
const coreSpec = `github:cavi-ai/mcp-core#${coreSha}`;

// Preserve the source manifest for lockfile updates and pin core in the publishable package.
const [{ filename: sourceArchive }] = JSON.parse(npm(["pack", "--json", "--pack-destination", work], repoRoot));
execFileSync("tar", ["-xf", path.join(work, sourceArchive), "-C", work]);
const staged = path.join(work, "package");
assert.deepEqual(createRuntimeIdentity(staged), createRuntimeIdentity(repoRoot),
  "the staged package must contain the source runtime files and manifest");
const manifestPath = path.join(staged, "package.json");
const manifest = JSON.parse(readFileSync(manifestPath, "utf8"));
manifest.dependencies["@cavi-ai/mcp-core"] = coreSpec;
writeFileSync(manifestPath, `${JSON.stringify(manifest, null, 2)}\n`);
const [{ filename }] = JSON.parse(npm(["pack", "--ignore-scripts", "--json", "--pack-destination", work], staged));
const tarball = path.join(work, filename);
mkdirSync(consumer);
writeFileSync(path.join(consumer, "package.json"), JSON.stringify({ name: "consumer", private: true }));
npm(["install", "--no-audit", "--no-fund", tarball], consumer);

const bin = path.join(consumer, "node_modules/.bin/ableton-mcp");
const installed = path.join(consumer, "node_modules/@cavi-ai/ableton-mcp");
const installedManifest = JSON.parse(readFileSync(path.join(installed, "package.json"), "utf8"));
const packageVersion = installedManifest.version;
assert.equal(installedManifest.repository?.url, "git+https://github.com/cavi-ai/ableton-mcp.git",
  "the installed package must name the GitHub repository that publishes it");
assert.equal(installedManifest.dependencies["@cavi-ai/mcp-core"], coreSpec,
  "the installed package must pin the core commit from the source lockfile");
const consumerLock = JSON.parse(readFileSync(path.join(consumer, "package-lock.json"), "utf8"));
assert.equal(consumerLock.packages[coreLockPath]?.resolved?.split("#").at(-1), coreSha,
  "npm must resolve the packed package to the pinned core commit");
const { classifyMutationOutcome } = await import(pathToFileURL(path.join(installed, "apps/ableton-mcp/src/mutation-outcomes.mjs")));
for (const [name, field] of [["capture_session_scene", "captureVerified"], ["duplicate_clip", "copyVerified"]]) {
  const failed = classifyMutationOutcome(name, { expectedStateVersion: 1, dryRun: false },
    { dryRun: false, observed: { stateVersion: 2, [field]: false } });
  assert.equal(failed.status, "outcome_unknown");
}
const help = execFileSync(bin, ["help"], { encoding: "utf8" });
assert.match(help, /"serve"/u);
const identity = JSON.parse(execFileSync(bin, ["identity", "--json"], { encoding: "utf8" }));
assert.deepEqual(identity, createRuntimeIdentity(staged), "the installed package must identify the staged release runtime");
const previewPlan = JSON.parse(execFileSync(process.execPath,
  [path.join(installed, "packages/nks-pipeline/scripts/process-preview.mjs"),
    "--raw", path.join(work, "raw.wav"), "--out", path.join(work, "preview.wav")], { encoding: "utf8" }));
assert.equal(previewPlan.dryRun, true);
assert.equal(existsSync(path.join(work, "preview.wav")), false);
const pilotManifest = path.join(work, "pilot-manifest.json");
writeFileSync(pilotManifest, JSON.stringify({ records: [{ id: "serum-2:0123456789abcdef01234567",
  productSlug: "serum-2", name: "Bass", sourcePath: "/factory/Bass.fxp",
  sourceRelativePath: "Bass/Bass.fxp", sourceFingerprint: "sha256:abc", state: "discovered" },
  { id: "omnisphere:0123456789abcdef01234567", productSlug: "omnisphere", name: "Warm Pad",
    bank: "Factory", subBank: "Pads + Strings", sourceRelativePath: "Factory.db/Warm Pad.prt_omn",
    sourceContainerPath: "/factory/Factory.db", sourceEntryName: "Pads + Strings/Warm Pad.prt_omn",
    sourceFingerprint: "sha256:def", state: "discovered" }] }));
const pilotPlan = JSON.parse(execFileSync(process.execPath,
  [path.join(installed, "packages/nks-pipeline/scripts/build-serum-pilot.mjs"),
    "--manifest", pilotManifest, "--out", path.join(work, "pilot.json")], { encoding: "utf8" }));
assert.equal(pilotPlan.dryRun, true);
assert.equal(pilotPlan.pilotSize, 1);
const omnispherePilotPlan = JSON.parse(execFileSync(process.execPath,
  [path.join(installed, "packages/nks-pipeline/scripts/build-omnisphere-pilot.mjs"),
    "--manifest", pilotManifest, "--out", path.join(work, "omnisphere-pilot.json")], { encoding: "utf8" }));
assert.equal(omnispherePilotPlan.dryRun, true);
assert.equal(omnispherePilotPlan.pilotSize, 1);

const listing = await exchange(bin, ["serve"], {
  ABLETON_MCP_BRIDGE_SOCKET: path.join(work, "absent.sock"),
  ABLETON_MCP_TOOL_PROFILE: null, ABLETON_MCP_TOOL_SLICES: null
}, [
  { id: 1, method: "initialize", params: { protocolVersion: "2025-06-18", capabilities: {}, clientInfo: { name: "package-e2e", version: "0" } } },
  { id: 2, method: "tools/list" },
  { id: 3, method: "resources/list" },
  { id: 4, method: "resources/templates/list" },
  { id: 5, method: "prompts/list" }
]);
assert.equal(listing[0].result.serverInfo.name, "ableton-mcp");
assert.equal(listing[0].result.serverInfo.version, packageVersion);
assert.deepEqual(listing[0].result._meta["ai.cavi/runtime"], identity);
assert.equal(listing[1].result.tools.length, 12);
assert.equal(listing[1].result.tools.some((tool) => tool.name === "get_live_state"), true);
assert.equal(listing[2].result.resources.length, 7);
assert.equal(listing[3].result.resourceTemplates.length, 1);
assert.equal(listing[4].result.prompts.length, 0);

const fixture = await exchange(process.execPath, [path.join(installed, "apps/ableton-mcp/src/server.mjs")], {
  ABLETON_MCP_FIXTURE: "1", ABLETON_MCP_TOOL_PROFILE: "all", ABLETON_MCP_TOOL_SLICES: undefined
}, [
  { id: 1, method: "tools/call", params: { name: "search_presets", arguments: { query: "Deep" } } }
]);
assert.equal(fixture[0].result.content[0].type, "text");

const pageSize = Number(process.env.ABLETON_MCP_TOOLS_LIST_PAGE_SIZE || 63);
const directoryRequests = [{ id: 1, method: "tools/list" }];
for (let page = 1; page < 8; page++) {
  directoryRequests.push({ id: 10 + page, method: "tools/list", params: { cursor: String(page * pageSize) } });
}
const directory = await exchange(bin, ["serve"], { ABLETON_MCP_TOOL_PROFILE: "directory", ABLETON_MCP_TOOL_SLICES: undefined,
  ABLETON_MCP_BRIDGE_SOCKET: path.join(work, "absent.sock") }, directoryRequests);
const directoryTools = [];
for (const request of directoryRequests) {
  const reply = directory.find((message) => message.id === request.id);
  directoryTools.push(...reply.result.tools);
  if (!reply.result.nextCursor) break;
}
assert.equal(directoryTools.some(tool => tool.name === "set_bulk_track_mixer"), true);
for (const tool of directoryTools) for (const hint of ["readOnlyHint", "destructiveHint", "idempotentHint", "openWorldHint"])
  assert.equal(typeof tool.annotations[hint], "boolean", `${tool.name}.${hint}`);

const remoteScripts = path.join(work, "Remote Scripts");
execFileSync(bin, ["install", "--destination", remoteScripts, "--json"], { encoding: "utf8" });
const bridgeFiles = readdirSync(path.join(remoteScripts, "CaviMcpBridge")).sort();
const bridgeSource = readFileSync(path.join(remoteScripts, "CaviMcpBridge/live_helpers.py"), "utf8");
assert.equal(bridgeSource.match(/^BRIDGE_VERSION = "([^"]+)"$/mu)?.[1], packageVersion);
const packagedRemoteScriptFiles = readdirSync(path.join(repoRoot, "ableton", "Remote Scripts", "CaviMcpBridge"))
  .filter(name => name !== "tests" && name !== "__pycache__" && !name.startsWith(".") && !name.endsWith(".pyc")).sort();
assert.deepEqual(bridgeFiles, packagedRemoteScriptFiles);

const doctor = JSON.parse(execFileSync(bin, ["doctor", "--json"], {
  encoding: "utf8",
  env: { ...process.env, ABLETON_MCP_BRIDGE_SOCKET: path.join(work, "absent.sock") }
}));
assert.equal(doctor.ok, false);
assert.deepEqual(doctor.serverIdentity, identity);
assert.match(doctor.bridge.reason, /ENOENT/u);
assert.ok(!existsSync(path.join(installed, "apps/ableton-mcp/test")));

const verifiedPackageOutput = process.argv[2];
if (verifiedPackageOutput) copyFileSync(tarball, verifiedPackageOutput);

process.stdout.write(`${JSON.stringify({
  tarball: filename,
  tools: listing[1].result.tools.length,
  directoryTools: directoryTools.length,
  resources: listing[2].result.resources.length,
  resourceTemplates: listing[3].result.resourceTemplates.length,
  prompts: listing[4].result.prompts.length,
  bridgeFiles
})}\n`);
rmSync(work, { recursive: true, force: true });
