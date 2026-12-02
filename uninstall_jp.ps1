<#
.SYNOPSIS
    Star Conflict 非公式日本語化パッチ アンインストーラー
.DESCRIPTION
    _jp_mod_backup からオリジナルファイルを復元します。
#>
param(
    [string]$GameDir = ""
)

$ErrorActionPreference = "Stop"

$ScriptRoot = Split-Path -Parent $MyInvocation.MyCommand.Path

function Find-StarConflictDir {
    $localCandidates = @(
        $ScriptRoot,
        (Split-Path -Parent $ScriptRoot),
        (Get-Location).Path
    )
    foreach ($lc in $localCandidates) {
        if ($lc -and (Test-Path (Join-Path $lc "_jp_mod_backup"))) {
            return $lc
        }
    }

    $regPaths = @(
        "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Steam App 212070",
        "HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\Steam App 212070"
    )
    foreach ($rp in $regPaths) {
        if (Test-Path $rp) {
            $loc = (Get-ItemProperty $rp -ErrorAction SilentlyContinue).InstallLocation
            if ($loc -and (Test-Path (Join-Path $loc "_jp_mod_backup"))) {
                return $loc
            }
        }
    }
    $candidates = @(
        "C:\Program Files (x86)\Steam\steamapps\common\star conflict",
        "C:\Program Files\Steam\steamapps\common\star conflict",
        "D:\SteamLibrary\steamapps\common\star conflict",
        "E:\SteamLibrary\steamapps\common\star conflict"
    )
    foreach ($c in $candidates) {
        if (Test-Path (Join-Path $c "_jp_mod_backup")) {
            return $c
        }
    }
    return $null
}

Write-Host "=== Star Conflict 日本語化パッチ アンインストーラー ===" -ForegroundColor Cyan

if (-not $GameDir) {
    $GameDir = Find-StarConflictDir
}
while (-not $GameDir -or -not (Test-Path (Join-Path $GameDir "_jp_mod_backup"))) {
    Write-Host "バックアップフォルダ (_jp_mod_backup) が見つかりませんでした。" -ForegroundColor Yellow
    $GameDir = Read-Host "Star Conflict のフォルダパスを入力してください"
}

$GameDir = (Resolve-Path $GameDir).Path
$BackupDir = (Resolve-Path (Join-Path $GameDir "_jp_mod_backup")).Path
$Files = Get-ChildItem -Path $BackupDir -Recurse -File
foreach ($f in $Files) {
    $rel = $f.FullName.Substring($BackupDir.Length).TrimStart('\')
    $dst = Join-Path $GameDir $rel
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $dst) | Out-Null
    Copy-Item $f.FullName $dst -Force
    Write-Host "復元完了: $rel"
}
$JpUiDir = Join-Path $GameDir "data\ui\locale\japanese"
if (Test-Path $JpUiDir) {
    Remove-Item $JpUiDir -Recurse -Force
    Write-Host "削除完了: data\ui\locale\japanese"
}
$JpFontPak = Join-Path $GameDir "data\fonts_japanese.pak"
if (Test-Path $JpFontPak) {
    Remove-Item $JpFontPak -Force
    Write-Host "削除完了: data\fonts_japanese.pak"
}

Write-Host ""
Write-Host "オリジナルファイルへの復元が完了しました。" -ForegroundColor Green
