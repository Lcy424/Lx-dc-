#define App "研迹 Paper2Lab"
#define Offline "MicrosoftEdgeWebView2RuntimeInstallerX64.exe"

[Setup]
AppId={{6FB26D59-480E-4928-91EB-6FC5BDA32BF3}
AppMutex=Local\Paper2Lab-6FB26D59-480E-4928-91EB-6FC5BDA32BF3
AppName={#App}
AppVersion={#Version}
AppPublisher=Paper2Lab
VersionInfoVersion={#Version}.0
VersionInfoDescription={#App} 安装程序
VersionInfoCompany=Paper2Lab
DefaultDirName={localappdata}\Programs\Paper2Lab
DefaultGroupName={#App}
DisableProgramGroupPage=yes
DisableWelcomePage=no
DisableDirPage=no
PrivilegesRequired=lowest
SetupArchitecture=x64
ArchitecturesAllowed=x64os
ArchitecturesInstallIn64BitMode=x64os
MinVersion=10.0.19045
UninstallDisplayIcon={app}\Paper2Lab.exe
CloseApplications=no
RestartApplications=no
AllowNoIcons=yes
SetupIconFile={#Stage}\Paper2Lab.ico
WizardStyle=modern light
WizardImageFile={#Stage}\welcome.png
WizardSmallImageFile={#Stage}\small.png
Compression=lzma2/normal
SolidCompression=yes

[Languages]
Name: "zhcn"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"

[LangOptions]
DialogFontName=Microsoft YaHei UI
DialogFontSize=9
WelcomeFontName=Microsoft YaHei UI
WelcomeFontSize=14

[Messages]
WelcomeLabel1=欢迎安装研迹 Paper2Lab
WelcomeLabel2=阅读论文，核对实验，交接课题。%n%n仅为当前 Windows 用户安装。%n文献库单独保存在本机，更新或卸载时保留。%n%n若缺少 WebView2，将使用微软离线组件。
WizardSelectTasks=快捷方式
SelectTasksDesc=选择从哪里打开研迹。
SelectTasksLabel2=可从开始菜单启动，也可以创建桌面快捷方式。
SelectDirDesc=选择程序存放位置。
SelectDirLabel3=文献库会单独保存在当前用户的本机目录。
FinishedHeadingLabel=研迹已安装
FinishedLabel=打开“课题组”，导入上届留下的交接包，或先试用示例。%n%n更新或卸载时会保留本机文献库。
FinishedLabelNoIcons=请从安装目录运行 Paper2Lab.exe。更新或卸载时会保留本机文献库。
ConfirmUninstall=要卸载 %1 吗？%n%n文献、课题和询问记录会保留在本机，重新安装后可以继续使用。

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; Flags: unchecked

[Files]
Source: "{#Tools}\{#Offline}"; Flags: dontcopy nocompression
Source: "{#Stage}\Paper2Lab\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs

[Icons]
Name: "{group}\{#App}"; Filename: "{app}\Paper2Lab.exe"; WorkingDir: "{app}"
Name: "{userdesktop}\{#App}"; Filename: "{app}\Paper2Lab.exe"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\Paper2Lab.exe"; Description: "启动研迹 Paper2Lab"; Flags: postinstall nowait skipifsilent

[Code]
function HasWebViewAt(Hive: Integer): Boolean;
var
  Installed: String;
begin
  Result := RegQueryStringValue(Hive,
    'SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}',
    'pv', Installed) and (Installed <> '') and (Installed <> '0.0.0.0');
end;

function HasWebView: Boolean;
begin
  Result := HasWebViewAt(HKLM32) or HasWebViewAt(HKCU32);
end;

function CanUseDirectory(Dir: String): Boolean;
var
  Entry: TFindRec;
  Profile: String;
begin
  Result := False;
  Dir := AddBackslash(ExpandFileName(Dir));
  Profile := AddBackslash(ExpandConstant('{localappdata}\Paper2Lab'));
  if Pos(Uppercase(Profile), Uppercase(Dir)) = 1 then Exit;
  if not DirExists(Dir) then begin
    Result := True;
    Exit;
  end;
  if FileExists(Dir + 'Paper2Lab.exe') and FileExists(Dir + 'runtime\python312._pth')
      and FileExists(Dir + 'unins000.dat') then begin
    Result := True;
    Exit;
  end;
  if FindFirst(Dir + '*', Entry) then begin
    try
      repeat
        if (Entry.Name <> '.') and (Entry.Name <> '..') then Exit;
      until not FindNext(Entry);
    finally
      FindClose(Entry);
    end;
  end;
  Result := True;
end;

function UpdateReadyMemo(Space, NewLine, User, Dir, Kind, Parts, Group, Tasks: String): String;
begin
  Result := Dir + NewLine + NewLine + '本机文献库' + NewLine + Space +
    ExpandConstant('{localappdata}\Paper2Lab\data');
  if Tasks <> '' then Result := Result + NewLine + NewLine + Tasks;
  if not HasWebView then
    Result := Result + NewLine + NewLine + '将安装 Microsoft Edge WebView2 离线组件。';
  if not (FileExists(ExpandConstant('{sys}\msvcp140.dll')) and
          FileExists(ExpandConstant('{sys}\msvcp140_1.dll'))) then
    Result := Result + NewLine + NewLine +
      '使用照片识别和 Origin 接口需另装 Visual C++ v14 x64 运行库。详见“帮助 → 使用说明”。';
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ExitCode: Integer;
begin
  Result := '';
  if not CanUseDirectory(WizardDirValue) then begin
    Result := '请返回上一步，选择空文件夹或原安装目录。请勿安装到文献库中。';
    Exit;
  end;
  if not HasWebView then begin
    ExtractTemporaryFile('{#Offline}');
    if not Exec(ExpandConstant('{tmp}\{#Offline}'), '/silent /install', '',
                SW_HIDE, ewWaitUntilTerminated, ExitCode) or not HasWebView then
      Result := '未能安装 Microsoft Edge WebView2。请修复该组件后重试。';
  end;
end;
