import test from "node:test";
import assert from "node:assert/strict";
import { createRouter } from "../src/server.mjs";
import { ToolService } from "../src/tool-service.mjs";
import { toolContracts } from "../src/tool-contracts.mjs";
import { plannedResult } from "./fixtures/tool-results.mjs";
import { listedTools } from "./fixtures/list-tools.mjs";

test("tools/list reuses discovery reads across pages and refreshes on a new listing", async () => {
  const previous = process.env.ABLETON_MCP_TOOLS_LIST_PAGE_SIZE;
  process.env.ABLETON_MCP_TOOLS_LIST_PAGE_SIZE = "2";
  try {
    let reads = 0;
    const route = createRouter({ discoveryExamples: async () => { reads++; return {}; } }, { toolProfile: "all" });
    const invalid = await route({ id: 0, method: "tools/list", params: { cursor: "invalid" } });
    assert.equal(invalid.error.code, -32602);
    assert.equal(reads, 0);
    const first = await route({ id: 1, method: "tools/list" });
    assert.equal(first.result.tools.length, 2);
    assert.equal(typeof first.result.nextCursor, "string");
    const second = await route({ id: 2, method: "tools/list", params: { cursor: first.result.nextCursor } });
    assert.equal(second.result.tools.length, 2);
    assert.notEqual(second.result.tools[0].name, first.result.tools[0].name);
    assert.equal(reads, 1);
    await route({ id: 3, method: "tools/list" });
    assert.equal(reads, 2);
  } finally {
    if (previous === undefined) delete process.env.ABLETON_MCP_TOOLS_LIST_PAGE_SIZE;
    else process.env.ABLETON_MCP_TOOLS_LIST_PAGE_SIZE = previous;
  }
});

test("observe tools/list attaches discovery examples", async () => {
  const route = createRouter({
    discoveryExamples: async () => ({ trackId: "track-0" })
  }, { toolSlices: ["observe"] });
  const listed = await route({ id: 1, method: "tools/list" });
  const clips = listed.result.tools.find((tool) => tool.name === "list_clips");
  assert.deepEqual(clips.inputSchema.properties.trackId.examples, ["track-0"]);
});

test("MCP discovery exposes every contracted producer tool", async () => {
  const listed = await listedTools(createRouter(new ToolService({})));
  const tools = listed;
  assert.deepEqual(tools.map(tool => tool.name).sort(), Object.keys(toolContracts).sort());
  for (const name of ["create_rack_chain", "move_device_to_chain"]) {
    assert.equal(tools.find(tool => tool.name === name).inputSchema.additionalProperties, false);
  }
  const metadata = tools.find(tool => tool.name === "set_browser_item_metadata");
  assert.deepEqual(metadata.inputSchema.required, ["expectedMetadataRevision", "root", "path"]);
  assert.match(metadata.description, /private|native/i);
  const feel = tools.find(tool => tool.name === "analyze_midi_feel");
  assert.deepEqual(feel.inputSchema.required, ["trackId", "clipId", "grid"]);
  assert.equal(feel.annotations.readOnlyHint, true);
  const transfer = tools.find(tool => tool.name === "apply_midi_feel_template");
  assert.deepEqual(transfer.inputSchema.required,
    ["expectedStateVersion", "trackId", "clipId", "template", "timingAmount", "velocityAmount"]);
  assert.equal(transfer.annotations.readOnlyHint, false);
  assert.deepEqual(tools.find(tool => tool.name === "save_midi_feel_template").inputSchema.required,
    ["name", "trackId", "clipId", "grid"]);
  assert.equal(tools.find(tool => tool.name === "load_midi_feel_template").annotations.readOnlyHint, true);
  const saved = tools.find(tool => tool.name === "list_saved_snapshots");
  assert.deepEqual(saved.inputSchema.required, ["kind"]);
  assert.equal(saved.annotations.readOnlyHint, true);
  const tuning = tools.find(tool => tool.name === "apply_monophonic_audio_tuning");
  assert.deepEqual(tuning.inputSchema.required,
    ["expectedStateVersion", "trackId", "clipId", "targetMidiNote"]);
  assert.equal(tuning.annotations.readOnlyHint, false);
});

test("core discovery is bounded and cannot call tools it does not advertise", async () => {
  let calls = 0;
  const route = createRouter({ call: async () => { calls++; return { stateVersion: 1, tracks: [], ok: true }; } }, { toolProfile: "core" });
  const tools = (await listedTools(route));
  assert.equal(tools.length, 63);
  const names = new Set(tools.map((tool) => tool.name));
  assert.ok(names.has("get_live_state"));
  assert.ok(names.has("list_browser_roots"));
  assert.ok(names.has("search_browser_roots"));
  assert.ok(names.has("open_live_set"));
  assert.ok(names.has("save_live_set"));
  assert.ok(!names.has("browse_local_splice_directory"));
  assert.ok(names.has("set_tempo"));
  assert.ok(names.has("route_tracks_to_return_bus"));
  assert.ok(!names.has("apply_midi_diatonic_chord_quality"));
  assert.ok(tools.every((tool) => toolContracts[tool.name]));
  const catalogBytes = Buffer.byteLength(JSON.stringify(tools));
  assert.ok(catalogBytes <= 57000, `core catalog exceeds 57000 bytes: ${catalogBytes}`);
  for (const tool of tools) {
    const bytes = Buffer.byteLength(JSON.stringify(tool));
    assert.ok(bytes <= 2400, `${tool.name} exceeds 2400 bytes: ${bytes}`);
  }
  const hidden = await route({ id: 2, method: "tools/call", params: {
    name: "apply_midi_diatonic_chord_quality", arguments: {}
  } });
  assert.equal(hidden.error.code, -32601);
  assert.equal(calls, 0);
  const visible = await route({ id: 3, method: "tools/call", params: { name: "list_tracks", arguments: {} } });
  assert.equal(visible.result.structuredContent.ok, true);
  assert.equal(calls, 1);
  assert.throws(() => createRouter({}, { toolProfile: "unknown" }), /unknown tool profile/);
});

test("MCP accepts the complete measured audio feel summary as a timing-only transfer template", async () => {
  const route = createRouter({ call: async (_name, args) => plannedResult(args) });
  const template = { format: "cavi-audio-feel-v1", gridBeats: 0.25, bars: 1, barBeats: 4,
    cycleBeats: 4, slotCount: 16, nativeGrooveId: null,
    source: { trackId: "track-1", clipId: "track-1:clip-0", stateVersion: 4, sourcePath: "/audio/source.wav" },
    slots: [{ slot: 1, hitCount: 1, reliableTimingHits: 1, meanOffsetBeats: 0.04, meanStrength: 0.7 }],
    limitation: "Source-audio timing only." };
  const reply = await route({ id: 1, method: "tools/call", params: { name: "apply_midi_feel_template",
    arguments: { trackId: "track-0", clipId: "track-0:clip-0", expectedStateVersion: 4,
      template, timingAmount: 1, velocityAmount: 0 } } });
  assert.equal(reply.error, undefined);
  assert.deepEqual(reply.result.structuredContent.template, template);
});

test("every tool advertises MCP annotations matching its mutation class", async () => {
  const listed = await listedTools(createRouter(new ToolService({})));
  for (const tool of listed) {
    assert.ok(tool.annotations, `missing annotations on ${tool.name}`);
    assert.deepEqual(Object.keys(tool.annotations).sort(),
      ["readOnlyHint", "destructiveHint", "idempotentHint", "openWorldHint"].sort(), tool.name);
    for (const hint of Object.keys(tool.annotations)) {
      assert.equal(typeof tool.annotations[hint], "boolean", `${hint} on ${tool.name}`);
    }
  }
  const byName = new Map(listed.map(tool => [tool.name, tool]));
  for (const name of ["get_live_state", "list_scenes", "plan_drum_pattern", "analyze_audio_file",
    "analyze_midi_feel", "get_track_midi_routing", "capture_track_state_snapshot"]) {
    assert.equal(byName.get(name).annotations.readOnlyHint, true, name);
    assert.equal(byName.get(name).annotations.destructiveHint, false, name);
  }
  for (const name of ["create_track", "create_groove", "create_midi_clip", "insert_midi_notes",
    "create_clip_parameter_envelope", "create_clip_mixer_envelope"]) {
    assert.equal(byName.get(name).annotations.readOnlyHint, false, name);
    assert.equal(byName.get(name).annotations.destructiveHint, false, name);
  }
  for (const name of ["delete_clip", "delete_device", "delete_session_object",
    "crop_audio_clip", "set_looper_state", "set_device_parameters", "set_midi_note_properties", "transform_midi_notes",
    "set_tempo", "launch_clip", "undo", "set_scene_launch_quantization", "set_track_midi_routing"]) {
    assert.equal(byName.get(name).annotations.readOnlyHint, false, name);
    assert.equal(byName.get(name).annotations.destructiveHint, true, name);
  }
  for (const name of ["delete_arrangement_cue_point", "remove_audio_warp_marker"]) {
    assert.equal(byName.get(name).annotations.destructiveHint, true, name);
  }
  for (const name of ["get_live_scale_reference", "list_live_scales", "list_factory_device_profiles", "get_live_state",
    "search_presets", "set_tempo"]) {
    assert.equal(byName.get(name).annotations.openWorldHint, false, name);
  }
  for (const name of ["analyze_audio_file", "export_midi_clip"]) {
    assert.equal(byName.get(name).annotations.openWorldHint, true, name);
  }
});

test("directory profile exposes named native tools", async () => {
  let calls = 0;
  const route = createRouter({ call: async () => { calls++; return plannedResult(); } }, { toolProfile: "directory" });
  const tools = (await listedTools(route));
  const names = new Set(tools.map(tool => tool.name));
  for (const name of ["set_tempo", "set_bulk_track_mixer", "duplicate_midi_clip_variations", "transform_midi_notes"])
    assert.ok(names.has(name), name);
  assert.equal(calls, 0);
  const planned = await route({ id: 3, method: "tools/call", params: {
    name: "set_tempo", arguments: { tempo: 100, expectedStateVersion: 1 }
  } });
  assert.equal(planned.result.structuredContent.dryRun, true);
  assert.equal(calls, 1);
  for (const tool of tools) for (const hint of ["readOnlyHint", "destructiveHint", "idempotentHint", "openWorldHint"])
    assert.equal(typeof tool.annotations[hint], "boolean", `${tool.name}.${hint}`);
});

test("every contracted tool has a service handler", async () => {
  const bridge = { request: async () => { throw new Error("bridge unavailable"); } };
  const service = new ToolService({ bridge, catalog: { search: () => [], get: () => undefined } });
  const unhandled = [];
  for (const name of Object.keys(toolContracts)) {
    try {
      await service.call(name, {});
    } catch (error) {
      if (error.message === `unknown tool ${name}`) unhandled.push(name);
    }
  }
  assert.deepEqual(unhandled, []);
});

test("search_presets advertises only the filters the catalog applies", () => {
  assert.deepEqual(Object.keys(toolContracts.search_presets.inputSchema.properties).sort(),
    ["favorite", "limit", "productSlug", "query", "tags"]);
});
