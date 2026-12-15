<#
Sign the exact GitHub release-manifest.json bytes with the publisher's
Windows user key. The launcher embeds only its public modulus.
#>
[CmdletBinding(DefaultParameterSetName='Sign')]
param(
    [Parameter(Mandatory,ParameterSetName='Sign')][string]$ReleaseDirectory,
    [Parameter(Mandatory,ParameterSetName='Init')][switch]$Initialize
)
$ErrorActionPreference = 'Stop'
$pin = Join-Path $PSScriptRoot '../client_patch/installer/UpdateKey.txt'
$provider = [Security.Cryptography.CspParameters]::new(24)
$provider.KeyContainerName = 'BattleAcesResurrection.Launcher.Release.v1'
if ($Initialize) {
    if (Test-Path -LiteralPath $pin) { throw 'The release public key already exists.' }
} else {
    $provider.Flags = [Security.Cryptography.CspProviderFlags]::UseExistingKey
}
$rsa = [Security.Cryptography.RSACryptoServiceProvider]::new(3072,$provider)
try {
    $public = [Convert]::ToBase64String($rsa.ExportParameters($false).Modulus)
    if ($Initialize) {
        $rsa.PersistKeyInCsp = $true
        [IO.File]::WriteAllText($pin, ($public -replace '(.{64})',"`$1`n"), [Text.Encoding]::ASCII)
        Write-Output 'Public key written. The signing key stays in the current Windows user key store.'
        return
    }
    if (([IO.File]::ReadAllText($pin) -replace '\s','') -cne $public) { throw 'Wrong signing key.' }
    $root = (Resolve-Path -LiteralPath $ReleaseDirectory).Path
    $manifest = Join-Path $root 'release-manifest.json'
    $bytes = [IO.File]::ReadAllBytes($manifest)
    $release = [Text.Encoding]::UTF8.GetString($bytes) | ConvertFrom-Json
    $setup = $release.artifacts.setup
    if ($release.schema -ne 1 -or $release.product -cne 'combined' -or
        $release.source.dirty -ne $false -or $release.version -cnotmatch '\A[0-9]+\.[0-9]+\.[0-9]+\z' -or
        $setup.file -cne "BattleAces-Launcher-$($release.version).exe") { throw 'Expected a clean stable launcher manifest.' }
    $file = Join-Path $root $setup.file
    $stream = [IO.File]::OpenRead($file)
    $sha = [Security.Cryptography.SHA256]::Create()
    try {
        $digest = [BitConverter]::ToString($sha.ComputeHash($stream)).Replace('-','').ToLowerInvariant()
        if ($stream.Length -ne $setup.bytes -or $digest -cne $setup.sha256) { throw 'Launcher does not match its manifest.' }
    } finally { $sha.Dispose(); $stream.Dispose() }
    $signature = $rsa.SignData($bytes,'SHA256')
    if (!$rsa.VerifyData($bytes,'SHA256',$signature)) { throw 'Signature verification failed.' }
    [IO.File]::WriteAllBytes("$manifest.sig",$signature)
    Write-Output "Verified and signed $manifest.sig"
} finally {
    $rsa.Dispose()
}
