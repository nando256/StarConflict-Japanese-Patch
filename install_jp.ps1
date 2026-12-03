<#
.SYNOPSIS
    Star Conflict 非公式日本語化パッチ インストーラー
.DESCRIPTION
    ローカル環境の Star Conflict を自動検出し、オリジナルファイルのバックアップを作成した上で、
    日本語フォント生成および日本語テキストの注入を行います。
#>
param(
    [string]$GameDir = ""
)

$ErrorActionPreference = "Stop"
$ScriptRoot = Split-Path -Parent $MyInvocation.MyCommand.Path

function Find-StarConflictDir {
    # 0. スクリプト配置先（または親フォルダ）が Star Conflict フォルダ内の場合を最優先
    $localCandidates = @(
        $ScriptRoot,
        (Split-Path -Parent $ScriptRoot),
        (Get-Location).Path
    )
    foreach ($lc in $localCandidates) {
        if ($lc -and (Test-Path (Join-Path $lc "data\strings.pak"))) {
            return $lc
        }
    }

    # 1. Steam App 212070 レジストリ
    $regPaths = @(
        "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Steam App 212070",
        "HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\Steam App 212070"
    )
    foreach ($rp in $regPaths) {
        if (Test-Path $rp) {
            $loc = (Get-ItemProperty $rp -ErrorAction SilentlyContinue).InstallLocation
            if ($loc -and (Test-Path (Join-Path $loc "data\strings.pak"))) {
                return $loc
            }
        }
    }

    # 2. Steam インストールパス + libraryfolders.vdf
    $steamPath = (Get-ItemProperty "HKCU:\Software\Valve\Steam" -ErrorAction SilentlyContinue).SteamPath
    if (-not $steamPath) {
        $steamPath = (Get-ItemProperty "HKLM:\SOFTWARE\WOW6432Node\Valve\Steam" -ErrorAction SilentlyContinue).InstallPath
    }
    $candidates = @()
    if ($steamPath) {
        $candidates += Join-Path $steamPath "steamapps\common\star conflict"
        $vdf = Join-Path $steamPath "steamapps\libraryfolders.vdf"
        if (Test-Path $vdf) {
            $matches = Select-String -Path $vdf -Pattern '"path"\s+"([^"]+)"' -AllMatches
            foreach ($m in $matches.Matches) {
                $lib = $m.Groups[1].Value -replace '\\\\', '\'
                $candidates += Join-Path $lib "steamapps\common\star conflict"
            }
        }
    }

    # 3. 一般的なパス
    $candidates += @(
        "C:\Program Files (x86)\Steam\steamapps\common\star conflict",
        "C:\Program Files\Steam\steamapps\common\star conflict",
        "D:\SteamLibrary\steamapps\common\star conflict",
        "E:\SteamLibrary\steamapps\common\star conflict"
    )

    foreach ($c in $candidates) {
        if ($c -and (Test-Path (Join-Path $c "data\strings.pak"))) {
            return $c
        }
    }
    return $null
}

function Find-PythonExe {
    # 0. 同梱された埋め込み版 Python (スタンドアロン配布ZIP) を最優先
    $bundledPy = Join-Path $ScriptRoot "python\python.exe"
    if (Test-Path $bundledPy) {
        return $bundledPy
    }

    $cmds = @("python3.14", "python3.13", "python3.12", "python3.11", "python3.10", "python3", "python", "py")
    foreach ($c in $cmds) {
        $found = Get-Command $c -ErrorAction SilentlyContinue
        if ($found) {
            try {
                $ver = & $found.Source -c "import sys; print(f'{sys.version_info[0]}.{sys.version_info[1]}')" 2>$null
                if ($LASTEXITCODE -eq 0 -and $ver -match '^3\.(\d+)$' -and [int]$Matches[1] -ge 10) {
                    return $found.Source
                }
            } catch {}
        }
    }
    $searchDirs = @(
        "$env:USERPROFILE\.local\bin\python*.exe",
        "$env:LOCALAPPDATA\Programs\Python\Python*\python.exe",
        "C:\Program Files\Python3*\python.exe",
        "C:\Python3*\python.exe"
    )
    foreach ($pat in $searchDirs) {
        $hit = Get-ChildItem $pat -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($hit) { return $hit.FullName }
    }
    return $null
}

Write-Host "=== Star Conflict 非公式日本語化パッチ インストーラー ===" -ForegroundColor Cyan

if (-not $GameDir) {
    $GameDir = Find-StarConflictDir
}
while (-not $GameDir -or -not (Test-Path (Join-Path $GameDir "data\strings.pak"))) {
    Write-Host "Star Conflict のインストールフォルダが自動検出できませんでした。" -ForegroundColor Yellow
    $GameDir = Read-Host "Star Conflict のフォルダパスを入力してください (例: C:\Program Files (x86)\Steam\steamapps\common\star conflict)"
}
Write-Host "対象フォルダ: $GameDir" -ForegroundColor Green

$PythonExe = Find-PythonExe
if (-not $PythonExe) {
    Write-Host "エラー: Python 3 が見つかりませんでした。Python 3.10以降をインストールしてから再実行してください。" -ForegroundColor Red
    exit 1
}
Write-Host "使用Python: $PythonExe"

# バックアップ作成 (初回のみ、既存バックアップは上書きしない)
$BackupDir = Join-Path $GameDir "_jp_mod_backup"
New-Item -ItemType Directory -Force -Path $BackupDir | Out-Null
$Targets = @(
    "data\strings.pak",
    "data\fonts.pak",
    "data\fonts_chinese.pak",
    "data\gamedata\locale.lua",
    "data\gamedata\locale_default.lua",
    "data\ui\uiresources.txt"
)
foreach ($rel in $Targets) {
    $src = Join-Path $GameDir $rel
    $dst = Join-Path $BackupDir $rel
    if ((Test-Path $src) -and -not (Test-Path $dst)) {
        New-Item -ItemType Directory -Force -Path (Split-Path -Parent $dst) | Out-Null
        Copy-Item $src $dst
        Write-Host "バックアップ作成: $rel"
    }
}

# 一時作業フォルダ
$WorkDir = Join-Path $env:TEMP ("sc_jp_patch_" + [guid]::NewGuid().ToString("N").Substring(0, 8))
New-Item -ItemType Directory -Force -Path $WorkDir | Out-Null

try {
    $StringsExtract = Join-Path $WorkDir "strings_ext"
    Write-Host "[1/4] 元の strings.pak を展開中..."
    & $PythonExe (Join-Path $ScriptRoot "scripts\tpak_tool.py") unpack (Join-Path $BackupDir "data\strings.pak") $StringsExtract
    if ($LASTEXITCODE -ne 0) { throw "strings.pak の展開に失敗しました" }

    Write-Host "[2/5] 日本語翻訳辞書 (strings\japanese\string.txt) を生成中..."
    $EnTxt = Join-Path $StringsExtract "strings\english\string.txt"
    $JpTxt = Join-Path $StringsExtract "strings\japanese\string.txt"
    $CsvFiles = @(Get-ChildItem (Join-Path $ScriptRoot "translation\*.csv") | ForEach-Object { $_.FullName })
    & $PythonExe (Join-Path $ScriptRoot "scripts\strings_tool.py") import $EnTxt $JpTxt @CsvFiles
    if ($LASTEXITCODE -ne 0) { throw "日本語辞書への翻訳データ注入に失敗しました" }

    Write-Host "[3/5] 日本語フォントパック (fonts_japanese.pak) を生成中..."
    $FontsDir = Join-Path $WorkDir "fonts_jp"
    & $PythonExe (Join-Path $ScriptRoot "scripts\build_jp_font.py") $FontsDir --extra-text $JpTxt
    if ($LASTEXITCODE -ne 0) { throw "日本語フォントの生成に失敗しました" }
    & $PythonExe (Join-Path $ScriptRoot "scripts\tpak_tool.py") pack $FontsDir (Join-Path $GameDir "data\fonts_japanese.pak")
    if ($LASTEXITCODE -ne 0) { throw "fonts_japanese.pak のパックに失敗しました" }

    Write-Host "[4/5] locale.lua (JAPANESE) とフォント定義 (fonts.lst) を設定中..."
    Copy-Item (Join-Path $BackupDir "data\fonts_chinese.pak") (Join-Path $GameDir "data\fonts_chinese.pak") -Force
    Copy-Item (Join-Path $BackupDir "data\gamedata\locale_default.lua") (Join-Path $GameDir "data\gamedata\locale_default.lua") -Force
    Copy-Item (Join-Path $BackupDir "data\gamedata\locale.lua") (Join-Path $GameDir "data\gamedata\locale.lua") -Force

    $EuroExtract = Join-Path $WorkDir "fonts_euro_ext"
    & $PythonExe (Join-Path $ScriptRoot "scripts\tpak_tool.py") unpack (Join-Path $BackupDir "data\fonts.pak") $EuroExtract
    if ($LASTEXITCODE -ne 0) { throw "fonts.pak の展開に失敗しました" }
    & $PythonExe (Join-Path $ScriptRoot "scripts\patch_english_mode.py") --locale-lua (Join-Path $GameDir "data\gamedata\locale.lua") --fonts-lst (Join-Path $EuroExtract "fonts\fonts.lst") --graphics-dir (Join-Path $GameDir "data\ui\graphics") --backup-graphics-dir (Join-Path $BackupDir "data\ui\graphics")
    if ($LASTEXITCODE -ne 0) { throw "locale.lua / fonts.lst のパッチに失敗しました" }
    & $PythonExe (Join-Path $ScriptRoot "scripts\tpak_tool.py") pack $EuroExtract (Join-Path $GameDir "data\fonts.pak")
    if ($LASTEXITCODE -ne 0) { throw "fonts.pak のパックに失敗しました" }

    # 不要な japanese/uiResources.txt があれば削除
    $JpUiDir = Join-Path $GameDir "data\ui\locale\japanese"
    if (Test-Path $JpUiDir) { Remove-Item $JpUiDir -Recurse -Force }

    # 英語UIテクスチャ (rankUp_bg 等) を APP_START で確実に読み込む
    $UiResPath = Join-Path $GameDir "data\ui\uiresources.txt"
    $UiResOrig = Get-Content (Join-Path $BackupDir "data\ui\uiresources.txt") -Raw
    $ExtraTex = "`r`nItem`r`n{`r`n`tfileName `"UI/locale/english/textures/textures.txt`"`r`n`tresourceType `"TEXTURE`"`r`n`tloadingGroups `"APP_START`"`r`n}`r`n"
    Set-Content -Path $UiResPath -Value ($UiResOrig + $ExtraTex) -Encoding UTF8

    Write-Host "[5/5] strings.pak を再構築して適用中..."
    & $PythonExe (Join-Path $ScriptRoot "scripts\tpak_tool.py") pack $StringsExtract (Join-Path $GameDir "data\strings.pak")
    if ($LASTEXITCODE -ne 0) { throw "strings.pak の再構築に失敗しました" }

    Write-Host ""
    Write-Host "日本語化パッチの適用が完了しました！" -ForegroundColor Green
    Write-Host "Steamの起動オプションに -lang JAPANESE を指定してゲームを起動してください。" -ForegroundColor Cyan
    Write-Host "元に戻す場合は uninstall_jp.bat を実行してください。"
}
finally {
    if (Test-Path $WorkDir) {
        Remove-Item $WorkDir -Recurse -Force -ErrorAction SilentlyContinue
    }
}
