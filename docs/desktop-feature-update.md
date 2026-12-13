# Desktop feature update

This update adds session-local appearance (system/light/dark), search provider selection, validated home shortcuts, configurable tab limit, tab pin/reorder/duplicate, loading indicators, history filtering and clearing, and borderless fullscreen (F11 or Escape to leave). The window title is only updated when it changes. The previous wheel scaling and temporary profile restrictions are retained.

Pins prevent accidental closing. Tab duplication and restore load the URL, not page state. Since version 0.11, shortcuts, appearance and explicit bookmarks are stored in the separate local JSON profile; `--temporary` disables it. A loading indicator is not a percentage progress bar. Fullscreen is a window feature, not yet a verified video fullscreen integration.

Regression tests include URL validation, search encoding, shortcut bounds, profile persistence and tab reorder/pin invariants. See the current validation report for runtime checks. Downloads, web permission UI, comprehensive filter lists, password manager, extensions, verified fingerprinting protection, process isolation, signed updates and an installer are not implemented by this revision. Do not use the preview for sensitive browsing.
