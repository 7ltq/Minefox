#ifndef ProductVersion
  #error ProductVersion must be supplied by build-installer.ps1
#endif
#ifndef SourceDir
  #error SourceDir must be supplied by build-installer.ps1
#endif
#ifndef OutputDir
  #error OutputDir must be supplied by build-installer.ps1
#endif

[Setup]
AppId={{579F430F-ECA3-431B-8BB3-A198519B8A88}
AppName=Minefox
AppVersion={#ProductVersion}
AppVerName=Minefox {#ProductVersion} Preview
AppPublisher=Minefox contributors
AppPublisherURL=https://github.com/7ltq/Minefox
AppSupportURL=https://github.com/7ltq/Minefox/issues
AppUpdatesURL=https://github.com/7ltq/Minefox/releases
DefaultDirName={localappdata}\Programs\Minefox
DefaultGroupName=Minefox
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.19041
WizardStyle=modern
SetupIconFile=..\gecko\branding\minefox.ico
UninstallDisplayIcon={app}\Minefox.exe
InfoBeforeFile=INSTALL-NOTICE.txt
OutputDir={#OutputDir}
OutputBaseFilename=Minefox-Setup-{#ProductVersion}-windows-x64
Compression=lzma2/fast
SolidCompression=yes
CloseApplications=yes
RestartApplications=no
Uninstallable=yes
ChangesAssociations=yes
VersionInfoVersion={#ProductVersion}
VersionInfoDescription=Minefox Installer
VersionInfoProductName=Minefox
VersionInfoCompany=Minefox contributors

[Languages]
Name: english; MessagesFile: compiler:Default.isl

[Tasks]
Name: desktopicon; Description: Create a desktop shortcut; Flags: unchecked

[Files]
Source: {#SourceDir}\*; DestDir: {app}; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: {group}\Minefox; Filename: {app}\Minefox.exe; WorkingDir: {app}; IconFilename: {app}\Minefox.exe; AppUserModelID: Minefox.Desktop
Name: {autodesktop}\Minefox; Filename: {app}\Minefox.exe; WorkingDir: {app}; IconFilename: {app}\Minefox.exe; AppUserModelID: Minefox.Desktop; Tasks: desktopicon

; Register an available browser. Never write protected UserChoice keys or change defaults.
[Registry]
Root: HKCU; Subkey: Software\Clients\StartMenuInternet\Minefox; ValueType: string; ValueData: Minefox; Flags: uninsdeletekey
Root: HKCU; Subkey: Software\Clients\StartMenuInternet\Minefox\DefaultIcon; ValueType: string; ValueData: """{app}\Minefox.exe"",0"
Root: HKCU; Subkey: Software\Clients\StartMenuInternet\Minefox\shell\open\command; ValueType: string; ValueData: """{app}\Minefox.exe"""
Root: HKCU; Subkey: Software\Clients\StartMenuInternet\Minefox\Capabilities; ValueType: string; ValueName: ApplicationName; ValueData: Minefox
Root: HKCU; Subkey: Software\Clients\StartMenuInternet\Minefox\Capabilities; ValueType: string; ValueName: ApplicationDescription; ValueData: Minefox web browser
Root: HKCU; Subkey: Software\Clients\StartMenuInternet\Minefox\Capabilities; ValueType: string; ValueName: ApplicationIcon; ValueData: """{app}\Minefox.exe"",0"
Root: HKCU; Subkey: Software\Clients\StartMenuInternet\Minefox\Capabilities\FileAssociations; ValueType: string; ValueName: .html; ValueData: MinefoxHTML
Root: HKCU; Subkey: Software\Clients\StartMenuInternet\Minefox\Capabilities\FileAssociations; ValueType: string; ValueName: .htm; ValueData: MinefoxHTML
Root: HKCU; Subkey: Software\Clients\StartMenuInternet\Minefox\Capabilities\URLAssociations; ValueType: string; ValueName: http; ValueData: MinefoxURL
Root: HKCU; Subkey: Software\Clients\StartMenuInternet\Minefox\Capabilities\URLAssociations; ValueType: string; ValueName: https; ValueData: MinefoxURL
Root: HKCU; Subkey: Software\RegisteredApplications; ValueType: string; ValueName: Minefox; ValueData: Software\Clients\StartMenuInternet\Minefox\Capabilities; Flags: uninsdeletevalue
Root: HKCU; Subkey: Software\Classes\MinefoxHTML; ValueType: string; ValueData: Minefox HTML document; Flags: uninsdeletekey
Root: HKCU; Subkey: Software\Classes\MinefoxHTML\DefaultIcon; ValueType: string; ValueData: """{app}\Minefox.exe"",0"
Root: HKCU; Subkey: Software\Classes\MinefoxHTML\shell\open\command; ValueType: string; ValueData: """{app}\Minefox.exe"" -- ""%1"""
Root: HKCU; Subkey: Software\Classes\MinefoxURL; ValueType: string; ValueData: Minefox URL; Flags: uninsdeletekey
Root: HKCU; Subkey: Software\Classes\MinefoxURL; ValueType: string; ValueName: URL Protocol; ValueData: ""
Root: HKCU; Subkey: Software\Classes\MinefoxURL\DefaultIcon; ValueType: string; ValueData: """{app}\Minefox.exe"",0"
Root: HKCU; Subkey: Software\Classes\MinefoxURL\shell\open\command; ValueType: string; ValueData: """{app}\Minefox.exe"" -- ""%1"""

[Run]
Filename: {app}\Minefox.exe; Description: Launch Minefox; Flags: nowait postinstall skipifsilent

; Profiles live outside {app}. There is deliberately no profile-delete action.

[Run]
Filename: {app}\Minefox.exe; Parameters: "--profile-dir ""{param:MINEFOXPROFILE|}"""; Flags: nowait; Check: IsMinefoxUpdate

[Code]
function IsMinefoxUpdate: Boolean;
begin
  Result := ExpandConstant('{param:MINEFOXUPDATE|0}') = '1';
end;
