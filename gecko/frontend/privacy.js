// Minefox settings live in privileged browser chrome, never in a website.
(() => {
  const ready = () => {
    const state = window.Minefox;
    state.reclaimMemory=()=>new Promise(resolve=>{
      Services.obs.notifyObservers(null,'child-mmu-request');
      Cc['@mozilla.org/memory-reporter-manager;1'].getService(Ci.nsIMemoryReporterManager).minimizeMemoryUsage(()=>resolve(true));
    });
    const startupReclaim=window.setTimeout(()=>{
      if(Services.prefs.getBoolPref('minefox.memorySaver.enabled',true))Services.tm.idleDispatchToMainThread(()=>state.reclaimMemory());
    },15000);
    window.addEventListener('unload',()=>window.clearTimeout(startupReclaim),{once:true});
    state.ublockReady=(async()=>{
      const {AddonManager}=ChromeUtils.importESModule('resource://gre/modules/AddonManager.sys.mjs');
      const id='uBlock0@raymondhill.net';
      if(Services.prefs.getBoolPref('minefox.ublock.initialized',false))return;
      if(!await AddonManager.getAddonByID(id)){
        const file=Services.dirsvc.get('GreD',Ci.nsIFile);file.append('minefox');file.append('addons');file.append('ublock-origin.xpi');
        const install=await AddonManager.getInstallForFile(file);
        if(install.addon.signedState<AddonManager.SIGNEDSTATE_SIGNED)throw new Error('uBlock signature rejected');
        await install.install();
      }
      Services.prefs.setBoolPref('minefox.ublock.initialized',true);
    })().catch(error=>console.error('Minefox uBlock installation:',error));
    state.cookieSnapshot = () => Array.from(Services.cookies.cookies, c => ({
      name:c.name,value:c.value,host:c.host,path:c.path,expiry:c.expiry,
      isSecure:c.isSecure,isHttpOnly:c.isHttpOnly,sameSite:c.sameSite,
      originAttributes:c.originAttributes,
    }));
    state.clearCookies = () => new Promise(resolve => {
      Services.clearData.deleteData(Ci.nsIClearDataService.CLEAR_COOKIES, result => resolve(result));
    });
    state.exportCookies = async () => {
      const picker = Cc['@mozilla.org/filepicker;1'].createInstance(Ci.nsIFilePicker);
      picker.init(window.browsingContext,'Export cookies',Ci.nsIFilePicker.modeSave);
      picker.defaultString='minefox-cookies.json'; picker.appendFilter('JSON','*.json');
      const answer=await new Promise(resolve=>picker.open(resolve));
      if(answer!==Ci.nsIFilePicker.returnOK&&answer!==Ci.nsIFilePicker.returnReplace)return false;
      await state.writeCookieExport(picker.file.path);
      return true;
    };
    state.writeCookieExport = path => IOUtils.writeJSON(path,{format:'minefox.cookies.v1',exportedAt:new Date().toISOString(),cookies:state.cookieSnapshot()},{tmpPath:path+'.tmp',permissions:0o600});
    state.openSettings = () => {
      document.getElementById('minefox-panel')?.hidePopover();
      let dialog=document.getElementById('minefox-settings');
      if(dialog){dialog.showModal();return;}
      const make=(tag,text,id)=>{const n=document.createElementNS('http://www.w3.org/1999/xhtml',tag);if(text)n.textContent=text;if(id)n.id=id;return n;};
      dialog=make('dialog',null,'minefox-settings');
      const header=make('header');header.append(make('h1','Minefox Settings'));
      const close=make('button','Close');close.onclick=()=>dialog.close();header.append(close);dialog.append(header);
      const nav=make('nav');const content=make('section');dialog.append(nav,content);
      const sections={};
      const section=(name)=>{const page=make('div');page.hidden=Object.keys(sections).length>0;page.append(make('h2',name));sections[name]=page;content.append(page);const b=make('button',name);b.onclick=()=>{for(const [key,p]of Object.entries(sections))p.hidden=key!==name;};nav.append(b);return page;};
      const privacy=section('Privacy');const performance=section('Performance');const network=section('Network');
      const text=(page,value)=>page.append(make('p',value));
      const toggle=(page,label,pref,invert=false,note='')=>{
        const row=make('label');const input=make('input',null,'setting-'+pref);input.type='checkbox';input.checked=invert?!Services.prefs.getBoolPref(pref,false):Services.prefs.getBoolPref(pref,false);
        input.disabled=Services.prefs.prefIsLocked(pref);
        input.onchange=()=>Services.prefs.setBoolPref(pref,invert?!input.checked:input.checked);
        row.append(input,document.createTextNode(label));page.append(row);if(note)text(page,note);return input;
      };
      const action=(page,label,fn,id)=>{const b=make('button',label,id);b.onclick=async()=>{try{await fn();}catch(e){status.textContent='Action failed: '+String(e);}};page.append(b);};
      const status=make('p',null,'minefox-privacy-status');status.setAttribute('role','status');
      text(privacy,'uBlock Origin is installed by default. Manage its filter lists and per-site exceptions from the extensions button.');
      toggle(privacy,'Block website JavaScript','javascript.enabled',true,'New page loads use this setting. Disabling scripts can break interactive sites and sign-ins.');
      const cookies=make('label');const reject=make('input',null,'minefox-reject-cookies');reject.type='checkbox';reject.checked=Services.prefs.getIntPref('network.cookie.cookieBehavior')===2;
      reject.onchange=()=>{Services.prefs.setStringPref('browser.contentblocking.category','custom');Services.prefs.setIntPref('network.cookie.cookieBehavior',reject.checked?2:5);Services.prefs.setIntPref('network.cookie.cookieBehavior.pbmode',reject.checked?2:5);};cookies.append(reject,document.createTextNode('Reject all new cookies'));privacy.append(cookies);
      const cleanup=toggle(privacy,'Delete cookies and site storage when the browser closes','privacy.sanitize.sanitizeOnShutdown',false,'This signs you out. Crash recovery and OS termination may interrupt cleanup.');
      cleanup.addEventListener('change',()=>{
        Services.prefs.setBoolPref('privacy.clearOnShutdown_v2.cookiesAndStorage',true);
        for(const pref of ['historyFormDataAndDownloads','cache','siteSettings'])Services.prefs.setBoolPref('privacy.clearOnShutdown_v2.'+pref,false);
        Services.prefs.setBoolPref('privacy.clearOnShutdown.cookies',true);
        for(const pref of ['history','formdata','downloads','sessions','cache','offlineApps','siteSettings'])Services.prefs.setBoolPref('privacy.clearOnShutdown.'+pref,false);
      });
      toggle(privacy,'Stronger fingerprinting resistance','privacy.resistFingerprinting',false,'Changes exposed timezone and browser characteristics. It can affect websites; this does not provide Tor anonymity.');
      toggle(privacy,'Letterboxing','privacy.resistFingerprinting.letterboxing',false,'Reduces exact window-size exposure by adding margins.');
      action(privacy,'Delete all cookies now',async()=>{if(!window.confirm('Delete all cookies in this Minefox profile? This signs you out.'))return;await state.clearCookies();status.textContent='Cookies deleted.';},'minefox-delete-cookies');
      text(privacy,'Cookie JSON contains session secrets. Keep exports private; never share them or commit them to GitHub.');
      action(privacy,'Export cookies to JSON',async()=>{if(await state.exportCookies())status.textContent='Cookies exported to the selected file.';},'minefox-export-cookies');
      toggle(performance,'Automatically pause idle tabs','minefox.memorySaver.enabled');
      text(performance,'Active tabs, media, downloads, filled forms and pinned tabs stay awake. A tab can be kept awake from its context menu.');
      action(performance,'Pause eligible background tabs',async()=>{const r=await state.suspendIdleTabs({minimumAgeMs:0});status.textContent=`${r.paused} tabs paused.`;});
      action(performance,'Reclaim unused memory',async()=>{await state.reclaimMemory();status.textContent='Unused memory reclaimed. Active page data is retained.';});
      text(performance,'Spare content-process prelaunch is disabled. Active site isolation and the sandbox remain enabled. Multiple processes protect sites from one another.');
      toggle(network,'Disable WebRTC','media.peerconnection.enabled',true,'Disables browser calls and peer connections. A VPN must still be configured in its own application.');
      toggle(network,'HTTPS-Only mode','dom.security.https_only_mode');
      toggle(network,'Global Privacy Control','privacy.globalprivacycontrol.enabled');
      action(network,'Open Mullvad connection check',()=>openTrustedLinkIn('https://mullvad.net/check','tab'));
      text(network,'The check website sees your connection IP. Minefox does not control Mullvad VPN, provide a kill switch or route traffic through Tor.');
      action(network,'Open private window',()=>OpenBrowserWindow({private:true}));
      const footer=make('footer');action(footer,'Advanced browser settings',()=>{dialog.close();openTrustedLinkIn('about:preferences#privacy','tab');});footer.append(status);dialog.append(footer);
      document.documentElement.append(dialog);dialog.showModal();
    };
    const b=document.createElementNS('http://www.w3.org/1999/xhtml','button');b.textContent='Minefox Settings';b.onclick=()=>state.openSettings();document.getElementById('minefox-panel-body').prepend(b);
    document.addEventListener('command',event=>{
      if(event.target.id!=='appMenu-settings-button')return;
      event.preventDefault();event.stopImmediatePropagation();
      window.PanelUI?.hide();state.openSettings();
    },true);
  };
  if(window.Minefox?.ready)ready();else {
    const observer=(subject,topic)=>{if(subject!==window)return;Services.obs.removeObserver(observer,topic);window.setTimeout(ready,0);};
    Services.obs.addObserver(observer,'browser-delayed-startup-finished');
  }
})();
