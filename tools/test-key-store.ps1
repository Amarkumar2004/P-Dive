$ErrorActionPreference="Stop"
. "$PSScriptRoot\key-store.ps1"
$path=Join-Path $env:TEMP ("pd-test-"+[guid]::NewGuid().ToString()+".tmp")
$original=$env:GEMINI_API_KEY
try {
    $value=[guid]::NewGuid().ToString()
    $test=ConvertTo-SecureString $value -AsPlainText -Force
    Save-ProjectGeminiKey $test $path
    if ((Get-Content $path -Raw).Contains($value)) {throw "Unexpected plaintext"}
    Import-ProjectGeminiKey $path
    if ($env:GEMINI_API_KEY -cne $value) {throw "Round trip failed"}
    Write-Host "Dummy credential roundtrip passed"
} finally {
    $env:GEMINI_API_KEY=$original
    if (Test-Path -LiteralPath $path) {Remove-Item -LiteralPath $path}
}
