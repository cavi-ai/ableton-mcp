import { createConnection } from "node:net";
import { randomUUID } from "node:crypto";
import { performance } from 'node:perf_hooks';
import { decodeBridgeLines, encodeBridgeMessage } from "./bridge-protocol.mjs";
import { requestSignal } from "./request-context.mjs";

function failure(code, message, outcome, requestIds = []) {
  return Object.assign(new Error(`${message}${outcome === "unknown" ? "; re-read Live state before retrying" : ""}`),
    { code, outcome, requestIds });
}

export function bridgeFailureDetails(error) {
  if (!error?.outcome) return undefined;
  return { code: error.code, message: error.message, outcome: error.outcome,
    requestIds: error.requestIds ?? [], ...(error.bridgeProgress ? { bridgeProgress: error.bridgeProgress } : {}) };
}

export class UnixBridgeClient {
  constructor(socketPath, { timeoutMs = 5000, maxBytes } = {}) {
    this.socketPath = socketPath;
    this.timeoutMs = timeoutMs;
    this.maxBytes = maxBytes;
    this.connection = null;
  }

  close() {
    if (this.connection) this.#drop(this.connection, "BRIDGE_TRANSPORT", "bridge connection closed before all replies");
  }

  request(method, params = {}, options = {}) {
    return this.requestMany([{ method, params }], options).then(results => results[0]);
  }

  async requestMany(requests, { signal = requestSignal() } = {}) {
    if (!Array.isArray(requests) || !requests.length) throw new Error("bridge batch must not be empty");
    if (signal?.aborted) throw failure("BRIDGE_CANCELLED", "bridge request cancelled before transmission", "not_executed");
    const startedAt = performance.now();
    const timeoutMs = requests.some(request => request.method === "set_group_system_snapshot")
      ? Math.max(this.timeoutMs, 60000) : this.timeoutMs;
    const deadlineUnixMs = Date.now() + timeoutMs;
    const messages = requests.map(({ method, params = {} }) => ({ id: randomUUID(), method, params, deadlineUnixMs }));
    const requestIds = messages.map(message => message.id);
    const frame = Buffer.concat(messages.map(encodeBridgeMessage));
    const remainingMs = () => timeoutMs - (performance.now() - startedAt);
    const connection = this.connection ??= this.#connect();
    return new Promise((resolve, reject) => {
      const pending = new Map(messages.map((message, index) => [message.id, index]));
      const results = new Array(messages.length);
      let transmitted = false;
      let repliesReceived = 0;
      const finish = (callback, value) => {
        if (!connection.calls.delete(call)) return;
        clearTimeout(timer);
        signal?.removeEventListener("abort", abort);
        for (const id of pending.keys()) connection.waiters.delete(id);
        if (!connection.calls.size && this.connection === connection) {
          this.connection = null;
          const { socket } = connection;
          if (callback === resolve) {
            // Let the peer release its client slot before returning the last successful reply.
            const closeTimer = setTimeout(() => socket.destroy(), Math.max(1, remainingMs()));
            socket.once("close", () => {
              clearTimeout(closeTimer);
              resolve(value);
            });
            socket.end();
            return;
          }
          socket.destroySoon();
        }
        callback(value);
      };
      const fail = (code, message, outcome = transmitted ? "unknown" : "not_executed") => {
        const error = failure(code, message, outcome, requestIds);
        error.bridgeProgress = {
          phase: transmitted ? "response" : connection.phase === "connect" ? "connect" : "handshake",
          socketConnected: connection.phase !== "connect",
          protocolValidated: connection.phase === "response",
          requestTransmitted: transmitted,
          requestCount: requests.length,
          repliesReceived,
          elapsedMs: performance.now() - startedAt
        };
        finish(reject, error);
      };
      const cancel = (code, message) => {
        if (transmitted) {
          connection.socket.write(encodeBridgeMessage({ cancelRequestIds: [...pending.keys()] }));
        }
        fail(code, message);
      };
      const abort = () => cancel("BRIDGE_CANCELLED",
        transmitted ? "bridge request cancelled" : "bridge request cancelled before transmission");
      const expire = () => cancel("BRIDGE_TIMEOUT",
        `bridge request timed out: ${messages.map(message => message.method).join(", ")}`);
      const onReply = (reply) => {
        const index = pending.get(reply.id);
        pending.delete(reply.id);
        connection.waiters.delete(reply.id);
        repliesReceived++;
        if (reply.error) {
          fail(reply.error.code ?? "BRIDGE_REQUEST_FAILED", reply.error.message,
            messages.length === 1 && reply.error.outcome === "not_executed" ? "not_executed" : "unknown");
          return;
        }
        results[index] = reply.result;
        if (!pending.size) finish(resolve, results);
      };
      const call = {
        fail,
        send: () => {
          if (remainingMs() <= 0) return expire();
          for (const id of requestIds) connection.waiters.set(id, onReply);
          transmitted = true;
          connection.socket.write(frame);
        }
      };
      const timer = setTimeout(expire, remainingMs());
      connection.calls.add(call);
      signal?.addEventListener("abort", abort, { once: true });
      if (signal?.aborted) abort();
      else if (connection.phase === "response") call.send();
    });
  }

  #connect() {
    const socket = createConnection(this.socketPath);
    const connection = { socket, buffer: Buffer.alloc(0), phase: "connect", handshakeId: randomUUID(),
      calls: new Set(), waiters: new Map() };
    socket.once("connect", () => {
      if (this.connection !== connection) return;
      connection.phase = "handshake";
      socket.write(encodeBridgeMessage({ id: connection.handshakeId, method: "get_bridge_protocol", params: {} }));
    });
    socket.on("data", chunk => this.#onData(connection, chunk));
    socket.on("error", error => this.#drop(connection, "BRIDGE_TRANSPORT", error.message));
    socket.on("close", () => this.#drop(connection, "BRIDGE_TRANSPORT", "bridge connection closed before all replies"));
    return connection;
  }

  #onData(connection, chunk) {
    if (this.connection !== connection) return;
    try {
      const decoded = decodeBridgeLines(Buffer.concat([connection.buffer, chunk]), { maxBytes: this.maxBytes });
      connection.buffer = decoded.remainder;
      for (const message of decoded.messages) {
        if (connection.phase === "handshake" && message.id === connection.handshakeId) {
          if (message.error || message.result?.version !== 2 || !message.result?.requestDeadlines ||
              !message.result?.requestCancellation) {
            this.#drop(connection, "BRIDGE_UPGRADE_REQUIRED",
              "reinstall the packaged bridge and reload CaviMcpBridge in Live to enable request cancellation");
            return;
          }
          connection.phase = "response";
          for (const call of connection.calls) call.send();
        } else {
          connection.waiters.get(message.id)?.(message);
        }
      }
    } catch (error) {
      this.#drop(connection, "BRIDGE_PROTOCOL", error.message);
    }
  }

  #drop(connection, code, message) {
    if (this.connection !== connection) return;
    this.connection = null;
    connection.socket.destroy();
    for (const call of connection.calls) call.fail(code, message);
  }
}
