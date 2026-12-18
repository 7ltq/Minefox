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
    async suspendIdleTabs({ minimumAgeMs = Math.max(1, Services.prefs.getIntPref("minefox.memorySaver.delayMinutes", 2)) * 60 * 1000 } = {}) {
      if (state.busy) return { paused: 0, protected: 0, reason: "busy" };
      state.busy = true;
      const result = { paused: 0, protected: 0 };
      try {
        // The global tab sorter and download service are unnecessary for
        // new tabs, protected tabs and windows without inactive web pages.
        const eligible = tab => !tab.selected && !tab.pinned && !tab.closing &&
          !tab.soundPlaying && !tab.pictureinpicture && !tab.hasAttribute("busy") &&
          !tab.hasAttribute("pending") && Date.now() - tab.lastAccessed >= minimumAgeMs &&
          /^https?:/.test(tab.linkedBrowser?.currentURI?.spec || "");
        if (gBrowser.tabs.length < 2 || !Array.prototype.some.call(gBrowser.tabs, eligible)) return result;
        const { TabUnloader } = ChromeUtils.importESModule("moz-src:///browser/components/tabbrowser/TabUnloader.sys.mjs");
        const { Downloads } = ChromeUtils.importESModule("resource://gre/modules/Downloads.sys.mjs");
        const downloads = await Downloads.getSummary(Downloads.ALL);
        if (!downloads.allHaveStopped) return { ...result, reason: "download" };
        const candidates = await TabUnloader.getSortedTabs(Math.max(0, minimumAgeMs));
        for (const info of candidates) {
          const tab = info.tab;
          if (info.gBrowser !== gBrowser) continue;
          if (!downloads.allHaveStopped || window.closed) break;
          const kept = () => sessions().getCustomTabValue(tab, "minefox.keepAwake") === "true";
          if (!TabUnloader.isDiscardable(info) || !eligible(tab) || kept()) {
            result.protected++; continue;
          }
          const browser = tab.linkedBrowser;
          const page = browser.browsingContext?.currentWindowGlobal;
          if (!page) { result.protected++; continue; }
          await gBrowser.prepareDiscardBrowser(tab);
          // Focus, navigation, downloads or media can change during the flush.
          if (window.closed || !downloads.allHaveStopped) break;
          if (!eligible(tab) || browser !== tab.linkedBrowser ||
              browser.browsingContext?.currentWindowGlobal !== page || kept()) {
            result.protected++; continue;
          }
          const { webrtcUI } = ChromeUtils.importESModule("resource:///modules/webrtcUI.sys.mjs");
          if (webrtcUI.browserHasStreams(browser) || page.hasActivePeerConnections() ||
              protectedForm(JSON.parse(sessions().getTabState(tab)).formdata)) {
            result.protected++; continue;
          }
          // Keep Gecko's beforeunload and modal dialog protections.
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
      label.setAttribute("label", "Checking Mozilla security releases…");
      try {
        const response = await fetch("https://product-details.mozilla.org/1.0/firefox_versions.json", {
          credentials: "omit", cache: "no-store", redirect: "error", signal: AbortSignal.timeout(10000),
        });
        if (!response.ok) throw new Error("release service unavailable");
        const latest = (await response.json()).LATEST_FIREFOX_VERSION;
        if (!/^\d+(?:\.\d+){1,3}$/.test(latest)) throw new Error("invalid version");
        const current = Services.appinfo.platformVersion;
        const newer = Services.vc.compare(latest, current) > 0;
        label.setAttribute("label", newer ? `Gecko ${latest} is available. Update the Minefox package.` : `Gecko ${current} is up to date.`);
        return { current, latest, newer };
      } catch {
        label.setAttribute("label", "Could not check. Try again when you are online.");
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
    if (Services.prefs.getIntPref("minefox.settings.version", 0) < 16) {
      // Respect an existing explicit choice, including in an imported profile.
      for (const [pref, value] of Object.entries({
        "minefox.memorySaver.delayMinutes": 2,
        "browser.sessionhistory.max_total_viewers": 2,
      })) {
        if (!Services.prefs.prefHasUserValue(pref) && !Services.prefs.prefIsLocked(pref)) Services.prefs.setIntPref(pref, value);
      }
      Services.prefs.setIntPref("minefox.settings.version", 16);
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
    const panel = create("panel", { id: "minefox-panel", type: "arrow", orient: "vertical" });
    const body = create("vbox", { class: "panel-subview-body" }); panel.append(body);
    const item = (label, action, id, type) => {
      const node = create(type === "checkbox" ? "checkbox" : "toolbarbutton", { label, class: type ? "" : "subviewbutton", ...(id ? { id } : {}) });
      node.addEventListener("command", action); body.append(node); return node;
    };
    item("Privacy", () => state.openSettings(), "minefox-open-privacy");
    item("Tabs & appearance", () => state.openSettings("minefoxTabs"), "minefox-open-tabs");
    body.append(create("toolbarseparator"));
    const automatic = item("Pause idle tabs", () => Services.prefs.setBoolPref(PREF, automatic.checked), "minefox-memory-saver", "checkbox");
    item("Pause background tabs now", () => state.suspendIdleTabs({ minimumAgeMs: 0 }), "minefox-pause-now");
    const compact = item("Compact interface", () => Services.prefs.setIntPref("browser.uidensity", compact.checked ? 1 : 0), "minefox-compact", "checkbox");
    body.append(create("toolbarseparator"));
    item("Import browser data…", () => state.openBrowserImport(), "minefox-import-browser");
    item("Import from Waterfox…", () => {
      const file = Services.dirsvc.get("GreD", Ci.nsIFile).parent; file.append("Minefox.exe");
      const process = Cc["@mozilla.org/process/util;1"].createInstance(Ci.nsIProcess);
      process.init(file); process.runwAsync(["--import-waterfox"], 1, null, false);
    }, "minefox-import-waterfox");
    item("Check security updates", () => state.checkUpdates(), "minefox-check-updates");
    body.append(create("toolbarbutton", { class: "subviewbutton", id: "minefox-update-status", label: `Gecko ${Services.appinfo.platformVersion}`, disabled: "true" }));
    document.getElementById("mainPopupSet").append(panel);
    const toolbar = create("toolbarbutton", { id: "minefox-button", class: "toolbarbutton-1", label: "Minefox", tooltiptext: "Minefox", image: "chrome://branding/content/icon32.png" });
    toolbar.addEventListener("command", () => {
      if (panel.state === "open") panel.hidePopup();
      else panel.openPopup(toolbar, "after_end");
    });
    document.getElementById("PanelUI-button").before(toolbar);
    panel.addEventListener("popupshowing", () => {
      automatic.checked = Services.prefs.getBoolPref(PREF, true);
      compact.checked = Services.prefs.getIntPref("browser.uidensity", 0) === 1;
    });
    state.cleanLink = value => {
      const url = new URL(value);
      if (!/^https?:$/.test(url.protocol)) return null;
      // Preserve the encoding/order of every remaining parameter (signed links
      // can depend on exact query bytes). Strip only this explicit key list.
      const original = url.search.slice(1).split("&");
      const filtered = original.filter(pair => {
        let key;
        try { key = decodeURIComponent(pair.split("=", 1)[0].replaceAll("+", " ")); }
        catch { return true; }
        return !/^utm_/i.test(key) && !/^(fbclid|gclid|dclid|msclkid|mc_cid|mc_eid)$/i.test(key);
      });
      if (filtered.length !== original.length) url.search = filtered.join("&");
      return url.href;
    };
    const clipboard = () => Cc["@mozilla.org/widget/clipboardhelper;1"].getService(Ci.nsIClipboardHelper);
    state.copyTabLinks = () => {
      const links = Array.from(gBrowser.tabs, tab => tab.linkedBrowser.currentURI?.spec).filter(link => /^https?:/.test(link || ""));
      if (links.length) clipboard().copyString(links.join("\n"));
      return links.length;
    };
    const context = document.getElementById("tabContextMenu");
    const keep = create("menuitem", { id: "minefox-keep-awake", type: "checkbox", label: "Keep this tab awake" });
    keep.addEventListener("command", () => {
      const tab = window.TabContextMenu.contextTab;
      sessions().setCustomTabValue(tab, "minefox.keepAwake", String(sessions().getCustomTabValue(tab, "minefox.keepAwake") !== "true"));
    });
    const clean = create("menuitem", { id: "minefox-copy-clean-link", label: "Copy link without tracking parameters" });
    clean.addEventListener("command", () => {
      const link = state.cleanLink(window.TabContextMenu.contextTab.linkedBrowser.currentURI.spec);
      if (link) clipboard().copyString(link);
    });
    const allLinks = create("menuitem", { id: "minefox-copy-tab-links-context", label: "Copy all web tab links" });
    allLinks.addEventListener("command", state.copyTabLinks);
    context.append(create("menuseparator"), keep, clean, allLinks);
    context.addEventListener("popupshowing", () => {
      const tab = window.TabContextMenu.contextTab;
      clean.disabled = !/^https?:/.test(tab.linkedBrowser.currentURI?.spec || "");
      keep.setAttribute("checked", String(sessions().getCustomTabValue(tab, "minefox.keepAwake") === "true"));
    });
    let scheduled = false;
    const timer = window.setInterval(() => {
      if (scheduled || state.busy || gBrowser.tabs.length < 2 || !Services.prefs.getBoolPref(PREF, true)) return;
      scheduled = true;
      Services.tm.idleDispatchToMainThread(() => {
        scheduled = false;
        if (!window.closed && Services.prefs.getBoolPref(PREF, true)) {
          state.suspendIdleTabs().catch(error => console.error("Minefox memory saver:", error));
        }
      }, 10000);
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
