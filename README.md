# Ableton MCP

**Make it. Make it yours.**

![Make it. Make it yours. A rabbit producer and octopus co-producer debate a very large cowbell.](https://cavi-ai.xyz/docs-assets/ableton-mcp/ed13293bf1111f20aa6ec9429d49aba98a1c84c5/assets/ableton-mcp-hero.png)

[![npm version](https://img.shields.io/npm/v/@cavi-ai/ableton-mcp)](https://www.npmjs.com/package/@cavi-ai/ableton-mcp) [![npm weekly downloads](https://img.shields.io/npm/dw/@cavi-ai/ableton-mcp?label=npm%20downloads%2Fweek)](https://www.npmjs.com/package/@cavi-ai/ableton-mcp) [![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

Work with an AI assistant on the music in your Ableton Live Set. Start from a brief or bring a track you’re already making. Develop the parts, change the sound, reshape the arrangement and keep refining it together.

Notes, clips, instruments and mix controls stay editable in Live.

- **Write something new.** Build related chord, bass, melody and drum MIDI parts.
- **Work with what’s there.** Inspect existing clips, add supporting parts and refine the music.
- **Take it further.** Compare sounds, shape sections and adjust the mix in the same Set.

## Try it with your next idea

> Build a four-bar chord and bass idea at this Set’s current tempo and key. Put the parts on separate MIDI tracks, keep my existing clips, and play the new idea for me.

> Keep the chords. Make the bass less busy, try a different sound and help me build an eight-bar B section. Keep the original version.

## Install

Use macOS, Ableton Live 12, and Node.js 26 or newer. Audio analysis also requires `ffmpeg` and `ffprobe`.

```bash
npm install -g @cavi-ai/ableton-mcp
ableton-mcp install
```

In Live's preferences, select **CaviMcpBridge** as a Control Surface. Then check the connection:

```bash
ableton-mcp doctor --json
```

Continue when the JSON reports `"ok": true`. If it reports `"ok": false`, check
`bridge.reason` and follow [troubleshooting](docs/ableton-mcp/source/pages/guides/troubleshooting.md).

To update, run the same `npm install -g` command, then `ableton-mcp install`. Restart Live, run `ableton-mcp doctor --json`, and reconnect your MCP client so it discovers the new tools.

To run from a source checkout instead, clone the repository, run `npm ci`, and use `npm run cli --` in place of `ableton-mcp`.

## Understand the open Set

Once `doctor` reports `"ok": true`, read the current Set.

```bash
ableton-mcp call get_live_state --args '{}' --json
```

Example fields from a Set stopped at 120 BPM:

```json
{
  "stateVersion": 1,
  "tempo": 120,
  "isPlaying": false,
  "isDirty": null
}
```

The full response includes `bridgeVersion`, the version of the Remote Script
running in Live. If `isDirty` is `null`, treat the Set's save state as unknown.

For track context and the displayed clip's owner, run this read-only call.

```bash
ableton-mcp call get_session_orientation --args '{}' --json
```

Inspect more tracks or clips if the key is unclear. See
[Set orientation](docs/ableton-mcp/source/pages/guides/session-orientation.md)
for guidance, or [create a playable musical sketch](docs/ableton-mcp/source/pages/guides/musical-sketch.md)
in a Set you can edit.

## Connect your assistant

Register the stdio server with your MCP client:

```json
{
  "mcpServers": {
    "ableton": {
      "command": "ableton-mcp",
      "args": ["serve"]
    }
  }
}
```

If your client does not inherit your shell's `PATH`, use the absolute path printed by `which ableton-mcp`. Open a Set in Live, then ask your assistant to inspect it and help with your next idea.

With no selector set, `serve` advertises the read-only `observe` slice. To create and audition a MIDI sketch, add `"env": { "ABLETON_MCP_TOOL_SLICES": "observe,session,voicing,transport" }` to the server entry and reconnect your MCP client. Set `ABLETON_MCP_TOOLS` for exact tool names or `ABLETON_MCP_TOOL_PROFILE=all` for the full catalog. Set one selector per session. [Sliced agent sessions](docs/ableton-mcp/source/pages/guides/session-slices.md)

## Keep making music together

Explore a [musical sketch](docs/ableton-mcp/source/pages/guides/musical-sketch.md), [supporting parts](docs/ableton-mcp/source/pages/guides/supporting-parts.md), [instrument refinement](docs/ableton-mcp/source/pages/guides/instrument-refinement.md) and [Session-to-Arrangement workflow](docs/ableton-mcp/source/pages/guides/session-arrangement.md). For sound and project handoff, see [native saving and recall](docs/ableton-mcp/source/pages/guides/native-saving-and-recall.md) and [project handoff](docs/ableton-mcp/source/pages/guides/project-handoff.md).

## Documentation and help

- [Overview](docs/ableton-mcp/source/pages/introduction/overview.md), [installation](docs/ableton-mcp/source/pages/introduction/installation.md), [quickstart](docs/ableton-mcp/source/pages/introduction/quickstart.md) and [sliced agent sessions](docs/ableton-mcp/source/pages/guides/session-slices.md)
- [NKS preset catalog](docs/ableton-mcp/source/pages/guides/preset-catalog.md) and [artwork](docs/ableton-mcp/source/pages/guides/artwork.md)
- [Tools](docs/ableton-mcp/source/pages/reference/tools.md), [CLI](docs/ableton-mcp/source/pages/reference/cli.md) and [configuration](docs/ableton-mcp/source/pages/reference/configuration.md)
- [Guarded mutations](docs/ableton-mcp/source/pages/guides/guarded-mutations.md), [security model](docs/ableton-mcp/source/pages/security/model.md) and [security reporting](SECURITY.md)
- [Troubleshooting](docs/ableton-mcp/source/pages/guides/troubleshooting.md), [contributing](CONTRIBUTING.md), [changelog](CHANGELOG.md) and [npm releases](https://www.npmjs.com/package/@cavi-ai/ableton-mcp?activeTab=versions)

## License

MIT. See [LICENSE](LICENSE).
