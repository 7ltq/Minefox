"use strict";

(() => {
  const form = document.getElementById("search-form");
  const input = document.getElementById("search-input");
  const error = document.getElementById("search-error");
  if (!form || !input || !error) return;

  const clearError = () => {
    error.hidden = true;
    error.textContent = "";
    input.removeAttribute("aria-invalid");
  };

  input.addEventListener("input", clearError);
  form.addEventListener("submit", event => {
    clearError();
    const raw = input.value;
    const value = raw.trim();
    let message = "";
    if (!value) message = "Enter a search term or a web address.";
    else if (raw.length > 8192 || /[\u0000-\u001f\u007f]/u.test(raw)) {
      message = "This input contains invalid characters.";
    }

    const explicitScheme = /^([a-z][a-z0-9+.-]*):/iu.exec(value);
    const webScheme = /^https?:\/\//iu.test(value);
    const searchOperator = /^(site|intitle|inurl|filetype):/iu.test(value);
    const unsafeScheme = /^(javascript|data|file|vbscript|chrome|resource|about|moz-extension|view-source|mailto|tel):/iu.test(value);
    const authority = value.split(/[/?#]/u)[0];
    const host = !/\s/u.test(value) && (
      /^(?:localhost|(?:[\p{L}\p{N}-]+\.)+[\p{L}\p{N}-]+)(?::\d+)?$/u.test(authority) ||
      /^\[[0-9a-f:]+\](?::\d+)?$/iu.test(authority)
    );

    if (!message && !webScheme && explicitScheme && !host && !searchOperator && (unsafeScheme || !/\s/u.test(value))) {
      message = "Use https:// or http://, or enter a search term.";
    }
    if (!message && (webScheme || host)) {
      try {
        const url = new URL(webScheme ? value : `https://${value}`);
        if (!/^https?:$/u.test(url.protocol) || !url.hostname || url.username || url.password || value.includes("\\")) {
          throw new Error("unsupported address");
        }
        event.preventDefault();
        window.location.assign(url.href);
        return;
      } catch {
        message = "Check the address. Addresses with embedded credentials cannot be opened.";
      }
    }
    if (message) {
      event.preventDefault();
      error.textContent = message;
      error.hidden = false;
      input.setAttribute("aria-invalid", "true");
      input.focus();
    } else {
      // The form's normal GET submission remains the no-JavaScript fallback.
      input.value = value;
    }
  });
})();


// Only the packaged homepage receives this profile-scoped actor bridge.
(() => {
  const pending = new Map(), listeners = new Set();
  let sequence = 0, writing = 0;
  document.documentElement.dataset.homeSaving = 'false';
  const readLegacy=()=>{
    const legacy={};
    try{legacy.appearance=JSON.parse(localStorage.getItem('minefox.home.appearance.v1')||'null');}catch{}
    try{legacy.favorites=JSON.parse(localStorage.getItem('minefox.favorites.v1')||'[]');}catch{}
    return legacy;
  };
  const layoutKey='minefox.home.layout.v1';
  const layoutOnly=value=>{
    const layout={};
    if(typeof value?.background === 'string' && (['midnight','ash','ocean','dusk'].includes(value.background)||/^#[0-9a-f]{6}$/i.test(value.background)))layout.background=value.background;
    if(['center','top'].includes(value?.position))layout.position=value.position;
    for(const key of ['logo','search','shortcuts'])if(typeof value?.[key]==='boolean')layout[key]=value[key];
    return layout;
  };
  let cachedLayout={};
  try{cachedLayout=layoutOnly(JSON.parse(localStorage.getItem(layoutKey)||'{}'));}catch{}
  const store = window.MinefoxHomeStore = {
    available: false,
    state: { appearance: cachedLayout, favorites: [] },
    subscribe(callback) { listeners.add(callback); return () => listeners.delete(callback); },
    request(action, data = {}) {
      const promise = new Promise((resolve,reject) => {
        const id = String(++sequence);
        const timer = window.setTimeout(() => { pending.delete(id); reject(Error('New Tab storage did not respond.')); }, 5000);
        const message=JSON.stringify({id,action,...data});
        pending.set(id,{resolve,reject,timer,message,action,acknowledged:false});
        document.dispatchEvent(new CustomEvent('MinefoxHomeRequest',{detail:message,bubbles:true}));
      });
      if (action !== 'read') {
        writing++; document.documentElement.dataset.homeSaving = 'true';
        const finish = () => { writing--; document.documentElement.dataset.homeSaving = writing ? 'true' : 'false'; };
        promise.then(finish, finish);
      }
      return promise;
    },
  };
  window.addEventListener('MinefoxHomeResponse', event => {
    const result = event.detail;
    if (!result || typeof result !== 'object') return;
    if(result.acknowledged && pending.has(result.id)){pending.get(result.id).acknowledged=true;return;}
    if(result.ready && !store.available){for(const request of pending.values()){if(request.action==='read'&&!request.acknowledged)document.dispatchEvent(new CustomEvent('MinefoxHomeRequest',{detail:request.message,bubbles:true}));}}
    if (result.state?.colorsOnly) {
      store.state.chromeColors = result.state.chromeColors;
      for (const listener of listeners) listener(result.state);
    } else if (result.state) {
      store.available = true; store.state = result.state;
      if(!result.state.storageError)try{const layout=JSON.stringify(layoutOnly(result.state.appearance));if(localStorage.getItem(layoutKey)!==layout)localStorage.setItem(layoutKey,layout);}catch{}
      for (const listener of listeners) listener(result.state);
    }
    if (!result.id || !pending.has(result.id)) return;
    const request = pending.get(result.id); pending.delete(result.id); window.clearTimeout(request.timer);
    if (result.error) request.reject(Error(result.error)); else request.resolve(result.state);
  });
  document.documentElement.dataset.homeReady = 'false';
  let connecting;
  store.connect = () => connecting ||= (async()=>{
    for(let attempt=0;attempt<3;attempt++){
      try{
        let state=await store.request('read', {display: true});
        if(state.needsLegacyMigration){const legacy=readLegacy();if(legacy.appearance||legacy.favorites?.length)state=await store.request('read',{legacy, display: true});}
        return state;
      }
      catch{await new Promise(resolve=>window.setTimeout(resolve,300));}
    }
    // Even when the actor is unavailable, treat old file storage as untrusted.
    const legacy = readLegacy();
    const appearance = layoutOnly(legacy.appearance);
    const image = legacy.appearance?.wallpaper;
    if (typeof image === 'string' && image.length < 2800000 && /^data:image\/jpeg;base64,[a-z0-9+/=]+$/i.test(image)) appearance.wallpaper = image;
    const favorites = [];
    if (Array.isArray(legacy.favorites)) for (const item of legacy.favorites.slice(0, 8)) {
      if (typeof item?.label !== 'string' || !item.label.trim() || item.label.length > 36 ||
          typeof item.url !== 'string' || item.url.length > 8192) continue;
      try {
        const url = new URL(item.url);
        if (['https:', 'http:'].includes(url.protocol) && !url.username && !url.password) {
          favorites.push({ label: item.label.trim(), url: url.href });
        }
      } catch {}
    }
    store.state = { appearance, favorites };
    for (const listener of listeners) listener(store.state);
    return store.state;
  })().finally(()=>{connecting=null;document.documentElement.dataset.homeReady='true';document.documentElement.dataset.homeStorage=store.available?'profile':'local';});
  store.ready=store.connect();

})();

// Favorites stay in this browser profile; no remote icons or sync requests.
(() => {
  const store = window.MinefoxHomeStore;
  const KEY = 'minefox.favorites.v1', grid = document.getElementById('favorites');
  const dialog = document.getElementById('favorite-dialog'), form = document.getElementById('favorite-form');
  const list = document.getElementById('favorite-list'), error = document.getElementById('favorite-error');
  const safeURL = value => { const url = new URL(value); if (!['https:', 'http:'].includes(url.protocol) || url.username || url.password) throw Error(); return url.href; };
  let favorites = [];
  const save = async () => {
    try {
      if (store.available) await store.request('favorites', { favorites, display: true });
      else localStorage.setItem(KEY, JSON.stringify(favorites));
      return true;
    } catch { error.textContent = 'Shortcuts could not be saved.'; error.hidden = false; return false; }
  };
  const render = () => {
    grid.replaceChildren(); list.replaceChildren(); grid.hidden = favorites.length === 0;
    favorites.forEach((favorite,index) => {
      const a = document.createElement('a'); a.className = 'favorite'; a.href = favorite.url; a.title = favorite.url;
      const letter = document.createElement('span'); letter.className='letter'; letter.textContent = favorite.label[0].toLocaleUpperCase();
      const label = document.createElement('span'); label.className='label'; label.textContent=favorite.label; a.append(letter,label); grid.append(a);
      const row=document.createElement('div'), text=document.createElement('span'), remove=document.createElement('button'); text.textContent=favorite.label;
      remove.type='button'; remove.textContent='×'; remove.setAttribute('aria-label',favorite.label+' — remove');
      remove.addEventListener('click',async()=>{ favorites.splice(index,1);render();await save(); }); row.append(text,remove);list.append(row);
    });
  };
  document.getElementById('manage-favorites').addEventListener('click',()=>{ document.getElementById('customize-panel').close();error.hidden=true;render();dialog.showModal(); });
  document.getElementById('close-dialog').addEventListener('click',()=>dialog.close());
  form.addEventListener('submit',async event=>{
    event.preventDefault(); error.hidden=true; const data=new FormData(form),label=String(data.get('label')).trim(),address=String(data.get('address')).trim();
    try {
      if (!label || label.length>36 || address.length>8192 || /[\u0000-\u0020\u007f\\]/u.test(address)) throw Error();
      if (/^[a-z][a-z0-9+.-]*:/iu.test(address) && !/^https?:\/\//iu.test(address) && !/^[^/:]+:\d+(?:[/?#]|$)/u.test(address)) throw Error();
      const url=safeURL(/^https?:\/\//i.test(address)?address:'https://'+address);
      if(favorites.length>=8) { error.textContent='You can save up to eight favorites.';error.hidden=false;return; }
      if(favorites.some(item=>item.url===url)){error.textContent='This website is already saved.';error.hidden=false;return;}
      favorites.push({label,url});if (!await save()) return;render();form.reset();dialog.close();
    } catch { error.textContent='Enter a name and a valid web address.';error.hidden=false; }
  });
  store.subscribe(state => {
    if (!state.favorites) return;
    favorites = state.favorites;
    render();
  });
})();

// New-tab appearance is stored in the browser profile, independent of install path.
(() => {
  const store = window.MinefoxHomeStore;
  const KEY = 'minefox.home.appearance.v1';
  const defaults = { background: 'midnight', position: 'center', logo: true, search: true, shortcuts: true, wallpaper: '' };
  const colors = new Set(['midnight', 'ash', 'ocean', 'dusk']);
  const panel = document.getElementById('customize-panel');
  const status = document.getElementById('customize-status');
  let settings = { ...defaults, ...store.state.appearance };
  let displayedWallpaper = '', objectURL;
  const syncWallpaper = () => {
    const next = settings.wallpaper;
    if (displayedWallpaper === next) return;
    if (objectURL) URL.revokeObjectURL(objectURL);
    objectURL = next instanceof Blob ? URL.createObjectURL(next) : null;
    displayedWallpaper = next;
    const root = document.documentElement;
    if (next) root.style.setProperty('--wallpaper', `url("${objectURL || next}")`);
    else root.style.removeProperty('--wallpaper');
    root.toggleAttribute('has-wallpaper', !!next);
  };
  document.addEventListener('visibilitychange', syncWallpaper);
  const apply = () => {
    const root = document.documentElement;
    root.dataset.background = settings.background;
    if (/^#[0-9a-f]{6}$/i.test(settings.background)) root.style.setProperty('--background', settings.background);
    else root.style.removeProperty('--background');
    root.dataset.position = settings.position;
    for (const key of ['logo','search','shortcuts']) root.dataset[key] = settings[key] ? 'on' : 'off';
    syncWallpaper();
    document.getElementById('remove-wallpaper').disabled = !settings.wallpaper;
  };
  let pendingSave = Promise.resolve();
  const save = (changes = settings) => {
    apply();
    if (store.available) {
      const appearance = { ...changes }; if (appearance.wallpaper) delete appearance.wallpaper;
      pendingSave = store.request('appearance', { appearance, display: true }).then(() => { status.textContent = ''; }).catch(() => { status.textContent = 'Changes could not be saved. Try again.'; });
    } else {
      try { localStorage.setItem(KEY, JSON.stringify(settings)); status.textContent = 'These changes are saved for this browser location only.'; }
      catch { status.textContent = 'Changes apply in this tab, but could not be saved.'; }
    }
  };
  const syncControls = () => {
    for (const radio of panel.querySelectorAll('[name="background"]')) radio.checked = radio.value === settings.background;
    const color = /^#[0-9a-f]{6}$/i.test(settings.background) ? settings.background : ({midnight:'#18191d',ash:'#292b30',ocean:'#152c36',dusk:'#2a2338'}[settings.background]);
    document.getElementById('custom-color').value = color;
    document.getElementById('color-eyedropper').value = color;
    document.getElementById('custom-color-hex').value = color;
    document.getElementById('home-position').value = settings.position;
    for (const key of ['logo','search','shortcuts']) document.getElementById('show-'+key).checked = settings[key];
  };
  document.getElementById('customize').addEventListener('click', () => { syncControls(); panel.showModal(); });
  document.getElementById('close-customize').addEventListener('click', async () => { await pendingSave; panel.close(); });
  panel.addEventListener('change', event => {
    const node = event.target;
    let changes;
    if (node.name === 'background' && colors.has(node.value)) { settings.background = node.value; settings.wallpaper = ''; changes = { background: node.value, wallpaper: '' }; }
    else if (node.id === 'home-position') { settings.position = node.value; changes = { position: node.value }; }
    else {
      const key = node.id.replace('show-', '');
      if (!['logo','search','shortcuts'].includes(key)) return;
      settings[key] = node.checked; changes = { [key]: node.checked };
    }
    save(changes);
  });
  for (const id of ['custom-color','custom-color-hex','color-eyedropper']) {
    document.getElementById(id).addEventListener('input', event => {
      const value = event.target.value.trim();
      event.target.setCustomValidity(/^#[0-9a-f]{6}$/i.test(value) ? '' : 'Enter a six-digit HEX color, such as #18191d.');
      if (!/^#[0-9a-f]{6}$/i.test(value)) return;
      settings.background = value.toLowerCase(); settings.wallpaper = ''; save({ background: settings.background, wallpaper: '' });
      for (const control of ['custom-color','custom-color-hex','color-eyedropper']) { document.getElementById(control).value = settings.background; document.getElementById(control).title = settings.background; }
      for (const radio of panel.querySelectorAll('[name=background]')) radio.checked = false;
    });
  }
  const upload = document.getElementById('wallpaper-file');
  document.getElementById('choose-wallpaper').addEventListener('click', () => upload.click());
  upload.addEventListener('change', async () => {
    const file = upload.files[0]; if (!file) return;
    try {
      if (!['image/png','image/jpeg','image/webp'].includes(file.type) || file.size > 8*1024*1024) throw Error('Choose a PNG, JPEG or WebP image smaller than 8 MB.');
      if (!store.available) { status.textContent='Connecting to New Tab storage…'; await store.connect(); }
      if (!store.available) throw Error('New Tab storage is temporarily unavailable. Reload this tab and try again.');
      // Pass original raster bytes. Canvas extraction is deliberately avoided:
      // fingerprinting protection may replace extracted pixels with noise.
      const image = await new Promise((resolve,reject) => {
        const reader = new FileReader(); reader.onload = () => resolve(reader.result); reader.onerror = reject; reader.readAsDataURL(file);
      });
      status.textContent = 'Saving wallpaper�';
      // Use the portable image response for the tab that chose the file.
      // Other tabs can continue sharing the cached Blob.
      await store.request('wallpaper', { image });
      status.textContent = 'Wallpaper saved.';

    } catch (error) { status.textContent = error.message || 'This image could not be opened.'; }
    finally { upload.value = ''; }
  });
  document.getElementById('remove-wallpaper').addEventListener('click', () => { settings.wallpaper = ''; save({ wallpaper: '' }); });
  document.getElementById('reset-appearance').addEventListener('click', async () => {
    if (store.available) {
      try { pendingSave = store.request('resetAppearance'); await pendingSave; status.textContent = ''; }
      catch { status.textContent = 'Defaults could not be restored. Your saved data was kept.'; }
    } else { settings = { ...defaults }; save(); syncControls(); }
  });
  const update = state => {
    if (!state.appearance) return;
    settings = { ...defaults, ...state.appearance };
    apply(); syncControls();
    status.textContent = state.storageError || '';
  };
  store.subscribe(update);
  apply();
})();

document.getElementById('customize').addEventListener('click', () => {
 const panel=document.getElementById('customize-panel'),store=window.MinefoxHomeStore;
 const section=document.createElement('section'),title=document.createElement('h3');title.textContent='Browser colors';section.append(title);
 const palette=['#000000','#18191d','#30343b','#f5f5f7','#ffffff','#93b4e7','#0071e3','#ad8bea','#e68aaf','#e69d62','#67b39a'];
 for(const [key,label] of [['toolbar','Browser bars'],['sidebar','Left sidebar'],['address','Address bar'],['tab','Selected tab'],['accent','Address accent']]){
  const row=document.createElement('div');row.className='browser-color-row';
  const name=document.createElement('label');name.textContent=label;
  const hex=document.createElement('input');hex.type='text';hex.maxLength=7;hex.id='chrome-color-'+key;hex.setAttribute('aria-label',label+' HEX');hex.spellcheck=false;name.htmlFor=hex.id;
  const choices=document.createElement('div');choices.className='browser-color-swatches';
  const save=async color=>{try{await store.request('chromeColors',{colors:{[key]:color}});hex.setCustomValidity('');}catch{hex.setCustomValidity('Use a regular window and a six-digit HEX color.');hex.reportValidity();}};
  for(const color of palette){const button=document.createElement('button');button.type='button';button.style.background=color;button.title=color;button.setAttribute('aria-label',label+' '+color);choices.append(button);}
  choices.addEventListener('click',event=>{if(event.target.matches('button'))save(event.target.title);});
  hex.addEventListener('change',()=>{if(/^#[0-9a-f]{6}$/i.test(hex.value))save(hex.value);else{hex.setCustomValidity('Enter a six-digit HEX color.');hex.reportValidity();}});
  const picker=document.createElement('input');picker.type='color';picker.id='chrome-picker-'+key;picker.setAttribute('aria-label',label+' color picker');picker.title='Choose any color';picker.addEventListener('input',()=>save(picker.value));
  const sync = state => {
    if (state.chromeColors?.[key]) hex.value = picker.value = state.chromeColors[key];
  };
  sync(store.state);
  store.subscribe(sync);
  row.append(picker);
  row.append(name,hex,choices);section.append(row);
 }
 panel.insertBefore(section,panel.querySelector('section'));
}, { once: true });
