// Register only the packaged New Tab document. Web pages get no profile bridge.
(() => {
  const directory = Services.dirsvc.get('GreD', Ci.nsIFile);
  directory.append('minefox'); directory.append('home');
  const uri = name => { const file = directory.clone(); file.append(name); return Services.io.newFileURI(file).spec; };
  // System modules require a trusted scheme. The substitution points only to
  // our fixed package directory; the page itself stays an ordinary file page.
  const resources = Services.io.getProtocolHandler('resource').QueryInterface(Ci.nsIResProtocolHandler);
  resources.setSubstitution('minefox-home', Services.io.newFileURI(directory));
  const { registerHomeActors } = ChromeUtils.importESModule('resource://minefox-home/HomeParent.sys.mjs');
  const home=uri('index.html');
  registerHomeActors(home, 'resource://minefox-home/HomeParent.sys.mjs', 'resource://minefox-home/HomeChild.sys.mjs');
  const connect=browser=>{
    const global=browser.browsingContext?.currentWindowGlobal;
    if(global?.documentURI.spec===home){try{global.getActor('MinefoxHome').sendAsyncMessage('MinefoxHomeInit',{});}catch(error){console.error(error);}}
  };
  const ready=()=>{
    IOUtils.readJSON(PathUtils.join(directory.parent.parent.path,'minefox','runtime.json')).then(data=>
      IOUtils.readUTF8(PathUtils.join(PathUtils.profileDir,'minefox-runtime-version')).catch(()=>null).then(current=>current===data.version?undefined:IOUtils.writeUTF8(PathUtils.join(PathUtils.profileDir,'minefox-runtime-version'),data.version))
    ).catch(console.error);
    const progress={onLocationChange(browser){connect(browser);}};
    gBrowser.addTabsProgressListener(progress);
    for(const browser of gBrowser.browsers)connect(browser);
    window.addEventListener('unload',()=>gBrowser.removeTabsProgressListener(progress),{once:true});
  };
  if(window.gBrowser)ready();else {
    const observer=(subject,topic)=>{if(subject!==window)return;Services.obs.removeObserver(observer,topic);ready();};
    Services.obs.addObserver(observer,'browser-delayed-startup-finished');
  }
})();
