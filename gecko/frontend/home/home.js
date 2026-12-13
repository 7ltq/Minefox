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


// Favorites stay in this browser profile; no remote icons or sync requests.
(() => {
  const KEY = 'minefox.favorites.v1', grid = document.getElementById('favorites');
  const dialog = document.getElementById('favorite-dialog'), form = document.getElementById('favorite-form');
  const list = document.getElementById('favorite-list'), error = document.getElementById('favorite-error');
  const safeURL = value => { const url = new URL(value); if (!['https:', 'http:'].includes(url.protocol) || url.username || url.password) throw Error(); return url.href; };
  let favorites = [];
  try { const raw = JSON.parse(localStorage.getItem(KEY) || '[]'); if (Array.isArray(raw)) favorites = raw.filter(item => { try { return typeof item.label === 'string' && item.label.trim() && item.label.length <= 36 && item.url.length <= 8192 && safeURL(item.url); } catch { return false; } }).slice(0,8); } catch {}
  const save = () => { try { localStorage.setItem(KEY, JSON.stringify(favorites)); } catch { error.textContent = 'Favorites cannot be saved permanently in this window.'; error.hidden = false; } };
  const render = () => {
    grid.replaceChildren(); list.replaceChildren(); grid.hidden = favorites.length === 0;
    favorites.forEach((favorite,index) => {
      const a = document.createElement('a'); a.className = 'favorite'; a.href = favorite.url; a.title = favorite.url;
      const letter = document.createElement('span'); letter.className='letter'; letter.textContent = favorite.label[0].toLocaleUpperCase();
      const label = document.createElement('span'); label.className='label'; label.textContent=favorite.label; a.append(letter,label); grid.append(a);
      const row=document.createElement('div'), text=document.createElement('span'), remove=document.createElement('button'); text.textContent=favorite.label;
      remove.type='button'; remove.textContent='×'; remove.setAttribute('aria-label',favorite.label+' — remove');
      remove.addEventListener('click',()=>{ favorites.splice(index,1);save();render(); }); row.append(text,remove);list.append(row);
    });
  };
  document.getElementById('customize').addEventListener('click',()=>{ error.hidden=true;render();dialog.showModal(); });
  document.getElementById('close-dialog').addEventListener('click',()=>dialog.close());
  form.addEventListener('submit',event=>{
    event.preventDefault(); error.hidden=true; const data=new FormData(form),label=String(data.get('label')).trim(),address=String(data.get('address')).trim();
    try {
      if (!label || label.length>36 || address.length>8192 || /[\u0000-\u0020\u007f\\]/u.test(address)) throw Error();
      if (/^[a-z][a-z0-9+.-]*:/iu.test(address) && !/^https?:\/\//iu.test(address) && !/^[^/:]+:\d+(?:[/?#]|$)/u.test(address)) throw Error();
      const url=safeURL(/^https?:\/\//i.test(address)?address:'https://'+address);
      if(favorites.length>=8) { error.textContent='You can save up to eight favorites.';error.hidden=false;return; }
      if(favorites.some(item=>item.url===url)){error.textContent='This website is already saved.';error.hidden=false;return;}
      favorites.push({label,url});save();render();form.reset();dialog.close();
    } catch { error.textContent='Enter a name and a valid web address.';error.hidden=false; }
  });
  render();
})();
