// Minefox native controls v1. This runs only in the trusted browser window.
(() => {
  if (window.Minefox) return;
  const PREF = "minefox.memorySaver.enabled";
  let sessionStore;
  const sessions = () => sessionStore ||= ChromeUtils.importESModule("moz-src:///browser/components/sessionstore/SessionStore.sys.mjs").SessionStore;
  const protectedForm = value => {
    if (!value || typeof value !== "object") return false;
    if ((value.id && Object.keys(value.id).length) || (value.xpath && Object.keys(value.xpath).length)) return true;
    return Array.isArray(value.children) && value.children.some(protectedForm);
  };
  const state = window.Minefox = {
    ready: false,
    identity: { appUserModelId: "Minefox.Desktop", applied: false },
    lastPause: { paused: 0, protected: 0 },
    async suspendIdleTabs({ minimumAgeMs = 5 * 60 * 1000 } = {}) {
      if (state.busy) return { paused: 0, protected: 0, reason: "busy" };
      state.busy = true;
      const result = { paused: 0, protected: 0 };
      try {
        const { TabUnloader } = ChromeUtils.importESModule("moz-src:///browser/components/tabbrowser/TabUnloader.sys.mjs");
        const { Downloads } = ChromeUtils.importESModule("resource://gre/modules/Downloads.sys.mjs");
        const downloads = await (await Downloads.getList(Downloads.ALL)).getAll();
        if (downloads.some(item => !item.stopped)) return { ...result, reason: "download" };
        const candidates = await TabUnloader.getSortedTabs(Math.max(0, minimumAgeMs));
        for (const info of candidates) {
          const tab = info.tab;
          if (info.gBrowser !== gBrowser) continue;
          const kept = sessions().getCustomTabValue(tab, "minefox.keepAwake") === "true";
          if (!TabUnloader.isDiscardable(info) || tab.selected || tab.pinned || tab.closing ||
              tab.hasAttribute("busy") || tab.hasAttribute("pending") || kept ||
              !/^https?:/.test(tab.linkedBrowser.currentURI?.spec || "")) {
            result.protected++; continue;
          }
          await gBrowser.prepareDiscardBrowser(tab);
          const saved = JSON.parse(sessions().getTabState(tab));
          if (protectedForm(saved.formdata)) { result.protected++; continue; }
          const { webrtcUI } = ChromeUtils.importESModule("resource:///modules/webrtcUI.sys.mjs");
          const browser = tab.linkedBrowser;
          if (webrtcUI.browserHasStreams(browser) || browser.browsingContext?.currentWindowGlobal?.hasActivePeerConnections()) {
            result.protected++; continue;
          }
          // Recheck after the asynchronous state flush. Never force a discard:
          // Gecko still protects beforeunload handlers and modal dialogs.
          if (tab.selected || tab.pinned || tab.soundPlaying || tab.pictureinpicture || tab.hasAttribute("busy")) {
            result.protected++; continue;
          }
          if (gBrowser.discardBrowser(tab, { renderDiscarded: true })) result.paused++;
          else result.protected++;
        }
        state.lastPause = result;
        if(result.paused && state.reclaimMemory)await state.reclaimMemory();
        return result;
      } finally { state.busy = false; }
    },
    async checkUpdates() {
      const label = document.getElementById("minefox-update-status");
      label.textContent = "Checking Mozilla security releases…";
      try {
        const response = await fetch("https://product-details.mozilla.org/1.0/firefox_versions.json", {
          credentials: "omit", cache: "no-store", redirect: "error", signal: AbortSignal.timeout(10000),
        });
        if (!response.ok) throw new Error("release service unavailable");
        const latest = (await response.json()).LATEST_FIREFOX_VERSION;
        if (!/^\d+(?:\.\d+){1,3}$/.test(latest)) throw new Error("invalid version");
        const current = Services.appinfo.platformVersion;
        const newer = Services.vc.compare(latest, current) > 0;
        label.textContent = newer ? `Gecko ${latest} is available. Update the Minefox package.` : `Gecko ${current} is up to date.`;
        return { current, latest, newer };
      } catch {
        label.textContent = "Could not check. Try again when you are online.";
        return { error: true };
      }
    },
  };

  function initialize() {
    if (state.ready || window.closed) return;
    if (Services.prefs.getIntPref("minefox.settings.version", 0) < 15) {
      // Apply the requested new defaults once to profiles imported from Waterfox.
      // Later user choices remain intact. Never delete browsing data.
      for (const [name, value] of Object.entries({
        "browser.contentblocking.category": "strict",
        "intl.locale.requested": "en-US",
        "browser.search.suggest.enabled": false,
        "browser.urlbar.suggest.searches": false,
        "privacy.globalprivacycontrol.enabled": true,
        "dom.security.https_only_mode": true,
        "browser.safebrowsing.malware.enabled": true,
        "browser.safebrowsing.phishing.enabled": true,
        "browser.safebrowsing.downloads.enabled": true,
        "browser.sessionstore.restore_on_demand": true,
        "browser.sessionstore.restore_pinned_tabs_on_demand": true,
        "dom.ipc.processPrelaunch.enabled": false,
      })) {
        if (typeof value === "boolean") Services.prefs.setBoolPref(name, value);
        else Services.prefs.setStringPref(name, value);
      }
      Services.prefs.setIntPref("minefox.settings.version", 15);
    }
    try {
      if (Services.appinfo.OS === "WINNT" && !Services.appinfo.isHeadless) {
        const privateWindow = ChromeUtils.importESModule("resource://gre/modules/PrivateBrowsingUtils.sys.mjs").PrivateBrowsingUtils.isWindowPrivate(window);
        if (privateWindow) state.identity.appUserModelId += ".Private";
        const taskbar = Cc["@mozilla.org/windows-taskbar;1"].getService(Ci.nsIWinTaskbar);
        if (taskbar.available) {
          taskbar.setGroupIdForWindow(window, state.identity.appUserModelId);
          state.identity.applied = true;
        }
      }
    } catch (error) { console.error("Minefox window identity:", error); }

    const create = (tag, attributes = {}) => {
      const node = document.createXULElement(tag);
      for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
      return node;
    };
    const html = (tag, attributes = {}) => {
      const node = document.createElementNS("http://www.w3.org/1999/xhtml", tag);
      for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
      return node;
    };
    const panel = html("div", { id: "minefox-panel", popover: "auto", role: "dialog", "aria-label": "Minefox", tabindex: "-1" });
    const body = html("div", { id: "minefox-panel-body" });
    const title = html("h2", { class: "minefox-panel-title" }); title.textContent = "Minefox"; body.append(title);
    const automatic = html("input", { id: "minefox-memory-saver", type: "checkbox" });
    automatic.addEventListener("change", () => Services.prefs.setBoolPref(PREF, automatic.checked));
    const automaticLabel = html("label"); automaticLabel.append(automatic, "Pause idle tabs after 5 minutes"); body.append(automaticLabel);
    const status = html("p", { id: "minefox-memory-status" });
    body.append(status);
    const button = (label, action, id) => {
      const item = html("button", { type: "button", ...(id ? { id } : {}) }); item.textContent = label;
      item.addEventListener("click", action); body.append(item); return item;
    };
    button("Pause background tabs now", async () => {
      const result = await state.suspendIdleTabs({ minimumAgeMs: 0 });
      status.textContent = result.reason === "download" ? "Downloads are active. Tabs stay awake." : `${result.paused} tabs paused. Switch to a tab to resume it.`;
    }, "minefox-pause-now");
    const compact = html("input", { id: "minefox-compact", type: "checkbox" });
    compact.addEventListener("change", () => Services.prefs.setIntPref("browser.uidensity", compact.checked ? 1 : 0));
    const compactLabel = html("label"); compactLabel.append(compact, "Compact interface"); body.append(compactLabel);
    button("Privacy and security settings", () => { panel.hidePopover(); openTrustedLinkIn("about:preferences#privacy", "tab"); });
    button("Import from Waterfox", () => {
      const file = Services.dirsvc.get("GreD", Ci.nsIFile).parent;
      file.append("Minefox.exe");
      const process = Cc["@mozilla.org/process/util;1"].createInstance(Ci.nsIProcess);
      process.init(file); process.runwAsync(["--import-waterfox"], 1, null, false);
      panel.hidePopover();
    });
    body.append(html("hr"));
    button("Check security updates", () => state.checkUpdates(), "minefox-check-updates");
    const updateStatus = html("p", { id: "minefox-update-status" });
    updateStatus.textContent = `Gecko ${Services.appinfo.platformVersion}`;
    body.append(updateStatus); panel.append(body); document.documentElement.append(panel);
    const toolbar = create("toolbarbutton", { id: "minefox-button", class: "toolbarbutton-1", label: "Minefox", tooltiptext: "Minefox controls", image: "chrome://branding/content/icon32.png" });
    toolbar.addEventListener("command", () => {
      if (panel.matches(":popover-open")) { panel.hidePopover(); return; }
      const rect = toolbar.getBoundingClientRect();
      panel.style.top = `${rect.bottom + 8}px`;
      panel.style.right = `${Math.max(12, window.innerWidth - rect.right)}px`;
      panel.showPopover(); panel.focus();
    });
    const menuButton = document.getElementById("PanelUI-button"); menuButton.before(toolbar);
    panel.addEventListener("beforetoggle", () => {
      automatic.checked = Services.prefs.getBoolPref(PREF, true);
      compact.checked = Services.prefs.getIntPref("browser.uidensity", 0) === 1;
      status.textContent = "Active tabs, media, downloads and filled forms stay awake.";
    });
    const context = document.getElementById("tabContextMenu");
    const keep = create("menuitem", { id: "minefox-keep-awake", type: "checkbox", label: "Keep this tab awake" });
    keep.addEventListener("command", () => {
      const tab = window.TabContextMenu.contextTab;
      sessions().setCustomTabValue(tab, "minefox.keepAwake", String(keep.getAttribute("checked") === "true"));
    });
    context.append(create("menuseparator"), keep);
    context.addEventListener("popupshowing", () => {
      const tab = window.TabContextMenu.contextTab;
      keep.setAttribute("checked", String(sessions().getCustomTabValue(tab, "minefox.keepAwake") === "true"));
    });
    const timer = window.setInterval(() => {
      if (Services.prefs.getBoolPref(PREF, true)) state.suspendIdleTabs().catch(error => console.error("Minefox memory saver:", error));
    }, 60 * 1000);
    window.addEventListener("unload", () => window.clearInterval(timer), { once: true });
    state.ready = true;
  }
  if (window.gBrowserInit?.delayedStartupFinished) initialize();
  else {
    const observer = (subject, topic) => {
      if (subject !== window) return;
      Services.obs.removeObserver(observer, topic); initialize();
    };
    Services.obs.addObserver(observer, "browser-delayed-startup-finished");
    window.addEventListener("unload", () => { try { Services.obs.removeObserver(observer, "browser-delayed-startup-finished"); } catch {} }, { once: true });
  }
})();
