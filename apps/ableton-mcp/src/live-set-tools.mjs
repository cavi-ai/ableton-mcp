import { confirmedMutation, consumeConfirmation, issueGuarded, observeDevice, requireExpectedState } from "./tool-write-helpers.mjs";
import { isAbsolute, relative, sep, dirname } from "node:path";
import { hashPlan } from "./confirmation-store.mjs";
import {exportAudioMix,exportAudioTrack,cancelLiveExportDialog,savePromptKinds} from "./audio-export.mjs";
import { requestSignal } from "./request-context.mjs";

async function answerLiveRecoveryPrompt(ctx, args) {
  const observe = async () => {
    const observed = await ctx.liveSetHost.recoveryPrompt({ signal: requestSignal() });
    if (!observed.prompt) throw new Error("Live is not showing its crash-recovery prompt");
    return { method: "answer_live_recovery_prompt", answer: args.answer, pid: observed.pid, appPath: observed.appPath, prompt: observed.prompt };
  };
  const plan = await observe();
  if (args.dryRun !== false) return issueGuarded(ctx.confirmations, plan, args, { warning: args.answer === "No"
    ? "No declines recovery; Live continues starting without the unsaved work." : "Yes asks Live to recover the unsaved work." });
  consumeConfirmation(ctx.confirmations, await observe(), args);
  let result;
  try { result = await ctx.liveSetHost.recoveryPrompt({ answer: args.answer, message: plan.prompt.message, signal: requestSignal() }); }
  catch (error) {
    requestSignal()?.throwIfAborted();
    return { dryRun: false, requested: plan, answered: null, dismissed: false, observationError: String(error.message ?? error).slice(0, 600),
      limitation: "The answer was not verified. Read the prompt again before answering; the error states whether a button was pressed." };
  }
  const dismissed = result.answered === args.answer && result.dismissed === true;
  return { dryRun: false, requested: plan, answered: result.answered, dismissed,
    ...(result.observationError ? { observationError: result.observationError } : {}),
    ...(!dismissed ? { limitation: "The button was pressed once, but the prompt's closure was not observed. Read the prompt again before answering; it was not pressed twice." } : {}) };
}

async function launchLiveSet(ctx, args) {
  requestSignal()?.throwIfAborted();
  const context = await ctx.liveSetHost.launchContext();
  if (context.running.length) throw new Error("Live is already running; use default open mode with fresh Set identity guards");
  const source = await ctx.liveSetHost.fileInfo(args.path);
  const plan = { method: "open_live_set", mode: "launch", app: context.app, source, environment: context.environment ?? {} };
  if (args.dryRun !== false) return issueGuarded(ctx.confirmations, plan, args, {
    warning: "Launches the configured app with this Set. Startup or recovery dialogs can delay loading; a launch request is not proof that the Set opened." });
  const currentSource = await ctx.liveSetHost.fileInfo(args.path);
  const current = await ctx.liveSetHost.launchContext();
  if (current.running.length) throw new Error("Live started after planning; inspect it before opening a Set");
  consumeConfirmation(ctx.confirmations, { ...plan, app: current.app, source: currentSource, environment: current.environment ?? {} }, args);
  let observed = null, after = null, observationError;
  try {
    await ctx.liveSetHost.open(context.app.path, source.path, { launch: true });
    observed = await pollLiveSet(ctx, live => live.filePath === source.path, ctx.liveSetLaunchTimeoutMs);
    after = await ctx.liveSetHost.launchContext();
  } catch (error) {
    requestSignal()?.throwIfAborted();
    observationError = String(error.message ?? error).slice(0, 300);
  }
  const exactApp = after && after.running.length === 1 && after.running[0].path === context.app.executable &&
    hashPlan(after.app) === hashPlan(context.app);
  const opened = Boolean(observed && exactApp);
  return { dryRun: false, requested: plan, launchRequested: true, opened, pendingUserAction: !opened,
    startupStatus: opened ? "opened" : "unverified", observed, running: after?.running ?? null,
    ...(observationError ? { observationError } : {}), ...(!opened ? { limitation:
      "Launch was requested, but the configured app and requested Set are not both verified. Live may still be loading or displaying a dialog. Answer its crash-recovery prompt with answer_live_recovery_prompt; inspect any other dialog before retrying. No app was closed or dialog dismissed." } : {}) };
}

async function liveSetState(ctx, args) {
  requireExpectedState(args);
  if (typeof args.expectedSetFingerprint !== "string" || !args.expectedSetFingerprint)
    throw new Error("expectedSetFingerprint is required for Live Set file operations");
  const live = await ctx.bridge.request("get_live_state", {});
  if (live.stateVersion !== args.expectedStateVersion || live.setFingerprint !== args.expectedSetFingerprint)
    throw new Error("current Live Set changed; re-observe before opening or saving");
  return live;
}

async function nativeCleanState(ctx, appPath, path) {
  if (!ctx.liveSetHost.observeSaveState) return null;
  try {
    const native = await ctx.liveSetHost.observeSaveState(appPath, { signal: requestSignal() });
    return native.status === "clean" && native.path === path ? await ctx.bridge.request("get_live_state", {}) : null;
  } catch { requestSignal()?.throwIfAborted(); /* An optional observation cannot establish clean state. */ return null; }
}

async function openLiveSet(ctx, args) {
  if (args.mode === "launch") return launchLiveSet(ctx, args);
  const before = await liveSetState(ctx, args);
  const appPath = ctx.liveSetHost.appPathFor(before);
  const source = await ctx.liveSetHost.fileInfo(args.path);
  if (source.path === before.filePath) throw new Error("requested Live Set is already open");
  const plan = { method: "open_live_set", appPath, path: source.path, source, before: {
    stateVersion: before.stateVersion, setFingerprint: before.setFingerprint, filePath: before.filePath } };
  if (args.dryRun !== false) return issueGuarded(ctx.confirmations, plan, args);
  const current = await liveSetState(ctx, args);
  if (current.filePath !== before.filePath) throw new Error("current Live Set changed; re-observe before opening");
  const currentSource = await ctx.liveSetHost.fileInfo(source.path);
  if (currentSource.mtimeMs !== source.mtimeMs || currentSource.size !== source.size)
    throw new Error("requested Live Set file changed; re-observe before opening");
  consumeConfirmation(ctx.confirmations, plan, args);
  await ctx.liveSetHost.open(appPath, source.path);
  const observed = await pollLiveSet(ctx, live => live.filePath === source.path, ctx.liveSetOpenTimeoutMs);
  return { dryRun: false, requested: plan, opened: Boolean(observed), pendingUserAction: !observed,
    observed, ...(!observed ? { limitation: "Live has not loaded the requested Set. Check Live for an unsaved-changes or file-load dialog; no dialog was dismissed." } : {}) };
}

async function pollLiveSet(ctx, predicate, timeoutMs) {
  const deadline = Date.now() + timeoutMs;
  do {
    requestSignal()?.throwIfAborted();
    try {
      const live = await ctx.bridge.request("get_live_state", {});
      if (predicate(live)) return live;
    } catch { requestSignal()?.throwIfAborted(); /* Live may briefly disconnect while loading a Set. */ }
    if (Date.now() >= deadline) break;
    await new Promise(resolve => setTimeout(resolve, 250));
  } while (true);
  return null;
}

async function raiseLive(ctx, args) {
  const observe = async () => {
    const observed = await ctx.liveSetHost.raise({ observe: true, signal: requestSignal() });
    return { method: "raise_live", pid: observed.pid, appPath: observed.appPath };
  };
  const plan = await observe();
  if (args.dryRun !== false) return issueGuarded(ctx.confirmations, plan, args, {
    warning: "Brings Live to the front and switches to its desktop Space; the app in front moves behind Live." });
  consumeConfirmation(ctx.confirmations, plan, args);
  let result;
  try { result = await ctx.liveSetHost.raise({ expected: plan, signal: requestSignal() }); }
  catch (error) {
    requestSignal()?.throwIfAborted();
    return { dryRun: false, requested: plan, raised: false, observationError: String(error.message ?? error).slice(0, 600),
      limitation: "Live was not verified in front. Plan raise_live again before retrying." };
  }
  const raised = result.raised === true && result.pid === plan.pid && result.appPath === plan.appPath;
  return { dryRun: false, requested: plan, raised, activations: result.activations, previous: result.previous,
    frontmost: result.frontmost, windowIds: result.windowIds,
    ...(!raised ? { limitation: "Live was activated but is not frontmost with a window on screen. Plan raise_live again before retrying." } : {}) };
}

async function saveLiveSet(ctx, args) {
  if (args.path !== undefined) return saveLiveSetAs(ctx, args);
  const before = await liveSetState(ctx, args);
  if (!before.filePath) throw new Error("save_live_set requires a named Live Set; save a new Set through Live's Save As UI");
  const appPath = ctx.liveSetHost.appPathFor(before);
  const file = await ctx.liveSetHost.fileInfo(before.filePath);
  if (!await ctx.liveSetHost.projectFor(dirname(file.path)))
    throw new Error("Live saves a Set only inside a Project folder and otherwise stops on its own prompt; no folder above this Set holds \"Ableton Project Info\". Nothing was pressed. Plan save_live_set with a new path: Save As creates a Project folder.");
  const plan = { method: "save_live_set", appPath, path: file.path, file,
    before: { stateVersion: before.stateVersion, setFingerprint: before.setFingerprint, filePath: before.filePath } };
  if (args.dryRun !== false) return issueGuarded(ctx.confirmations, plan, args);
  const current = await liveSetState(ctx, args);
  if (current.filePath !== before.filePath) throw new Error("current Live Set changed; re-observe before saving");
  const currentFile = await ctx.liveSetHost.fileInfo(current.filePath);
  if (currentFile.mtimeMs !== file.mtimeMs || currentFile.size !== file.size)
    throw new Error("current Live Set or on-disk file changed; re-observe before saving");
  consumeConfirmation(ctx.confirmations, plan, args);
  const sameSet = live => live?.filePath === file.path && live.setFingerprint === before.setFingerprint && live.stateVersion === before.stateVersion;
  const menuEligible = live => sameSet(live) && (live.isDirty === null || live.isDirty === undefined);
  try { await ctx.liveSetHost.save(appPath); }
  catch (error) {
    requestSignal()?.throwIfAborted();
    // Live disables Save Live Set for a Set with no unsaved changes: that Set is already saved, nothing was pressed.
    if (!menuEligible(current) || !menuEligible(await nativeCleanState(ctx, appPath, file.path))) throw error;
    return { dryRun: false, requested: plan, saved: true, pendingUserAction: false, after: currentFile,
      verification: { basis: "native-save-menu", fileWriteObserved: false } };
  }
  let after = currentFile;
  let observed = null;
  let menuClean = false, menuChecked = false, settled = null, missing = false;
  const deadline = Date.now() + ctx.liveSetSaveTimeoutMs;
  do {
    requestSignal()?.throwIfAborted();
    // Live replaces the Set file while it saves, so a read can find no file until its write lands.
    try { after = await ctx.liveSetHost.fileInfo(file.path); missing = false; }
    catch (error) { if (error.code !== "LIVE_SET_MISSING") throw error; missing = true; }
    try { observed = await ctx.bridge.request("get_live_state", {}); }
    catch { requestSignal()?.throwIfAborted(); /* Preserve unverified status. */ }
    if (!missing) {
      const clean = observed?.filePath === file.path && observed.isDirty === false;
      if (after.mtimeMs !== file.mtimeMs || after.size !== file.size || clean) break;
      if (!menuChecked && menuEligible(observed) && ctx.liveSetHost.observeSaveState) {
        menuChecked = true;
        const live = await nativeCleanState(ctx, appPath, file.path);
        if (live) observed = live;
        menuClean = menuEligible(live);
        if (menuClean) { after = await ctx.liveSetHost.fileInfo(file.path);break; }
      }
    }
    settled = await settleSavePrompt(ctx);
    if (settled) break;
    if (Date.now() >= deadline) break;
    await new Promise(resolve => setTimeout(resolve, 250));
  } while (true);
  // A file still gone at the deadline fails the save with the host's error rather than passing on bridge state.
  if (missing) after = await ctx.liveSetHost.fileInfo(file.path);
  const fileWriteObserved = after.mtimeMs !== file.mtimeMs || after.size !== file.size;
  const bridgeClean = observed?.filePath === file.path && observed.isDirty === false;
  const saved = fileWriteObserved || bridgeClean || menuClean;
  const verification = { basis: fileWriteObserved ? "file-change" : bridgeClean ? "bridge-clean" : menuClean ? "native-save-menu" : "unverified", fileWriteObserved };
  if (!saved && settled?.prompt) {
    const { identity, texts, buttons } = settled.prompt;
    const reason = identity === "saveOutsideProject" ? "Live saves a Set only inside a Project folder"
      : "Live does not overwrite a Set created with an older Live or an edition with fewer features";
    return { dryRun: false, requested: plan, saved: false, pendingUserAction: !settled.cancelled, after, verification,
      savePrompt: { identity, texts, buttons, cancelled: settled.cancelled }, saveAsRequired: true,
      ...(settled.cancelError ? { observationError: settled.cancelError } : {}),
      limitation: `${reason}. ${settled.cancelled ? "Its prompt was cancelled in the background and the file on disk is unchanged" : "Its prompt is still open; cancel_live_export_dialog cancels it"}. Plan save_live_set with a new path to save the Set as a new file.` };
  }
  return { dryRun: false, requested: plan, saved, pendingUserAction: !saved, after, verification,
    ...(!saved && settled?.blockingDialogs ? { blockingDialogs: settled.blockingDialogs } : {}),
    ...(!saved ? { limitation: settled?.blockingDialogs
      ? "Live shows a dialog after Save that is not one of its known save prompts; nothing was pressed in it. get_live_dialog_state reads it."
      : "Save was requested in Live, but no changed file or clean-state readback was observed. Live may be showing Save As or another dialog; resolve it in Live before relying on this save." } : {}) };
}

async function saveLiveSetAs(ctx, args) {
  const before = await liveSetState(ctx, args);
  const appPath = ctx.liveSetHost.appPathFor(before);
  const file = before.filePath ? await ctx.liveSetHost.fileInfo(before.filePath) : null;
  const destination = await ctx.liveSetHost.saveAsDestination(args.path);
  const plan = { method: "save_live_set", mode: "saveAs", appPath, destination, file,
    before: { stateVersion: before.stateVersion, setFingerprint: before.setFingerprint, filePath: before.filePath } };
  if (args.dryRun !== false) return issueGuarded(ctx.confirmations, plan, args, {
    warning: "Save As switches Live to the new Set. Sample references remain external; this is not Collect All and Save." });
  const revalidate = async () => {
    const current = await liveSetState(ctx, args);
    if (current.filePath !== before.filePath) throw new Error("current Live Set changed before Save As");
    const currentFile = current.filePath ? await ctx.liveSetHost.fileInfo(current.filePath) : null;
    const currentDestination = await ctx.liveSetHost.saveAsDestination(args.path);
    if (hashPlan({ ...plan, file: currentFile, destination: currentDestination }) !== hashPlan(plan))
      throw new Error("Save As source or destination changed; re-observe before saving");
    requestSignal()?.throwIfAborted();
  };
  await revalidate();
  consumeConfirmation(ctx.confirmations, plan, args);
  let observed = null, after = null, observationError, saveAsRecovery;
  try {
    await ctx.liveSetHost.saveAs(appPath, destination, { beforeSave: revalidate, signal: requestSignal() });
    observed = await pollLiveSet(ctx, live => live.filePath === destination.path, ctx.liveSetSaveTimeoutMs);
    if (observed) after = await ctx.liveSetHost.fileInfo(destination.path);
  } catch (error) {
    requestSignal()?.throwIfAborted();
    observationError = String(error.message ?? error).slice(0, 300);
    saveAsRecovery = error.saveAsRecovery;
  }
  const saved = Boolean(observed && after?.path === destination.path && after.size > 0 && !observationError);
  const notOpened = saveAsRecovery?.status === "notOpened";
  return { dryRun: false, requested: plan, saveAsRequested: !notOpened, saved,
    pendingUserAction: !saved && !["cancelled", "notOpened"].includes(saveAsRecovery?.status), observed, after,
    ...(saveAsRecovery ? { saveAsRecovery } : {}),
    ...(observationError ? { observationError } : {}), ...(!saved ? { limitation:
      notOpened ? `Save As did not open Live's panel: ${observationError}. Nothing in Live changed.`
      : saveAsRecovery?.status === "cancelled"
        ? "Save As stopped before Save and closed its prepared panel. Re-read the current Set and destination, then make a fresh plan."
        : "Save As was requested but the new file and loaded Set path are not both verified. Inspect Live and the destination before retrying. No overwrite or unexpected dialog was accepted." } : {}) };
}

async function settleSavePrompt(ctx) {
  let state;
  try { state = await ctx.audioExportHost.nativeDialogs({ signal: requestSignal() }); }
  catch { requestSignal()?.throwIfAborted(); return null; }
  const dialogs = state?.dialogs ?? [];
  if (!dialogs.length) return null;
  const [prompt] = dialogs;
  if (dialogs.length !== 1 || !savePromptKinds.includes(prompt.identity)) return { blockingDialogs: dialogs };
  try {
    const result = await ctx.audioExportHost.cancelNativeDialogs([{ identity: prompt.identity, windowId: prompt.windowId,
      title: prompt.title, sheetCount: prompt.sheetCount }], { signal: requestSignal() });
    return { prompt, cancelled: result.cancelled === true && result.blocked === false };
  } catch (error) {
    requestSignal()?.throwIfAborted();
    return { prompt, cancelled: false, cancelError: String(error.message ?? error).slice(0, 300) };
  }
}

const TOOLS = new Set([
  "open_live_set",
  "answer_live_recovery_prompt",
  "get_live_dialog_state",
  "cancel_live_export_dialog",
  "raise_live",
  "save_live_set",
  "save_live_set_as",
  "launch_live_set",
]);

export function isLiveSetTool(name) {
  return TOOLS.has(name);
}

export async function callLiveSetTool(ctx, name, args) {
  if (name === "open_live_set") return openLiveSet(ctx, args);
  if (name === "answer_live_recovery_prompt") return answerLiveRecoveryPrompt(ctx, args);
  if (name === "get_live_dialog_state") return ctx.audioExportHost.nativeDialogs({ signal: requestSignal() });
  if (name === "cancel_live_export_dialog") return cancelLiveExportDialog(ctx.confirmations, ctx.audioExportHost, args);
  if (name === "raise_live") return raiseLive(ctx, args);
  if (name === "save_live_set") return saveLiveSet(ctx, args);
  throw new Error(`unknown tool ${name}`);
}
