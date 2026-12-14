; Inno Setup script for Shelf Server on Windows. Build after PyInstaller (and ffmpeg) have
; filled dist\Shelf Server:
;   iscc /DAppVersion=0.6.0 packaging\windows\installer.iss
; It installs for the current user only (no administrator needed), adds Start menu
; shortcuts, and starts Shelf Server at the end.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{6C0B3D2E-7A51-4F0E-9C61-5E1F0A7B2D44}
AppName=Shelf Server
AppVersion={#AppVersion}
AppPublisher=Spinjitsudoom
AppPublisherURL=https://github.com/Spinjitsudoom/shelf
DefaultDirName={localappdata}\Programs\Shelf Server
DefaultGroupName=Shelf Server
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\..\dist
OutputBaseFilename=Shelf-Server-Setup-{#AppVersion}
SetupIconFile=..\..\desktop\build\icon.ico
UninstallDisplayIcon={app}\Shelf Server.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=force
RestartApplications=no

[Files]
Source: "..\..\dist\Shelf Server\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\Shelf Server"; Filename: "{app}\Shelf Server.exe"
Name: "{group}\Open Shelf"; Filename: "http://localhost:4533/"

[Run]
Filename: "{app}\Shelf Server.exe"; Description: "Start Shelf Server"; Flags: nowait postinstall skipifsilent
; An update (run silently by Shelf itself): start it again in the background.
Filename: "{app}\Shelf Server.exe"; Parameters: "--background"; Flags: nowait; Check: WizardSilent

[Code]
// Shelf Server must be closed before its files are replaced.
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code: Integer;
begin
  // Asked first, so the tray takes its icon away (one killed outright leaves a dead icon in the
  // notification area). Only a tray that answers --quit holds this mutex: an older one is
  // closed by taskkill alone.
  if CheckForMutexes('Local\ShelfServerTray') and FileExists(ExpandConstant('{app}\Shelf Server.exe')) then
    Exec(ExpandConstant('{app}\Shelf Server.exe'), '--quit', '', SW_HIDE, ewWaitUntilTerminated, Code);
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM "Shelf Server.exe" /IM shelf-server.exe', '', SW_HIDE, ewWaitUntilTerminated, Code);
  Sleep(1000);
  Result := '';
end;

[UninstallRun]
Filename: "{app}\Shelf Server.exe"; Parameters: "--quit"; Flags: runhidden; RunOnceId: "QuitShelf"
Filename: "taskkill.exe"; Parameters: "/F /IM shelf-server.exe /IM ""Shelf Server.exe"""; Flags: runhidden; RunOnceId: "StopShelf"

[UninstallDelete]
; Settings and the library database (in %LOCALAPPDATA%\Shelf) are kept, so reinstalling
; picks up where it left off. Delete that folder by hand to remove them too.
Type: filesandordirs; Name: "{app}"

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueName: "Shelf Server"; Flags: uninsdeletevalue dontcreatekey
