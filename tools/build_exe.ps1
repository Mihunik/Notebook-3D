# Собирает «Блокнот 3D.exe» (один файл, оба языка). Запуск из папки программы:
#   powershell -ExecutionPolicy Bypass -File tools\build_exe.ps1
param([string]$Out = $PWD.Path, [string]$Work = "$env:TEMP\bloknot3d_build")
$py = if (Get-Command py -ErrorAction SilentlyContinue) { "py" } else { "python" }
$root = Split-Path $PSScriptRoot
& $py "$root\tools\make_en.py"
if ($LASTEXITCODE -ne 0) { "Сначала допиши перевод в tools\en.json"; exit 1 }
$pl = & $py -c "from PySide6.QtCore import QLibraryInfo as L; print(L.path(L.LibraryPath.PluginsPath))"
$want = @{ platforms = @("qwindows.dll"); styles = @("*.dll"); tls = @("*.dll"); networkinformation = @("*.dll")
           imageformats = @("qgif.dll", "qico.dll", "qjpeg.dll", "qtga.dll", "qtiff.dll", "qwebp.dll", "qwbmp.dll", "qicns.dll") }
$extra = @()
foreach ($d in $want.Keys) { foreach ($m in $want[$d]) { Get-ChildItem "$pl\$d\$m" -ErrorAction SilentlyContinue | ForEach-Object {
    $extra += "--add-binary"; $extra += "$($_.FullName);PySide6/plugins/$d" } } }
foreach ($pkg in "app", "app_en") { Get-ChildItem "$root\$pkg\*.py" | Where-Object { $_.BaseName -notin "__init__", "build_video" } | ForEach-Object {
    $extra += "--hidden-import"; $extra += "$pkg.$($_.BaseName)" } }
& $py -m PyInstaller --noconfirm --clean --onefile --windowed --log-level ERROR --name "Блокнот 3D" --icon "$root\assets\Блокнот 3D.ico" `
    --paths $root --add-data "$root\assets\Блокнот 3D.ico;assets" --add-data "$root\blender_addon\blender_notebook.py;blender_addon" `
    --add-data "$root\blender_addon\blender_notebook_en.py;blender_addon" --add-data "$root\app\build_video.py;app" @extra `
    --distpath $Out --workpath $Work --specpath $Work "$root\main.py"
"exit: $LASTEXITCODE"
