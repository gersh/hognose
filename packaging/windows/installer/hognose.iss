; The Windows installer: iscc /DAppVersion=0.1.0 /DStage=DIR installer\hognose.iss
; DIR holds Hognose.exe, Hognose.exe.config, hognose-rootfs.tar.gz, hognose-rootfs.version,
; LICENSE.txt and hognose.ico. It installs for the current user, without administrator rights;
; only turning on WSL, if it is off, asks for them (and then a restart).
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef Stage
  #define Stage "..\stage"
#endif

[Setup]
AppId={{6F1C5A2E-4B7D-4E39-9C1A-2D8E5B0F7A31}
AppName=Hognose
AppVersion={#AppVersion}
AppPublisher=The Hognose contributors
AppPublisherURL=https://github.com/gersh/hognose
AppSupportURL=https://github.com/gersh/hognose/issues
DefaultDirName={localappdata}\Programs\Hognose
DefaultGroupName=Hognose
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64os
ArchitecturesInstallIn64BitMode=x64os
; WSL's --install and --import --version 2 need Windows 10 2004 or later.
MinVersion=10.0.19041
OutputDir=..\out
OutputBaseFilename=Hognose-{#AppVersion}-windows-x64-setup
SetupIconFile={#Stage}\hognose.ico
UninstallDisplayIcon={app}\Hognose.exe
LicenseFile={#Stage}\LICENSE.txt
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes

[Files]
Source: "{#Stage}\Hognose.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#Stage}\Hognose.exe.config"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#Stage}\hognose-rootfs.tar.gz"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#Stage}\hognose-rootfs.version"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#Stage}\LICENSE.txt"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\Hognose"; Filename: "{app}\Hognose.exe"
Name: "{autodesktop}\Hognose"; Filename: "{app}\Hognose.exe"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Run]
Filename: "{app}\Hognose.exe"; Description: "Open Hognose"; Flags: nowait postinstall skipifsilent; Check: WslReady

[UninstallRun]
; The app's Linux, with its cookies. Fails quietly if it was never set up.
Filename: "{sys}\wsl.exe"; Parameters: "--unregister Hognose"; Flags: runhidden; RunOnceId: "UnregisterHognose"

[UninstallDelete]
Type: filesandordirs; Name: "{localappdata}\Hognose"

[Code]
var
  WslWasReady: Boolean;
  Restart: Boolean;

function WslReady(): Boolean;
begin
  Result := WslWasReady;
end;

function CheckWsl(): Boolean;
var
  Code: Integer;
begin
  Result := FileExists(ExpandConstant('{sys}\wsl.exe')) and
    Exec(ExpandConstant('{sys}\wsl.exe'), '--status', '', SW_HIDE, ewWaitUntilTerminated, Code) and (Code = 0);
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Code: Integer;
begin
  if CurStep <> ssPostInstall then Exit;
  WslWasReady := CheckWsl();
  if WslWasReady or WizardSilent() then Exit;
  if MsgBox('Hognose runs in the Windows Subsystem for Linux (WSL), which is not turned on yet.' + #13#10#13#10 +
            'Turn it on now? Windows will ask for permission, download WSL, and then need a restart.',
            mbConfirmation, MB_YESNO) = IDYES then
  begin
    if ShellExec('runas', ExpandConstant('{sys}\wsl.exe'), '--install --no-distribution', '', SW_SHOW, ewWaitUntilTerminated, Code) and (Code = 0) then
      Restart := True
    else
      MsgBox('WSL could not be turned on (code ' + IntToStr(Code) + '). Open PowerShell as administrator and run' + #13#10#13#10 +
             '    wsl --install --no-distribution' + #13#10#13#10 + 'then restart Windows and open Hognose.', mbError, MB_OK);
  end;
end;

function NeedRestart(): Boolean;
begin
  Result := Restart;
end;
