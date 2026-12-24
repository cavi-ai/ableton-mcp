import test from "node:test";
import assert from "node:assert/strict";
import { mkdtemp, symlink, mkdir, writeFile, readFile, readdir, realpath, stat, rm } from "node:fs/promises";
import { join } from "node:path";
import { tmpdir } from "node:os";
import { fileURLToPath, pathToFileURL } from "node:url";
import { parseCli, runCli } from "../src/cli.mjs";
import { isMainModule, PACKAGE_VERSION } from "../src/paths.mjs";
import { ToolService } from "../src/tool-service.mjs";

test("CLI validation preserves real guarded confirmation execution", async () => {
  let tempo = 120;
  const service = new ToolService({ catalog: {}, bridge: { request: async (method, args) => {
    if (method === "get_live_state") return { stateVersion: 1, tempo };
    if (method === "set_tempo") { tempo = args.tempo; return { stateVersion: 2, tempo }; }
    throw new Error(`unexpected method ${method}`);
  } } });
  const dependencies = { runtimeFactory: () => ({ service, close() {} }), stdout: () => {} };
  const args = { expectedStateVersion: 1, tempo: 128 };
  const dry = await runCli(["call", "set_tempo", "--args", JSON.stringify(args)], dependencies);
  assert.equal(tempo, 120);
  const result = await runCli(["call", "set_tempo", "--args", JSON.stringify({ ...args, dryRun: false,
    confirmationToken: dry.confirmation.token, planHash: dry.confirmation.planHash })], dependencies);
  assert.equal(result.dryRun, false);
  assert.equal(tempo, 128);
});

test("CLI parses commands and global JSON output", () => {
  assert.deepEqual(parseCli(["doctor", "--json"]), { command: "doctor", json: true, args: [] });
  assert.deepEqual(parseCli(["install", "--live-version", "12.4"]), {
    command: "install",
    json: false,
    args: ["--live-version", "12.4"]
  });
});

test("CLI rejects malformed arguments before opening runtime resources", async () => {
  let opened = 0;
  const runtimeFactory = () => { opened++; return { service: { call: async () => ({}) }, close() {} }; };
  for (const encoded of ["{", "null", "[]", '{"expectedStateVersion":1,"trackId":"track-0","armed":"yes"}',
    '{"expectedStateVersion":1,"trackId":"track-0","armed":true,"extra":1}']) {
    await assert.rejects(() => runCli(["call", "arm_track", "--args", encoded], { runtimeFactory, stdout: () => {} }));
  }
  await assert.rejects(() => runCli(["call", "not_a_tool"], { runtimeFactory, stdout: () => {} }), /unknown tool/);
  assert.equal(opened, 0);
});

test("CLI recognizes an npm-style executable symlink as the main module", async () => {
  const root = await mkdtemp(join(tmpdir(), "ableton-mcp-bin-"));
  const target = new URL("../src/cli.mjs", import.meta.url);
  const link = join(root, "ableton-mcp");
  await symlink(target, link);
  assert.equal(isMainModule(pathToFileURL(target.pathname).href, link), true);
});

test("install copies the packaged Remote Script without deleting unrelated files", async () => {
  const root = await mkdtemp(join(tmpdir(), "ableton-mcp-cli-"));
  const source = join(root, "source");
  const destination = join(root, "Remote Scripts");
  const writes = [];
  const fs = {
    async cp(from, to, options) { writes.push({ from, to, options }); },
    async mkdir(path, options) { writes.push({ mkdir: path, options }); },
    async rm(path, options) { writes.push({ rm: path, options }); }
  };
  const output = [];
  const result = await runCli(["install", "--destination", destination], {
    fs,
    sourceRoot: source,
    platform: "darwin",
    home: root,
    stdout: (line) => output.push(line)
  });
  assert.equal(result.installed, true);
  assert.equal(result.destination, join(destination, "CaviMcpBridge"));
  assert.deepEqual(writes[0], { mkdir: destination, options: { recursive: true } });
  assert.deepEqual(writes[1], { rm: join(destination, "CaviMcpBridge", "__pycache__"),
    options: { recursive: true, force: true } });
  assert.equal(writes[2].from, join(source, "ableton", "Remote Scripts", "CaviMcpBridge"));
  assert.equal(writes[2].options.recursive, true);
  assert.equal("force" in writes[2].options, false);
});

test("install excludes packaged tests and Python caches while copying runtime bridge files", async () => {
  const root = await mkdtemp(join(tmpdir(), "ableton-mcp-install-filter-"));
  const source = join(root, "source", "ableton", "Remote Scripts", "CaviMcpBridge");
  const destination = join(root, "installed");
  try {
    await mkdir(join(source, "tests", "__pycache__"), { recursive: true });
    await mkdir(join(source, "__pycache__"));
    await writeFile(join(source, "bridge.py"), "runtime bridge\n");
    await writeFile(join(source, "tests", "test_dispatch.py"), "test-only\n");
    await writeFile(join(source, "__pycache__", "bridge.pyc"), "cache-only\n");
    await runCli(["install", "--destination", destination], { sourceRoot: join(root, "source"), stdout: () => {} });
    assert.equal(await readFile(join(destination, "CaviMcpBridge", "bridge.py"), "utf8"), "runtime bridge\n");
    await assert.rejects(stat(join(destination, "CaviMcpBridge", "tests")), { code: "ENOENT" });
    await assert.rejects(stat(join(destination, "CaviMcpBridge", "__pycache__")), { code: "ENOENT" });
  } finally { await rm(root, { recursive: true, force: true }); }
});

test("doctor reports actionable configuration without requiring an NKS catalog", async () => {
  const root = await mkdtemp(join(tmpdir(), "ableton-mcp-doctor-"));
  const result = await runCli(["doctor", "--json"], {
    platform: "darwin",
    home: root,
    env: { ABLETON_MCP_BRIDGE_SOCKET: join(root, "missing.sock") },
    stdout: () => {}
  });
  assert.equal(result.catalog.configured, false);
  assert.equal(result.bridge.connected, false);
  assert.equal(result.ok, false);
});

test("doctor verifies bridge version and capabilities through a real probe", async () => {
  const result = await runCli(["doctor", "--json"], {
    platform: "darwin",
    home: "/Users/test",
    bridgeProbe: async () => ({
      bridgeVersion: "0.2.1",
      capabilities: ["list_scenes", "transport_play"]
    }),
    stdout: () => {}
  });
  assert.equal(result.ok, false);
  assert.equal(result.bridge.missingCapabilities.includes("get_track_routing"), true);
  assert.equal(result.bridge.missingCapabilities.includes("list_scenes"), false);
  assert.equal(result.bridge.version, "0.2.1");
  assert.equal(result.bridge.capabilities.includes("list_scenes"), true);
});

test("doctor rejects a stale bridge handshake", async () => {
  const result = await runCli(["doctor", "--json"], {
    platform: "darwin",
    home: "/Users/test",
    bridgeProbe: async () => ({ stateVersion: 1 }),
    stdout: () => {}
  });
  assert.equal(result.ok, false);
  assert.equal(result.bridge.reason, `outdated bridge: expected ${PACKAGE_VERSION}`);
});

test('doctor cannot report health when a failed probe provides no error message',async()=>{
 for(const error of [new Error(''),null]){
  const result=await runCli(['doctor','--json'],{platform:'win32',home:'/not-installed',env:{},
   bridgeProbe:async()=>{throw error;},stdout:()=>{}});
  assert.equal(result.ok,false);assert.equal(result.bridge.liveStateAvailable,false);
  assert.equal(result.bridge.connected,null);assert.equal(result.bridge.protocol,'unconfirmed');
  assert.equal(result.bridge.capabilities,null);assert.equal(result.bridge.missingCapabilities,null);
  assert.ok(result.bridge.reason.length>0);
 }
});

test("doctor exposes a stale bundled Remote Script beside a current User Library copy", async () => {
  const packagedRemoteScriptFiles = (await readdir(fileURLToPath(new URL("../../../ableton/Remote Scripts/CaviMcpBridge", import.meta.url))))
    .filter(name => name !== "tests" && name !== "__pycache__" && !name.startsWith(".") && !name.endsWith(".pyc")).sort();
  const root = await mkdtemp(join(tmpdir(), "ableton-mcp-copies-"));
  const sourceRoot = join(root, "source");
  const home = join(root, "home");
  const applicationsRoot = join(root, "Applications");
  const source = join(sourceRoot, "ableton", "Remote Scripts", "CaviMcpBridge");
  const userCopy = join(home, "Music", "Ableton", "User Library", "Remote Scripts", "CaviMcpBridge");
  const bundledCopy = join(applicationsRoot, "Ableton Live 12 Suite.app", "Contents", "App-Resources", "MIDI Remote Scripts", "CaviMcpBridge");
  try {
    for (const directory of [source, userCopy, bundledCopy]) await mkdir(directory, { recursive: true });
    for (const staleFile of ["capabilities.json", "midi_time_scaling.py", "return_removal.py", "session_arrangement.py", "session_overdub.py", "simpler_sample.py", "track_copy.py"]) {
      for (const name of packagedRemoteScriptFiles) {
        await writeFile(join(source, name), `${name}: current`);
        await writeFile(join(userCopy, name), `${name}: current`);
        await writeFile(join(bundledCopy, name), name === staleFile ? `${name}: stale` : `${name}: current`);
      }
      const result = await runCli(["doctor", "--json"], {
        home, applicationsRoot, sourceRoot, platform: "darwin",
        bridgeProbe: async () => ({ bridgeVersion: "0.2.1", capabilities: [], scriptDirectory: bundledCopy }), stdout: () => {}
      });
      assert.deepEqual(result.remoteScriptCopies, [
        { path: userCopy, matchesPackagedFiles: true, differingFiles: [] },
        { path: bundledCopy, matchesPackagedFiles: false, differingFiles: [staleFile] }
      ]);
      assert.equal(result.bridge.scriptDirectory, bundledCopy);
    }
    const capabilities = JSON.parse(await readFile(fileURLToPath(new URL("../../../ableton/Remote Scripts/CaviMcpBridge/capabilities.json", import.meta.url)), "utf8"));
    const stale = await runCli(["doctor", "--json"], {
      home, applicationsRoot, sourceRoot, platform: "darwin",
      bridgeProbe: async () => ({ bridgeVersion: PACKAGE_VERSION, capabilities, scriptDirectory: bundledCopy }), stdout: () => {}
    });
    assert.equal(stale.ok, false);
    assert.match(stale.bridge.reason, /Remote Script files differ from package/);
    assert.equal(stale.bridge.scriptDirectory, bundledCopy);
  } finally { await rm(root, { recursive: true, force: true }); }
});

test("doctor checks the loaded copy outside the default roots and through a User Library alias", async t => {
  const root = await mkdtemp(join(tmpdir(), "ableton-mcp-custom-copy-"));
  t.after(() => rm(root, { recursive: true, force: true }));
  const home = join(root, "home");
  const destination = join(root, "Custom Remote Scripts");
  const dependencies = { home, platform: "darwin", applicationsRoot: join(root, "Applications"), stdout: () => {} };
  const installed = await runCli(["install", "--destination", destination], dependencies);
  const scriptDirectory = await realpath(installed.destination);
  const capabilities = JSON.parse(await readFile(join(scriptDirectory, "capabilities.json"), "utf8"));
  const doctor = () => runCli(["doctor", "--json"], { ...dependencies,
    bridgeProbe: async () => ({ bridgeVersion: PACKAGE_VERSION, capabilities, scriptDirectory }) });

  assert.equal((await doctor()).ok, true);
  await writeFile(join(scriptDirectory, "bridge.py"), "stale bridge\n");
  const stale = await doctor();
  assert.equal(stale.ok, false);
  assert.match(stale.bridge.reason, /Remote Script files differ from package: bridge\.py/);
  assert.deepEqual(stale.remoteScriptCopies, [{ path: scriptDirectory, matchesPackagedFiles: false, differingFiles: ["bridge.py"] }]);

  const library = join(home, "Music", "Ableton", "User Library");
  await mkdir(library, { recursive: true });
  await symlink(destination, join(library, "Remote Scripts"), "dir");
  const aliased = await doctor();
  assert.equal(aliased.ok, false);
  assert.deepEqual(aliased.remoteScriptCopies, [{ ...stale.remoteScriptCopies[0],
    path: join(library, "Remote Scripts", "CaviMcpBridge") }]);
});

test("uninstall removes only the named CaviMcpBridge directory", async () => {
  const removed = [];
  const root = "/Users/test/Music/Ableton/User Library/Remote Scripts";
  const result = await runCli(["uninstall", "--destination", root], {
    fs: {
      async rm(path, options) { removed.push({ path, options }); }
    },
    platform: "darwin",
    home: "/Users/test",
    stdout: () => {}
  });
  assert.equal(result.removed, true);
  assert.deepEqual(removed, [{
    path: join(root, "CaviMcpBridge"),
    options: { recursive: true, force: false }
  }]);
});

test("call and resource expose the MCP service through the CLI", async () => {
  const calls = [];
  const runtimeFactory = (environment, options) => ({
    service: {
      async call(name, args) { calls.push({ name, args }); return { stateVersion: 1, tracks: [] }; },
      async readResource(uri) { calls.push({ uri }); return { scenes: [] }; }
    },
    close() { calls.push({ closed: true, options }); }
  });
  const output = [];
  await runCli(["call", "list_tracks", "--args", "{}", "--json"], {
    runtimeFactory,
    stdout: (line) => output.push(line)
  });
  await runCli(["resource", "ableton://set/scenes", "--json"], {
    runtimeFactory,
    stdout: (line) => output.push(line)
  });
  assert.deepEqual(calls, [
    { name: "list_tracks", args: {} },
    { closed: true, options: { persistentConfirmations: true } },
    { uri: "ableton://set/scenes" },
    { closed: true, options: undefined }
  ]);
  assert.equal(JSON.parse(output[0]).tracks.length, 0);
});

test("prompt commands are removed and print help without opening a runtime", async () => {
  const opened = [];
  const runtimeFactory = () => { opened.push(true); return { close() {} }; };
  for (const argv of [["prompts", "--json"], ["prompt", "produce-drum-pattern", "--json"]]) {
    const result = await runCli(argv, { runtimeFactory, stdout: () => {} });
    assert.equal(result.usage, "ableton-mcp <command> [--json]");
    assert.equal(result.commands.includes("prompts") || result.commands.includes("prompt"), false);
  }
  assert.deepEqual(opened, []);
});
