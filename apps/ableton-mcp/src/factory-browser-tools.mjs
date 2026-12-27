import { confirmedMutation, consumeConfirmation, issueGuarded, observeDevice, requireExpectedState } from "./tool-write-helpers.mjs";
import { browserMetadataIdentity, browserMetadataLibrary, canonicalLocalSpliceMetadataItem } from "./browser-metadata-access.mjs";
import { getProductionCapabilities } from "./production-capabilities.mjs";
import { assertExpectedState } from "./bridge-protocol.mjs";
import { browseLocalSpliceDirectory, listConfiguredSpliceRoots, observeLocalSpliceSample, searchLocalSpliceSamples } from "./splice-local-search.mjs";
import { hashPlan } from "./confirmation-store.mjs";
import { getFactoryDeviceProfile, groupDeviceParameters, listFactoryDeviceProfiles } from "./factory-device-knowledge.mjs";
import { getPluginIntegrationProfile } from "./plugin-integrations.mjs";
import { LIVE_BROWSER_ROOTS } from "./browser-roots.mjs";

const BROWSER_ROOTS = new Set(LIVE_BROWSER_ROOTS);

function normalizeBrowserPath(args) {
  if (!BROWSER_ROOTS.has(args.root)) throw new Error(`unknown Live browser root ${args.root}`);
  if (args.path !== undefined && !Array.isArray(args.path)) throw new Error("path must be an array");
  const path = args.path || [];
  if (path.some((part) => typeof part !== "string" || !part.trim())) throw new Error("path entries must be non-empty strings");
  return { root: args.root, path: path.map((part) => part.trim()) };
}

function normalizeBrowserPage(args) {
  const path = normalizeBrowserPath(args);
  if (args.offset === undefined && args.limit === undefined) return path;
  const offset = args.offset ?? 0;
  if (!Number.isInteger(offset) || offset < 0) throw new Error("offset must be a non-negative integer");
  if (!Number.isInteger(args.limit) || args.limit < 1 || args.limit > 200) {
    throw new Error("limit must be an integer from 1 to 200 when paging");
  }
  return { ...path, offset, limit: args.limit };
}

function normalizeBrowserSearch(args) {
  const browserPath = normalizeBrowserPath(args);
  if (typeof args.query !== "string" || !args.query.trim()) throw new Error("query must be a non-empty string");
  const maxDepth = args.maxDepth ?? 6;
  const limit = args.limit ?? 50;
  if (!Number.isInteger(maxDepth) || maxDepth < 1 || maxDepth > 16) throw new Error("maxDepth must be an integer from 1 to 16");
  if (!Number.isInteger(limit) || limit < 1 || limit > 200) throw new Error("limit must be an integer from 1 to 200");
  return { ...browserPath, query: args.query.trim(), maxDepth, limit };
}

async function loadBrowserItem(ctx, method, args) {
  requireExpectedState(args);
  const browserPath = normalizeBrowserPath(args);
  if (!browserPath.path.length) throw new Error("Live browser item is not loadable");
  const observed = await ctx.bridge.request("list_devices", { trackId: args.trackId });
  assertExpectedState(args, observed);
  const clips = /^track-\d+$/.test(args.trackId)
    ? await ctx.bridge.request("list_clips", { trackId: args.trackId }) : null;
  if (clips) assertExpectedState(args, clips);
  const beforeClipTopology = clips?.clips.map(({ id, hasClip, name }) => ({ id, hasClip, name })) ?? null;
  const listMethod = method === "load_browser_item" ? "get_browser_items" : "get_factory_browser_items";
  const listing = await ctx.bridge.request(listMethod, browserPath);
  if (!listing.item.loadable) throw new Error(`Live browser item ${listing.item.name} is not loadable`);
  const beforeLoadContext=await ctx.bridge.request("get_browser_load_context",{trackId:args.trackId,...browserPath});
  assertExpectedState(args,beforeLoadContext);
  if(hashPlan(beforeLoadContext.item)!==hashPlan(listing.item))throw new Error("native browser item changed while planning");
  return confirmedMutation(ctx.bridge, ctx.confirmations, {
    method, trackId: args.trackId,
    expectedStateVersion: args.expectedStateVersion,
    root: browserPath.root, path: browserPath.path, item: listing.item,
    beforeClipTopology, beforeLoadContext,
    loadBehavior: {
      mayCreateTracks:true,
      mayReplaceExistingDevices: observed.devices.length > 0,
      existingDeviceIds: observed.devices.map(({ id }) => id),
      warning: "Live browser loading may replace an existing instrument or rack, insert or replace a Session clip, or create tracks/scenes. MIDI files may create separate tracks instead of filling the selected destination. Inspect before, beforeClipTopology and beforeLoadContext; resolve returned trackEffect identities before further edits. Preserve uncertain imports and never replay automatically."
    },
    before: observed
  }, args);
}

const TOOLS = new Set([
  "list_factory_device_profiles",
  "get_factory_coverage",
  "search_browser_roots",
  "get_browser_items",
  "get_factory_browser_items",
  "search_browser_items",
  "get_plugin_integration_context",
  "get_factory_device_context",
  "get_automation_capabilities",
  "load_browser_item",
  "load_factory_browser_item",
]);

export function isFactoryBrowserTool(name) {
  return TOOLS.has(name);
}

export async function callFactoryBrowserTool(ctx, name, args) {
  if (name === "list_factory_device_profiles") return { profiles: listFactoryDeviceProfiles() }
  if (name === "get_factory_coverage") {
    const roots = {};
    for (const root of ["instruments", "audio_effects", "midi_effects"]) {
      const children = [];
      let offset = 0;
      let stateVersion;
      let observed;
      do {
        observed = await ctx.bridge.request("get_factory_browser_items", { root, offset, limit: 200 });
        if (observed.root !== root || !Array.isArray(observed.children) ||
            (stateVersion !== undefined && observed.stateVersion !== stateVersion))
          throw new Error("invalid or changed factory browser observation");
        stateVersion = observed.stateVersion;
        children.push(...observed.children);
        if (observed.nextOffset != null &&
            (!Number.isInteger(observed.nextOffset) || observed.nextOffset <= offset || observed.nextOffset !== children.length))
          throw new Error("invalid factory browser pagination");
        offset = observed.nextOffset;
      } while (offset != null);
      if (Number.isInteger(observed.totalChildren) && children.length !== observed.totalChildren)
        throw new Error("incomplete factory browser pagination");
      const profiledByName = [], missingProfiles = [];
      for (const item of children.filter(item => item.loadable)) {
        const profile = getFactoryDeviceProfile({ name: item.name });
        const record = { name: item.name, uri: item.uri, path: [item.name] };
        if (profile) profiledByName.push({ ...record, profileId: profile.id });
        else missingProfiles.push(record);
      }
      roots[root] = { stateVersion: observed.stateVersion, loadableCount: profiledByName.length + missingProfiles.length, profiledByName, missingProfiles };
    }
    return { roots, deepIntegrationVerified: false,
      limitation: "Paged top-level factory browser observations, not an atomic inventory or exhaustive preset/Pack/third-party catalog. Profile matches use browser names; verify native class identity and actual controls after loading. A profile or loadable item does not prove save/recall, modulation, signal flow, or complete device integration." };
  }
  if (name === "search_browser_roots") {
    if (typeof args.query !== "string" || !args.query.trim()) throw new Error("query must be a non-empty string");
    if (args.includeMetadata !== undefined && typeof args.includeMetadata !== "boolean") throw new Error("includeMetadata must be boolean");
    const maxDepth = args.maxDepth ?? 6;
    const limit = args.limit ?? 50;
    const maxVisited = args.maxVisited ?? 10000;
    if (!Number.isInteger(maxDepth) || maxDepth < 1 || maxDepth > 16) throw new Error("maxDepth must be an integer from 1 to 16");
    if (!Number.isInteger(limit) || limit < 1 || limit > 200) throw new Error("limit must be an integer from 1 to 200");
    if (!Number.isInteger(maxVisited) || maxVisited < 1 || maxVisited > 50000) throw new Error("maxVisited must be an integer from 1 to 50000");
    if (args.roots !== undefined && (!Array.isArray(args.roots) || !args.roots.length ||
        args.roots.some((root) => typeof root !== "string") || new Set(args.roots).size !== args.roots.length)) {
      throw new Error("roots must be a non-empty array of unique browser root names");
    }
    const observed = await ctx.bridge.request(name, { ...(args.roots === undefined ? {} : { roots: args.roots }),
      query: args.query.trim(), maxDepth, limit, maxVisited });
    if (!args.includeMetadata) return observed;
    const library = browserMetadataLibrary(ctx);
    const spliceRoots = await listConfiguredSpliceRoots(ctx.spliceRoots);
    return { ...observed, results: await Promise.all(observed.results.map(async (item) => ({ ...item,
      metadata: typeof item.uri === "string" && item.uri ? library.get(await browserMetadataIdentity(ctx, item, spliceRoots)) : null }))),
      metadataSource: "private_mcp", nativeLiveCollectionsModified: false };
  }
  if (name === "get_browser_items" || name === "get_factory_browser_items") {
    if (args.includeMetadata !== undefined && typeof args.includeMetadata !== "boolean") throw new Error("includeMetadata must be boolean");
    const request = normalizeBrowserPage(args);
    const observed = await ctx.bridge.request(name, request);
    if (!args.includeMetadata) return observed;
    if (observed.root !== request.root || JSON.stringify(observed.path) !== JSON.stringify(request.path) ||
        !Array.isArray(observed.children)) throw new Error("invalid browser page observation");
    const library = browserMetadataLibrary(ctx);
    const spliceRoots = await listConfiguredSpliceRoots(ctx.spliceRoots);
    return { ...observed, children: await Promise.all(observed.children.map(async child => ({ ...child,
      metadata: typeof child.uri === "string" && child.uri && typeof child.name === "string" && child.name
        ? library.get(await browserMetadataIdentity(ctx, { root: request.root, path: [...request.path, child.name], uri: child.uri }, spliceRoots)) : null }))),
      metadataSource: "private_mcp", nativeLiveCollectionsModified: false };
  }
  if (name === "search_browser_items") {
    if (args.includeMetadata !== undefined && typeof args.includeMetadata !== "boolean") throw new Error("includeMetadata must be boolean");
    const observed = await ctx.bridge.request(name, normalizeBrowserSearch(args));
    if (!args.includeMetadata) return observed;
    if (observed.root !== args.root || !Array.isArray(observed.results)) throw new Error("invalid browser search observation");
    const library = browserMetadataLibrary(ctx);
    const spliceRoots = await listConfiguredSpliceRoots(ctx.spliceRoots);
    return { ...observed, results: await Promise.all(observed.results.map(async item => ({ ...item,
      metadata: typeof item.uri === "string" && item.uri ? library.get(await browserMetadataIdentity(ctx, { ...item, root: observed.root }, spliceRoots)) : null }))),
      metadataSource: "private_mcp", nativeLiveCollectionsModified: false };
  }
  if (name === "get_plugin_integration_context") {
    const identity = await observeDevice(ctx.bridge, args);
    const { device } = identity;
    const profile = getPluginIntegrationProfile(device);
    if (!profile) throw new Error("loaded device is not a supported third-party plug-in integration");
    const requests = [
      { method: "list_device_parameters", params: args },
      { method: "search_browser_items", params: {
        root: "plugins", path: [], query: profile.browserQuery, maxDepth: 6, limit: 50
      } }
    ];
    const observations = [];
    if (typeof ctx.bridge.requestMany === "function") {
      observations.push(...await ctx.bridge.requestMany(requests));
    } else {
      for (const { method, params } of requests) observations.push(await ctx.bridge.request(method, params));
    }
    const [observed, browser] = observations;
    if (observed.stateVersion !== identity.stateVersion || browser.stateVersion !== identity.stateVersion)
      throw new Error("plugin integration context changed between reads");
    if (observed.trackId !== args.trackId || observed.deviceId !== args.deviceId)
      throw new Error("plugin integration parameter identity does not match requested device");
    const aliases = new Set(profile.aliases.map(alias => alias.toLowerCase()));
    const installedVariants = (browser.results || [])
      .filter(item => item.loadable && aliases.has((item.name || "").toLowerCase()))
      .map(item => ({ format: item.path?.[0] || "unknown",
        vendor: item.path?.length > 2 ? item.path[1] : null,
        name: item.name, path: item.path, uri: item.uri }))
      .sort((left, right) => left.format.localeCompare(right.format));
    const configuredControls = observed.parameters.filter(parameter =>
      (parameter.originalName || parameter.name || "").trim().toLowerCase() !== "device on");
    const writableControls = configuredControls.filter(parameter => parameter.enabled !== false);
    const catalogProduct = ctx.catalog.products().find(product => product.productSlug === profile.productSlug);
    const stateCounts = catalogProduct ? ctx.catalog.productStateCounts(profile.productSlug) : null;
    return {
      stateVersion: observed.stateVersion, trackId: args.trackId, device, profile,
      presetNavigation: profile.presetNavigation,
      installedVariants,
      recommendedVariant: installedVariants.find(variant => variant.format === profile.preferredFormat) || null,
      parameterExposure: {
        total: observed.parameters.length,
        configuredControlIds: configuredControls.map(parameter => parameter.id),
        writableControlIds: writableControls.map(parameter => parameter.id),
        configureInLiveRequired: configuredControls.length === 0,
        hiddenPluginStateReadable: false
      },
      nksCatalog: { configured: Boolean(catalogProduct), productSlug: profile.productSlug,
        presetCount: catalogProduct?.count || 0, stateCounts,
        validatedRecordCount: stateCounts ? stateCounts.validated || 0 : null },
      livePresetWorkflow: {
        save: { surface: "Live UI", action: "Save Preset", mcpAvailable: true, tool: "save_native_device_preset", platform: "macOS English Live 12" },
        discover: { tool: "search_browser_items", root: "user_library" },
        load: { tool: "load_browser_item", useReturnedPath: true, stagingTrackRecommended: true },
        verify: { tool: "list_devices", scope: "loaded device identity and exposed parameters only",
          hiddenPluginStateReadable: false }
      },
      capabilities: {
        parameterRead: true, parameterWrite: writableControls.length > 0,
        hiddenStateRead: false, nativePresetRecall: false,
        liveUserLibraryPresetLoad: true,
        nksCatalogSearch: Boolean(catalogProduct)
      },
      limitations: [
        "Live exposes only parameters configured for this plug-in; hidden plug-in state is not readable.",
        "Installed browser variants do not prove cross-format preset compatibility or native preset recall.",
        "Catalog presetCount includes discovered source inventory. Validated lifecycle records do not prove current NKS file availability."
      ]
    };
  }
  if (name === "get_factory_device_context") {
    let identity, observed;
    if (typeof ctx.bridge.requestMany === "function") {
      const nested = typeof args.deviceId === "string" && args.deviceId.includes("/");
      const observations = await ctx.bridge.requestMany([
        { method: nested ? "get_device_hierarchy" : "list_devices",
          params: nested ? { trackId: args.trackId, deviceId: args.deviceId } : { trackId: args.trackId } },
        { method: "list_device_parameters", params: args }
      ]);
      if (!Array.isArray(observations) || observations.length !== 2 || observations.some(value => !value))
        throw new Error("incomplete device context batch");
      identity = await observeDevice(ctx.bridge, args, observations[0]);
      observed = observations[1];
    } else {
      identity = await observeDevice(ctx.bridge, args);
      observed = await ctx.bridge.request("list_device_parameters", args);
    }
    const { device } = identity;
    const profile = getFactoryDeviceProfile(device);
    if (observed.stateVersion !== identity.stateVersion)
      throw new Error("device context changed between reads");
    let scaleLink;
    if (profile?.id === "auto-shift") {
      const song = await ctx.bridge.request("get_song_musical_context", {});
      if (song.stateVersion !== identity.stateVersion)
        throw new Error("device context changed between reads");
      const control = name => {
        const parameter = observed.parameters.find(item => (item.originalName || item.name) === name);
        return parameter ? { id: parameter.id, value: parameter.value,
          displayValue: parameter.displayValue, enabled: parameter.enabled } : null;
      };
      const scaleAware = control("Scale Aware");
      const linkedToSong = scaleAware?.displayValue === "On" && song.key?.scaleMode === true;
      scaleLink = {
        songKey: song.key ?? null, scaleAware,
        manualRoot: control("Root"), manualScale: control("Scale"),
        effectiveScaleSource: linkedToSong ? "song-key" : scaleAware?.displayValue === "Off" ? "manual" : "unresolved",
        limitation: "Song key linkage and exposed controls only; disabled manual Root/Scale readbacks do not identify the active correction scale or prove audible pitch correction."
      };
    }
    const parameterGroups = groupDeviceParameters(profile, observed.parameters);
    const unmappedIds = parameterGroups.other.map(parameter => parameter.id);
    const configuredPluginControls = device.className === "PluginDevice"
      ? observed.parameters.filter(parameter =>
          (parameter.originalName || parameter.name || "").trim().toLowerCase() !== "device on")
      : null;
    const maxForLiveControls = ["MxDeviceInstrument", "MxDeviceAudioEffect", "MxDeviceMidiEffect"].includes(device.className)
      ? observed.parameters.filter(parameter =>
          (parameter.originalName || parameter.name || "").trim().toLowerCase() !== "device on")
      : null;
    return {
      stateVersion: observed.stateVersion, trackId: args.trackId, device,
      profile: profile || null,
      ...(scaleLink ? { scaleLink } : {}),
      parameterGroups,
      parameterCoverage: { total: observed.parameters.length,
        mapped: observed.parameters.length - unmappedIds.length,
        unmapped: unmappedIds.length, unmappedIds },
      pluginExposure: configuredPluginControls === null ? null : {
        configuredControlIds: configuredPluginControls.map(parameter => parameter.id),
        writableControlIds: configuredPluginControls.filter(parameter => parameter.enabled !== false)
          .map(parameter => parameter.id),
        configureInLiveRequired: configuredPluginControls.length === 0,
        hiddenPluginStateReadable: false
      },
      maxForLiveExposure: maxForLiveControls === null ? null : {
        deviceKind: device.type, exposedControlIds: maxForLiveControls.map(parameter => parameter.id),
        writableControlIds: maxForLiveControls.filter(parameter => parameter.enabled !== false).map(parameter => parameter.id),
        nameAmbiguities: observed.nameAmbiguities ?? [],
        patchInternalsReadable: false, modulationTargetsReadable: false
      }
    };
  }
  if (name === "get_automation_capabilities") return getProductionCapabilities();
  if (name === "load_browser_item" || name === "load_factory_browser_item") return loadBrowserItem(ctx, name, args);
  throw new Error(`unknown tool ${name}`);
}
