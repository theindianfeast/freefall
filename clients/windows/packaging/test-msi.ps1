$ErrorActionPreference = 'Stop'
$packages = @(Get-ChildItem "$PSScriptRoot\out\*.msi")
if ($packages.Count -ne 1) { throw 'Expected one MSI' }
$msi = $packages[0].FullName
if ((Get-FileHash $msi).Hash -ne ((Get-Content "$msi.sha256") -split ' ')[0]) { throw 'Checksum mismatch' }
$root = "$env:ProgramFiles\Freefall"
$menu = Join-Path ([Environment]::GetFolderPath('CommonPrograms')) 'Freefall.lnk'
$desktop = Join-Path ([Environment]::GetFolderPath('CommonDesktopDirectory')) 'Freefall.lnk'
function Invoke-Installer([string] $operation) {
    $result = Start-Process msiexec.exe -ArgumentList "/$operation `"$msi`" /qn /norestart DESKTOPSHORTCUT=1 /l*v `"$env:RUNNER_TEMP\freefall-$operation.log`"" -Wait -PassThru
    if ($result.ExitCode -ne 0) {
        Get-Content "$env:RUNNER_TEMP\freefall-$operation.log" -Tail 60
        throw "msiexec $operation failed with $($result.ExitCode)"
    }
}
if (Test-Path $root) { throw 'Use a clean test machine' }
Invoke-Installer i
try {
    foreach ($item in @($menu, $desktop, "$root\Freefall.exe", "$root\bin\freefall-windows.exe", "$root\brain\python\python.exe")) {
        if (!(Test-Path $item)) { throw "Missing $item" }
    }
    $app = Start-Process "$root\Freefall.exe" -ArgumentList '--smoke' -PassThru
    if (!$app.WaitForExit(90000)) { $app.Kill(); throw 'GUI timeout' }
    if ($app.ExitCode -ne 0) { throw 'Installed GUI demo failed' }
} finally {
    Invoke-Installer x
}
foreach ($item in @($menu, $desktop, "$root\Freefall.exe", "$root\bin\freefall-windows.exe", "$root\brain\python\python.exe")) {
    if (Test-Path $item) { throw "Uninstall left $item" }
}
