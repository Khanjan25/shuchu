$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'python.ps1')
& $python -m unittest discover -v
