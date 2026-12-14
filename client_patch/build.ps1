param([string]$OutputDirectory = '', [string]$CompilerRoot = '', [string]$SdkVersion = '', [string]$CustomMaps = '')
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$buildScriptPath = $PSCommandPath
function Get-HelperBuildSources {
    $result = [ordered]@{}
    $paths = @($buildScriptPath) + @(Get-ChildItem -LiteralPath (Join-Path $PSScriptRoot 'src') -Recurse -File | Where-Object Extension -in @('.cpp','.h','.hpp') | Select-Object -ExpandProperty FullName)
    foreach ($sourcePath in ($paths | Sort-Object)) {
        $relative = $sourcePath.Substring($repo.Length + 1).Replace('\','/')
        $result[$relative] = (Get-FileHash -LiteralPath $sourcePath -Algorithm SHA256).Hash.ToLowerInvariant()
    }
    return $result
}
$buildSourcesBefore = Get-HelperBuildSources
if (-not $OutputDirectory) { $OutputDirectory = Join-Path $repo 'build/helper' }
if (-not $CompilerRoot) {
    $vswhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio/Installer/vswhere.exe'
    if (-not (Test-Path -LiteralPath $vswhere)) { throw 'Install Visual Studio C++ build tools or supply -CompilerRoot.' }
    $installation = & $vswhere -latest -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
    if (-not $installation) { throw 'Visual Studio x64 C++ build tools were not found.' }
    $CompilerRoot = (Get-ChildItem -LiteralPath (Join-Path $installation 'VC/Tools/MSVC') -Directory | Sort-Object Name -Descending | Select-Object -First 1).FullName
}
$sdk = Join-Path ${env:ProgramFiles(x86)} 'Windows Kits/10'
if (-not $SdkVersion) {
    $SdkVersion = (Get-ChildItem -LiteralPath (Join-Path $sdk 'Include') -Directory | Where-Object { Test-Path -LiteralPath (Join-Path $_.FullName 'um/Windows.h') } | Sort-Object Name -Descending | Select-Object -First 1).Name
}
if (-not $SdkVersion) { throw 'Windows SDK headers were not found.' }
$savedInclude = $env:INCLUDE
$savedLib = $env:LIB
New-Item -ItemType Directory -Path $OutputDirectory -Force | Out-Null
$OutputDirectory = (Resolve-Path -LiteralPath $OutputDirectory).Path
$receiptPath = Join-Path $OutputDirectory 'helper-build.json'
if (Test-Path -LiteralPath $receiptPath) { Remove-Item -LiteralPath $receiptPath }
if ($CustomMaps) { $CustomMaps = (Resolve-Path -LiteralPath $CustomMaps).Path }
Push-Location $OutputDirectory
try {
    $env:INCLUDE = "$CompilerRoot/include;$sdk/Include/$SdkVersion/ucrt;$sdk/Include/$SdkVersion/shared;$sdk/Include/$SdkVersion/um"
    $env:LIB = "$CompilerRoot/lib/x64;$sdk/Lib/$SdkVersion/ucrt/x64;$sdk/Lib/$SdkVersion/um/x64"
    & (Join-Path $CompilerRoot 'bin/Hostx64/x64/cl.exe') /nologo /MT /EHsc /O2 /W4 /std:c++17 (Join-Path $PSScriptRoot 'src/command_line_tests.cpp') "/Fe:$OutputDirectory/command_line_tests.exe"
    if ($LASTEXITCODE -ne 0) { throw 'Client argument-parser test build failed.' }
    & (Join-Path $OutputDirectory 'command_line_tests.exe')
    if ($LASTEXITCODE -ne 0) { throw 'Client argument-parser tests failed.' }
    & (Join-Path $CompilerRoot 'bin/Hostx64/x64/cl.exe') /nologo /MT /EHsc /O2 /W4 /std:c++17 (Join-Path $PSScriptRoot 'src/dedicated_wire_tests.cpp') "/Fe:$OutputDirectory/dedicated_wire_tests.exe"
    if ($LASTEXITCODE -ne 0) { throw 'Dedicated wire test build failed.' }
    & (Join-Path $OutputDirectory 'dedicated_wire_tests.exe')
    if ($LASTEXITCODE -ne 0) { throw 'Dedicated wire tests failed.' }
    & (Join-Path $CompilerRoot 'bin/Hostx64/x64/cl.exe') /nologo /MT /EHsc /O2 /W4 /std:c++17 (Join-Path $PSScriptRoot 'src/community_wire_tests.cpp') "/Fe:$OutputDirectory/community_wire_tests.exe"
    if ($LASTEXITCODE -ne 0) { throw 'Community wire test build failed.' }
    & (Join-Path $OutputDirectory 'community_wire_tests.exe')
    if ($LASTEXITCODE -ne 0) { throw 'Community wire tests failed.' }
    & (Join-Path $CompilerRoot 'bin/Hostx64/x64/cl.exe') /nologo /MT /EHsc /O2 /W4 /std:c++17 (Join-Path $PSScriptRoot 'src/public_wire_tests.cpp') "/Fe:$OutputDirectory/public_wire_tests.exe"
    if ($LASTEXITCODE -ne 0) { throw 'Public queue wire test build failed.' }
    & (Join-Path $OutputDirectory 'public_wire_tests.exe')
    if ($LASTEXITCODE -ne 0) { throw 'Public queue wire tests failed.' }
    & (Join-Path $CompilerRoot 'bin/Hostx64/x64/cl.exe') /nologo /MT /EHsc /O2 /W4 /std:c++17 (Join-Path $PSScriptRoot 'src/public_attempt_tests.cpp') "/Fe:$OutputDirectory/public_attempt_tests.exe"
    if ($LASTEXITCODE -ne 0) { throw 'Public attempt test build failed.' }
    & (Join-Path $OutputDirectory 'public_attempt_tests.exe')
    if ($LASTEXITCODE -ne 0) { throw 'Public attempt tests failed.' }
    & (Join-Path $CompilerRoot 'bin/Hostx64/x64/cl.exe') /nologo /MT /EHsc /O2 /W4 /std:c++17 (Join-Path $PSScriptRoot 'src/solo_ai_policy_tests.cpp') "/Fe:$OutputDirectory/solo_ai_policy_tests.exe"
    if ($LASTEXITCODE -ne 0) { throw 'Solo AI policy test build failed.' }
    & (Join-Path $OutputDirectory 'solo_ai_policy_tests.exe')
    if ($LASTEXITCODE -ne 0) { throw 'Solo AI policy tests failed.' }
    & (Join-Path $CompilerRoot 'bin/Hostx64/x64/cl.exe') /nologo /MT /EHsc /O2 /W4 /std:c++17 (Join-Path $PSScriptRoot 'src/ai_ladder_tests.cpp') "/Fe:$OutputDirectory/ai_ladder_tests.exe"
    if ($LASTEXITCODE -ne 0) { throw 'AI ladder test build failed.' }
    & (Join-Path $OutputDirectory 'ai_ladder_tests.exe')
    if ($LASTEXITCODE -ne 0) { throw 'AI ladder tests failed.' }
    & (Join-Path $CompilerRoot 'bin/Hostx64/x64/cl.exe') /nologo /MT /EHsc /O2 /W4 /std:c++17 (Join-Path $PSScriptRoot 'src/community_transport_tests.cpp') "/Fe:$OutputDirectory/community_transport_tests.exe"
    if ($LASTEXITCODE -ne 0) { throw 'Community session test build failed.' }
    & (Join-Path $OutputDirectory 'community_transport_tests.exe')
    if ($LASTEXITCODE -ne 0) { throw 'Community session tests failed.' }
    & (Join-Path $CompilerRoot 'bin/Hostx64/x64/cl.exe') /nologo /MT /EHsc /O2 /W4 /std:c++17 (Join-Path $PSScriptRoot 'src/match_loading_state_tests.cpp') "/Fe:$OutputDirectory/match_loading_state_tests.exe"
    if ($LASTEXITCODE -ne 0) { throw 'Match loading state test build failed.' }
    & (Join-Path $OutputDirectory 'match_loading_state_tests.exe')
    if ($LASTEXITCODE -ne 0) { throw 'Match loading state tests failed.' }
    & (Join-Path $CompilerRoot 'bin/Hostx64/x64/cl.exe') /nologo /MT /EHsc /O2 /W4 /std:c++17 (Join-Path $PSScriptRoot 'src/intro_loading_tests.cpp') "/Fe:$OutputDirectory/intro_loading_tests.exe"
    if ($LASTEXITCODE -ne 0) { throw 'Intro loading test build failed.' }
    & (Join-Path $OutputDirectory 'intro_loading_tests.exe')
    if ($LASTEXITCODE -ne 0) { throw 'Intro loading tests failed.' }
    & (Join-Path $CompilerRoot 'bin/Hostx64/x64/cl.exe') /nologo /MT /EHsc /O2 /W4 /std:c++17 (Join-Path $PSScriptRoot 'src/client_compatibility_tests.cpp') "/Fe:$OutputDirectory/client_compatibility_tests.exe"
    if ($LASTEXITCODE -ne 0) { throw 'Client compatibility test build failed.' }
    & (Join-Path $OutputDirectory 'client_compatibility_tests.exe')
    if ($LASTEXITCODE -ne 0) { throw 'Client compatibility tests failed.' }
    & (Join-Path $CompilerRoot 'bin/Hostx64/x64/cl.exe') /nologo /MT /EHsc /O2 /W4 /std:c++17 (Join-Path $PSScriptRoot 'src/client_status_tests.cpp') "/Fe:$OutputDirectory/client_status_tests.exe"
    if ($LASTEXITCODE -ne 0) { throw 'Client build/endpoint metadata test build failed.' }
    & (Join-Path $OutputDirectory 'client_status_tests.exe')
    if ($LASTEXITCODE -ne 0) { throw 'Client build/endpoint metadata tests failed.' }
    & (Join-Path $CompilerRoot 'bin/Hostx64/x64/cl.exe') /nologo /MT /EHsc /O2 /W4 /std:c++17 (Join-Path $PSScriptRoot 'src/online_frame_clock_tests.cpp') "/Fe:$OutputDirectory/online_frame_clock_tests.exe"
    if ($LASTEXITCODE -ne 0) { throw 'Online frame clock test build failed.' }
    & (Join-Path $OutputDirectory 'online_frame_clock_tests.exe')
    if ($LASTEXITCODE -ne 0) { throw 'Online frame clock tests failed.' }
    & (Join-Path $CompilerRoot 'bin/Hostx64/x64/cl.exe') /nologo /MT /EHsc /O2 /W4 /std:c++17 (Join-Path $PSScriptRoot 'src/original_command_scheduling_tests.cpp') "/Fe:$OutputDirectory/original_command_scheduling_tests.exe"
    if ($LASTEXITCODE -ne 0) { throw 'Original command scheduling test build failed.' }
    & (Join-Path $OutputDirectory 'original_command_scheduling_tests.exe')
    if ($LASTEXITCODE -ne 0) { throw 'Original command scheduling tests failed.' }
    & (Join-Path $CompilerRoot 'bin/Hostx64/x64/cl.exe') /nologo /MT /EHsc /O2 /W4 /std:c++17 (Join-Path $PSScriptRoot 'src/replay_update_policy_tests.cpp') "/Fe:$OutputDirectory/replay_update_policy_tests.exe"
    if ($LASTEXITCODE -ne 0) { throw 'Replay update policy test build failed.' }
    & (Join-Path $OutputDirectory 'replay_update_policy_tests.exe')
    if ($LASTEXITCODE -ne 0) { throw 'Replay update policy tests failed.' }
    & (Join-Path $CompilerRoot 'bin/Hostx64/x64/cl.exe') /nologo /MT /EHsc /O2 /W4 /std:c++17 (Join-Path $PSScriptRoot 'src/telemetry_sampling_tests.cpp') "/Fe:$OutputDirectory/telemetry_sampling_tests.exe"
    if ($LASTEXITCODE -ne 0) { throw 'Telemetry sampling test build failed.' }
    & (Join-Path $OutputDirectory 'telemetry_sampling_tests.exe')
    if ($LASTEXITCODE -ne 0) { throw 'Telemetry sampling tests failed.' }
    & (Join-Path $CompilerRoot 'bin/Hostx64/x64/cl.exe') /nologo /MT /EHsc /O2 /W4 /std:c++17 (Join-Path $PSScriptRoot 'src/cosmetics_state_tests.cpp') "/Fe:$OutputDirectory/cosmetics_state_tests.exe"
    if ($LASTEXITCODE -ne 0) { throw 'Cosmetic state test build failed.' }
    & (Join-Path $OutputDirectory 'cosmetics_state_tests.exe')
    if ($LASTEXITCODE -ne 0) { throw 'Cosmetic state tests failed.' }
    & (Join-Path $CompilerRoot 'bin/Hostx64/x64/cl.exe') /nologo /MT /EHsc /O2 /W4 /std:c++17 (Join-Path $PSScriptRoot 'src/native_settings_tests.cpp') "/Fe:$OutputDirectory/native_settings_tests.exe"
    if ($LASTEXITCODE -ne 0) { throw 'Native settings path test build failed.' }
    & (Join-Path $OutputDirectory 'native_settings_tests.exe')
    if ($LASTEXITCODE -ne 0) { throw 'Native settings path tests failed.' }
    & (Join-Path $CompilerRoot 'bin/Hostx64/x64/cl.exe') /nologo /MT /EHsc /O2 /W4 /std:c++17 (Join-Path $PSScriptRoot 'src/native_settings_atomic_tests.cpp') "/Fe:$OutputDirectory/native_settings_atomic_tests.exe" /link advapi32.lib
    if ($LASTEXITCODE -ne 0) { throw 'Native settings atomic-write test build failed.' }
    & (Join-Path $OutputDirectory 'native_settings_atomic_tests.exe')
    if ($LASTEXITCODE -ne 0) { throw 'Native settings atomic-write tests failed.' }
    & (Join-Path $CompilerRoot 'bin/Hostx64/x64/cl.exe') /nologo /MT /EHsc /O2 /W4 /std:c++17 (Join-Path $PSScriptRoot 'src/native_quit_gate_tests.cpp') "/Fe:$OutputDirectory/native_quit_gate_tests.exe"
    if ($LASTEXITCODE -ne 0) { throw 'Native diagnostic gate wait test build failed.' }
    & (Join-Path $OutputDirectory 'native_quit_gate_tests.exe')
    if ($LASTEXITCODE -ne 0) { throw 'Native diagnostic gate wait tests failed.' }
    & (Join-Path $CompilerRoot 'bin/Hostx64/x64/cl.exe') /nologo /MT /EHsc /O2 /W4 /std:c++17 (Join-Path $PSScriptRoot 'src/profile_edit_policy_tests.cpp') "/Fe:$OutputDirectory/profile_edit_policy_tests.exe"
    if ($LASTEXITCODE -ne 0) { throw 'Profile edit diagnostic policy test build failed.' }
    & (Join-Path $OutputDirectory 'profile_edit_policy_tests.exe')
    if ($LASTEXITCODE -ne 0) { throw 'Profile edit diagnostic policy tests failed.' }
    & (Join-Path $CompilerRoot 'bin/Hostx64/x64/cl.exe') /nologo /MT /EHsc /O2 /W4 /std:c++17 (Join-Path $PSScriptRoot 'src/webview_probe_policy_tests.cpp') "/Fe:$OutputDirectory/webview_probe_policy_tests.exe"
    if ($LASTEXITCODE -ne 0) { throw 'WebView diagnostic policy test build failed.' }
    & (Join-Path $OutputDirectory 'webview_probe_policy_tests.exe')
    if ($LASTEXITCODE -ne 0) { throw 'WebView diagnostic policy tests failed.' }
    & (Join-Path $CompilerRoot 'bin/Hostx64/x64/cl.exe') /nologo /MT /EHsc /O2 /W4 /std:c++17 (Join-Path $PSScriptRoot 'src/secure_bridge_probe.cpp') "/Fe:$OutputDirectory/secure_bridge_probe.exe" /link ws2_32.lib
    if ($LASTEXITCODE -ne 0) { throw 'Native secure transport probe build failed.' }
    & (Join-Path $CompilerRoot 'bin/Hostx64/x64/cl.exe') /nologo /MT /EHsc /O2 /W4 /std:c++17 (Join-Path $PSScriptRoot 'src/practice_terrain_tests.cpp') "/Fe:$OutputDirectory/practice_terrain_tests.exe"
    if ($LASTEXITCODE -ne 0) { throw 'Practice terrain test build failed.' }
    & (Join-Path $OutputDirectory 'practice_terrain_tests.exe')
    if ($LASTEXITCODE -ne 0) { throw 'Practice terrain tests failed.' }
    $mapResources = @()
    if ($CustomMaps) {
        # Embed the approved terrain, scenery and four Try Deck start actions.
        $hashes = @('08a2314dfdb8350471809add4099f31562fa83fe5868ce9eca7a04039cb35bde',
                    'ef0c5f40d1ce30624c9693dfc928f8ef0b9c815285d5d3fe865b2f7979926dbb')
        $entries = foreach ($id in 1,2) {
            $leaf = "map-$id.bin"
            Copy-Item -LiteralPath (Join-Path $CustomMaps $leaf) -Destination $leaf -Force
            if ((Get-FileHash -LiteralPath $leaf).Hash -ne $hashes[$id-1]) { throw "Wrong $leaf revision" }
            '{0} RCDATA "map-{1}.lzms"' -f (200+$id),$id
            '{0} RCDATA "map-{1}.sites"' -f (230+$id),$id
            '{0} RCDATA "map-{1}.points"' -f (220+$id),$id
            '{0} RCDATA "map-{1}.starts"' -f (210+$id),$id
        }
        & python (Join-Path $repo 'tools/compress_custom_maps.py') $CustomMaps
        if ($LASTEXITCODE -ne 0) { throw 'Custom map compression failed.' }
        Set-Content -LiteralPath custom-maps.rc -Encoding ascii -Value $entries
        & (Join-Path $sdk "bin/$SdkVersion/x64/rc.exe") /nologo custom-maps.rc
        if ($LASTEXITCODE -ne 0) { throw 'Custom map resource build failed.' }
        $mapResources = @('custom-maps.res','/DBA_CUSTOM_MAPS')
    }
    # Prefer compact code for the client DLL with embedded maps (8 MiB launcher limit).
    & (Join-Path $CompilerRoot 'bin/Hostx64/x64/cl.exe') /nologo /LD /MT /EHsc /O2 /Os /W4 /std:c++17 (Join-Path $PSScriptRoot 'src/offline_client.cpp') @mapResources /link "/OUT:$OutputDirectory/BattleAcesOffline.dll" kernel32.lib ws2_32.lib bcrypt.lib advapi32.lib user32.lib comdlg32.lib
    if ($LASTEXITCODE -ne 0) { throw 'Client helper build failed.' }
    if ((Get-Item "$OutputDirectory/BattleAcesOffline.dll").Length -gt 8MB) { throw 'Helper exceeds the launcher size limit.' }
} finally {
    $env:INCLUDE = $savedInclude
    $env:LIB = $savedLib
    Pop-Location
}
$buildSourcesAfter = Get-HelperBuildSources
if (($buildSourcesBefore | ConvertTo-Json -Compress) -cne ($buildSourcesAfter | ConvertTo-Json -Compress)) {
    throw 'Helper sources changed during the build; no build receipt was written.'
}
$compilerPath = Join-Path $CompilerRoot 'bin/Hostx64/x64/cl.exe'
$receipt = [ordered]@{
    schema = 1
    helper_sha256 = (Get-FileHash -LiteralPath (Join-Path $OutputDirectory 'BattleAcesOffline.dll') -Algorithm SHA256).Hash.ToLowerInvariant()
    source_sha256 = $buildSourcesBefore
    sources_unchanged_during_build = $true
    compiler_path = $compilerPath
    compiler_sha256 = (Get-FileHash -LiteralPath $compilerPath -Algorithm SHA256).Hash.ToLowerInvariant()
    sdk_version = $SdkVersion
}
[IO.File]::WriteAllText($receiptPath, (($receipt | ConvertTo-Json -Depth 5) + [Environment]::NewLine), [Text.UTF8Encoding]::new($false))
Write-Output (Join-Path $OutputDirectory 'BattleAcesOffline.dll')
