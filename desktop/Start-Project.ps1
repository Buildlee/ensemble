#Requires -Version 7.2
# Drive the installed desktop's ordinary UI. No direct writes, extra worker or network listener.
[CmdletBinding(DefaultParameterSetName='Project')]
param(
    [Parameter(Mandatory,ParameterSetName='Project')] [string]$Project,
    [Parameter(Mandatory,ParameterSetName='Project')] [string]$RequirementFile,
    [Parameter(ParameterSetName='Project')] [switch]$Start,
    [Parameter(Mandatory,ParameterSetName='Status')] [switch]$Status
)

$ErrorActionPreference='Stop'
$program=Split-Path -Parent $PSScriptRoot
$exe=Join-Path $program 'Ensemble.exe'
$library=[IO.Path]::GetFullPath((Join-Path $program '..\..\work\多智能体工作台'))
$index=Join-Path $library 'library.json'
function Read-ProjectIndex {
    if(!(Test-Path -LiteralPath $index -PathType Leaf)){return @{active='';history=@()}}
    Get-Content -LiteralPath $index -Encoding utf8 -Raw | ConvertFrom-Json -AsHashtable
}
function Read-ProjectSession([string]$Key) {
    if($Key -cnotmatch '^[a-f0-9]{32}$'){throw '会话编号无效。'}
    $file=Join-Path $library "runs\$Key.json"
    $item=Get-Content -LiteralPath $file -Raw -Encoding utf8 | ConvertFrom-Json -AsHashtable
    if($item.id -cne $Key){throw '会话已切换。'}
    return $item
}
function Get-ProjectSummary($Run) {
    if(!$Run){return [pscustomobject]@{Status='idle'}}
    [pscustomobject]@{
        Session=$Run.id
        Project=$Run.project.name
        Status=$Run.status
        Generation=$Run.generation
        Members=$Run.team.members.Count
        Calls=$Run.turns.Count
        Messages=$Run.feed.Count
        Files=$Run.checks.Count
        PendingDecision=[bool]$Run.gate
        Updated=[DateTimeOffset]::FromUnixTimeMilliseconds($Run.updated).LocalDateTime
    }
}
$initial=Read-ProjectIndex
$current=if($initial.active){Read-ProjectSession $initial.active}
if($Status){Get-ProjectSummary $current;return}
if($current -and $current.status -notin @('done','archived')){throw '当前会话仍有待办。未切换项目或提交需求。'}
foreach($path in @($Project,$RequirementFile)){
    if($path -notmatch '^[A-Za-z]:[\\/]'){throw '请输入本机绝对路径。'}
}
$directory=Get-Item -LiteralPath $Project
$spec=Get-Item -LiteralPath $RequirementFile
if(!$directory.PSIsContainer -or $directory.LinkType -or !$directory.Parent){throw '请选择本地项目目录。'}
if($spec.PSIsContainer -or $spec.LinkType -or $spec.Extension -notin @('.txt','.md') -or $spec.Length -gt 26000){
    throw '需求文件必须是本机 UTF-8 的 .txt 或 .md 文件。'
}
$request=[IO.File]::ReadAllText($spec.FullName,[Text.UTF8Encoding]::new($false,$true)).Trim().ReplaceLineEndings("`n")
if(!$request -or $request.Length -gt 6000 -or $request.Contains([char]0)){throw '需求长度应在 1 至 6000 字符之间。'}

Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
if(!('ProjectDesktopWindow' -as [type])){
    Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class ProjectDesktopWindow {
    [DllImport("user32.dll")] public static extern bool ShowWindowAsync(IntPtr hwnd,int mode);
    [DllImport("user32.dll")] public static extern bool IsIconic(IntPtr hwnd);
}
'@
}
function Get-OrdinaryDesktop {
    $match=@(Get-CimInstance Win32_Process -Filter "Name='Ensemble.exe'" | Where-Object {
        $_.ExecutablePath -eq $exe -and $_.CommandLine -and $_.CommandLine -notmatch '--(profile|verify|measure)'
    })
    if($match.Count -gt 1){throw '检测到多个主窗口，已停止。'}
    if($match.Count){Get-Process -Id $match[0].ProcessId}
}
$desk=Get-OrdinaryDesktop
if(!$desk){
    Start-Process -FilePath $exe -ArgumentList '--minimized' -WorkingDirectory $program -WindowStyle Hidden
    $desk=Get-OrdinaryDesktop
}
if(!$desk){throw '未找到 Ensemble 主窗口。'}
for($i=0;$i -lt 60;$i++){
    $desk.Refresh()
    if($desk.MainWindowHandle -ne [IntPtr]::Zero -and $desk.MainWindowTitle -eq 'Ensemble'){break}
    if($desk.HasExited){throw '窗口已退出。'}
    Start-Sleep -Milliseconds 250
}
$handle=$desk.MainWindowHandle
if(!$handle -or $desk.Path -ne $exe -or $desk.MainWindowTitle -ne 'Ensemble'){throw '不是日常窗口。'}
if([ProjectDesktopWindow]::IsIconic($handle)){
    $null=[ProjectDesktopWindow]::ShowWindowAsync($handle,4)
    Start-Sleep -Milliseconds 600
}
$win=[System.Windows.Automation.AutomationElement]::FromHandle($handle)
function Find-ProjectControl([string]$Name){
    if($desk.HasExited -or $win.Current.ProcessId -ne $desk.Id){throw '原窗口已退出。'}
    $condition=[System.Windows.Automation.PropertyCondition]::new([System.Windows.Automation.AutomationElement]::AutomationIdProperty,$Name)
    $win.FindFirst([System.Windows.Automation.TreeScope]::Descendants,$condition)
}
function Wait-ProjectControl([string]$Name,[switch]$Ready){
    for($i=0;$i -lt 70;$i++){
        $element=Find-ProjectControl $Name
        if($element -and (!$Ready -or $element.Current.IsEnabled)){return $element}
        Start-Sleep -Milliseconds 200
    }
    throw "未就绪的控件 $Name。请查看 Ensemble 的当前状态。"
}
function Invoke-ProjectButton([string]$Name){
    $button=Wait-ProjectControl $Name -Ready
    $button.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke()
}
function Get-ProjectField([string]$Name){
    (Wait-ProjectControl $Name).GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern)
}
function Confirm-ProjectField([string]$Name, [string]$Expected) {
    # WebView2 updates its accessibility tree asynchronously, even after SetValue returns.
    for($i=0;$i -lt 30;$i++){
        Start-Sleep -Milliseconds 100
        $field=Get-ProjectField $Name
        if($field.Current.Value.ReplaceLineEndings([string][char]10) -ceq $Expected){return}
    }
    throw "控件 $Name 的内容未能核实，已停止。"
}
function Assert-FreeComposer {
    if((Find-ProjectControl 'drawer') -or (Find-ProjectControl 'closeCheck') -or (Find-ProjectControl 'attachmentShelf')){
        throw '窗口中有弹窗或待发附件，保留现场。'
    }
    if((Get-ProjectField 'prompt').Current.Value){throw '已有未发送的内容，已保留。'}
}
if((Find-ProjectControl 'drawer') -or (Find-ProjectControl 'closeCheck')){throw 'Ensemble 中有打开的面板，未更改。'}
$null=Wait-ProjectControl 'project' -Ready
Assert-FreeComposer
if((Read-ProjectIndex).active -ne $initial.active){throw '会话已切换。'}
Invoke-ProjectButton 'project'
$pathBox=Get-ProjectField 'folderInput'
$pathBox.SetValue($directory.FullName)
Confirm-ProjectField 'folderInput' $directory.FullName
Invoke-ProjectButton 'usePath'
$null=Wait-ProjectControl 'prompt' -Ready
function Assert-NewProject {
    $selected=Read-ProjectIndex
    if($selected.active -or $selected.project.path -ne $directory.FullName -or (Find-ProjectControl 'newRun')){
        throw '所选项目不匹配，或另一个任务已开始。'
    }
}
Assert-NewProject
Assert-FreeComposer
$inputBox=Get-ProjectField 'prompt'
$inputBox.SetValue($request)
Confirm-ProjectField 'prompt' $request
$null=Wait-ProjectControl 'sendButton' -Ready
if($inputBox.Current.Value.ReplaceLineEndings([string][char]10) -cne $request){throw '需求内容有变化，未发送。'}
if(!$Start){[pscustomobject]@{Project=$directory.Name;Status='draft'};return}
Assert-NewProject
if((Find-ProjectControl 'attachmentShelf') -or $inputBox.Current.Value.ReplaceLineEndings([string][char]10) -cne $request){
    throw '输入内容已变更，未发送。'
}
# Invoke at most once. A delayed receipt is never a reason to send the same work again.
Invoke-ProjectButton 'sendButton'
for($i=0;$i -lt 90;$i++){
    Start-Sleep -Milliseconds 200
    $after=Read-ProjectIndex
    if(!$after.active){continue}
    $session=Read-ProjectSession $after.active
    if($session.project.path -ne $directory.FullName -or $session.requirement -cne $request -or
       $initial.history.id -contains $session.id){throw '会话信息不匹配。请查看日常记录，勿重复发起。'}
    Get-ProjectSummary $session
    return
}
throw '未收到新的会话编号。请查看 Ensemble 是否有提示，未自动重试。'
