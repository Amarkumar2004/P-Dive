# Open the disposable P-Dive test window. Its buttons only change its own status line.
$ErrorActionPreference = "Stop"
$folder = Join-Path (Split-Path $PSScriptRoot) ".runtime\pdive-control"
$exe = Join-Path $folder "Fixture.exe"
$source = Join-Path $PSScriptRoot "Fixture.cs"
New-Item -ItemType Directory -Force $folder | Out-Null
if (!(Test-Path $exe) -or (Get-Item $source).LastWriteTime -gt (Get-Item $exe).LastWriteTime) {
    $csc = Join-Path $env:WINDIR "Microsoft.NET\Framework64\v4.0.30319\csc.exe"
    & $csc /nologo /target:winexe "/out:$exe" /r:System.Windows.Forms.dll /r:System.Drawing.dll $source
    if ($LASTEXITCODE) { exit $LASTEXITCODE }
}
Start-Process $exe
