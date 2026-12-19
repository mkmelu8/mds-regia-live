<#
.SYNOPSIS
  Builds the Regia live zip for the streaming PC: embeddable Python, dependencies, code, scripts.

.DESCRIPTION
  Nothing is installed on the target: the zip is unpacked and avvia.bat is double-clicked.
  Python: official embeddable zip from python.org, shared with the portal build in
  <WorkDir>\cache; the signature of python.exe must be valid and from the Python Software Foundation.
  Output: <OutDir>\MDS-Regia-<yyyyMMdd-HHmm>.zip
  The camera plugin (package\plugin-rF2autocam, third-party DLL) is left out: the package is public
  on GitHub (2026-12-19). -ConPlugin puts it in, only for a package shared by hand.
#>
param(
    [string]$WorkDir = 'C:\rf2-portal-data\build',
    [string]$OutDir = 'C:\rf2-portal-data\dist',
    [string]$PythonVersion = '3.14.6',
    [string]$DevPython = 'C:\rf2-portal-data\venvs\local-agent\Scripts\python.exe',
    [switch]$ConPlugin
)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.IO.Compression.FileSystem
$Project = Split-Path -Parent $PSScriptRoot
function Step([string]$Text) { Write-Host "== $Text" -ForegroundColor Cyan }

$stage = Join-Path $WorkDir 'MDS-Regia'
if (Test-Path -LiteralPath $stage) { Remove-Item -LiteralPath $stage -Recurse -Force }
New-Item -ItemType Directory -Force -Path $stage, $OutDir | Out-Null

Step "Python $PythonVersion"
$embedZip = Join-Path $WorkDir "cache\python-$PythonVersion-embed-amd64.zip"
if (-not (Test-Path -LiteralPath $embedZip)) {
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $embedZip) | Out-Null
    $url = "https://www.python.org/ftp/python/$PythonVersion/python-$PythonVersion-embed-amd64.zip"
    Invoke-WebRequest -Uri $url -OutFile "$embedZip.part" -UseBasicParsing
    Move-Item -LiteralPath "$embedZip.part" -Destination $embedZip
}
$pyDir = Join-Path $stage 'python'
[IO.Compression.ZipFile]::ExtractToDirectory($embedZip, $pyDir)
$py = Join-Path $pyDir 'python.exe'
$sig = Get-AuthenticodeSignature -FilePath $py
if ($sig.Status -ne 'Valid' -or $sig.SignerCertificate.Subject -notmatch 'Python Software Foundation') {
    throw "python.exe signature not valid ($($sig.Status)): delete $embedZip and check the download."
}
$pth = @(Get-ChildItem -LiteralPath $pyDir -Filter 'python*._pth')
if ($pth.Count -ne 1) { throw 'Expected one ._pth file in the embeddable Python.' }
$stdlibZip = (Get-Content -LiteralPath $pth[0].FullName | Where-Object { $_ -match '\.zip$' } | Select-Object -First 1)
Set-Content -LiteralPath $pth[0].FullName -Encoding ASCII -Value @($stdlibZip, '.', 'Lib\site-packages', '..\app', 'import site')

Step 'Dipendenze'
function Normalize([string]$Name) { return ($Name.ToLower() -replace '[-_.]+', '-') }
$installed = @{}
foreach ($line in (& $DevPython -m pip freeze --disable-pip-version-check)) {
    if ($line -match '^([^=\s]+)==(\S+)$') { $installed[(Normalize $Matches[1])] = $Matches[2] }
}
$pins = foreach ($n in 'fastapi', 'uvicorn') {
    $v = $installed[(Normalize $n)]
    if (-not $v) { throw "$n is not installed in the development venv." }
    "$n==$v"
}
$sitePackages = Join-Path $pyDir 'Lib\site-packages'
$pyMinor = ($PythonVersion -split '\.')[0..1] -join '.'
& $DevPython -m pip install --disable-pip-version-check --no-compile --quiet `
    --target $sitePackages --platform win_amd64 --python-version $pyMinor --implementation cp `
    --only-binary=:all: @pins
if ($LASTEXITCODE -ne 0) { throw 'pip install failed.' }
$bin = Join-Path $sitePackages 'bin'
if (Test-Path -LiteralPath $bin) { Remove-Item -LiteralPath $bin -Recurse -Force }

Step 'Codice'
$code = Join-Path $Project 'src\regia_live'
$target = Join-Path $stage 'app\regia_live'
New-Item -ItemType Directory -Force -Path $target | Out-Null
Copy-Item -Path (Join-Path $code '*') -Destination $target -Recurse -Exclude '__pycache__'
Get-ChildItem -LiteralPath $target -Recurse -Directory -Filter '__pycache__' | Remove-Item -Recurse -Force

Step 'Script'
# Notepad and cmd both want CRLF; the text gets a UTF-8 BOM so the accents survive.
$bom = New-Object System.Text.UTF8Encoding($true)
foreach ($f in Get-ChildItem -LiteralPath (Join-Path $Project 'package') -File) {
    if ($f.Extension -notin '.bat', '.txt') { Copy-Item -LiteralPath $f.FullName -Destination $stage; continue }
    $text = ([IO.File]::ReadAllText($f.FullName, [Text.Encoding]::UTF8)) -replace "`r?`n", "`r`n"
    $enc = if ($f.Extension -eq '.txt') { $bom } else { New-Object System.Text.ASCIIEncoding }
    [IO.File]::WriteAllText((Join-Path $stage $f.Name), $text, $enc)
}
# Folders (the camera plugin) go as they are: third-party files are never rewritten.
foreach ($d in Get-ChildItem -LiteralPath (Join-Path $Project 'package') -Directory) {
    if ($d.Name -eq 'plugin-rF2autocam' -and -not $ConPlugin) { continue }
    Copy-Item -LiteralPath $d.FullName -Destination $stage -Recurse
}
$built = Get-Date
[IO.File]::WriteAllLines((Join-Path $stage 'VERSIONE.txt'), @(
    'MDS Regia live (prova)',
    ('Costruito: {0:yyyy-MM-dd HH:mm}' -f $built),
    "Python: $PythonVersion (embeddable, python.org)",
    'Dipendenze:'
) + ($pins | ForEach-Object { "  $_" }), $bom)

Step 'Prova'
& $py -B -c 'import regia_live.app, regia_live.plugin, regia_live.__main__, uvicorn; print(''import ok'')'
if ($LASTEXITCODE -ne 0) { throw 'The packaged code does not import.' }
if (Get-ChildItem -LiteralPath $stage -Recurse -Directory -Filter '__pycache__') { throw '__pycache__ found in the package.' }
if (-not $ConPlugin -and (Get-ChildItem -LiteralPath $stage -Recurse -Filter '*.dll' | Where-Object { $_.Name -like 'rF2autocam*' })) { throw 'The camera plugin is in a public package.' }

$zip = Join-Path $OutDir ('MDS-Regia-{0:yyyyMMdd-HHmm}.zip' -f $built)
if (Test-Path -LiteralPath $zip) { Remove-Item -LiteralPath $zip }
[IO.Compression.ZipFile]::CreateFromDirectory($stage, $zip, [IO.Compression.CompressionLevel]::Optimal, $true)
$hash = (Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash
Write-Host "Pacchetto: $zip" -ForegroundColor Green
Write-Host ('  {0:N1} MB, SHA-256 {1}' -f ((Get-Item -LiteralPath $zip).Length / 1MB), $hash)
