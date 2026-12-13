param(
    [string]$OutputDirectory = (Join-Path $PSScriptRoot '..\qa-artifacts\installer-final'),
    [string]$DistributionDirectory = (Join-Path $PSScriptRoot '..\dist')
)
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$distribution = [IO.Path]::GetFullPath($DistributionDirectory)
$version = (Get-Content -LiteralPath (Join-Path $distribution 'Minefox/minefox-package.json') -Raw | ConvertFrom-Json).version
$installer = Join-Path $distribution "Minefox-Setup-$version-windows-x64.exe"
if (-not (Test-Path -LiteralPath $installer)) { throw 'Build the installer first' }
$run = Join-Path ([IO.Path]::GetFullPath($OutputDirectory)) ([Guid]::NewGuid().ToString('N'))
$app = Join-Path $run 'Minefox QA'
$group = 'Minefox'
$shortcut = Join-Path ([Environment]::GetFolderPath('Programs')) "$group\Minefox.lnk"
if (Test-Path -LiteralPath (Split-Path $shortcut)) { throw 'Existing Minefox Start menu group was left untouched. Run installer QA in a clean Windows user account.' }
$uninstallKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\{579F430F-ECA3-431B-8BB3-A198519B8A88}_is1'
$keys = @('HKCU:\Software\Clients\StartMenuInternet\Minefox','HKCU:\Software\Classes\MinefoxHTML','HKCU:\Software\Classes\MinefoxURL',$uninstallKey)
foreach ($key in $keys) { if (Test-Path -LiteralPath $key) { throw "Existing Minefox registration was left untouched: $key. Run installer QA in a clean Windows user account." } }
if ((Get-ItemProperty -LiteralPath 'HKCU:\Software\RegisteredApplications' -Name Minefox -ErrorAction SilentlyContinue)) { throw 'An existing Minefox registration was left untouched' }
New-Item -ItemType Directory -Force -Path $run | Out-Null
$profile = Join-Path $run 'Kept-profile'
New-Item -ItemType Directory -Path $profile | Out-Null
Set-Content -LiteralPath (Join-Path $profile 'sentinel.txt') -Value 'Synthetic profile; must survive uninstall.'
$installed = $false
try {
    $args = @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART','/SP-',"/DIR=`"$app`"","/GROUP=`"$group`"","/LOG=`"$(Join-Path $run 'install.log')`"")
    $setup = Start-Process -FilePath $installer -ArgumentList $args -WindowStyle Hidden -Wait -PassThru
    if ($setup.ExitCode -ne 0) { throw "Installer exit code: $($setup.ExitCode)" }
    $installed = $true
    $check = Start-Process -FilePath (Join-Path $app 'Minefox.exe') -ArgumentList '--check-runtime' -WindowStyle Hidden -Wait -PassThru
    if ($check.ExitCode -ne 0) { throw 'Installed runtime failed its configuration check' }
    foreach ($key in $keys) { if (-not (Test-Path -LiteralPath $key)) { throw "Installer registration missing: $key" } }
    $command = (Get-Item -LiteralPath 'HKCU:\Software\Classes\MinefoxURL\shell\open\command').GetValue('')
    if ($command -ne "`"$app\Minefox.exe`" -- `"%1`"") { throw "Invalid browser command: $command" }
    if (-not (Test-Path -LiteralPath $shortcut)) { throw 'Start menu shortcut is missing' }
    $link = (New-Object -ComObject WScript.Shell).CreateShortcut($shortcut)
    if ($link.TargetPath -ne (Join-Path $app 'Minefox.exe')) { throw 'Shortcut targets the wrong application' }
    if (-not (Test-Path -LiteralPath (Join-Path $app 'source/installer/minefox.iss'))) { throw 'Corresponding installer source is missing' }
    $uninstaller = Join-Path $app 'unins000.exe'
    $uninstall = Start-Process -FilePath $uninstaller -ArgumentList @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART',"/LOG=`"$(Join-Path $run 'uninstall.log')`"") -WindowStyle Hidden -Wait -PassThru
    if ($uninstall.ExitCode -ne 0) { throw "Uninstaller exit code: $($uninstall.ExitCode)" }
    $installed = $false
    foreach ($key in $keys) { if (Test-Path -LiteralPath $key) { throw "Registration survived uninstall: $key" } }
    if (Test-Path -LiteralPath (Join-Path $app 'Minefox.exe')) { throw 'Program survived uninstall' }
    if (-not (Test-Path -LiteralPath (Join-Path $profile 'sentinel.txt'))) { throw 'Uninstall touched the external profile fixture' }
    @{status='passed';version=$version;install=$true;runtime=$true;registration=$true;shortcut=$true;uninstall=$true;profile_preserved=$true;run=$run} | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $run 'report.json')
    Write-Output "Installer checks passed: $run"
} finally {
    if ($installed -and (Test-Path -LiteralPath (Join-Path $app 'unins000.exe'))) {
        $cleanup = Start-Process -FilePath (Join-Path $app 'unins000.exe') -ArgumentList @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART') -WindowStyle Hidden -Wait -PassThru
        if ($cleanup.ExitCode -ne 0) { Write-Warning "QA uninstall needs attention: $app" }
    }
}
