[Setup]
AppName=VifSync
AppVersion=1.0.4
AppPublisher=Philippe LEVEQUE
DefaultDirName={autopf}\VifSync
PrivilegesRequired=lowest
OutputBaseFilename=VifSync_1.0.4_setup

SetupIconFile=vifsync.ico
UninstallDisplayIcon={app}\VifSync.exe

[Languages]
Name: "french"; MessagesFile: "compiler:Languages\French.isl"

[Tasks]
Name: "desktopicon"; Description: "Créer une icône sur le bureau"

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: none; ValueName: "VifSync"; Flags: uninsdeletevalue

[Files]
Source: "dist\VifSync\*"; DestDir: "{app}"; Flags: recursesubdirs

[Icons]
Name: "{autoprograms}\VifSync"; Filename: "{app}\VifSync.exe"
Name: "{autodesktop}\VifSync"; Filename: "{app}\VifSync.exe"; Tasks: desktopicon
