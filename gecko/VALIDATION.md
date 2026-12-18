# Minefox 0.24.0 Windows preview

On 18 December 2026 the local x64 build used Gecko 162.0.1. The downloaded Mozilla installer matched the SHA-256 in the release checksums and had a valid Mozilla Corporation signature. The build re-extracts the pinned installer, checks the upstream revision and applies the Minefox overlay. The resulting Minefox preview has no Authenticode signature.

- All 20 integration checks passed with a synthetic profile. They cover sandbox and extension settings, the homepage, default search, tab suspension and restoration, profile import, cookie deletion, dark mode and updates. A signed 0.23.2 fixture and its installer passed the real Gecko verification path. Changing the expected digest failed verification.
- Ten homepage checks passed in each file-process configuration. They include a blocked inline script, rejection of foreign file actors and malformed color patches, private-window write isolation, decoding the shared wallpaper and saving changes across a restart and relocation.
- Seven browser appearance checks passed, including focus and dismissal of the update dialog. Its buttons and colors follow the bundled Firefox design tokens.
- 13 Rust tests, 9 Python build tests and 22 JavaScript tests passed. Clippy passed with warnings denied.

A fresh-profile test identified a race when closing Dark Reader's install help tab. Minefox now leaves that tab open. The favorites test waits for the asynchronous save to render before checking persistence.

These tests use isolated profiles and synthetic data. They do not certify the product against malicious sites or cover every driver, interactive installer flow or live streaming service. The personal profile and installed browser were left untouched.

# Minefox 0.23.1

Browser colors are available directly in the New Tab pencil panel, with preset swatches and custom HEX entry. Requests use the existing exact-document actor trust boundary; private windows cannot change global browser colors. Seven homepage regression cases pass.

# Minefox 0.23.0 validation

Browser bars, address background, selected tab and focus accent have live profile color controls under Tabs & appearance. Light colors select contrasting toolbar/address/tab text. Gecko 162 class-based URL bar selectors and current theme tokens are used. Existing hardware acceleration choices remain untouched.

Verified downloads now open an accessible HTML dialog with a blurred browser background, Later and Restart to update. Background-window downloads defer the dialog until focus; the existing banner remains available. Normal quit cancellation and signed-download verification are retained. Automatic checking remains enabled by default with its existing daily schedule.

Dedicated isolated Gecko QA checks actual computed toolbar/address/focus colors, light-palette contrast, settings inputs and reset, modal initial focus, blur state and Later dismissal. Twenty browser checks, seven homepage cases, twenty updater/controller tests, nine Python checks, thirteen launcher tests and Clippy pass locally. Clean Windows CI verifies installation and silent same-profile update before publishing. EXEs remain unsigned by Authenticode.

## Historical 0.22.0 validation



15 December 2026. Performance-focused homepage initialization and process-wide memory minimization. Four dedicated controller tests verify shared overlapping requests, one startup collection, global close debounce and disabled-saving behavior. Sixteen updater tests, nine Python resource tests, thirteen launcher tests, the workspace suite and Clippy pass. Final packaged Gecko passes twenty integration checks and the homepage suite covers seven cases in isolated and shared file processes, including image persistence, migration, foreign-file rejection and private boundaries.

The signed updater remains active. Clean Windows CI separately checks installation, uninstall and silent update with same-profile restart before publishing. Measured scope and limitations are recorded in [PERFORMANCE.md](PERFORMANCE.md); no general cold-start improvement or process-count reduction is claimed. Existing hardware-acceleration settings and fingerprinting protection are preserved. EXEs remain unsigned by Authenticode.

Evidence: `qa-artifacts/minefox-0.22-final/integration-report.json`, `qa-artifacts/home-state-0.22/`, `qa-artifacts/home-state-shared-0.22/`, `qa-artifacts/home-perf-0.22-final/report.json`.

## Historical Minefox 0.21.1 validation

15 December 2026. Updates download and verify before prompting. A native top banner offers Restart to update; the action honors quit cancellation, starts silent setup with regular application closing, and restarts the same profile with session restoration requested. Per-version MOZ_PURGE_CACHES invalidates retained Gecko startup code; the new browser acknowledges successful initialization. Homepage actors send an explicit ready handshake and record a bounded profile-local connection status without browsing data.

Twenty isolated browser checks, seven homepage cases, sixteen updater tests, nine Python checks, thirteen launcher tests and Clippy pass locally. Clean Windows installer QA additionally exercises /MINEFOXUPDATE with a synthetic profile and checks automatic same-profile restart. Real installed-profile diagnostics are checked after installation; local cache invalidation is a suspected contributing factor, not a proven sole cause of the earlier failure.

## Historical Minefox 0.20.1 validation

15 December 2026. Repair homepage storage startup: explicitly connect already-open homepage actors after browser initialization, support isolated/shared content processes while retaining the exact packaged-document trust check, and retry delayed connections. The customization button is immediately usable; wallpaper selection reconnects instead of requiring a browser restart. Memory cache is capped at 16 MiB and back/forward page caching defaults to zero; navigation may reload pages.

Twenty isolated browser integration checks, seven focused homepage checks, nine resource tests, thirteen launcher tests and fifteen updater tests pass. The schedule test now waits for asynchronous cryptography by elapsed time instead of a race-prone event-loop iteration count. Release installation and uninstall are checked on clean Windows CI. Existing profile data is retained. The independent signed update channel is updated with this release.

## Historical Minefox 0.20.0 validation

Windows x64, 15 December 2026. Black browser chrome, a signed Dark Reader package with black defaults and per-site controls, profile-backed wallpaper/shortcut storage, native identity guards, and a lower same-site process budget. Site isolation and sandboxing remain enabled. Nine Python resource/archive tests, thirteen launcher tests, fifteen updater tests and Clippy pass. Browser integration covers twenty checks; dedicated homepage QA covers seven cases including RFP-safe image encoding, tab synchronization, package relocation, foreign-file rejection and private-window persistence boundaries.

Real Gecko installed signed OpenH264 and Widevine components and successfully created Widevine MediaKeys. Actual Disney+ license acquisition/playback remains untested. Authentic vendor host-verification inputs are retained; no DRM/signature check is bypassed. Native Firefox icon/pin/registration writers and the upstream app updater are disabled. Forty-two archive entries change; unaffected entries remain byte-preserved.

Final-release RAM savings are not claimed: the controlled process-budget comparison in PERFORMANCE.md predates Dark Reader. Native executables remain unsigned by Authenticode. Already noise-corrupted wallpapers need the original image selected again; lost pixels cannot be recovered. Profile data is preserved.

Evidence: qa-artifacts/minefox-0.20-ready2/integration-report.json, qa-artifacts/home-state/, qa-artifacts/media-identity-58rydb8a/report.json, and qa-artifacts/identity-repair-20261214/repair-report.json. Installer install/uninstall is verified separately on clean Windows CI.

## Historical Minefox 0.19.0 validation

Windows x64, 13 December 2026. Nineteen isolated Gecko checks pass. Custom HEX colors persist after reload, and the New Tab switch and close-button geometry are checked. The native eyedropper control and its engine preference are present; physical screen-color selection is not automated. The first-run dialog now uses native radio choices and normal Continue/Cancel buttons instead of a command-link list. Eleven launcher tests and Clippy pass.

Nine Node security tests and eight Python resource/archive tests pass. A local Gecko fixture verifies the production RSA signature against a real installer, accepts its size/hash, and rejects an altered hash. It does not launch setup from a personal browser session. Clean Windows CI verifies installation/uninstallation separately. See [UPDATES.md](UPDATES.md) for channel operation and signing-key handling. Windows executables remain unsigned by Authenticode.

Evidence: `qa-artifacts/minefox-0.19-final/integration-report.json`. This release makes no new RAM or browser-startup benchmark claim.

## Historical Minefox 0.18.1 validation

Windows x64, 13 December 2026. Eighteen isolated Gecko integration checks pass. The new regression check verifies that the native `DisableLaunchOnLogin` enterprise policy blocks even an explicit `LaunchOnLogin.enable()` request, and the relevant startup preferences are disabled. Earlier builds inherited upstream first-profile launch-on-login behavior; the hotfix prevents those Windows Run entries from returning.

Eight Python tests pass, including retention of the latest rollback build, running packages, unrecognized directories and profile databases during generated-build cleanup. Builds keep one rollback package instead of accumulating every runtime copy. Installer extraction is removed after compilation. Full install/uninstall QA passed for 0.18.0; the local 0.18.1 rerun correctly refused to overwrite an existing personal installation. The same check is required on a clean Windows CI runner. Personal browser profiles are not used.

Evidence: `qa-artifacts/minefox-0.18.1/integration-report.json` and `qa-artifacts/installer-0.18.1`. This release makes no new RAM, screenshot-latency or browser-startup performance claim. The executable remains unsigned and the independent signed security updater remains unfinished.

## Historical Minefox 0.18 validation

Windows x64, 13 December 2026. A per-user Inno Setup 7.1.1 installer was built from the verified portable package. The compiler download is hash-pinned and its Pyrsys publisher signature was verified. Installer QA checks installation in a separate directory, launcher/runtime validation, HTML/URL registration, the Start menu target, corresponding installer source, uninstall cleanup and preservation of an external profile fixture. Existing installations/registration are rejected by the QA script rather than overwritten. Personal profiles are outside the installer application directory and there is no profile-delete action.

Fifty Rust workspace tests pass, including first-run skip/cancel/persistence, preservation of existing profiles, and a synthetic Firefox profile copied into a separate selected Minefox profile. The native Windows welcome dialog and its Minefox icon were visually inspected with synthetic Firefox/Waterfox profiles. The observed selection continued with a fresh QA profile; no source data was imported. Cancellation and marker persistence are covered by the Rust tests. The Chromium/other-browser path opens Gecko's native import assistant; availability of live Chromium encrypted cookies/passwords is not claimed. Seventeen isolated Gecko integration checks pass, including creation of the native migration wizard. Six resource/archive tests verify 38 changed browser-archive entries, including five additional startup/internal identity graphics. The native code sections and engine DLLs remain upstream bytes. Launcher Clippy and dependency auditing are part of validation.

Current local evidence: `qa-artifacts/minefox-0.18-final/integration-report.json`, `qa-artifacts/installer-0.18`, and `qa-artifacts/first-run-0.18`. The installer and derivative executable are unsigned; a signed automatic security updater remains unfinished. No new RAM or startup benchmark claim is made for this installer/onboarding release.

## Historical Minefox 0.17 validation

Windows x64, 13 December 2026. Sixteen isolated Gecko integration checks pass, including New Tab color/logo/position persistence, local PNG wallpaper upload/removal, appearance reset, shortcut management, native preferences navigation, privacy controls, signed extensions and Waterfox import. The account test opens the native account panel with Monitor/Relay/VPN promotion preferences enabled, verifies that the CTA remains hidden, the mobile link is absent from layout, and its old command creates no tab. Mozilla Sync remains enabled. No personal profile or actual account sign-in is used.

Settings, native Home and startup, and customization screenshots were visually inspected against the supplied reference. The Firefox default-browser mascot is replaced with the Minefox icon. Wallpaper upload uses WebDriver's file input; the physical operating-system file picker is not automated. Wallpapers are raster-only, size/pixel-limited, downscaled to at most 1920 Ã— 1080, and stored locally without network requests.

Six Python patch/resource tests, 47 Rust workspace tests and launcher Clippy pass. The frontend patcher changes 33 browser-archive entries, preserves every other entry and retains Mozilla archive optimization. The root archive and executable code remain unchanged; Windows branding resources are independently modified. Current evidence: `qa-artifacts/minefox-0.17/integration-report.json`. The executable remains unsigned and an independent signed updater is unfinished. No new RAM or startup benchmark claim is made for this appearance-focused release; see [PERFORMANCE.md](PERFORMANCE.md) for prior measurements.

## Historical Minefox 0.16 validation

Windows x64, 13 December 2026. Both Minefox.exe and MinefoxRuntime.exe expose FileDescription **Minefox**, ProductName Minefox and ProductVersion 0.16.0. Native resource tests verify that code sections, entry point and application manifests remain unchanged, and every application icon group is replaced.

Sixteen isolated Gecko checks cover the native Privacy category and tab navigation, checkbox preference changes, adjustable cache/pause controls, vertical tabs, bundled signed uBlock Origin, synthetic cookie export/deletion, clean-shutdown cookie cleanup, signed extension persistence, page overrides and live Waterfox import. Clean-link copying preserves remaining query encoding and refuses privileged URLs. Native preferences screenshots were inspected. Native popup widgets cannot be captured reliably by headless Gecko: popup command activation is tested through native elements, not claimed as a physical desktop pointer test. The save-file picker is also not automated; its JSON backend is tested in a generated QA directory.

Six Python resource/patcher tests, 47 Rust workspace tests, JavaScript syntax checks and launcher Clippy pass. RustSec reports zero known dependency vulnerabilities; the historical egui workspace retains an unmaintained-crate warning outside the shipped app graph. Current evidence: `qa-artifacts/minefox-0.16/integration-report.json`. Memory measurement conditions and limitations are in [PERFORMANCE.md](PERFORMANCE.md).

These are frontend/resource changes on a pinned upstream engine, not a full native Gecko source fork. The derivative executable remains unsigned and the independent signed security updater remains unfinished. Fingerprinting options do not reproduce the full Tor/Mullvad Browser defenses. Personal profiles were not used for tests.

## Historical 0.15 validation

Validated 13 December 2026 on Windows x64. Sixteen Gecko integration checks pass, including the 0.14 checks below plus default signed uBlock Origin installation, own Settings controls, synthetic cookie JSON export, real cookie deletion and cleanup after a clean browser restart. The Settings screenshot was visually inspected. Cookie deletion was tested only in generated QA profiles; personal data was preserved. The native save picker itself was not automated; the same JSON-writing backend was exercised in a QA directory.

Six resource/patcher tests, 47 Rust workspace tests and Clippy pass. RustSec reports zero known dependency vulnerabilities; the historical egui workspace retains an unmaintained-crate warning outside the shipped app graph. uBlock Origin 1.77.4 is signed, unmodified and pinned by SHA-256; matching GPL source is bundled. No signature enforcement is relaxed. Spare process prelaunch is disabled without reducing site isolation. A native memory-minimization pass runs once after startup when the memory saver is enabled and after successful tab pausing; it retains active page data.

The modes are opt-in. Cleanup on close needs a clean exit and can be interrupted by a crash. JSON exports contain session secrets. Fingerprinting options do not reproduce the full Tor/Mullvad Browser defenses; the Mullvad link is a check website, not a VPN controller or kill switch. The native executable remains unsigned and an independent signed security updater remains unfinished.

Current evidence: qa-artifacts/minefox-0.15/integration-report.json and its screenshot directory. Performance, including the uBlock startup cost, is recorded in PERFORMANCE.md. The following report is historical 0.14 evidence.

# Minefox 0.14.0 validation

Validated locally on Windows x64 on 13 December 2026, using pinned Firefox/Gecko 162.0 en-US and GeckoDriver 0.37.1.

## Results

- 47 Rust workspace tests passed, including eight launcher/import tests.
- Clippy for Minefox and test targets passed with warnings treated as errors.
- Six Python tests passed: native PE icon/version resources, preserved code sections and manifests, refusal to modify the original, real optimized Mozilla archives, lossless unchanged entries, idempotence, unknown structure rejection and JavaScript homepage/extension behavior.
- Fourteen real headless Gecko integration tests passed in isolated profiles.
- RustSec audit found zero known vulnerabilities after updating rusqlite to 0.44.0 / libsqlite3-sys to 0.41.0. Advisory RUSTSEC-2026-0459 affected the older bundled SQLite. One unmaintained ttf-parser warning remains in the historical egui workspace; this dependency is outside the shipped Minefox dependency graph.

## Browser behavior

The integration verifies own application identity, normal Firefox-compatible user agent without an extra Minefox token, sandbox/signature enforcement, Fission, English locale, own logos/title/theme, minimal new tab, favorites persistence/removal, address validation and narrow-window overflow.

Qwant is the normal and private default. The native search submission is HTTPS with correctly encoded terms. Tracking/fingerprinting protection, cookie partitioning, GPC, HTTPS-Only and Safe Browsing are enabled; suggestions are off and one preallocated content process is configured.

The real controls popover opens through a WebDriver mouse click. Its automatic-memory and compact-interface controls change preferences correctly. Its rendered screenshot was inspected. The on-demand security-release checker successfully reports the current Mozilla engine version.

Memory saving pauses an eligible background tab. Selected/pinned tabs, a media marker, explicit keep-awake state and a real typed unsaved form remain loaded. An actual in-progress local download blocks pausing. The eligible tab resumes with its URL intact and the draft text is retained.

A temporary WebExtension checks content/background messaging, storage and new-tab override/reset. Normally signed Mozilla Multi-Account Containers 8.4.1 remains active after a process restart. Add-on signatures remain enforced. Native bookmarks and a local download with checked bytes work.

## Import

A running fixture browser imports through the production launcher. Committed cookies, bookmarks and encrypted modern logins remain usable in the copied profile, while the source browser continues running. A separate older JSON/NSS fixture migrates and decrypts correctly. Tests use synthetic credentials only.

The Rust WAL test keeps an uncommitted write transaction open: committed rows are copied and uncommitted rows are excluded. Existing destinations are refused. Personal profiles and QA add-ons are excluded from the ZIP.

## Windows identity and limits

All application icon groups, version metadata and unchanged non-resource native sections are checked against the actual upstream executable. A local Start menu link was created and read back with target Minefox.exe, its own icon and AppUserModelID Minefox.Desktop. Headless Gecko cannot demonstrate an existing physical taskbar pin or Windows' icon cache.

The runtime executable's resources are changed and its old certificate removed; it is unsigned, not Mozilla-signed. Gecko DLLs retain upstream bytes. Full native source/release infrastructure and an independently signed security update channel remain open. The checker reports newer engine versions but installs nothing.

These tests do not establish complete security, anonymity, all-site or all-extension compatibility, hardware performance or every personal login. The AMO interactive installation flow was not tested. Security/permission behavior inherited from Mozilla was not independently audited in full. GitHub Actions was prepared but not triggered.

Raw evidence: qa-artifacts/minefox-0.14/integration-report.json, its referenced screenshot folder, cargo-audit.json and the performance reports. The red remote-control indication is native automation UI and is not suppressed.
