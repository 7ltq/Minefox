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
  registerHomeActors(uri('index.html'), 'resource://minefox-home/HomeParent.sys.mjs', 'resource://minefox-home/HomeChild.sys.mjs');
})();
