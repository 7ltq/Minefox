param([string]$OutputDirectory = (Join-Path $PSScriptRoot '..\dist'))
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Push-Location $repo
try {
    cargo build --locked --release -p minefox
    if ($LASTEXITCODE -ne 0) { throw 'Minefox launcher build failed' }
    python gecko/scripts/prepare_runtime.py --output $OutputDirectory
    if ($LASTEXITCODE -ne 0) { throw 'Gecko runtime preparation failed' }
    $exe = Join-Path ([IO.Path]::GetFullPath($OutputDirectory)) 'Minefox\Minefox.exe'
    $process = Start-Process -FilePath $exe -ArgumentList '--check-runtime' -WindowStyle Hidden -PassThru -Wait
    if ($process.ExitCode -ne 0) { throw 'Minefox runtime configuration check failed' }
    Write-Output "Built Minefox: $exe"
} finally { Pop-Location }
