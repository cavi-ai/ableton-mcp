import { execFile } from "node:child_process";
import { promisify } from "node:util";
import { realpath, stat, lstat } from "node:fs/promises";
import { isAbsolute, dirname, basename, join } from "node:path";
import { fileURLToPath } from "node:url";

const saveDialogScript = fileURLToPath(new URL("./live-set-save-dialog.js", import.meta.url));
const saveStateScript = fileURLToPath(new URL("./live-set-save-state.js", import.meta.url));
const recoveryPromptScript = fileURLToPath(new URL("./live-recovery-prompt.js", import.meta.url));
const raiseScript = fileURLToPath(new URL("./live-app-raise.js", import.meta.url));
const execFileAsync = promisify(execFile);
const scriptDirectorySuffix = "/Contents/App-Resources/MIDI Remote Scripts/CaviMcpBridge";
const saveMenuScript = `function run(argv){
  var input=JSON.parse(argv[0]),events=Application("System Events");
  var processes=events.applicationProcesses.whose({unixId:input.pid})();
  if(processes.length!==1||processes[0].bundleIdentifier()!=="com.ableton.live")throw Error("Expected the exact Live process");
  var item=processes[0].menuBars()[0].menuBarItems.byName("File").menus()[0].menuItems.byName("Save Live Set");
  if(!item.exists()||!item.enabled())throw Error("Save Live Set is missing or disabled; Live disables it for a Set without changes or behind a dialog (get_live_dialog_state)");
  item.actions.byName("AXPress").perform();
}`;

export class MacLiveSetHost {
  constructor({ platform = process.platform, run = execFileAsync, appPath, bridgeSocketPath, bridgeLimits } = {}) {
    this.platform = platform;
    this.run = run;
    this.configuredAppPath = appPath;
    this.bridgeSocketPath = bridgeSocketPath;
    this.bridgeEnvironment = {
      ...(bridgeSocketPath ? { ABLETON_MCP_BRIDGE_SOCKET: bridgeSocketPath } : {}),
      ...bridgeLimits
    };
  }

  #requireMac() {
    if (this.platform !== "darwin") throw new Error("Live Set file control is macOS only");
  }

  appPathFor(live) {
    this.#requireMac();
    const path = this.configuredAppPath ?? (typeof live.scriptDirectory === "string" &&
      live.scriptDirectory.endsWith(scriptDirectorySuffix)
      ? live.scriptDirectory.slice(0, -scriptDirectorySuffix.length) : null);
    if (!path || !isAbsolute(path) || !path.endsWith(".app"))
      throw new Error("set ABLETON_MCP_LIVE_APP_PATH to the running Ableton Live .app bundle");
    return path;
  }

  async existingSet(path) {
    return (await this.fileInfo(path)).path;
  }

  async fileInfo(path) {
    if (typeof path !== "string" || !isAbsolute(path) || !/\.als$/iu.test(path))
      throw new Error("Live Set path must be an absolute .als file");
    try {
      const canonical = await realpath(path);
      if (!/\.als$/iu.test(canonical)) throw new Error("Live Set path must resolve to a regular .als file");
      const info = await stat(canonical);
      if (!info.isFile()) throw new Error("Live Set path must resolve to a regular .als file");
      return { path: canonical, size: info.size, mtimeMs: info.mtimeMs };
    } catch (error) {
      if (error.code === "ENOENT") throw Object.assign(new Error("Live Set file is not available"), { code: "LIVE_SET_MISSING" });
      throw error;
    }
  }

  async launchContext() {
    this.#requireMac();
    const configured = this.configuredAppPath;
    if (typeof configured !== "string" || !isAbsolute(configured) || !configured.endsWith(".app"))
      throw new Error("set ABLETON_MCP_LIVE_APP_PATH to the Ableton Live .app bundle before launch");
    if (this.bridgeSocketPath !== undefined && (typeof this.bridgeSocketPath !== "string" || !isAbsolute(this.bridgeSocketPath)))
      throw new Error("launch requires an absolute bridge socket path");
    const path = await realpath(configured);
    if (!path.endsWith(".app") || !(await stat(path)).isDirectory()) throw new Error("Ableton Live app bundle is invalid");
    const file = async target => {
      const canonical = await realpath(target), info = await stat(canonical, { bigint: true });
      if (!info.isFile()) throw new Error("Ableton Live app metadata and binary must be regular files");
      return { path: canonical, size: Number(info.size), mtimeNs: String(info.mtimeNs) };
    };
    const infoFile = await file(`${path}/Contents/Info.plist`);
    const metadata = JSON.parse((await this.run("/usr/bin/plutil", ["-convert", "json", "-o", "-", infoFile.path],
      { timeout: 5000, maxBuffer: 65536 })).stdout);
    if (metadata.CFBundleIdentifier !== "com.ableton.live" || metadata.CFBundleExecutable !== "Live")
      throw new Error("configured bundle is not Ableton Live");
    const binary = await file(`${path}/Contents/MacOS/Live`);
    if (((await stat(binary.path, { bigint: true })).mode & 0o111n) === 0n)
      throw new Error("Ableton Live binary is not executable");
    return { app: { path, executable: binary.path, version: metadata.CFBundleShortVersionString ?? null, infoFile, binary },
      running: await this.runningProcesses(), environment: { ...this.bridgeEnvironment } };
  }

  async runningProcesses() {
    this.#requireMac();
    const processes = (await this.run("/bin/ps", ["-axo", "pid=,comm="], { timeout: 5000, maxBuffer: 4 * 1024 * 1024 })).stdout;
    const running = [];
    for (const line of processes.split("\n")) {
      const match = line.match(/^\s*(\d+)\s+(.+?)\s*$/u);
      if (!match || (match[2] !== "Live" && !match[2].endsWith("/Live"))) continue;
      let executable = match[2];
      try { executable = await realpath(executable); } catch { /* Keep unknown Live paths visible and refuse another launch. */ }
      running.push({ pid: Number(match[1]), path: executable });
    }
    return running;
  }

  // Live's crash-recovery prompt blocks startup before the bridge loads.
  async recoveryPrompt({ answer, message, signal } = {}) {
    this.#requireMac();
    signal?.throwIfAborted();
    const processes = await this.runningProcesses(), binary = "/Contents/MacOS/Live";
    if (processes.length !== 1 || !processes[0].path.endsWith(`.app${binary}`))
      throw new Error("Live's recovery prompt requires exactly one running Live app");
    const appPath = processes[0].path.slice(0, -binary.length);
    if (this.configuredAppPath && await realpath(this.configuredAppPath) !== appPath)
      throw new Error("the running Live is not the configured ABLETON_MCP_LIVE_APP_PATH app");
    const input = { pid: processes[0].pid, appPath, ...(answer === undefined ? {} : { answer, message }) };
    try {
      const result = await this.run("/usr/bin/osascript", ["-l", "JavaScript", recoveryPromptScript, JSON.stringify(input)],
        { timeout: 20000, maxBuffer: 65536, signal });
      return { pid: input.pid, appPath, ...JSON.parse(result.stdout) };
    } catch (error) {
      signal?.throwIfAborted();
      throw new Error(`Live recovery prompt: ${String(error.stderr || error.message).trim().slice(0, 600)}`);
    }
  }

  // Brings the exact running Live to the front of the current desktop; observe reads without activating.
  async raise({ observe = false, expected, signal } = {}) {
    this.#requireMac();
    signal?.throwIfAborted();
    const processes = await this.runningProcesses(), binary = "/Contents/MacOS/Live";
    if (processes.length !== 1 || !processes[0].path.endsWith(`.app${binary}`))
      throw new Error("raising Live requires exactly one running Live app");
    const appPath = processes[0].path.slice(0, -binary.length);
    if (this.configuredAppPath && await realpath(this.configuredAppPath) !== appPath)
      throw new Error("the running Live is not the configured ABLETON_MCP_LIVE_APP_PATH app");
    const pid = processes[0].pid;
    if (!observe && (expected?.pid !== pid || expected.appPath !== appPath))
      throw new Error("the confirmed Ableton Live process changed before activation");
    const input = { pid, appPath, ...(observe ? { action: "observe" } : {}) };
    try {
      const result = await this.run("/usr/bin/osascript", ["-l", "JavaScript", raiseScript, JSON.stringify(input)],
        { timeout: 15000, maxBuffer: 65536, signal });
      return { pid: input.pid, appPath, ...JSON.parse(result.stdout) };
    } catch (error) {
      signal?.throwIfAborted();
      throw new Error(`Live raise: ${String(error.stderr || error.message).trim().slice(0, 600)}`);
    }
  }

  // The nearest folder at or above directory that holds Live's "Ableton Project Info" folder, or null.
  async projectFor(directory) {
    const identity = async target => {
      const info = await lstat(target, { bigint: true });
      if (!info.isDirectory()) throw new Error("Save As context must be a directory, not a symlink");
      return { path: target, dev: String(info.dev), ino: String(info.ino) };
    };
    for (let folder = directory; ; folder = dirname(folder)) {
      try { return { path: folder, marker: await identity(join(folder, "Ableton Project Info")) }; }
      catch (error) { if (error.code !== "ENOENT") throw error; }
      if (dirname(folder) === folder) return null;
    }
  }

  async saveAsDestination(path) {
    this.#requireMac();
    if (typeof path !== "string" || !isAbsolute(path) || !/\.als$/iu.test(path))
      throw new Error("Save As requires an absolute .als path");
    const name = basename(path), stem = name.slice(0, -4);
    if (!stem || name.startsWith(".") || /[:\x00-\x1f\x7f]/u.test(name) || name.length > 128)
      throw new Error("Save As filename must be visible, at most 128 characters, and contain no colons or control characters");
    let parentPath;
    try { parentPath = await realpath(dirname(path)); }
    catch { throw new Error("Save As parent directory must already exist"); }
    const identity = async target => {
      const info = await lstat(target, { bigint: true });
      if (!info.isDirectory()) throw new Error("Save As context must be a directory, not a symlink");
      return { path: target, dev: String(info.dev), ino: String(info.ino) };
    };
    const parent = await identity(parentPath);
    const project = await this.projectFor(parentPath);
    const absent = async target => {
      try { await lstat(target); }
      catch (error) { if (error.code === "ENOENT") return;throw error; }
      throw new Error("Save As destination already exists; choose a new filename");
    };
    const requestedPath = join(parentPath, name);
    await absent(requestedPath);
    const projectPath = join(parentPath, `${stem} Project`);
    if (!project) await absent(projectPath);
    return { requestedPath, path: project ? requestedPath : join(projectPath, name), name,
      parent, project, createsProject: !project };
  }

  async saveAs(appPath, destination, { beforeSave, signal } = {}) {
    this.#requireMac();
    signal?.throwIfAborted();
    const canonicalApp = await realpath(appPath);
    const executable = await realpath(`${canonicalApp}/Contents/MacOS/Live`);
    const processes = await this.runningProcesses();
    if (processes.length !== 1 || processes[0].path !== executable)
      throw new Error("Save As requires exactly one running instance of the requested Live app");
    // The panel opens and is committed in the background. Nothing raises Live.
    const input = { pid: processes[0].pid, parent: destination.parent.path, name: destination.name };
    const dialog = async (action, prepared = {}, operationSignal = signal) => {
      operationSignal?.throwIfAborted();
      try {
        const result = await this.run("/usr/bin/osascript", ["-l", "JavaScript", saveDialogScript, JSON.stringify({ ...input, ...prepared, action })],
          { timeout: 15000, maxBuffer: 65536, signal: operationSignal });
        return JSON.parse(result.stdout);
      } catch (error) {
        operationSignal?.throwIfAborted();
        throw new Error(`Live Save As dialog: ${String(error.stderr || error.message).trim().slice(0, 600)}`);
      }
    };
    const prepared = await dialog("prepare");
    if (prepared.prepared === false && ["cancelled", "notOpened"].includes(prepared.recovery?.status) && prepared.recovery.savePressed === false)
      throw Object.assign(new Error(`Live Save As dialog: ${String(prepared.error).slice(0, 600)}`),
        { saveAsRecovery: { status: prepared.recovery.status, savePressed: false } });
    if (prepared.prepared !== true || !Number.isInteger(prepared.windowId) || prepared.windowId < 1 || prepared.purpose !== "Save Live Set As:" ||
        typeof prepared.panelState?.name !== "string" || typeof prepared.panelState?.folder !== "string")
      throw new Error("Save As preparation did not identify its native window");
    const owned = { windowId: prepared.windowId, purpose: prepared.purpose, panelState: prepared.panelState };
    try {
      await beforeSave();
      signal?.throwIfAborted();
    } catch (error) {
      try {
        // Cancellation ends only this prepared panel; it must still run after
        // the request signal aborts, without sending keys to another app.
        const result = await dialog("cancel", owned, AbortSignal.timeout(5000));
        if (result.cancelled !== true || result.savePressed !== false || result.windowId !== prepared.windowId)
          throw new Error("prepared Save panel closure is unverified");
        error.saveAsRecovery = { status: "cancelled", windowId: prepared.windowId, savePressed: false };
      } catch (failure) {
        error.saveAsRecovery = { status: "unavailable", reason: String(failure.message ?? failure).slice(0,600) };
      }
      throw error;
    }
    try {
      const result = await dialog("commit", owned);
      if (result.savePressed !== true || result.error) {
        const error = new Error(`Live Save As dialog: ${result.error || "Save button result is unverified"}`);
        if (result.savePressed === false && result.recovery?.status === "cancelled" && result.recovery.windowId === prepared.windowId)
          error.saveAsRecovery = { status: "cancelled", windowId: prepared.windowId, savePressed: false };
        else error.saveAsRecovery = { status: "unavailable", reason: String(result.recovery?.reason || "Save button result is unverified").slice(0,600) };
        throw error;
      }
    } catch (error) {
      // A killed process or lost commit reply may follow a real Save. Never
      // cancel or retry based on that unknown outcome.
      error.saveAsRecovery ??= { status: "unavailable", reason: "Save As commit outcome is unknown; inspect Live and the destination" };
      throw error;
    }
  }

  async open(appPath, path, { launch = false } = {}) {
    this.#requireMac();
    const environment = launch ? Object.entries(this.bridgeEnvironment).flatMap(([name, value]) => ["--env", `${name}=${value}`]) : [];
    await this.run("/usr/bin/open", [...(launch ? ["-n"] : []), "-a", appPath, ...environment, path]);
  }

  async save(appPath) {
    this.#requireMac();
    const canonicalApp = await realpath(appPath);
    const executable = await realpath(`${canonicalApp}/Contents/MacOS/Live`);
    const processes = await this.runningProcesses();
    if (processes.length !== 1 || processes[0].path !== executable)
      throw new Error("Save requires exactly one running instance of the requested Live app");
    await this.run("/usr/bin/osascript", ["-l", "JavaScript", "-e", saveMenuScript, JSON.stringify({ pid: processes[0].pid })]);
  }

  async observeSaveState(appPath, { signal } = {}) {
    try {
      this.#requireMac();signal?.throwIfAborted();
      const app = await realpath(appPath), executable = await realpath(`${app}/Contents/MacOS/Live`);
      const processes = await this.runningProcesses();
      if (processes.length !== 1 || processes[0].path !== executable)
        throw new Error("clean-state observation requires exactly one configured Live instance");
      const result = await this.run("/usr/bin/osascript", ["-l", "JavaScript", saveStateScript, JSON.stringify({ pid: processes[0].pid })],
        { timeout: 5000, maxBuffer: 65536, signal });
      const observed = JSON.parse(result.stdout), url = new URL(observed.documentURL);
      if (url.protocol !== "file:" || url.search || url.hash || typeof observed.saveEnabled !== "boolean" || observed.saveAsEnabled !== true)
        throw new Error("native document or Save command is unavailable");
      const path = await this.existingSet(fileURLToPath(url));
      return { status: observed.saveEnabled ? "dirty" : "clean", path };
    } catch (error) {
      signal?.throwIfAborted();
      return { status: "unavailable", reason: String(error.stderr || error.message).trim().slice(0,600) };
    }
  }
}
