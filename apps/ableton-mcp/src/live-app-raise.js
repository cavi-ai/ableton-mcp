// Bring the exact running Live app to the front of the current desktop. Inputs are data, never script source.
function run(argv) {
  ObjC.import("AppKit");ObjC.import("CoreGraphics");
  var input = JSON.parse(argv[0]);
  function requireLive() {
    var running = $.NSRunningApplication.runningApplicationWithProcessIdentifier(input.pid);
    if (running.isNil() || running.isTerminated || ObjC.unwrap(running.bundleIdentifier) !== "com.ableton.live" ||
        ObjC.unwrap(running.bundleURL.path) !== input.appPath)
      throw Error("Expected the exact running Live app");
  }
  requireLive();
  var events = Application("System Events");
  // NSWorkspace keeps the frontmost app this script read first; System Events reports the current one.
  function front() {
    try {
      var found = events.applicationProcesses.whose({ frontmost: true })();
      if (found.length !== 1) return null;
      return { pid: found[0].unixId(), name: found[0].name() || null, bundleIdentifier: found[0].bundleIdentifier() || null };
    } catch (error) {
      throw Error("Could not read the frontmost app from System Events: " + error.message);
    }
  }
  function shown() {
    return ObjC.deepUnwrap(ObjC.castRefToObject($.CGWindowListCopyWindowInfo(1, 0))).filter(function (window) {
      return window.kCGWindowOwnerPID === input.pid && window.kCGWindowLayer === 0 && window.kCGWindowIsOnscreen !== false;
    }).map(function (window) { return window.kCGWindowNumber; });
  }
  function state() {
    var app = front(), windows = shown();
    return { raised: !!(app && app.pid === input.pid && windows.length), frontmost: app, windowIds: windows };
  }
  // Activation leaves a minimized Live window in the Dock, so Live with no window on screen has its windows restored.
  function restore() {
    try {
      var found = events.applicationProcesses.whose({ unixId: input.pid })();
      if (found.length !== 1) return;
      found[0].windows().forEach(function (window) {
        var minimized = window.attributes.byName("AXMinimized");
        if (minimized.value() === true) minimized.value = false;
      });
    } catch (error) {
      throw Error("Could not restore Live's minimized window through System Events: " + error.message);
    }
  }
  var observed = state(), previous = observed.frontmost, activations = 0;
  // Address the activate Apple Event to the confirmed PID. This keeps the Space switch
  // without resolving the bundle again or launching Live if that process exits.
  if (input.action !== "observe") {
    var target = $.NSAppleEventDescriptor.descriptorWithProcessIdentifier(input.pid);
    for (var attempt = 0; attempt < 2 && !observed.raised; attempt++) {
      requireLive();
      if (!observed.windowIds.length) restore();
      var event = $.NSAppleEventDescriptor.appleEventWithEventClassEventIDTargetDescriptorReturnIDTransactionID(
        0x6d697363, 0x61637476, target, -1, 0); // 'misc' / 'actv'
      var failure = Ref();
      var reply = event.sendEventWithOptionsTimeoutError($.NSAppleEventSendDefaultOptions, 3, failure);
      if (reply.isNil()) {
        var reason = failure[0] && ObjC.unwrap(failure[0].localizedDescription);
        throw Error("Live activation event failed" + (reason ? ": " + reason : ""));
      }
      var errorCode = reply.paramDescriptorForKeyword(0x6572726e).int32Value; // 'errn'
      if (errorCode) throw Error("Live refused the activation event (" + errorCode + ")");
      activations++;
      for (var i = 0; i < 40 && !observed.raised; i++) { delay(0.05);observed = state(); }
    }
  }
  return JSON.stringify({ raised: observed.raised, activations: activations, previous: previous, frontmost: observed.frontmost, windowIds: observed.windowIds });
}
