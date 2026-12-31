# Bootstrap Ensemble's local Windows x64 runtimes from runtime/dependencies.json.
# Requires internet access and a Python 3.12+ interpreter with pip (used only during bootstrap).
[CmdletBinding()]
param(
  [switch]$SkipPython,
  [switch]$SkipWebView2
)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.IO.Compression.FileSystem

function Get-Sha256Hex([string]$filePath) {
  $stream = [IO.File]::OpenRead($filePath)
  try {
    $sha = [Security.Cryptography.SHA256]::Create()
    try { return ([BitConverter]::ToString($sha.ComputeHash($stream))).Replace('-', '').ToLowerInvariant() }
    finally { $sha.Dispose() }
  } finally { $stream.Dispose() }
}

$root = Split-Path -Parent $PSScriptRoot
$depsFile = Join-Path $root 'runtime\dependencies.json'
$deps = Get-Content -LiteralPath $depsFile -Raw -Encoding UTF8 | ConvertFrom-Json
$cache = Join-Path $env:TEMP 'ensemble-bootstrap-cache'
New-Item -ItemType Directory -Path $cache -Force | Out-Null

if (-not $SkipWebView2) {
  Write-Host "=== 1. Bootstrapping WebView2 SDK ($($deps.webview2)) ==="
  $wvDir = Join-Path $root 'runtime\desktop'
  New-Item -ItemType Directory -Path $wvDir -Force | Out-Null
  $nupkg = Join-Path $cache "microsoft.web.webview2.$($deps.webview2).nupkg"
  $url = "https://api.nuget.org/v3-flatcontainer/microsoft.web.webview2/$($deps.webview2)/microsoft.web.webview2.$($deps.webview2).nupkg"
  if (-not (Test-Path -LiteralPath $nupkg)) {
    Invoke-WebRequest -Uri $url -OutFile $nupkg -UseBasicParsing
  }
  $extract = Join-Path $cache "wv2-$($deps.webview2)"
  if (Test-Path -LiteralPath $extract) { Remove-Item -LiteralPath $extract -Recurse -Force }
  [System.IO.Compression.ZipFile]::ExtractToDirectory($nupkg, $extract)

  $map = @{
    'Microsoft.Web.WebView2.Core.dll' = 'lib\net462\Microsoft.Web.WebView2.Core.dll'
    'Microsoft.Web.WebView2.WinForms.dll' = 'lib\net462\Microsoft.Web.WebView2.WinForms.dll'
    'WebView2Loader.dll' = 'runtimes\win-x64\native\WebView2Loader.dll'
    'LICENSE.txt' = 'LICENSE.txt'
  }
  foreach ($name in $map.Keys) {
    $src = Join-Path $extract $map[$name]
    $dst = Join-Path $wvDir $name
    Copy-Item -LiteralPath $src -Destination $dst -Force
    $expected = $deps.files.$name.ToLowerInvariant()
    $actual = Get-Sha256Hex $dst
    if ($expected -and $actual -ne $expected) {
      throw "SHA-256 mismatch for $name (expected $expected, got $actual)"
    }
    Write-Host "  OK $name"
  }
}

if (-not $SkipPython) {
  Write-Host '=== 2. Bootstrapping Python 3.12.10 Embeddable (x64) ==='
  $pyDir = Join-Path $root 'runtime\python'
  $embedZip = Join-Path $cache 'python-3.12.10-embed-amd64.zip'
  if (-not (Test-Path -LiteralPath $embedZip)) {
    Invoke-WebRequest -Uri 'https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip' -OutFile $embedZip -UseBasicParsing
  }
  if (Test-Path -LiteralPath $pyDir) { Remove-Item -LiteralPath $pyDir -Recurse -Force }
  New-Item -ItemType Directory -Path $pyDir -Force | Out-Null
  [System.IO.Compression.ZipFile]::ExtractToDirectory($embedZip, $pyDir)

  $sitePackages = Join-Path $pyDir 'Lib\site-packages'
  New-Item -ItemType Directory -Path $sitePackages -Force | Out-Null

  $hostPy = (Get-Command python -ErrorAction SilentlyContinue).Source
  if (-not $hostPy) { throw 'bootstrap 需要宿主环境中存在 python（带 pip）用于按锁定版本安装依赖包。' }

  $reqs = @()
  foreach ($prop in $deps.bridge.PSObject.Properties) {
    if ($prop.Name -eq 'agent-bridge') {
      # Installed from upstream GitHub repository if not mirrored on PyPI.
      continue
    }
    $reqs += "$($prop.Name)==$($prop.Value)"
  }
  $reqFile = Join-Path $cache 'ensemble-locked-reqs.txt'
  $reqs | Set-Content -LiteralPath $reqFile -Encoding ASCII

  Write-Host '  Installing locked Python packages...'
  & $hostPy -m pip install --target $sitePackages --upgrade --no-compile --python-version 3.12 --only-binary=:all: -r $reqFile
  if ($LASTEXITCODE -ne 0) { throw '安装锁定 Python 依赖失败' }

  Write-Host '  Installing agent-bridge (MIT)...'
  & $hostPy -m pip install --target $sitePackages --no-deps --no-compile 'agent-bridge==0.1.0'
  if ($LASTEXITCODE -ne 0) {
    & $hostPy -m pip install --target $sitePackages --no-deps --no-compile 'git+https://github.com/Fei-Craft/Agent-Bridge.git@main'
    if ($LASTEXITCODE -ne 0) { throw '安装 agent-bridge 失败，请核对网络或自行放入 wheel。' }
  }

  $pywinSys = Join-Path $sitePackages 'pywin32_system32'
  if (Test-Path -LiteralPath $pywinSys) {
    Copy-Item -Path (Join-Path $pywinSys '*.dll') -Destination $pyDir -Force
  }

  @(
    'python312.zip',
    '.',
    'Lib\site-packages',
    'Lib\site-packages\win32',
    'Lib\site-packages\win32\lib',
    'Lib\site-packages\Pythonwin',
    'import site'
  ) | Set-Content -LiteralPath (Join-Path $pyDir 'python312._pth') -Encoding ASCII

  $embPy = Join-Path $pyDir 'python.exe'
  & $embPy -I -B -X utf8 -c "import win32crypt, agent_bridge, acp, httpx2, keyring, mcp, pydantic, psutil, yaml; print('BOOTSTRAP_EMBED_OK')"
  if ($LASTEXITCODE -ne 0) { throw '嵌入式 Python 导入自检失败' }
}

Write-Host '=== Bootstrap complete ==='
