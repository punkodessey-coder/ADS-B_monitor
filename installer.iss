#define MyAppName "ADS-B Monitor"
#define MyAppVersion "0.3.0"
#define MyAppPublisher "punkodessey-coder"
#define MyAppExeName "ADS-B-Monitor.exe"
[Setup]
AppId={{A4C73B71-7D21-47C4-9D8B-0A2D8F37D04B}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\ADS-B Monitor
DefaultGroupName=ADS-B Monitor
OutputDir=dist
OutputBaseFilename=ADS-B-Monitor-Setup
Compression=lzma
SolidCompression=yes
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64
UninstallDisplayIcon={app}\{#MyAppExeName}
[Files]
Source: "dist\ADS-B-Monitor\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
[Icons]
Name: "{group}\ADS-B Monitor"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\ADS-B Monitor"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon
[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional icons:"
[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Launch ADS-B Monitor"; Flags: postinstall nowait skipifsilent
