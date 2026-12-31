# Build only the local preview helper. Never rebuild or stop the active desktop.
[CmdletBinding()]
param([switch]$Verify)
$ErrorActionPreference='Stop'
function Get-Sha256Hex([string]$filePath) {
  $stream = [IO.File]::OpenRead($filePath)
  try {
    $sha = [Security.Cryptography.SHA256]::Create()
    try { return ([BitConverter]::ToString($sha.ComputeHash($stream))).Replace('-', '') }
    finally { $sha.Dispose() }
  } finally { $stream.Dispose() }
}
$homePath=Split-Path -Parent $PSScriptRoot
$toolDir=Join-Path $homePath 'runtime\desktop'
$locker=Get-Content -LiteralPath (Join-Path $homePath 'runtime\dependencies.json') -Raw -Encoding UTF8 | ConvertFrom-Json
foreach($entry in $locker.files.PSObject.Properties){
    $source=Join-Path $toolDir $entry.Name
    if((Get-Sha256Hex $source) -ne $entry.Value.ToUpperInvariant()){throw "Dependency mismatch: $($entry.Name)"}
}
$compiler=Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$icon=Join-Path $homePath 'desktop\workspace.ico'
$manifest=Join-Path $homePath 'desktop\manifest.xml'
$sources=@((Join-Path $PSScriptRoot 'Viewer.cs'))
$target=Join-Path $toolDir 'Ensemble.Preview.exe'
$main='EnsemblePreview.Program'
$kind='winexe'
if($Verify){
    $main='EnsemblePreview.Inspection'
    $sources+=Join-Path $homePath 'checks\PreviewInspection.cs'
    $target=Join-Path $toolDir 'Ensemble.Preview.Check.exe'
    $kind='exe'
}
foreach($p in @($toolDir,$target)){
    if((Test-Path -LiteralPath $p) -and (Get-Item -LiteralPath $p).LinkType){throw 'Unexpected link in build path'}
}
& $compiler /nologo "/target:$kind" "/main:$main" /platform:x64 /optimize+ /codepage:65001 /utf8output "/out:$target" "/win32icon:$icon" "/win32manifest:$manifest" /r:System.Windows.Forms.dll /r:System.Drawing.dll "/r:$(Join-Path $toolDir 'Microsoft.Web.WebView2.Core.dll')" "/r:$(Join-Path $toolDir 'Microsoft.Web.WebView2.WinForms.dll')" $sources
if($LASTEXITCODE){throw 'Preview build failed'}
Get-Item -LiteralPath $target | Select-Object Name,Length
