; Compiled by build_installer.py. For the current user only: no administrator rights.
[Setup]
AppId=CubeHub
AppName=Cube Hub
AppVersion={#Version}
AppVerName=Cube Hub {#Version}
AppPublisher=MaXelDev
AppPublisherURL=https://github.com/MaXelDev/cube-hub
DefaultDirName={localappdata}\cube-hub
DisableDirPage=yes
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
OutputBaseFilename=CubeHub-Setup-{#Version}
SetupIconFile={#App}\resources\icon.ico
UninstallDisplayIcon={app}\resources\icon.ico
WizardStyle=modern
Compression=lzma2/max
SolidCompression=yes
CloseApplications=no

[Languages]
Name: "fr"; MessagesFile: "compiler:Languages\French.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
fr.Running=Cube Hub est ouvert. L'installation va le fermer, ainsi que les sessions Claude ouvertes dedans (elles pourront reprendre ensuite). Continuer ?
en.Running=Cube Hub is open. Setup will close it, with the Claude sessions running in it (they can be resumed later). Continue?
fr.StillRunning=Cube Hub ne se ferme pas. Quitte-le (clic droit sur le cube près de l'horloge), puis recommence.
en.StillRunning=Cube Hub does not close. Quit it (right click on the cube near the clock), then try again.

[InstallDelete]
; Files of the previous version.
Type: filesandordirs; Name: "{app}\cubehub"
Type: filesandordirs; Name: "{app}\web"
Type: filesandordirs; Name: "{app}\resources"
Type: filesandordirs; Name: "{app}\runtime"

[Files]
Source: "{#App}\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
; The AppUserModelID is also in cubehub/app.py: Windows groups the app's windows under this entry.
Name: "{autoprograms}\Cube Hub"; Filename: "{app}\runtime\pythonw.exe"; Parameters: """{app}\CubeHub.pyw"""; WorkingDir: "{%USERPROFILE}"; IconFilename: "{app}\resources\icon.ico"; AppUserModelID: "MaXelDev.CubeHub"

[Run]
Filename: "{app}\runtime\pythonw.exe"; Parameters: """{app}\CubeHub.pyw"""; WorkingDir: "{%USERPROFILE}"; Description: "{cm:LaunchProgram,Cube Hub}"; Flags: postinstall nowait skipifsilent

[UninstallRun]
Filename: "{app}\runtime\python.exe"; Parameters: """{app}\uninstall_cleanup.py"""; WorkingDir: "{app}"; Flags: runhidden; RunOnceId: "Cleanup"

[UninstallDelete]
; Python's caches.
Type: filesandordirs; Name: "{app}"

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: none; ValueName: "Cube Hub"; Flags: dontcreatekey uninsdeletevalue

[Code]
// The app keeps this file open while it runs.
function IsAppRunning: Boolean;
var
  Lock: String;
begin
  Lock := ExpandConstant('{userappdata}\cube-hub\app.lock');
  Result := FileExists(Lock) and not DeleteFile(Lock);
end;

function StopApp: Boolean;
var
  Code, I: Integer;
begin
  if IsAppRunning then
    Exec(ExpandConstant('{app}\runtime\pythonw.exe'), ExpandConstant('"{app}\CubeHub.pyw" --quit'), '', SW_HIDE, ewWaitUntilTerminated, Code);
  for I := 1 to 50 do
  begin
    if not IsAppRunning then
      Break;
    Sleep(200);
  end;
  Result := not IsAppRunning;
  if Result then
    Sleep(500);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  if IsAppRunning and (SuppressibleMsgBox(CustomMessage('Running'), mbConfirmation, MB_OKCANCEL, IDOK) <> IDOK) then
    Result := CustomMessage('StillRunning')
  else if not StopApp then
    Result := CustomMessage('StillRunning');
end;

function InitializeUninstall: Boolean;
begin
  Result := StopApp;
  if not Result then
    SuppressibleMsgBox(CustomMessage('StillRunning'), mbError, MB_OK, IDOK);
end;
