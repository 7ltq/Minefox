# Lutra browser usability update

The native new-tab page includes a search field and shortcuts. Navigation remains HTTPS-only. Wheel line events use Servo 0.7's 76-unit conversion; touchpad pixel events remain unchanged. Scroll speed is adjustable for wheel line events.

Session history and recently closed URLs are bounded and memory-only. Reopening a tab restores its URL, not form data or back history. Version 0.11 stores settings and explicit bookmarks locally, separately from the temporary engine session. Home returns the current tab to the local new-tab page without consuming another tab slot.

Shortcuts: Ctrl+T/W/L/R/D/B/H, Ctrl+Shift+T, Ctrl+Tab/Shift+Tab, Ctrl+1 through Ctrl+9, Ctrl+Plus/Minus/0, F5/F6/F11, Alt+Left/Right/Home. Page zoom uses Servo's native API. Ctrl+L selects the address and exits fullscreen when necessary.

Manual Windows regression checklist: start without URL; enter a query on the home page; navigate to a test page; test wheel, touchpad, link clicks, text entry and address focus; switch and close tabs; zoom/reset; bookmark and reopen; clear history; resize at 100%, 150% and 200% display scaling; close the browser. Verify no persistent history after restarting. The automated startup check is not a substitute for these tests.

Not implemented or comprehensively verified: downloads, extensions, media compatibility, site isolation, password management, accessibility and security testing. Auxiliary windows require an explicit browser action and remain subject to the tab limit. This does not establish popup compatibility on every website. Do not use this preview for sensitive browsing.
