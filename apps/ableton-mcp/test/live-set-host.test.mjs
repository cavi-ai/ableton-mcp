import test from "node:test";
import assert from "node:assert/strict";
import fs, { mkdtemp, mkdir, writeFile, rm, realpath, symlink, unlink } from "node:fs/promises";
import { syncBuiltinESMExports } from "node:module";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { MacLiveSetHost } from "../src/live-set-host.mjs";
import { createConfiguredService } from "../src/runtime.mjs";

const focusing = args => args[2].endsWith("/live-app-focus.js");

test("open resolves an existing Live Set and targets the bridge's exact app bundle", async () => {
  const directory = await mkdtemp(join(tmpdir(), "cavi-live-set-"));
  const path = join(directory, "Song.als");
  const calls = [];
  try {
    await writeFile(path, "fixture");
    const host = new MacLiveSetHost({ platform: "darwin", run: async (...args) => { calls.push(args); } });
    const appPath = host.appPathFor({ scriptDirectory: "/Applications/Ableton Live 12 Suite.app/Contents/App-Resources/MIDI Remote Scripts/CaviMcpBridge" });
    assert.equal(appPath, "/Applications/Ableton Live 12 Suite.app");
    const canonical = await realpath(path);
    assert.equal(await host.existingSet(path), canonical);
    await host.open(appPath, canonical);
    assert.deepEqual(calls, [["/usr/bin/open", ["-a", appPath, canonical]]]);
    await assert.rejects(() => host.existingSet(join(directory, "Missing.als")),
      { message: "Live Set file is not available", code: "LIVE_SET_MISSING" });
    await assert.rejects(() => host.existingSet(join(directory, "Wrong.wav")), /\.als/);
  } finally { await rm(directory, { recursive: true, force: true }); }
});

test("fileInfo reports a Set removed after path resolution as temporarily missing", async t => {
  const directory = await mkdtemp(join(tmpdir(), "cavi-live-set-"));
  t.after(() => rm(directory, { recursive: true, force: true }));
  const path = join(directory, "Song.als");
  await writeFile(path, "set");
  const resolve = fs.realpath;
  const intercept = t.mock.method(fs, "realpath", async target => {
    const canonical = await resolve(target);
    await unlink(canonical);
    return canonical;
  });
  syncBuiltinESMExports();
  try {
    await assert.rejects(new MacLiveSetHost().fileInfo(path),
      { message: "Live Set file is not available", code: "LIVE_SET_MISSING" });
  } finally {
    intercept.mock.restore();
    syncBuiltinESMExports();
  }
});

test("save presses Save Live Set without raising Live or typing", async t => {
  const app = await saveAppFixture(t), calls = [];
  const host = new MacLiveSetHost({ platform: "darwin", run: async (command, args) => {
    calls.push([command, args]);
    if (command === "/bin/ps") return { stdout: ` 42 ${app}/Contents/MacOS/Live\n` };
    return { stdout: "" };
  } });
  await host.save(app);
  assert.ok(!calls.some(([command]) => command === "/usr/bin/open"));
  const script = calls.find(([command]) => command === "/usr/bin/osascript");
  assert.equal(script[1][0], "-l");
  assert.match(script[1][3], /Save Live Set/);
  assert.doesNotMatch(script[1][3], /keystroke|keyCode|activateWithOptions/);
  assert.equal(JSON.parse(script[1][4]).pid, 42);
  await assert.rejects(() => new MacLiveSetHost({ platform: "win32" }).save("C:\\Live.exe"), /macOS only/);
});

test("launch context verifies the configured app and observes Live processes without starting it", async () => {
  const directory = await mkdtemp(join(tmpdir(), "cavi-live-app-"));
  try {
    const appPath = join(directory, "Ableton Live.app"), executable = join(appPath, "Contents/MacOS/Live");
    await mkdir(join(appPath, "Contents/MacOS"), { recursive: true });
    await writeFile(join(appPath, "Contents/Info.plist"), "metadata");
    await writeFile(executable, "binary", { mode: 0o755 });
    let bundle = "com.ableton.live", processes = ` 42 ${executable}\n 43 /Applications/Another Live.app/Contents/MacOS/Live\n 44 /usr/bin/node\n`;
    const calls = [];
    const host = new MacLiveSetHost({ platform: "darwin", appPath, run: async (command, args) => {
      calls.push([command, args]);
      return { stdout: command === "/bin/ps" ? processes
        : JSON.stringify({ CFBundleIdentifier: bundle, CFBundleExecutable: "Live", CFBundleShortVersionString: "12.4.6" }) };
    } });
    const context = await host.launchContext();
    assert.equal(context.app.path, await realpath(appPath));
    assert.equal(context.app.executable, await realpath(executable));
    assert.equal(context.app.version, "12.4.6");
    assert.deepEqual(context.running.map(p => p.pid), [42, 43]);
    assert.equal(typeof context.app.binary.mtimeNs, "string");
    assert.ok(!calls.some(([command]) => command === "/usr/bin/open"));
    processes = " 44 /usr/bin/node\n";
    assert.deepEqual((await host.launchContext()).running, []);
    bundle = "org.example.other";
    await assert.rejects(host.launchContext(), /Ableton Live/);
    await assert.rejects(new MacLiveSetHost({ platform: "darwin" }).launchContext(), /ABLETON_MCP_LIVE_APP_PATH/);
  } finally { await rm(directory, { recursive: true, force: true }); }
});

test("cold opening passes the configured bridge socket and limits through Launch Services", async t => {
  const calls = [];
  const runtime = createConfiguredService({
    ABLETON_MCP_BRIDGE_SOCKET: "/tmp/custom bridge.sock",
    ABLETON_MCP_BRIDGE_MAX_FRAME_BYTES: "2097152",
    ABLETON_MCP_BRIDGE_MAX_CLIENTS: "3",
    ABLETON_MCP_BRIDGE_DRAIN_BUDGET: "5"
  });
  t.after(runtime.close);
  const { bridge, liveSetHost: host } = runtime.service;
  host.platform = "darwin";
  host.run = async (...args) => { calls.push(args); };
  assert.equal(bridge.maxBytes, 2097152);
  await host.open("/Applications/Live.app", "/tmp/Song.als", { launch: true });
  assert.deepEqual(calls[0], ["/usr/bin/open", ["-n", "-a", "/Applications/Live.app",
    "--env", "ABLETON_MCP_BRIDGE_SOCKET=/tmp/custom bridge.sock",
    "--env", "ABLETON_MCP_BRIDGE_MAX_FRAME_BYTES=2097152",
    "--env", "ABLETON_MCP_BRIDGE_MAX_CLIENTS=3",
    "--env", "ABLETON_MCP_BRIDGE_DRAIN_BUDGET=5", "/tmp/Song.als"]]);
});


test("Save As projects the native path and refuses existing files or project folders", async () => {
  const directory = await mkdtemp(join(tmpdir(), "cavi-save-as-"));
  const host = new MacLiveSetHost({ platform: "darwin" });
  try {
    const parent = await realpath(directory);
    const outside = await host.saveAsDestination(join(directory, "Working.als"));
    assert.equal(outside.path, join(parent, "Working Project/Working.als"));
    assert.equal(outside.createsProject, true);
    await mkdir(join(directory, "Working Project"));
    await assert.rejects(host.saveAsDestination(join(directory, "Working.als")), /exists/);
    await mkdir(join(directory, "Ableton Project Info"));
    const inside = await host.saveAsDestination(join(directory, "Alternative.als"));
    assert.equal(inside.path, join(parent, "Alternative.als"));
    assert.equal(inside.createsProject, false);
    await symlink(join(directory, "Missing.als"), inside.path);
    await assert.rejects(host.saveAsDestination(inside.path), /exists/);
    await assert.rejects(host.saveAsDestination(join(directory, ".Hidden.als")), /filename/);
    await assert.rejects(host.saveAsDestination(join(directory, "Bad:name.als")), /filename/);
    await assert.rejects(host.saveAsDestination(join(directory, "Missing/Song.als")), /directory/);
  } finally { await rm(directory, { recursive: true, force: true }); }
});

async function saveAppFixture(t) {
  const directory = await mkdtemp(join(tmpdir(), "cavi-save-app-"));
  t.after(() => rm(directory, { recursive: true, force: true }));
  const app = join(directory, "Live.app");
  await mkdir(join(app, "Contents/MacOS"), { recursive: true });
  await writeFile(join(app, "Contents/MacOS/Live"), "binary");
  return realpath(app);
}

test("save observation binds one configured process and canonical document URL without activating or typing", async t => {
  const app=await saveAppFixture(t),path=join(app,"../Song with #.als"),calls=[];
  await writeFile(path,"Set");
  const canonical=await realpath(path),{pathToFileURL}=await import("node:url");
  let observed={documentURL:pathToFileURL(canonical).href,saveEnabled:false,saveAsEnabled:true};
  const host=new MacLiveSetHost({platform:"darwin",run:async(command,args)=>{calls.push([command,args]);return {stdout:JSON.stringify(observed)};}});
  host.runningProcesses=async()=>[{pid:42,path:app+"/Contents/MacOS/Live"}];
  assert.equal((await host.observeSaveState(app)).status,"clean");
  assert.equal((await host.observeSaveState(app)).path,canonical);
  observed.saveEnabled=true;assert.equal((await host.observeSaveState(app)).status,"dirty");
  observed.saveEnabled=null;assert.equal((await host.observeSaveState(app)).status,"unavailable");
  observed={...observed,saveEnabled:false,documentURL:"https://example.com/Song.als"};
  assert.equal((await host.observeSaveState(app)).status,"unavailable");
  host.runningProcesses=async()=>[{pid:42,path:"/Other.app/Contents/MacOS/Live"}];
  const count=calls.length;assert.equal((await host.observeSaveState(app)).status,"unavailable");assert.equal(calls.length,count);
  assert.ok(calls.every(([command])=>command==="/usr/bin/osascript"));
});

test("Save As guards the exact process and binds the prepared window before pressing Save", async t => {
  const app = await saveAppFixture(t), calls = [];
  const host = new MacLiveSetHost({ platform: "darwin", run: async (command, args) => {
    calls.push([command, args]);
    if(command!=="/usr/bin/osascript")return {stdout:""};
    if(focusing(args))return {stdout:JSON.stringify({focused:true})};
    return { stdout: JSON.stringify(JSON.parse(args.at(-1)).action==="prepare" ? { prepared: true, windowId: 123, purpose: "Save Live Set As:", panelState:{name:"Original.als",folder:"work"} } : JSON.parse(args.at(-1)).action==="cancel" ? {cancelled:true,savePressed:false,windowId:123} : {savePressed:true}) };
  } });
  host.runningProcesses = async () => [{ pid: 42, path: app + "/Contents/MacOS/Live" }];
  const destination = { name: "It's a $song.als", parent: { path: "/tmp" }, path: "/tmp/It's a $song.als" };
  await host.saveAs(app, destination, { beforeSave: async () => { calls.push(["revalidate"]); } });
  const scriptCalls = calls.filter(([command, args]) => command === "/usr/bin/osascript" && !focusing(args));
  assert.deepEqual(scriptCalls.map(([,args]) => JSON.parse(args.at(-1)).action), ["prepare", "commit"]);
  assert.equal(JSON.parse(scriptCalls[0][1].at(-1)).name, destination.name);
  assert.equal(JSON.parse(scriptCalls[1][1].at(-1)).windowId, 123);
  assert.equal(JSON.parse(scriptCalls[1][1].at(-1)).purpose, "Save Live Set As:");
  assert.ok(calls.findIndex(([command]) => command === "revalidate") > calls.indexOf(scriptCalls[0]));
  calls.length = 0;
  await assert.rejects(host.saveAs(app, destination, { beforeSave: async () => { throw Error("Set changed"); } }), /Set changed/);
  assert.equal(calls.filter(([command, args]) => command === "/usr/bin/osascript" && !focusing(args)).length, 2);
  host.runningProcesses = async () => [{ pid: 43, path: "/Other.app/Contents/MacOS/Live" }];
  await assert.rejects(host.saveAs(app, destination), /exactly one/);
});

test("Save As resolves a configured app symlink before comparison and dispatch", async t => {
  const app = await saveAppFixture(t), alias = join(app, "../Alias.app"), calls = [];
  await symlink(app, alias);
  const host = new MacLiveSetHost({ platform: "darwin", run: async (command,args) => {
    calls.push([command,args]);if(command!=="/usr/bin/osascript")return {stdout:""};
    if(focusing(args))return {stdout:JSON.stringify({focused:true})};
    return { stdout: JSON.stringify(JSON.parse(args.at(-1)).action==="prepare" ? { prepared: true, windowId: 123, purpose: "Save Live Set As:", panelState:{name:"Original.als",folder:"work"} } : JSON.parse(args.at(-1)).action==="cancel" ? {cancelled:true,savePressed:false,windowId:123} : {savePressed:true}) };
  } });
  host.runningProcesses = async () => [{ pid: 42, path: app + "/Contents/MacOS/Live" }];
  await host.saveAs(alias, { name: "Working.als", parent: { path: "/tmp" } }, { beforeSave: async () => {} });
  assert.ok(!calls.some(([command, args]) => command === "/usr/bin/osascript" && focusing(args)));
  assert.deepEqual(calls.filter(([command, args]) => command === "/usr/bin/osascript").map(([, args]) => JSON.parse(args.at(-1)).action), ["prepare", "commit"]);
});

test("Save As preserves the native refusal reason instead of a truncated command line", async t => {
  const app = await saveAppFixture(t);
  const host = new MacLiveSetHost({ platform: "darwin", run: async (command, args) => {
    if (command === "/usr/bin/osascript" && focusing(args)) return { stdout: JSON.stringify({ focused: true }) };
    if (command === "/usr/bin/osascript") throw Object.assign(Error("long command"), { stderr: "execution error: existing Live dialog" });
  } });
  host.runningProcesses = async () => [{ pid: 42, path: app + "/Contents/MacOS/Live" }];
  await assert.rejects(host.saveAs(app, { parent: { path: "/tmp" }, name: "New.als" }, { beforeSave: async () => {} }), /existing Live dialog/);
});

test("Save As reports a refused preparation that closed its own panel",async t=>{
  const app=await saveAppFixture(t),calls=[];
  const host=new MacLiveSetHost({platform:"darwin",run:async(command,args)=>{
    if(command!=="/usr/bin/osascript")return {stdout:""};
    if(focusing(args))return {stdout:JSON.stringify({focused:true})};
    calls.push(JSON.parse(args.at(-1)).action);
    return {stdout:JSON.stringify({prepared:false,error:"Native Save window identity is unavailable or ambiguous",recovery:{status:"cancelled",savePressed:false}})};
  }});
  host.runningProcesses=async()=>[{pid:42,path:app+"/Contents/MacOS/Live"}];
  await assert.rejects(host.saveAs(app,{name:"New.als",parent:{path:"/tmp/work"}},{beforeSave:async()=>{}}),error=>{
    assert.match(error.message,/identity/);assert.deepEqual(error.saveAsRecovery,{status:"cancelled",savePressed:false});return true;
  });
  assert.deepEqual(calls,["prepare"]);
});

test("Save As commits the panel it bound without raising Live",async t=>{
  const app=await saveAppFixture(t),sent=[];
  const host=new MacLiveSetHost({platform:"darwin",run:async(command,args)=>{
    if(command!=="/usr/bin/osascript"){sent.push(command);return {stdout:""};}
    const input=JSON.parse(args.at(-1));
    sent.push(input.action);
    return {stdout:JSON.stringify(input.action==="prepare"?{prepared:true,windowId:123,purpose:"Save Live Set As:",panelState:{name:"Original.als",folder:"work"}}:{savePressed:true})};
  }});
  host.runningProcesses=async()=>[{pid:42,path:app+"/Contents/MacOS/Live"}];
  await host.saveAs(app,{name:"New.als",parent:{path:"/tmp/work"}},{beforeSave:async()=>{}});
  assert.deepEqual(sent,["prepare","commit"]);
});

test("Save As cancels its prepared panel after revalidation or cancellation failure",async t=>{
  const app=await saveAppFixture(t),controller=new AbortController(),calls=[];
  const host=new MacLiveSetHost({platform:"darwin",run:async(command,args,options)=>{
    if(command!=="/usr/bin/osascript")return {stdout:""};
    if(focusing(args))return {stdout:JSON.stringify({focused:true})};
    const input=JSON.parse(args.at(-1));calls.push({input,signal:options.signal});
    return {stdout:JSON.stringify(input.action==="prepare"
      ?{prepared:true,windowId:123,purpose:"Save Live Set As:",panelState:{name:"Original.als",folder:"work"}}
      :{cancelled:true,savePressed:false,windowId:123})};
  }});
  host.runningProcesses=async()=>[{pid:42,path:app+"/Contents/MacOS/Live"}];
  await assert.rejects(host.saveAs(app,{name:"New.als",parent:{path:"/tmp/work"}},{signal:controller.signal,
    beforeSave:async()=>{controller.abort();controller.signal.throwIfAborted();}}),error=>{
    assert.equal(error.name,"AbortError");assert.equal(error.saveAsRecovery.status,"cancelled");return true;
  });
  assert.deepEqual(calls.map(c=>c.input.action),["prepare","cancel"]);
  assert.equal(calls[1].input.windowId,123);assert.deepEqual(calls[1].input.panelState,{name:"Original.als",folder:"work"});
  assert.ok(!calls[1].signal?.aborted);
});

test("Save As preserves revalidation errors when cleanup fails and leaves unknown commit outcomes alone",async t=>{
  const app=await saveAppFixture(t);
  for(const phase of ["revalidation","commit"]){
    const calls=[],host=new MacLiveSetHost({platform:"darwin",run:async(command,args)=>{
      if(command!=="/usr/bin/osascript")return {stdout:""};
      if(focusing(args))return {stdout:JSON.stringify({focused:true})};
      const {action}=JSON.parse(args.at(-1));calls.push(action);
      if(action!=="prepare")throw Error(action==="cancel"?"panel replaced":"reply lost");
      return {stdout:JSON.stringify({prepared:true,windowId:123,purpose:"Save Live Set As:",panelState:{name:"Original.als",folder:"work"}})};
    }});
    host.runningProcesses=async()=>[{pid:42,path:app+"/Contents/MacOS/Live"}];
    await assert.rejects(host.saveAs(app,{name:"New.als",parent:{path:"/tmp/work"}},{beforeSave:async()=>{
      if(phase==="revalidation")throw Error("Set changed");
    }}),error=>{
      assert.match(error.message,phase==="revalidation"?/Set changed/:/reply lost/);
      assert.equal(error.saveAsRecovery.status,"unavailable");return true;
    });
    assert.deepEqual(calls,phase==="revalidation"?["prepare","cancel"]:["prepare","commit"]);
  }
});
