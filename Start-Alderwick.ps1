param([switch]$Demo, [switch]$RebuildWeb, [string]$PythonExecutable)
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
function Run-Step([string]$Command, [string[]]$Arguments) {
    & $Command @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Command failed with exit code $LASTEXITCODE" }
}
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) {
    if ($PythonExecutable) {
        Run-Step $PythonExecutable @('-m','venv','.venv')
    } else {
        Run-Step 'py' @('-3.12','-m','venv','.venv')
    }
}
Run-Step $python @('-m','pip','install','-r','requirements.txt')
Run-Step $python @('manage.py','migrate')
if ($Demo) {
    Run-Step $python @('manage.py','seed_demo')
    Run-Step $python @('manage.py','seed_phase2')
    Run-Step $python @('manage.py','seed_institutional')
}
if ($RebuildWeb -or !(Test-Path 'frontend/build/web/main.dart.js')) {
    Push-Location frontend
    try {
        Run-Step 'flutter' @('pub','get')
        Run-Step 'flutter' @('build','web','--base-href','/app/','--pwa-strategy=none')
    } finally { Pop-Location }
}
if (!$env:DJANGO_ALLOWED_HOSTS) { $env:DJANGO_ALLOWED_HOSTS = 'localhost,127.0.0.1,10.0.2.2' }
Write-Host 'Open http://127.0.0.1:8000/app/ in Chrome. Press Ctrl+C here to stop.'
Run-Step $python @('manage.py','runserver','127.0.0.1:8000')
