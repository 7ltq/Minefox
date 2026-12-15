const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
function harness(){
 const timers=new Map(),cleared=[],calls=[],prefs=new Map();let sequence=0,finish;
 const context={console,ChromeUtils:{importESModule:()=>({setTimeout:(fn,delay)=>{const id=++sequence;timers.set(id,{fn,delay});return id;},clearTimeout:id=>{cleared.push(id);timers.delete(id);}})},
  Services:{prefs:{getBoolPref:(name,fallback)=>prefs.has(name)?prefs.get(name):fallback},obs:{notifyObservers:()=>calls.push('children')},tm:{idleDispatchToMainThread:fn=>fn()}},
  Cc:{'@mozilla.org/memory-reporter-manager;1':{getService:()=>({minimizeMemoryUsage:fn=>{calls.push('parent');finish=fn;}})}},Ci:{nsIMemoryReporterManager:{}}};
 const source=fs.readFileSync(path.join(__dirname,'../frontend/home/MemoryController.sys.mjs'),'utf8').replace(/^export /gm,'');
 vm.runInNewContext(source+'\nglobalThis.api={reclaimMemory,scheduleStartupReclaim,scheduleCloseReclaim};',context);
 return {api:context.api,timers,cleared,calls,prefs,finish:()=>finish()};
}
test('overlapping window requests share one parent/child memory pass',async()=>{
 const h=harness(),a=h.api.reclaimMemory(),b=h.api.reclaimMemory(),c=h.api.reclaimMemory();
 assert.equal(a,b);assert.equal(b,c);assert.deepEqual(h.calls,['children','parent']);h.finish();await Promise.all([a,b,c]);
 const next=h.api.reclaimMemory();assert.equal(h.calls.length,4);h.finish();await next;
});
test('startup collection is scheduled once for the browser process',()=>{
 const h=harness();h.api.scheduleStartupReclaim();h.api.scheduleStartupReclaim();h.api.scheduleStartupReclaim();
 assert.equal(h.timers.size,1);assert.equal([...h.timers.values()][0].delay,15000);
});
test('closing tabs in different windows debounces one global collection',()=>{
 const h=harness();h.api.scheduleCloseReclaim();h.api.scheduleCloseReclaim();h.api.scheduleCloseReclaim();
 assert.equal(h.timers.size,1);assert.equal(h.cleared.length,2);assert.equal([...h.timers.values()][0].delay,10000);
});
test('disabled memory saving does not perform delayed collection',()=>{
 const h=harness();h.api.scheduleStartupReclaim();h.prefs.set('minefox.memorySaver.enabled',false);
 [...h.timers.values()][0].fn();h.api.scheduleCloseReclaim();assert.equal(h.calls.length,0);
});
