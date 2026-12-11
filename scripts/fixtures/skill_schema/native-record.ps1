param([string]$Root)
$ErrorActionPreference='Stop'
foreach ($name in @('Newtonsoft.Json.dll','ZstdSharp.dll','UAssetAPI.dll')) {[void][Reflection.Assembly]::LoadFrom((Join-Path $Root $name))}
$map=[UAssetAPI.Unversioned.Usmap]::new((Join-Path $Root 'Mappings-fixed.usmap'))
if ($map.FailedExtensions.Count) {throw 'Mappings metadata did not decode'}
$schema=$map.Schemas['SKILL_ASSET_DATA']
if ($schema.PropCount -ne 7 -or $schema.Properties[5].Name -cne 'bChangeNearClipPlane' -or $schema.Properties[6].Name -cne 'NearClipPlane') {throw 'Camera fields were not shifted correctly'}
$asset=[UAssetAPI.UAsset]::new();$asset.SetEngineVersion([UAssetAPI.UnrealTypes.EngineVersion]::VER_UE5_6)
$asset.Mappings=$map
$asset.PackageFlags=[UAssetAPI.UnrealTypes.EPackageFlags]::PKG_UnversionedProperties
$field=$asset.GetType().GetField('nameMapIndexList',[Reflection.BindingFlags]'Instance,NonPublic')
$field.SetValue($asset,[Activator]::CreateInstance($field.FieldType))
$asset.Imports=[Collections.Generic.List[UAssetAPI.Import]]::new()
$asset.Exports=[Collections.Generic.List[UAssetAPI.ExportTypes.Export]]::new()
function Name([string]$Value) {return [UAssetAPI.UnrealTypes.FName]::FromString($asset,$Value)}
$row=[UAssetAPI.PropertyTypes.Structs.StructPropertyData]::new((Name 'StudioFixture'))
$row.StructType=[UAssetAPI.UnrealTypes.FName]::DefineDummy($asset,'SKILL_ASSET_DATA')
$row.Value=[Collections.Generic.List[UAssetAPI.PropertyTypes.Objects.PropertyData]]::new()
$id=[UAssetAPI.PropertyTypes.Objects.IntPropertyData]::new((Name 'ID'));$id.Value=900001;$row.Value.Add($id)
foreach ($n in @('LevelSequence','soundSequence','_StudioPreservedSkillSequence3','_StudioPreservedSkillSound4')) {
    $prop=[UAssetAPI.PropertyTypes.Objects.SoftObjectPropertyData]::new((Name $n))
    $prop.Value=[UAssetAPI.PropertyTypes.Objects.FSoftObjectPath]::new((Name ('/Game/StudioFixture/'+$n)),(Name $n),$null)
    $row.Value.Add($prop)
}
$flag=[UAssetAPI.PropertyTypes.Objects.BoolPropertyData]::new((Name 'bChangeNearClipPlane'));$flag.Value=$true;$row.Value.Add($flag)
$clip=[UAssetAPI.PropertyTypes.Objects.FloatPropertyData]::new((Name 'NearClipPlane'));$clip.Value=2.5;$row.Value.Add($clip)
$ancestry=$asset.GetType().Assembly.GetTypes()|Where-Object{$_.Name -eq 'AncestryInfo'}|Select-Object -First 1
$row.ResolveAncestries($asset,[Activator]::CreateInstance($ancestry))
$stream=[IO.MemoryStream]::new();$writer=[UAssetAPI.AssetBinaryWriter]::new($stream,$asset)
[void]$row.Write($writer,$false)
Write-Output ('Synthetic record bytes: '+$stream.Length)
$bytes=$stream.ToArray();$stream.Position=0
$reader=[UAssetAPI.AssetBinaryReader]::new($stream,$asset)
$decoded=[UAssetAPI.PropertyTypes.Structs.StructPropertyData]::new((Name 'StudioFixture'))
$decoded.StructType=$row.StructType
$decoded.ResolveAncestries($asset,[Activator]::CreateInstance($ancestry))
$decoded.Read($reader,$false,1)
Write-Output ('Read properties: '+$decoded.Value.Count+'; bytes consumed: '+$stream.Position)
if ($decoded.Value.Count -ne 7 -or $stream.Position -ne $bytes.Length) {throw 'Synthetic row read mismatch'}
$values=@{};foreach ($p in $decoded.Value) {$values[$p.Name.ToString()]=$p}
if ($values['ID'].Value -ne 900001 -or -not $values['bChangeNearClipPlane'].Value -or $values['NearClipPlane'].Value -ne 2.5) {throw 'Native scalar fields changed'}
foreach ($n in @('LevelSequence','soundSequence','_StudioPreservedSkillSequence3','_StudioPreservedSkillSound4')) {
    if ($values[$n].Value.AssetPath.PackageName.ToString() -cne ('/Game/StudioFixture/'+$n)) {throw 'Native source reference changed'}
}
$again=[IO.MemoryStream]::new();$writer2=[UAssetAPI.AssetBinaryWriter]::new($again,$asset)
[void]$decoded.Write($writer2,$false)
if ([Convert]::ToBase64String($again.ToArray()) -cne [Convert]::ToBase64String($bytes)) {throw 'Native record binary roundtrip differs'}
$old=[UAssetAPI.Unversioned.Usmap]::new((Join-Path $Root 'Mappings.usmap'));$asset.Mappings=$old
$stream.Position=0;$legacy=[UAssetAPI.PropertyTypes.Structs.StructPropertyData]::new((Name 'StudioFixture'))
$legacy.StructType=$row.StructType;$legacy.ResolveAncestries($asset,[Activator]::CreateInstance($ancestry))
$failed=$false
try {[void]$legacy.Read($reader,$false,1)}
catch {
    $e=$_.Exception;while($e.InnerException){$e=$e.InnerException}
    if ($e.Message -notmatch 'schema index 5') {throw}
    $failed=$true
}
if (-not $failed) {throw 'Old mapping regression control did not fail'}
Write-Output 'Seven-field native skill record passed.'
