#ifndef AppVersion
  #error AppVersion must be supplied by the build script
#endif
[Setup]
AppId={{EAAAE3B0-D298-43AD-9B33-C0A4AF15C826}
AppName=DBD Tracker
AppVersion={#AppVersion}
AppPublisher=DBD Tracker
AppPublisherURL=https://github.com/awsyoo/dbd-tracker
AppSupportURL=https://github.com/awsyoo/dbd-tracker/issues
AppUpdatesURL=https://github.com/awsyoo/dbd-tracker/releases/latest
DefaultDirName={localappdata}\Programs\DBD Tracker
DefaultGroupName=DBD Tracker
DisableProgramGroupPage=yes
DisableWelcomePage=no
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
OutputDir=..\release
OutputBaseFilename=DBD-Tracker-{#AppVersion}-Windows-x64-Setup
SetupIconFile=..\assets\logo.ico
UninstallDisplayIcon={app}\DBDTracker.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no
AppMutex=Local\DBDTrackerInstalled
SetupMutex=Local\DBDTrackerSetup
VersionInfoVersion={#AppVersion}
VersionInfoDescription=DBD Tracker Windows Installer
LicenseFile=..\LICENSE

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "..\dist\DBDTracker\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[InstallDelete]
Type: files; Name: "{autoprograms}\DBD Tracker (Qt).lnk"
Type: filesandordirs; Name: "{app}\_internal\PySide6"
Type: filesandordirs; Name: "{app}\_internal\shiboken6"

[Icons]
Name: "{autoprograms}\DBD Tracker"; Filename: "{app}\DBDTracker.exe"; WorkingDir: "{app}"
Name: "{autodesktop}\DBD Tracker"; Filename: "{app}\DBDTracker.exe"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\DBDTracker.exe"; Description: "{cm:LaunchProgram,DBD Tracker}"; Flags: nowait postinstall skipifsilent
Filename: "{app}\DBDTracker.exe"; Flags: nowait skipifnotsilent; Check: RestartTracker

[Code]
function RestartTracker: Boolean;
begin
  Result := ExpandConstant('{param:restarttracker|0}') = '1';
end;
