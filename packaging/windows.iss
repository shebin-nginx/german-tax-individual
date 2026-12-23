; Inno Setup recipe. Started by build.py.
[Setup]
AppId={{7C0B2B0E-5E0C-4B1E-9C55-7F3B5B0C2A61}
AppName=Steuermappe
AppVersion={#Version}
AppPublisherURL=https://github.com/shebin-nginx/german-tax-individual
DefaultDirName={autopf}\Steuermappe
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename=Steuermappe-{#Version}-windows-setup
SetupIconFile=..\build\icon.ico
UninstallDisplayIcon={app}\Steuermappe.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
; the program has no window, so it can only be closed by force. Every answer is saved at once, nothing is lost
CloseApplications=force
RestartApplications=no

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "de"; MessagesFile: "compiler:Languages\German.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; Flags: unchecked

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\Steuermappe\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Steuermappe"; Filename: "{app}\Steuermappe.exe"
Name: "{autodesktop}\Steuermappe"; Filename: "{app}\Steuermappe.exe"; Tasks: desktopicon

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/f /im Steuermappe.exe"; Flags: runhidden; RunOnceId: "Stop"

[Run]
Filename: "{app}\Steuermappe.exe"; Description: "{cm:LaunchProgram,Steuermappe}"; Flags: nowait postinstall skipifsilent
