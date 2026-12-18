#define MyAppName "Wallpaper Scout"
#define MyAppVersion "1.2.0"
[Setup]
AppId={{2B8A8A87-38A9-43AE-99D7-77BDC15B5D68}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher=Wallpaper Scout
DefaultDirName={localappdata}\Programs\Wallpaper Scout
DefaultGroupName=Wallpaper Scout
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=output
OutputBaseFilename=WallpaperScout-Setup-Windows-x64
Compression=lzma2/fast
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\WallpaperScout.exe
CloseApplications=yes

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional shortcuts:"; Flags: unchecked

[Files]
Source: "stage\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Wallpaper Scout"; Filename: "{app}\WallpaperScout.exe"
Name: "{autodesktop}\Wallpaper Scout"; Filename: "{app}\WallpaperScout.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\WallpaperScout.exe"; Description: "Launch Wallpaper Scout"; Flags: nowait postinstall skipifsilent
