"""Focused frontend regression checks, including the actual pinned 162.0.1 jars."""
import io
import json
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import unittest
import zipfile

import patch_frontend as patch

ROOT = Path(__file__).resolve().parents[2]
RUNTIME = ROOT / ".tools/gecko/firefox-162.0.1-en-US/core"
HOME = ROOT / "gecko/frontend/home"


class FrontendTests(unittest.TestCase):
    def test_unknown_module_fails_closed(self):
        with self.assertRaises(patch.PatchError):
            patch.patch_module("const lazy = {};\nget newTabURL(){return unknown();}", "modules/AboutNewTab.sys.mjs")

    @unittest.skipUnless((RUNTIME / 'omni.ja').exists(), 'Pinned runtime not present')
    def test_windows_actions_never_call_firefox_registration_or_icon_writers(self):
        node = shutil.which('node')
        if not node:
            self.skipTest('Node is not available')
        with zipfile.ZipFile(io.BytesIO(patch.standard_zip((RUNTIME / 'omni.ja').read_bytes())[0])) as archive:
            shell = patch.patch_windows_integration(archive.read(patch.SHELL_SERVICE).decode(), patch.SHELL_SERVICE)
            icon = patch.patch_windows_integration(archive.read(patch.CUSTOM_ICON).decode(), patch.CUSTOM_ICON)
        helper_end = shell.index('\n}\n', shell.index('function minefoxOpenDefaultApps()')) + 3
        helper = shell[shell.index('function minefoxIsDefaultBrowser()'):helper_end]
        service = shell[shell.index('let ShellServiceInternal = {'):shell.index('// Functions may be present or absent')]
        manager = icon[icon.index('export const CustomIconManager = {'):icon.index('\nXPCOMUtils.defineLazyPreferenceGetter(\n  CustomIconManager,')].replace('export const', 'const')
        javascript = r'''
const assert = require('node:assert/strict'), vm = require('node:vm'), fs = require('node:fs');
const source = JSON.parse(fs.readFileSync(process.argv[1], 'utf8'));
let choice = 'MinefoxURL', reads = [], opened = [], writes = 0;
const native = new Proxy({}, {get(){ return () => {writes++; throw Error('Firefox native writer called');}; }});
const context = {AppConstants:{platform:'win'}, Ci:{}, Cc:{
 '@mozilla.org/windows-registry-key;1':{createInstance:()=>({ROOT_KEY_CURRENT_USER:1,ACCESS_READ:2,
   open(root,path,access){assert.equal(root,1);assert.equal(access,2);reads.push(path);},readStringValue:()=>choice,close(){}})},
 '@mozilla.org/uriloader/external-protocol-service;1':{getService:()=>({loadURI(uri){opened.push(uri);}})}
},Services:{io:{newURI:x=>x}}};
vm.runInNewContext(source.helper + '\n' + source.service + '\n' + source.manager + '\nglobalThis.service=ShellServiceInternal;globalThis.icons=CustomIconManager;', context);
const s=context.service, icons=context.icons;s.shellService=native;
(async()=>{
 assert.equal(s.isDefaultBrowser(false,false),true);
 assert.equal(await s.isDefaultBrowserAsync(false,false),true);
 assert.equal(typeof s.isDefaultBrowserAsync(false,false).then,'function');
 assert.equal(reads[0], String.raw`Software\Microsoft\Windows\Shell\Associations\UrlAssociations\http\UserChoice`);
 choice='FirefoxURL-another-install';assert.equal(s.isDefaultBrowser(false,false),false);
 await s.setDefaultBrowser(false);await s.setAsDefaultUserChoice();await s.setAsDefaultPDFHandlerUserChoice();
 await s.setAsDefaultProtocolHandler('http','https://example.test/');
 assert.deepEqual(opened,Array(4).fill('ms-settings:defaultapps?registeredAppUser=Minefox'));
 assert.equal(await s.doesAppNeedPin(),false);
 await s.pinToTaskbar();assert.equal(icons.supported,false);
 await assert.rejects(icons.apply('default'), /not available in Minefox/);
 await icons.revert();icons.applyRuntimeOverrideForStartup();await icons.ensureAppliedOrRevert();
 assert.equal(writes,0);
})().catch(error=>{console.error(error);process.exitCode=1;});
'''
        with tempfile.TemporaryDirectory() as temporary:
            fixture = Path(temporary) / 'source.json'
            fixture.write_text(json.dumps({'helper': helper, 'service': service, 'manager': manager}), encoding='utf-8')
            result = subprocess.run([node, '-e', javascript, str(fixture)], capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_branding_keeps_legal_notice_and_rejects_unknown_brand(self):
        original = "\n".join(f"{key} = Firefox" for key in ("-brand-shorter-name", "-brand-short-name", "-brand-shortcut-name", "-brand-full-name", "-brand-product-name")) + "\n-vendor-short-name = Mozilla\ntrademarkInfo = Original Mozilla notice.\n"
        result = patch.patch_branding(original, "localization/de/branding/brand.ftl")
        self.assertIn("trademarkInfo = Original Mozilla notice.", result)
        self.assertEqual(patch.patch_branding(result, "localization/de/branding/brand.ftl"), result)
        with self.assertRaises(patch.PatchError):
            patch.patch_branding(original.replace("Firefox", "UnknownProduct"), "localization/de/branding/brand.ftl")

    def test_standard_zip_is_preserved_and_unknown_layout_rejected(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("file.txt", b"payload")
        data = buffer.getvalue()
        self.assertEqual(patch.standard_zip(data), (data, "standard-zip"))
        with self.assertRaises(patch.PatchError):
            patch.standard_zip(data + b"unexpected suffix")

    @unittest.skipUnless((RUNTIME / "browser/omni.ja").exists() and (HOME / "index.html").exists(), "Pinned Firefox 162.0.1 runtime/home assets are not present")
    def test_actual_162_archives_are_lossless_atomic_and_idempotent(self):
        qa_root = ROOT / ".tools/gecko/qa"
        qa_root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="frontend-162-", dir=qa_root) as temporary:
            runtime = Path(temporary) / "runtime"
            (runtime / "browser").mkdir(parents=True)
            for name in (*patch.ARCHIVES, "application.ini", "firefox.exe"):
                shutil.copyfile(RUNTIME / name, runtime / name)
            original_native = patch.native_hashes(runtime)
            original_entries = {}
            for name in patch.ARCHIVES:
                with zipfile.ZipFile(io.BytesIO(patch.standard_zip((runtime / name).read_bytes())[0])) as archive:
                    original_entries[name] = {info.filename: patch.sha256(archive.read(info)) for info in archive.infolist()}
            first = patch.patch_runtime(runtime, HOME)
            self.assertEqual(first["runtime_version"], "162.0.1")
            self.assertEqual(patch.native_hashes(runtime), original_native)
            self.assertEqual(sum(len(item["changed_entries"]) for item in first["archives"]), 42)
            self.assertEqual(
                {item['path'] for item in first['archives'][0]['changed_entries']},
                {patch.CUSTOM_ICON, patch.SHELL_SERVICE, patch.STARTUP_OS},
            )
            for report in first["archives"]:
                changed = {item["path"] for item in report["changed_entries"]}
                with zipfile.ZipFile(io.BytesIO(patch.standard_zip((runtime / report["path"]).read_bytes())[0])) as archive:
                    self.assertEqual(set(archive.namelist()), set(original_entries[report["path"]]))
                    for info in archive.infolist():
                        if info.filename not in changed:
                            self.assertEqual(patch.sha256(archive.read(info)), original_entries[report["path"]][info.filename], info.filename)
            before = {name: patch.sha256((runtime / name).read_bytes()) for name in patch.ARCHIVES}
            manifest_before = (runtime / patch.MANIFEST_RELATIVE).read_bytes()
            self.assertEqual(patch.patch_runtime(runtime, HOME), first)
            self.assertEqual(manifest_before, (runtime / patch.MANIFEST_RELATIVE).read_bytes())
            self.assertEqual(before, {name: patch.sha256((runtime / name).read_bytes()) for name in patch.ARCHIVES})
            self.check_extension_overrides(runtime)

    def check_extension_overrides(self, runtime):
        node = shutil.which("node")
        if not node:
            self.skipTest("Node is unavailable for actual-module JavaScript checks")
        with zipfile.ZipFile(io.BytesIO(patch.standard_zip((runtime / "browser/omni.ja").read_bytes())[0])) as archive:
            modules = {name: archive.read("modules/" + name + ".sys.mjs").decode() for name in ("AboutNewTab", "HomePage")}
        javascript = r'''
const vm = require('node:vm');
const assert = require('node:assert/strict');
const modules = JSON.parse(process.argv[1]);
let homepage = 'about:newtab', userValue = false;
const context = {
  AppConstants: {}, XPCOMUtils: {}, Ci: {nsIFile: {}},
  ChromeUtils: {generateQI: () => () => true, defineESModuleGetters(target) {
    target.PrivateBrowsingUtils = {permanentPrivateBrowsing:false,isWindowPrivate:()=>false};
  }},
  Services: {
    dirsvc: {get: () => ({parts:['C:', 'package with spaces', 'runtime'],append(value) {this.parts.push(value)}})},
    io: {newFileURI: file => ({spec:'file:///' + file.parts.map(encodeURIComponent).join('/')})},
    obs: {notifyObservers() {}},
    prefs: {getStringPref:()=>homepage, prefHasUserValue:()=>userValue,
      clearUserPref(){},getBoolPref:()=>false,
      getDefaultBranch:()=>({getStringPref:()=>'about:newtab'})}
  }
};
for (const name of ['AboutNewTab','HomePage']) {
  const source = modules[name].replace(/^import .*;\n/gm,'').replace(/export (const|let) (AboutNewTab|HomePage) =/,'globalThis.$2 =');
  vm.runInNewContext('(function(){\n' + source + '\n})()', context);
}
const tabs=context.AboutNewTab, home=context.HomePage;
assert.match(tabs.newTabURL,/^file:\/\/\/C%3A\/package%20with%20spaces\/runtime\/minefox\/home\/index.html$/);
const local=tabs.newTabURL;
tabs.newTabURL='moz-extension://signed-test-addon/home.html';
assert.equal(tabs.newTabURL,'moz-extension://signed-test-addon/home.html');
tabs.resetNewTabURL();
assert.equal(tabs.newTabURL,local);
assert.equal(home.get(),local);
homepage='https://user-chosen.example/'; userValue=true;
assert.equal(home.get(),homepage);
homepage='moz-extension://signed-test-addon/home.html';
assert.equal(home.get(),homepage);
assert.equal(home.getDefault(),local);
console.log('Native frontend module overrides/reset/homepage choices passed');
'''
        result = subprocess.run([node, "-e", javascript, json.dumps(modules)], capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
