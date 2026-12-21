// Minefox settings live in privileged browser chrome, never in a website.
(() => {
  const ready = () => {
    const state = window.Minefox;
    state.openBrowserImport=()=>{
      const {MigrationUtils}=ChromeUtils.importESModule('moz-src:///browser/components/migration/MigrationUtils.sys.mjs');
      return MigrationUtils.showMigrationWizard(window,{entrypoint:MigrationUtils.MIGRATION_ENTRYPOINTS.FIRSTRUN});
    };
    if(Services.env.get('MINEFOX_OPEN_IMPORT')==='1'){
      Services.env.set('MINEFOX_OPEN_IMPORT','');
      window.setTimeout(()=>state.openBrowserImport(),0);
    }
    const memory=()=>ChromeUtils.importESModule('resource://minefox-home/MemoryController.sys.mjs');
    state.reclaimMemory=()=>memory().reclaimMemory();
    window.gBrowser.tabContainer.addEventListener('TabClose',()=>memory().scheduleCloseReclaim());
    window.setTimeout(()=>{if(!window.closed)memory().scheduleStartupReclaim();},0);
    state.ublockReady=(async()=>{
      const id='uBlock0@raymondhill.net';
      if(Services.prefs.getBoolPref('minefox.ublock.initialized',false))return;
      const {AddonManager}=ChromeUtils.importESModule('resource://gre/modules/AddonManager.sys.mjs');
      if(!await AddonManager.getAddonByID(id)){
        const file=Services.dirsvc.get('GreD',Ci.nsIFile);file.append('minefox');file.append('addons');file.append('ublock-origin.xpi');
        const install=await AddonManager.getInstallForFile(file);
        if(install.addon?.id !== id || !(install.addon.signedState >= AddonManager.SIGNEDSTATE_SIGNED))throw new Error('uBlock signature rejected');
        await install.install();
      }
      Services.prefs.setBoolPref('minefox.ublock.initialized',true);
    })().catch(error=>console.error('Minefox uBlock installation:',error));
    state.cookieSnapshot = () => Array.from(Services.cookies.cookies, c => ({
      name:c.name,value:c.value,host:c.host,path:c.path,expiry:c.expiry,isSession:c.isSession,
      isSecure:c.isSecure,isHttpOnly:c.isHttpOnly,sameSite:c.sameSite,
      schemeMap:c.schemeMap,isPartitioned:c.isPartitioned,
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
    state.importCookies = async () => {
      const logPrefix = '[Minefox cookie import]';
      const diagnostics = Object.create(null);
      const record = reason => {
        diagnostics[reason] = (diagnostics[reason] || 0) + 1;
      };
      const picker = Cc['@mozilla.org/filepicker;1'].createInstance(Ci.nsIFilePicker);
      picker.init(window.browsingContext,'Import Minefox cookies',Ci.nsIFilePicker.modeOpen);
      picker.appendFilter('JSON','*.json');
      const answer=await new Promise(resolve=>picker.open(resolve));
      if(answer!==Ci.nsIFilePicker.returnOK)return null;
      const file = picker.file;
      let data;
      try {
        const info = await IOUtils.stat(file.path);
        if(info.size > 20 * 1024 * 1024)throw new Error('Cookie file is larger than 20 MB');
        data = await IOUtils.readJSON(file.path);
      } catch(error) {
        console.error(logPrefix, 'Could not read cookie file:', error?.name || 'Error', error?.message || String(error));
        throw error;
      }
      if(!data || data.format !== 'minefox.cookies.v1' || !Array.isArray(data.cookies) || data.cookies.length > 50000) {
        const error = new Error('Unsupported or invalid Minefox cookie export');
        console.error(logPrefix, error.message);
        throw error;
      }
      let imported = 0;
      let skipped = 0;
      const now = Math.floor(Date.now() / 1000);
      for(let index = 0; index < data.cookies.length; index++) {
        const cookie = data.cookies[index];
        let reason = null;
        if(!cookie || typeof cookie !== 'object') reason = 'invalid_cookie_object';
        else if(typeof cookie.host !== 'string' || !cookie.host || cookie.host.length > 255 || /[\x00-\x20/\\?#@]/.test(cookie.host)) reason = 'invalid_host';
        else if(typeof cookie.path !== 'string' || !cookie.path.startsWith('/') || /[\x00-\x1f]/.test(cookie.path)) reason = 'invalid_path';
        else if(typeof cookie.name !== 'string' || typeof cookie.value !== 'string') reason = 'invalid_name_or_value_type';
        else if(!Number.isSafeInteger(cookie.expiry) || cookie.expiry < 0) reason = 'invalid_expiry';
        else if(typeof cookie.isSecure !== 'boolean') reason = 'invalid_secure_flag';
        else if(typeof cookie.isHttpOnly !== 'boolean') reason = 'invalid_http_only_flag';
        else if(!Number.isInteger(cookie.sameSite) || ![0, 1, 2, 256].includes(cookie.sameSite)) reason = 'invalid_same_site';
        else if(!cookie.originAttributes || typeof cookie.originAttributes !== 'object' || Array.isArray(cookie.originAttributes)) reason = 'invalid_origin_attributes';
        if(reason) {
          skipped++;
          record(reason);
          continue;
        }
        const expirySeconds = cookie.expiry > 100000000000 ? Math.floor(cookie.expiry / 1000) : cookie.expiry;
        if(expirySeconds > 0 && expirySeconds <= now) {
          skipped++;
          record('expired_cookie');
          continue;
        }
        try {
          const result = Services.cookies.add(
            cookie.host, cookie.path, cookie.name, cookie.value,
            cookie.isSecure, cookie.isHttpOnly,
            typeof cookie.isSession === 'boolean' ? cookie.isSession : expirySeconds === 0,
            expirySeconds === 0 ? 0 : expirySeconds * 1000,
            cookie.originAttributes, cookie.sameSite,
            Number.isInteger(cookie.schemeMap) ? cookie.schemeMap : 0,
            cookie.isPartitioned === true
          );
          if(result && result.result !== Ci.nsICookieValidation.eOK) {
            skipped++;
            record('gecko_rejected_' + String(result.result));
            continue;
          }
          imported++;
        } catch(error) {
          skipped++;
          record('gecko_exception_' + (error?.name || 'Error'));
        }
      }
      console.info(logPrefix + ' Import finished ' + JSON.stringify({
        total: data.cookies.length,
        imported,
        skipped,
        reasons: { ...diagnostics },
      }));
      return { imported, skipped, total: data.cookies.length, diagnostics: { ...diagnostics } };
    };
    state.writeCookieExport = path => IOUtils.writeJSON(path,{format:'minefox.cookies.v1',exportedAt:new Date().toISOString(),cookies:state.cookieSnapshot()},{tmpPath:path+'.tmp',permissions:0o600});
    state.openSettings = (category='minefoxPrivacy') => {
      document.getElementById('minefox-panel')?.hidePopup();
      window.openPreferences(category);
    };
    const shield=document.createXULElement('toolbarbutton');
    for(const [key,value] of Object.entries({id:'minefox-privacy-button',class:'toolbarbutton-1',label:'Privacy',tooltiptext:'Minefox Privacy',image:'chrome://browser/skin/preferences/category-privacy-security.svg'}))shield.setAttribute(key,value);
    shield.addEventListener('command',()=>state.openSettings());
    document.getElementById('minefox-button').before(shield);
    document.addEventListener('command',event=>{
      if(event.target.id!=='appMenu-settings-button')return;
      event.preventDefault();event.stopImmediatePropagation();
      window.PanelUI?.hide();state.openSettings();
    },true);
  };
  if(window.Minefox?.ready)ready();else {
    const observer=(subject,topic)=>{if(subject!==window)return;Services.obs.removeObserver(observer,topic);window.setTimeout(ready,0);};
    Services.obs.addObserver(observer,'browser-delayed-startup-finished');
    window.addEventListener('unload',()=>{try{Services.obs.removeObserver(observer,'browser-delayed-startup-finished');}catch{}},{once:true});
  }
})();
