# Troubleshooting

Start with:

```bash
npm run cli -- doctor --json
```

`bridge.reason` names the failure.

## Distinguish connection from a Live response

`doctor` makes one read-only `get_live_state` probe with the normal five-second bridge deadline. It does not retry, move focus, stop playback or restart Live. `ok` still requires a Live response with the expected version and advertised capabilities, and the loaded Remote Script copy must match the packaged files.

| Field | Meaning |
| --- | --- |
| `bridge.connected` | Whether this probe established a socket connection; `null` when connection evidence is unavailable. A connection alone does not establish a responsive Live main thread. |
| `bridge.protocol` | `compatible`, `incompatible` or `unconfirmed`, based on the protocol response. |
| `bridge.liveStateAvailable` | Whether this probe received Live state. |
| `bridge.probeElapsedMs` | Elapsed time for the probe, not a measurement of Live computation or queue time. |
| `bridge.failure` | Structured bridge error, including its execution outcome and available connection progress. |

If Live state is unavailable, `capabilities` and `missingCapabilities` remain `null`. This does not establish that every capability is missing. A compatible protocol with an unavailable Live response can indicate a delayed main-thread callback; it does not identify the cause or authorize restarting Live.

Bridge errors from MCP calls also include `bridgeProgress`: the last reached `phase` (`connect`, `handshake` or `response`), observed socket connection and protocol validation, request transmission, target request count, received replies and elapsed milliseconds. Reply counts exclude the protocol handshake and unrelated or duplicate IDs. These are client observations, not evidence that Live executed an operation or completed a mutation. See [request cancellation](request-cancellation.md) before retrying an uncertain call.

`requestTransmitted` records the client's attempt to write the framed requests, not a delivery acknowledgment. A successful socket or protocol step does not establish that Live's main thread processed the request.

## `connect ENOENT /tmp/cavi-ableton-mcp.sock`

Nothing is listening on the socket. Check that:

- Live is running.
- **CaviMcpBridge** is selected as a Control Surface in Live's preferences.
- The server and Live agree on `ABLETON_MCP_BRIDGE_SOCKET`. Live reads it from its own launch environment, not your shell's.

Selecting the Control Surface again restarts the bridge and recreates the socket.

## `connect ECONNREFUSED`

The socket file exists, but the connection was refused. This can follow a Live crash or concurrent connections filling the bridge's small connection backlog. Retry reads sequentially. If the error persists, select the Control Surface again, or restart Live.

## Read-only calls reject a target ID

Use IDs returned by the matching list tool. `tools/list` supplies examples from the configured preset catalog and current Live Set when those reads succeed. Device and clip examples include the matching track; empty clip slots are excluded. Examples are advisory, so refresh discovery after changing the Set. When Live, a populated clip, or a local audio source is unavailable, discovery omits those examples and calls still report the actual target error.

Discovery inspects at most eight track owners, prioritizing the first MIDI and audio tracks. It searches populated Session clips, then Arrangement clips for a missing clip type. Native reads share framed connections, and discovery stops starting new reads after five seconds. Clips beyond that bounded search still work with IDs obtained directly from their list tools.

The standard eval needs a populated MIDI clip, a populated audio clip with an existing absolute local source file, and `ffmpeg`/`ffprobe` for all clip/audio probes to succeed. Provision those assets in a test Set or explicitly approved temporary tracks before evaluating. An empty Set cannot satisfy these probes, and missing targets remain errors.

## `outdated bridge: expected {{PRODUCT_VERSION}}` or missing capabilities

Live loaded an older copy of the script. On macOS, a copy inside the application bundle takes precedence over the User Library copy. See [Installation](../introduction/installation.md#an-older-copy-inside-the-application-bundle).

## `bridge request timed out`

The bridge answers from Live's main thread. A modal dialog, or Live being busy loading, delays the answer. Close the dialog and retry.

## `state version mismatch`

The Set changed between the plan and the execution. Read the state again, plan again, and execute the new plan.

## `confirmation token expired` or `unknown confirmation token`

Tokens last 60 seconds and work only once. Plan again. From the CLI, tokens persist between invocations in `ABLETON_MCP_CONFIRMATION_DIR`, so plan and execute with the same user.

## `spawn ffprobe ENOENT` or `spawn ffmpeg ENOENT`

The audio analysis tools need `ffmpeg` and `ffprobe` on `PATH`. MCP clients often launch servers with a minimal `PATH`. If yours does, set `PATH` in the server entry.

## Preset search returns nothing

`ABLETON_MCP_CATALOG_PATH` is unset, or the catalog is empty. `doctor` reports `catalog.configured`. Build the catalog with `npm run catalog:inventory`; see [Preset catalog](preset-catalog.md).

## `ExperimentalWarning: SQLite is an experimental feature`

Node.js 22 prints this on stderr when the SQLite module loads. It doesn't affect the MCP protocol, which uses stdout. Node.js 24 doesn't print it.
