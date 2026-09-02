param(
    [Parameter(Mandatory = $true)]
    [int]$FocusTimerProcessId
)

$ErrorActionPreference = 'Stop'
$expectedExecutable = Join-Path $env:LOCALAPPDATA 'Programs\FocusTimer\Focus Timer.exe'
$runningTimer = Get-Process -Id $FocusTimerProcessId -ErrorAction Stop
if (-not [String]::Equals($runningTimer.Path, $expectedExecutable, [StringComparison]::OrdinalIgnoreCase)) {
    throw "Refusing to wait on an unexpected process: $($runningTimer.Path)"
}

Wait-Process -Id $FocusTimerProcessId
Push-Location (Split-Path $PSScriptRoot -Parent)
try {
    & (Join-Path $PSScriptRoot 'install_windows.ps1')
}
finally {
    Pop-Location
}
