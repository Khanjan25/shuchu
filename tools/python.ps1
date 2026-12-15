# Picks the interpreter for the other scripts: $env:SHUCHU_PYTHON, then .venv, then python on PATH.
$python = if ($env:SHUCHU_PYTHON) { $env:SHUCHU_PYTHON }
    elseif (Test-Path (Join-Path $PSScriptRoot '..\.venv\Scripts\python.exe')) { Join-Path $PSScriptRoot '..\.venv\Scripts\python.exe' }
    else { 'python' }
