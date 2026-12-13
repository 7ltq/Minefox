param(
    [string]$TargetDirectory = (Join-Path $PSScriptRoot '..\target'),
    [string]$OutputDirectory = (Join-Path $PSScriptRoot '..\dist')
)
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$release = Join-Path ([IO.Path]::GetFullPath($TargetDirectory)) 'release'
$stage = Join-Path ([IO.Path]::GetFullPath($OutputDirectory)) 'Lutra'
New-Item -ItemType Directory -Force $stage | Out-Null
foreach ($name in @('servo-preview.exe', 'libEGL.dll', 'libGLESv2.dll')) {
    $file = Join-Path $release $name
    if (-not (Test-Path -LiteralPath $file -PathType Leaf)) { throw "Missing build output: $file" }
    $destination = if ($name -eq 'servo-preview.exe') { 'Lutra.exe' } else { $name }
    Copy-Item -LiteralPath $file -Destination (Join-Path $stage $destination) -Force
}
Copy-Item -LiteralPath (Join-Path $repo 'scripts\start-lutra-diagnostic.bat') -Destination $stage -Force
Copy-Item -LiteralPath (Join-Path $repo 'docs\START-HERE.txt') -Destination $stage -Force
Copy-Item -LiteralPath (Join-Path $repo 'crates\servo-integration\Cargo.lock') -Destination $stage -Force
$config = Start-Process -FilePath (Join-Path $stage 'Lutra.exe') -ArgumentList '--check-config' -WindowStyle Hidden -PassThru -Wait
if ($config.ExitCode -ne 0) { throw 'Packaged configuration check failed' }
& (Join-Path $repo 'scripts\smoke-startup.ps1') -Executable (Join-Path $stage 'Lutra.exe')
Get-ChildItem -LiteralPath $stage -File | Where-Object Name -ne 'SHA256SUMS.txt' | Get-FileHash -Algorithm SHA256 |
    ForEach-Object { "$($_.Hash)  $([IO.Path]::GetFileName($_.Path))" } | Set-Content -LiteralPath (Join-Path $stage 'SHA256SUMS.txt') -Encoding ascii
$zip = Join-Path ([IO.Path]::GetFullPath($OutputDirectory)) 'Lutra-0.11.0-windows-x64.zip'
Compress-Archive -LiteralPath $stage -DestinationPath $zip -Force
Write-Output "Verified package: $zip"
