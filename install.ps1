$ErrorActionPreference = 'Stop'

$dir = Split-Path -Parent $MyInvocation.MyCommand.Path
$exe = Join-Path $dir 'PerfOverlay.exe'
$name = 'PerfOverlay'

if (-not (Test-Path $exe)) {
    Write-Host "ERROR: PerfOverlay.exe not found in $dir"
    exit 1
}

# stop any running copy first
Get-Process PerfOverlay -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
Start-Sleep -Milliseconds 400

$user = "$env:USERDOMAIN\$env:USERNAME"

$action = New-ScheduledTaskAction -Execute $exe -WorkingDirectory $dir
$trigger = New-ScheduledTaskTrigger -AtLogOn
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Highest
$settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit ([TimeSpan]::Zero)

Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger `
    -Principal $principal -Settings $settings -Force | Out-Null

# start menu shortcut
try {
    $lnkPath = Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs\Perf Overlay.lnk'
    $ws = New-Object -ComObject WScript.Shell
    $sc = $ws.CreateShortcut($lnkPath)
    $sc.TargetPath = $exe
    $sc.WorkingDirectory = $dir
    $sc.IconLocation = "$exe,0"
    $sc.Description = 'CPU / GPU / RAM overlay'
    $sc.Save()
} catch {
    Write-Host "shortcut skipped: $($_.Exception.Message)"
}

Start-ScheduledTask -TaskName $name

Write-Host ""
Write-Host "  Installed."
Write-Host "  Task   : $name  (runs at logon, highest privileges)"
Write-Host "  Target : $exe"
Write-Host ""
