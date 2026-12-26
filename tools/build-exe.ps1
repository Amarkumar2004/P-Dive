# Build P-Dive.exe with the .NET Framework compiler already in Windows. Downloads nothing.
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot
$csc = Join-Path $env:WINDIR "Microsoft.NET\Framework64\v4.0.30319\csc.exe"
& $csc /nologo /target:winexe /platform:x64 /optimize+ "/out:$root\P-Dive.exe" "/win32icon:$root\desktop\p-dive.ico" /r:System.Windows.Forms.dll "$PSScriptRoot\PDive.cs"
if ($LASTEXITCODE) { exit $LASTEXITCODE }
Write-Host "Built P-Dive.exe"
