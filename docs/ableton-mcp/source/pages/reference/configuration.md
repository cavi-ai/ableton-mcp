# Configuration

All configuration is environment variables. Each one is optional.

| Variable | Default | Purpose |
|---|---|---|
| `ABLETON_MCP_BRIDGE_SOCKET` | `/tmp/cavi-ableton-mcp.sock` | The bridge's Unix socket. Read by both the bridge inside Live and the server. |
| `ABLETON_MCP_CATALOG_PATH` | unset | The NKS catalog database for preset search. Unset means preset search returns an empty collection. |
| `ABLETON_MCP_BROWSER_METADATA_PATH` | `~/.cavi/ableton-mcp/browser-metadata.sqlite` | Tags and favorites for Live browser items. |
| `ABLETON_MCP_SPLICE_ROOTS` | Existing macOS `~/Splice/Sounds` and `~/Library/Splice/Plug-in/samples` directories; otherwise `[]` | Override with a JSON array of absolute local folders, or set `[]` to disable detection. `list_local_splice_roots` reports availability. Cache files do not establish license rights; cloud search and sync are not supported. |

| `ABLETON_MCP_CONFIRMATION_DIR` | `~/.cavi/ableton-mcp/confirmations` | Single-use confirmation tokens for CLI `call`. |
| `ABLETON_MCP_SNAPSHOT_DIR` | `~/.cavi/ableton-mcp/snapshots` | Private named track-state snapshots; device-chain and MIDI-feel templates use separate subdirectories. |
| `ABLETON_MCP_FIXTURE` | unset | `1` makes `npm start` serve fixture data without Live. `ableton-mcp serve` ignores it. |
| `ABLETON_MCP_TOOLS` | unset | Comma-separated functional tool names. The session advertises exactly those tools and no resources, and refuses everything else. Unknown or duplicate names fail at startup. Mutually exclusive with `ABLETON_MCP_TOOL_SLICES` and `ABLETON_MCP_TOOL_PROFILE`. See [Sliced agent sessions](../guides/session-slices.md#select-exact-tools). |
| `ABLETON_MCP_TOOL_SLICES` | `observe`, when `ABLETON_MCP_TOOLS` and `ABLETON_MCP_TOOL_PROFILE` are also unset | Comma-separated slice names. The session advertises that union and refuses every other tool and resource. Unknown or duplicate names fail at startup. Mutually exclusive with `ABLETON_MCP_TOOLS` and `ABLETON_MCP_TOOL_PROFILE`. `ableton-mcp slices --json` lists the slices. See [Sliced agent sessions](../guides/session-slices.md). |
| `ABLETON_MCP_TOOL_PROFILE` | unset | Legacy alias. `core` advertises 63 common tools; `directory` advertises individual native tools; `all` advertises the full catalog. Reconnect the MCP host after changing any selector so it starts a new session with the new catalog. CLI `call` is unaffected. |
| `ABLETON_MCP_LIVE_APP_PATH` | Detected from the running bridge | Absolute Ableton Live `.app` bundle path. Required for `open_live_set` with `mode: "launch"` while Live is closed; optional for open/save when detection from a running bridge succeeds. |
| `ABLETON_MCP_BRIDGE_MAX_CLIENTS` | `8` | Concurrent Unix-socket clients accepted by the bridge. Extra connections are closed. |
| `ABLETON_MCP_BRIDGE_MAX_FRAME_BYTES` | `4194304` | Maximum NDJSON frame or remainder size on the bridge socket. Larger frames are rejected. Read by the bridge and the server. |
| `ABLETON_MCP_BRIDGE_DRAIN_BUDGET` | `8` | Maximum queued bridge requests handled on one Live display tick. |
| `ABLETON_MCP_TOOLS_LIST_PAGE_SIZE` | `63` | Maximum tools returned by one `tools/list` page. Further pages use `cursor` / `nextCursor`. |
| `ABLETON_MCP_CONFIRMATION_MISMATCH` | `keep` | `keep` leaves a confirmation token usable after a plan-hash mismatch until expiry. `burn` consumes the token. |

`open_live_set` passes the bridge limits when it launches Live. If you start Live separately, set the bridge limits in its environment too.

Local Splice search is separate from Live's browser. To load a local cache file through Live, add its containing folder to Live's **Places → Add Folder**, then search that exact `user_folders` subtree with `search_browser_items` and pass the returned path to `load_browser_item`. A WAV loaded onto an audio track can create a Session clip without adding a device; inspect `clipEffect` and the clip state, not only `deviceChainEffect`. Live's built-in Splice browser root may still be unavailable when its account integration is not active.

Live reads `ABLETON_MCP_BRIDGE_SOCKET` from its own launch environment. `open_live_set` with `mode: "launch"` passes the configured socket to the new process through macOS Launch Services. Apps started from the Dock or Finder don't inherit your shell's variables. For a custom socket, use launch mode or start Live's executable from the same shell, for example `"/Applications/Ableton Live 12 Suite.app/Contents/MacOS/Live"`.

## Files

| Path | Purpose |
|---|---|
| `config/plugins/*.json` | Per-product preset discovery for the NKS catalog. See [Preset catalog](../guides/preset-catalog.md). |
| `config/artwork/*.json` | Inputs for the NKS artwork pipeline. See [NKS artwork](../guides/artwork.md). |
| `reports/nks/` | Default manifest and catalog output. Ignored by git. |
