$ErrorActionPreference = "Stop"
. "$PSScriptRoot\key-store.ps1"
$folder = Join-Path (Split-Path $PSScriptRoot) "storage"
New-Item -ItemType Directory -Force -Path $folder | Out-Null
$secret = Read-Host "Paste a NEW Gemini API key (hidden), then press Enter" -AsSecureString
try {
    Save-ProjectGeminiKey $secret "$folder\key.dpapi"
    Write-Host "Saved for this Windows account. Open P-Dive.cmd and choose 2 to test. Run this setup again to replace the key."
} finally { if ($secret) { $secret.Dispose() } }

