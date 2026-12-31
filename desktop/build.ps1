$ErrorActionPreference='Stop'
function Get-Sha256Hex([string]$filePath) {
  $stream = [IO.File]::OpenRead($filePath)
  try {
    $sha = [Security.Cryptography.SHA256]::Create()
    try { return ([BitConverter]::ToString($sha.ComputeHash($stream))).Replace('-', '') }
    finally { $sha.Dispose() }
  } finally { $stream.Dispose() }
}
$homeDir=Split-Path -Parent $PSScriptRoot
$toolDir=Join-Path $homeDir 'runtime\desktop'
$locker=Get-Content -LiteralPath (Join-Path $homeDir 'runtime\dependencies.json') -Raw -Encoding UTF8 | ConvertFrom-Json
foreach($entry in $locker.files.PSObject.Properties){
  $source=Join-Path $toolDir $entry.Name
  if((Get-Sha256Hex $source) -ne $entry.Value.ToUpperInvariant()){throw "Dependency mismatch: $($entry.Name)"}
}
$compiler=Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$target=Join-Path $homeDir 'Ensemble.exe'
if(Test-Path -LiteralPath $target){
  if(Get-Process -Name 'Ensemble' -ErrorAction SilentlyContinue | Where-Object {$_.Path -eq $target}){throw 'Ensemble is still running; build aborted.'}
}
$icon=Join-Path $PSScriptRoot 'workspace.ico'
$darkIcon=Join-Path $PSScriptRoot 'workspace-dark.ico'
$art=Join-Path $homeDir 'ui\ensemble.svg'
$artUpdated=(Get-Item -LiteralPath $art).LastWriteTimeUtc
$stale=@($icon,$darkIcon) | Where-Object {!(Test-Path -LiteralPath $_) -or (Get-Item -LiteralPath $_).LastWriteTimeUtc -lt $artUpdated}
if($stale){
  # Only rebuilding the artwork needs the existing browser-test environment.
  & python -I -B (Join-Path $PSScriptRoot 'mark.py')
  if($LASTEXITCODE){throw "icon generation failed"}
}
$files=@('Program.cs','Worker.cs','Workspace.cs','Checks.cs','ProjectPicker.cs') | ForEach-Object {Join-Path $PSScriptRoot $_}
& $compiler /nologo /target:winexe /platform:x64 /optimize+ /codepage:65001 /utf8output "/out:$target" "/win32icon:$icon" "/resource:$icon,Collab.workspace.ico" "/resource:$darkIcon,Collab.workspace-dark.ico" "/win32manifest:$(Join-Path $PSScriptRoot 'manifest.xml')" /r:System.Windows.Forms.dll /r:System.Drawing.dll /r:System.Web.Extensions.dll "/r:$(Join-Path $toolDir 'Microsoft.Web.WebView2.Core.dll')" "/r:$(Join-Path $toolDir 'Microsoft.Web.WebView2.WinForms.dll')" $files
if($LASTEXITCODE){throw "Windows application build failed"}
Get-Item -LiteralPath $target | Select-Object Name,Length,LastWriteTime
