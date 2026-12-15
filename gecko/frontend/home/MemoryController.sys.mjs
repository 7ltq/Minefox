// Process-wide coordination: separate windows must not start overlapping GCs.
const {setTimeout,clearTimeout}=ChromeUtils.importESModule('resource://gre/modules/Timer.sys.mjs');
let pending, closeTimer, startupScheduled=false;
export function reclaimMemory() {
  if(pending)return pending;
  pending=new Promise(resolve=>{
    Services.obs.notifyObservers(null,'child-mmu-request');
    Cc['@mozilla.org/memory-reporter-manager;1'].getService(Ci.nsIMemoryReporterManager).minimizeMemoryUsage(()=>resolve(true));
  }).finally(()=>{pending=null;});
  return pending;
}
const enabled=()=>Services.prefs.getBoolPref('minefox.memorySaver.enabled',true);
function idleReclaim(){
  if(!enabled())return;
  Services.tm.idleDispatchToMainThread(()=>{if(enabled())reclaimMemory().catch(console.error);});
}
export function scheduleStartupReclaim(){
  if(startupScheduled)return;
  startupScheduled=true;
  setTimeout(idleReclaim,15000);
}
export function scheduleCloseReclaim(){
  if(closeTimer)clearTimeout(closeTimer);
  if(!enabled()||!Services.prefs.getBoolPref('minefox.memorySaver.reclaimOnClose',true))return;
  closeTimer=setTimeout(()=>{
    closeTimer=null;
    if(Services.prefs.getBoolPref('minefox.memorySaver.reclaimOnClose',true))idleReclaim();
  },10000);
}
