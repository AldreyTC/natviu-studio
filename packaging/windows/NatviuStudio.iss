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

[CustomMessages]
pt.TabletFirewall=Liberar a revisão pelo tablet no Wi-Fi de casa (o Windows pede permissão de administrador uma vez)
en.TabletFirewall=Let the tablet review in on my home Wi-Fi (Windows asks for administrator permission once)
pt.TabletGroup=Revisão pelo tablet:
en.TabletGroup=Tablet review:

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"
Name: "tabletfw"; Description: "{cm:TabletFirewall}"; GroupDescription: "{cm:TabletGroup}"

[Files]
Source: "..\..\dist\Natviu Studio\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\Natviu Studio"; Filename: "{app}\Natviu Studio.exe"
Name: "{autodesktop}\Natviu Studio"; Filename: "{app}\Natviu Studio.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Natviu Studio.exe"; Description: "{cm:LaunchProgram,Natviu Studio}"; Flags: nowait postinstall skipifsilent

[Code]
{ The tablet review listens on ports 8766-8775 (studio/app/tablet.py). Without a rule, Windows asks
  the first time the tablet is turned on, and a "Cancel" there blocks the tablet. The rule below
  allows the program on Private networks only, for those ports only: the same rule Studio's
  "Let the tablet in" button writes (studio/app/firewall.py, RULE_NAME). The installer itself needs
  no administrator; only this one command asks Windows for it, and a "No" just skips it. }
const
  RuleName = 'Natviu Studio (tablet review)';
  Marker = 'tablet-firewall-rule.txt';

function RuleCommand(const Add: Boolean): String;
begin
  Result := '/C netsh advfirewall firewall delete rule name="' + RuleName + '"';
  if Add then
    Result := Result + ' & netsh advfirewall firewall add rule name="' + RuleName + '" dir=in action=allow' +
      ' program="' + ExpandConstant('{app}') + '\Natviu Studio.exe" enable=yes profile=private protocol=TCP localport=8766-8775';
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Code: Integer;
begin
  if (CurStep = ssPostInstall) and WizardIsTaskSelected('tabletfw') then
    if ShellExec('runas', ExpandConstant('{cmd}'), RuleCommand(True), '', SW_HIDE, ewWaitUntilTerminated, Code) and (Code = 0) then
      SaveStringToFile(ExpandConstant('{app}\' + Marker), RuleName, False);
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Code: Integer;
begin
  if (CurUninstallStep = usUninstall) and FileExists(ExpandConstant('{app}\' + Marker)) then
  begin
    ShellExec('runas', ExpandConstant('{cmd}'), RuleCommand(False), '', SW_HIDE, ewWaitUntilTerminated, Code);
    DeleteFile(ExpandConstant('{app}\' + Marker));
  end;
end;
