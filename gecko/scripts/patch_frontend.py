#!/usr/bin/env python3
"""Build the private Minefox frontend overlay without changing native files.

Mozilla's optimized omni.ja puts its central directory before local file records.
It is a valid Mozilla jar layout, but not accepted by Python's zipfile reader.
We relocate that directory before opening it with zipfile; unchanged archives
remain byte-for-byte unchanged. No signature, sandbox or AutoConfig preference
is changed here. Run only on a fresh package/QA copy, never an installed browser.
"""
from __future__ import annotations

import argparse
import configparser
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import struct
import tempfile
import zipfile

PATCHER_VERSION = 9
MANIFEST_RELATIVE = Path("minefox/frontend-manifest.json")
ARCHIVES = ("omni.ja", "browser/omni.ja")
EOCD = struct.Struct("<4s4H2LH")
CENTRAL = struct.Struct("<4s6H3L5H2L")
MARKER = "// Minefox frontend overlay v1"
DARK_THEME = "chrome/browser/content/builtin-themes/dark/manifest.json"
BRAND_PATH = "chrome/browser/content/branding/"
BRAND_ASSETS = {"icon16.png", "icon32.png", "icon48.png", "icon64.png", "icon128.png", "about-logo.png", "about-logo@2x.png", "about-logo-private.png", "about-logo-private@2x.png", "about.png", "about-logo.svg", "about-wordmark.svg", "firefox-wordmark.svg"}
STARTUP_LOGOS = {
    "chrome/browser/content/activity-stream/data/content/assets/splash-logo.svg",
    "chrome/browser/builtin-addons/newtab/data/data/content/assets/firefox.svg",
    "chrome/browser/content/browser/logos/firefox.svg",
    "chrome/browser/skin/classic/browser/sidebar/firefox.svg",
    "chrome/browser/skin/classic/browser/window-firefox.svg",
}
BROWSER_CSS = "chrome/browser/skin/classic/browser/browser.css"
BROWSER_DOCUMENT = "chrome/browser/content/browser/browser.xhtml"
BROWSER_INIT = "chrome/browser/content/browser/browser-init.js"
PREFERENCES_INIT = "chrome/browser/content/browser/preferences/preferences.js"
PREFERENCES_CSS = "chrome/browser/skin/classic/browser/preferences/preferences.css"
SYNC_UI = "chrome/browser/content/browser/browser-sync.js"
SYNC_STRINGS = "localization/en-US/browser/sync.ftl"
DEFAULT_BROWSER = "chrome/browser/content/browser/preferences/config/default-browser.mjs"
CUSTOM_ICON = "moz-src/browser/components/shell/CustomIconManager.sys.mjs"
APPEARANCE_CONFIG = "chrome/browser/content/browser/preferences/config/appearance.mjs"
SHELL_SERVICE = "moz-src/browser/components/shell/ShellService.sys.mjs"
STARTUP_OS = "moz-src/browser/components/shell/StartupOSIntegration.sys.mjs"
FRONTEND = Path(__file__).resolve().parents[1] / "frontend"
BRANDING = FRONTEND.parent / "branding"
MIDNIGHT_COLORS = {
    "frame": "#18191d", "frame_inactive": "#18191d",
    "toolbar": "#1e2026", "toolbar_text": "#e9edf5",
    "toolbar_field": "#111318", "toolbar_field_text": "#e9edf5",
    "toolbar_field_border": "#30343e", "toolbar_field_focus": "#14171d",
    "toolbar_field_text_focus": "#edf2fb", "toolbar_field_border_focus": "#93b4e7",
    "tab_selected": "#2d3f57", "tab_text": "#edf2fb",
    "tab_background_text": "#abb3c2", "tab_line": "#93b4e7",
    "icons": "#c2cbdc", "icons_attention": "#93b4e7",
    "popup": "#20232b", "popup_text": "#e9edf5", "popup_border": "#30343e",
    "sidebar": "#1b1d23", "sidebar_text": "#e0e6f0",
    "ntp_background": "#18191d", "ntp_text": "#e9edf5",
    "button_background_hover": "#303b4e", "button_background_active": "#38577f",
}

HOME_HELPER = '''// Minefox frontend overlay v1
// Resolve at runtime so moving the extracted package does not break its home page.
// This is an ordinary file URI, not a privileged about: or chrome: document.
function minefoxHomeURL() {
  const file = Services.dirsvc.get("GreD", Ci.nsIFile);
  file.append("minefox");
  file.append("home");
  file.append("index.html");
  return Services.io.newFileURI(file).spec;
}

'''
NEW_TAB_OLD = '''  get newTabURL() {
    return this._newTabURL;
  },'''
NEW_TAB_NEW = '''  get newTabURL() {
    // Extension-provided URLs pass through unchanged, including after restart.
    return this._newTabURL === ABOUT_URL
      ? minefoxHomeURL()
      : this._newTabURL;
  },'''
HOME_OLD = '''  return homePage;
}'''
HOME_NEW = '''  // Keep the distribution default portable without rewriting a user's choice.
  if (
    homePage === "about:newtab" &&
    (useDefault || !Services.prefs.prefHasUserValue(kPrefName))
  ) {
    homePage = minefoxHomeURL();
  }
  return homePage;
}'''


class PatchError(RuntimeError):
    """The input does not match the reviewed frontend layout."""


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def safe_name(name: str) -> None:
    path = PurePosixPath(name)
    if not name or "\\" in name or path.is_absolute() or ".." in path.parts or ":" in name:
        raise PatchError(f"Unsafe archive/asset path: {name!r}")


def standard_zip(data: bytes) -> tuple[bytes, str]:
    """Deoptimize only the reviewed central-directory-first Mozilla jar format."""
    end = data.rfind(b"PK\x05\x06", max(0, len(data) - 65557))
    if end < 0 or end + EOCD.size > len(data):
        raise PatchError("Missing ZIP end-of-central-directory record")
    signature, disk, cd_disk, count_disk, count, size, offset, comment_size = EOCD.unpack_from(data, end)
    if disk or cd_disk or count_disk != count or count == 65535 or offset == 0xFFFFFFFF:
        raise PatchError("Multi-disk and ZIP64 omni.ja layouts are not supported")
    if end + EOCD.size + comment_size != len(data):
        raise PatchError("Unexpected data after ZIP end record")
    if offset + size > end or data[offset:offset + 4] != b"PK\x01\x02":
        raise PatchError("Invalid central directory bounds")
    if offset != 4:
        # Standard ZIPs from our previous run already have the directory at end.
        if offset + size != end:
            raise PatchError("Unknown non-standard ZIP layout")
        return data, "standard-zip"

    directory = bytearray(data[offset:offset + size])
    first_end = offset + size
    if data[first_end:first_end + EOCD.size] != data[end:end + EOCD.size]:
        raise PatchError("Unrecognized Mozilla optimized ZIP directory trailer")
    local_start = first_end + EOCD.size
    if data[local_start:local_start + 4] != b"PK\x03\x04":
        raise PatchError("Missing optimized ZIP local records")
    readahead = struct.unpack_from("<L", data, 0)[0]
    if not local_start <= readahead <= end:
        raise PatchError("Invalid optimized ZIP readahead extent")
    position = 0
    for _ in range(count):
        if position + CENTRAL.size > len(directory):
            raise PatchError("Truncated ZIP central-directory entry")
        record = CENTRAL.unpack_from(directory, position)
        if record[0] != b"PK\x01\x02" or record[13] != 0:
            raise PatchError("Invalid central-directory signature or disk number")
        local_offset = record[-1]
        if not local_start <= local_offset < end or data[local_offset:local_offset + 4] != b"PK\x03\x04":
            raise PatchError("Invalid optimized ZIP local-record offset")
        struct.pack_into("<L", directory, position + 42, local_offset - local_start)
        position += CENTRAL.size + sum(record[10:13])
    if position != len(directory):
        raise PatchError("Unexpected central-directory trailing data")
    local_records = data[local_start:end]
    trailer = EOCD.pack(signature, 0, 0, count, count, size, len(local_records), comment_size)
    return local_records + directory + trailer + data[end + EOCD.size:], "mozilla-optimized-zip"


def replace_once(text: str, old: str, new: str, label: str) -> str:
    if text.count(old) != 1:
        raise PatchError(f"Unknown {label} layout: expected exactly one reviewed pattern")
    return text.replace(old, new, 1)


def optimized_zip(data: bytes, hot_names: set[str]) -> bytes:
    """Restore Mozilla's central-directory-first jar and startup read-ahead.

    Preserve the set of early-loaded entries, accounting for changed sizes.
    Gecko can then read their directory and compressed data in one prefix.
    """
    end = data.rfind(b"PK\x05\x06")
    signature,disk,cd_disk,count_disk,count,size,offset,comment_size = EOCD.unpack_from(data,end)
    if disk or cd_disk or count_disk!=count or comment_size or offset+size!=end:
        raise PatchError("Cannot optimize an unreviewed ZIP layout")
    directory=bytearray(data[offset:end])
    local_start=4+size+EOCD.size
    position=0
    for _ in range(count):
        record=CENTRAL.unpack_from(directory,position)
        if record[0]!=b"PK\x01\x02":raise PatchError("Invalid central directory")
        struct.pack_into('<L',directory,position+42,record[-1]+local_start)
        position+=CENTRAL.size+sum(record[10:13])
    if position!=size:raise PatchError("Unexpected central-directory size")
    hot_end=0
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        for info in archive.infolist():
            if info.filename in hot_names:
                name_length,extra_length=struct.unpack_from('<HH',data,info.header_offset+26)
                hot_end=max(hot_end,info.header_offset+30+name_length+extra_length+info.compress_size)
    trailer=EOCD.pack(signature,0,0,count,count,size,4,0)
    return struct.pack('<L',local_start+hot_end)+directory+trailer+data[:offset]+trailer


def patch_module(text: str, name: str) -> str:
    if MARKER in text:
        expected = NEW_TAB_NEW if name.endswith("AboutNewTab.sys.mjs") else HOME_NEW
        if text.count(MARKER) != 1 or text.count(HOME_HELPER) != 1 or text.count(expected) != 1:
            raise PatchError(f"Modified Minefox overlay in {name}")
        return text
    if "minefoxHomeURL" in text:
        raise PatchError(f"Unexpected existing Minefox symbols in {name}")
    text = replace_once(text, "const lazy = {};", HOME_HELPER + "const lazy = {};", name + " helper anchor")
    if name.endswith("AboutNewTab.sys.mjs"):
        return replace_once(text, NEW_TAB_OLD, NEW_TAB_NEW, name)
    return replace_once(text, HOME_OLD, HOME_NEW, name)


def patch_branding(text: str, name: str) -> str:
    if name.endswith(".ftl"):
        keys = ("-brand-shorter-name", "-brand-short-name", "-brand-shortcut-name", "-brand-full-name", "-brand-product-name", "-vendor-short-name")
        for key in keys:
            pattern = re.compile(r"(?m)^" + re.escape(key) + r"[ \t]*=[ \t]*([^\r\n]*)$")
            values = pattern.findall(text)
            expected = {"Mozilla", "Minefox"} if key == "-vendor-short-name" else {"Firefox", "Mozilla Firefox", "Minefox"}
            if len(values) != 1 or values[0] not in expected:
                raise PatchError(f"Unknown branding value {key!r} in {name}")
            text = pattern.sub(key + " = Minefox", text)
        return text
    if name.endswith(".properties"):
        for key in ("brandShorterName", "brandShortName", "brandFullName"):
            pattern = re.compile(r"(?m)^" + key + r"[ \t]*=[ \t]*([^\r\n]*)$")
            values = pattern.findall(text)
            if len(values) != 1 or values[0] not in {"Firefox", "Mozilla Firefox", "Minefox"}:
                raise PatchError(f"Unknown branding value {key!r} in {name}")
            text = pattern.sub(key + " = Minefox", text)
        return text
    # Legacy DTD resources are optional in current builds, but handled strictly.
    found = False
    for key in ("brandShorterName", "brandShortName", "brandFullName", "vendorShortName"):
        pattern = re.compile(r'<!ENTITY[ \t]+' + key + r'[ \t]+"([^"]*)"[ \t]*>')
        values = pattern.findall(text)
        if not values:
            continue
        expected = {"Mozilla", "Minefox"} if key == "vendorShortName" else {"Firefox", "Mozilla Firefox", "Minefox"}
        if len(values) != 1 or values[0] not in expected:
            raise PatchError(f"Unknown DTD branding value {key!r} in {name}")
        text = pattern.sub(f'<!ENTITY {key} "Minefox">', text)
        found = True
    if not found:
        raise PatchError(f"No recognized branding entities in {name}")
    return text


def patch_sync_ui(text):
    marker = '// Minefox product surfaces v1'
    if marker in text:
        return text
    start = text.index('  updateCTAPanel(anchor) {')
    end = text.index('\n  /**\n   * Updates the title and description of a privacy tools CTA button', start)
    text = text[:start] + '  updateCTAPanel() {\n    // Minefox product surfaces v1: sync is not an advertising surface.\n    PanelMultiView.getViewNode(document, "PanelUI-fxa-cta-menu").hidden = true;\n  },\n' + text[end:]
    text = replace_once(text, 'mobileBtn.hidden = false;', 'mobileBtn.hidden = true;', 'mobile menu, signed out')
    text = replace_once(text, 'mobileBtn.hidden = syncOn;', 'mobileBtn.hidden = true;', 'mobile menu, signed in')
    start = text.index('  openGetFirefoxMobile() {')
    end = text.index('  openSyncedTabsPanel() {', start)
    return text[:start] + '  openGetFirefoxMobile() { /* No Minefox mobile product is offered. */ },\n\n' + text[end:]


def patch_product_strings(text, name):
    if name == SYNC_STRINGS:
        for old, new in [
            ('fxa-menu-sign-in-promo-heading = Sign in to sync', 'fxa-menu-sign-in-promo-heading = Mozilla account'),
            ('fxa-menu-sign-in-promo-message = Get your data everywhere', 'fxa-menu-sign-in-promo-message = Sync using Mozilla services'),
            ('fxa-menu-signed-out-title = Sign in to sync', 'fxa-menu-signed-out-title = Mozilla account'),
        ]:
            if new not in text: text = replace_once(text, old, new, name)
    # Upstream mobile clients are Firefox, not a nonexistent Minefox product.
    # Preserve the desktop product and technical Android debugging references.
    if name.startswith('localization/en-US/browser/'):
        lines = text.splitlines(keepends=True)
        for index, line in enumerate(lines):
            if any(word in line for word in ('mobile', 'Android', 'iOS')):
                lines[index] = re.sub(r'\{ -brand-(?:product|short|shorter)-name \}', 'Firefox', line)
        text = ''.join(lines)
    return text


def is_branding(name: str) -> bool:
    return any(name.endswith("/branding/" + leaf) for leaf in ("brand.ftl", "brand.properties", "brand.dtd"))


def patch_windows_integration(text: str, name: str) -> str:
    """Never let compiled Firefox helpers rewrite its registrations or shortcuts."""
    marker = "// Minefox Windows integration: separate registrations, fixed application icon."
    if marker in text:
        return text
    if name == CUSTOM_ICON:
        text = replace_once(text, '''  get supported() {
    return (
      AppConstants.platform === "win" &&
      !Services.sysinfo.getProperty("hasWinPackageId")
    );
  },''', '''  get supported() { return false; },''', name)
        text = replace_once(text, '  async apply(id) {', '  async apply(id) {\n    throw new Error("Custom browser icons are not available in Minefox.");', name)
        # Revert also writes .lnk files, so do not call it on migration/startup.
        text = replace_once(text, '  async revert() {', '  async revert() {\n    return;', name)
    elif name == APPEARANCE_CONFIG:
        text = replace_once(text, '''function isBrowserIconAvailable() {
  return (
    isWindows &&
    Services.prefs.getBoolPref("browser.shell.customIcon.enabled", false) &&
    !Services.sysinfo.getProperty("hasWinPackageId")
  );
}''', 'function isBrowserIconAvailable() { return false; }', name)
    elif name == SHELL_SERVICE:
        helper = '''
// Read protected Windows choices, never write them or Firefox's ProgIDs.
function minefoxIsDefaultBrowser() {
  for (const protocol of ["http", "https"]) {
    const key = Cc["@mozilla.org/windows-registry-key;1"].createInstance(Ci.nsIWindowsRegKey);
    try {
      key.open(key.ROOT_KEY_CURRENT_USER, `Software\\\\Microsoft\\\\Windows\\\\Shell\\\\Associations\\\\UrlAssociations\\\\${protocol}\\\\UserChoice`, key.ACCESS_READ);
      if (key.readStringValue("ProgId") !== "MinefoxURL") return false;
    } catch { return false; }
    finally { try { key.close(); } catch {} }
  }
  return true;
}
function minefoxOpenDefaultApps() {
  const uri = Services.io.newURI("ms-settings:defaultapps?registeredAppUser=Minefox");
  Cc["@mozilla.org/uriloader/external-protocol-service;1"].getService(Ci.nsIExternalProtocolService).loadURI(uri);
}
'''
        text = replace_once(text, 'const lazy = {};', 'const lazy = {};\n' + helper, name)
        for method in ('isDefaultBrowser', 'isDefaultBrowserAsync'):
            old = f'      return this.shellService.{method}(forAllTypes);'
            value = 'Promise.resolve(minefoxIsDefaultBrowser())' if method.endswith('Async') else 'minefoxIsDefaultBrowser()'
            text = replace_once(text, old, f'      if (AppConstants.platform === "win") return {value};\n{old}', name)
        for signature in ('  async setDefaultBrowser(forAllUsers) {', '  async setAsDefaultUserChoice() {', '  async setAsDefaultPDFHandlerUserChoice() {'):
            text = replace_once(text, signature, signature + '\n    if (AppConstants.platform === "win") { minefoxOpenDefaultApps(); return; }', name)
        text = replace_once(text, '  async doesAppNeedPin(privateBrowsing = false) {', '  async doesAppNeedPin(privateBrowsing = false) {\n    if (AppConstants.platform === "win") return false;', name)
        signature = '''  async setAsDefaultProtocolHandler(
    protocol,
    url = DEFAULT_PROTOCOL_URLS[protocol],
    openInFirefox = false
  ) {'''
        text = replace_once(text, signature, signature + '\n    if (AppConstants.platform === "win") { minefoxOpenDefaultApps(); return true; }', name)
    elif name == STARTUP_OS:
        # The Minefox installer owns OS registration. Native Firefox startup
        # helpers also create private-mode shortcuts and Firefox bridges.
        text = replace_once(text, '  async onStartupIdle() {', '  async onStartupIdle() {\n    if (AppConstants.platform === "win") return;', name)
    else:
        raise PatchError(f"Unexpected Windows integration module: {name}")
    return marker + '\n' + text


def plan_archive(path: Path, relative: str, previous: dict | None) -> tuple[dict, bytes | None]:
    original = path.read_bytes()
    current_hash = sha256(original)
    normalized, source_format = standard_zip(original)
    hot_names=set()
    if source_format == "mozilla-optimized-zip":
        old_end=original.rfind(b"PK\x05\x06")
        old_size=EOCD.unpack_from(original,old_end)[5]
        hot_extent=struct.unpack_from('<L',original)[0]-(4+old_size+EOCD.size)
        with zipfile.ZipFile(io.BytesIO(normalized)) as original_archive:
            hot_names={info.filename for info in original_archive.infolist() if info.header_offset < hot_extent}
    changes: dict[str, bytes] = {}
    entry_reports = []
    with zipfile.ZipFile(io.BytesIO(normalized)) as archive:
        infos = archive.infolist()
        names = [entry.filename for entry in infos]
        if len(names) != len(set(names)):
            raise PatchError(f"Duplicate entries in {relative}")
        for name in names:
            safe_name(name)
        bad = archive.testzip()
        if bad is not None:
            raise PatchError(f"CRC failure in {relative}: {bad}")
        for name in names:
            asset = name.removeprefix(BRAND_PATH) if name.startswith(BRAND_PATH) else None
            if asset in BRAND_ASSETS or name in STARTUP_LOGOS:
                data = archive.read(name)
                new_data = (BRANDING / ("about-logo.svg" if name in STARTUP_LOGOS else asset)).read_bytes()
                if data != new_data:
                    changes[name] = new_data
                    entry_reports.append({"path": name, "original_sha256": sha256(data), "sha256": sha256(new_data)})
                continue
            if not (is_branding(name) or name in {"modules/AboutNewTab.sys.mjs", "modules/HomePage.sys.mjs", DARK_THEME, BROWSER_CSS, BROWSER_DOCUMENT, BROWSER_INIT, PREFERENCES_INIT, PREFERENCES_CSS, SYNC_UI, SYNC_STRINGS, DEFAULT_BROWSER, CUSTOM_ICON, APPEARANCE_CONFIG, SHELL_SERVICE, STARTUP_OS} or (name.startswith("localization/en-US/browser/") and name.endswith(".ftl"))):
                continue
            data = archive.read(name)
            text = data.decode("utf-8")
            if "\r" in text:
                raise PatchError(f"Unreviewed line endings in {relative}/{name}")
            if (MARKER in text or (is_branding(name) and "= Minefox" in text)) and not (previous and current_hash == previous.get("sha256")):
                raise PatchError("Patched/partially patched archive has no matching frontend manifest")
            if name in {CUSTOM_ICON, APPEARANCE_CONFIG, SHELL_SERVICE, STARTUP_OS}:
                new_text = patch_windows_integration(text, name)
            elif name == DEFAULT_BROWSER:
                new_text = text
                for emotion in ('happy', 'concerned'):
                    old = 'chrome://global/skin/illustrations/kit-' + emotion + '.svg'
                    if old in new_text:
                        new_text = replace_once(new_text, old, 'chrome://branding/content/icon128.png', name)
            elif name == SYNC_UI:
                new_text = patch_sync_ui(text)
            elif name.startswith('localization/en-US/browser/') and name.endswith('.ftl') and not is_branding(name):
                new_text = patch_product_strings(text, name)
            elif name == PREFERENCES_INIT:
                script = (FRONTEND / "preferences.js").read_text(encoding="utf-8")
                new_text = text if script in text else replace_once(text, 'function init_all() {', 'function init_all() {\n  initMinefoxPreferences();', name) + "\n" + script
            elif name == PREFERENCES_CSS:
                css = (FRONTEND / "preferences.css").read_text(encoding="utf-8")
                new_text = text if css in text else text + "\n" + css
            elif name == BROWSER_INIT:
                script = (FRONTEND / "minefox.js").read_text(encoding="utf-8") + "\n" + (FRONTEND / "privacy.js").read_text(encoding="utf-8") + "\n" + (FRONTEND / "updater.js").read_text(encoding="utf-8").replace("__MINEFOX_UPDATE_KEY__", (FRONTEND / "update-key.json").read_text(encoding="utf-8")) + "\n" + (FRONTEND / "appearance.js").read_text(encoding="utf-8") + "\n" + (FRONTEND / "home-state.js").read_text(encoding="utf-8")
                new_text = text if script in text else text + "\n" + script
            elif name == BROWSER_DOCUMENT:
                new_text = text if 'minefox="true"' in text else replace_once(text, '<html id="main-window"', '<html id="main-window" minefox="true"', name)
            elif name == BROWSER_CSS:
                css = (FRONTEND / "browser.css").read_text(encoding="utf-8")
                new_text = text if css in text else text + "\n" + css
            elif name == DARK_THEME:
                theme = json.loads(text)
                if theme.get("browser_specific_settings", {}).get("gecko", {}).get("id") != "firefox-compact-dark@mozilla.org":
                    raise PatchError("Unexpected built-in dark theme identity")
                theme["name"] = "Minefox"
                theme["description"] = "Minefox dark appearance."
                theme["theme"]["colors"] = MIDNIGHT_COLORS
                new_text = json.dumps(theme, ensure_ascii=False, indent=2) + "\n"
            else:
                new_text = patch_branding(text, name) if is_branding(name) else patch_module(text, name)
            new_data = new_text.encode("utf-8")
            if new_data != data:
                changes[name] = new_data
                entry_reports.append({"path": name, "original_sha256": sha256(data), "sha256": sha256(new_data)})
        if relative == "browser/omni.ja":
            required = {"modules/AboutNewTab.sys.mjs", "modules/HomePage.sys.mjs", "localization/en-US/branding/brand.ftl", DARK_THEME, BROWSER_INIT, PREFERENCES_INIT, PREFERENCES_CSS, SYNC_UI, DEFAULT_BROWSER}
            if not required.issubset(names):
                raise PatchError("Expected Firefox 162.0.1 frontend entries are missing")
        if not changes:
            if previous and current_hash == previous.get("sha256"):
                return previous, None
            if any(MARKER.encode() in archive.read(name) for name in ("modules/AboutNewTab.sys.mjs", "modules/HomePage.sys.mjs") if name in names):
                raise PatchError("Already patched archive has no matching frontend manifest")
            return {"path": relative, "original_sha256": current_hash, "sha256": current_hash, "source_format": source_format, "changed_entries": []}, None
        if previous and current_hash == previous.get("sha256"):
            raise PatchError("Previously recorded frontend was unexpectedly patched again")
        output = io.BytesIO()
        with zipfile.ZipFile(output, "w") as rewritten:
            for entry in infos:
                rewritten.writestr(entry, changes.get(entry.filename, archive.read(entry.filename)))
            rewritten.comment = archive.comment
    result = output.getvalue()
    with zipfile.ZipFile(io.BytesIO(result)) as check:
        if check.testzip() is not None:
            raise PatchError(f"Repacked archive failed CRC verification: {relative}")
    if source_format == "mozilla-optimized-zip": result=optimized_zip(result,hot_names)
    return {"path": relative, "original_sha256": current_hash, "sha256": sha256(result), "source_format": source_format, "optimized_for_startup": source_format == "mozilla-optimized-zip", "changed_entries": entry_reports}, result


def native_hashes(runtime: Path) -> dict[str, str]:
    return {path.relative_to(runtime).as_posix(): sha256(path.read_bytes()) for path in sorted(runtime.rglob("*")) if path.is_file() and path.suffix.lower() in {".exe", ".dll"}}


def atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(prefix=".minefox-", dir=path.parent, delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def patch_runtime(runtime: Path, home: Path) -> dict:
    runtime = runtime.resolve(strict=True)
    home = home.resolve(strict=True)
    if not runtime.is_dir() or not home.is_dir() or not (home / "index.html").is_file():
        raise PatchError("Expected a runtime directory and home directory containing index.html")
    config = configparser.ConfigParser(interpolation=None)
    config.read(runtime / "application.ini", encoding="utf-8")
    if config.get("App", "Version", fallback="") != "162.0.1":
        raise PatchError("Only the reviewed Firefox 162.0.1 frontend is supported")
    manifest_path = runtime / MANIFEST_RELATIVE
    previous = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
    if not isinstance(previous, dict) or (previous and (previous.get("schema_version") != 1 or previous.get("patcher_version") != PATCHER_VERSION)):
        raise PatchError("Unrecognized existing frontend manifest")
    old_archives = {item["path"]: item for item in previous.get("archives", [])}
    before_native = native_hashes(runtime)
    plans = []
    for relative in ARCHIVES:
        path = runtime / relative
        if path.is_symlink():
            raise PatchError(f"Archive must not be a symlink: {path}")
        report, result = plan_archive(path, relative, old_archives.get(relative))
        plans.append((path, report, result))
    if not any(item[1]["changed_entries"] for item in plans):
        raise PatchError("No expected Minefox frontend changes were found")
    assets = []
    for path in sorted(home.rglob("*")):
        if path.is_symlink():
            raise PatchError(f"Home assets must not contain symlinks: {path}")
        if path.is_file():
            relative = path.relative_to(home).as_posix()
            safe_name(relative)
            data = path.read_bytes()
            assets.append((relative, data))
    target_home = runtime / "minefox/home"
    if (runtime / "minefox").is_symlink() or target_home.is_symlink() or any(path.is_symlink() for path in target_home.rglob("*")):
        raise PatchError("The runtime home directory must not be a symlink")
    current_files = {path.relative_to(target_home).as_posix() for path in target_home.rglob("*") if path.is_file()} if target_home.exists() else set()
    desired_files = {name for name, _ in assets}
    if current_files - desired_files:
        raise PatchError("Unexpected files in runtime/minefox/home; use a fresh package copy")
    # All source patterns and archive CRCs have been checked before any writes.
    for name, data in assets:
        target = target_home / name
        if not target.exists() or target.read_bytes() != data:
            atomic_write(target, data)
    changed_paths = []
    originals = {}
    try:
        for path, report, result in plans:
            if result is not None:
                originals[path] = path.read_bytes()
                atomic_write(path, result)
                changed_paths.append(path)
        after_native = native_hashes(runtime)
        if before_native != after_native:
            raise PatchError("Native executable/library bytes changed unexpectedly")
        report = {
            "schema_version": 1,
            "patcher_version": PATCHER_VERSION,
            "browser_name": "Minefox",
            "runtime_version": config.get("App", "Version"),
            "source_revision": config.get("App", "SourceStamp", fallback=""),
            "archives": [item[1] for item in plans],
            "home_assets": [{"path": name, "sha256": sha256(data)} for name, data in assets],
            "native_files": before_native,
            "native_files_unchanged": True,
            "note": "Private frontend prototype; native Mozilla binaries and their PE metadata are unchanged. Explicit about:home/about:newtab protocol pages retain Firefox implementation; normal default homepage and Ctrl+T use an ordinary local file URI.",
        }
        payload = (json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
        if not manifest_path.exists() or manifest_path.read_bytes() != payload:
            atomic_write(manifest_path, payload)
        return report
    except BaseException:
        for path in reversed(changed_paths):
            atomic_write(path, originals[path])
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runtime_dir", type=Path)
    parser.add_argument("home_dir", type=Path)
    args = parser.parse_args()
    try:
        report = patch_runtime(args.runtime_dir, args.home_dir)
    except (PatchError, OSError, ValueError, zipfile.BadZipFile, UnicodeError) as error:
        parser.exit(1, f"Minefox frontend patch failed: {error}\n")
    print(json.dumps({"manifest": str(args.runtime_dir.resolve() / MANIFEST_RELATIVE), "runtime_version": report["runtime_version"], "changed_entries": sum(len(item["changed_entries"]) for item in report["archives"]), "native_files_unchanged": True}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
