# Waterfox comparison and implementation decisions

Reviewed on 13 December 2026: Waterfox's current preferences document, preferences modules for tabs/privacy/appearance, and `WaterfoxBrowserStyle.sys.mjs`. This was a targeted source review, not a review of every subsystem.

For 0.17, also inspected [native preferences CSS](https://github.com/BrowserWorks/waterfox/blob/current/browser/themes/shared/preferences/preferences.css), [content theme variables](https://github.com/BrowserWorks/waterfox/blob/current/waterfox/browser/components/theme/WaterfoxContentTheme.sys.mjs), and [Waterfox's preference overrides](https://github.com/BrowserWorks/waterfox/blob/current/waterfox/browser/themes/waterfox/content/preferences.css). The supplied Waterfox screenshot informed spacing, rectangular category selection and dark grouped controls. Minefox implements its own skin on the existing native widgets, rather than replacing them with a separate application-like settings page. The New Tab customization sidebar is an ordinary local page with no privileged bridge or remote wallpaper service.

Waterfox's identity goes beyond branding. Its [settings guide](https://www.waterfox.com/support/preferences/) documents integrated tab/layout and privacy settings. Its [tree tabs](https://www.waterfox.com/support/waterfox-tree-tabs/) preserve parent/child branches; its [styles](https://www.waterfox.com/support/waterfox-browser-styles-and-colors/) include Nova and Photon. The [6.7.1 notes](https://www.waterfox.com/releases/6.7.1/) explain restored layout options and referrer/WebRTC controls.

| Area | Waterfox reference | Minefox 0.17 |
| --- | --- | --- |
| Preferences | Native Gecko categories and controls | First-class Privacy and Tabs & appearance categories; no separate HTML settings modal |
| Browser appearance | [Native style presets and preference mapping](https://github.com/BrowserWorks/waterfox/blob/current/waterfox/browser/components/theme/WaterfoxBrowserStyle.sys.mjs) | Restrained charcoal/blue chrome; native density, vertical-tab, tab-width and preview controls |
| Privacy | [Native privacy settings module](https://github.com/BrowserWorks/waterfox/blob/current/browser/components/preferences/config/privacy.mjs) and additional controls described in release notes | Signed uBlock, strict tracking defaults, cookie actions, script/fingerprint/WebRTC/referrer controls |
| Tab tools | Tree branches, private tabs and additional tab menu operations | Protected idle-tab pausing, keep-awake markers, copying clean links and all web tab URLs |
| Release infrastructure | Full browser source tree and own release infrastructure | Pinned upstream engine with source-controlled resource/frontend changes and a Rust launcher; independent native builds/signing/updater remain unfinished |

Minefox does not yet implement Waterfox tree branches, private tabs within a normal window, RSS reader, or its native content blocker. Vertical tabs use Gecko's existing implementation. Exposing an upstream setting is distinguished from implementing a new engine feature. No Waterfox theme/source code was copied into the shipped frontend in this change.

The RAM change limits retained back/forward documents and makes pausing configurable. It does not reduce sandboxing, Fission or signature enforcement. Lower memory can trade away instant back navigation; measured results and conditions belong in [PERFORMANCE.md](PERFORMANCE.md).
