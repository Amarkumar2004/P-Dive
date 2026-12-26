# Called from a new Windows PowerShell process. DPAPI uses this Windows user's profile.
function Save-ProjectGeminiKey([SecureString]$Secret, [string]$Path) {
    if (!$Secret -or $Secret.Length -lt 10) { throw "Key missing or too short. Existing settings unchanged." }
    $encrypted = ConvertFrom-SecureString -SecureString $Secret
    if (!(ConvertTo-SecureString -String $encrypted)) { throw "Windows protection failed." }
    Set-Content -LiteralPath $Path -Value $encrypted -Encoding Ascii -ErrorAction Stop
}
function Import-ProjectGeminiKey([string]$Path) {
    $newer = Join-Path (Split-Path $Path) "key.dpapi"       # P-Dive's own page saves here, together with the name of the service
    if (Test-Path -LiteralPath $newer -PathType Leaf) { $Path = $newer }
    if (Test-Path -LiteralPath $Path -PathType Leaf) {
        $secret = ConvertTo-SecureString -String (Get-Content -LiteralPath $Path -Raw).Trim()
        $credential = New-Object System.Management.Automation.PSCredential("Gemini",$secret)
        $text = $credential.GetNetworkCredential().Password.Trim()
        if ($text.StartsWith("{")) {
            $saved = $text | ConvertFrom-Json
            $text = if ($saved.service -eq "gemini") { $saved.key } else { $null }
        }
        $env:GEMINI_API_KEY = $text
        $secret.Dispose()
    } elseif (!$env:GEMINI_API_KEY) {
        $env:GEMINI_API_KEY = [Environment]::GetEnvironmentVariable("GEMINI_API_KEY","User")
    }
}
