# Lutra

A quiet, independent Windows browser. Built with Rust and Servo.

Browsing should not require giving up privacy. A browser should use no more resources than it needs.

## Use Lutra

Extract the complete Windows package and open **Lutra.exe**. Keep `libEGL.dll` and `libGLESv2.dll` beside it. There is one native browser window with real tabs; no separate preview process is needed.

Search or enter an HTTPS address. Use **Ctrl+L** for the address bar, **Ctrl+T** for a new tab, **Ctrl+D** to save a bookmark and **Ctrl+B** to open bookmarks. The menu at the top right contains settings and session history. Right-click a tab to pin, duplicate or move it.

Settings, home shortcuts, filter rules and explicit bookmarks are stored locally in `%LOCALAPPDATA%\Lutra\profile.json`. History, open tabs and cookies are not saved to that profile. `Lutra.exe --temporary` runs without reading or writing it. `LUTRA_PROFILE_DIR` can select an isolated profile directory.

Read the [German quick start](docs/START-HERE.txt) and [project direction](docs/PRODUCT.md).

The [local validation report for 0.11](docs/VALIDATION.md) records the Windows runtime checks and their limits.

## Before you use Lutra

Lutra is an experimental project. Do not rely on it for sensitive browsing.

The native browser now has a tab strip and a local new-tab page. Opening an empty tab does not create a web view or request a default website. The engine itself is initialized at startup. Only the selected web view is painted.

The experimental navigation policy rejects non-HTTPS addresses and denies permission requests. This is not a guarantee that all network traffic uses HTTPS. It does not provide anonymity.

The tabs currently share a Servo engine and rendering context. They are not isolated security boundaries. Site isolation, operating-system sandboxing, storage partitioning, tracking protection and fingerprinting resistance remain unimplemented. Do not use this build as a substitute for a privacy browser.

The experimental browser requests temporary storage from Servo and assigns a new temporary data directory to each run. It attempts to remove that directory when it exits. Files may remain after a crash or failed cleanup. Selected device and communication APIs are disabled through engine preferences. These changes are not a promise of anonymous browsing or secure deletion.

Lutra has no first-party telemetry service. Websites and other components can still communicate over the network.

We have not established the memory or CPU use of the complete browser. We intend to publish measurements, not estimates.

## Build on Windows

Install Rust, the Visual Studio C++ build tools and the prerequisites in the [Servo build documentation](https://book.servo.org/).

Run `build.bat` to build the native browser, or `build-all.bat` to build and launch it. `build-shell.bat` is only for the legacy prototype. Use `test.bat` for workspace tests. Native build details are in [docs/build.md](docs/build.md).

To make a Windows ZIP with its required libraries and runtime checks:

```powershell
.\scripts\package.ps1
```

The output is `dist/Lutra-0.11.0-windows-x64.zip`. Both dependency lockfiles are checked in. Native builds use `--locked` and Rust 1.97.1.

The experimental engine uses the published Servo 0.7.0 Cargo package. We do not download the entire Servo source repository to build the browser. The Windows build runs a configuration and session cleanup check before publishing an artifact. This check does not start the graphics engine or verify page rendering. See [build results](https://github.com/7ltq/Lutra/actions) for each revision. Compilation is not a runtime or security test.

## Development

See [security boundaries](docs/security.md) and [resource measurement](docs/performance.md) for what the current implementation does and does not provide.

Lutra is an independent project. It is not affiliated with Mullvad, the Tor Project or Servo.

If the native browser closes on startup, run `start-lutra-diagnostic.bat` in the extracted CI package. Review the local log before sharing it. The startup check in CI does not verify web-page rendering.
