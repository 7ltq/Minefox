// Signed website-color extension. User choices and existing settings are retained.
(() => {
  const ready = () => {
    const ID = 'addon@darkreader.org';
    window.Minefox.openWebsiteColors = async () => {
      const {AddonManager} = ChromeUtils.importESModule('resource://gre/modules/AddonManager.sys.mjs');
      const addon = await AddonManager.getAddonByID(ID);
      const {ExtensionParent}=ChromeUtils.importESModule('resource://gre/modules/ExtensionParent.sys.mjs');
      const extension=ExtensionParent.GlobalManager.getExtension(ID);
      if (addon?.isActive && extension) window.openTrustedLinkIn(extension.baseURI.resolve('ui/options/index.html'),'tab');
      else window.openTrustedLinkIn('about:addons','tab');
    };
    if (Services.prefs.getIntPref('minefox.websiteColors.setup',0) >= 1) return;
    const {AddonManager} = ChromeUtils.importESModule('resource://gre/modules/AddonManager.sys.mjs');
    const initializeColors = async () => {
      if (Services.prefs.getIntPref('minefox.websiteColors.setup',0) >= 1) return;
      const marker = PathUtils.join(PathUtils.profileDir,'minefox-dark-mode-seeded.json');
      if (!await IOUtils.exists(marker)) return;
      let addon = await AddonManager.getAddonByID(ID);
      if (!addon && !Services.prefs.getBoolPref('minefox.websiteColors.installed',false)) {
        const file=Services.dirsvc.get('GreD',Ci.nsIFile);file.append('distribution');file.append('extensions');file.append(ID+'.xpi');
        const install=await AddonManager.getInstallForFile(file);
        if(install.addon?.id!==ID || !(install.addon.signedState>=AddonManager.SIGNEDSTATE_SIGNED))throw Error('Website color extension signature rejected');
        await install.install();
        addon=await AddonManager.getAddonByID(ID);
        const {ExtensionParent}=ChromeUtils.importESModule('resource://gre/modules/ExtensionParent.sys.mjs');
        const {ExtensionStorageIDB}=ChromeUtils.importESModule('resource://gre/modules/ExtensionStorageIDB.sys.mjs');
        const extension=ExtensionParent.GlobalManager.getExtension(ID);
        const database=await ExtensionStorageIDB.open(ExtensionStorageIDB.getStoragePrincipal(extension),false);
        try { await database.set({schemeVersion:2,enabled:true,enabledByDefault:true,syncSettings:false,syncSitesFixes:false,fetchNews:false,changeBrowserTheme:false,enableForPDF:false,disabledFor:['/^file:/'],theme:{mode:1,darkSchemeBackgroundColor:'#000000',darkSchemeTextColor:'#e8e8e8'}}); }
        finally { database.close(); }
        await addon.reload();
        Services.prefs.setBoolPref('minefox.websiteColors.installed',true);
      }
      if (!addon?.isActive) return;
      if (window.closed) return;
      const {CustomizableUI} = ChromeUtils.importESModule('moz-src:///browser/components/customizableui/CustomizableUI.sys.mjs');
      CustomizableUI.addWidgetToArea('addon_darkreader_org-browser-action',CustomizableUI.AREA_NAVBAR);
      Services.prefs.setIntPref('minefox.websiteColors.setup',1);
      AddonManager.removeAddonListener(listener);
      // Never close tabs by URL. The active document may have changed during setup.
    };
    let pending;
    const setup = () => pending ||= initializeColors().finally(() => { pending = null; });
    const listener={onInstalled(addon){if(addon.id===ID)setup().catch(console.error);},onEnabled(addon){if(addon.id===ID)setup().catch(console.error);}};
    AddonManager.addAddonListener(listener);
    window.addEventListener('unload',()=>AddonManager.removeAddonListener(listener),{once:true});
    setup().catch(console.error);
  };
  if(window.Minefox?.ready)ready();else {
    const observer=(subject,topic)=>{if(subject!==window)return;Services.obs.removeObserver(observer,topic);window.setTimeout(ready,0);};
    Services.obs.addObserver(observer,'browser-delayed-startup-finished');
  }
})();

// Profile-scoped browser colors, applied live in every window.
(() => {
 const prefix='minefox.colors.';
 const defaults={toolbar:'#000000',sidebar:'#000000',address:'#080808',tab:'#25272d',accent:'#93b4e7'};
 const apply=()=>{
  const root=document.documentElement;
  for(const [key,fallback] of Object.entries(defaults)){
   const value=Services.prefs.getStringPref(prefix+key,fallback);
   root.style.setProperty('--minefox-'+key,/^#[0-9a-f]{6}$/i.test(value)?value:fallback);
  }
  const hex=root.style.getPropertyValue('--minefox-toolbar').slice(1);
  const light=(parseInt(hex.slice(0,2),16)*.299+parseInt(hex.slice(2,4),16)*.587+parseInt(hex.slice(4,6),16)*.114)>145;
  root.style.setProperty('--minefox-toolbar-text',light?'#171717':'#edf0f7');
  const tab=root.style.getPropertyValue('--minefox-tab').slice(1);
  root.style.setProperty('--minefox-tab-text',(parseInt(tab.slice(0,2),16)*.299+parseInt(tab.slice(2,4),16)*.587+parseInt(tab.slice(4,6),16)*.114)>145?'#171717':'#edf0f7');
  const side=root.style.getPropertyValue('--minefox-sidebar').slice(1);
  root.style.setProperty('--minefox-sidebar-text',(parseInt(side.slice(0,2),16)*.299+parseInt(side.slice(2,4),16)*.587+parseInt(side.slice(4,6),16)*.114)>145?'#171717':'#edf0f7');
  const address=root.style.getPropertyValue('--minefox-address').slice(1);
  root.style.setProperty('--minefox-address-text',(parseInt(address.slice(0,2),16)*.299+parseInt(address.slice(2,4),16)*.587+parseInt(address.slice(4,6),16)*.114)>145?'#171717':'#edf0f7');
 };
 Services.prefs.addObserver(prefix,apply);apply();
 window.addEventListener('unload',()=>Services.prefs.removeObserver(prefix,apply),{once:true});
})();
