# Native website controls

The Servo embedder presents active-tab website alerts, prompts, confirmation dialogs, select dropdowns, color pickers, context menus and user-confirmed file selection. Native browser chrome identifies the current top-level origin; an embedded frame may have a different origin. Only an explicit file selection is submitted. Website permission requests remain denied, including microphone and camera. Requests from background tabs are ignored. Auxiliary-window requests from the active page show a bounded “Open tab” action; the context menu can also open a supported link in a new tab.

Version 0.11 keeps the page's engine focus while displaying a website control and stops forwarding page input while that control is open. Blurring the WebView on opening a select dropdown caused Servo to dismiss it immediately. Native input, dropdown selection and alert dismissal were checked on the offline fixture.

The F11 borderless window and Servo fullscreen notifications are integrated. The browser still does not promise support for arbitrary popups, IME, downloads, signed updates, sandboxing, or all web standards. Test with non-sensitive pages. File selection, media, context-menu actions, and DOM dialogs require runtime validation.
