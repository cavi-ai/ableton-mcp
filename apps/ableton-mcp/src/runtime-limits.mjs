function positiveEnvInt(environment, name, fallback) {
  const raw = environment[name];
  if (raw === undefined || raw === "") return fallback;
  const value = Number(raw);
  if (!Number.isSafeInteger(value) || value < 1) throw new Error(`${name} must be a positive integer`);
  return value;
}

export const DEFAULT_MAX_FRAME_BYTES = 4 * 1024 * 1024;
export const DEFAULT_TOOLS_LIST_PAGE_SIZE = 63;
export const DEFAULT_CONFIRMATION_MISMATCH = "keep";

export function maxFrameBytes(environment = process.env) {
  return positiveEnvInt(environment, "ABLETON_MCP_BRIDGE_MAX_FRAME_BYTES", DEFAULT_MAX_FRAME_BYTES);
}

export function bridgeLaunchLimits(environment, frameBytes) {
  const limits = { ABLETON_MCP_BRIDGE_MAX_FRAME_BYTES: String(frameBytes) };
  for (const name of ["ABLETON_MCP_BRIDGE_MAX_CLIENTS", "ABLETON_MCP_BRIDGE_DRAIN_BUDGET"]) {
    const value = positiveEnvInt(environment, name);
    if (value !== undefined) limits[name] = String(value);
  }
  return limits;
}

export function toolsListPageSize(environment = process.env) {
  return positiveEnvInt(environment, "ABLETON_MCP_TOOLS_LIST_PAGE_SIZE", DEFAULT_TOOLS_LIST_PAGE_SIZE);
}

export function confirmationMismatchPolicy(environment = process.env) {
  const raw = environment.ABLETON_MCP_CONFIRMATION_MISMATCH;
  if (raw === undefined || raw === "") return DEFAULT_CONFIRMATION_MISMATCH;
  if (raw !== "burn" && raw !== "keep")
    throw new Error("ABLETON_MCP_CONFIRMATION_MISMATCH must be burn or keep");
  return raw;
}
