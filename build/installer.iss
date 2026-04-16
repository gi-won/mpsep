#define MyAppName "MPSEP"
#define MyAppVersion "0.9.8.5"
#define MyAppPublisher "Cellesta Soft"
#define MyAppURL "https://github.com/cellesta-soft/mpsep"
#define MyAppExeName "MPSEP.exe"
#define MyDistDir "..\dist_opt\MPSEP"

[Setup]
AppId={{8A5B2A5C-2EE9-4A3A-A80E-99C873362C80}}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
DefaultDirName={commonpf}\{#MyAppName}
DefaultGroupName={#MyAppName}
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName}
UninstallFilesDir={commonappdata}\MPSEP\uninstall
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=admin
OutputDir=.
OutputBaseFilename=MPSEP_Setup_v{#MyAppVersion}
SetupIconFile=..\resources\icons\app.ico
VersionInfoVersion={#MyAppVersion}
VersionInfoCompany={#MyAppPublisher}
VersionInfoProductName={#MyAppName}

[Languages]
Name: "korean"; MessagesFile: "compiler:Languages\Korean.isl"

[Tasks]
Name: "desktopicon"; Description: "바탕화면 바로가기 생성"; GroupDescription: "추가 작업:";

[Files]
Source: "{#MyDistDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\{cm:UninstallProgram,{#MyAppName}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}"

[Code]
function TryGetDeleteUserDataSwitch(var DeleteUserData: Boolean): Boolean;
var
  Tail: String;
begin
  Tail := Uppercase(GetCmdTail);
  if Pos('/DELETEUSERDATA=1', Tail) > 0 then
  begin
    DeleteUserData := True;
    Result := True;
    exit;
  end;
  if Pos('/DELETEUSERDATA=0', Tail) > 0 then
  begin
    DeleteUserData := False;
    Result := True;
    exit;
  end;
  Result := False;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  UserDataDir: String;
  DeleteUserData: Boolean;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    UserDataDir := ExpandConstant('{localappdata}\MPSEP');
    if DirExists(UserDataDir) then
    begin
      if TryGetDeleteUserDataSwitch(DeleteUserData) then
      begin
        if DeleteUserData then
          DelTree(UserDataDir, True, True, True);
        exit;
      end;

      if MsgBox('사용자 설정 및 로그 파일도 삭제하시겠습니까?' + #13#10 +
                '(' + UserDataDir + ')',
                mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
      begin
        DelTree(UserDataDir, True, True, True);
      end;
    end;
  end;
end;
