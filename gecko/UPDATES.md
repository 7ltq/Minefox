# Minefox updates

Installed Windows copies check the Minefox preview channel once a day, starting 30 seconds after opening a browser window, with a lightweight hourly timer for long-running windows. No separate updater process stays running. The check can be disabled under Settings → Tabs and browsing → Minefox updates. The Minefox toolbar menu also offers a manual check and displays the result.

A newer release marks the Minefox toolbar button. Updates download and verify automatically. A top banner offers Restart to update; confirmation then closes Minefox normally, runs setup silently and restarts the same profile. Portable copies continue to use release ZIPs. Older Minefox releases need the new installer once to obtain this updater.

The channel is `https://github.com/7ltq/Minefox/releases/download/update-channel/update.json`. Its envelope contains base64-encoded JSON and an RSA/SHA-256 signature. The public verification key is embedded in trusted browser chrome. Metadata is size-limited, expires, and names one exact Minefox release installer URL, size and SHA-256 digest. The installed version must be older. Installer bytes are checked before setup is launched. The installer asks the user to close the browser when necessary; profiles remain outside its application directory. No signature check for extensions or Gecko sandbox setting is relaxed.

This verifies the release publisher independently of GitHub transport. It does not provide Windows Authenticode signing, Tor anonymity or an independently maintained Gecko security patch stream. A lost or compromised signing key needs a separate recovery/key-rotation release; automatic key rotation is not implemented.

## Publishing

Build and validate the versioned installer, publish it as a GitHub release, then run Windows PowerShell:

```powershell
.\scripts\sign-update.ps1 -Installer path\Minefox-Setup-X.Y.Z-windows-x64.exe -Version X.Y.Z -Output update.json
```

Publish that file as the `update.json` asset of the `update-channel` release. Refresh metadata with each release and before its 30-day expiry. Never publish metadata before the referenced installer is available.

The private key is encrypted with Windows DPAPI for the current user at `%LOCALAPPDATA%\MinefoxRelease\update-key.dpapi`, outside build caches and Git. Preserve this file and the Windows user profile needed to decrypt it. It is not included in packages or CI. The committed `gecko/frontend/update-key.json` is public. Do not generate a replacement key casually: existing clients trust the original.

Sixteen Node tests cover signed valid/invalid envelopes, tampering, expiry, destination, schema and limits. Gecko integration verifies initialization and rejection, and the optional `MINEFOX_QA_UPDATE_FIXTURE` / `MINEFOX_QA_UPDATE_INSTALLER` fixtures exercise the production key and actual installer hash without executing it. Installation/uninstallation is checked separately by the clean Windows CI job.

Downloads use separate UUID paths and active markers for concurrent windows. Only old, inactive cache files are pruned. If Minefox exits while setup runs, a marked file may be retained rather than risking deletion of an active installer. Successful checks are throttled daily; failures retry after an hour.
