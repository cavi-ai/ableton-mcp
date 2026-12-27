# Version and support

These docs describe Ableton MCP {{PRODUCT_VERSION}}, release {{RELEASE_TAG}}, built from commit `{{RELEASE_COMMIT}}`.

The server and the bridge ship together and share a version. `doctor` refuses a bridge that reports a different version, so reinstall the bridge after every upgrade.

The supported environment is macOS with Ableton Live 12 and Node.js 26 or newer. `get_automation_capabilities` and `get_live_state.nativeApiSupport` report the features exposed by your Live installation.

To upgrade to this release, run `npm install -g @cavi-ai/ableton-mcp@{{PRODUCT_VERSION}}` and `ableton-mcp install`. Restart Live, verify the bridge with `ableton-mcp doctor --json`, and reconnect the MCP client. If you upgraded from 0.4.x, choose a tool slice for each session that needs to edit the Set. [Sliced agent sessions](../guides/session-slices.md)

When you report a problem, include:

- the Ableton MCP version,
- the Live version and edition,
- the macOS version,
- the Node.js version,
- `doctor --json` output, and
- the failing tool call with its error.

Don't include Live Sets, samples, presets, or anything else you don't have the right to share.
