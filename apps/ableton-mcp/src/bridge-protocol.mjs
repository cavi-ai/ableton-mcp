import { maxFrameBytes } from "./runtime-limits.mjs";

export function encodeBridgeMessage(value) {
  return Buffer.from(`${JSON.stringify(value)}\n`, "utf8");
}

export function decodeBridgeLines(buffer, { maxBytes = maxFrameBytes() } = {}) {
  const messages = [];
  let offset = 0;
  while (true) {
    const newline = buffer.indexOf(10, offset);
    if (newline === -1) break;
    if (newline - offset > maxBytes) throw new Error("bridge frame exceeds ABLETON_MCP_BRIDGE_MAX_FRAME_BYTES");
    const line = buffer.subarray(offset, newline).toString("utf8").trim();
    if (line) messages.push(JSON.parse(line));
    offset = newline + 1;
  }
  const remainder = buffer.subarray(offset);
  if (remainder.length > maxBytes) throw new Error("bridge frame exceeds ABLETON_MCP_BRIDGE_MAX_FRAME_BYTES");
  return { messages, remainder };
}

export function assertExpectedState(request, observed) {
  const checks = [
    ["stateVersion", request.expectedStateVersion, observed.stateVersion],
    ["trackId", request.trackId, observed.trackId],
    ["deviceId", request.deviceId, observed.deviceId]
  ];
  for (const [field, expected, actual] of checks) {
    if (expected !== undefined && expected !== actual) {
      throw new Error(`${field} mismatch: expected ${expected}, observed ${actual}`);
    }
  }
}
