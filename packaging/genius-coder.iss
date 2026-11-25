; 天才程序员 GeniusCoder
; 作者 / 发布者：山泽野修
; 由 scripts/build_windows.ps1 在装有 Inno Setup 6 的 Windows 上编译。

#define MyAppName "天才程序员"
#define MyAppPublisher "山泽野修"
#define MyAppVersion "0.6.0"
#define MyAppExeName "GeniusCoder.exe"

[Setup]
AppId={{A7C3E1B2-5D44-4F0A-9C1E-8B6F0A2D4E11}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppCopyright=Copyright (c) 2026 山泽野修
DefaultDirName={autopf}\GeniusCoder
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
OutputDir=..\dist
OutputBaseFilename=GeniusCoder-Setup
SetupIconFile=..\assets\logo.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog

[Languages]
Name: "chinesesimplified"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"

[Files]
Source: "..\dist\{#MyAppExeName}"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "启动天才程序员"; Flags: nowait postinstall skipifsilent
