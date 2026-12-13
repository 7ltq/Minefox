param([string]$OutputDirectory = (Join-Path $PSScriptRoot '..\dist'))
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$output = [IO.Path]::GetFullPath($OutputDirectory)
$manifest = Get-Content -LiteralPath (Join-Path $output 'Minefox\minefox-package.json') -Raw | ConvertFrom-Json
$version = $manifest.version
if ($version -notmatch '^\d+\.\d+\.\d+$') { throw 'Invalid package version' }
$zip = Join-Path $output "Minefox-$version-windows-x64.zip"
if (-not (Test-Path -LiteralPath $zip)) { throw 'Run scripts/package.ps1 first' }
$lock = Get-Content -LiteralPath (Join-Path $repo 'installer/toolchain.lock.json') -Raw | ConvertFrom-Json
$cache = Join-Path $repo '.tools/inno'
$compiler = Join-Path $cache 'compiler/ISCC.exe'
if (-not (Test-Path -LiteralPath $compiler)) {
    New-Item -ItemType Directory -Force -Path $cache | Out-Null
    $download = Join-Path $cache "innosetup-$($lock.version)-x64.exe"
    if (-not (Test-Path -LiteralPath $download)) { Invoke-WebRequest -Uri $lock.url -OutFile $download }
    if ((Get-FileHash -LiteralPath $download -Algorithm SHA256).Hash -ne $lock.sha256) { throw 'Compiler download checksum mismatch' }
    $signature = Get-AuthenticodeSignature -LiteralPath $download
    if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Subject -notlike "*$($lock.publisher)*") { throw 'Compiler publisher verification failed' }
    $target = Join-Path $cache 'compiler'
    $process = Start-Process -FilePath $download -ArgumentList @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART','/CURRENTUSER','/NOICONS',"/DIR=`"$target`"") -WindowStyle Hidden -Wait -PassThru
    if ($process.ExitCode -ne 0) { throw 'Could not prepare the installer compiler' }
}
$stage = Join-Path $output ('.installer-payload-' + [Guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $stage | Out-Null
try {
    Expand-Archive -LiteralPath $zip -DestinationPath $stage
    $payload = Join-Path $stage 'Minefox'
    & $compiler '/Q' "/DProductVersion=$version" "/DSourceDir=$payload" "/DOutputDir=$output" (Join-Path $repo 'installer/minefox.iss')
    if ($LASTEXITCODE -ne 0) { throw 'Installer compilation failed' }
} finally {
    # This is our unique extracted package, never a profile or arbitrary directory.
    $resolvedStage = [IO.Path]::GetFullPath($stage)
    $parent = [IO.Directory]::GetParent($resolvedStage).FullName
    $marker = Join-Path $resolvedStage 'Minefox/minefox-package.json'
    if ($parent -eq $output -and [IO.Path]::GetFileName($resolvedStage) -match '^\.installer-payload-[0-9a-f]{32}$' -and (Test-Path -LiteralPath $marker)) {
        $identity = Get-Content -LiteralPath $marker -Raw | ConvertFrom-Json
        if ($identity.application -eq 'Minefox' -and -not ((Get-Item -LiteralPath $resolvedStage).Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            Remove-Item -LiteralPath $resolvedStage -Recurse -Force
        }
    }
}
$installer = Join-Path $output "Minefox-Setup-$version-windows-x64.exe"
$hash = (Get-FileHash -LiteralPath $installer -Algorithm SHA256).Hash.ToLowerInvariant()
[IO.File]::WriteAllText($installer + '.sha256', "$hash  $([IO.Path]::GetFileName($installer))`n")
Write-Output "Built installer: $installer"
Write-Output "SHA256: $hash"
