# Minefox Gecko implementation

Version 0.24.3 uses the official checksum-pinned Firefox 162.0.1 en-US Windows runtime, its own Rust launcher, native Windows resource branding and own frontend modules. Both native process descriptions read Minefox. Startup/splash logos and the first-launch dialog use Minefox branding. Account-menu product advertisements are disabled in the source and mobile-client copy identifies Firefox accurately. Sync is explicitly a Mozilla service.

## Identity and native code

The launcher starts `runtime/MinefoxRuntime.exe` with `-app browser/minefox.ini` first and a separate explicit profile. Application name, vendor and remoting identity are Minefox. Firefox's application ID is retained for signed extensions.

`brand_windows.py` edits only a fresh package copy. Every native application icon group and Windows version-info resource receives Minefox branding. It compares all non-resource PE sections and the entry point with the original, verifies new icon frames/groups and removes the stale certificate table. **The modified executable is unsigned, not Mozilla-signed.** Gecko DLLs retain upstream bytes.

Normal windows use AppUserModelID `Minefox.Desktop`, with a separate private-window ID. `Create-shortcut.ps1` writes an own Start menu link targeting Minefox.exe with the matching ID and icon; these properties were read back locally. Tests verify PE resources and shortcut properties. Headless Gecko has no actual taskbar window: the tests do not prove the appearance of an existing Windows pin or its icon cache. Launching the internal runtime directly bypasses Minefox's app/profile arguments.

## Own frontend and memory saving

The frontend patcher accepts only reviewed 162.0.1 structures. It changes brand strings, surface logos, theme, native CSS, homepage/new-tab routing and adds `frontend/minefox.js` to the trusted browser-init script. It does not enable AutoConfig or relax add-on signing.

Native Privacy and Tabs & appearance categories integrate with about:preferences routing and controls. Cookie exports using `minefox.cookies.v1` can be imported from the Cookies and site data section; existing matching cookies are replaced, expired or invalid entries are skipped, and the import never clears unrelated profile data. The fox menu uses a native panel. Automatic pausing runs once per minute after startup, with an adjustable two-minute idle threshold. Native TabUnloader eligibility, SessionStore flushing and non-forced discard are used. Active/pinned tabs, private browsing, media/Picture-in-Picture/WebRTC, active downloads, filled forms and explicit keep-awake markers are protected. Native beforeunload/dialog checks remain active. Selected paused tabs restore normally. Back/forward document caching defaults to two entries and remains adjustable; URL history and closed-tab undo are retained.

There is no spare preallocated content processes. Session tabs restore on demand. The Rust launcher exits after spawning the engine. Patched archives retain Mozilla's optimized central-directory-first format and startup read-ahead, adjusted for changed entry sizes. Unchanged entries and repeated output are verified byte-for-byte; unknown structures fail closed.

The minimal new tab is an ordinary local file with no privileged APIs or external resources. User/extension homepage choices and extension new-tab overrides remain functional. Direct about:home/about:newtab navigation can retain Mozilla's protocol pages.

## Privacy and security

Qwant is the normal/private default search and en-US is the UI language. Strict tracking protection, cookie partitioning, fingerprinting protection, HTTPS-Only and Global Privacy Control are defaults. Selected telemetry, studies, recommendations and browser ML features are off; search suggestions and prediction are disabled.

Imported profiles receive the requested privacy/language defaults once; future user choices remain possible. No browsing data is automatically erased. Site exceptions remain available.

Fission/site isolation, sandboxing, Safe Browsing, TLS validation, permissions and extension signatures remain enabled. Process isolation, JIT, WebAssembly and hardware acceleration are not disabled to obtain a memory score.

These settings do not guarantee no network traffic, anonymity or complete security. Security-list and signed-extension updates can contact services. Checking releases explicitly contacts Mozilla product-details without cookies and reports newer engine versions; it does not install anything.

An independent signed update channel and full native Gecko source build remain unfinished. The per-user Windows installer includes Start menu/browser registration and keeps profiles on uninstall. Choosing a default browser remains a Windows/user action. Mozilla updates have not been validated as a safe Minefox update path. Maintain pinned packages and rerun checks before upgrades.

Waterfox's [full source tree](https://github.com/BrowserWorks/waterfox) and [product configuration](https://github.com/BrowserWorks/waterfox/blob/current/waterfox/build/mozconfig.common) informed the direction. Waterfox's native release infrastructure is beyond the current derivative.

## Waterfox import

The importer discovers nonempty profiles through profiles.ini and refuses to guess between multiple used profiles; --source-profile selects one.

Read-only source connections and SQLite online backup include committed WAL changes while Waterfox remains open. Each destination database passes quick_check. Plain files have change detection. Encrypted login JSON and NSS keys stay together; concurrent login changes reject the import. Passwords are neither decrypted nor logged by the importer.

Copied stores cover cookies, bookmarks/history/favicons, form history, permissions, old/new encrypted login stores, NSS keys/certificates, containers, search settings and compatible preferences. Product/update/security-debugging overrides are excluded.

Extensions, passkeys, Local Storage and IndexedDB are not copied. Live Waterfox tab state is not read from memory. Cookies may be insufficient for a website to accept a session; a configured Primary Password remains necessary.

Successful imports create a new folder under %LOCALAPPDATA%/Minefox/Profiles and atomically select it. Existing profiles remain intact. --profile-dir selects an explicit new destination without changing the default selection. --import-only copies without opening a browser.

See [validation](VALIDATION.md), [performance](PERFORMANCE.md) and the root README for build commands. The ZIP contains source, modified resources and checked per-file hashes. Personal profiles and QA extensions are excluded.
