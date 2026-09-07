$ErrorActionPreference = 'Stop'
$python = 'D:\ae_interview\.venv\Scripts\python.exe'

& $python -c "import PyInstaller" 2>$null
if ($LASTEXITCODE -ne 0) {
    throw 'PyInstaller is not installed in the approved environment. Obtain approval before installing it.'
}

& $python -m PyInstaller --noconfirm --clean --windowed --onedir --name 'Focus Timer' `
    --icon '.\focus_timer\ui\shuchu.ico' `
    --add-data '.\focus_timer\ui;focus_timer\ui' .\run_focus_timer.py
Write-Host "Built: $PWD\dist\Focus Timer\Focus Timer.exe"
