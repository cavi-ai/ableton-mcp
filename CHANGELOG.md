# Changelog

## Unreleased

- `serve` keeps one Unix bridge connection open until the process closes, observe and exact-tool `tools/list` attach discovery examples, `open_live_set` advertises a portable object schema, and `doctor` fails when the loaded Remote Script copy differs from the packaged files.
- Invalid `tools/call` arguments return `isError` text that names the parameter.
- `import_midi_file` writes a local file's notes into an empty Session slot through the bridge by default, with no Live window; `route: "nativeDialog"` keeps Live's picker. Files with non-note events, several note tracks or channels, overlapping notes or SMPTE time are refused before any write.
- The native MIDI import picker is cancelled after any failure before Open, including a lost picker reply or a file outside the visible columns, and `pickerCancelled` reports the result.
- `save_live_set` refuses a Set outside a Project folder at planning and cancels Live's outside-Project and older-version save prompts in the background, reporting `savePrompt` and `saveAsRequired`; `get_live_dialog_state` and `cancel_live_export_dialog` identify and cancel those prompts.
- Save As, audio export and the native MIDI picker never bring Live forward or switch desktops: with no Live window on the visible desktop they open nothing and report why. Save As reaches a sibling folder shown in an earlier column.
- Add `raise_live`, which brings the running Live app to the front and switches to its desktop Space. Save As types a folder that no visible column reaches into Go to Folder while Live is frontmost, and otherwise refuses without sending a key.
- Serve MCP stdio through `@cavi-ai/mcp-core`, installed from its Forgejo repository's `main`; requires Node.js 26 or newer. Request IDs must be strings or integers.
- Breaking: remove the production coordinator tools, the `producer` tool profile, workflow prompts, the `prompts` and `prompt` CLI commands and `ABLETON_MCP_PRODUCER_CONFIG`; every profile and slice serves functional tools only and `prompts/list` is empty.
- `serve` advertises the `observe` slice unless `ABLETON_MCP_TOOLS` (exact functional tools), `ABLETON_MCP_TOOL_SLICES` or `ABLETON_MCP_TOOL_PROFILE` selects a session. `ableton-mcp slices` lists the catalog.
- Add `get_live_dialog_state` and `cancel_live_export_dialog`, which report Live's blocking native dialogs and cancel a leftover Export Audio/Video dialog or its Save panel when that window is already on screen; audio export opens Export Audio/Video from the File menu and presses Export and Save through accessibility without raising Live, closes its own Save panel and Export dialog when Save is disabled, saves into the folder the Save panel shows and moves the verified file to the requested path, reports the route in `exportPress` and `retrySafe`, and returns `blockingDialogs` when blocked.
- Save As opens, binds, and commits its panel without raising Live, and closes a panel it opened but could not bind or complete.
- Native commands leave Live where it is. A window that is not already on screen is not raised, and a control without an accessibility action sends no key.
- Add `answer_live_recovery_prompt`, which answers Live's startup crash-recovery prompt without the bridge, and return a valid receipt from an executed `open_live_set` launch.
- Publish `@cavi-ai/ableton-mcp` to npm from each GitHub release with trusted publishing and provenance.

## 0.4.0

- Preserve per-operation production attempts and receipts across interruptions, add explicit recovery proposals, and expose runtime fingerprints with guarded CLI server restart.
- Add opt-in Claude, Codex, OpenClaw, Hermes, OpenCode and AGY production specialists through `@cavi-ai/api-client`, with environment-based credentials, bounded output and existing proposal and confirmation guards.
- Distinguish read-only inspections, executable change proposals, incomplete tasks and freshly verified no-change outcomes. Empty functional responses no longer advance change tasks to acceptance.
- Validate guarded plans, execution receipts, producer results and important Live reads through MCP and CLI, preserving unknown outcomes for malformed write receipts.
- Retrieve bounded specialist schemas from task metadata while retaining exact-name discovery, role restrictions and the full tool catalog.
- Expose production boundaries and handoffs for unsupported automation, envelope recovery, hidden plug-in state, partial tasks and listening acceptance.
- Add opt-in live workflow acceptance for mixer, MIDI, device and durable reconnect/resume tasks against an explicit scratch Set.

## 0.3.1

- Added a shared execution-outcome contract for guarded Live mutations and production sessions, preserving native receipts and keeping partial, failed or pending work out of applied status.
- Require verified Session overdub scope and recording-switch receipts, and preserve successful meter edits when an optional loop object is empty.
- Reject malformed and conflicting producer scopes before Live observation or specialist calls, including saved tasks.
- Corrected tool effect annotations and added a directory profile exposing individual native tools without producer coordinators.

## 0.3.0

- Added production workflow discovery, bounded creative and functional specialists, and durable sessions with caller-defined completion checks.
- Expanded Session and Arrangement composition, MIDI editing, clip comparison, recording, capture, and audio export workflows.
- Added native instrument comparisons, browser previews, rack performance controls, and audio capture and analysis.
- Strengthened native identity, recording, automation, routing, and readback checks for track, Group, Return, and Main operations.
- Added Group and solo signal context, shared-bus production sessions, and detection of musical-context changes before continuing saved proposals.
- Preserved completed production evidence across playback-only version changes while requiring fresh outcome checks before acceptance.

Upgrade the server and CaviMcpBridge together, reinstall the Remote Script, restart Live, and run `ableton-mcp doctor` to confirm matching versions.

## 0.2.1

- Corrected MCP ping handling and read-only output schemas and validation.
- Improved discovery of valid scale, browser, device, populated clip, and local audio-source targets without creating session content.
- Reduced core catalog context overhead and tightened the MCP Eval discovery and token budgets.
- Batched coherent song-grid reads and independent plug-in parameter and browser reads while retaining state-version and identity checks.
- Removed the recurring bridge scheduling delay by draining on each main-thread display callback inside Live's component guard.
- Updated MCP Eval to 0.4.0.

## 0.2.0

- Expanded producer workflows, including guarded group-system snapshot recall.
- Added bridge script origin to Live state and CLI diagnostics to identify the loaded Remote Script copy.
- Kept Live Set mutations behind state-version and confirmation-token guards.

## 0.1.0 — 2026-09-23

- MCP server, CLI, and Ableton Live Remote Script bridge
- Guarded mutations: dry-run plans, state versions, single-use confirmation tokens
- Read-only MCP resources and producer workflow prompts
- Optional NKS preset catalog: `npm run catalog:inventory` builds it from `config/plugins`; `search_presets` searches every product unless `productSlug` is given
- Presets no longer found on disk are flagged `missing` and hidden from search; tags and favorites are kept
- Optional NKS artwork pipeline
- Environment variables use the `ABLETON_MCP_` prefix
- Versioned documentation under `docs/ableton-mcp/source`, published on release
- Requires Node.js 22.13 or newer
