<p align="center"><img src="assets/minefox-master.png" width="110" alt="Minefox — fox with a mining helmet"></p>
<h1 align="center">Minefox</h1>
<p align="center">An independent Gecko browser for Windows.<br>Qwant search. A quiet New Tab. Privacy controls within reach.</p>
<p align="center"><a href="https://github.com/7ltq/Minefox/actions/workflows/minefox-windows.yml"><img src="https://github.com/7ltq/Minefox/actions/workflows/minefox-windows.yml/badge.svg" alt="Windows build"></a></p>
<p align="center"><a href="https://github.com/7ltq/Minefox/releases/download/v0.24.2/Minefox-Setup-0.24.2-windows-x64.exe"><strong>Download Windows installer</strong></a> · <a href="https://github.com/7ltq/Minefox/releases/tag/v0.24.2">Release notes & portable ZIP</a> · <a href="https://github.com/7ltq/Minefox/issues">Report a bug</a></p>

## Try the preview

1. Download **Minefox-Setup-0.24.2-windows-x64.exe** from the release above.
2. Install for your Windows user account; administrator rights are not required.
3. On the first normal launch, choose an import source or **Start fresh**.

Windows 10 version 2004 or later / Windows 11, x64. The installer does not change your default browser or enable startup tasks. It registers Minefox as an available browser. A portable ZIP is also provided.

**This is an unsigned preview.** Windows may display an unknown-publisher or reputation warning. Installed copies check for Minefox updates once a day after startup. Update metadata has a separate RSA signature and installer downloads are checked against its SHA-256 digest. Updates download and verify first; the top banner offers Restart to update. Setup then updates silently and restarts the same profile. Portable copies use the release ZIP. Older versions need this installer once to enable the updater.

## Make it yours

<img src="assets/screenshots/new-tab-customization.png" alt="Minefox New Tab with the customization sidebar" width="960">

The pencil opens background colors, a local wallpaper, layout and switches for the logo, search and shortcuts. Changes stay in your profile. Wallpapers are resized to at most 1920 × 1080; no remote wallpaper or favicon service is used.

## Built around everyday browsing

| | Minefox preview |
| --- | --- |
| Engine & extensions | Gecko 162.0.1 with signed Firefox WebExtension compatibility; uBlock Origin included |
| Search | Qwant for normal and private windows; search suggestions off by default |
| Privacy | Strict tracking protection, partitioned cookies, HTTPS-Only and Global Privacy Control |
| Your controls | Cookie import/export/deletion, optional cleanup on exit, script blocking, fingerprinting/letterboxing, WebRTC and referrer controls |
| Tabs & memory | Adjustable idle pausing, protected active/media/form tabs, keep-awake markers and memory reclamation after closing tabs |
| Small tools | Copy a link without known tracking parameters; copy all web tab links; native layout and density controls |

The prominent **Privacy** entry and toolbar button lead to native settings. Import a `minefox.cookies.v1` JSON export from Cookies and site data; existing matching cookies are replaced, and expired or invalid entries are skipped. Cookie exports contain sign-in secrets; keep them private. Fingerprinting options and the Mullvad connection-check link do not provide Tor routing, VPN control or Tor-level anonymity.

<details><summary>Privacy settings preview</summary>
<p><img src="assets/screenshots/privacy.png" alt="Minefox native Privacy settings in an automated test profile" width="960"></p>
</details>

## Bring your data

The first-launch window detects Firefox and Waterfox profiles on the PC. Import creates a separate Minefox profile and preserves the original. Cookies, bookmarks/history, form data and encrypted saved logins are copied with their encryption keys. A configured Primary Password is still required. SQLite's online backup includes committed data while the source browser is open.

**Chrome, Edge or another browser…** opens Gecko's native import assistant, where you choose supported data. Availability depends on the source browser and its encryption; recent Chromium cookies/passwords may require an export. Native bookmark/password file import is also available. The fox menu can open the assistant later.

Extensions, passkeys, Local Storage and IndexedDB are not copied by the Firefox/Waterfox profile importer. Some websites require a fresh sign-in. Nothing is imported when you select **Start fresh**. Existing Minefox profiles are not prompted again.

## Profiles & uninstall

Personal profiles live under `%LOCALAPPDATA%\Minefox`. The installer uses `%LOCALAPPDATA%\Programs\Minefox`. Uninstall removes program files and browser registration, and keeps personal profiles. The portable launcher also uses a separate Minefox profile; it does not reuse your Firefox profile.

## Help improve Minefox

Found a problem? [Open a bug report](https://github.com/7ltq/Minefox/issues/new/choose) with your Minefox version, Windows version, steps and expected result. Never attach cookie exports, password files or a personal browser profile. See [CONTRIBUTING.md](CONTRIBUTING.md).

## Build & verification

```powershell
.\scripts\build-gecko.ps1
cargo test --locked --workspace
cargo clippy --locked -p minefox --all-targets -- -D warnings
python -m unittest discover -s gecko/scripts -p 'test_*.py' -v
.\scripts\verify-gecko.ps1
.\scripts\package.ps1
.\scripts\build-installer.ps1
.\scripts\verify-installer.ps1
```

The installer compiler is version/hash-pinned and its publisher is checked before preparation. Installer QA requires no existing Minefox installation/registration and uses a separate program directory. CI builds the runtime, runs checks and produces both download formats. [Validation](gecko/VALIDATION.md) · [Measured performance and limits](gecko/PERFORMANCE.md) · [Architecture](gecko/README.md) · [Waterfox source review](gecko/WATERFOX.md).

Minefox currently modifies a pinned upstream runtime's branding resources and frontend; it is not a full native Gecko source fork. Executable code sections and engine DLLs retain upstream bytes. Sandbox, site isolation, Safe Browsing, TLS validation and extension signatures remain enabled. The original Lutra/Servo experiment remains in `crates/servo-integration` with [historical documentation](docs/servo-readme.md).

Independent project; not an official Mozilla, Waterfox or Qwant product. Own code is MIT-licensed; bundled third-party components keep their licenses. Source, modified Mozilla resources, uBlock source and [notices](gecko/THIRD-PARTY-NOTICES.txt) are included in downloads.
