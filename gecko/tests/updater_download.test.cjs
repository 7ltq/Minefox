const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const crypto = require('node:crypto');

const directory = 'C:/Minefox/Updates';
const version = '0.20.0';
const oldName = id => `${directory}/Minefox-Setup-${version}-${id}.exe`;
const staleTime = Date.now() - 8*24*60*60*1000;
const source = fs.readFileSync(path.join(__dirname,'../frontend/updater.js'),'utf8')
  .replace('__MINEFOX_UPDATE_KEY__','{}');

function sharedFiles() {
  const files = new Map(), removed = [], pending = [], launches = [];
  return {files,removed,pending,launches};
}
function windowUpdater(shared, {confirm = false, fail = false, cancelQuit = false} = {}) {
  const {files,removed,pending,launches} = shared;
  const IOUtils = {
    exists:async name=>name.endsWith('unins000.exe') || files.has(name),
    makeDirectory:async()=>{},
    writeUTF8:async name=>files.set(name,{type:'regular',lastModified:Date.now()}),
    getChildren:async()=>[...files.keys()],
    stat:async name=>files.get(name),
    remove:async name=>{removed.push(name);files.delete(name);},
  };
  const updaterState = {ready:true};
  const nodes=[];let quits=0;
  const createNode=()=>{const n={style:{},attributes:{},events:{},setAttribute(k,v){this.attributes[k]=v;},addEventListener(k,v){this.events[k]=v;},append(){},after(){},remove(){nodes.splice(nodes.indexOf(this),1);}};nodes.push(n);return n;};
  const createFile = () => ({initWithPath(value){this.path=value;}});
  const context = {
    crypto:crypto.webcrypto,atob,Uint8Array,TextDecoder,Date,
    window:{Minefox:updaterState,setTimeout:()=>1,addEventListener:()=>{}},
    document:{getElementById:id=>id==='navigator-toolbox'?{after(){}}:nodes.find(n=>n.id===id),createXULElement:createNode},
    Services:{prefs:{setBoolPref(){}},env:{get:()=> 'C:'},obs:{notifyObservers(value){value.data=cancelQuit;}},startup:{quit(){quits++;}},prompt:{alert:()=>{},confirm:()=>confirm}},
    IOUtils,
    PathUtils:{join:(...items)=>items.join('/'),filename:name=>name.split('/').pop()},
    Ci:{nsIFile:{},nsIProcess:{},nsISupportsPRBool:{},nsIAppStartup:{eAttemptQuit:1}},
    Cc:{'@mozilla.org/supports-PRBool;1':{createInstance:()=>({data:false})},
      '@mozilla.org/file/local;1':{createInstance:createFile},
      '@mozilla.org/process/util;1':{createInstance:()=>({init(file){this.path=file.path;},runwAsync(args,count,observer){launches.push({path:this.path,args,count,observer});}})},
    },
    ChromeUtils:{importESModule:()=>({Downloads:{createDownload:async ({target})=>({
      start:()=>new Promise((resolve,reject)=>{
        files.set(target,{type:'regular',lastModified:Date.now()});
        pending.push({target,resolve:()=>fail?reject(Error('download interrupted')):resolve()});
      }),
      finalize:async()=>{},cancel:async()=>{},
    })}})},
  };
  vm.runInNewContext(source,context);
  const updater=updaterState.updater;
  updater.verifyDownload=async()=>true;
  const data={version,size:123,url:'https://github.com/7ltq/Minefox/example.exe'};
  updater.available=data;
  return {updater,click:()=>nodes.find(n=>n.attributes.label==='Restart to update').events.command(),quits:()=>quits,download:()=>updater.download(data,{path:'C:/installed/Minefox'})};
}
async function until(predicate) {
  for(let i=0;i<100;i++){if(predicate())return;await new Promise(resolve=>setImmediate(resolve));}
  throw Error('Async updater did not reach expected state');
}
test('concurrent windows retain each other’s active and recent downloads',async()=>{
  const shared=sharedFiles();
  const stale=oldName('11111111-1111-1111-1111-111111111111');
  const marked=oldName('22222222-2222-2222-2222-222222222222');
  const recent=oldName('33333333-3333-3333-3333-333333333333');
  const folder=oldName('44444444-4444-4444-4444-444444444444');
  const legacy=`${directory}/Minefox-Setup-${version}.exe`;
  shared.files.set(stale,{type:'regular',lastModified:staleTime});
  shared.files.set(marked,{type:'regular',lastModified:staleTime});shared.files.set(marked+'.active',{type:'regular',lastModified:staleTime});
  shared.files.set(recent,{type:'regular',lastModified:Date.now()});
  shared.files.set(folder,{type:'directory',lastModified:staleTime});
  shared.files.set(legacy,{type:'regular',lastModified:staleTime});
  shared.files.set(`${directory}/personal.exe`,{type:'regular',lastModified:staleTime});
  const first=windowUpdater(shared).download();
  await until(()=>shared.pending.length===1);
  const firstTarget=shared.pending[0].target;
  shared.files.get(firstTarget).lastModified=staleTime; // A long-running download still has a marker.
  const second=windowUpdater(shared).download();
  await until(()=>shared.pending.length===2);
  const secondTarget=shared.pending[1].target;
  assert.notEqual(firstTarget,secondTarget);
  assert.ok(shared.files.has(firstTarget));assert.ok(shared.files.has(firstTarget+'.active'));
  assert.deepEqual(shared.removed,[stale]);
  for(const name of [marked,recent,folder,legacy,`${directory}/personal.exe`])assert.ok(shared.files.has(name));
  shared.pending.forEach(item=>item.resolve());
  await Promise.all([first,second]);
  for(const name of [firstTarget,secondTarget]){assert.ok(shared.files.has(name));assert.ok(shared.files.has(name+'.active'));}
});
test('verified update waits for the banner action, then starts silent setup and regular quit',async()=>{
 const shared=sharedFiles(),h=windowUpdater(shared),run=h.download();
 await until(()=>shared.pending.length===1);shared.pending[0].resolve();await run;
 assert.equal(shared.launches.length,0);assert.equal(h.quits(),0);
 await h.click();assert.equal(shared.launches.length,1);assert.equal(h.quits(),1);
 assert.ok(shared.launches[0].args.includes('/VERYSILENT'));assert.ok(shared.launches[0].args.includes('/MINEFOXUPDATE=1'));
});
test('cancelled normal quit does not launch setup',async()=>{
 const shared=sharedFiles(),h=windowUpdater(shared,{cancelQuit:true}),run=h.download();
 await until(()=>shared.pending.length===1);shared.pending[0].resolve();await run;
 await h.click();assert.equal(shared.launches.length,0);assert.equal(h.quits(),0);
});

test('failed download removes only its own target and active marker',async()=>{
  const shared=sharedFiles(), run=windowUpdater(shared,{fail:true}).download();
  await until(()=>shared.pending.length===1);
  shared.pending[0].resolve();await assert.rejects(run,/download interrupted/);
  const target=shared.pending[0].target;
  assert.deepEqual(new Set(shared.removed),new Set([target,target+'.active']));
});

test('repeated restart clicks share the in-flight verification and launch once',async()=>{
  const shared=sharedFiles(),h=windowUpdater(shared),run=h.download();
  await until(()=>shared.pending.length===1);
  shared.pending[0].resolve();await run;
  await Promise.all([h.click(),h.click()]);
  assert.equal(shared.launches.length,1);
  assert.equal(h.quits(),1);
});
