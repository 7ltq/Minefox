param([string]$OutputDirectory = (Join-Path $PSScriptRoot '..\qa-artifacts\minefox-final'))
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$cache = Join-Path $repo '.tools\gecko'
New-Item -ItemType Directory -Force -Path $cache | Out-Null
$lock = Get-Content -LiteralPath (Join-Path $repo 'gecko\tests\dependencies.lock.json') -Raw | ConvertFrom-Json

function Get-VerifiedDependency($Dependency, [string]$Destination) {
    if (-not (Test-Path -LiteralPath $Destination -PathType Leaf)) {
        $download = "$Destination.download"
        Invoke-WebRequest -Uri $Dependency.url -OutFile $download
        if ((Get-FileHash -LiteralPath $download -Algorithm SHA256).Hash -ne $Dependency.sha256) {
            throw "Dependency checksum mismatch: $Destination"
        }
        Move-Item -LiteralPath $download -Destination $Destination -Force
    }
    if ((Get-FileHash -LiteralPath $Destination -Algorithm SHA256).Hash -ne $Dependency.sha256) {
        throw "Cached dependency checksum mismatch: $Destination"
    }
}

$driverZip = Join-Path $cache 'geckodriver.zip'
$addon = Join-Path $cache 'containers.xpi'
Get-VerifiedDependency $lock.geckodriver $driverZip
Get-VerifiedDependency $lock.containers $addon
$driverDirectory = Join-Path $cache 'driver'
Expand-Archive -LiteralPath $driverZip -DestinationPath $driverDirectory -Force
Push-Location $repo
try {
    python gecko/tests/integration_gecko.py --driver (Join-Path $driverDirectory 'geckodriver.exe') --browser (Join-Path $repo 'dist/Minefox/runtime/MinefoxRuntime.exe') --signed-addon $addon --output $OutputDirectory
    if ($LASTEXITCODE -ne 0) { throw 'Minefox isolated Gecko integration checks failed' }
} finally { Pop-Location }
