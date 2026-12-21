"""Build the private Minefox Gecko preview from a checksum-pinned Mozilla runtime.

No installed browser or user profile is modified. Upstream executable files are
copied intact; frontend resource modifications are recorded separately.
"""
from __future__ import annotations

import argparse
import configparser
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import tomllib
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path
from brand_windows import brand

ROOT = Path(__file__).resolve().parents[2]

WORKSPACE_VERSION = tomllib.loads((ROOT / "Cargo.toml").read_text(encoding="utf-8"))["workspace"]["package"]["version"]


def prune_backups(output: Path, keep: int = 1, active: set[Path] | None = None) -> list[str]:
    """Retain one rollback package; never follow links or remove profile data."""
    import os
    import re
    import stat

    def is_link(path: Path) -> bool:
        return path.is_symlink() or bool(getattr(path.lstat(), 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)
    if active is None:
        active = set()
        if os.name == 'nt':
            import ctypes
            from ctypes import wintypes
            kernel = ctypes.WinDLL('kernel32', use_last_error=True)
            psapi = ctypes.WinDLL('psapi', use_last_error=True)
            kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
            kernel.OpenProcess.restype = wintypes.HANDLE
            kernel.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
            kernel.CloseHandle.argtypes = [wintypes.HANDLE]
            pids = (wintypes.DWORD * 8192)(); used = wintypes.DWORD()
            if not psapi.EnumProcesses(pids, ctypes.sizeof(pids), ctypes.byref(used)):
                return []
            if used.value >= ctypes.sizeof(pids):
                return []
            for pid in pids[:used.value // ctypes.sizeof(wintypes.DWORD)]:
                handle = kernel.OpenProcess(0x1000, False, pid)
                if not handle: continue
                try:
                    buffer = ctypes.create_unicode_buffer(32768); size = wintypes.DWORD(len(buffer))
                    if kernel.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
                        active.add(Path(buffer.value).resolve())
                finally: kernel.CloseHandle(handle)
    base = output.resolve(strict=True)
    candidates = []
    for path in base.iterdir():
        if not re.fullmatch(r'Minefox\.backup-\d{8}-\d{6}-[0-9a-f]{6}', path.name) or is_link(path): continue
        if path.resolve().parent != base: continue
        try:
            if json.loads((path / 'minefox-package.json').read_text(encoding='utf-8')).get('application') != 'Minefox': continue
        except (OSError, ValueError): continue
        candidates.append(path)
    removed = []
    for path in sorted(candidates, reverse=True)[max(1, keep):]:
        if any(exe.is_relative_to(path) for exe in active): continue
        # A package should never contain a real browser profile. Fail closed.
        try:
            files = list(path.rglob('*'))
            if any(is_link(p) or p.name in {'prefs.js','cookies.sqlite','places.sqlite','key4.db','logins.json'} for p in files): continue
            shutil.rmtree(path)
            removed.append(path.name)
        except OSError:
            # A locked backup stays available; a build must not force-close apps.
            continue
    return removed


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for data in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(data)
    return digest.hexdigest()


def dependency_notices(destination: Path) -> None:
    metadata = json.loads(subprocess.run(
        ["cargo", "metadata", "--locked", "--format-version", "1", "--filter-platform", "x86_64-pc-windows-msvc"],
        cwd=ROOT, check=True, capture_output=True).stdout)
    packages = {item['id']: item for item in metadata['packages']}
    nodes = {item['id']: item for item in metadata['resolve']['nodes']}
    root = next(item['id'] for item in metadata['packages'] if item['name'] == 'minefox')
    seen = set()

    def visit(identifier):
        if identifier in seen: return
        seen.add(identifier)
        for dependency in nodes[identifier]['deps']:
            if any(kind['kind'] is None for kind in dependency['dep_kinds']): visit(dependency['pkg'])

    visit(root)
    text = ['Minefox Rust launcher dependency licenses\n',
            'SQLite (bundled by libsqlite3-sys) is in the public domain: https://sqlite.org/copyright.html\n']
    for identifier in sorted(seen):
        if identifier == root: continue
        package = packages[identifier]
        base = Path(package['manifest_path']).parent
        licenses = sorted(path for path in base.iterdir() if path.is_file() and path.name.lower().startswith(('license', 'copying', 'unlicense', 'copyright')))
        if not licenses: raise RuntimeError(f"Dependency license file missing: {package['name']}")
        text.append(f"\n{'=' * 72}\n{package['name']} {package['version']} ({package['license']})\n")
        for license_file in licenses:
            text.append(f"\n--- {license_file.name} ---\n{license_file.read_text(encoding='utf-8')}\n")
    (destination / 'THIRD-PARTY-RUST.txt').write_text(''.join(text), encoding='utf-8')


def prepare(output: Path, launcher: Path) -> Path:
    lock = json.loads((ROOT / "gecko/runtime.lock.json").read_text())
    cache = ROOT / ".tools/gecko"
    cache.mkdir(parents=True, exist_ok=True)
    installer = cache / f"firefox-{lock['version']}-{lock['locale']}.exe"
    if not installer.exists():
        download = installer.with_suffix(".download")
        with urllib.request.urlopen(lock["installer_url"], timeout=120) as response, download.open("wb") as stream:
            shutil.copyfileobj(response, stream)
        if sha256(download) != lock["installer_sha256"]:
            raise RuntimeError("Mozilla installer checksum mismatch; the download was not used")
        download.replace(installer)
    if sha256(installer) != lock["installer_sha256"]:
        raise RuntimeError("Cached Mozilla installer checksum mismatch")
    seven_zip = shutil.which("7z")
    if not seven_zip:
        raise RuntimeError("7-Zip is required to extract the Mozilla installer; it will not be executed")
    # Only the installer is hash-pinned. A previously unpacked directory can
    # contain modified DLLs or stale files, so never package a cached tree.
    with tempfile.TemporaryDirectory(prefix="verified-", dir=cache) as temp:
        subprocess.run([seven_zip, "x", str(installer), f"-o{temp}", "-y", "-bso0", "-bsp0"], check=True)
        core = Path(temp) / "core"
        # Preserve a first extraction for developers running the archive tests.
        fixture = cache / f"firefox-{lock['version']}-{lock['locale']}"
        if not fixture.exists():
            shutil.copytree(core, fixture / "core")
        return package_core(output, launcher, lock, core, cache)


def package_core(output: Path, launcher: Path, lock: dict, core: Path, cache: Path) -> Path:
    if not (core / "firefox.exe").is_file():
        raise RuntimeError("The Mozilla runtime was not extracted")
    if not launcher.is_file():
        raise RuntimeError(f"Build the Rust launcher first: {launcher}")
    output = output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    stage = output / f".minefox-build-{uuid.uuid4().hex}"
    stage.mkdir()
    runtime = stage / "runtime"
    shutil.copytree(core, runtime)
    patcher_path = ROOT / "gecko/scripts/patch_frontend.py"
    if not patcher_path.is_file():
        raise RuntimeError("The Gecko frontend patcher is missing")
    subprocess.run([sys.executable, str(patcher_path), str(runtime), str(ROOT / "gecko/frontend/home")], check=True)
    distribution = runtime / "distribution"
    distribution.mkdir(exist_ok=True)
    for source in (ROOT / "gecko/distribution").iterdir():
        if source.is_file(): shutil.copy2(source, distribution / source.name)
    addon_lock = json.loads((ROOT / 'gecko/ublock.lock.json').read_text())
    addon_cache = cache / 'ublock.xpi'
    if not addon_cache.exists():
        with urllib.request.urlopen(addon_lock['url'], timeout=60) as response:
            addon_cache.write_bytes(response.read())
    if sha256(addon_cache) != addon_lock['sha256']: raise RuntimeError('uBlock Origin checksum mismatch')
    addons = runtime / 'minefox/addons'
    addons.mkdir(parents=True, exist_ok=True)
    addon = addons / 'ublock-origin.xpi'
    shutil.copy2(addon_cache, addon)
    distribution_addons = distribution / 'extensions'
    distribution_addons.mkdir(exist_ok=True)
    shutil.copy2(addon_cache, distribution_addons / (addon_lock['id'] + '.xpi'))
    source_cache = cache / 'ublock-source.zip'
    if not source_cache.exists():
        with urllib.request.urlopen(addon_lock['source_url'], timeout=60) as response:
            source_cache.write_bytes(response.read())
    if sha256(source_cache) != addon_lock['source_sha256']: raise RuntimeError('uBlock source checksum mismatch')
    third_party_source = stage / 'third-party-source'
    third_party_source.mkdir()
    shutil.copy2(source_cache, third_party_source / ('uBlock-Origin-' + addon_lock['version'] + '-source.zip'))
    dark_lock = json.loads((ROOT / 'gecko/darkreader.lock.json').read_text())
    for key, filename in [('url', 'darkreader.xpi'), ('source_url', 'darkreader-source.zip')]:
        cached = cache / filename
        if not cached.exists():
            with urllib.request.urlopen(dark_lock[key], timeout=60) as response:
                cached.write_bytes(response.read())
        expected = dark_lock['sha256' if key == 'url' else 'source_sha256']
        if sha256(cached) != expected: raise RuntimeError('Dark Reader checksum mismatch')
    shutil.copy2(cache / 'darkreader.xpi', distribution_addons / (dark_lock['id'] + '.xpi'))
    shutil.copy2(cache / 'darkreader-source.zip', third_party_source / ('Dark-Reader-' + dark_lock['version'] + '-source.zip'))
    policy_path = distribution / 'policies.json'
    policies = json.loads(policy_path.read_text())
    policies['policies'].pop('ExtensionSettings', None)
    policy_path.write_text(json.dumps(policies, indent=2))
    ini = (runtime / "application.ini").read_text(encoding="utf-8")
    config = configparser.ConfigParser(interpolation=None)
    config.optionxform = str
    config.read_string(ini)
    if config["App"]["Version"] != lock["version"] or config["App"]["SourceStamp"] != lock["source_revision"]:
        raise RuntimeError("The runtime version does not match the pinned source")
    config["App"]["Name"] = "Minefox"
    config["App"]["Vendor"] = "Minefox"
    config["App"]["RemotingName"] = "minefox"
    config["XRE"]["EnableProfileMigrator"] = "0"
    # Keep Firefox's target-application ID for signed WebExtension compatibility.
    with (runtime / "browser/minefox.ini").open("w", encoding="utf-8") as stream:
        stream.write("; Minefox application data. Gecko/Firefox target ID retained for add-ons.\n")
        config.write(stream, space_around_delimiters=False)
    icon = ROOT / "gecko/branding/minefox.ico"
    if icon.is_file():
        icons = runtime / "browser/chrome/icons/default"
        icons.mkdir(parents=True, exist_ok=True)
        shutil.copy2(icon, icons / "main-window.ico")
    manifest = {
        "application": "Minefox", "version": WORKSPACE_VERSION, "engine": "Gecko",
        "firefox_version": lock["version"], "locale": lock["locale"],
        "upstream_source_revision": lock["source_revision"], "upstream_installer_url": lock["installer_url"],
        "upstream_installer_sha256": lock["installer_sha256"],
        "built_at": datetime.now(timezone.utc).isoformat(),
        "native_binaries_modified": True, "native_code_modified": False, "frontend_modified": True,
        "appearance": "Minefox miner-fox icon, charcoal/blue native theme, minimal new tab",
        "upstream_firefox_exe_sha256": sha256(core / "firefox.exe"),
        "upstream_xul_dll_sha256": sha256(core / "xul.dll"),
        "profile_mode": "separate persistent Minefox profile; private windows optional",
    }
    for filename in ("firefox.exe", "xul.dll", "mozglue.dll"):
        if sha256(core / filename) != sha256(runtime / filename):
            raise RuntimeError(f"An upstream executable was unexpectedly modified: {filename}")
    native_report = brand(runtime / 'firefox.exe', runtime / 'MinefoxRuntime.exe', icon, manifest['version'])
    # Widevine verifies firefox.exe and its vendor .sig even though MinefoxRuntime
    # is the browser entry point. Keep this authentic, unmodified verification input.
    manifest['media_host_verification'] = {'firefox.exe': manifest['upstream_firefox_exe_sha256'], 'plugin_container_unmodified': True}
    manifest['native_resources'] = native_report
    manifest['runtime_executable'] = 'MinefoxRuntime.exe'
    frontend_manifest = runtime / 'minefox/frontend-manifest.json'
    frontend = json.loads(frontend_manifest.read_text(encoding='utf-8'))
    frontend['native_files']['MinefoxRuntime.exe'] = native_report['sha256']
    frontend['native_files_unchanged'] = False
    frontend['native_code_unchanged'] = True
    frontend['native_resource_changes'] = native_report
    frontend['note'] = 'Native launcher resources rebranded; all non-resource sections and engine DLLs retain upstream bytes. The rebranded executable is unsigned, not Mozilla-signed.'
    frontend_manifest.write_text(json.dumps(frontend,indent=2)+'\n',encoding='utf-8')
    (runtime / "minefox/runtime.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    shutil.copy2(launcher, stage / "Minefox.exe")
    dependency_notices(stage)
    for filename in ("gecko/START-HERE.txt", "gecko/THIRD-PARTY-NOTICES.txt", "gecko/Import-Waterfox.bat", "gecko/Create-shortcut.ps1", "gecko/Create-shortcut.bat"):
        source = ROOT / filename
        if source.exists(): shutil.copy2(source, stage / source.name)
    (stage / "minefox-package.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    destination = output / "Minefox"
    # Only move the named, recognized package, within the explicitly selected output.
    if destination.resolve().parent != output or stage.resolve().parent != output:
        raise RuntimeError("Package paths escaped the output directory")
    if destination.exists():
        if not (destination / "minefox-package.json").is_file():
            raise RuntimeError(f"Refusing to overwrite an unrecognized directory: {destination}")
        backup = output / f"Minefox.backup-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"
        if backup.resolve().parent != output: raise RuntimeError("Invalid backup location")
        destination.rename(backup)
    stage.rename(destination)
    prune_backups(output)
    return destination


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=ROOT / "dist")
    parser.add_argument("--launcher", type=Path, default=ROOT / "target/release/minefox.exe")
    args = parser.parse_args()
    print(prepare(args.output, args.launcher))


if __name__ == "__main__":
    main()
