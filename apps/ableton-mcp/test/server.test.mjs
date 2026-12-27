import test from "node:test";
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { createRouter } from "../src/server.mjs";
import { plannedResult } from "./fixtures/tool-results.mjs";
import { listedTools } from "./fixtures/list-tools.mjs";

test("server can be imported from a Node eval without starting stdio", async () => {
  const child = spawn(process.execPath, ["--input-type=module", "-e",
    'const { createRouter } = await import("./src/server.mjs"); const route = createRouter({ call: async () => ({}) }); const tools = []; let cursor; do { const listed = await route({ id: 1, method: "tools/list", params: cursor ? { cursor } : {} }); tools.push(...listed.result.tools); cursor = listed.result.nextCursor; } while (cursor); console.log(JSON.stringify({ result: { tools } }));'
  ], { cwd: new URL("..", import.meta.url), stdio: ["ignore", "pipe", "pipe"] });
  let stdout = "", stderr = "";
  child.stdout.setEncoding("utf8").on("data", chunk => { stdout += chunk; });
  child.stderr.setEncoding("utf8").on("data", chunk => { stderr += chunk; });
  const [code] = await once(child, "exit");
  assert.equal(code, 0, stderr);
  const nodeSqliteWarning = /ExperimentalWarning: SQLite is an experimental feature|Use `node --trace-warnings/;
  assert.deepEqual(stderr.split("\n").filter(line => line && !nodeSqliteWarning.test(line)), []);
  assert.equal(JSON.parse(stdout).result.tools.some(tool => tool.name === "get_live_state"), true);
});

test("initialize advertises only the protocol version this server supports", async () => {
  const route = createRouter({ call: async () => ({}) });
  for (const requested of ["2025-03-26", "2000-01-01", "2026-07-28"]) {
    const reply = await route({ id: 1, method: "initialize", params: { protocolVersion: requested } });
    assert.equal(reply.result.protocolVersion, "2025-03-26");
  }
});

test("MCP accepts an exact parameter choice label as a requested value", async () => {
  const route = createRouter({ call: async (_name, args) => plannedResult({ requested: args.changes[0].value }) });
  const reply = await route({ id: 1, method: "tools/call", params: {
    name: "set_device_parameters", arguments: { trackId: "track-0", deviceId: "track-0:device-0",
      expectedStateVersion: 4, changes: [{ id: "parameter-4", value: "1/12" }] }
  } });
  assert.equal(reply.result.structuredContent.requested, "1/12");
});

test("resource discovery separates concrete URIs from parameterized templates", async () => {
  const route = createRouter({ readResource: async (uri) => ({ uri }) });
  const listed = await route({ id: 1, method: "resources/list" });
  const templated = await route({ id: 2, method: "resources/templates/list" });
  assert.equal(listed.result.resources.length, 9);
  assert.ok(listed.result.resources.every(({ uri }) => !uri.includes("{")));
  assert.equal(templated.result.resourceTemplates.length, 13);
  assert.ok(templated.result.resourceTemplates.every(({ uriTemplate, mimeType }) =>
    uriTemplate.includes("{") && mimeType === "application/json"));
  assert.ok(templated.result.resourceTemplates.some(({ uriTemplate }) =>
    uriTemplate === "ableton://track/{track_id}/clip/{clip_id}/notes"));
  const read = await route({ id: 3, method: "resources/read", params: {
    uri: "ableton://track/track-0/clip/track-0%3Aclip-0/notes"
  } });
  assert.match(read.result.contents[0].text, /track-0%3Aclip-0/);
});

test("stdio sends no reply to notifications and survives invalid requests", async () => {
  const child = spawn(process.execPath, ["src/server.mjs"], {
    cwd: new URL("..", import.meta.url),
    env: { ...process.env, ABLETON_MCP_FIXTURE: "1", ABLETON_MCP_TOOL_PROFILE: "all", ABLETON_MCP_TOOL_SLICES: undefined },
    stdio: ["pipe", "pipe", "pipe"]
  });
  let stdout = "";
  child.stdout.setEncoding("utf8").on("data", (chunk) => { stdout += chunk; });
  child.stderr.resume();
  for (const message of [
    { jsonrpc: "2.0", id: 1, method: "initialize", params: { protocolVersion: "2025-03-26" } },
    { jsonrpc: "2.0", method: "notifications/initialized" },
    { jsonrpc: "2.0", method: "tools/call", params: { name: "search_presets", arguments: {} } },
    null,
    { jsonrpc: "2.0", id: {}, method: "tools/list" },
    { jsonrpc: "2.0", id: 3, method: "tools/call", params: null },
    { jsonrpc: "2.0", id: 4, method: "resources/read", params: [] },
    { jsonrpc: "2.0", id: 5, method: "tools/call", params: {} },
    { jsonrpc: "2.0", id: 2, method: "tools/list" }
  ]) child.stdin.write(`${JSON.stringify(message)}\n`);
  child.stdin.end();
  const [code] = await once(child, "exit");
  assert.equal(code, 0);
  const replies = stdout.trim().split("\n").map(JSON.parse);
  assert.deepEqual(replies.map((reply) => reply.id), [1, null, null, 3, 4, 5, 2]);
  assert.equal(replies[1].error.code, -32600);
  assert.equal(replies[2].error.code, -32600);
  for (const reply of replies.slice(3, 6)) assert.equal(reply.error.code, -32602);
  assert.ok(replies[6].result.tools.length > 0);
});

test("MCP rejects malformed tool arguments before service dispatch", async () => {
  let dispatches = 0;
  const route = createRouter({ call: async () => { dispatches++; return plannedResult({ accepted: true }); } });
  for (const argumentsValue of [null, [], "bad", { trackId: "track-0" },
    { expectedStateVersion: 1, trackId: "track-0", armed: "yes" },
    { expectedStateVersion: 1, trackId: "track-0", armed: true, extra: true }]) {
    const reply = await route({ id: 1, method: "tools/call", params: { name: "arm_track", arguments: argumentsValue } });
    assert.equal(reply.error, undefined);
    assert.equal(reply.result.isError, true);
    assert.match(reply.result.content[0].text, /invalid tool arguments/);
  }
  assert.equal(dispatches, 0);
  const accepted = await route({ id: 2, method: "tools/call", params: {
    name: "arm_track", arguments: { expectedStateVersion: 1, trackId: "track-0", armed: true }
  } });
  assert.equal(accepted.result.structuredContent.accepted, true);
  assert.equal(dispatches, 1);
});

test("MCP returns handler failures and invalid arguments as tool results", async () => {
  const route = createRouter({ call: async () => { throw new Error("bridge unavailable"); } });
  const failed = await route({ id: 1, method: "tools/call", params: { name: "get_live_state", arguments: {} } });
  assert.equal(failed.error, undefined);
  assert.equal(failed.result.isError, true);
  assert.deepEqual(failed.result.content, [{ type: "text", text: "bridge unavailable" }]);
  const invalid = await route({ id: 2, method: "tools/call", params: { name: "list_clips", arguments: {} } });
  assert.equal(invalid.error, undefined);
  assert.equal(invalid.result.isError, true);
  assert.match(invalid.result.content[0].text, /trackId/);
  const extra = await route({ id: 3, method: "tools/call", params: { name: "get_live_state", arguments: { extra: true } } });
  assert.equal(extra.error, undefined);
  assert.equal(extra.result.isError, true);
  assert.match(extra.result.content[0].text, /extra/);
});

test("MCP exposes and validates nested MIDI repeat counts", async () => {
  const route = createRouter({ call: async (_name, args) => plannedResult({ repeats: args.operation.repeats }) });
  const listed = await listedTools(route);
  const tool = listed.find(({ name }) => name === "transform_midi_notes");
  assert.equal(tool.inputSchema.properties.operation.properties.repeats?.maximum, 16);
  const args = { expectedStateVersion: 1, trackId: "track-0", clipId: "track-0:clip-0", noteIds: [7],
    operation: { type: "duplicate", offsetBeats: 1, repeats: 2 } };
  const accepted = await route({ id: 2, method: "tools/call", params: { name: tool.name, arguments: args } });
  assert.equal(accepted.result.structuredContent.repeats, 2);
  for (const repeats of [0, 17, 1.5, "2"]) {
    const reply = await route({ id: 3, method: "tools/call", params: { name: tool.name,
      arguments: { ...args, operation: { ...args.operation, repeats } } } });
    assert.equal(reply.error, undefined);
    assert.equal(reply.result.isError, true);
    assert.match(reply.result.content[0].text, /invalid tool arguments/);
  }
});

test("stdio server initializes and lists MCP resources and tools", async () => {
  const child = spawn(process.execPath, ["src/server.mjs"], {
    cwd: new URL("..", import.meta.url),
    env: { ...process.env, ABLETON_MCP_FIXTURE: "1", ABLETON_MCP_TOOL_PROFILE: "all", ABLETON_MCP_TOOL_SLICES: undefined },
    stdio: ["pipe", "pipe", "pipe"]
  });
  let stdout = "";
  let stderr = "";
  child.stdout.setEncoding("utf8").on("data", (chunk) => { stdout += chunk; });
  child.stderr.setEncoding("utf8").on("data", (chunk) => { stderr += chunk; });
  const pageSize = Number(process.env.ABLETON_MCP_TOOLS_LIST_PAGE_SIZE || 63);
  const pageRequests = [{ jsonrpc: "2.0", id: 3, method: "tools/list", params: {} }];
  for (let page = 1; page < 8; page++) {
    pageRequests.push({ jsonrpc: "2.0", id: 30 + page, method: "tools/list", params: { cursor: String(page * pageSize) } });
  }
  for (const message of [
    { jsonrpc: "2.0", id: 1, method: "initialize", params: { protocolVersion: "2025-03-26" } },
    { jsonrpc: "2.0", id: 2, method: "resources/list", params: {} },
    ...pageRequests,
    { jsonrpc: "2.0", id: 4, method: "tools/call", params: { name: "search_presets", arguments: { productSlug: "serum-2", query: "Deep" } } }
    ,{ jsonrpc: "2.0", id: 5, method: "resources/read", params: { uri: "ableton://live/status" } }
  ]) child.stdin.write(`${JSON.stringify(message)}\n`);
  child.stdin.end();
  await once(child, "exit");
  const messages = stdout.trim().split("\n").map(JSON.parse);
  const tools = [];
  for (const request of pageRequests) {
    const reply = messages.find((message) => message.id === request.id);
    tools.push(...reply.result.tools);
    if (!reply.result.nextCursor) break;
  }
  const call = messages.find((message) => message.id === 4);
  const read = messages.find((message) => message.id === 5);
  assert.equal(messages[0].result.serverInfo.name, "ableton-mcp");
  assert.equal(messages[1].result.resources.length, 9);
  assert.equal(messages[1].result.resources.some(({ uri }) => uri.startsWith("komplete://")), false);
  assert.equal(messages[1].result.resources.some(({ uri }) => uri.includes("{")), false);
  assert.equal(tools.some((tool) => tool.name === "set_device_parameters"), true);
  assert.equal(tools.some((tool) => tool.name === "create_midi_clip"), true);
  assert.equal(tools.some((tool) => tool.name === "get_clip_parameter_envelope"), true);
  assert.equal(tools.some((tool) => tool.name === "set_clip_parameter_envelope"), true);
  assert.equal(tools.some((tool) => tool.name === "get_midi_clip_notes"), true);
  assert.equal(tools.some((tool) => tool.name === "get_midi_clip_notes_extended"), true);
  assert.equal(tools.some((tool) => tool.name === "set_midi_note_properties"), true);
  assert.equal(tools.some((tool) => tool.name === "transform_midi_notes"), true);
  const transform = tools.find((tool) => tool.name === "transform_midi_notes");
  assert.equal(transform.inputSchema.properties.operation.type, "object");
  assert.deepEqual(transform.inputSchema.properties.operation.properties.target.enum, ["start", "end", "both"]);
  for (const tool of tools) {
    assert.equal(tool.inputSchema.additionalProperties, false, `${tool.name} must reject unknown arguments`);
    assert.doesNotMatch(tool.description, /^Ableton NKS operation:/, `${tool.name} needs an actionable description`);
  }
  for (const name of ["set_song_musical_context", "set_clip_timing", "set_device_parameters", "create_midi_clip", "set_clip_parameter_envelope", "set_midi_note_properties", "panic", "transport_play", "transport_stop", "set_tempo", "set_track_mixer", "launch_scene", "launch_clip", "stop_clip", "arm_track"]) {
    const tool = tools.find((candidate) => candidate.name === name);
    assert.equal(tool.inputSchema.required.includes("expectedStateVersion"), true, `${name} must advertise its state guard`);
  }
  assert.equal(tools.some((tool) => tool.name === "get_audio_clip_state"), true);
  assert.equal(tools.some((tool) => tool.name === "set_audio_clip_state"), true);
  assert.equal(tools.some((tool) => tool.name === "get_history_state"), true);
  assert.equal(tools.some((tool) => tool.name === "undo"), true);
  assert.equal(tools.some((tool) => tool.name === "redo"), true);
  assert.equal(tools.some((tool) => tool.name === "get_automation_capabilities"), true);
  assert.equal(tools.some((tool) => tool.name === "get_track_mixer"), true);
  assert.equal(tools.some((tool) => tool.name === "get_track_routing"), true);
  assert.equal(tools.some((tool) => tool.name === "set_track_routing"), true);
  assert.equal(tools.some((tool) => tool.name === "set_group_fold_state"), true);
  assert.equal(tools.some((tool) => tool.name === "route_tracks_to_bus"), true);
  assert.equal(tools.some((tool) => tool.name === "get_set_mixer"), true);
  assert.equal(tools.some((tool) => tool.name === "list_producer_chain_blueprints"), true);
  assert.equal(tools.some((tool) => tool.name === "get_producer_chain_blueprint"), true);
  assert.equal(tools.some((tool) => tool.name === "set_master_mixer"), true);
  assert.equal(tools.some((tool) => tool.name === "set_return_mixer"), true);
  assert.equal(tools.some((tool) => tool.name === "list_factory_device_profiles"), true);
  assert.equal(tools.some((tool) => tool.name === "get_factory_device_context"), true);
  assert.equal(tools.some((tool) => tool.name === "get_factory_browser_items"), true);
  assert.equal(tools.some((tool) => tool.name === "load_factory_browser_item"), true);
  assert.equal(tools.some((tool) => tool.name === "get_browser_items"), true);
  assert.equal(tools.some((tool) => tool.name === "load_browser_item"), true);
  assert.equal(tools.some((tool) => tool.name === "search_browser_items"), true);
  assert.equal(tools.some((tool) => tool.name === "get_preset_metadata"), true);
  const metadataMutation = tools.find((tool) => tool.name === "set_preset_metadata");
  assert.equal(metadataMutation.inputSchema.required.includes("expectedMetadataRevision"), true);
  assert.equal(tools.some((tool) => tool.name === "set_device_active"), true);
  assert.equal(tools.some((tool) => tool.name === "delete_device"), true);
  assert.equal(tools.some((tool) => tool.name === "get_device_hierarchy"), true);
  assert.equal(tools.some((tool) => tool.name === "get_song_musical_context"), true);
  assert.equal(tools.some((tool) => tool.name === "set_song_musical_context"), true);
  assert.equal(tools.some((tool) => tool.name === "get_transport_recording_context"), true);
  assert.equal(tools.some((tool) => tool.name === "set_transport_recording_context"), true);
  assert.equal(tools.some((tool) => tool.name === "list_arrangement_cue_points"), true);
  assert.equal(tools.some((tool) => tool.name === "create_arrangement_cue_point"), true);
  assert.equal(tools.some((tool) => tool.name === "delete_arrangement_cue_point"), true);
  assert.equal(tools.some((tool) => tool.name === "get_clip_timing"), true);
  assert.equal(tools.some((tool) => tool.name === "set_clip_timing"), true);
  assert.equal(tools.some((tool) => tool.name === "create_track"), true);
  assert.equal(tools.some((tool) => tool.name === "create_scene"), true);
  assert.equal(tools.some((tool) => tool.name === "rename_session_object"), true);
  assert.equal(tools.some((tool) => tool.name === "duplicate_session_object"), true);
  assert.equal(tools.some((tool) => tool.name === "delete_session_object"), true);
  assert.equal(tools.some((tool) => tool.name === "get_transport_context"), true);
  assert.equal(tools.some((tool) => tool.name === "set_transport_context"), true);
  assert.equal(tools.some((tool) => tool.name === "duplicate_clip"), true);
  assert.equal(tools.some((tool) => tool.name === "delete_clip"), true);
  assert.equal(tools.some((tool) => tool.name === "duplicate_clip_loop"), true);
  assert.equal(tools.some((tool) => tool.name === "list_tracks"), true);
  assert.equal(tools.some((tool) => tool.name === "list_devices"), true);
  assert.equal(tools.some((tool) => tool.name.startsWith("komplete_")), false);
  assert.equal(call.result.content[0].type, "text");
  assert.equal(JSON.parse(read.result.contents[0].text).method, "get_live_state");
  assert.match(stderr, /fixture mode/);
  assert.equal(stdout.includes("fixture mode"), false);
});

test("stdio server starts when launched through a symlinked path", async () => {
  const { mkdtemp, symlink } = await import("node:fs/promises");
  const { tmpdir } = await import("node:os");
  const { join } = await import("node:path");
  const { fileURLToPath } = await import("node:url");
  const link = join(await mkdtemp(join(tmpdir(), "ableton-mcp-link-")), "app");
  await symlink(fileURLToPath(new URL("..", import.meta.url)), link);
  const child = spawn(process.execPath, [join(link, "src/server.mjs")], {
    env: { ...process.env, ABLETON_MCP_FIXTURE: "1", ABLETON_MCP_TOOL_PROFILE: "all", ABLETON_MCP_TOOL_SLICES: undefined },
    stdio: ["pipe", "pipe", "pipe"]
  });
  let stdout = "";
  child.stdout.setEncoding("utf8").on("data", (chunk) => { stdout += chunk; });
  child.stdin.end(`${JSON.stringify({ jsonrpc: "2.0", id: 1, method: "tools/list" })}\n`);
  await once(child, "exit");
  assert.ok(JSON.parse(stdout.trim()).result.tools.length > 0);
});
