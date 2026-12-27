import { buildSongGridReference } from "./song-grid-reference.mjs";

export async function songGridReference(bridge) {
  const methods = ["get_live_state", "get_song_musical_context", "get_song_musical_context", "get_live_state"];
  const observations = [];
  if (typeof bridge.requestMany === "function") {
    observations.push(...await bridge.requestMany(methods.map(method => ({ method, params: {} }))));
  } else {
    for (const method of methods) observations.push(await bridge.request(method, {}));
  }
  const [live, context, afterContext, afterLive] = observations;
  if (live.stateVersion !== context.stateVersion || JSON.stringify(context) !== JSON.stringify(afterContext) ||
    live.stateVersion !== afterLive.stateVersion || live.setFingerprint !== afterLive.setFingerprint ||
    live.tempo !== afterLive.tempo) throw new Error("song grid context changed; retry");
  return { stateVersion: live.stateVersion, setFingerprint: live.setFingerprint,
    ...buildSongGridReference(context.timeSignature, live.tempo) };
}
