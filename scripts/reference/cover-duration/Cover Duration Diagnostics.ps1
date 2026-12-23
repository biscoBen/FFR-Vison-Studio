# Windows PowerShell 5.1. Installs only its own F8-only, read-only cover duration observer.
[CmdletBinding()]
param([ValidateSet('Install','Collect','Disable')][string]$Action = 'Install',
      [string]$GamePath, [string]$OutputRoot, [switch]$NoPrompt)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 2.0
$modName = 'FFRStudioCoverDurationTrace'
$owner = 'FFR Studio read-only cover duration observer v1'
function Plain([string]$Path) {
    $part = [IO.Path]::GetFullPath($Path)
    while ($part) {
        if ((Test-Path -LiteralPath $part) -and
            ((Get-Item -LiteralPath $part -Force).Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            throw ('Preserving linked path: ' + $part)
        }
        $parent = [IO.Path]::GetDirectoryName($part)
        if ($part -eq $parent) { break }; $part = $parent
    }
}
function Find-Game([string]$Path) {
    if (-not $Path) { return $null }
    $Path = $Path.Trim().Trim('"')
    if ((Split-Path -Leaf $Path) -match '(?i)\bDEMO\b') { return $null }
    # Join-Path resolves its provider drive even without -Resolve. A PC without
    # D: must be allowed to continue to G: (and vice versa).
    if (Test-Path -LiteralPath ([IO.Path]::Combine($Path,'FFRS/Binaries/Win64')) -PathType Container -ErrorAction SilentlyContinue) {
        return [IO.Path]::GetFullPath((Resolve-Path -LiteralPath $Path).Path)
    }
    return $null
}
function Check-Owned([string]$Folder) {
    Plain $Folder
    if (-not (Test-Path -LiteralPath $Folder)) { return }
    $marker = Join-Path $Folder 'observer.json'; Plain $marker
    if (-not (Test-Path -LiteralPath $marker -PathType Leaf)) { throw 'Preserving an unknown observer folder.' }
    $record = Get-Content -LiteralPath $marker -Raw | ConvertFrom-Json
    if ($record.owner -ne $owner -or $record.schema -ne 1) { throw 'Preserving an unknown observer ownership record.' }
    foreach ($rel in @('Scripts/main.lua','enabled.txt')) {
        $path = Join-Path $Folder $rel; Plain $path
        if (-not (Test-Path -LiteralPath $path)) { continue }
        $expected = if ($rel -eq 'enabled.txt') {
            'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855'
        } else { [string]$record.scriptSha256 }
        if ((Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash -ne $expected) {
            throw ('Preserving an edited observer file: ' + $path)
        }
    }
}
function Copy-Shared([string]$Source, [string]$Target, [long]$TailBytes = 0) {
    $reader = $null; $writer = $null
    try {
        $reader = [IO.File]::Open($Source,'Open','Read',([IO.FileShare]::ReadWrite -bor [IO.FileShare]::Delete))
        if ($TailBytes -gt 0 -and $reader.Length -gt $TailBytes) { [void]$reader.Seek(-$TailBytes,'End') }
        $writer = [IO.File]::Create($Target); $reader.CopyTo($writer)
    } finally {
        if ($writer) { $writer.Dispose() }; if ($reader) { $reader.Dispose() }
    }
}
try {
    $game = Find-Game $GamePath
    if ($GamePath -and -not $game) { throw 'The full-game folder must contain FFRS\Binaries\Win64.' }
    if (-not $game) {
        foreach ($drive in @('D','G','C','E','F')) {
            $game = Find-Game ($drive + ':\Steam\steamapps\common\FINAL FANTASY RESONANCE')
            if ($game) { break }
        }
    }
    if (-not $NoPrompt) {
        $entered = Read-Host ('Full Resonance folder (Enter for ' + $game + ')')
        if ($entered) { $game = Find-Game $entered }
    }
    if (-not $game) { throw 'Select the full game folder, or pass -GamePath.' }
    $binary = Join-Path $game 'FFRS/Binaries/Win64'
    $folder = Join-Path $binary ('ue4ss/Mods/' + $modName)
    if ($Action -ne 'Collect') {
        foreach ($name in @('FFRS-Win64-Shipping','FFRS')) {
            if (Get-Process -Name $name -ErrorAction SilentlyContinue) { throw 'Close Resonance before installing or disabling the observer.' }
        }
        Check-Owned $folder
        $enabled = Join-Path $folder 'enabled.txt'
        if ($Action -eq 'Disable') {
            if (Test-Path -LiteralPath $enabled) { Remove-Item -LiteralPath $enabled }
            Write-Host 'Cover duration observer disabled. Studio is unchanged.' -ForegroundColor Green
            return
        }
        if (-not (Test-Path -LiteralPath (Join-Path $binary 'ue4ss/UE4SS.dll') -PathType Leaf)) {
            throw 'Existing UE4SS was not found; this helper does not install or replace a loader.'
        }
        $source = Join-Path $PSScriptRoot 'main.lua'
        $sourceHash = (Get-FileHash -LiteralPath $source -Algorithm SHA256).Hash
        [void][IO.Directory]::CreateDirectory((Join-Path $folder 'Scripts'))
        if (Test-Path -LiteralPath $enabled) { Remove-Item -LiteralPath $enabled }
        Copy-Item -LiteralPath $source -Destination (Join-Path $folder 'Scripts/main.lua') -Force
        [pscustomobject]@{schema=1;owner=$owner;scriptSha256=$sourceHash} | ConvertTo-Json |
            Set-Content -LiteralPath (Join-Path $folder 'observer.json') -Encoding UTF8
        [IO.File]::WriteAllText($enabled,'')
        Write-Host 'Installed F8-only cover duration observer. No Studio rebuild is needed.' -ForegroundColor Green
        Write-Host 'Reader 2: with both bonuses equipped, press F8 before Multi-Cover, at the next command menu, then at the caster''s next turn.'
        Write-Host 'Run Collect Cover Duration.cmd before restarting; afterward close the game and run Disable Cover Duration.cmd.'
        return
    }
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    if (-not $OutputRoot) { $OutputRoot = Join-Path $env:USERPROFILE 'Downloads/FFR Mod' }
    $OutputRoot = [IO.Path]::GetFullPath($OutputRoot); Plain $OutputRoot
    if ($OutputRoot -eq $game -or $OutputRoot.StartsWith($game.TrimEnd('\','/') + [IO.Path]::DirectorySeparatorChar,[StringComparison]::OrdinalIgnoreCase)) {
        throw 'Choose an output folder outside the game.'
    }
    $tag = 'Cover-Duration-Diagnostics-' + (Get-Date -Format 'yyyyMMdd-HHmmss') + '-' + [Guid]::NewGuid().ToString('N').Substring(0,6)
    $root = Join-Path $OutputRoot $tag; [void][IO.Directory]::CreateDirectory($root)
    $lines = @(); $errors = @(); $files = @()
    foreach ($rel in @('ue4ss/UE4SS.log','UE4SS.log')) {
        $path = Join-Path $binary $rel
        if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { continue }
        $temporary = Join-Path $root 'tail.tmp'
        try {
            Copy-Shared $path $temporary 16MB
            $lines += @(Get-Content -LiteralPath $temporary | Where-Object {
                $_ -match '\[FFR Cover Duration\]|FFRStudioCoverDurationTrace|PANIC:|Error executing script|Failed to execute main script'
            })
        } catch { $errors += $rel + ': ' + $_.Exception.Message }
        finally { if (Test-Path -LiteralPath $temporary) { Remove-Item -LiteralPath $temporary } }
    }
    $lines | Set-Content -LiteralPath (Join-Path $root 'cover-duration.txt') -Encoding UTF8
    foreach ($rel in @('ue4ss/UE4SS.dll','ue4ss/Mods/FFRStudioCoverDurationTrace/observer.json',
        'ue4ss/Mods/FFRStudioCoverDurationTrace/enabled.txt','ue4ss/Mods/FFRStudioCoverDurationTrace/Scripts/main.lua')) {
        $path = Join-Path $binary $rel
        $r = [ordered]@{path=$rel;exists=(Test-Path -LiteralPath $path -PathType Leaf)}
        if ($r.exists) { $r['sha256'] = (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash }
        $files += [pscustomobject]$r
    }
    $readerReady = @($lines | Where-Object { $_ -match '\[FFR Cover Duration\] READY \| reader=2' }).Count -gt 0
    $captures = @($lines | Where-Object { $_ -match '\[FFR Cover Duration\] CAPTURE \| number=' }).Count
    $summaries = @($lines | ForEach-Object {
        $match = [regex]::Match($_,'CAPTURE_END \| number=(\d+).*?effects=(\d+).*?lifetimeReads=(\d+).*?reader=2')
        if ($match.Success) {
            [pscustomobject]@{capture=[int]$match.Groups[1].Value;effects=[int]$match.Groups[2].Value;
                lifetimeReads=[int]$match.Groups[3].Value}
        }
    })
    $liveCaptures = @($summaries | Where-Object { $_.lifetimeReads -gt 0 }).Count
    $readFailures = @($lines | Where-Object { $_ -match '\[FFR Cover Duration\] (UNAVAILABLE|SIGNATURE_MISMATCH|QUEUE_UNAVAILABLE) \|' }).Count
    $observerWarnings = @()
    if (-not $readerReady) { $observerWarnings += 'Reader 2 readiness was not recorded.' }
    if ($liveCaptures -eq 0) { $observerWarnings += 'No live duration values were captured; send this ZIP for diagnosis before repeating the battle.' }
    if ($readFailures -gt 0) { $observerWarnings += ('Observer read failures: ' + $readFailures) }
    [pscustomobject]@{schema=1;collectedUtc=[DateTime]::UtcNow.ToString('o');game=$game;files=$files;
        errors=$errors;traceLines=$lines.Count;f8Only=$true;gameplayModified=$false;logTailLimitBytes=16MB;
        collectorRevision=2;reader2Ready=$readerReady;captures=$captures;liveDurationCaptures=$liveCaptures;
        snapshotSummaries=$summaries;observerReadFailures=$readFailures;observerWarnings=$observerWarnings} |
        ConvertTo-Json -Depth 8 | Set-Content -LiteralPath (Join-Path $root 'report.json') -Encoding UTF8
    $zip = $root + '.zip'; [IO.Compression.ZipFile]::CreateFromDirectory($root,$zip)
    Write-Host ('Snapshots: ' + $captures + '; with live duration values: ' + $liveCaptures)
    foreach ($warning in $observerWarnings) { Write-Host $warning -ForegroundColor Yellow }
    Write-Host ('Send this ZIP: ' + $zip) -ForegroundColor Green
    Write-Output $zip
} catch {
    Write-Host ('ERROR: ' + $_.Exception.Message) -ForegroundColor Red
    exit 1
}
