# 打包成「免裝 Python」的版本給朋友用：中文版、英文版各一個 zip。
# Build no-Python-needed packages: one Chinese and one English zip.
#
#   powershell -ExecutionPolicy Bypass -File tools\build_exe.ps1 [-Python <python.exe>] [-Lang zh|en|all]
#
# 不給 -Python 就在 %TEMP%\merrymerge-buildenv 建一個乾淨的 venv（只裝 numpy/pillow/pyinstaller）。
# 產出 dist\ 底下：
#   MerryMergeAssistant_Chinese\趣味合合樂輔助器.exe ＋ README.md icon.ico  → MerryMergeAssistant_Chinese.zip
#   MerryMergeAssistant_English\MerryMergeAssistant.exe ＋ 同上            → MerryMergeAssistant_English.zip
# 畫面樣板 templates\（含 en\、ld\ 子資料夾）打包進 exe 內部；設定、記錄、results 放在 exe 旁邊。
# 語言是打包時寫進 exe 的預設值（暫時產生 _build_lang.py），介面上也可以再切換。
param([string]$Python = '', [ValidateSet('zh', 'en', 'all')][string]$Lang = 'all')
$ErrorActionPreference = 'Stop'
$AppDir = Split-Path -Parent $PSScriptRoot

if (-not $Python) {
    $venv = Join-Path $env:TEMP 'merrymerge-buildenv'
    if (-not (Test-Path "$venv\Scripts\python.exe")) {
        python -m venv $venv
        & "$venv\Scripts\python.exe" -m pip install -q -r "$AppDir\requirements.txt" pyinstaller
    }
    $Python = "$venv\Scripts\python.exe"
}

$targets = @(
    @{ Lang = 'zh'; Name = '趣味合合樂輔助器'; Folder = 'MerryMergeAssistant_Chinese' },
    @{ Lang = 'en'; Name = 'MerryMergeAssistant'; Folder = 'MerryMergeAssistant_English' }
) | Where-Object { $Lang -eq 'all' -or $_.Lang -eq $Lang }

$langFile = Join-Path $AppDir '_build_lang.py'
Push-Location $AppDir
try {
    foreach ($t in $targets) {
        $out = Join-Path $AppDir "dist\$($t.Folder)"
        if (Test-Path $out) { Remove-Item -Recurse -Force $out }      # 清掉上一版留下的舊檔
        Set-Content -Path $langFile -Value "LANG = `"$($t.Lang)`"" -Encoding ascii
        & $Python -m PyInstaller --noconfirm --clean --onefile --windowed `
            --name $t.Name --icon (Join-Path $AppDir 'icon.ico') `
            --add-data "$(Join-Path $AppDir 'icon.ico');." `
            --add-data "$(Join-Path $AppDir 'templates');templates" `
            --hidden-import _build_lang `
            --workpath "$env:TEMP\merrymerge-pyi-build" --specpath "$env:TEMP\merrymerge-pyi-build" `
            --distpath "dist\$($t.Folder)" app.py
        if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed ($($t.Name), $LASTEXITCODE)" }
        Copy-Item -Force icon.ico, README.md -Destination $out
        $zip = Join-Path $AppDir "dist\$($t.Folder).zip"
        if (Test-Path $zip) { Remove-Item $zip -Force }
        Compress-Archive -Path "$out\*" -DestinationPath $zip
        Write-Host "OK: $zip"
    }
} finally {
    Remove-Item $langFile -ErrorAction SilentlyContinue
    Pop-Location
}
