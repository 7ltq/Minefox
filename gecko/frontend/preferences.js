// Minefox native about:preferences integration. Runs in the preferences document.
function initMinefoxPreferences() {
  const chromeWindow = window.browsingContext.topChromeWindow;
  const state = () => chromeWindow.Minefox;
  const html = (tag, text, attributes = {}) => {
    const node = document.createElementNS('http://www.w3.org/1999/xhtml', tag);
    if (text) node.textContent = text;
    for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
    return node;
  };
  const xul = (tag, attributes = {}) => {
    const node = document.createXULElement(tag);
    for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
    return node;
  };
  const content = document.getElementById('mainPrefPane');
  const nav = document.getElementById('categories');
  const support = document.getElementById('helpButton');
  if (support) {
    support.removeAttribute('support-page');
    support.setAttribute('href', 'https://github.com/7ltq/Minefox/issues');
  }
  // Keep the full upstream controls accessible without duplicate category names.
  for (const [id, title] of [['category-privacy', 'Advanced privacy'], ['category-tabs-browsing', 'Browsing']]) {
    const button = document.getElementById(id);
    if (button) {
      button.removeAttribute('data-l10n-id');
      button.removeAttribute('data-l10n-args');
      button.textContent = title;
    }
  }
  const panes = {};
  for (const [name, title, icon] of [
    ['MinefoxPrivacy', 'Privacy', 'category-privacy-security.svg'],
    ['MinefoxTabs', 'Tabs & appearance', 'category-general.svg'],
  ]) {
    const category = 'pane' + name;
    const button = html('moz-page-nav-button', title, {
      id: 'category-' + name, view: category, label: title,
      iconsrc: 'chrome://browser/skin/preferences/' + icon,
    });
    nav.insertBefore(button, document.getElementById('category-general'));
    const page = xul('vbox', { 'data-category': category, id: 'minefox-page-' + name, hidden: 'true' });
    const header = xul('hbox', { class: 'header' });
    header.append(html('h1', title)); page.append(header); content.append(page);
    register_module(category, { init() {} });
    panes[name] = page;
  }
  const group = (page, title) => {
    const box = xul('groupbox'); box.append(html('h2', title)); page.append(box); return box;
  };
  const note = (page, text) => page.append(html('p', text, { class: 'description' }));
  const status = (page, id) => {
    const p = html('p', '', { id, role: 'status', 'aria-live': 'polite' }); page.append(p); return p;
  };
  const bind = (node, prefs, read, write) => {
    const update = () => {
      if (node.localName === 'checkbox') node.checked = read();
      else node.value = String(read());
      node.disabled = prefs.some(pref => Services.prefs.prefIsLocked(pref));
    };
    node.addEventListener('command', () => {
      if (!node.disabled) write(node.localName === 'checkbox' ? node.checked : Number(node.value));
      update();
    });
    for (const pref of prefs) Services.prefs.addObserver(pref, update);
    window.addEventListener('unload', () => {
      for (const pref of prefs) Services.prefs.removeObserver(pref, update);
    }, { once: true });
    update(); return node;
  };
  const toggle = (page, label, pref, invert = false) => {
    const node = xul('checkbox', { label, id: 'setting-' + pref }); page.append(node);
    return bind(node, [pref], () => Services.prefs.getBoolPref(pref, false) !== invert,
      value => Services.prefs.setBoolPref(pref, value !== invert));
  };
  const choice = (page, label, pref, options) => {
    const row = xul('hbox', { align: 'center' });
    const id = 'setting-' + pref;
    row.append(xul('label', { value: label, control: id, flex: '1' }));
    const list = xul('menulist', { id }); const popup = xul('menupopup');
    for (const [value, text] of options) popup.append(xul('menuitem', { value, label: text }));
    list.append(popup); row.append(list); page.append(row);
    return bind(list, [pref], () => Services.prefs.getIntPref(pref), value => Services.prefs.setIntPref(pref, value));
  };
  const action = (page, label, id, callback, output) => {
    const button = xul('button', { label, id });
    button.addEventListener('command', async () => {
      button.disabled = true;
      try { await callback(); }
      catch (error) { if (output) output.textContent = 'Could not complete the action. Please try again.'; console.error(error); }
      finally { button.disabled = false; }
    });
    page.append(button); return button;
  };
  const privacy = panes.MinefoxPrivacy;
  const blocking = group(privacy, 'Tracking protection');
  note(blocking, 'uBlock Origin blocks ads and trackers. Strict tracking protection and cookie partitioning are enabled by default.');
  const blockerStatus = status(blocking, 'minefox-blocker-status');
  const { AddonManager } = ChromeUtils.importESModule('resource://gre/modules/AddonManager.sys.mjs');
  const updateBlocker = () => AddonManager.getAddonByID('uBlock0@raymondhill.net').then(addon => {
      blockerStatus.textContent = addon?.isActive ? 'uBlock Origin is active.' : 'uBlock Origin is not active.';
    }).catch(error => console.error(error));
  const blockerChanged = addon => { if (addon.id === 'uBlock0@raymondhill.net') updateBlocker(); };
  const blockerListener = { onEnabled: blockerChanged, onDisabled: blockerChanged, onInstalled: blockerChanged, onUninstalled: blockerChanged };
  AddonManager.addAddonListener(blockerListener);
  window.addEventListener('unload', () => AddonManager.removeAddonListener(blockerListener), { once: true });
  updateBlocker();
  const manage = xul('hbox'); blocking.append(manage);
  action(manage, 'Manage uBlock Origin…', 'minefox-manage-blocker', () =>
    chromeWindow.BrowserAddonUI.openAddonsMgr('addons://detail/' + encodeURIComponent('uBlock0@raymondhill.net')));
  action(manage, 'Advanced protection…', 'minefox-site-exceptions', () => gotoPref('privacy'));
  const cookies = group(privacy, 'Cookies and site data');
  const reject = xul('checkbox', { label: 'Reject all new cookies', id: 'minefox-reject-cookies' }); cookies.append(reject);
  bind(reject, ['network.cookie.cookieBehavior', 'network.cookie.cookieBehavior.pbmode', 'browser.contentblocking.category'],
    () => Services.prefs.getIntPref('network.cookie.cookieBehavior') === 2, checked => {
      Services.prefs.setStringPref('browser.contentblocking.category', 'custom');
      Services.prefs.setIntPref('network.cookie.cookieBehavior', checked ? 2 : 5);
      Services.prefs.setIntPref('network.cookie.cookieBehavior.pbmode', checked ? 2 : 5);
    });
  note(cookies, 'Blocking every cookie can break sign-ins. Turn this off to use partitioned cookies.');
  const cleanup = toggle(cookies, 'Delete cookies and site storage when Minefox closes', 'privacy.sanitize.sanitizeOnShutdown');
  cleanup.addEventListener('command', () => {
    if (cleanup.disabled) return;
    // Use Gecko’s native shutdown sanitizer. Do not select history or passwords.
    for (const [key, value] of Object.entries({ cookiesAndStorage: true, browsingHistoryAndDownloads: false, historyFormDataAndDownloads: false, cache: false, siteSettings: false })) {
      const pref = 'privacy.clearOnShutdown_v2.' + key;
      if (!Services.prefs.prefIsLocked(pref)) Services.prefs.setBoolPref(pref, value);
    }
    for (const key of ['cookies','history','formdata','downloads','sessions','cache','offlineApps','siteSettings']) {
      const pref = 'privacy.clearOnShutdown.' + key;
      if (!Services.prefs.prefIsLocked(pref)) Services.prefs.setBoolPref(pref, key === 'cookies');
    }
  });
  const cookieActions = xul('hbox'); cookies.append(cookieActions);
  const cookieStatus = status(cookies, 'minefox-privacy-status');
  action(cookieActions, 'Delete cookies now…', 'minefox-delete-cookies', async () => {
    if (!Services.prompt.confirm(window, 'Delete cookies', 'Delete all cookies in this Minefox profile? This signs you out.')) return;
    if (await state().clearCookies()) throw new Error('Cookie deletion failed');
    cookieStatus.textContent = 'Cookies deleted.';
  }, cookieStatus);
  action(cookieActions, 'Export cookies…', 'minefox-export-cookies', async () => {
    if (await state().exportCookies()) cookieStatus.textContent = 'Cookies exported.';
  }, cookieStatus);
  action(cookieActions, 'Import cookies…', 'minefox-import-cookies', async () => {
    const result = await state().importCookies();
    if (result) cookieStatus.textContent = `${result.imported} cookies imported; ${result.skipped} skipped.`;
  }, cookieStatus);
  note(cookies, 'Import Minefox cookie exports in JSON format. Existing matching cookies are replaced. Cookie files contain sign-in secrets; keep them private.');
  const web = group(privacy, 'Web protection');
  toggle(web, 'Block website JavaScript', 'javascript.enabled', true);
  note(web, 'Applies to new page loads. Interactive websites may stop working.');
  toggle(web, 'Stronger fingerprinting resistance', 'privacy.resistFingerprinting');
  toggle(web, 'Letterboxing', 'privacy.resistFingerprinting.letterboxing');
  note(web, 'Changes exposed browser characteristics and may affect websites. This does not provide Tor anonymity.');
  const network = group(privacy, 'Network');
  toggle(network, 'Disable WebRTC', 'media.peerconnection.enabled', true);
  note(network, 'Disables browser calls and peer connections.');
  toggle(network, 'HTTPS-Only mode', 'dom.security.https_only_mode');
  toggle(network, 'Global Privacy Control', 'privacy.globalprivacycontrol.enabled');
  choice(network, 'Send referrer headers', 'network.http.sendRefererHeader', [[2, 'Navigations and resources'], [1, 'Navigations only'], [0, 'Never']]);
  note(network, 'Restricting referrers can affect sign-ins and embedded content.');
  action(network, 'Check Mullvad connection…', 'minefox-mullvad-check', () => chromeWindow.openTrustedLinkIn('https://mullvad.net/check', 'tab'));
  note(network, 'This opens Mullvad’s website, which sees your IP. Configure the VPN and its kill switch in the Mullvad app.');
  const tabs = panes.MinefoxTabs;
  const updates = group(tabs, 'Minefox updates');
  toggle(updates, 'Automatically check for updates', 'minefox.updates.enabled');
  const releaseStatus = status(updates, 'minefox-release-status');
  action(updates, 'Check for updates', 'minefox-check-release', async () => { await state().checkMinefoxUpdates(); releaseStatus.textContent = state().updater.status; }, releaseStatus);
  note(updates, 'Checks once a day after startup. Downloads are verified before installation.');
  const websiteColors = group(tabs, 'Website colors');
  const websiteSwitch = xul('checkbox', {label:'Enable Dark Reader'});
  websiteColors.append(websiteSwitch);
  const websiteStatus = status(websiteColors, 'minefox-website-color-status');
  const refreshWebsiteColors = async () => { const addon = await AddonManager.getAddonByID('addon@darkreader.org'); websiteSwitch.checked = !!addon?.isActive; websiteSwitch.disabled = !addon; };
  websiteSwitch.addEventListener('command', async () => {
    try { const addon = await AddonManager.getAddonByID('addon@darkreader.org'); if(websiteSwitch.checked) await addon.enable(); else await addon.disable(); }
    catch { websiteStatus.textContent = 'Website colors could not be changed.'; }
    await refreshWebsiteColors();
  });
  refreshWebsiteColors();
  action(websiteColors, 'Website color settings…', 'minefox-website-color-settings', () => state().openWebsiteColors(), websiteStatus);
  note(websiteColors, 'Black backgrounds are on by default. Use the Dark Reader toolbar button to turn the effect off for an individual website. Images and videos keep their colors.');
  const palette = group(tabs, 'Browser colors');
  note(palette, 'Choose colors for the browser bars and address focus accent. Changes apply immediately to all windows.');
  for(const [key,label,fallback] of [['toolbar','Browser bars','#000000'],['sidebar','Left sidebar','#000000'],['address','Address bar','#080808'],['tab','Selected tab','#25272d'],['accent','Address bar accent','#93b4e7']]){
    const row=html('label','');row.style.cssText='display:flex;align-items:center;gap:16px;margin:14px 0';
    row.append(html('span',label));
    const color=html('input','',{type:'color',id:'minefox-color-'+key,'aria-label':label});
    const hex=html('input','',{type:'text',id:'minefox-color-'+key+'-hex','aria-label':label+' HEX',maxlength:'7',pattern:'#[0-9a-fA-F]{6}'});hex.style.width='100px';
    const pref='minefox.colors.'+key;
    const refresh=()=>{const value=Services.prefs.getStringPref(pref,fallback);color.value=/^#[0-9a-f]{6}$/i.test(value)?value:fallback;hex.value=color.value;};
    for(const input of [color,hex])input.addEventListener('input',()=>{const value=input.value.trim();input.setCustomValidity(/^#[0-9a-f]{6}$/i.test(value)?'':'Enter a six-digit HEX color.');if(input.checkValidity())Services.prefs.setStringPref(pref,value.toLowerCase());});
    Services.prefs.addObserver(pref,refresh);window.addEventListener('unload',()=>Services.prefs.removeObserver(pref,refresh),{once:true});refresh();row.append(color,hex);palette.append(row);
  }
  action(palette,'Restore browser colors','minefox-reset-colors',()=>{for(const key of ['toolbar','sidebar','address','tab','accent'])Services.prefs.clearUserPref('minefox.colors.'+key);});
  const appearance = group(tabs, 'Browser layout');
  choice(appearance, 'Interface density', 'browser.uidensity', [[0, 'Normal'], [1, 'Compact'], [2, 'Touch']]);
  toggle(appearance, 'Use vertical tabs', 'sidebar.verticalTabs');
  choice(appearance, 'Minimum horizontal tab width', 'browser.tabs.tabMinWidth', [[76, 'Small'], [100, 'Medium'], [125, 'Large']]);
  toggle(appearance, 'Show tab previews on hover', 'browser.tabs.hoverPreview.enabled');
  const memory = group(tabs, 'Memory saver');
  toggle(memory, 'Automatically pause idle tabs', 'minefox.memorySaver.enabled');
  toggle(memory, 'Reclaim unused memory after closing tabs', 'minefox.memorySaver.reclaimOnClose');
  choice(memory, 'Processes per website', 'dom.ipc.processCount.webIsolated', [[1, 'Low memory (1)'], [4, 'More parallel tabs (4)']]);
  note(memory, 'The low-memory setting reduces parallelism for tabs from the same website. Different websites stay isolated.');
  choice(memory, 'Pause after', 'minefox.memorySaver.delayMinutes', [[1, '1 minute'], [2, '2 minutes'], [5, '5 minutes'], [10, '10 minutes']]);
  choice(memory, 'Cached pages in back/forward history', 'browser.sessionhistory.max_total_viewers', [[-1, 'Automatic'], [2, 'Low memory (2 pages)'], [0, 'Minimum memory (reload pages)']]);
  note(memory, 'Reclaiming memory can release cached pages. Going back may reload a page. Active tabs, media, downloads, filled forms and pinned tabs stay awake.');
  const memoryActions = xul('hbox'); memory.append(memoryActions);
  const memoryStatus = status(memory, 'minefox-memory-status');
  action(memoryActions, 'Pause background tabs', 'minefox-pause-background', async () => {
    const result = await state().suspendIdleTabs({ minimumAgeMs: 0 });
    memoryStatus.textContent = result.reason === 'download' ? 'Downloads are active. Tabs stay awake.' : `${result.paused} tabs paused. Switch to a tab to resume it.`;
  }, memoryStatus);
  action(memoryActions, 'Reclaim unused memory', 'minefox-reclaim-memory', async () => {
    await state().reclaimMemory(); memoryStatus.textContent = 'Unused memory reclaimed.';
  }, memoryStatus);
  const tools = group(tabs, 'Tab tools');
  note(tools, 'Right-click a tab to copy its link without known tracking parameters, copy all web tab links, or keep it awake.');
  action(tools, 'Copy all web tab links', 'minefox-copy-tab-links', () => {
    const count = state().copyTabLinks(); memoryStatus.textContent = `${count} tab links copied.`;
  }, memoryStatus);
}
