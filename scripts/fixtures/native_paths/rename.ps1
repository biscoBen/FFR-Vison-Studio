param([string]$Root)
$ErrorActionPreference='Stop'
foreach ($name in @('Newtonsoft.Json.dll','UAssetAPI.dll')) {[void][Reflection.Assembly]::LoadFrom((Join-Path $Root $name))}
$tool=[Reflection.Assembly]::LoadFrom((Join-Path $Root 'ffr-dt.dll'))
$method=$tool.GetType('Ss6Builder',$true).GetMethod('Rename',[Reflection.BindingFlags]'Static,NonPublic')
if (-not $method) {throw 'Native Ss6Builder.Rename is unavailable'}
$inputData=Get-Content -Raw (Join-Path $Root 'input.json')|ConvertFrom-Json
$listType=$method.GetParameters()[3].ParameterType
function RenameAsset([string]$Source,[bool]$Aliases) {
    $asset=[UAssetAPI.UAsset]::new()
    $field=$asset.GetType().GetField('nameMapIndexList',[Reflection.BindingFlags]'Instance,NonPublic')
    $field.SetValue($asset,[Activator]::CreateInstance($field.FieldType))
    foreach ($value in @($Source,($Source+'_tex'),($Source+'.summon13110'),'/Game/Unrelated/Retained')) {
        [void][UAssetAPI.UnrealTypes.FName]::FromString($asset,$value)
    }
    $asset.FolderName=[UAssetAPI.UnrealTypes.FString]::new($Source)
    $rules=[Activator]::CreateInstance($listType)
    foreach ($pair in $inputData.renames) {
        if (-not $Aliases -and $pair[0] -like '/Game/*') {continue}
        $rules.Add([ValueTuple[string,string]]::new([string]$pair[0],[string]$pair[1]))
    }
    [void]$method.Invoke($null,[object[]]@($asset,[string]$inputData.old,[string]$inputData.target,$rules))
    return $asset
}
$upper=$inputData.old.Replace('Chara/summon/','Chara/Summon/')
$control=RenameAsset $upper $false
if ($control.GetNameMapIndexList()[0].Value -ceq $inputData.target) {throw 'Old prefix control did not reproduce the mismatch'}
foreach ($source in @($inputData.old,$upper)) {
    $asset=RenameAsset $source $true
    $names=$asset.GetNameMapIndexList()
    if ($names[0].Value -cne $inputData.target -or $names[1].Value -cne ($inputData.target+'_tex') -or
        $names[2].Value -cne ($inputData.target+'.CaseFixture') -or $asset.FolderName.Value -cne $inputData.target) {
        throw 'A native source reference was not remapped to the declared generated package'
    }
    if ($names[3].Value -cne '/Game/Unrelated/Retained') {throw 'An unrelated reference changed'}
}
Write-Output 'Native source-prefix aliases passed.'
