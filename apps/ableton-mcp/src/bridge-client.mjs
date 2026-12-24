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
    this.socket = null;
    this.buffer = Buffer.alloc(0);
    this.ready = null;
    this.handshakeId = null;
    this.waiters = new Map();
  }

  close() {
    this.#drop(failure("BRIDGE_TRANSPORT", "bridge connection closed before all replies",
      this.waiters.size ? "unknown" : "not_executed"));
  }

  request(method, params = {}, options = {}) {
    return this.requestMany([{ method, params }], options).then(results => results[0]);
  }

  async requestMany(requests, { signal = requestSignal() } = {}) {
    if (!Array.isArray(requests) || !requests.length) throw new Error("bridge batch must not be empty");
    if (signal?.aborted) throw failure("BRIDGE_CANCELLED", "bridge request cancelled before transmission", "not_executed");
    const startedAt = performance.now();
    const progress = { phase: "connect", socketConnected: false, protocolValidated: false,
      requestTransmitted: false, requestCount: requests.length, repliesReceived: 0 };
    const timeoutMs = requests.some(request => request.method === "set_group_system_snapshot")
      ? Math.max(this.timeoutMs, 60000) : this.timeoutMs;
    const deadlineUnixMs = Date.now() + timeoutMs;
    const messages = requests.map(({ method, params = {} }) => ({ id: randomUUID(), method, params, deadlineUnixMs }));
    const requestIds = messages.map(message => message.id);
    const attach = (error) => {
      error.bridgeProgress = { ...progress, elapsedMs: performance.now() - startedAt };
      return error;
    };
    try {
      await this.#ensureReady(progress, timeoutMs, signal);
      if (Date.now() >= deadlineUnixMs || signal?.aborted)
        throw failure("BRIDGE_CANCELLED", "bridge request cancelled before transmission", "not_executed", requestIds);
      progress.protocolValidated = true;
      progress.phase = "response";
      progress.requestTransmitted = true;
      return await this.#exchange(messages, progress, timeoutMs, signal, requestIds);
    } catch (error) {
      throw error?.bridgeProgress ? error : attach(error);
    }
  }

  #ensureReady(progress, timeoutMs, signal) {
    if (this.socket && !this.socket.destroyed && this.ready === true) {
      progress.socketConnected = true;
      progress.protocolValidated = true;
      progress.phase = "handshake";
      return Promise.resolve();
    }
    if (this.ready && this.ready !== true) return this.ready.then(() => {
      progress.socketConnected = true;
      progress.protocolValidated = true;
      progress.phase = "handshake";
    });
    this.ready = this.#connect(progress, timeoutMs, signal).then(() => { this.ready = true; }, (error) => {
      this.ready = null;
      throw error;
    });
    return this.ready;
  }

  #connect(progress, timeoutMs, signal) {
    return new Promise((resolve, reject) => {
      const handshakeId = randomUUID();
      this.handshakeId = handshakeId;
      this.buffer = Buffer.alloc(0);
      const socket = createConnection(this.socketPath);
      this.socket = socket;
      let settled = false;
      const finish = (callback, value) => {
        if (settled) return;
        settled = true;
        clearTimeout(timer);
        signal?.removeEventListener("abort", abort);
        callback(value);
      };
      const abort = () => {
        this.#drop(failure("BRIDGE_CANCELLED", "bridge request cancelled", "not_executed"));
        finish(reject, failure("BRIDGE_CANCELLED", "bridge request cancelled before transmission", "not_executed"));
      };
      const timer = setTimeout(() => {
        this.#drop(failure("BRIDGE_TIMEOUT", "bridge request timed out: get_bridge_protocol", "not_executed"));
        finish(reject, failure("BRIDGE_TIMEOUT", "bridge request timed out: get_bridge_protocol", "not_executed"));
      }, timeoutMs);
      signal?.addEventListener("abort", abort, { once: true });
      socket.on("error", (error) => {
        progress.phase = progress.socketConnected ? "handshake" : "connect";
        if (!settled) finish(reject, failure("BRIDGE_TRANSPORT", error.message, "not_executed"));
        if (this.socket === socket) this.#drop(failure("BRIDGE_TRANSPORT", error.message,
          this.waiters.size ? "unknown" : "not_executed"));
      });
      socket.on("close", () => {
        if (!settled) finish(reject, failure("BRIDGE_TRANSPORT", "bridge connection closed before all replies", "not_executed"));
        if (this.socket === socket) this.#drop(failure("BRIDGE_TRANSPORT", "bridge connection closed before all replies",
          this.waiters.size ? "unknown" : "not_executed"));
      });
      socket.once("connect", () => {
        if (settled) return;
        progress.socketConnected = true;
        progress.phase = "handshake";
        socket.write(encodeBridgeMessage({ id: handshakeId, method: "get_bridge_protocol", params: {} }));
      });
      socket.on("data", (chunk) => this.#onData(chunk));
      this.waiters.set(handshakeId, {
        resolve: (message) => {
          if (message.error || message.result?.version !== 2 || !message.result?.requestDeadlines ||
              !message.result?.requestCancellation) {
            this.#drop(failure("BRIDGE_UPGRADE_REQUIRED",
              "reinstall the packaged bridge and reload CaviMcpBridge in Live to enable request cancellation", "not_executed"));
            finish(reject, failure("BRIDGE_UPGRADE_REQUIRED",
              "reinstall the packaged bridge and reload CaviMcpBridge in Live to enable request cancellation", "not_executed"));
            return;
          }
          this.handshakeId = null;
          progress.protocolValidated = true;
          finish(resolve);
        },
        reject: (error) => finish(reject, error)
      });
    });
  }

  #exchange(messages, progress, timeoutMs, signal, requestIds) {
    return new Promise((resolve, reject) => {
      const pending = new Map(messages.map((message, index) => [message.id, index]));
      const results = new Array(messages.length);
      let settled = false;
      const finish = (callback, value) => {
        if (settled) return;
        settled = true;
        clearTimeout(timer);
        signal?.removeEventListener("abort", abort);
        for (const id of pending.keys()) this.waiters.delete(id);
        callback(value);
      };
      const fail = (error, drop = false) => {
        if (drop) this.#drop(error);
        finish(reject, error);
      };
      const cancel = (code, message) => {
        if (settled) return;
        if (this.socket && !this.socket.destroyed) {
          this.socket.write(encodeBridgeMessage({ cancelRequestIds: [...pending.keys()] }));
        }
        fail(failure(code, message, "unknown", requestIds), true);
      };
      const abort = () => cancel("BRIDGE_CANCELLED", "bridge request cancelled");
      const timer = setTimeout(() => {
        cancel("BRIDGE_TIMEOUT", `bridge request timed out: ${messages.map(message => message.method).join(", ")}`);
      }, timeoutMs);
      signal?.addEventListener("abort", abort, { once: true });
      for (const message of messages) {
        this.waiters.set(message.id, {
          resolve: (reply) => {
            if (settled) return;
            progress.repliesReceived++;
            if (reply.error) {
              fail(failure(reply.error.code ?? "BRIDGE_REQUEST_FAILED", reply.error.message,
                messages.length === 1 && reply.error.outcome === "not_executed" ? "not_executed" : "unknown",
                requestIds));
              return;
            }
            results[pending.get(reply.id)] = reply.result;
            pending.delete(reply.id);
            if (!pending.size) finish(resolve, results);
          },
          reject: (error) => fail(error)
        });
      }
      try {
        this.socket.write(Buffer.concat(messages.map(encodeBridgeMessage)));
      } catch (error) {
        fail(failure("BRIDGE_TRANSPORT", error.message, "unknown", requestIds), true);
      }
    });
  }

  #onData(chunk) {
    try {
      const decoded = decodeBridgeLines(Buffer.concat([this.buffer, chunk]), { maxBytes: this.maxBytes });
      this.buffer = decoded.remainder;
      for (const message of decoded.messages) {
        const waiter = this.waiters.get(message.id);
        if (!waiter) continue;
        this.waiters.delete(message.id);
        waiter.resolve(message);
      }
    } catch (error) {
      this.#drop(failure("BRIDGE_PROTOCOL", error.message, this.waiters.size ? "unknown" : "not_executed"));
    }
  }

  #drop(error) {
    const socket = this.socket;
    this.socket = null;
    this.ready = null;
    this.handshakeId = null;
    this.buffer = Buffer.alloc(0);
    const waiters = [...this.waiters.values()];
    this.waiters.clear();
    if (socket && !socket.destroyed) socket.destroy();
    for (const waiter of waiters) waiter.reject(error);
  }
}
