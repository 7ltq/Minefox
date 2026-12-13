# Resource policy and offline rendering check

Servo 0.7 exposes resource callbacks on both WebViewDelegate and ServoDelegate. Lutra cancels HTTP requests observed by these callbacks and can block a small built-in domain list or user-defined hostnames. Domain matching uses exact names and dot-delimited subdomains. Version 0.11 enables the four-domain starter list by default and stores the user's filter choices in the local profile; counters remain session-local. These callbacks do not prove complete coverage of every protocol, cache path, or engine request. This is not a full ad blocker, a VPN, a DNS filter or fingerprint protection.

The native Windows workflow launches two separate smoke processes: a blank-startup check and a rendering fixture check. The latter intercepts a reserved .invalid host when --smoke-render or --test-page is passed; other observed requests are canceled in these modes. The automatic check requires the expected document title, completion and a frame presentation. It does not verify individual pixels or interaction with page controls; --test-page keeps the fixture open for those checks.

Do not use the preview for sensitive browsing. Verify rendering, request filtering and dialogs on Windows before release. Downloads, extensions, sandboxing and broad website compatibility remain unfinished.
