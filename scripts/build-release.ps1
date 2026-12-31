# Build Ensemble distributable packages (Portable Zip + optional Inno Setup EXE).
[CmdletBinding()]
param(
  [switch]$SkipInstaller,
  [switch]$IncludeWebView2Bootstrapper
)
$ErrorActionPreference = 'Stop'
function Get-Sha256Hex([string]$filePath) {
  $stream = [IO.File]::OpenRead($filePath)
  try {
    $sha = [Security.Cryptography.SHA256]::Create()
    try { return ([BitConverter]::ToString($sha.ComputeHash($stream))).Replace('-', '') }
    finally { $sha.Dispose() }
  } finally { $stream.Dispose() }
}
$root = Split-Path -Parent $PSScriptRoot
$dist = Join-Path $root 'dist'
$stage = Join-Path $dist 'Ensemble-Portable-x64'
$zipPath = Join-Path $dist 'Ensemble-Portable-x64.zip'

Write-Host '=== 1. Building Ensemble.exe and Ensemble.Preview.exe ==='
& (Join-Path $root 'desktop\build.ps1')
& (Join-Path $root 'preview\build.ps1')

Write-Host '=== 2. Checking embedded Python runtime ==='
$embPy = Join-Path $root 'runtime\python\python.exe'
if (-not (Test-Path -LiteralPath $embPy)) {
  throw '缺少 runtime\python\python.exe，请先准备 Python 3.12 Embeddable 运行时。'
}

Write-Host '=== 3. Staging whitelist files ==='
if (Test-Path -LiteralPath $stage) { Remove-Item -LiteralPath $stage -Recurse -Force }
New-Item -ItemType Directory -Path $stage -Force | Out-Null

# Top-level entry files
foreach ($f in @('Ensemble.exe', 'Ensemble.exe.config', 'worker.py', 'PRODUCT.md', '快速开始.md')) {
  Copy-Item -LiteralPath (Join-Path $root $f) -Destination (Join-Path $stage $f) -Force
}

# Portable default: data sits right next to Ensemble.exe (never forces C:).
'{"mode":"portable","dataDir":"data"}' | Set-Content -LiteralPath (Join-Path $stage 'paths.json') -Encoding UTF8

# studio/ without tests and caches
$studioDst = Join-Path $stage 'studio'
New-Item -ItemType Directory -Path $studioDst -Force | Out-Null
Get-ChildItem -LiteralPath (Join-Path $root 'studio') -File | Where-Object {
  $_.Extension -eq '.py' -and $_.Name -notlike 'test_*.py'
} | ForEach-Object {
  Copy-Item -LiteralPath $_.FullName -Destination (Join-Path $studioDst $_.Name) -Force
}

# ui/
Copy-Item -LiteralPath (Join-Path $root 'ui') -Destination (Join-Path $stage 'ui') -Recurse -Force

# runtime/desktop/ (exclude check binary)
$rtDeskDst = Join-Path $stage 'runtime\desktop'
New-Item -ItemType Directory -Path $rtDeskDst -Force | Out-Null
Get-ChildItem -LiteralPath (Join-Path $root 'runtime\desktop') -File | Where-Object {
  $_.Name -ne 'Ensemble.Preview.Check.exe'
} | ForEach-Object {
  Copy-Item -LiteralPath $_.FullName -Destination (Join-Path $rtDeskDst $_.Name) -Force
}

# runtime/python/
Copy-Item -LiteralPath (Join-Path $root 'runtime\python') -Destination (Join-Path $stage 'runtime\python') -Recurse -Force
Get-ChildItem -LiteralPath (Join-Path $stage 'runtime\python') -Directory -Filter '__pycache__' -Recurse -ErrorAction SilentlyContinue | Remove-Item -Recurse -Force

# licenses/
if (Test-Path -LiteralPath (Join-Path $root 'licenses')) {
  Copy-Item -LiteralPath (Join-Path $root 'licenses') -Destination (Join-Path $stage 'licenses') -Recurse -Force
}

# Ensure no stray test/cache/private folders sneaked in
$stageSizeMB = [math]::Round(((Get-ChildItem -LiteralPath $stage -Recurse -File | Measure-Object -Property Length -Sum).Sum / 1MB), 2)
Write-Host "Staged portable folder: $stage ($stageSizeMB MB)"

Write-Host '=== 4. Creating portable ZIP ==='
if (Test-Path -LiteralPath $zipPath) { Remove-Item -LiteralPath $zipPath -Force }
Compress-Archive -Path (Join-Path $stage '*') -DestinationPath $zipPath -CompressionLevel Optimal
$zipHash = Get-Sha256Hex $zipPath
$zipSizeMB = [math]::Round(((Get-Item -LiteralPath $zipPath).Length / 1MB), 2)
Write-Host "Portable ZIP: $zipPath ($zipSizeMB MB)"
Write-Host "SHA-256: $zipHash"

$hashLines = @("$zipHash  Ensemble-Portable-x64.zip")

if (-not $SkipInstaller) {
  $iscc = (Get-Command iscc.exe -ErrorAction SilentlyContinue).Source
  if (-not $iscc) {
    $candidates = @(
      'C:\Program Files (x86)\Inno Setup 6\ISCC.exe',
      'C:\Program Files\Inno Setup 6\ISCC.exe'
    )
    $iscc = $candidates | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
  }
  if ($iscc) {
    if ($IncludeWebView2Bootstrapper) {
      Write-Host '=== 4b. Fetching Microsoft WebView2 Evergreen Bootstrapper ==='
      $redist = Join-Path $root 'redist'
      New-Item -ItemType Directory -Path $redist -Force | Out-Null
      $wvBoot = Join-Path $redist 'MicrosoftEdgeWebView2Setup.exe'
      if (-not (Test-Path -LiteralPath $wvBoot)) {
        Invoke-WebRequest -Uri 'https://go.microsoft.com/fwlink/p/?LinkId=2124703' -OutFile $wvBoot -UseBasicParsing
      }
      $sig = Get-AuthenticodeSignature -LiteralPath $wvBoot
      if ($sig.Status -ne 'Valid' -or $sig.SignerCertificate.Subject -notmatch 'Microsoft Corporation') {
        Remove-Item -LiteralPath $wvBoot -Force -ErrorAction SilentlyContinue
        throw "WebView2 Bootstrapper 签名校验失败: $($sig.Status)"
      }
      Write-Host "  OK verified Microsoft signature: $($sig.SignerCertificate.Subject)"
    }
    Write-Host "=== 5. Building Inno Setup installer with $iscc ==="
    & $iscc (Join-Path $root 'installer\ensemble.iss')
    if ($LASTEXITCODE -ne 0) { throw 'Inno Setup 编译失败' }
    $setupExe = Join-Path $dist 'Ensemble-Setup-x64.exe'
    $setupHash = Get-Sha256Hex $setupExe
    $setupSizeMB = [math]::Round(((Get-Item -LiteralPath $setupExe).Length / 1MB), 2)
    Write-Host "Installer EXE: $setupExe ($setupSizeMB MB)"
    Write-Host "SHA-256: $setupHash"
    $hashLines += "$setupHash  Ensemble-Setup-x64.exe"
  } else {
    Write-Warning '未检测到 Inno Setup 6 (iscc.exe)，跳过 .exe 安装包编译。安装 Inno Setup 6 后重跑此脚本即可产出 Ensemble-Setup-x64.exe。'
  }
}

$hashLines | Set-Content -LiteralPath (Join-Path $dist 'SHA256SUMS.txt') -Encoding ASCII
Write-Host '=== Done ==='
