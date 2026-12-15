$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'python.ps1')

& $python -c "import PyInstaller" 2>$null
if ($LASTEXITCODE -ne 0) {
    throw 'PyInstaller is missing. Run: pip install -r requirements-dev.txt'
}

$uiArguments = @()
Get-ChildItem -LiteralPath '.\focus_timer\ui' -File | ForEach-Object {
    $uiArguments += '--add-data'
    $uiArguments += "$($_.FullName);focus_timer/ui"
}
& $python -m PyInstaller --noconfirm --clean --windowed --onedir --name 'Focus Timer' `
    --icon '.\focus_timer\ui\shuchu.ico' @uiArguments .\run_focus_timer.py
Write-Host "Built: $PWD\dist\Focus Timer\Focus Timer.exe"
