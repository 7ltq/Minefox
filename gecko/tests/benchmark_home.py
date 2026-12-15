"""Homepage measurements with a synthetic photo and retained pre-migration data."""
import argparse, base64, json, os, random, statistics, struct, subprocess, tempfile, time, zlib
from pathlib import Path
from integration_gecko import Driver, available_port, wait_for, require
from benchmark_gecko import memory_tree

def noise_png():
    width,height=1600,900
    raw=random.Random(42).randbytes(width*height*3)
    rows=b''.join(b'\0'+raw[y*width*3:(y+1)*width*3] for y in range(height))
    def chunk(name,data): return struct.pack('>I',len(data))+name+data+struct.pack('>I',zlib.crc32(name+data))
    return b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',width,height,8,2,0,0,0))+chunk(b'IDAT',zlib.compress(rows))+chunk(b'IEND',b'')

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--browser',type=Path,required=True);parser.add_argument('--driver',type=Path,required=True);parser.add_argument('--output',type=Path,required=True);args=parser.parse_args()
    browser=args.browser.resolve();args.output.mkdir(parents=True,exist_ok=True)
    run=Path(tempfile.mkdtemp(prefix='home-perf-',dir=args.output)).resolve();profile=run/'profile';profile.mkdir()
    (profile/'minefox-dark-mode-seeded.json').write_text('{"version":1}')
    port,marionette=available_port(),available_port();log=(run/'driver.log').open('wb')
    process=subprocess.Popen([str(args.driver.resolve()),'--host','127.0.0.1','--port',str(port),'--marionette-port',str(marionette),'--allow-system-access'],stdout=log,stderr=subprocess.STDOUT,env={**os.environ,'XUL_APP_FILE':str(browser.parent/'browser/minefox.ini')},creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
    driver=Driver(f'http://127.0.0.1:{port}');report={'run':str(run),'browser':str(browser),'status':'running'}
    def server_ready():
        try:return driver.command('GET','/status',session=False,timeout=1)
        except Exception:return None
    def home_ready():
        return driver.script("const done=arguments[arguments.length-1];window.MinefoxHomeStore.ready.then(()=>done(document.documentElement.dataset.homeStorage));",asynchronous=True)
    try:
        wait_for('driver',server_ready,timeout=15);caps=driver.start(browser,profile)
        home=(browser.parent/'minefox/home/index.html').as_uri();driver.navigate(home);require(home_ready()=='profile','No homepage backend')
        image='data:image/png;base64,'+base64.b64encode(noise_png()).decode()
        saved=driver.script("const image=arguments[0],done=arguments[arguments.length-1];window.MinefoxHomeStore.request('wallpaper',{image}).then(done,e=>done({error:String(e)}));",image,asynchronous=True)
        require('error' not in saved,str(saved));wallpaper=saved['appearance']['wallpaper'];report['wallpaper_bytes']=len(wallpaper)
        driver.script("localStorage.setItem('minefox.home.appearance.v1',JSON.stringify(arguments[0]));",saved['appearance'])
        time.sleep(20)
        timings=[]
        for index in range(10):
            started=time.perf_counter();driver.open_browser_tab();require(home_ready()=='profile','Storage disconnected')
            elapsed=(time.perf_counter()-started)*1000
            if index>=2:timings.append(round(elapsed,3))
        report['new_tab_ms']=timings;report['new_tab_median_ms']=round(statistics.median(timings),3)
        report['loaded_tabs_memory']=memory_tree(caps['moz:processID'])
        # A manual reconnect uses the same transport as startup. Capture request
        # sizes without recording either profile data or the actual image.
        report['reconnect']=driver.script("const done=arguments[arguments.length-1],sizes=[];const record=e=>sizes.push(e.detail.length);document.addEventListener('MinefoxHomeRequest',record);window.MinefoxHomeStore.connect().then(()=>{document.removeEventListener('MinefoxHomeRequest',record);done({requests:sizes.length,bytes:sizes.reduce((a,b)=>a+b,0)});});",asynchronous=True)
        with driver.chrome():
            report['concurrent_reclaim_ms']=driver.script("const done=arguments[arguments.length-1],t=performance.now();Promise.all(Array.from({length:3},()=>window.Minefox.reclaimMemory())).then(()=>done(performance.now()-t));",asynchronous=True)
        time.sleep(1);report['settled_tabs_memory']=memory_tree(caps['moz:processID'])
        require(len(wallpaper)>500000,'Fixture photo did not exercise large state')
        report['status']='passed'
    except Exception as error:report['status']='failed';report['error']=str(error);raise
    finally:
        if driver.session:driver.stop_session()
        process.terminate();process.wait(timeout=10);log.close()
        (args.output/'report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report))

if __name__=='__main__':main()
