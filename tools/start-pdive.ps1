param([ValidateSet("doctor","ping","ask","vision","sample","plan","plan-demo","app","app-check")][string]$Command="doctor")
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot
Set-Location -LiteralPath $root
$python = Join-Path $root ".venv\Scripts\python.exe"
if (!(Test-Path -LiteralPath $python)) { throw "Project environment missing. See README.md." }
if ($Command -in @("vision","sample","plan","plan-demo","app","app-check")) {
    # Do not pass API credentials to local vision, planning or the assistant.
    $env:GEMINI_API_KEY=$null
    $env:GOOGLE_API_KEY=$null
    $env:PYTHONUTF8="1"
    & $python -m core $Command
    exit $LASTEXITCODE
}
. "$PSScriptRoot\key-store.ps1"
try {
    Import-ProjectGeminiKey "$root\storage\gemini.dpapi"
} catch {
    Write-Host "Cannot read the protected key. Run Set-Gemini-Key.cmd from this Windows account."
    exit 2
}
$env:PYTHONUTF8="1"
& $python -m core $Command
exit $LASTEXITCODE
