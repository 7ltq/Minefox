const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const crypto = require('node:crypto');
const {publicKey, privateKey} = crypto.generateKeyPairSync('rsa',{modulusLength:2048});
const source = fs.readFileSync(path.join(__dirname,'../frontend/updater.js'),'utf8')
  .replace('__MINEFOX_UPDATE_KEY__',JSON.stringify(publicKey.export({format:'jwk'})));
const HOUR=60*60*1000;
function harness() {
  const state={now:Date.now(),version:'0.20.0',fail:false,calls:0,offline:false};
  const prefs=new Map(),attributes=new Map(),timeouts=[],intervals=[],cleared=[],listeners={};
  class Clock extends Date {static now(){return state.now;}}
  const toolbar={setAttribute:(key,value)=>attributes.set(key,value),removeAttribute:key=>attributes.delete(key)};
  const browser={Minefox:{ready:true},closed:false,
    setTimeout:(callback,delay)=>{timeouts.push({callback,delay});return timeouts.length;},
    setInterval:(callback,delay)=>{intervals.push({callback,delay});return intervals.length+100;},
    clearTimeout:id=>cleared.push(id),clearInterval:id=>cleared.push(id),
    addEventListener:(name,callback)=>{listeners[name]=callback;},
  };
  const context={window:browser,crypto:crypto.webcrypto,atob,Uint8Array,TextDecoder,Date:Clock,
    console,AbortSignal,
    document:{getElementById:id=>id==='minefox-button'?toolbar:null},
    Services:{
      prefs:{getBoolPref:(name,fallback)=>prefs.has(name)?prefs.get(name):fallback,
        getStringPref:(name,fallback)=>prefs.has(name)?prefs.get(name):fallback,
        setStringPref:(name,value)=>prefs.set(name,value)},
      io:{get offline(){return state.offline;}},dirsvc:{get:()=>({path:'C:/app/runtime'})},
      vc:{compare:(a,b)=>{const aa=a.split('.').map(Number),bb=b.split('.').map(Number);for(let i=0;i<3;i++){if(aa[i]!==bb[i])return aa[i]-bb[i];}return 0;}},
    },
    Ci:{nsIFile:{}},PathUtils:{join:(...items)=>items.join('/')},
    IOUtils:{readJSON:async()=>({version:'0.20.0'})},
    fetch:async()=>{
      state.calls++;if(state.fail)throw Error('offline');
      const payload=Buffer.from(JSON.stringify({schema:1,version:state.version,
        url:`https://github.com/7ltq/Minefox/releases/download/v${state.version}/Minefox-Setup-${state.version}-windows-x64.exe`,
        size:123,sha256:'a'.repeat(64),expires:new Date(state.now+30*24*HOUR).toISOString()}));
      const bytes=Buffer.from(JSON.stringify({payload:payload.toString('base64'),signature:crypto.sign('sha256',payload,privateKey).toString('base64')}));
      let sent=false;
      return {ok:true,body:{getReader:()=>({read:async()=>sent?{done:true}:(sent=true,{done:false,value:bytes}),cancel:async()=>{}})}};
    },
  };
  vm.runInNewContext(source,context);
  browser.Minefox.updater.download=async()=>{};
  return {state,prefs,attributes,timeouts,intervals,cleared,listeners,updater:browser.Minefox.updater};
}
async function settled(h) {
  const deadline=Date.now()+5000;
  while(Date.now()<deadline){if(!h.updater.busy)return;await new Promise(resolve=>setTimeout(resolve,5));}
  throw Error('Update check did not settle');
}
test('a fresh or failed check clears stale release data and toolbar state',async()=>{
  const h=harness();h.state.version='0.21.0';await h.updater.check(false);
  assert.equal(h.updater.available.version,'0.21.0');assert.equal(h.attributes.get('update-available'),'true');
  h.state.version='0.20.0';await h.updater.check(false);
  assert.equal(h.updater.available,null);assert.ok(!h.attributes.has('update-available'));
  h.state.version='0.21.0';await h.updater.check(false);h.state.fail=true;
  const result=await h.updater.check(false);
  assert.equal(result.error,true);assert.equal(h.updater.available,null);assert.ok(!h.attributes.has('update-available'));
});
test('an open window retries a failed check hourly and throttles success daily',async()=>{
  const h=harness();h.state.fail=true;
  assert.equal(h.timeouts[0].delay,30000);h.timeouts[0].callback();await settled(h);
  assert.equal(h.state.calls,1);assert.ok(!h.prefs.has('minefox.updates.lastCheck'));
  assert.equal(h.intervals[0].delay,HOUR);
  h.state.now+=HOUR-1000;h.intervals[0].callback();await settled(h);assert.equal(h.state.calls,1);
  h.state.now+=2000;h.state.fail=false;h.intervals[0].callback();await settled(h);assert.equal(h.state.calls,2);
  const successful=Number(h.prefs.get('minefox.updates.lastCheck'));assert.equal(successful,h.state.now);
  h.state.now+=23*HOUR;h.intervals[0].callback();await settled(h);assert.equal(h.state.calls,2);
  h.state.now+=2*HOUR;h.intervals[0].callback();await settled(h);assert.equal(h.state.calls,3);
});
test('automatic checks respect disabled/offline state and unload clears both timers',async()=>{
  const h=harness();h.prefs.set('minefox.updates.enabled',false);
  h.timeouts[0].callback();await settled(h);assert.equal(h.state.calls,0);
  h.prefs.set('minefox.updates.enabled',true);h.state.offline=true;
  h.intervals[0].callback();await settled(h);assert.equal(h.state.calls,0);
  h.state.offline=false;h.intervals[0].callback();await settled(h);assert.equal(h.state.calls,1);
  h.listeners.unload();assert.deepEqual(h.cleared,[1,101]);
});

test('a failed installer download retries after an hour',async()=>{
  const h=harness();
  h.state.version='0.24.0';
  h.updater.download=async()=>{throw Error('interrupted');};
  h.timeouts[0].callback();
  await settled(h);
  assert.equal(h.state.calls,1);
  assert.ok(!h.prefs.has('minefox.updates.lastCheck'));
  h.updater.download=async()=>{};
  h.state.now+=HOUR;
  h.intervals[0].callback();
  await settled(h);
  assert.equal(h.state.calls,2);
  assert.equal(Number(h.prefs.get('minefox.updates.lastCheck')),h.state.now);
});
