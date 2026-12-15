import json,os,subprocess,tempfile
from pathlib import Path
from integration_gecko import Driver,available_port,wait_for
import argparse
parser=argparse.ArgumentParser();parser.add_argument('--browser',type=Path,required=True);parser.add_argument('--output',type=Path,required=True);args=parser.parse_args()
args.output.mkdir(parents=True,exist_ok=True);run=Path(tempfile.mkdtemp(prefix='chrome-',dir=args.output)).resolve();profile=run/'profile';profile.mkdir()
browser=args.browser.resolve();port=available_port();log=(run/'driver.log').open('wb')
process=subprocess.Popen([str(Path('.tools/gecko/driver/geckodriver.exe').resolve()),'--host','127.0.0.1','--port',str(port),'--marionette-port',str(available_port()),'--allow-system-access'],env={**os.environ,'XUL_APP_FILE':str(browser.parent/'browser/minefox.ini')},stdout=log,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
driver=Driver(f'http://127.0.0.1:{port}')
def ready():
 try:return driver.command('GET','/status',session=False,timeout=1)
 except Exception:return None
try:
 wait_for('driver',ready,timeout=15);driver.start(browser,profile)
 with driver.chrome():
  result=driver.script("""document.documentElement.removeAttribute('remotecontrol');Services.prefs.setStringPref('minefox.colors.toolbar','#fafafa');Services.prefs.setStringPref('minefox.colors.address','#ffffff');Services.prefs.setStringPref('minefox.colors.tab','#dddddd');Services.prefs.setStringPref('minefox.colors.accent','#ec4899');return {bar:getComputedStyle(document.getElementById('nav-bar')).backgroundColor,field:getComputedStyle(document.querySelector('#urlbar .urlbar-background')).backgroundColor,accent:document.documentElement.style.getPropertyValue('--minefox-accent'),text:document.documentElement.style.getPropertyValue('--minefox-toolbar-text')};""")
  assert result=={'bar':'rgb(250, 250, 250)','field':'rgb(255, 255, 255)','accent':'#ec4899','text':'#171717'},result
  driver.script("window.gURLBar.focus();")
  assert driver.script("return getComputedStyle(document.querySelector('#urlbar .urlbar-background')).borderTopColor;")=='rgb(236, 72, 153)'
  driver.script("window.Minefox.updater.showReadyDialog({version:'99.0.0'},async()=>{window.qaRestart=true;});")
  assert driver.script("return document.getElementById('minefox-update-dialog').open && document.documentElement.hasAttribute('minefox-update-open') && document.activeElement.textContent==='Later';")
  driver.screenshot(run/'update-dialog.png',chrome=True)
  driver.script("document.getElementById('minefox-update-dialog').querySelector('.actions button').click();")
  assert driver.script("return !document.getElementById('minefox-update-dialog')&&!document.documentElement.hasAttribute('minefox-update-open');")
 driver.open_minefox_settings('minefoxTabs')
 wait_for('color settings',lambda:driver.script("return !!document.getElementById('minefox-color-accent');"),timeout=15)
 driver.script("const input=document.getElementById('minefox-color-accent-hex');input.value='#22aa55';input.dispatchEvent(new Event('input',{bubbles:true}));")
 with driver.chrome():assert driver.script("return Services.prefs.getStringPref('minefox.colors.accent');")=='#22aa55'
 driver.screenshot(run/'color-settings.png')
 driver.script("document.getElementById('minefox-reset-colors').click();")
 with driver.chrome():
  assert driver.script("return !Services.prefs.prefHasUserValue('minefox.colors.accent') && document.documentElement.style.getPropertyValue('--minefox-accent')==='#93b4e7';")
 print(json.dumps({'status':'passed','checks':['live chrome colors','readable light palette','modal open and initial focus','blur state','later restores browser','native settings inputs','reset defaults'],'evidence':str(run)}))
finally:
 if driver.session:driver.stop_session()
 process.terminate();process.wait(timeout=10);log.close()