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
    state.reclaimMemory=()=>new Promise(resolve=>{
      Services.obs.notifyObservers(null,'child-mmu-request');
      Cc['@mozilla.org/memory-reporter-manager;1'].getService(Ci.nsIMemoryReporterManager).minimizeMemoryUsage(()=>resolve(true));
    });
    let closeReclaim;
    const reclaimEnabled=()=>Services.prefs.getBoolPref('minefox.memorySaver.enabled',true)&&Services.prefs.getBoolPref('minefox.memorySaver.reclaimOnClose',true);
    window.gBrowser.tabContainer.addEventListener('TabClose',()=>{
      window.clearTimeout(closeReclaim);
      if(!reclaimEnabled())return;
      closeReclaim=window.setTimeout(()=>Services.tm.idleDispatchToMainThread(()=>{
        if(!window.closed&&reclaimEnabled())state.reclaimMemory().catch(error=>console.error(error));
      }),10000);
    });
    window.addEventListener('unload',()=>window.clearTimeout(closeReclaim),{once:true});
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
