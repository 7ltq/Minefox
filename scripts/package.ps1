param(
    [string]$PackageDirectory = (Join-Path $PSScriptRoot '..\dist\Minefox'),
    [string]$OutputDirectory = (Join-Path $PSScriptRoot '..\dist')
)
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$exe = Join-Path ([IO.Path]::GetFullPath($PackageDirectory)) 'Minefox.exe'
if (-not (Test-Path -LiteralPath $exe -PathType Leaf)) { throw 'Build Minefox with scripts/build-gecko.ps1 first' }
$check = Start-Process -FilePath $exe -ArgumentList '--check-runtime' -WindowStyle Hidden -PassThru -Wait
if ($check.ExitCode -ne 0) { throw 'Minefox runtime configuration check failed' }
python (Join-Path $repo 'gecko/scripts/package_runtime.py') --directory $PackageDirectory --output $OutputDirectory
if ($LASTEXITCODE -ne 0) { throw 'Minefox ZIP content verification failed' }
