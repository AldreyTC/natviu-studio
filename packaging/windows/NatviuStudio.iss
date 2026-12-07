; Windows installer (Inno Setup 6): NatviuStudio-windows.exe.
; Installs for the current user only (no administrator password), with a Start menu entry and a
; desktop shortcut. Built by .github/workflows/installers.yml after PyInstaller:
;   iscc /DAppVersion=0.6.0 packaging\windows\NatviuStudio.iss

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{6B0F3F2E-6A55-4C1B-9D8E-4E7A1D2C9F10}
AppName=Natviu Studio
AppVersion={#AppVersion}
AppPublisher=Natviu
AppPublisherURL=https://natviu.org/studio/
AppSupportURL=https://natviu.org/studio/
DefaultDirName={localappdata}\Programs\Natviu Studio
DefaultGroupName=Natviu Studio
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\..\dist
OutputBaseFilename=NatviuStudio-windows
SetupIconFile=NatviuStudio.ico
UninstallDisplayIcon={app}\Natviu Studio.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
LicenseFile=..\..\LICENSE

[Languages]
Name: "pt"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\..\dist\Natviu Studio\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\Natviu Studio"; Filename: "{app}\Natviu Studio.exe"
Name: "{autodesktop}\Natviu Studio"; Filename: "{app}\Natviu Studio.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Natviu Studio.exe"; Description: "{cm:LaunchProgram,Natviu Studio}"; Flags: nowait postinstall skipifsilent
