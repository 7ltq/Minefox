# Testing Minefox

Download the latest preview from Releases. Keep your regular browser available while testing. A new Minefox profile and the first-launch import choice make it possible to test without replacing the original browser data.

Useful checks: install/start/uninstall, optional import, normal/private browsing, extension compatibility, forms and downloads, paused-tab restoration, and New Tab customization persistence.

For a bug report, include the Minefox and Windows versions, the steps, what happened, and what you expected. For import issues, name the source browser/version and data type without attaching the profile. Screenshots from a blank test profile are welcome.

Do not post cookies, saved passwords, encryption keys, personal profiles or browsing history. Reproduce in a separate test profile where possible.

Source changes should preserve sandboxing, signature verification and source profiles. Run the relevant checks in the README. A frontend/runtime change requires the isolated Gecko integration checks; an installer change requires install/uninstall QA in a clean Windows user account. Keep performance claims tied to reproducible measurements.
