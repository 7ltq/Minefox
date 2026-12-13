// Trusted browser chrome only. The private release key is never distributed.
(() => {
  const KEY = __MINEFOX_UPDATE_KEY__;
  const FEED = 'https://github.com/7ltq/Minefox/releases/download/update-channel/update.json';
  const decode = value => Uint8Array.from(atob(value), c => c.charCodeAt(0));
  async function verifyEnvelope(envelope) {
    if (!envelope || typeof envelope.payload !== 'string' || envelope.payload.length > 16384 || typeof envelope.signature !== 'string' || envelope.signature.length > 1024) throw Error('Invalid update metadata');
    const bytes = decode(envelope.payload);
    const key = await crypto.subtle.importKey('jwk', KEY, {name:'RSASSA-PKCS1-v1_5',hash:'SHA-256'}, false, ['verify']);
    if (!await crypto.subtle.verify('RSASSA-PKCS1-v1_5', key, decode(envelope.signature), bytes)) throw Error('Update signature rejected');
    const data = JSON.parse(new TextDecoder().decode(bytes));
    if (data.schema !== 1 || !/^\d+\.\d+\.\d+$/.test(data.version) || !/^[a-f0-9]{64}$/.test(data.sha256) || !Number.isSafeInteger(data.size) || data.size < 1 || data.size > 600*1024*1024 || !Number.isFinite(Date.parse(data.expires)) || Date.parse(data.expires) <= Date.now()) throw Error('Invalid or expired update');
    const expected = `https://github.com/7ltq/Minefox/releases/download/v${data.version}/Minefox-Setup-${data.version}-windows-x64.exe`;
    if (data.url !== expected) throw Error('Unexpected update destination');
    return data;
  }
  const ready = () => {
    const state = window.Minefox;
    const updater = state.updater = {verifyEnvelope, busy:false, available:null, status:'Not checked yet'};
    const setStatus = text => {
      updater.status = text;
      document.getElementById('minefox-update-status')?.setAttribute('label', text);
    };
    updater.check = async (interactive = true) => {
      if (updater.busy) return;
      updater.busy = true;
      try {
        setStatus('Checking Minefox updates…');
        const response = await fetch(FEED, {credentials:'omit',cache:'no-store',signal:AbortSignal.timeout(15000)});
        if (!response.ok) throw Error('Update service unavailable');
        const reader = response.body.getReader(), decoder = new TextDecoder();
        let text = '', size = 0;
        while (true) {
          const part = await reader.read(); if (part.done) break;
          size += part.value.byteLength;
          if (size > 24000) { await reader.cancel(); throw Error('Update metadata too large'); }
          text += decoder.decode(part.value,{stream:true});
        }
        text += decoder.decode();
        const data = await verifyEnvelope(JSON.parse(text));
        const runtime = Services.dirsvc.get('GreD', Ci.nsIFile);
        const current = (await IOUtils.readJSON(PathUtils.join(runtime.path,'minefox','runtime.json'))).version;
        if (Services.vc.compare(data.version,current) <= 0) { setStatus(`Minefox ${current} is up to date`); return {current,latest:data.version,newer:false}; }
        updater.available = data;
        const toolbar = document.getElementById("minefox-button");
        toolbar?.setAttribute("update-available", "true");
        toolbar?.setAttribute("tooltiptext", `Minefox ${data.version} is available`);
        setStatus(`Minefox ${data.version} is available`);
        if (interactive && Services.prompt.confirm(window,'Minefox update',`Minefox ${data.version} is available. Download and verify the update?`)) await updater.download(data,runtime.parent);
        return {current,latest:data.version,newer:true};
      } catch (error) { setStatus('Update could not be verified. Try again later.'); return {error:true}; }
      finally { updater.busy = false; }
    };
    updater.verifyDownload = async (path,data) => {
        if ((await IOUtils.stat(path)).size !== data.size) throw Error('Update size mismatch');
        const file = Cc['@mozilla.org/file/local;1'].createInstance(Ci.nsIFile); file.initWithPath(path);
        const stream = Cc['@mozilla.org/network/file-input-stream;1'].createInstance(Ci.nsIFileInputStream);
        stream.init(file,1,0,0);
        const hash = Cc['@mozilla.org/security/hash;1'].createInstance(Ci.nsICryptoHash);
        hash.init(hash.SHA256);
        let actual;
        try { hash.updateFromStream(stream,0xffffffff); actual = Array.from(hash.finish(false),c=>c.charCodeAt(0).toString(16).padStart(2,'0')).join(''); }
        finally { stream.close(); }
        if (actual !== data.sha256 || Date.parse(data.expires) <= Date.now()) throw Error('Update integrity rejected');
        return true;
    };
    updater.download = async (data, app) => {
      // Recheck authenticated metadata before any download or executable launch.
      if (data !== updater.available) throw Error('No verified update selected');
      if (!await IOUtils.exists(PathUtils.join(app.path,'unins000.exe'))) {
        Services.prompt.alert(window,'Portable Minefox','Use the portable ZIP from the Minefox release page to update this copy.'); return;
      }
      const directory = PathUtils.join(Services.env.get('LOCALAPPDATA'),'Minefox','Updates');
      await IOUtils.makeDirectory(directory,{permissions:0o700});
      const target = PathUtils.join(directory,`Minefox-Setup-${data.version}.exe`);
      for (const old of await IOUtils.getChildren(directory)) {
        if (/^Minefox-Setup-\d+\.\d+\.\d+\.exe$/.test(PathUtils.filename(old))) {
          try { await IOUtils.remove(old,{ignoreAbsent:true}); } catch {}
        }
      }
      await IOUtils.remove(target,{ignoreAbsent:true});
      const {Downloads} = ChromeUtils.importESModule('resource://gre/modules/Downloads.sys.mjs');
      setStatus(`Downloading Minefox ${data.version}…`);
      const download = await Downloads.createDownload({source:{url:data.url,isPrivate:true},target});
      download.onchange = () => { if (download.currentBytes > data.size) download.cancel(); };
      try {
        await download.start();
        await updater.verifyDownload(target,data);
        const file = Cc['@mozilla.org/file/local;1'].createInstance(Ci.nsIFile); file.initWithPath(target);
        setStatus(`Minefox ${data.version} is ready to install`);
        if (!Services.prompt.confirm(window,'Install Minefox update','The update is verified. Start the installer now? Save your work first; the installer may ask you to close Minefox.')) return;
        const process = Cc['@mozilla.org/process/util;1'].createInstance(Ci.nsIProcess); process.init(file);
        process.runwAsync([`/DIR=${app.path}`,'/NORESTART'],2,null,false);
      } catch (error) { await download.finalize(true); await IOUtils.remove(target,{ignoreAbsent:true}); throw error; }
    };
    state.checkMinefoxUpdates = () => updater.check(true);
    const button = document.getElementById('minefox-check-updates');
    if (button) { button.setAttribute('label','Check Minefox updates'); button.addEventListener('command',event=>{event.stopImmediatePropagation();updater.check(true);},true); }
    const timer = window.setTimeout(() => {
      if (!Services.prefs.getBoolPref('minefox.updates.enabled',true)) return;
      const last = Number(Services.prefs.getStringPref('minefox.updates.lastCheck','0'));
      if (Date.now()-last < 24*60*60*1000) return;
      Services.prefs.setStringPref('minefox.updates.lastCheck',String(Date.now()));
      updater.check(false);
    },30000);
    window.addEventListener('unload',()=>window.clearTimeout(timer),{once:true});
  };
  if (window.Minefox?.ready) ready();
  else { const observer = (subject,topic) => {if(subject!==window)return;Services.obs.removeObserver(observer,topic);window.setTimeout(ready,0);};Services.obs.addObserver(observer,'browser-delayed-startup-finished'); }
})();
