param([string]$launcher,[string]$state,[string]$profile)
$ErrorActionPreference='Stop'
if($profile -notmatch '^nativestest_cash07[a-f0-9]{10}$'){throw 'Use synthetic profiles only'}

$exe=[Reflection.Assembly]::LoadFile($launcher)
$installer=$exe.GetType('Installer')
$type=$installer.GetNestedType('InstalledClient','NonPublic')
$client=[Activator]::CreateInstance($type,$true)
$type.GetField('StateDirectory','NonPublic,Instance').SetValue($client,[string]$state)
$type.GetField('Profile','NonPublic,Instance').SetValue($client,$profile)
$installer.GetMethod('FundBlueprints',[Reflection.BindingFlags]'Static,NonPublic').Invoke($null,@($client))
