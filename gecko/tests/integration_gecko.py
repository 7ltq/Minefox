#!/usr/bin/env python3
"""Exercise the packaged Gecko runtime without touching an existing user profile.

Uses only Python's standard library and GeckoDriver's loopback HTTP interface.
The signed-XPI test is an automated local-file installation, not an AMO UI test.
All generated profiles and evidence stay below --output and are retained for review.
"""

from __future__ import annotations

import argparse
import base64
import contextlib
import datetime as dt
import hashlib
import http.server
import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import zipfile


EXPECTED_MAJOR = "162"
ROOT = Path(__file__).resolve().parents[2]
CONTAINERS_ID = "@testpilot-containers"
PROBE_ID = "minefox-integration-probe@example.invalid"
CHECK_NAMES = (
    "gecko_capabilities_and_isolated_profile",
    "extension_signing_and_content_sandbox",
    "minefox_default_new_tab_and_branding",
    "minimal_home_search_and_favorites",
    "minefox_privacy_settings_and_bundled_ublock",
    "qwant_privacy_defaults_and_english_interface",
    "memory_saver_protects_and_restores_tabs",
    "temporary_webextension_content_messaging_storage",
    "webextension_new_tab_override",
    "default_new_tab_restored_after_extension_removal",
    "signed_mozilla_containers_installation",
    "signed_extension_survives_same_profile_restart",
    "native_bookmark_and_download",
    "live_waterfox_import_cookie_login_bookmark_roundtrip",
    "legacy_waterfox_encrypted_login_migration",
    "cookie_cleanup_on_close",
    "native_browser_import_assistant",
    "automatic_login_launch_disabled",
    "signed_updater_initialized",
    "signed_website_dark_mode",
)


class WebDriverError(RuntimeError):
    pass


def wait_for(description, action, predicate=bool, timeout=30.0):
    deadline = time.monotonic() + timeout
    last = None
    while True:
        last = action()
        if predicate(last):
            return last
        if time.monotonic() >= deadline:
            raise AssertionError(f"Timed out waiting for {description}; last value: {last!r}")
        time.sleep(0.15)


def available_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def read_addon_manifest(path):
    with zipfile.ZipFile(path) as archive:
        manifest_entry = archive.getinfo("manifest.json")
        require(manifest_entry.file_size < 256 * 1024, "Unexpectedly large add-on manifest")
        manifest = json.loads(archive.read(manifest_entry).decode("utf-8-sig"))
    settings = manifest.get("browser_specific_settings", manifest.get("applications", {}))
    addon_id = settings.get("gecko", {}).get("id")
    require(addon_id == CONTAINERS_ID, f"Expected Mozilla Containers XPI, got ID {addon_id!r}")
    return manifest


class Driver:
    def __init__(self, base_url):
        self.base_url = base_url
        self.session = None
        self.context = "content"
        # Do not let a machine-wide HTTP proxy receive local automation traffic.
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def command(self, method, suffix, value=None, *, session=True, timeout=60):
        prefix = f"/session/{self.session}" if session else ""
        data = None if value is None else json.dumps(value).encode("utf-8")
        request = urllib.request.Request(
            self.base_url + prefix + suffix,
            data=data,
            headers={"Content-Type": "application/json; charset=utf-8"},
            method=method,
        )
        try:
            with self.opener.open(request, timeout=timeout) as response:
                result = json.load(response)
        except urllib.error.HTTPError as error:
            body = error.read().decode("utf-8", errors="replace")
            raise WebDriverError(f"{method} {suffix}: HTTP {error.code}: {body}") from error
        payload = result.get("value")
        if isinstance(payload, dict) and payload.get("error"):
            raise WebDriverError(f"{method} {suffix}: {payload['error']}: {payload.get('message')}")
        return payload

    def start(self, browser, profile):
        app_ini = browser.parent / "browser" / "minefox.ini"
        require(app_ini.is_file(), f"Minefox application configuration is missing: {app_ini}")
        result = self.command(
            "POST", "/session",
            {"capabilities": {"alwaysMatch": {
                "moz:firefoxOptions": {
                    "binary": str(browser),
                    # GeckoDriver prepends -marionette. The parent test server
                    # supplies XUL_APP_FILE because -app must be the first arg.
                    "args": ["-headless", "-profile", str(profile)],
                },
            }}},
            session=False,
        )
        self.session = result["sessionId"]
        self.context = "content"
        self.command("POST", "/timeouts", {"implicit": 0, "pageLoad": 30000, "script": 15000})
        self.command("POST", "/window/rect", {"width": 1280, "height": 900})
        return result["capabilities"]

    def stop_session(self):
        if self.session is not None:
            self.command("DELETE", "")
            self.session = None
            self.context = "content"

    def set_context(self, context):
        self.command("POST", "/moz/context", {"context": context})
        self.context = context

    @contextlib.contextmanager
    def chrome(self):
        previous = self.context
        self.set_context("chrome")
        try:
            yield
        finally:
            self.set_context(previous)

    def script(self, script, *args, asynchronous=False):
        endpoint = "/execute/async" if asynchronous else "/execute/sync"
        return self.command("POST", endpoint, {"script": script, "args": list(args)})

    def navigate(self, url):
        self.command("POST", "/url", {"url": url})

    def current_url(self):
        return self.command("GET", "/url")

    def open_browser_tab(self):
        before = set(self.command("GET", "/window/handles"))
        with self.chrome():
            self.script("""
                if (typeof window.BrowserOpenTab === 'function') window.BrowserOpenTab();
                else if (typeof window.BrowserCommands?.openTab === 'function') window.BrowserCommands.openTab();
                else throw new Error('Firefox browser new-tab command is unavailable');
                return true;
            """)
        handle = wait_for(
            "BrowserOpenTab to create a tab",
            lambda: next(iter(set(self.command("GET", "/window/handles")) - before), None),
        )
        self.command("POST", "/window", {"handle": handle})
        return handle

    def open_minefox_settings(self, category='minefoxPrivacy'):
        with self.chrome():
            self.script('window.Minefox.openSettings(arguments[0]);', category)
        def find_settings():
            for handle in self.command('GET', '/window/handles'):
                self.command('POST', '/window', {'handle': handle})
                if self.current_url().startswith('about:preferences'):
                    return handle
            return None
        handle = wait_for('native Minefox preferences tab', find_settings)
        wait_for('native Minefox preferences controls', lambda: self.script("return !!document.getElementById('minefox-reject-cookies');"))
        return handle

    def click(self, selector):
        node = self.command('POST', '/element', {'using': 'css selector', 'value': selector})
        self.command('POST', f"/element/{node['element-6066-11e4-a52e-4f735466cecf']}/click", {})

    def install_addon(self, path, temporary):
        encoded = base64.b64encode(path.read_bytes()).decode("ascii")
        return self.command("POST", "/moz/addon/install", {"addon": encoded, "temporary": temporary})

    def uninstall_addon(self, addon_id):
        self.command("POST", "/moz/addon/uninstall", {"id": addon_id})

    def addon_state(self, addon_id):
        with self.chrome():
            return self.script(
                """
                const id = arguments[0], done = arguments[arguments.length - 1];
                (async () => {
                  const { AddonManager } = ChromeUtils.importESModule("resource://gre/modules/AddonManager.sys.mjs");
                  const addon = await AddonManager.getAddonByID(id);
                  if (!addon) return done(null);
                  done({id:addon.id, name:addon.name, version:addon.version,
                    isActive:addon.isActive, userDisabled:addon.userDisabled,
                    appDisabled:addon.appDisabled, signedState:addon.signedState,
                    signedThreshold:AddonManager.SIGNEDSTATE_SIGNED,
                    temporarilyInstalled:addon.temporarilyInstalled,
                    isWebExtension:addon.isWebExtension});
                })().catch(error => done({error:String(error)}));
                """, addon_id, asynchronous=True,
            )

    def screenshot(self, path, *, chrome=False):
        if chrome:
            with self.chrome():
                encoded = self.command("GET", "/screenshot")
        else:
            encoded = self.command("GET", "/screenshot")
        path.write_bytes(base64.b64decode(encoded, validate=True))

    def show_installed_addon(self, addon_id):
        self.navigate('about:addons')
        wait_for('the add-ons view controller', lambda: self.script('return !!window.gViewController;'))
        self.script("window.gViewController.loadView('list/extension');")
        return wait_for('the installed extension card', lambda: self.script("return Array.from(document.querySelectorAll('addon-card')).some(card=>card.addon?.id===arguments[0]);", addon_id))


class FixtureHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if urllib.parse.urlsplit(self.path).path == '/slow-download':
            self.send_response(200)
            self.send_header('Content-Type','application/octet-stream')
            self.send_header('Content-Length',str(4*1024*1024))
            self.end_headers()
            try:
                for _ in range(64):
                    self.wfile.write(b'x'*65536);self.wfile.flush();time.sleep(0.05)
            except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError): pass
            return
        if urllib.parse.urlsplit(self.path).path == '/download':
            body=b'Minefox integration download\n'
            self.send_response(200)
            self.send_header('Content-Type','text/plain')
            self.send_header('Content-Disposition','attachment; filename="minefox-test.txt"')
            self.send_header('Content-Length',str(len(body)))
            self.end_headers();self.wfile.write(body);return
        if urllib.parse.urlsplit(self.path).path not in ("/", "/fixture", "/favicon.ico"):
            self.send_error(404)
            return
        body = b"""<!doctype html><html lang="en"><meta charset="utf-8">
        <title>Minefox local extension fixture</title>
        <style>body{font:18px system-ui;background:#182028;color:#edf5ee;margin:48px}
        main{max-width:760px;padding:32px;border:1px solid #6ead96;border-radius:20px}
        h1{color:#b4e5cf}pre{white-space:pre-wrap;overflow-wrap:anywhere}</style>
        <main id="qa-fixture"><h1>Minefox WebExtensions fixture</h1>
        <p>Loopback-only test page. No external resources.</p>
        <pre id="probe-result">Waiting for the local test extension.</pre></main></html>"""
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


def make_probe_extension(path):
    manifest = {
        "manifest_version": 2,
        "name": "Minefox local integration probe",
        "version": "1.0.0",
        "browser_specific_settings": {"gecko": {"id": PROBE_ID, "strict_min_version": "115.0"}},
        "permissions": ["storage"],
        "background": {"scripts": ["background.js"], "persistent": False},
        "content_scripts": [{"matches": ["http://127.0.0.1/*"], "js": ["content.js"], "run_at": "document_idle"}],
        "chrome_url_overrides": {"newtab": "newtab.html"},
    }
    background = """
    browser.runtime.onMessage.addListener(async (message, sender) => {
      if (!message || message.kind !== 'minefox-probe') return undefined;
      const previous = await browser.storage.local.get('probeCounter');
      const counter = Number(previous.probeCounter || 0) + 1;
      await browser.storage.local.set({probeCounter:counter});
      const stored = await browser.storage.local.get('probeCounter');
      const info = await browser.runtime.getBrowserInfo();
      return {ok:true, counter, stored:stored.probeCounter,
        browser:info.name, version:info.version, senderURL:sender.url};
    });
    """
    content = """
    (async () => {
      try {
        const reply = await browser.runtime.sendMessage({kind:'minefox-probe'});
        document.documentElement.setAttribute('data-minefox-addon', JSON.stringify(reply));
        const output = document.getElementById('probe-result');
        if (output) output.textContent = JSON.stringify(reply, null, 2);
      } catch (error) {
        document.documentElement.setAttribute('data-minefox-addon', JSON.stringify({error:String(error)}));
      }
    })();
    """
    newtab = """<!doctype html><html><meta charset="utf-8">
    <title>Minefox extension new-tab override</title>
    <style>body{font:24px system-ui;background:#182028;color:#b4e5cf;margin:64px}</style>
    <h1 id="minefox-extension-newtab">WebExtension new-tab override works</h1>
    <p>This page belongs only to the temporary local QA extension.</p></html>"""
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("manifest.json", json.dumps(manifest))
        archive.writestr("background.js", background)
        archive.writestr("content.js", content)
        archive.writestr("newtab.html", newtab)


def home_details(driver):
    return driver.script(
        """
        const form = document.getElementById('search-form');
        if (!form) return null;
        const field = form.querySelector('input[name="q"]');
        return {url:location.href, title:document.title,
          method:form.method.toLowerCase(), action:form.action,
          queryField:field && {name:field.name, type:field.type},
          links:Array.from(document.querySelectorAll('a[href]'),a => ({text:a.textContent.trim(),href:a.href}))};
        """
    )


def signing_state(driver):
    with driver.chrome():
        result = driver.script(
            """
            return {
              signaturesRequired:Services.prefs.getBoolPref('xpinstall.signatures.required',true),
              signaturesDefault:Services.prefs.getDefaultBranch('').getBoolPref('xpinstall.signatures.required',true),
              signatureHasUserValue:Services.prefs.prefHasUserValue('xpinstall.signatures.required'),
              contentSandboxLevel:Services.prefs.getIntPref('security.sandbox.content.level',-1),
              privateAutostart:Services.prefs.getBoolPref('browser.privatebrowsing.autostart',false)
            };
            """
        )
    require(result["signaturesRequired"] is True, f"Extension signature enforcement is disabled: {result}")
    require(result["signaturesDefault"] is True, f"Unexpected signature-enforcement default: {result}")
    require(result["contentSandboxLevel"] > 0, f"Content sandbox is disabled: {result}")
    require(result["privateAutostart"] is False, "Containers cannot be tested in always-private mode")
    return result


def verify_signed_addon(driver, expected_id, expected_version):
    state = wait_for(
        "the signed add-on to be active",
        lambda: driver.addon_state(expected_id),
        lambda value: isinstance(value, dict) and value.get("isActive") is True,
    )
    require("error" not in state, f"AddonManager query failed: {state}")
    require(state["version"] == expected_version, f"Unexpected add-on version: {state}")
    require(state["userDisabled"] is False and state["appDisabled"] is False, f"Add-on is disabled: {state}")
    require(state.get("temporarilyInstalled") is False, f"Expected a normal persistent installation: {state}")
    threshold = state.get("signedThreshold")
    require(isinstance(threshold, int) and state.get("signedState", -1) >= threshold,
            f"Mozilla signature was not accepted: {state}")
    return state


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--driver", required=True, type=Path)
    parser.add_argument("--browser", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--signed-addon", required=True, type=Path)
    args = parser.parse_args()
    browser = args.browser.expanduser().resolve(strict=True)
    driver_path = args.driver.expanduser().resolve(strict=True)
    signed_addon = args.signed_addon.expanduser().resolve(strict=True)
    output = args.output.expanduser().resolve()
    require(output != Path(output.anchor), "--output must be a dedicated QA directory, not a drive root")
    output.mkdir(parents=True, exist_ok=True)
    run_directory = Path(tempfile.mkdtemp(prefix="gecko-integration-", dir=output)).resolve()
    profile = (run_directory / "qa-profile").resolve()
    profile.mkdir()
    require(profile.is_relative_to(output), "QA profile escaped the output directory")
    dark_storage=profile/'browser-extension-data/addon@darkreader.org/storage.js'
    dark_storage.parent.mkdir(parents=True)
    dark_storage.write_text(json.dumps({'schemeVersion':2,'enabled':True,'enabledByDefault':True,'disabledFor':['/^file:/'],'syncSettings':False,'syncSitesFixes':False,'fetchNews':False,'changeBrowserTheme':False,'enableForPDF':False,'theme':{'mode':1,'darkSchemeBackgroundColor':'#000000','darkSchemeTextColor':'#e8e8e8'}}),encoding='utf-8')
    (profile/'minefox-dark-mode-seeded.json').write_text('{"version":1}',encoding='utf-8')

    screenshots = run_directory / "screenshots"
    screenshots.mkdir()
    report_path = output / "integration-report.json"
    report = {
        "status": "running",
        "started_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "browser": str(browser), "driver": str(driver_path),
        "run_directory": str(run_directory), "profile": str(profile),
        "notes": [
            "Headless GeckoDriver test; the automation server is loopback-only.",
            "Only the generated QA profile is used. It is intentionally retained with the evidence.",
            "Signed-XPI installation uses WebDriver, not the normal AMO installation UI.",
            "Temporary test-extension installation is distinct from signed persistent installation.",
            "The search-form test inspects GET/Qwant configuration without submitting an external search.",
            "No signature-validation or sandbox preference is disabled by this script.",
        ],
        "checks": [{"name": name, "status": "not_run"} for name in CHECK_NAMES],
    }

    def save_report():
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    def check(name, action):
        entry = next(item for item in report["checks"] if item["name"] == name)
        started = time.monotonic()
        try:
            entry["details"] = action()
            entry["status"] = "passed"
        except Exception as error:
            entry["status"] = "failed"
            entry["error"] = str(error)
            raise
        finally:
            entry["elapsed_seconds"] = round(time.monotonic() - started, 3)
            save_report()

    process = None
    driver = None
    server = None
    server_thread = None
    log = None
    exit_code = 1
    try:
        require(not os.environ.get("MOZ_DISABLE_CONTENT_SANDBOX"), "Inherited MOZ_DISABLE_CONTENT_SANDBOX must not disable the sandbox")
        manifest = read_addon_manifest(signed_addon)
        report["signed_addon"] = {
            "path": str(signed_addon), "id": CONTAINERS_ID, "version": manifest["version"],
            "sha256": hashlib.sha256(signed_addon.read_bytes()).hexdigest(),
            "incognito": manifest.get("incognito"),
        }
        probe_path = run_directory / "local-probe.xpi"
        make_probe_extension(probe_path)
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FixtureHandler)
        server_thread = threading.Thread(target=server.serve_forever, daemon=True)
        server_thread.start()
        fixture_url = f"http://127.0.0.1:{server.server_port}/fixture"
        report["fixture_url"] = fixture_url

        port, marionette_port = available_port(), available_port()
        while marionette_port == port:
            marionette_port = available_port()
        log_path = run_directory / "geckodriver.log"
        log = log_path.open("wb")
        command = [str(driver_path), "--host", "127.0.0.1", "--port", str(port),
                   "--marionette-port", str(marionette_port), "--allow-system-access", "--log", "info"]
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        driver_env = os.environ.copy()
        driver_env["XUL_APP_FILE"] = str((browser.parent / "browser/minefox.ini").resolve())
        driver_env["MOZ_CRASHREPORTER_DISABLE"] = "1"
        process = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT, creationflags=flags, env=driver_env)
        driver = Driver(f"http://127.0.0.1:{port}")

        def driver_ready():
            require(process.poll() is None, f"GeckoDriver exited early with code {process.returncode}")
            try:
                return driver.command("GET", "/status", session=False, timeout=1)
            except urllib.error.URLError:
                return None

        wait_for("GeckoDriver's loopback HTTP server", driver_ready, timeout=15)
        capabilities = driver.start(browser, profile)

        def check_capabilities():
            require(capabilities.get("browserName", "").lower() in ("firefox", "minefox"), f"Unexpected browser: {capabilities}")
            version = capabilities.get("browserVersion", "")
            require(version.split(".")[0] == EXPECTED_MAJOR, f"Expected Firefox {EXPECTED_MAJOR}, got {version}")
            effective_profile = Path(capabilities["moz:profile"]).resolve()
            require(effective_profile == profile, f"Runtime used a different profile: {effective_profile}")
            ua = driver.script("return navigator.userAgent;")
            require("Gecko/" in ua and f"Firefox/{EXPECTED_MAJOR}." in ua, f"Unexpected Gecko user agent: {ua}")
            require('Minefox/' not in ua, f'Own browser name adds a user-agent fingerprint: {ua}')
            with driver.chrome():
                app_info = driver.script("return {name:Services.appinfo.name, vendor:Services.appinfo.vendor, ID:Services.appinfo.ID, version:Services.appinfo.version, platformVersion:Services.appinfo.platformVersion};")
            require(app_info["name"] == "Minefox", f"Runtime application name was not changed: {app_info}")
            require(app_info["vendor"] == "Minefox", f"Runtime vendor was not changed: {app_info}")
            require(app_info["version"].split(".")[0] == EXPECTED_MAJOR, f"Unexpected runtime application version: {app_info}")
            return {"capabilities": capabilities, "user_agent": ua, "application_info": app_info,
                    "app_ini": str(browser.parent / "browser" / "minefox.ini")}

        check("gecko_capabilities_and_isolated_profile", check_capabilities)
        check("extension_signing_and_content_sandbox", lambda: signing_state(driver))
        baseline_home = {}

        def check_default_home():
            driver.open_browser_tab()
            details = wait_for("Minefox's local home page", lambda: home_details(driver))
            scheme = urllib.parse.urlsplit(details["url"]).scheme
            require(scheme in ("file", "about", "chrome", "resource"), f"Home is not a local packaged page: {details['url']}")
            require(details["title"] == "New Tab", f"Unexpected new-tab title: {details['title']}")
            with driver.chrome():
                branding = driver.script("return {title:document.title, defaultTitle:document.documentElement.getAttribute('data-title-default')};")
            require("Minefox" in branding["title"], f"Minefox name is missing from browser chrome: {branding}")
            require("Mozilla Firefox" not in branding["title"], f"Firefox branding remains in the browser-window title: {branding}")
            theme = driver.addon_state('firefox-compact-dark@mozilla.org')
            require(theme and theme.get('isActive'), f'Minefox default dark theme is not active: {theme}')
            with driver.chrome():
                theme['colors'] = driver.script("const root=getComputedStyle(document.documentElement);return {toolbar:root.getPropertyValue('--toolbar-bgcolor').trim(),frame:root.getPropertyValue('--toolbox-bgcolor').trim()};")
            require(theme['colors'] == {'toolbar':'#000000','frame':'#000000'}, f'Minefox theme colors were not applied: {theme}')
            appearance = driver.script("return {background:getComputedStyle(document.documentElement).getPropertyValue('--background').trim(), icon:document.querySelector('.fox-mark')?.getAttribute('src'), iconWidth:document.querySelector('.fox-mark')?.naturalWidth};")
            require(appearance["background"] == "#18191d" and appearance["icon"] == "browser-icon.png" and appearance["iconWidth"] == 512, f"Minefox theme/icon did not load: {appearance}")
            baseline_home.update(details)
            driver.screenshot(screenshots / "01-minefox-home.png")
            driver.screenshot(screenshots / "02-minefox-browser-chrome.png", chrome=True)
            return {"home": details, "browser_chrome": branding, "appearance": appearance, "theme": theme}

        check("minefox_default_new_tab_and_branding", check_default_home)

        def check_home_form():
            details = home_details(driver)
            require(details["method"] == "get", f"Search is not a GET form: {details}")
            action = urllib.parse.urlsplit(details["action"])
            require(action.scheme == "https" and action.hostname == "www.qwant.com", f"Unexpected search destination: {details['action']}")
            require((details.get("queryField") or {}).get("name") == "q", "Search form has no q query field")
            visible = driver.script("return {text:document.body.innerText, favorites:document.getElementById('favorites').hidden};")
            require('MIDNIGHT' not in visible['text'] and 'Firefox \u00b7 Gecko' not in visible['text'] and visible['favorites'], 'Default home is not minimal')
            driver.script("document.getElementById('customize').click(); document.getElementById('manage-favorites').click(); const f=document.getElementById('favorite-form'); f.elements.label.value='Local test'; f.elements.address.value=arguments[0]; f.requestSubmit();", fixture_url)
            wait_for('favorite saved and rendered', lambda: driver.script("return document.querySelector('#favorites a')?.href;"), lambda value:value==fixture_url)
            driver.navigate(driver.current_url())
            wait_for('favorite persistence', lambda: driver.script("return document.querySelector('#favorites a')?.href;"), lambda value:value==fixture_url)
            driver.command('POST','/window/rect',{'width':390,'height':780})
            layout = driver.script('return {width:innerWidth, scroll:document.documentElement.scrollWidth, height:innerHeight, scrollHeight:document.documentElement.scrollHeight};')
            require(layout['scroll'] <= layout['width'] and layout['scrollHeight'] <= layout['height'], f'Home overflows a narrow window: {layout}')
            driver.screenshot(screenshots / '08-home-narrow-favorite.png')
            driver.script("document.getElementById('customize').click(); document.getElementById('manage-favorites').click(); document.querySelector('#favorite-list button').click(); document.getElementById('close-dialog').click();")
            require(driver.script("return document.getElementById('favorites').hidden;"), 'Removing a favorite did not restore the clean home')
            driver.script("document.getElementById('customize').click(); document.getElementById('manage-favorites').click(); const f=document.getElementById('favorite-form'); f.elements.label.value='Invalid'; f.elements.address.value='javascript:alert(1)'; f.requestSubmit();")
            require(driver.script("return !document.getElementById('favorite-error').hidden && document.getElementById('favorites').hidden;"), 'Favorite accepted a non-web scheme')
            driver.script("document.getElementById('close-dialog').click();")
            driver.command('POST','/window/rect',{'width':1280,'height':900})
            wait_for('home state', lambda:driver.script("return document.documentElement.dataset.homeReady==='true';"))
            driver.click('#customize')
            driver.click('[name="background"][value="ocean"]')
            driver.click('#show-logo')
            driver.script("const e=document.getElementById('home-position');e.value='top';e.dispatchEvent(new Event('change',{bubbles:true}));")
            driver.click('#close-customize')
            driver.navigate(driver.current_url())
            saved=driver.script("return {background:document.documentElement.dataset.background,logo:document.documentElement.dataset.logo,position:document.documentElement.dataset.position};")
            require(saved=={'background':'ocean','logo':'off','position':'top'},f'New-tab appearance did not persist: {saved}')
            wait_for('home state', lambda:driver.script("return document.documentElement.dataset.homeReady==='true';"))
            driver.click('#customize')
            driver.script("const e=document.getElementById('custom-color-hex');e.value='#124578';e.dispatchEvent(new Event('input',{bubbles:true}));")
            require(driver.script("return getComputedStyle(document.documentElement).getPropertyValue('--background').trim();")=='#124578','Custom color was not applied')
            driver.click('#close-customize')
            driver.navigate(driver.current_url())
            require(driver.script("return document.documentElement.dataset.background;")=='#124578','Custom HEX color was not retained')
            wait_for('home state', lambda:driver.script("return document.documentElement.dataset.homeReady==='true';"))
            driver.click('#customize')
            geometry=driver.script("const e=document.getElementById('show-logo'),s=getComputedStyle(e),k=getComputedStyle(e,'::before');return {padding:s.padding,height:e.getBoundingClientRect().height,knob:k.height,top:k.top,close:getComputedStyle(document.getElementById('close-customize')).fontSize,eyedropper:document.getElementById('color-eyedropper').hasAttribute('eyedropper')};")
            require(geometry=={'padding':'0px','height':20,'knob':'14px','top':'2px','close':'24px','eyedropper':True},f'Customization controls have wrong geometry: {geometry}')
            upload=driver.command('POST','/element',{'using':'css selector','value':'#wallpaper-file'})
            driver.command('POST',f"/element/{upload['element-6066-11e4-a52e-4f735466cecf']}/value",{'text':str(ROOT/'gecko/branding/icon128.png')})
            wait_for('local wallpaper',lambda:driver.script("return document.documentElement.hasAttribute('has-wallpaper');"))
            driver.screenshot(screenshots/'14-newtab-customization.png')
            driver.click('#remove-wallpaper')
            require(driver.script("return !document.documentElement.hasAttribute('has-wallpaper');"),'Wallpaper was not removed')
            driver.click('#reset-appearance')
            require(driver.script("return document.documentElement.dataset.background==='midnight'&&document.documentElement.dataset.logo==='on';"),'Appearance defaults were not restored')
            driver.click('#close-customize')
            return {"customization_persisted":True,"local_wallpaper":True,"method": details["method"], "search_action": details["action"], "query_field": details["queryField"], "links": details["links"]}

        check("minimal_home_search_and_favorites", check_home_form)
        def check_website_dark_mode():
            addon=wait_for('signed website color extension',lambda:driver.addon_state('addon@darkreader.org'),lambda a:isinstance(a,dict) and a.get('isActive'))
            require(addon['signedState']>=addon['signedThreshold'] and not addon['temporarilyInstalled'],'Website colors extension is not signed')
            with driver.chrome():
                placed = driver.script("return Services.prefs.getIntPref('minefox.websiteColors.setup',0) === 1 && !!CustomizableUI.getPlacementOfWidget('addon_darkreader_org-browser-action');")
                require(placed, 'Website colors action was not placed on the toolbar')
                options=driver.script("const {ExtensionParent}=ChromeUtils.importESModule('resource://gre/modules/ExtensionParent.sys.mjs');return ExtensionParent.GlobalManager.getExtension('addon@darkreader.org').baseURI.resolve('ui/options/index.html');")
                engine=driver.script("return {customIcon:Services.prefs.getBoolPref('browser.shell.customIcon.enabled'),parentBinary:Services.prefs.getBoolPref('dom.ipc.alwaysUseParentBinary'),nativeUpdates:Services.policies.isAllowed('appUpdate'),siteProcesses:Services.prefs.getIntPref('dom.ipc.processCount.webIsolated')};")
            require(engine=={'customIcon':False,'parentBinary':False,'nativeUpdates':False,'siteProcesses':1},f'Browser native guard defaults incorrect: {engine}')
            driver.navigate(options)
            data=driver.script("const done=arguments[arguments.length-1];browser.runtime.sendMessage({type:'ui-bg-get-data'}).then(done,e=>done({error:String(e)}));",asynchronous=True)
            settings=data.get('data',data).get('settings',{})
            require(settings.get('theme',{}).get('darkSchemeBackgroundColor')=='#000000' and settings.get('syncSettings') is False and settings.get('fetchNews') is False,f'Website color defaults not loaded: {settings}')
            driver.navigate(fixture_url)
            wait_for('dark website CSS',lambda:driver.script("return !!document.querySelector('style.darkreader');"))
            color=driver.script("return getComputedStyle(document.body).backgroundColor;")
            require(color not in ['rgb(255, 255, 255)','rgba(0, 0, 0, 0)'],f'Website was not darkened: {color}')
            driver.navigate(options)
            driver.script("const done=arguments[arguments.length-1];browser.runtime.sendMessage({type:'ui-bg-change-settings',data:{disabledFor:['/^file:/','127.0.0.1']}}).then(()=>done(true),e=>done({error:String(e)}));",asynchronous=True)
            driver.navigate(fixture_url)
            time.sleep(0.5)
            require(not driver.script("return !!document.querySelector('style.darkreader');"),'Per-site dark-mode exception not applied')
            driver.navigate(options)
            driver.script("const done=arguments[arguments.length-1];browser.runtime.sendMessage({type:'ui-bg-change-settings',data:{disabledFor:['/^file:/']}}).then(()=>done(true));",asynchronous=True)
            driver.navigate(fixture_url)
            wait_for('restored dark website CSS',lambda:driver.script("return !!document.querySelector('style.darkreader');"))
            return {'signed':True,'black_default':True,'per_site_toggle':True,'native_guards':engine}
        check('signed_website_dark_mode',check_website_dark_mode)


        def check_privacy_settings():
            addon=wait_for('bundled signed uBlock Origin',lambda:driver.addon_state('uBlock0@raymondhill.net'),lambda v:isinstance(v,dict) and v.get('isActive'))
            require(addon['signedState']>=addon['signedThreshold'] and not addon['temporarilyInstalled'],f'uBlock is not normally signed/installed: {addon}')
            driver.navigate(fixture_url)
            driver.command('POST','/cookie',{'cookie':{'name':'minefox_export_probe','value':'synthetic-session','path':'/','expiry':int(time.time())+86400}})
            original_handle = driver.command('GET', '/window')
            driver.open_minefox_settings()
            require(driver.current_url().endswith('#minefoxPrivacy'), 'Privacy entry did not open the native category')
            with driver.chrome():
                snapshot=driver.script("return window.Minefox.cookieSnapshot().some(c=>c.name==='minefox_export_probe'&&c.value==='synthetic-session');")
                require(snapshot is True,'Cookie export snapshot omitted the test cookie')
                export=run_directory/'synthetic-cookies.json'
                driver.script('const done=arguments[arguments.length-1];window.Minefox.writeCookieExport(arguments[0]).then(()=>done(true),e=>done({error:String(e)}));',str(export),asynchronous=True)
                exported=json.loads(export.read_text(encoding='utf-8'))
                require(exported['format']=='minefox.cookies.v1' and any(c['name']=='minefox_export_probe' for c in exported['cookies']),'JSON cookie export did not preserve the synthetic cookie')
            for selector,pref,expected in [('[id="setting-javascript.enabled"]','javascript.enabled',False),('[id="setting-javascript.enabled"]','javascript.enabled',True),('#minefox-reject-cookies','network.cookie.cookieBehavior',2),('#minefox-reject-cookies','network.cookie.cookieBehavior',5),('[id="setting-privacy.sanitize.sanitizeOnShutdown"]','privacy.sanitize.sanitizeOnShutdown',True),('[id="setting-privacy.sanitize.sanitizeOnShutdown"]','privacy.sanitize.sanitizeOnShutdown',False)]:
                driver.click(selector)
                with driver.chrome():
                    value=driver.script("return typeof arguments[1]==='boolean'?Services.prefs.getBoolPref(arguments[0]):Services.prefs.getIntPref(arguments[0]);",pref,expected)
                require(value==expected,f'Privacy control failed: {pref}: {value}')
            driver.script("document.querySelector('.main-content').scrollTop=0;")
            driver.screenshot(screenshots/'12-minefox-settings.png',chrome=True)
            driver.screenshot(screenshots/'16-privacy-content.png')
            driver.click('#category-MinefoxTabs')
            wait_for('native tabs category',driver.current_url,lambda v:v.endswith('#minefoxTabs'))
            driver.click('[id="setting-sidebar.verticalTabs"]')
            with driver.chrome():
                require(driver.script("return Services.prefs.getBoolPref('sidebar.verticalTabs');"),'Vertical tab control failed')
            driver.click('[id="setting-sidebar.verticalTabs"]')
            for pref, value in [('minefox.memorySaver.delayMinutes', 5), ('browser.sessionhistory.max_total_viewers', 0), ('minefox.memorySaver.delayMinutes', 2), ('browser.sessionhistory.max_total_viewers', 2)]:
                driver.script("const e=document.getElementById('setting-'+arguments[0]);e.value=String(arguments[1]);e.dispatchEvent(new Event('command',{bubbles:true}));", pref, value)
                with driver.chrome():
                    require(driver.script('return Services.prefs.getIntPref(arguments[0]);', pref) == value, f'Native memory setting failed: {pref}')
            driver.screenshot(screenshots/'13-minefox-tabs.png',chrome=True)
            driver.click('#category-home')
            wait_for('native home category',driver.current_url,lambda value:value.endswith('#home'))
            driver.screenshot(screenshots/'15-native-home-settings.png',chrome=True)
            with driver.chrome():
                cleaned=driver.script("return window.Minefox.cleanLink('https://example.com/path?utm_source=test&fbclid=123&q=keep#section');")
                require(cleaned=='https://example.com/path?q=keep#section',f'Clean link corrupted the destination: {cleaned}')
                require(driver.script("return window.Minefox.cleanLink('https://example.com/?q=two%20words&sig=a%2fb&utm_source=test');") == 'https://example.com/?q=two%20words&sig=a%2fb', 'Clean link changed retained query encoding')
                require(driver.script("return window.Minefox.cleanLink('about:preferences');") is None,'Clean link accepted a privileged URL')
                require(driver.script("return !!document.getElementById('minefox-privacy-button') && !!document.getElementById('minefox-copy-clean-link');"),'Native privacy/tab entry missing')
                cleared=driver.script('const done=arguments[arguments.length-1];window.Minefox.clearCookies().then(done);',asynchronous=True)
                require(cleared==0,'Cookie deletion failed')
                require(driver.script("return !window.Minefox.cookieSnapshot().some(c=>c.name==='minefox_export_probe');"),'Cookie survived deletion')
            driver.command('DELETE','/window')
            driver.command('POST','/window',{'handle':original_handle})
            return {'ublock':addon,'cookie_snapshot':True,'cookie_deletion':True,'controls':True}

        check('minefox_privacy_settings_and_bundled_ublock',check_privacy_settings)

        def check_privacy_and_search():
            with driver.chrome():
                wait_for('Minefox native controls',lambda:driver.script('return !!window.Minefox?.ready;'))
                values=driver.script("""const done=arguments[arguments.length-1];(async()=>{const {SearchService}=ChromeUtils.importESModule('moz-src:///toolkit/components/search/SearchService.sys.mjs');await SearchService.init();const engine=await SearchService.getDefault();const privateEngine=await SearchService.getDefaultPrivate();done({engine:engine.name,privateEngine:privateEngine.name,submission:engine.getSubmission('Minefox & privacy','text/html').uri.spec,locale:Services.locale.appLocaleAsBCP47,tracking:Services.prefs.getBoolPref('privacy.trackingprotection.enabled'),fingerprinting:Services.prefs.getBoolPref('privacy.fingerprintingProtection'),gpc:Services.prefs.getBoolPref('privacy.globalprivacycontrol.enabled'),httpsOnly:Services.prefs.getBoolPref('dom.security.https_only_mode'),suggestions:Services.prefs.getBoolPref('browser.search.suggest.enabled'),cookieBehavior:Services.prefs.getIntPref('network.cookie.cookieBehavior'),prelaunch:Services.prefs.getIntPref('dom.ipc.processPrelaunch.fission.number'),fission:Services.appinfo.fissionAutostart,safeBrowsing:Services.prefs.getBoolPref('browser.safebrowsing.malware.enabled')&&Services.prefs.getBoolPref('browser.safebrowsing.phishing.enabled'),identity:window.Minefox.identity,controls:!!document.getElementById('minefox-button')});})().catch(e=>done({error:String(e)}));""",asynchronous=True)
            require(values.get('engine')=='Qwant' and values.get('privateEngine')=='Qwant',f'Qwant defaults not applied: {values}')
            search=urllib.parse.urlsplit(values['submission']);query=urllib.parse.parse_qs(search.query)
            require(search.scheme=='https' and search.hostname=='www.qwant.com' and query.get('q')==['Minefox & privacy'],f'Wrong search submission: {values}')
            require(values['locale']=='en-US' and values['controls'],f'English/native UI unavailable: {values}')
            require(all(values[k] is True for k in ('tracking','fingerprinting','gpc','httpsOnly','fission','safeBrowsing')),f'Privacy/security protections missing: {values}')
            require(values['suggestions'] is False and values['prelaunch']==1 and values['cookieBehavior']==5,f'Unexpected privacy/performance defaults: {values}')
            driver.screenshot(screenshots/'09-minefox-english-browser.png',chrome=True)
            with driver.chrome():
                element=driver.command('POST','/element',{'using':'css selector','value':'#minefox-button'})
                driver.command('POST',f"/element/{element['element-6066-11e4-a52e-4f735466cecf']}/click",{})
                wait_for('the Minefox controls popup',lambda:driver.script("return document.getElementById('minefox-panel').state === 'open';"),lambda value:value is True)
            driver.screenshot(screenshots/'10-minefox-controls.png',chrome=True)
            with driver.chrome():
                element=driver.command('POST','/element',{'using':'css selector','value':'#minefox-panel'})
                encoded=driver.command('GET',f"/element/{element['element-6066-11e4-a52e-4f735466cecf']}/screenshot")
                (screenshots/'11-minefox-panel.png').write_bytes(base64.b64decode(encoded))
                for selector,preference,expected in [('#minefox-memory-saver','minefox.memorySaver.enabled',False),('#minefox-memory-saver','minefox.memorySaver.enabled',True),('#minefox-compact','browser.uidensity',1)]:
                    driver.script("const p=document.getElementById('minefox-panel'); if(p.state!=='open') p.openPopup(document.getElementById('minefox-button'),'after_end');")
                    # Native popup widgets have no reliable headless pointer coordinates.
                    # Activate the native element; preferences-page controls use WebDriver clicks.
                    driver.script("document.querySelector(arguments[0]).click();", selector)
                    actual=driver.script("return typeof arguments[1]==='boolean'?Services.prefs.getBoolPref(arguments[0]):Services.prefs.getIntPref(arguments[0]);",preference,expected)
                    require(actual==expected,f'Native control did not change {preference}: {actual}')
                driver.script("Services.prefs.setIntPref('browser.uidensity',0);")
            with driver.chrome():driver.script("document.getElementById('minefox-panel').hidePopup();")
            with driver.chrome():
                updates=driver.script("const done=arguments[arguments.length-1];window.Minefox.checkUpdates().then(done);",asynchronous=True)
            require(updates.get('current')=='162.0.1' and updates.get('latest'),f'Security release check failed: {updates}')
            values['updates']=updates
            with driver.chrome():
                driver.script("for(const product of ['monitor','relay','vpn'])Services.prefs.setBoolPref('identity.fxaccounts.toolbar.pxiToolbarEnabled.'+product+'Enabled',true);")
                driver.script("const done=arguments[arguments.length-1];gSync.toggleAccountPanel(null,new MouseEvent('mousedown',{button:0})).then(()=>done(true),e=>done({error:String(e)}));",asynchronous=True)
                wait_for('native account panel',lambda:driver.script("return !!document.getElementById('PanelUI-fxa-cta-menu');"))
                promo=driver.script('''window.gSync.updateCTAPanel();const count=gBrowser.tabs.length;window.gSync.openGetFirefoxMobile();return {cta:document.getElementById('PanelUI-fxa-cta-menu').hidden,mobile:getComputedStyle(document.getElementById('PanelUI-fxa-menu-get-firefox-mobile')).display,unchanged:gBrowser.tabs.length===count};''')
                driver.script('PanelUI.hide();')
            require(promo=={'cta':True,'mobile':'none','unchanged':True},f'Foreign product promotions still active: {promo}')
            values['product_promotions_removed']=promo
            return values

        check('qwant_privacy_defaults_and_english_interface',check_privacy_and_search)

        def check_memory_saver():
            handles={}
            for kind in ('eligible','pinned','form','kept','media','selected'):
                result=driver.command('POST','/window/new',{'type':'tab'});handle=result['handle']
                driver.command('POST','/window',{'handle':handle});driver.navigate(fixture_url+'?memory='+kind)
                handles[kind]=handle
                with driver.chrome():
                    driver.script("const tab=gBrowser.selectedTab;tab._minefoxQAKind=arguments[0];if(arguments[0]==='pinned')gBrowser.pinTab(tab);if(arguments[0]==='kept')ChromeUtils.importESModule('moz-src:///browser/components/sessionstore/SessionStore.sys.mjs').SessionStore.setCustomTabValue(tab,'minefox.keepAwake','true');if(arguments[0]==='media')tab.setAttribute('soundplaying','true');",kind)
                if kind=='form':
                    driver.script("const input=document.createElement('input');input.id='draft';document.body.append(input);")
                    element=driver.command('POST','/element',{'using':'css selector','value':'#draft'})
                    identifier=element['element-6066-11e4-a52e-4f735466cecf']
                    driver.command('POST',f'/element/{identifier}/value',{'text':'Keep this unsaved draft'})
            with driver.chrome():
                download=driver.script("const done=arguments[arguments.length-1];(async()=>{const {Downloads}=ChromeUtils.importESModule('resource://gre/modules/Downloads.sys.mjs');window.minefoxQADownload=await Downloads.createDownload({source:arguments[0],target:arguments[1]});const list=await Downloads.getList(Downloads.ALL);await list.add(window.minefoxQADownload);window.minefoxQADownload.start().catch(()=>{});done(true);})().catch(e=>done({error:String(e)}));",fixture_url.rsplit('/',1)[0]+'/slow-download',str(run_directory/'protected-download.bin'),asynchronous=True)
                require(download is True,f'Could not start fixture download: {download}')
                wait_for('the active download',lambda:driver.script('return window.minefoxQADownload.stopped===false;'))
                blocked=driver.script("const done=arguments[arguments.length-1];window.Minefox.suspendIdleTabs({minimumAgeMs:0}).then(done);",asynchronous=True)
                require(blocked.get('reason')=='download',f'Active download was not protected: {blocked}')
                driver.script("const done=arguments[arguments.length-1];window.minefoxQADownload.cancel().then(()=>done(true));",asynchronous=True)
                result=driver.script("const done=arguments[arguments.length-1];window.Minefox.suspendIdleTabs({minimumAgeMs:0}).then(done,e=>done({error:String(e)}));",asynchronous=True)
                states=driver.script("return Object.fromEntries(Array.from(gBrowser.tabs).filter(t=>t._minefoxQAKind).map(t=>[t._minefoxQAKind,{pending:t.hasAttribute('pending'),selected:t.selected,pinned:t.pinned}]));")
            require(result.get('paused',0)>0,f'No background tabs were paused: {result}')
            require(states['eligible']['pending'] is True,f'Eligible tab stayed loaded: {states}')
            require(all(states[k]['pending'] is False for k in ('pinned','form','kept','media','selected')),f'A protected tab was unloaded: {states}')
            driver.command('POST','/window',{'handle':handles['eligible']})
            wait_for('paused tab restoration',lambda:driver.script("return document.getElementById('qa-fixture')?.id;"))
            require(driver.current_url()==fixture_url+'?memory=eligible','Restoring the paused tab lost its address')
            driver.command('POST','/window',{'handle':handles['form']})
            require(driver.script("return document.getElementById('draft').value;")=='Keep this unsaved draft','Unsaved form text was lost')
            # Remove the synthetic media flag, then leave the selected tab live.
            with driver.chrome():driver.script("for(const tab of gBrowser.tabs)if(tab._minefoxQAKind==='media')tab.removeAttribute('soundplaying');")
            with driver.chrome():
                driver.script("window.minefoxQAReclaims=0;window.minefoxQAMemoryObserver=(subject,topic,data)=>{if(data==='heap-minimize')window.minefoxQAReclaims++;};Services.obs.addObserver(window.minefoxQAMemoryObserver,'memory-pressure');gBrowser.removeTab(Array.from(gBrowser.tabs).find(t=>t._minefoxQAKind==='eligible'));")
                wait_for('memory reclaim after a tab closes',lambda:driver.script('return window.minefoxQAReclaims;'),timeout=25)
                driver.script("Services.obs.removeObserver(window.minefoxQAMemoryObserver,'memory-pressure');delete window.minefoxQAMemoryObserver;")
            require(driver.script("return document.getElementById('draft').value;")=='Keep this unsaved draft','Memory reclaim lost active form data')
            return {'pause':result,'states':states,'restored':True,'draft_retained':True,'active_download_protected':True,'tab_close_reclaimed_memory':True}

        check('memory_saver_protects_and_restores_tabs',check_memory_saver)

        def check_temporary_extension():
            installed_id = driver.install_addon(probe_path, temporary=True)
            require(installed_id == PROBE_ID, f"Wrong temporary extension ID: {installed_id}")
            driver.navigate(fixture_url)
            encoded = wait_for("the content script's background-message response", lambda: driver.script("return document.documentElement.getAttribute('data-minefox-addon');"))
            result = json.loads(encoded)
            require(result.get("ok") is True, f"Content-script/background messaging failed: {result}")
            require(isinstance(result.get("counter"), int) and result["counter"] > 0 and result["stored"] == result["counter"], f"Background storage roundtrip failed: {result}")
            require(result.get("version", "").split(".")[0] == EXPECTED_MAJOR, f"Runtime API returned an unexpected browser version: {result}")
            require(result.get("senderURL") == fixture_url, f"Message sender was not the local fixture: {result}")
            driver.screenshot(screenshots / "03-webextension-content-messaging-storage.png")
            return {"addon_id": installed_id, "probe": result, "addon": driver.addon_state(PROBE_ID)}

        check("temporary_webextension_content_messaging_storage", check_temporary_extension)

        def check_override():
            driver.open_browser_tab()
            marker = wait_for("the extension's new-tab override", lambda: driver.script("return document.getElementById('minefox-extension-newtab')?.textContent || null;"))
            url = driver.current_url()
            require(urllib.parse.urlsplit(url).scheme == "moz-extension", f"New-tab override did not load from the extension: {url}")
            driver.screenshot(screenshots / "04-extension-new-tab-override.png")
            return {"url": url, "marker": marker}

        check("webextension_new_tab_override", check_override)

        def check_default_restored():
            # Move away first; uninstalling an extension may close its own pages.
            driver.navigate(fixture_url)
            driver.uninstall_addon(PROBE_ID)
            wait_for("the temporary probe to be removed", lambda: driver.addon_state(PROBE_ID), lambda value: value is None)
            driver.open_browser_tab()
            details = wait_for("Minefox home after uninstall", lambda: home_details(driver))
            require(details["url"] == baseline_home["url"], f"The original local new-tab default was not restored: {details['url']}")
            driver.screenshot(screenshots / "05-default-home-restored.png")
            return {"url": details["url"], "title": details["title"]}

        check("default_new_tab_restored_after_extension_removal", check_default_restored)

        def check_signed_install():
            installed_id = driver.install_addon(signed_addon, temporary=False)
            require(installed_id == CONTAINERS_ID, f"Wrong signed add-on ID: {installed_id}")
            state = verify_signed_addon(driver, CONTAINERS_ID, manifest["version"])
            preferences = signing_state(driver)
            driver.show_installed_addon(CONTAINERS_ID)
            driver.screenshot(screenshots / "06-signed-addon-manager.png")
            return {"addon": state, "preferences": preferences,
                    "installation_method": "GeckoDriver local signed XPI; not AMO install UI"}

        check("signed_mozilla_containers_installation", check_signed_install)

        def check_restart():
            first_process = capabilities.get("moz:processID")
            driver.stop_session()
            restarted = driver.start(browser, profile)
            require(Path(restarted["moz:profile"]).resolve() == profile, "Restart did not reuse the dedicated QA profile")
            require(restarted.get("browserVersion", "").split(".")[0] == EXPECTED_MAJOR, "Restart used a different Gecko version")
            state = verify_signed_addon(driver, CONTAINERS_ID, manifest["version"])
            preferences = signing_state(driver)
            driver.show_installed_addon(CONTAINERS_ID)
            driver.screenshot(screenshots / "07-signed-addon-after-restart.png")
            return {"addon": state, "profile": str(profile), "preferences": preferences,
                    "first_browser_process": first_process, "restarted_browser_process": restarted.get("moz:processID")}

        check("signed_extension_survives_same_profile_restart", check_restart)
        def check_native_features():
            driver.navigate(fixture_url)
            download_path = run_directory / 'downloads'
            download_path.mkdir(exist_ok=True)
            with driver.chrome():
                bookmark = driver.script("""const done=arguments[arguments.length-1]; const {PlacesUtils}=ChromeUtils.importESModule('resource://gre/modules/PlacesUtils.sys.mjs'); PlacesUtils.bookmarks.insert({parentGuid:PlacesUtils.bookmarks.unfiledGuid,url:arguments[0],title:'Minefox QA'}).then(b=>done({guid:b.guid,title:b.title}),e=>done({error:String(e)}));""",fixture_url,asynchronous=True)
                require(bookmark.get('guid'),f'Bookmark failed: {bookmark}')
                driver.script("Services.prefs.setStringPref('browser.download.dir',arguments[0]); Services.prefs.setIntPref('browser.download.folderList',2); Services.prefs.setBoolPref('browser.download.useDownloadDir',true);",str(download_path))
            driver.script("const a=document.createElement('a');a.href=arguments[0];a.download='minefox-test.txt';document.body.append(a);a.click();",fixture_url.rsplit('/',1)[0]+'/download')
            target=download_path/'minefox-test.txt'
            wait_for('native download completion',lambda:target.exists() and target.read_bytes()==b'Minefox integration download\n')
            return {'bookmark':bookmark,'download':str(target),'sha256':hashlib.sha256(target.read_bytes()).hexdigest()}

        check('native_bookmark_and_download', check_native_features)

        def check_live_import():
            driver.navigate(fixture_url)
            driver.command('POST','/cookie',{'cookie':{'name':'minefox_import_probe','value':'committed-value','path':'/','expiry':int(time.time())+86400}})
            with driver.chrome():
                result = driver.script("""const done=arguments[arguments.length-1];const login=Cc['@mozilla.org/login-manager/loginInfo;1'].createInstance(Ci.nsILoginInfo);login.init('https://minefox-test.invalid','https://minefox-test.invalid',null,'qa-user','qa-password','username','password');Services.logins.addLoginAsync(login).then(()=>done(true),e=>done({error:String(e)}));""",asynchronous=True)
                require(result is True,f'Could not create synthetic login: {result}')

            def cookie_committed():
                try:
                    with sqlite3.connect((profile/'cookies.sqlite').as_uri()+'?mode=ro',uri=True) as db:
                        return db.execute("SELECT count(*) FROM moz_cookies WHERE name='minefox_import_probe'").fetchone()[0] == 1
                except sqlite3.Error:
                    return False

            wait_for('the persistent cookie to be committed to SQLite',cookie_committed)
            wait_for('the synthetic login database',lambda:(profile/'logins.db').is_file())
            imported = run_directory/'imported-profile'
            launcher = browser.parent.parent/'Minefox.exe'
            # The source Gecko session stays running throughout the import.
            operation = subprocess.run([str(launcher),'--import-waterfox','--source-profile',str(profile),'--profile-dir',str(imported),'--import-only'],capture_output=True,timeout=90)
            require(operation.returncode == 0,f'Live import failed: {operation.stderr.decode(errors="replace")}')
            summary = json.loads((imported/'minefox-import.json').read_text(encoding='utf-8'))
            require(summary['method']=='SQLite online backup (read-only source)','Wrong import mechanism')
            require('cookies.sqlite' in summary['files'] and 'key4.db' in summary['files'] and 'logins.db' in summary['files'],'Import omitted required data')
            require(driver.current_url()==fixture_url,'Import interrupted the source browser')
            driver.stop_session()
            driver.start(browser,imported)
            driver.navigate(fixture_url)
            cookies=driver.command('GET','/cookie')
            require(any(c['name']=='minefox_import_probe' and c['value']=='committed-value' for c in cookies),'Imported persistent cookie was not usable in Gecko')
            with driver.chrome():
                login = driver.script("""const done=arguments[arguments.length-1];Services.logins.getAllLogins().then(items=>done(items.some(item=>item.hostname==='https://minefox-test.invalid'&&item.username==='qa-user'&&item.password==='qa-password')),e=>done({error:String(e)}));""",asynchronous=True)
                bookmark = driver.script("""const done=arguments[arguments.length-1];const {PlacesUtils}=ChromeUtils.importESModule('resource://gre/modules/PlacesUtils.sys.mjs');PlacesUtils.bookmarks.fetch({url:arguments[0]}).then(item=>done(!!item),e=>done({error:String(e)}));""",fixture_url,asynchronous=True)
            require(login is True,'The imported synthetic login could not be decrypted')
            require(bookmark is True,'The imported bookmark was not available')
            require((profile/'places.sqlite').is_file() and (profile/'cookies.sqlite').is_file(),'Source stores were removed')
            preferences=signing_state(driver)
            return {'source_was_running':True,'cookie_usable':True,'synthetic_login_decrypted':True,'bookmark_available':True,'imported_files':summary['files'],'profile':str(imported),'preferences':preferences}

        check('live_waterfox_import_cookie_login_bookmark_roundtrip',check_live_import)

        def check_legacy_login():
            with driver.chrome():
                encrypted=driver.script("const sdr=Cc['@mozilla.org/security/sdr;1'].getService(Ci.nsISecretDecoderRing);return {username:sdr.encryptString('legacy-user'),password:sdr.encryptString('legacy-password')};")
            launcher=browser.parent.parent/'Minefox.exe'
            legacy=run_directory/'legacy-waterfox-fixture'
            imported=run_directory/'legacy-imported-profile'
            def invoke(source,target):
                result=subprocess.run([str(launcher),'--import-waterfox','--source-profile',str(source),'--profile-dir',str(target),'--import-only'],capture_output=True,timeout=90)
                require(result.returncode==0,f'Legacy profile preparation failed: {result.stderr.decode(errors="replace")}')
            invoke(run_directory/'imported-profile',legacy)
            require(legacy.is_relative_to(run_directory),'Legacy fixture escaped the QA directory')
            for name in ('logins.db','logins.db-wal','logins.db-shm'):
                (legacy/name).unlink(missing_ok=True)
            now=int(time.time()*1000)
            fixture={'nextId':2,'version':3,'logins':[{'id':1,'hostname':'https://legacy-minefox-test.invalid','httpRealm':None,'formSubmitURL':'https://legacy-minefox-test.invalid','usernameField':'username','passwordField':'password','encryptedUsername':encrypted['username'],'encryptedPassword':encrypted['password'],'guid':'{05900872-e9e6-412a-bfb4-02eb9c4a1991}','encType':1,'timeCreated':now,'timeLastUsed':now,'timePasswordChanged':now,'timesUsed':1}]}
            (legacy/'logins.json').write_text(json.dumps(fixture),encoding='utf-8')
            with (legacy/'prefs.js').open('a',encoding='utf-8') as preferences:
                preferences.write('\nuser_pref("signon.storage.rust.enabled", true);\nuser_pref("signon.storage.rust.active", false);\n')
            invoke(legacy,imported)
            driver.stop_session()
            driver.start(browser,imported)
            with driver.chrome():
                login=driver.script("const done=arguments[arguments.length-1];Services.logins.getAllLogins().then(items=>done(items.some(item=>item.hostname==='https://legacy-minefox-test.invalid'&&item.username==='legacy-user'&&item.password==='legacy-password')),e=>done({error:String(e)}));",asynchronous=True)
            require(login is True,'Legacy JSON/NSS login could not be migrated and decrypted')
            return {'legacy_json_migrated':True,'synthetic_login_decrypted':True,'profile':str(imported)}

        check('legacy_waterfox_encrypted_login_migration',check_legacy_login)

        def check_cookie_cleanup():
            driver.navigate(fixture_url)
            driver.command('POST','/cookie',{'cookie':{'name':'minefox_cleanup_probe','value':'synthetic','path':'/','expiry':int(time.time())+86400}})
            driver.open_minefox_settings()
            driver.click('[id="setting-privacy.sanitize.sanitizeOnShutdown"]')
            with driver.chrome():
                require(driver.script("return Services.prefs.getBoolPref('privacy.sanitize.sanitizeOnShutdown');"),'Cleanup was not enabled')
            driver.stop_session()
            driver.start(browser,run_directory/'legacy-imported-profile')
            driver.navigate(fixture_url)
            cookies=driver.command('GET','/cookie')
            require(not any(c['name']=='minefox_cleanup_probe' for c in cookies),'Cookie survived a clean shutdown with cleanup enabled')
            return {'cookie_removed_after_restart':True}

        check('cookie_cleanup_on_close',check_cookie_cleanup)
        def check_browser_import():
            with driver.chrome():
                require(driver.script("return !!window.Minefox.openBrowserImport;"),'Browser import entry missing')
                driver.script("const done=arguments[arguments.length-1];Promise.resolve(window.Minefox.openBrowserImport()).then(()=>done(true),e=>done({error:String(e)}));",asynchronous=True)
            handles=driver.command('GET','/window/handles')
            for handle in handles:
                driver.command('POST','/window',{'handle':handle})
                if driver.current_url().startswith('about:preferences'):break
            ready=wait_for('native browser import dialog',lambda:driver.script("return !!document.querySelector('migration-wizard');"))
            require(ready,'Native migration assistant was not created')
            driver.screenshot(screenshots/'17-browser-import.png')
            return {'native_wizard_created':True,'personal_data_imported':False}
        check('native_browser_import_assistant',check_browser_import)
        def check_no_autostart():
            with driver.chrome():
                values=driver.script("const done=arguments[arguments.length-1];const {LaunchOnLogin}=ChromeUtils.importESModule('resource://gre/modules/LaunchOnLogin.sys.mjs');LaunchOnLogin.enable().then(result=>done({allowed:Services.policies.isAllowed('launchOnLogin'),enabled:Services.prefs.getBoolPref('browser.startup.windowsLaunchOnLogin.enabled'),enableResult:result}));",asynchronous=True)
            require(values=={'allowed':False,'enabled':False,'enableResult':False},f'Autostart can still be enabled: {values}')
            return values
        check('automatic_login_launch_disabled',check_no_autostart)
        def check_updater():
            with driver.chrome():
                values=driver.script("const done=arguments[arguments.length-1];const u=window.Minefox.updater;if(!u){done({ready:false});return;}u.verifyEnvelope({payload:btoa('{}'),signature:btoa('invalid')}).then(()=>done({rejected:false}),()=>done({ready:true,rejected:true,enabled:Services.prefs.getBoolPref('minefox.updates.enabled'),check:typeof window.Minefox.checkMinefoxUpdates}));",asynchronous=True)
            require(values=={'ready':True,'rejected':True,'enabled':True,'check':'function'},f'Updater not initialized safely: {values}')
            fixture_path=os.environ.get('MINEFOX_QA_UPDATE_FIXTURE')
            installer_path=os.environ.get('MINEFOX_QA_UPDATE_INSTALLER')
            if fixture_path and installer_path:
                envelope=json.loads(Path(fixture_path).read_text(encoding='utf-8'))
                with driver.chrome():
                    positive=driver.script("const e=arguments[0],p=arguments[1],done=arguments[arguments.length-1],u=window.Minefox.updater;u.verifyEnvelope(e).then(async data=>{await u.verifyDownload(p,data);let rejected=false;try{await u.verifyDownload(p,{...data,sha256:'0'.repeat(64)});}catch{rejected=true;}done({signature:true,download:true,alteredHashRejected:rejected});}).catch(error=>done({error:String(error)}));",envelope,str(Path(installer_path).resolve()),asynchronous=True)
                require(positive=={'signature':True,'download':True,'alteredHashRejected':True},f'Signed installer validation failed: {positive}')
                values['local_signed_installer']=positive
            return values
        check('signed_updater_initialized',check_updater)




        report["status"] = "passed"
        exit_code = 0
    except Exception as error:
        report["status"] = "failed"
        report["error"] = str(error)
        report["traceback"] = traceback.format_exc()
        if driver and driver.session:
            try:
                driver.screenshot(screenshots / "failure.png")
            except Exception as screenshot_error:
                report["failure_screenshot_error"] = str(screenshot_error)
    finally:
        cleanup_errors = []
        if driver and driver.session:
            try:
                driver.stop_session()
            except Exception as error:
                cleanup_errors.append(f"WebDriver session shutdown: {error}")
        if process:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
            report["geckodriver_exit_code"] = process.returncode
        if log:
            log.close()
        if server:
            server.shutdown()
            server.server_close()
        if server_thread:
            server_thread.join(timeout=3)
        if cleanup_errors:
            report["cleanup_errors"] = cleanup_errors
            report["status"] = "failed"
            exit_code = 1
        report["finished_utc"] = dt.datetime.now(dt.timezone.utc).isoformat()
        report["screenshots"] = [str(path) for path in sorted(screenshots.glob("*.png"))]
        save_report()
    print(json.dumps({"status": report["status"], "report": str(report_path),
                      "checks_passed": sum(item["status"] == "passed" for item in report["checks"]),
                      "error": report.get("error")}, ensure_ascii=False))
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
