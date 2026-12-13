param(
    [Parameter(Mandatory=$true)][string]$Installer,
    [Parameter(Mandatory=$true)][ValidatePattern('^\d+\.\d+\.\d+$')][string]$Version,
    [Parameter(Mandatory=$true)][string]$Output,
    [string]$KeyPath = ''
)
$ErrorActionPreference = 'Stop'
if (-not $KeyPath) { $KeyPath = Join-Path $env:LOCALAPPDATA 'MinefoxRelease/update-key.dpapi' }
Add-Type -AssemblyName System.Security
$file = Get-Item -LiteralPath $Installer
$payload = [ordered]@{
    schema = 1
    version = $Version
    url = "https://github.com/7ltq/Minefox/releases/download/v$Version/Minefox-Setup-$Version-windows-x64.exe"
    sha256 = (Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
    size = $file.Length
    expires = [DateTime]::UtcNow.AddDays(30).ToString('o')
}
$bytes = [Text.Encoding]::UTF8.GetBytes(($payload | ConvertTo-Json -Compress))
$private = [Security.Cryptography.ProtectedData]::Unprotect([IO.File]::ReadAllBytes([IO.Path]::GetFullPath($KeyPath)),$null,[Security.Cryptography.DataProtectionScope]::CurrentUser)
$rsa = New-Object Security.Cryptography.RSACryptoServiceProvider
$rsa.PersistKeyInCsp = $false
try {
    $rsa.FromXmlString([Text.Encoding]::UTF8.GetString($private))
    $signature = $rsa.SignData($bytes,[Security.Cryptography.CryptoConfig]::MapNameToOID('SHA256'))
    $envelope = @{payload=[Convert]::ToBase64String($bytes);signature=[Convert]::ToBase64String($signature)} | ConvertTo-Json -Compress
    [IO.File]::WriteAllText([IO.Path]::GetFullPath($Output),$envelope,[Text.UTF8Encoding]::new($false))
} finally {
    [Array]::Clear($private,0,$private.Length)
    $rsa.Dispose()
}
Write-Output "Signed update metadata: $Output"
