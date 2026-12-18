"""Comparable headless startup/private-commit measurements in isolated profiles."""
import argparse
import ctypes
from ctypes import wintypes
import hashlib
import http.server
import json
import os
import re
import shutil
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
    parser.add_argument('--track-startup-memory',action='store_true',help='Measure private memory at 2 and 8 seconds before the final idle sample')
    parser.add_argument('--history-viewers',type=int,default=None,help='Override BFCache limit for a controlled comparison')
    parser.add_argument('--preference',action='append',default=[],metavar='NAME=JSON',help='Repeatable preference override for an isolated comparison profile')
    parser.add_argument('--profile-seed',type=Path,help='Copy an explicitly prepared synthetic settings fixture into the new isolated profile')
    args=parser.parse_args()
    browser=args.browser.resolve(strict=True); args.output.mkdir(parents=True,exist_ok=True)
    run=Path(tempfile.mkdtemp(prefix='benchmark-',dir=args.output)).resolve()
    profile=run/'profile';profile.mkdir()
    if args.profile_seed:
        seed=args.profile_seed.resolve(strict=True)
        if not seed.is_dir():
            parser.error('Profile seed must be a synthetic fixture directory')
        seed_paths=list(seed.rglob('*'))
        if any(path.is_symlink() or not path.resolve().is_relative_to(seed) for path in seed_paths):
            parser.error('Profile seed must be a regular synthetic fixture directory without links')
        personal_files={'cookies.sqlite','places.sqlite','key4.db','cert9.db','logins.json','sessionstore.jsonlz4'}
        if any(path.name in personal_files for path in seed_paths):
            parser.error('Use generated settings fixtures, not a personal browser profile')
        shutil.copytree(seed,profile,dirs_exist_ok=True)
    preferences = {}
    if args.history_viewers is not None:
        preferences['browser.sessionhistory.max_total_viewers'] = args.history_viewers
    for item in args.preference:
        name, separator, raw = item.partition('=')
        if not separator or not re.fullmatch(r'[A-Za-z0-9_.-]+', name):
            parser.error('Preferences must use NAME=JSON syntax')
        value = json.loads(raw)
        if type(value) not in (str, int, bool):
            parser.error('Preference values must be strings, integers or booleans')
        preferences[name] = value
    if preferences:
        (profile/'user.js').write_text(''.join(f'user_pref({json.dumps(name)}, {json.dumps(value)});\n' for name,value in preferences.items()),encoding='utf-8')
    server=http.server.ThreadingHTTPServer(('127.0.0.1',0),FixtureHandler)
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    fixture=f'http://127.0.0.1:{server.server_port}/fixture'
    environment=os.environ.copy();environment.update(XUL_APP_FILE=str(browser.parent/'browser/minefox.ini'),MOZ_CRASHREPORTER_DISABLE='1')
    log=(run/'driver.log').open('wb');port=available_port()
    process=subprocess.Popen([str(args.driver.resolve()),'--port',str(port),'--host','127.0.0.1','--allow-system-access'],env=environment,stdout=log,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
    driver=Driver(f'http://127.0.0.1:{port}')
    report={'browser':str(browser),'binary_sha256':hashlib.sha256(browser.read_bytes()).hexdigest(),'headless':True,
            'metric':'sum of private committed bytes for browser process tree; working sets double-count shared pages',
            'startup_metric':'WebDriver session and first local page ready, warm filesystem cache; not desktop cold boot',
            'samples':[],'run':str(run),'preference_overrides':preferences,
            'profile_seed':str(args.profile_seed.resolve()) if args.profile_seed else None}
    try:
        def ready():
            try:return driver.command('GET','/status',session=False,timeout=1)
            except Exception:return None
        wait_for('driver',ready)
        for sample in range(args.samples+1):
            started=time.perf_counter();caps=driver.start(browser,profile);driver.navigate(fixture)
            elapsed=time.perf_counter()-started
            timeline = {}
            idle_start = time.perf_counter()
            if args.track_startup_memory and sample:
                for delay in (2,8):
                    if delay < args.idle_seconds:
                        time.sleep(max(0, idle_start + delay - time.perf_counter()))
                        timeline[str(delay)] = memory_tree(caps['moz:processID'])
            time.sleep(max(0, idle_start + args.idle_seconds - time.perf_counter()))
            memory=memory_tree(caps['moz:processID'])
            if sample==args.samples:
                report['extensions']={identifier:driver.addon_state(identifier) for identifier in ('uBlock0@raymondhill.net','addon@darkreader.org')}
                report['fixture_colors']=driver.script('return {root:getComputedStyle(document.documentElement).backgroundColor,body:getComputedStyle(document.body).backgroundColor,darkreader:!!document.querySelector("style.darkreader")};')
                with driver.chrome():
                    report['initial_tabs']=driver.script('return Array.from(gBrowser.tabs,t=>t.linkedBrowser.currentURI.spec);')
                    report['process_types']=driver.script('return ChromeUtils.requestProcInfo().then(p=>p.children.map(c=>({type:c.type,pid:c.pid,memory:c.memory})));')
            if sample:
                # The driver also waits on transport, session setup and navigation.
                # Keep the engine's own timestamps separate from that wall time.
                with driver.chrome():
                    milestones = driver.script('''
                        const info = Services.startup.getStartupInfo(), result = {};
                        for (const name of ['main', 'firstPaint', 'sessionRestored']) {
                            if (info.process && info[name]) result[name] = info[name] - info.process;
                        }
                        return result;
                    ''')
                report['samples'].append({'ready_seconds':round(elapsed,4),'idle':memory,'startup_ms':milestones,'startup_memory':timeline})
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
    except Exception as error:
        report['status']='failed'
        report['error']=str(error)
        raise
    finally:
        try:
            if driver.session:driver.stop_session()
        except Exception as error:
            report['status']='failed'
            report['cleanup_error']=str(error)
            raise
        finally:
            # A startup exception can occur before a session ID exists. The
            # server we created may still own a browser launcher/child tree.
            if process.poll() is None:
                if os.name=='nt':
                    subprocess.run(['taskkill','/PID',str(process.pid),'/T','/F'],capture_output=True,creationflags=subprocess.CREATE_NO_WINDOW,check=False)
                else:
                    process.terminate()
            process.wait(timeout=10);log.close();server.shutdown();server.server_close();thread.join(timeout=3)
            (args.output/'benchmark.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in report.items() if k not in ('samples',)}))


if __name__=='__main__':main()
