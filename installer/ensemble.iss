; Ensemble Windows x64 Installer (Inno Setup 6)
; Supports choosing BOTH the installation directory and the data directory
; without forcing user data onto C:.

#define MyAppName "Ensemble"
#define MyAppVersion "0.5.0"
#define MyAppPublisher "Ensemble"
#define MyAppExeName "Ensemble.exe"
#ifndef SourceDir
  #define SourceDir "..\dist\Ensemble-Portable-x64"
#endif
#ifndef OutputDir
  #define OutputDir "..\dist"
#endif

[Setup]
AppId={{8F9D4E7B-54C6-4A28-928A-2B9E5C7C0310}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={localappdata}\Programs\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
DisableDirPage=no
UsePreviousAppDir=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir={#OutputDir}
OutputBaseFilename=Ensemble-Setup-x64
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
SetupIconFile=..\desktop\workspace.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
CloseApplications=yes
VersionInfoVersion={#MyAppVersion}.0
VersionInfoProductName={#MyAppName}
VersionInfoProductVersion={#MyAppVersion}.0
VersionInfoCompany={#MyAppPublisher}
VersionInfoDescription=Ensemble Windows Setup

[Languages]
Name: "chinesesimplified"; MessagesFile: "compiler:Default.isl"

[Messages]
chinesesimplified.SelectDirLabel3=安装向导将把 Ensemble 程序安装到以下文件夹，你可以自由选择任意磁盘（不限于 C 盘）。

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "快捷方式："; Flags: unchecked

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Excludes: "paths.json,data\*"; Flags: ignoreversion recursesubdirs createallsubdirs
#if FileExists("..\redist\MicrosoftEdgeWebView2Setup.exe")
Source: "..\redist\MicrosoftEdgeWebView2Setup.exe"; DestDir: "{tmp}"; Flags: dontcopy
#endif

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "立即启动 {#MyAppName}"; Flags: nowait postinstall skipifsilent

[Code]
var
  DataDirPage: TInputDirWizardPage;
  DataDirUserEdited: Boolean;
  LastAppDir: String;
  RemoveDataOnUninstall: Boolean;

function EscapeJsonString(const S: String): String;
var
  I: Integer;
  Ch: Char;
begin
  Result := '';
  for I := 1 to Length(S) do
  begin
    Ch := S[I];
    if Ch = '\' then
      Result := Result + '\\'
    else if Ch = '"' then
      Result := Result + '\"'
    else
      Result := Result + Ch;
  end;
end;

function ExtractJsonDataDir(const Path: String): String;
var
  Lines: TArrayOfString;
  Text, Key, Rest: String;
  P, Q, I: Integer;
begin
  Result := '';
  if not FileExists(Path) then Exit;
  if not LoadStringsFromFile(Path, Lines) then Exit;
  Text := '';
  for I := 0 to GetArrayLength(Lines) - 1 do
    Text := Text + Lines[I];
  Key := '"dataDir"';
  P := Pos(Key, Text);
  if P = 0 then Exit;
  Rest := Copy(Text, P + Length(Key), Length(Text));
  P := Pos(':', Rest);
  if P = 0 then Exit;
  Rest := Trim(Copy(Rest, P + 1, Length(Rest)));
  if (Length(Rest) = 0) or (Rest[1] <> '"') then Exit;
  Delete(Rest, 1, 1);
  Q := 1;
  while Q <= Length(Rest) do
  begin
    if (Rest[Q] = '\') and (Q < Length(Rest)) then
    begin
      Result := Result + Rest[Q + 1];
      Q := Q + 2;
    end
    else if Rest[Q] = '"' then
      Break
    else
    begin
      Result := Result + Rest[Q];
      Q := Q + 1;
    end;
  end;
end;

function IsProtectedProgramDir(const Dir: String): Boolean;
var
  LowDir, Pf64, Pf32, WinDir: String;
begin
  LowDir := Lowercase(RemoveBackslashUnlessRoot(Dir));
  Pf64 := Lowercase(RemoveBackslashUnlessRoot(ExpandConstant('{commonpf}')));
  Pf32 := Lowercase(RemoveBackslashUnlessRoot(ExpandConstant('{commonpf32}')));
  WinDir := Lowercase(RemoveBackslashUnlessRoot(ExpandConstant('{win}')));
  Result :=
    (Pos(Pf64, LowDir) = 1) or
    (Pos(Pf32, LowDir) = 1) or
    (Pos(WinDir, LowDir) = 1);
end;

function IsDriveRoot(const Dir: String): Boolean;
var
  Clean: String;
begin
  Clean := RemoveBackslashUnlessRoot(Dir);
  Result := (Length(Clean) = 3) and (Clean[2] = ':') and (Clean[3] = '\');
end;

function TestDirWritable(const Dir: String): Boolean;
var
  ProbeFile: String;
  Created: Boolean;
begin
  Result := False;
  Created := False;
  try
    if not DirExists(Dir) then
    begin
      if not ForceDirectories(Dir) then Exit;
      Created := True;
    end;
    ProbeFile := AddBackslash(Dir) + '.ensemble-write-test.tmp';
    if SaveStringToFile(ProbeFile, 'ok', False) then
    begin
      DeleteFile(ProbeFile);
      Result := True;
    end;
  except
    Result := False;
  end;
  if Created and (not Result) then
    RemoveDir(Dir);
end;

function SuggestDataDir(const AppDir: String): String;
begin
  if IsProtectedProgramDir(AppDir) then
    Result := ExpandConstant('{localappdata}\Ensemble')
  else
    Result := AddBackslash(RemoveBackslashUnlessRoot(AppDir)) + 'data';
end;

function HasWebView2Runtime(): Boolean;
var
  Key64, Key32, Val: String;
begin
  Key64 := 'SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';
  Key32 := 'SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';
  Result := False;
  if RegQueryStringValue(HKLM, Key64, 'pv', Val) and (Val <> '') and (Val <> '0.0.0.0') then
    Result := True
  else if RegQueryStringValue(HKCU, Key32, 'pv', Val) and (Val <> '') and (Val <> '0.0.0.0') then
    Result := True
  else if RegQueryStringValue(HKLM, Key32, 'pv', Val) and (Val <> '') and (Val <> '0.0.0.0') then
    Result := True;
end;

procedure InitializeWizard();
var
  OldData, OldPathsFile: String;
begin
  DataDirPage := CreateInputDirPage(
    wpSelectDir,
    '选择数据存储目录',
    '选择会话记录、草稿、备份与浏览器缓存的存放位置。',
    '默认跟随程序安装目录，不会强制写入 C 盘。你也可以选择其他磁盘的文件夹。' + #13#10 +
    '注意：若程序安装在 Program Files 等只读目录中，必须另选普通用户可写的数据目录。',
    False,
    'EnsembleData'
  );
  DataDirPage.Add('数据存储目录：');
  LastAppDir := WizardDirValue;
  DataDirUserEdited := False;

  OldPathsFile := AddBackslash(WizardDirValue) + 'paths.json';
  OldData := ExtractJsonDataDir(OldPathsFile);
  if OldData <> '' then
  begin
    if (Length(OldData) >= 2) and (OldData[2] = ':') then
      DataDirPage.Values[0] := OldData
    else
      DataDirPage.Values[0] := AddBackslash(WizardDirValue) + OldData;
    DataDirUserEdited := True;
  end
  else
    DataDirPage.Values[0] := SuggestDataDir(WizardDirValue);
end;

procedure CurPageChanged(CurPageID: Integer);
begin
  if (CurPageID = DataDirPage.ID) and (not DataDirUserEdited) and (LastAppDir <> WizardDirValue) then
  begin
    DataDirPage.Values[0] := SuggestDataDir(WizardDirValue);
    LastAppDir := WizardDirValue;
  end;
end;

function NextButtonClick(CurPageID: Integer): Boolean;
var
  AppDir, DataDir: String;
begin
  Result := True;
  if CurPageID = DataDirPage.ID then
  begin
    AppDir := RemoveBackslashUnlessRoot(WizardDirValue);
    DataDir := RemoveBackslashUnlessRoot(Trim(DataDirPage.Values[0]));
    if DataDir = '' then
    begin
      MsgBox('请选择有效的数据存储目录。', mbError, MB_OK);
      Result := False;
      Exit;
    end;
    if Copy(DataDir, 1, 2) = '\\' then
    begin
      MsgBox('数据目录不支持网络共享路径，请选择本机磁盘目录。', mbError, MB_OK);
      Result := False;
      Exit;
    end;
    if IsDriveRoot(DataDir) then
    begin
      MsgBox('请不要直接选择磁盘根目录，请指定一个子文件夹（例如 D:\EnsembleData）。', mbError, MB_OK);
      Result := False;
      Exit;
    end;
    if CompareText(AppDir, DataDir) = 0 then
    begin
      MsgBox('数据目录不能与程序安装目录完全相同，建议使用其子目录（如 ...\data）或其他文件夹。', mbError, MB_OK);
      Result := False;
      Exit;
    end;
    if IsProtectedProgramDir(DataDir) then
    begin
      MsgBox('数据目录不能放在 Program Files 或 Windows 系统目录中，请选择可写目录。', mbError, MB_OK);
      Result := False;
      Exit;
    end;
    if not TestDirWritable(DataDir) then
    begin
      MsgBox('无法写入所选数据目录，请更换有普通用户写权限的文件夹。', mbError, MB_OK);
      Result := False;
      Exit;
    end;
    DataDirUserEdited := True;
  end;
end;

procedure WritePathsConfig();
var
  AppDir, DataDir, StoredDir, Mode, Json, OutFile: String;
  AppPrefix: String;
begin
  AppDir := RemoveBackslashUnlessRoot(ExpandConstant('{app}'));
  DataDir := RemoveBackslashUnlessRoot(Trim(DataDirPage.Values[0]));
  AppPrefix := AddBackslash(AppDir);
  if CompareText(Copy(DataDir, 1, Length(AppPrefix)), AppPrefix) = 0 then
  begin
    StoredDir := Copy(DataDir, Length(AppPrefix) + 1, Length(DataDir));
    Mode := 'portable';
  end
  else
  begin
    StoredDir := DataDir;
    Mode := 'custom';
  end;
  Json := '{"mode":"' + Mode + '","dataDir":"' + EscapeJsonString(StoredDir) + '"}';
  OutFile := AppPrefix + 'paths.json';
  SaveStringToFile(OutFile, Json, False);
  ForceDirectories(DataDir);
end;

procedure InstallWebView2OrPrompt();
var
  InstallerPath: String;
  ResultCode: Integer;
  Installed: Boolean;
begin
  Installed := False;
#if FileExists("..\redist\MicrosoftEdgeWebView2Setup.exe")
  if not WizardSilent() then
    WizardForm.StatusLabel.Caption := '正在安装 Microsoft Edge WebView2 Runtime...';
  ExtractTemporaryFile('MicrosoftEdgeWebView2Setup.exe');
  InstallerPath := ExpandConstant('{tmp}\MicrosoftEdgeWebView2Setup.exe');
  if Exec(InstallerPath, '/silent /install', '', SW_HIDE, ewWaitUntilTerminated, ResultCode) and (ResultCode = 0) and HasWebView2Runtime() then
    Installed := True;
#endif
  if not Installed then
  begin
    if MsgBox(
      '未检测到 Microsoft Edge WebView2 Runtime（或自动安装未完成）。' + #13#10 +
      '是否立即打开微软官方下载页面？' + #13#10 + #13#10 +
      'https://go.microsoft.com/fwlink/p/?LinkId=2124703',
      mbInformation, MB_YESNO
    ) = IDYES then
      ShellExec('open', 'https://go.microsoft.com/fwlink/p/?LinkId=2124703', '', '', SW_SHOWNORMAL, ewNoWait, ResultCode);
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
  begin
    WritePathsConfig();
    if not HasWebView2Runtime() then
      InstallWebView2OrPrompt();
  end;
end;

function InitializeUninstall(): Boolean;
var
  DataDir: String;
begin
  Result := True;
  RemoveDataOnUninstall := False;
  DataDir := ExtractJsonDataDir(AddBackslash(ExpandConstant('{app}')) + 'paths.json');
  if DataDir <> '' then
  begin
    if not ((Length(DataDir) >= 2) and (DataDir[2] = ':')) then
      DataDir := AddBackslash(ExpandConstant('{app}')) + DataDir;
    if DirExists(DataDir) then
    begin
      if MsgBox(
        '是否同时删除数据存储目录？' + #13#10 + DataDir + #13#10 + #13#10 +
        '点击「否」将保留全部会话记录、草稿与备份（推荐）。',
        mbConfirmation, MB_YESNO or MB_DEFBUTTON2
      ) = IDYES then
        RemoveDataOnUninstall := True;
    end;
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  DataDir: String;
begin
  if (CurUninstallStep = usPostUninstall) and RemoveDataOnUninstall then
  begin
    DataDir := ExtractJsonDataDir(AddBackslash(ExpandConstant('{app}')) + 'paths.json');
    if DataDir <> '' then
    begin
      if not ((Length(DataDir) >= 2) and (DataDir[2] = ':')) then
        DataDir := AddBackslash(ExpandConstant('{app}')) + DataDir;
      if (not IsDriveRoot(DataDir)) and DirExists(DataDir) then
        DelTree(DataDir, True, True, True);
    end;
  end;
end;
