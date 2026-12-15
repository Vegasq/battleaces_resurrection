param([string]$Root,[string]$RemoveContainer)
$ErrorActionPreference='Stop'
if ($RemoveContainer) {
    if ($RemoveContainer -cnotmatch '\ABattleAcesUpdateTest\.[0-9a-f]{32}\z') { throw 'Invalid test container' }
    $provider=[Security.Cryptography.CspParameters]::new(24)
    $provider.KeyContainerName=$RemoveContainer
    $provider.Flags=[Security.Cryptography.CspProviderFlags]::UseExistingKey
    $rsa=[Security.Cryptography.RSACryptoServiceProvider]::new($provider)
    $rsa.PersistKeyInCsp=$false
    $rsa.Dispose()
    return
}
$asset=[IO.File]::ReadAllBytes("$Root\BattleAces-Launcher-1.2.3.exe")
$manifest=[IO.File]::ReadAllBytes("$Root\release-manifest.json")
$signature=[IO.File]::ReadAllBytes("$Root\release-manifest.json.sig")
$a=[Reflection.Assembly]::LoadFile("$Root\local\build\Battle Aces Launcher.exe")
$t=$a.GetType('UpdateDownload')
$instance=[Reflection.BindingFlags]'Instance,NonPublic'
$static=[Reflection.BindingFlags]'Static,NonPublic'
function Read-TestUpdate([string]$version){
    [Activator]::CreateInstance($t,$instance,$null,[object[]]@($version,$manifest,$signature),$null)
}
function Assert-Refusal([scriptblock]$Action){
    try { & $Action } catch { return }
    throw 'Unexpected acceptance'
}
$update=Read-TestUpdate '1.2.3'
$verify=$t.GetMethod('Verify',$instance)
function Test-Asset([byte[]]$data){
    $s=[IO.MemoryStream]::new($data)
    try { $verify.Invoke($update,@($s)) } finally { $s.Dispose() }
}
Test-Asset $asset
Assert-Refusal { Read-TestUpdate '1.2.4' }
$signature[0]=$signature[0] -bxor 1
Assert-Refusal { Read-TestUpdate '1.2.3' }
$signature[0]=$signature[0] -bxor 1
$manifest[1]=$manifest[1] -bxor 1
Assert-Refusal { Read-TestUpdate '1.2.3' }
$asset[0]=$asset[0] -bxor 1
Assert-Refusal { Test-Asset $asset }
Assert-Refusal { Test-Asset ([byte[]]@(0,1)) }
$copy=$t.GetMethod('Copy',$static)
function Copy-TestDownload([int]$limit,[bool]$cancel) {
    $s=[IO.MemoryStream]::new($asset)
    $out=[IO.MemoryStream]::new()
    try {
        $copy.Invoke($null,[object[]]@($s,$out,$limit,$null,[Threading.CancellationToken]::new($cancel)))
        if ($out.Length -ne $asset.Length) { throw 'Incomplete read' }
    } finally { $s.Dispose(); $out.Dispose() }
}
Copy-TestDownload 64 $false
Assert-Refusal { Copy-TestDownload 4 $false }
Assert-Refusal { Copy-TestDownload 64 $true }
