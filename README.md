# Minefox

<img src="assets/minefox-master.png" width="96" alt="Minefox fox with mining helmet">

## Version 0.15

Own English settings with Privacy, Performance and Network sections. Signed uBlock Origin is installed by default and remains user-disableable. Cookie deletion and JSON export, cookie rejection, opt-in cleanup on close, JavaScript blocking, fingerprinting resistance, letterboxing and WebRTC controls are available. Cookie exports contain session secrets: never share or commit them. Mullvad connection checking opens the official check site; Minefox does not control the VPN or provide Tor routing.

Idle process prelaunch is disabled while active site isolation and sandboxing remain enabled. The native toolbar uses Minefox charcoal/blue colors in normal browsing. Automation retains its visible warning colors.

Current package: `dist/Minefox-0.15.0-windows-x64.zip`. The bundled uBlock XPI is hash-pinned; matching upstream source is included in `third-party-source/`. Own source, icon and full history remain in this repository. Historical 0.14 measurements below are not 0.15 benchmark claims.

A Gecko browser for Windows with Firefox WebExtensions, Qwant search, an English interface and its own fox-and-mining-helmet identity.

Extract the full package and start **Minefox.exe**. Keep the runtime folder next to it. Version 0.14 is packaged as `dist/Minefox-0.15.0-windows-x64.zip`.

The fox button opens Minefox controls: pause background tabs, enable automatic memory saving, use compact spacing, open privacy settings, import Waterfox data or check security releases. A tab's context menu includes **Keep this tab awake**. `Create-shortcut.bat` creates an own Start menu entry with the correct icon and Windows AppUserModelID. Use this entry when pinning Minefox.

## Current features

- Qwant is the normal/private default search; all browser UI is English.
- Own native executable name, Windows product metadata, application icon groups and taskbar identity.
- Background tabs can pause after five idle minutes or on request. Active/pinned tabs, media/calls, active downloads, private tabs, filled forms and explicit keep-awake markers are protected.
- No spare preallocated content processes, on-demand session restoration, disabled browser ML features and preserved Mozilla startup archive optimization.
- Strict tracking protection, partitioned third-party cookies, fingerprinting protection, HTTPS-Only and Global Privacy Control. Suggestions, speculative connections, selected telemetry, studies and recommendations are off.
- Site isolation, sandboxing, Safe Browsing, TLS checks and extension signatures stay enabled.
- Updated the importer's SQLite dependency after a RustSec advisory.

[Validation](gecko/VALIDATION.md) and [performance measurements](gecko/PERFORMANCE.md) describe results and limits. These defaults do not guarantee anonymity or complete security.

## Waterfox import

Use `Import-Waterfox.bat` or `Minefox.exe --import-waterfox`. Cookies, bookmarks/history, form history, encrypted saved logins and compatible settings are copied into a separate new profile. Waterfox can remain open. The original and existing Minefox profiles are preserved.

Extensions, passkeys, Local Storage and IndexedDB are not imported. Some sites require a fresh sign-in. A configured Primary Password remains necessary.

## Development

~~~powershell
.\scripts\build-gecko.ps1
cargo test --locked --workspace
cargo clippy --locked -p minefox --all-targets -- -D warnings
python -m unittest discover -s gecko/scripts -p 'test_*.py' -v
.\scripts\verify-gecko.ps1 -OutputDirectory qa-artifacts/minefox-0.14
cargo audit
.\scripts\package.ps1
~~~

Requires Windows x64, Rust/MSVC, Python and 7-Zip. The build downloads and checks the [pinned Mozilla runtime](gecko/runtime.lock.json) without executing its installer. Tests use isolated profiles. The ZIP includes source and verified checksums.

This is a branded Firefox/Gecko 162.0 runtime derivative, not a complete native Gecko source build. Windows resources are modified; executable code sections and Gecko DLLs retain upstream bytes. The rebranded native executable is **unsigned**, not Mozilla-signed. An own signed security update channel is unfinished. The release checker reports newer Mozilla engine versions; it does not install an update. [Architecture](gecko/README.md).

The original Lutra/Servo prototype remains in `crates/servo-integration` with its [historical documentation](docs/servo-readme.md). Independent project; not an official Mozilla, Waterfox or Qwant product. [Notices](gecko/THIRD-PARTY-NOTICES.txt).
