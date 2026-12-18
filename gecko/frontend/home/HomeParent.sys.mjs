const DEFAULTS = { background: 'midnight', position: 'center', logo: true, search: true, shortcuts: true, wallpaper: '' };
const PRESETS = new Set(['midnight', 'ash', 'ocean', 'dusk']);
const clients = new Set();
let statePromise;
let loadProblem = null;
let changes = Promise.resolve();
let registered = false;
let connectionReported = false;
export function registerHomeActors(homeURI, parentURI, childURI) {
  if (registered) return;
  ChromeUtils.registerWindowActor('MinefoxHome', {
    parent: { esModuleURI: parentURI },
    child: { esModuleURI: childURI, events: { MinefoxHomeRequest: { wantUntrusted: true } } },
    allFrames: false,
    remoteTypes: ['file','web','webIsolated'],
    // The parent independently checks exact document identity and accepts only
    // bounded UI state/raster data; no arbitrary path or privileged operation.
    safeForUntrustedWebProcess: true,
    matches: [homeURI],
  });
  registered = true;
}

function appearance(input, base = DEFAULTS) {
  if (!input || typeof input !== 'object' || Array.isArray(input)) return { ...base };
  const value = { ...base };
  if (typeof input.background === 'string' && (PRESETS.has(input.background) || /^#[0-9a-f]{6}$/i.test(input.background))) value.background = input.background;
  if (['center','top'].includes(input.position)) value.position = input.position;
  for (const key of ['logo','search','shortcuts']) if (typeof input[key] === 'boolean') value[key] = input[key];
  if (input.wallpaper === '' || (typeof input.wallpaper === 'string' && input.wallpaper.length < 2800000 && /^data:image\/jpeg;base64,[a-z0-9+/=]+$/i.test(input.wallpaper))) value.wallpaper = input.wallpaper;
  return value;
}
function favorites(input) {
  if (!Array.isArray(input) || input.length > 8) throw Error('Invalid shortcuts');
  const seen = new Set();
  return input.map(item => {
    if (typeof item?.label !== 'string' || !item.label.trim() || item.label.length > 36 || typeof item.url !== 'string' || item.url.length > 8192) throw Error('Invalid shortcut');
    const url = new URL(item.url);
    if (!['https:','http:'].includes(url.protocol) || url.username || url.password || seen.has(url.href)) throw Error('Invalid shortcut URL');
    seen.add(url.href);
    return { label: item.label.trim(), url: url.href };
  });
}
const file = () => PathUtils.join(Services.dirsvc.get('ProfD', Ci.nsIFile).path, 'minefox-home.json');
async function load() {
  if (!statePromise) statePromise = (async () => {
    try {
      if ((await IOUtils.stat(file())).size > 3500000) throw Error('State exceeds limit');
      const saved = await IOUtils.readJSON(file());
      if (saved.schema !== 1) throw Error('Unknown New Tab state');
      return { schema: 1, legacyImported: !!saved.legacyImported, appearance: appearance(saved.appearance), favorites: favorites(saved.favorites || []) };
    } catch (error) {
      if (error.name !== 'NotFoundError') loadProblem = error;
      return { schema: 1, legacyImported: false, appearance: { ...DEFAULTS }, favorites: [] };
    }
  })();
  return statePromise;
}
const readColors = () => Object.fromEntries(Object.entries({toolbar:'#000000',sidebar:'#000000',address:'#080808',tab:'#25272d',accent:'#93b4e7'}).map(([key,fallback])=>[key,Services.prefs.getStringPref('minefox.colors.'+key,fallback)]));
const view = value => ({ chromeColors:readColors(), appearance: { ...value.appearance }, favorites: value.favorites.map(item => ({ ...item })), storageError: loadProblem ? 'Saved New Tab data could not be read. Restore defaults to recover; a backup will be kept.' : '' });
// Keep one immutable JPEG in the parent for display. Blob IPC lets new
// tabs share the bytes without serializing a multi-megabyte data URL.
// Explicit reads and profile files keep their original, portable JSON format.
let cachedPhoto;
function displayState(value, isPrivate = false) {
  const state = view(value);
  const source = state.appearance.wallpaper;
  if (!source || typeof Blob === 'undefined') {
    if (!isPrivate) cachedPhoto = null;
    return state;
  }
  if (source === cachedPhoto?.source) {
    state.appearance.wallpaper = cachedPhoto.blob;
  } else {
    let bytes;
    try {
      bytes = Uint8Array.fromBase64(source.slice(source.indexOf(',') + 1));
    } catch {
      // Invalid legacy data must not prevent the user opening customization.
      state.appearance.wallpaper = '';
      return state;
    }
    const blob = new Blob([bytes], {type: 'image/jpeg'});
    if (!isPrivate) cachedPhoto = {source, blob};
    state.appearance.wallpaper = blob;
  }
  return state;
}
function broadcast(sender, state) {
  for (const client of clients) {
    if (client === sender) continue; // The writer receives the query response.
    try {
      if (!client.isPrivate && client.trusted()) client.sendAsyncMessage('MinefoxHomeChanged', state);
    } catch {} // Window closed during notification.
  }
}
async function persist(value, sender) {
  await IOUtils.writeJSON(file(), value, { tmpPath: file()+'.tmp', permissions: 0o600 });
  statePromise = Promise.resolve(value);
  broadcast(sender, displayState(value));
}
function serialize(operation) {
  const pending = changes.then(operation);
  changes = pending.catch(() => {});
  return pending;
}
function encodeWallpaper(data) {
  if (typeof data !== 'string' || data.length > 11200000) throw Error('Image exceeds limit');
  const match = /^data:(image\/(?:png|jpeg|webp));base64,([a-z0-9+/=]+)$/i.exec(data);
  if (!match) throw Error('Unsupported image');
  const bytes = Uint8Array.fromBase64(match[2]);
  if (bytes.byteLength > 8*1024*1024) throw Error('Image exceeds limit');
  const tools = Cc['@mozilla.org/image/tools;1'].getService(Ci.imgITools);
  const image = tools.decodeImageFromArrayBuffer(bytes.buffer, match[1]);
  if (image.width < 1 || image.height < 1 || image.width*image.height > 24000000) throw Error('Image dimensions exceed limit');
  const scale = Math.min(1,1920/image.width,1080/image.height);
  const stream = tools.encodeScaledImage(image, 'image/jpeg', Math.max(1,Math.round(image.width*scale)), Math.max(1,Math.round(image.height*scale)), 'quality=82');
  const binary = Cc['@mozilla.org/binaryinputstream;1'].createInstance(Ci.nsIBinaryInputStream);
  binary.setInputStream(stream);
  try {
    const result = 'data:image/jpeg;base64,' + btoa(binary.readBytes(binary.available()));
    if (result.length >= 2800000) throw Error('Encoded image exceeds limit');
    return result;
  } finally { binary.close(); }
}

export class MinefoxHomeParent extends JSWindowActorParent {
  trusted() {
    const expected = Services.dirsvc.get('GreD', Ci.nsIFile);
    expected.append('minefox'); expected.append('home'); expected.append('index.html');
    return this.browsingContext === this.browsingContext.top && this.browsingContext.currentWindowGlobal === this.manager && this.manager.documentURI.spec === Services.io.newFileURI(expected).spec;
  }
  get isPrivate() { return this.manager.documentPrincipal.originAttributes.privateBrowsingId !== 0; }
  didDestroy() { clients.delete(this); }
  async receiveMessage(message) {
    if (message.name !== 'MinefoxHomeRequest' || !this.trusted()) throw Error('Untrusted New Tab request');
    const request = message.data;
    if (!request || !['read','appearance','favorites','wallpaper','resetAppearance','chromeColors'].includes(request.action)) throw Error('Unsupported request');
    clients.add(this);
    const isPrivate = this.isPrivate;
    return serialize(async () => {
      // Validation above binds the request to its initiating document. Finish an
      // accepted write even if the user immediately closes or leaves that tab.
      if(request.action==='chromeColors'){
        if(isPrivate)throw Error('Change browser colors in a regular window.');
        if (!request.colors || typeof request.colors !== 'object' || Array.isArray(request.colors)) throw Error('Invalid colors');
        const allowed=['toolbar','sidebar','address','tab','accent'];
        for(const [key,color] of Object.entries(request.colors||{})){
          if(!allowed.includes(key)||typeof color !== 'string'||!/^#[0-9a-f]{6}$/i.test(color))throw Error('Invalid browser color');
        }
        for(const [key,color] of Object.entries(request.colors||{}))Services.prefs.setStringPref('minefox.colors.'+key,color.toLowerCase());
        const patch = { colorsOnly: true, chromeColors: readColors() };
        broadcast(this, patch);
        return patch;
      }
      let value = isPrivate ? this.privateState ||= view(await load()) : await load();
      value = { ...value, appearance: { ...value.appearance }, favorites: value.favorites.map(item => ({ ...item })) };
      if (request.action === 'read') {
        if(!isPrivate && !connectionReported) { await IOUtils.writeJSON(PathUtils.join(PathUtils.profileDir,'minefox-home-status.json'),{connected:true,time:Date.now()},{tmpPath:PathUtils.join(PathUtils.profileDir,'minefox-home-status.json.tmp')}); connectionReported=true; }
        const legacy = request.legacy;
        if (!loadProblem && !isPrivate && !value.legacyImported && legacy && (legacy.appearance || legacy.favorites?.length)) {
          value.appearance = appearance(legacy.appearance);
          try { value.favorites = favorites(legacy.favorites || []); } catch {}
          value.legacyImported = true;
          await persist(value, this);
        }
        const data = request.display ? displayState(value, isPrivate) : view(value);
        return {...data,needsLegacyMigration:!isPrivate&&!loadProblem&&!value.legacyImported};
      }
      if (loadProblem && !isPrivate) {
        if (request.action !== 'resetAppearance') throw Error('Saved New Tab data needs explicit recovery');
        // Recovery is a user action, never an automatic overwrite of unknown or
        // corrupt data. Keep the original bytes before replacing this one file.
        await IOUtils.copy(file(), file()+'.recovery-'+Date.now()+'.json');
        try { value.favorites = favorites((await IOUtils.readJSON(file())).favorites || []); } catch {}
      }
      if (request.action === 'resetAppearance') value.appearance = { ...DEFAULTS };
      else if (request.action === 'appearance') {
        // Wallpaper data can only enter through raster decoding or legacy migration.
        const input = { ...request.appearance };
        if (input.wallpaper !== '') delete input.wallpaper;
        value.appearance = appearance(input,value.appearance);
      } else if (request.action === 'favorites') value.favorites = favorites(request.favorites);
      else value.appearance.wallpaper = encodeWallpaper(request.image);
      value.legacyImported = true;
      if (isPrivate) this.privateState = value;
      else {
        const previousProblem = loadProblem;
        try { loadProblem = null; await persist(value, this); }
        catch (error) { loadProblem = previousProblem; throw error; }
      }
      return request.display ? displayState(value, isPrivate) : view(value);
    });
  }
}
