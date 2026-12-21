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
      const picker = Cc['@mozilla.org/filepicker;1'].createInstance(Ci.nsIFilePicker);
      picker.init(window.browsingContext,'Import Minefox cookies',Ci.nsIFilePicker.modeOpen);
      picker.appendFilter('JSON','*.json');
      const answer=await new Promise(resolve=>picker.open(resolve));
      if(answer!==Ci.nsIFilePicker.returnOK)return null;
      const file = picker.file;
      const info = await IOUtils.stat(file.path);
      if(info.size > 20 * 1024 * 1024)throw new Error('Cookie file is larger than 20 MB');
      const data = await IOUtils.readJSON(file.path);
      if(!data || data.format !== 'minefox.cookies.v1' || !Array.isArray(data.cookies) || data.cookies.length > 50000)
        throw new Error('Unsupported or invalid Minefox cookie export');
      let imported = 0;
      let skipped = 0;
      const now = Date.now();
      for(const cookie of data.cookies) {
        if(!cookie || typeof cookie !== 'object' ||
          typeof cookie.host !== 'string' || !cookie.host || cookie.host.length > 255 ||
          /[\x00-\x20/\\?#@]/.test(cookie.host) ||
          typeof cookie.path !== 'string' || !cookie.path.startsWith('/') || /[\x00-\x1f]/.test(cookie.path) ||
          typeof cookie.name !== 'string' || typeof cookie.value !== 'string' ||
          !Number.isSafeInteger(cookie.expiry) || cookie.expiry < 0 ||
          typeof cookie.isSecure !== 'boolean' || typeof cookie.isHttpOnly !== 'boolean' ||
          !Number.isInteger(cookie.sameSite) || ![0, 1, 2, 256].includes(cookie.sameSite) ||
          !cookie.originAttributes || typeof cookie.originAttributes !== 'object' || Array.isArray(cookie.originAttributes)) {
          skipped++;
          continue;
        }
        const expiry = cookie.expiry > 100000000000
          ? cookie.expiry
          : cookie.expiry * 1000;
        if(expiry > 0 && expiry <= now) {
          skipped++;
          continue;
        }
        try {
          const result = Services.cookies.add(
            cookie.host, cookie.path, cookie.name, cookie.value,
            cookie.isSecure, cookie.isHttpOnly,
            typeof cookie.isSession === 'boolean' ? cookie.isSession : expiry === 0,
            expiry, cookie.originAttributes, cookie.sameSite
          );
          if(result && result.result !== Ci.nsICookieValidation.eOK) {
            skipped++;
            continue;
          }
          imported++;
        } catch(error) {
          skipped++;
        }
      }
      return { imported, skipped, total: data.cookies.length };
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
