"""Comparable headless startup/private-commit measurements in isolated profiles."""
import argparse
import ctypes
from ctypes import wintypes
import hashlib
import http.server
import json
import os
from pathlib import Path
import statistics
import subprocess
import tempfile
import threading
import time

from integration_gecko import Driver, FixtureHandler, available_port, wait_for


class ProcessEntry(ctypes.Structure):
    _fields_ = [('size', wintypes.DWORD), ('usage', wintypes.DWORD), ('pid', wintypes.DWORD),
                ('heap', ctypes.c_size_t), ('module', wintypes.DWORD), ('threads', wintypes.DWORD),
                ('parent', wintypes.DWORD), ('priority', wintypes.LONG), ('flags', wintypes.DWORD),
                ('exe', wintypes.WCHAR * 260)]


class MemoryCounters(ctypes.Structure):
    _fields_ = [('cb', wintypes.DWORD), ('faults', wintypes.DWORD),
                *[(name, ctypes.c_size_t) for name in ('peakWorkingSet', 'workingSet', 'peakPaged',
                  'paged', 'peakNonPaged', 'nonPaged', 'pagefile', 'peakPagefile', 'private')]]


def memory_tree(root):
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    psapi = ctypes.WinDLL('psapi', use_last_error=True)
    kernel.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(ProcessEntry)]
    kernel.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(ProcessEntry)]
    psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(MemoryCounters), wintypes.DWORD]
    snapshot = kernel.CreateToolhelp32Snapshot(2, 0)
    entry = ProcessEntry(); entry.size = ctypes.sizeof(entry)
    parents = {}
    try:
        present = kernel.Process32FirstW(snapshot, ctypes.byref(entry))
        while present:
            parents[entry.pid] = entry.parent
            present = kernel.Process32NextW(snapshot, ctypes.byref(entry))
    finally:
        kernel.CloseHandle(snapshot)
    pids = {root}
    while True:
        children = {pid for pid, parent in parents.items() if parent in pids}
        if children <= pids: break
        pids |= children
    private = working = processes = 0
    for pid in pids:
        handle = kernel.OpenProcess(0x410, False, pid)
        if not handle: continue
        try:
            counters = MemoryCounters(); counters.cb = ctypes.sizeof(counters)
            if psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
                private += counters.private; working += counters.workingSet; processes += 1
        finally:
            kernel.CloseHandle(handle)
    return {'private_mib': round(private/1048576, 2), 'working_set_sum_mib':round(working/1048576,2), 'processes':processes}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--browser',type=Path,required=True)
    parser.add_argument('--driver',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--samples',type=int,default=5)
    parser.add_argument('--idle-seconds',type=float,default=1)
    parser.add_argument('--history-viewers',type=int,default=None,help='Override BFCache limit for a controlled comparison')
    args=parser.parse_args()
    browser=args.browser.resolve(strict=True); args.output.mkdir(parents=True,exist_ok=True)
    run=Path(tempfile.mkdtemp(prefix='benchmark-',dir=args.output)).resolve()
    profile=run/'profile';profile.mkdir()
    if args.history_viewers is not None:
        (profile/'user.js').write_text('user_pref("browser.sessionhistory.max_total_viewers", '+str(args.history_viewers)+');\n',encoding='utf-8')
    server=http.server.ThreadingHTTPServer(('127.0.0.1',0),FixtureHandler)
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    fixture=f'http://127.0.0.1:{server.server_port}/fixture'
    environment=os.environ.copy();environment.update(XUL_APP_FILE=str(browser.parent/'browser/minefox.ini'),MOZ_CRASHREPORTER_DISABLE='1')
    log=(run/'driver.log').open('wb');port=available_port()
    process=subprocess.Popen([str(args.driver.resolve()),'--port',str(port),'--host','127.0.0.1','--allow-system-access'],env=environment,stdout=log,stderr=subprocess.STDOUT)
    driver=Driver(f'http://127.0.0.1:{port}')
    report={'browser':str(browser),'binary_sha256':hashlib.sha256(browser.read_bytes()).hexdigest(),'headless':True,
            'metric':'sum of private committed bytes for browser process tree; working sets double-count shared pages',
            'startup_metric':'WebDriver session and first local page ready, warm filesystem cache; not desktop cold boot',
            'samples':[],'run':str(run)}
    try:
        def ready():
            try:return driver.command('GET','/status',session=False,timeout=1)
            except Exception:return None
        wait_for('driver',ready)
        for sample in range(args.samples+1):
            started=time.perf_counter();caps=driver.start(browser,profile);driver.navigate(fixture)
            elapsed=time.perf_counter()-started
            time.sleep(args.idle_seconds)
            memory=memory_tree(caps['moz:processID'])
            if sample==args.samples:
                with driver.chrome():
                    report['initial_tabs']=driver.script('return Array.from(gBrowser.tabs,t=>t.linkedBrowser.currentURI.spec);')
                    report['process_types']=driver.script('return ChromeUtils.requestProcInfo().then(p=>p.children.map(c=>({type:c.type,pid:c.pid,memory:c.memory})));')
            if sample:report['samples'].append({'ready_seconds':round(elapsed,4),'idle':memory})
            if sample==args.samples:
                for index in range(12):
                    driver.command('POST','/window/new',{'type':'tab'})
                    handles=driver.command('GET','/window/handles');driver.command('POST','/window',{'handle':handles[-1]})
                    driver.navigate(fixture+f'?tab={index}')
                    driver.script('window.retainedHeap=new Uint8Array(20*1024*1024);window.retainedHeap.fill(123);')
                time.sleep(2)
                report['twelve_background_tabs']=memory_tree(caps['moz:processID'])
                with driver.chrome():
                    supported=driver.script('return !!window.Minefox?.suspendIdleTabs;')
                    if supported:
                        report['suspend_result']=driver.script('return window.Minefox.suspendIdleTabs({minimumAgeMs:0});',asynchronous=False)
                if supported:
                    time.sleep(3);report['after_suspend']=memory_tree(caps['moz:processID'])
            driver.stop_session()
        report['startup_median_seconds']=round(statistics.median(v['ready_seconds'] for v in report['samples']),4)
        report['idle_private_median_mib']=round(statistics.median(v['idle']['private_mib'] for v in report['samples']),2)
        report['status']='passed'
    finally:
        if driver.session:driver.stop_session()
        process.terminate();process.wait(timeout=10);log.close();server.shutdown();server.server_close();thread.join(timeout=3)
    (args.output/'benchmark.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in report.items() if k not in ('samples',)}))


if __name__=='__main__':main()
