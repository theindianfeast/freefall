$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
Set-Location $PSScriptRoot
function Check-Native([string]$Step) { if ($LASTEXITCODE -ne 0) { throw "$Step failed (exit $LASTEXITCODE)" } }
python -c "import struct; assert struct.calcsize('P') == 8"
Check-Native "Confirm x64 Python"
python -m pip install --disable-pip-version-check 'torch==2.6.0' --index-url https://download.pytorch.org/whl/cpu
Check-Native "Install CPU torch"
python -m pip install --disable-pip-version-check -r requirements.txt
Check-Native "Install Windows dependencies"
python -m unittest -v test_engine test_usb test_polish test_discover
Check-Native "Source unit tests"
$pythonRoot = (python -c "import sys; print(sys.base_prefix)").Trim()
Check-Native "Find runtime"
New-Item -ItemType Directory -Force -Path stage\runtime,stage\app,output | Out-Null
& robocopy $pythonRoot "$PWD\stage\runtime" /E /NFL /NDL /NJH /NJS /XD __pycache__ .git /XF '*.pdb'
if ($LASTEXITCODE -ge 8) { throw "Runtime copy failed: $LASTEXITCODE" }
foreach ($name in @("app.py","engine.py","usb_scan.py","launch_gui.py","README-INSTALLER.md","test_engine.py","test_usb.py","polish.py","polish_ui.py","test_polish.py","discover.py","discover_ui.py","test_discover.py")) {
    Copy-Item $name stage\app\
}
# MSVC redistributable DLLs used by Windows C extensions; Python ships core runtime DLLs.
foreach ($name in @("msvcp140.dll","msvcp140_1.dll","msvcp140_2.dll","vcruntime140.dll","vcruntime140_1.dll","concrt140.dll","vcomp140.dll")) {
    $source = Join-Path "$env:WINDIR\System32" $name
    if (Test-Path $source) { Copy-Item $source stage\runtime\ -Force }
}
$csc = "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
& $csc /nologo /target:winexe /platform:x64 /r:System.Windows.Forms.dll /out:stage\WallpaperScout.exe Launcher.cs
Check-Native "Compile Windows GUI launcher"
# Verify from the packaged location, ignoring user and PYTHON* env overrides.
Push-Location stage\app
& ..\runtime\python.exe -E -s -c "import struct, torch, tkinter, PIL, pillow_heif, numpy, transformers, pythoncom, win32file, win32com.client; from transformers import CLIPModel, CLIPProcessor; assert struct.calcsize('P') == 8; print('Bundled imports passed')"
Check-Native "Bundled runtime imports"
& ..\runtime\python.exe -E -s -m unittest -v test_engine test_usb test_polish test_discover
Check-Native "Bundled runtime unit tests"
Pop-Location
$smoke = Join-Path $env:LOCALAPPDATA 'WallpaperScout\packaged-ui-smoke.ok'
Remove-Item $smoke -ErrorAction SilentlyContinue
$process = Start-Process -FilePath "$PWD\stage\WallpaperScout.exe" -ArgumentList '--smoke-test' -Wait -PassThru
if ($process.ExitCode -ne 0 -or !(Test-Path $smoke)) { Get-Content (Join-Path $env:LOCALAPPDATA "WallpaperScout\gui.log") -ErrorAction SilentlyContinue; throw "Packaged GUI launch smoke test failed" }
Write-Host "PACKAGED_GUI_SMOKE_PASSED"
# Avoid shipping test files or cache.
Remove-Item stage\app\test_engine.py,stage\app\test_usb.py,stage\app\test_polish.py,stage\app\test_discover.py -Force
Remove-Item stage\app\__pycache__ -Recurse -Force -ErrorAction SilentlyContinue
$iscc = "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe"
if (!(Test-Path $iscc)) {
    choco install innosetup -y --no-progress
    Check-Native "Install Inno Setup"
}
& $iscc installer.iss
Check-Native "Compile installer"
$installer = Get-Item output\WallpaperScout-Setup-Windows-x64.exe
# Perform a clean silent user-scope install, then run GUI from installed location.
$installDir = Join-Path $env:RUNNER_TEMP "Wallpaper Scout Installed"
$installed = Start-Process -FilePath $installer.FullName -ArgumentList @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART',('/DIR="' + $installDir + '"')) -Wait -PassThru
if ($installed.ExitCode -ne 0) { throw "Installer smoke test failed: $($installed.ExitCode)" }
Remove-Item $smoke -ErrorAction SilentlyContinue
$installedProcess = Start-Process -FilePath (Join-Path $installDir 'WallpaperScout.exe') -ArgumentList '--smoke-test' -Wait -PassThru
if ($installedProcess.ExitCode -ne 0 -or !(Test-Path $smoke)) { Get-Content (Join-Path $env:LOCALAPPDATA "WallpaperScout\gui.log") -ErrorAction SilentlyContinue; throw "Installed GUI smoke test failed" }
Write-Host "INSTALLED_GUI_SMOKE_PASSED"
$hash=(Get-FileHash $installer.FullName -Algorithm SHA256).Hash.ToLower()
"$hash  $($installer.Name)" | Set-Content -Encoding ASCII output\SHA256.txt
Copy-Item README-INSTALLER.md output\
@("Build: Windows x64", "Source and bundled runtime: unit tests passed each", "Packaged GUI, polish and discovery dialog: initialized", "Silent installer and installed GUI: passed", "SHA256: $hash", "Size bytes: $($installer.Length)", "Not tested: physical iPhone transfers or full downloaded AI model inference") | Set-Content output\BUILD-VERIFICATION.txt
Get-Content output\BUILD-VERIFICATION.txt
