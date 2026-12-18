"""Isolated profile/RFP/wallpaper regression test. Never uses personal profiles."""
import argparse
import base64
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import zlib

from integration_gecko import Driver, available_port, require, wait_for


def solid_png(width=128, height=64, rgb=(45, 76, 114)):
    def chunk(name, data):
        return struct.pack('>I', len(data)) + name + data + struct.pack('>I', zlib.crc32(name + data))
    pixels = b''.join(b'\0' + bytes(rgb) * width for _ in range(height))
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0)) + chunk(b'IDAT', zlib.compress(pixels)) + chunk(b'IEND', b'')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--browser', type=Path, required=True)
    parser.add_argument('--driver', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--shared-file-process',action='store_true')
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    run = Path(tempfile.mkdtemp(prefix='home-state-', dir=args.output)).resolve()
    profile = run / 'profile'; profile.mkdir()
    prefs = 'user_pref("privacy.resistFingerprinting",true);\nuser_pref("privacy.resistFingerprinting.randomization.enabled",true);\n'
    if args.shared_file_process: prefs+='user_pref("browser.tabs.remote.separateFileUriProcess",false);\n'
    (profile / 'user.js').write_text(prefs, encoding='utf-8')
    report = {'status': 'running', 'run': str(run), 'checks': {}}
    report_path = run / 'report.json'
    driver = None; process = None; log = None

    def save(): report_path.write_text(json.dumps(report, indent=2), encoding='utf-8')
    def start(browser):
        nonlocal driver, process, log
        port, marionette = available_port(), available_port()
        while marionette == port: marionette = available_port()
        log = (run / f'geckodriver-{port}.log').open('wb')
        environment = {**os.environ, 'XUL_APP_FILE': str(browser.parent / 'browser/minefox.ini'), 'MOZ_CRASHREPORTER_DISABLE': '1'}
        process = subprocess.Popen([str(args.driver.resolve()), '--host','127.0.0.1','--port',str(port),'--marionette-port',str(marionette),'--allow-system-access'], stdout=log, stderr=subprocess.STDOUT, env=environment, creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
        driver = Driver(f'http://127.0.0.1:{port}')
        def ready():
            try: return driver.command('GET','/status',session=False,timeout=1)
            except Exception: return None
        wait_for('isolated GeckoDriver',ready,timeout=15)
        driver.start(browser,profile)
        home = (browser.parent / 'minefox/home/index.html').as_uri()
        if driver.current_url() != home: driver.navigate(home)
        wait_for('profile-backed New Tab',lambda:driver.script("return document.documentElement.dataset.homeReady==='true';"),timeout=10)
        storage = driver.script("return document.documentElement.dataset.homeStorage;")
        if storage != 'profile':
            with driver.chrome():
                diagnostics = driver.script("const done=arguments[arguments.length-1];try{const a=gBrowser.selectedBrowser.browsingContext.currentWindowGlobal.getActor('MinefoxHome');a.receiveMessage({name:'MinefoxHomeRequest',data:{action:'read'}}).then(s=>done({direct:s,console:Services.console.getMessageArray().map(x=>x.message).slice(-20)}),e=>done({error:String(e),stack:e.stack}));}catch(e){done({error:String(e),stack:e.stack});}",asynchronous=True)
            raise RuntimeError(f'Profile bridge did not initialize: {diagnostics}')
        return home

    def stop():
        nonlocal driver, process, log
        if driver:
            try: driver.stop_session()
            finally: driver = None
        if process:
            process.terminate(); process.wait(timeout=10); process = None
        if log: log.close(); log = None

    def request(action, **data):
        return driver.script("const a=arguments[0],d=arguments[1],done=arguments[arguments.length-1];window.MinefoxHomeStore.request(a,d).then(done,e=>done({rejected:String(e)}));", action,data,asynchronous=True)

    try:
        home = start(args.browser.resolve())
        report['checks']['exact_home_actor_initialized'] = True
        blocked = driver.script('''
            const done=arguments[arguments.length-1];
            document.addEventListener('securitypolicyviolation',e=>done(e.effectiveDirective.startsWith('script-src')), {once:true});
            const script=document.createElement('script');
            script.textContent="document.documentElement.dataset.untrusted='ran'";
            document.head.append(script);
            if(document.documentElement.dataset.untrusted) done(false);
        ''',asynchronous=True)
        require(blocked,'New Tab allowed an inline script')
        report['checks']['inline_script_blocked'] = True
        legacy = {'background':'ocean','position':'top','logo':False,'search':True,'shortcuts':True,'wallpaper':''}
        driver.script("localStorage.setItem('minefox.home.appearance.v1',JSON.stringify(arguments[0]));localStorage.setItem('minefox.favorites.v1',JSON.stringify([{label:'Fixture',url:'https://example.com/'}]));",legacy)
        driver.navigate(home)
        wait_for('legacy migration',lambda:driver.script("return document.documentElement.dataset.homeReady==='true' && document.documentElement.dataset.background==='ocean';"))
        data = request('read')
        require(data['appearance']['logo'] is False and data['favorites'][0]['label'] == 'Fixture',f'Legacy state was not migrated: {data}')
        report['checks']['legacy_migrated_without_deleting_old_storage'] = driver.script("return !!localStorage.getItem('minefox.home.appearance.v1');")
        data = request('appearance',appearance={'background':'#193858'})
        require(data['appearance']['background']=='#193858','HEX color patch failed')
        data = request('wallpaper',image='data:image/png;base64,'+base64.b64encode(solid_png()).decode())
        require('rejected' not in data,f'Native wallpaper encoding failed: {data}')
        wallpaper = data['appearance']['wallpaper']
        with driver.chrome():
            pixel = driver.script("const src=arguments[0],done=arguments[arguments.length-1],img=new window.Image();img.onload=()=>{const canvas=document.createElementNS('http://www.w3.org/1999/xhtml','canvas');canvas.width=canvas.height=1;const ctx=canvas.getContext('2d');ctx.drawImage(img,0,0,1,1);done({rgb:Array.from(ctx.getImageData(0,0,1,1).data).slice(0,3),width:img.naturalWidth,height:img.naturalHeight,rfp:Services.prefs.getBoolPref('privacy.resistFingerprinting')});};img.onerror=()=>done({error:'decode'});img.src=src;",wallpaper,asynchronous=True)
        require(pixel['rfp'] is True and all(abs(a-b)<=5 for a,b in zip(pixel['rgb'],[45,76,114])),f'Wallpaper pixels corrupted with RFP: {pixel}')
        report['checks']['rfp_kept_and_wallpaper_pixels_correct'] = pixel
        require(driver.script("return !document.querySelector('.browser-color-row') && document.documentElement.hasAttribute('has-wallpaper')"),'Eager color controls or invisible wallpaper')
        require('rejected' in request('chromeColors',colors={'sidebar':['#123456']}),'Array was accepted as HEX')
        require('rejected' in request('chromeColors',colors={'sidebar':'#121212','unknown':'#111111'}),'Unknown color key was accepted')
        patch = request('chromeColors',colors={'sidebar':'#113355'})
        require(patch.get('colorsOnly') and 'appearance' not in patch and len(json.dumps(patch)) < 512,'Color response includes full state')
        driver.click('#customize')
        require(driver.script("return document.querySelectorAll('.browser-color-row').length===5 && document.querySelector('#chrome-picker-sidebar').value==='#113355';"),'Missing initial picker color')
        driver.script("const picker=document.querySelector('#chrome-picker-sidebar');picker.value='#1a2b3c';picker.dispatchEvent(new Event('input',{bubbles:true}));")
        wait_for('sidebar HEX',lambda:driver.script("return document.querySelector('#chrome-color-sidebar').value==='#1a2b3c';"))
        driver.click('#close-customize')
        report['checks']['lazy_pickers_bounded_response_and_strict_validation'] = True
        photo = run / 'picker-fixture.png'
        photo.write_bytes(solid_png())
        driver.click('#customize')
        element = driver.command('POST','/element',{'using':'css selector','value':'#wallpaper-file'})
        driver.command('POST','/element/'+element['element-6066-11e4-a52e-4f735466cecf']+'/value',{'text':str(photo)})
        wait_for('normal wallpaper upload',lambda:driver.script("return document.documentElement.dataset.homeSaving==='false' && document.querySelector('#customize-status').textContent==='Wallpaper saved.';"))
        driver.click('#close-customize')
        require(driver.script("return document.documentElement.hasAttribute('has-wallpaper');"),'Picker did not display wallpaper')
        first = driver.command('GET','/window')
        second = driver.command('POST','/window/new',{'type':'tab'})['handle']
        driver.command('POST','/window',{'handle':second}); driver.navigate(home)
        wait_for('second New Tab',lambda:driver.script("return document.documentElement.dataset.homeReady==='true';"))
        image = driver.script("const done=arguments[arguments.length-1],img=new Image();img.onload=()=>done([img.naturalWidth,img.naturalHeight,img.src.startsWith('data:image/jpeg;base64,')]);img.onerror=()=>done(false);img.src=document.documentElement.style.getPropertyValue('--wallpaper').split(String.fromCharCode(34))[1];",asynchronous=True)
        require(image==[128,64,True],f'New Tab failed to display shared wallpaper: {image}')
        report['checks']['shared_photo_loaded']=True
        require(request('read')['appearance']['wallpaper']==wallpaper,'Second tab lost wallpaper')
        require(request('read')['chromeColors']['sidebar']=='#1a2b3c','Picker color did not persist')
        request('chromeColors',colors={'sidebar':'#345678'})
        request('appearance',appearance={'search':False})
        driver.command('POST','/window',{'handle':first})
        wait_for('cross-tab appearance update',lambda:driver.script("return document.documentElement.dataset.search==='off';"))
        wait_for('restored wallpaper and sidebar',lambda:driver.script("return document.documentElement.hasAttribute('has-wallpaper') && document.querySelector('#chrome-picker-sidebar').value==='#345678';"))
        driver.click('#customize')
        require(driver.script("return document.querySelectorAll('.browser-color-row').length===5;"),'Reopening duplicated picker controls')
        driver.click('#close-customize')
        require(request('read')['appearance']['wallpaper']==wallpaper,'Layout update removed wallpaper')
        report['checks']['tab_sync_preserves_wallpaper'] = True
        foreign = run / 'foreign.html'; foreign.write_text('<!doctype html><title>Untrusted fixture</title>',encoding='utf-8')
        try: driver.navigate(foreign.as_uri())
        except Exception as error:
            if not (args.shared_file_process and 'fileAccessDenied' in str(error)): raise
        with driver.chrome():
            rejected = driver.script("const done=arguments[arguments.length-1];try{const a=gBrowser.selectedBrowser.browsingContext.currentWindowGlobal.getActor('MinefoxHome');Promise.resolve(a.receiveMessage({name:'MinefoxHomeRequest',data:{action:'read'}})).then(()=>done(false),()=>done(true));}catch{done(true);}",asynchronous=True)
        require(rejected is True,'Foreign document was granted a profile bridge')
        report['checks']['foreign_file_actor_rejected'] = True
        stop()
        moved = run / 'Moved Minefox'
        shutil.copytree(args.browser.resolve().parent.parent,moved)
        moved_browser = moved / 'runtime/MinefoxRuntime.exe'
        start(moved_browser)
        wait_for('wallpaper visible after restart',lambda:driver.script("return document.documentElement.hasAttribute('has-wallpaper') && document.documentElement.style.getPropertyValue('--wallpaper').includes('data:image/jpeg;base64,');"))
        data = request('read')
        require(data['appearance']['wallpaper']==wallpaper and data['appearance']['background']=='#193858' and data['appearance']['search'] is False and data['favorites'][0]['label']=='Fixture','Moving package or restarting lost profile state')
        report['checks']['restart_and_relocated_package_preserve_state'] = True
        driver.click('#customize'); driver.screenshot(run/'customization.png')
        stop()
        before = (profile/'minefox-home.json').read_bytes()
        (profile/'user.js').write_text(prefs+'user_pref("browser.privatebrowsing.autostart",true);\n',encoding='utf-8')
        start(moved_browser)
        require('rejected' in request('chromeColors',colors={'sidebar':'#222222'}),'Private tab changed persistent colors')
        result = request('appearance',appearance={'background':'#fedcba'})
        require(result['appearance']['background']=='#fedcba','Private tab appearance did not apply')
        stop()
        require((profile/'minefox-home.json').read_bytes()==before,'Private window persisted its appearance changes')
        report['checks']['private_changes_not_written_to_profile'] = True
        report['status'] = 'passed'; save()
        print(json.dumps({'status':'passed','report':str(report_path),'checks':len(report['checks'])}))
        return 0
    except Exception as error:
        report['status']='failed'; report['error']=str(error); save(); print(json.dumps(report)); return 1
    finally: stop()


if __name__ == '__main__': raise SystemExit(main())
