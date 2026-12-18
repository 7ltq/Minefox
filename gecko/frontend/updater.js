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
    const clearAvailable = () => {
      updater.available = null;
      const toolbar = document.getElementById('minefox-button');
      toolbar?.removeAttribute('update-available');
      toolbar?.setAttribute('tooltiptext','Minefox');
    };
    updater.check = async (interactive = true) => {
      if (updater.busy) return;
      updater.busy = true;
      clearAvailable();
      Services.prefs.setStringPref('minefox.updates.lastAttempt',String(Date.now()));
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
        const success = () => Services.prefs.setStringPref('minefox.updates.lastCheck',String(Date.now()));
        if (Services.vc.compare(data.version,current) <= 0) { success(); setStatus(`Minefox ${current} is up to date`); return {current,latest:data.version,newer:false}; }
        updater.available = data;
        const toolbar = document.getElementById("minefox-button");
        toolbar?.setAttribute("update-available", "true");
        toolbar?.setAttribute("tooltiptext", `Minefox ${data.version} is available`);
        setStatus(`Minefox ${data.version} is available`);
        await updater.download(data,runtime.parent,interactive);
        success();
        return {current,latest:data.version,newer:true};
      } catch (error) { clearAvailable(); setStatus('Update could not be verified. Try again later.'); return {error:true}; }
      finally { updater.busy = false; }
    };
    updater.showReadyDialog = (data,install) => {
        // The installer is already verified. Show an accessible modal in the foreground window.
        if(document.createElementNS){
          document.getElementById('minefox-update-dialog')?.remove();
          const html=tag=>document.createElementNS('http://www.w3.org/1999/xhtml',tag);
          const dialog=html('dialog');dialog.id='minefox-update-dialog';dialog.setAttribute('aria-labelledby','minefox-update-title');dialog.setAttribute('aria-describedby','minefox-update-description');
          const title=html('h2');title.id='minefox-update-title';title.textContent='A Minefox update is ready';
          const text=html('p');text.id='minefox-update-description';text.textContent=`Version ${data.version} has been downloaded and verified. Restart to install it and reopen your tabs.`;
          const actions=html('div');actions.className='actions';
          const later=html('button');later.textContent='Later';later.addEventListener('click',()=>dialog.close());
          const restart=html('button');restart.textContent='Restart to update';restart.className='primary';restart.addEventListener('click',()=>{restart.disabled=true;install().catch(error=>{console.error(error);text.textContent='The update could not be started. Try again.';}).finally(()=>{restart.disabled=false;});});
          actions.append(later,restart);dialog.append(title,text,actions);document.documentElement.append(dialog);
          dialog.addEventListener('close',()=>{document.documentElement.removeAttribute('minefox-update-open');dialog.remove();},{once:true});
          dialog.showModal();document.documentElement.setAttribute('minefox-update-open','true');later.focus();
        }
    };
    updater.verifyDownload = async (path,data) => {
        if ((await IOUtils.stat(path)).size !== data.size) throw Error('Update size mismatch');
        // Hash large installers off the browser UI thread, including at restart.
        const actual = await IOUtils.computeHexDigest(path, 'sha256');
        if (actual !== data.sha256 || !(Date.parse(data.expires) > Date.now())) throw Error('Update integrity rejected');
        return true;
    };
    updater.download = async (data, app, interactive = true) => {
      // Recheck authenticated metadata before any download or executable launch.
      if (data !== updater.available) throw Error('No verified update selected');
      const ready = updater.readyUpdate;
      if (ready?.version === data.version && ready.sha256 === data.sha256 &&
          ready.size === data.size && Date.parse(ready.expires) > Date.now()) {
        setStatus(`Minefox ${data.version} is ready to install`);
        return;
      }
      if (!await IOUtils.exists(PathUtils.join(app.path,'unins000.exe'))) {
        if (interactive) Services.prompt.alert(window,'Portable Minefox','Use the portable ZIP from the Minefox release page to update this copy.'); return;
      }
      const directory = PathUtils.join(Services.env.get('LOCALAPPDATA'),'Minefox','Updates');
      await IOUtils.makeDirectory(directory,{permissions:0o700});
      // Downloads from separate windows/profiles never share a mutable target.
      const target = PathUtils.join(directory,`Minefox-Setup-${data.version}-${crypto.randomUUID()}.exe`);
      const marker = target + '.active';
      await IOUtils.writeUTF8(marker,'Minefox update in progress');
      const cleanup = async () => {
        await IOUtils.remove(target,{ignoreAbsent:true}).catch(()=>{});
        await IOUtils.remove(marker,{ignoreAbsent:true}).catch(()=>{});
      };
      let download, launched = false;
      try {
        const staleBefore = Date.now() - 7*24*60*60*1000;
        for (const old of await IOUtils.getChildren(directory)) {
          if (!/^Minefox-Setup-\d+\.\d+\.\d+-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\.exe$/i.test(PathUtils.filename(old))) continue;
          try {
            const info = await IOUtils.stat(old);
            if (info.type === 'regular' && Number.isFinite(info.lastModified) && info.lastModified < staleBefore && !await IOUtils.exists(old+'.active')) {
              await IOUtils.remove(old,{ignoreAbsent:true});
            }
          } catch {} // Locked or unrecognized files are preserved.
        }
        const {Downloads} = ChromeUtils.importESModule('resource://gre/modules/Downloads.sys.mjs');
        setStatus(`Downloading Minefox ${data.version}…`);
        download = await Downloads.createDownload({source:{url:data.url,isPrivate:true},target});
        download.onchange = () => { if (download.currentBytes > data.size) download.cancel(); };
        await download.start();
        await updater.verifyDownload(target,data);
        const file = Cc['@mozilla.org/file/local;1'].createInstance(Ci.nsIFile); file.initWithPath(target);
        setStatus(`Minefox ${data.version} is ready to install`);
        let starting = false;
        const install = async () => {
          if (starting || updater.readyUpdate !== data) return;
          starting = true;
          try {
            await updater.verifyDownload(target,data);
            if (window.closed || updater.readyUpdate !== data) { starting = false; return; }
            const cancelled=Cc['@mozilla.org/supports-PRBool;1'].createInstance(Ci.nsISupportsPRBool);
            Services.obs.notifyObservers(cancelled,'quit-application-requested','restart');
            if (cancelled.data) { starting = false; return; }
            const process = Cc['@mozilla.org/process/util;1'].createInstance(Ci.nsIProcess); process.init(file);
            const args=[`/DIR=${app.path}`,'/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART','/CLOSEAPPLICATIONS','/MINEFOXUPDATE=1',`/MINEFOXPROFILE=${PathUtils.profileDir}`];
            Services.prefs.setBoolPref('browser.sessionstore.resume_session_once',true);
            process.runwAsync(args,args.length,null,false);
            Services.startup.quit(Ci.nsIAppStartup.eAttemptQuit);
          } catch (error) {
            starting = false;
            throw error;
          }
        };
        updater.readyUpdate=data;
        document.getElementById('minefox-update-banner')?.remove();
        let banner=null;
        if(!banner){
          banner=document.createXULElement('hbox');banner.id='minefox-update-banner';banner.setAttribute('align','center');
          banner.style.cssText='padding:8px 12px;background:var(--arrowpanel-background,Canvas);color:var(--arrowpanel-color,CanvasText);gap:12px;';
          const label=document.createXULElement('label');label.setAttribute('value',`Minefox ${data.version} is ready. Restart to finish updating.`);label.setAttribute('flex','1');
          const button=document.createXULElement('button');button.setAttribute('label','Restart to update');button.addEventListener('command',()=>install().catch(console.error));
          banner.append(label,button);document.getElementById('navigator-toolbox').after(banner);
        }
        if(!Services.focus || Services.focus.activeWindow===window)updater.showReadyDialog(data,install);
        else window.addEventListener('focus',()=>{if(updater.readyUpdate===data)updater.showReadyDialog(data,install);},{once:true});
        // Once the owner window closes, the old installer can age out.
        window.addEventListener('unload', () => IOUtils.remove(marker,{ignoreAbsent:true}).catch(()=>{}), {once:true});
        launched = true;
      } catch (error) {
        if (download) await download.finalize(true).catch(()=>{});
        throw error;
      } finally {
        if (!launched) await cleanup();
      }
    };
    state.checkMinefoxUpdates = () => updater.check(true);
    const button = document.getElementById('minefox-check-updates');
    if (button) { button.setAttribute('label','Check Minefox updates'); button.addEventListener('command',event=>{event.stopImmediatePropagation();updater.check(true);},true); }
    const automaticCheck = async () => {
      if (window.closed || updater.busy || Services.io.offline || !Services.prefs.getBoolPref('minefox.updates.enabled',true)) return;
      const now = Date.now();
      const lastSuccess = Number(Services.prefs.getStringPref('minefox.updates.lastCheck','0'));
      if (Number.isFinite(lastSuccess) && lastSuccess <= now && now-lastSuccess < 24*60*60*1000) return;
      const lastAttempt = Number(Services.prefs.getStringPref('minefox.updates.lastAttempt','0'));
      if (Number.isFinite(lastAttempt) && lastAttempt <= now && now-lastAttempt < 60*60*1000) return;
      await updater.check(false);
    };
    let interval;
    const timer = window.setTimeout(() => {
      automaticCheck().catch(error=>console.error('Minefox update check:',error));
      interval = window.setInterval(()=>automaticCheck().catch(error=>console.error('Minefox update check:',error)),60*60*1000);
    },30000);
    window.addEventListener('unload',()=>{
      window.clearTimeout(timer);
      if (interval !== undefined) window.clearInterval(interval);
    },{once:true});
  };
  if (window.Minefox?.ready) ready();
  else { const observer = (subject,topic) => {if(subject!==window)return;Services.obs.removeObserver(observer,topic);window.setTimeout(ready,0);};Services.obs.addObserver(observer,'browser-delayed-startup-finished'); }
})();
