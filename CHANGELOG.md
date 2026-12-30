# Changelog

## Unreleased

### Reliability

- `save_live_set` keeps waiting while Live replaces the Set file during its save, instead of failing with "Live Set file is not available". A file still missing at the save deadline fails the save.

## 0.5.0

### Upgrade and session changes

- Requires Node.js 26 or newer. MCP stdio uses `@cavi-ai/mcp-core`, pinned to a GitHub commit in the published package. Request IDs must be strings or integers.
- Removed production coordinator tools, the `producer` profile, workflow prompts, the `prompts` and `prompt` CLI commands, and `ABLETON_MCP_PRODUCER_CONFIG`.
- `serve` defaults to the read-only `observe` slice. Select editing tools with `ABLETON_MCP_TOOL_SLICES`, `ABLETON_MCP_TOOLS`, or a tool profile. `ableton-mcp slices` lists the slices.
- Update the npm package, reinstall CaviMcpBridge, restart Live, run `ableton-mcp doctor --json`, and reconnect your MCP client.

### Live workflows

- Save As, audio export, and the native MIDI picker work with a Live window on the current desktop without raising Live. `raise_live` explicitly brings Live forward and switches to its desktop. Save As can use Go to Folder for a folder outside the visible columns when Live is frontmost.
- `get_live_dialog_state` reports blocking dialogs. `cancel_live_export_dialog` cancels a leftover export or save dialog, and `answer_live_recovery_prompt` handles Live's startup recovery prompt before the bridge loads.
- Verified audio export moves the resulting file to the requested path and reports blocking dialogs or safe retry information. Ordinary saves outside a Project folder report when Save As is required. Outside-Project and older-version save prompts are cancelled in the background.
- `import_midi_file` imports notes into an empty Session slot through the bridge. Use `route: "nativeDialog"` for Live's MIDI picker. The bridge route checks for non-note events, multiple note tracks or channels, overlapping notes, and SMPTE time before making changes.

### Reliability

- The Unix bridge limits client connections and frame sizes and bounds the work per Live update. Overlapping requests share a connection, which releases its slot once the requests finish. Unloading the Remote Script disconnects accepted clients.
- `tools/list` paginates and adds examples from reads permitted in the selected session. Invalid tool arguments return an MCP tool error with the offending parameter, and `open_live_set` advertises an object input schema.
- `doctor` compares the loaded Remote Script to the packaged files, including custom and symlinked installs.
- Omnisphere catalog inventory decodes XML entities once, preserving escaped names.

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
