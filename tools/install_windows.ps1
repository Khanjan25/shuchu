$ErrorActionPreference = 'Stop'

$source = (Resolve-Path '.\dist\Focus Timer').Path
$installRoot = Join-Path $env:LOCALAPPDATA 'Programs'
$installDir = Join-Path $installRoot 'FocusTimer'
$desktop = [Environment]::GetFolderPath('Desktop')
$shortcutPath = Join-Path $desktop 'Shuchu.lnk'

$resolvedRoot = [IO.Path]::GetFullPath($installRoot)
$resolvedInstall = [IO.Path]::GetFullPath($installDir)
if (-not $resolvedInstall.StartsWith($resolvedRoot, [StringComparison]::OrdinalIgnoreCase)) {
    throw "Refusing unexpected install target: $resolvedInstall"
}

New-Item -ItemType Directory -Force -Path $resolvedInstall | Out-Null
Copy-Item -Path (Join-Path $source '*') -Destination $resolvedInstall -Recurse -Force

$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($shortcutPath)
$shortcut.TargetPath = Join-Path $resolvedInstall 'Focus Timer.exe'
$shortcut.WorkingDirectory = $resolvedInstall
$shortcut.Description = 'Local-first focus timer'
$shortcut.IconLocation = Join-Path $resolvedInstall '_internal\focus_timer\ui\shuchu.ico'
$shortcut.Save()

Write-Host "Installed: $(Join-Path $resolvedInstall 'Focus Timer.exe')"
Write-Host "Shortcut: $shortcutPath"
