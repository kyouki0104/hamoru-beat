; Hamoru Beat installer (v1.5 / DEVLOG #72)
; Build: ISCC installer\hamoru.iss /DAppVersion=1.5.0   (GitHub Actions does this: .github/workflows/installer.yml)
; Before building, the workflow puts an embeddable Python into build\python and get-pip.py into build\get-pip.py.
; Big parts (PyTorch etc.) are NOT in the installer; hamoru.bootstrap downloads them at the end of setup.
; Saved as UTF-8 with BOM so Inno Setup 6 reads the Japanese messages correctly.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#define AppName "Hamoru Beat"
#define AppExe "python\pythonw.exe"

[Setup]
AppId={{7B1E8E4A-6C2D-4E59-9F4B-48A1D2C3B5E7}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=YUSEI (kyouki0104)
AppPublisherURL=https://github.com/kyouki0104/hamoru-beat
AppSupportURL=https://github.com/kyouki0104/hamoru-beat/issues
DefaultDirName={localappdata}\Programs\Hamoru Beat
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
; Install for the current user only: no administrator rights needed
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=HamoruBeat-Setup-{#AppVersion}
SetupIconFile=..\web\assets\icon.ico
UninstallDisplayIcon={app}\web\assets\icon.ico
UninstallDisplayName={#AppName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
LicenseFile=..\LICENSE
; Closing a running Hamoru Beat before updating it
CloseApplications=yes

[Languages]
Name: "ja"; MessagesFile: "compiler:Languages\Japanese.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
ja.TaskAi=AI で歌詞の時間を合わせる部品も入れる（約 1GB・あとからでも入れられます）
en.TaskAi=Also install the AI lyric timing parts (about 1 GB, can be added later)
ja.TaskDesktop=デスクトップにアイコンを作る
en.TaskDesktop=Create a desktop icon
ja.RunBootstrap=部品をダウンロードして準備しています（数分〜数十分）…
en.RunBootstrap=Downloading and preparing components (several minutes)...
ja.LaunchApp=Hamoru Beat を開く
en.LaunchApp=Open Hamoru Beat
ja.Repair=Hamoru Beat の修復（部品を入れ直す）
en.Repair=Repair Hamoru Beat (reinstall components)
ja.AddAi=AI で歌詞の時間を合わせる部品を入れる
en.AddAi=Install AI lyric timing parts
ja.ReadyNote=このあと、インターネットから部品（NVIDIA GPU の場合 約 2〜3GB）をダウンロードします。黒い窓に進み具合が出るので、終わるまで閉じないでください。
en.ReadyNote=Setup will then download components from the internet (about 2-3 GB with an NVIDIA GPU). Progress appears in a black window; please keep it open until it finishes.

[Tasks]
Name: "desktopicon"; Description: "{cm:TaskDesktop}"
Name: "ai"; Description: "{cm:TaskAi}"; Flags: unchecked

[Files]
; App
Source: "..\app.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\run.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\requirements.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\README.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\hamoru\*.py"; DestDir: "{app}\hamoru"; Flags: ignoreversion
Source: "..\web\*"; DestDir: "{app}\web"; Flags: ignoreversion recursesubdirs
; Embeddable Python (prepared by the workflow) and pip bootstrap
Source: "..\build\python\*"; DestDir: "{app}\python"; Flags: ignoreversion recursesubdirs
Source: "..\build\get-pip.py"; DestDir: "{app}\installer"; Flags: ignoreversion

[Dirs]
Name: "{app}\data"

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"; Parameters: """{app}\app.py"""; WorkingDir: "{app}"; IconFilename: "{app}\web\assets\icon.ico"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Parameters: """{app}\app.py"""; WorkingDir: "{app}"; IconFilename: "{app}\web\assets\icon.ico"; Tasks: desktopicon
Name: "{autoprograms}\{#AppName} Tools\{cm:Repair}"; Filename: "{app}\python\python.exe"; Parameters: "-m hamoru.bootstrap --repair"; WorkingDir: "{app}"; IconFilename: "{app}\web\assets\icon.ico"
Name: "{autoprograms}\{#AppName} Tools\{cm:AddAi}"; Filename: "{app}\python\python.exe"; Parameters: "-m hamoru.bootstrap --ai"; WorkingDir: "{app}"; IconFilename: "{app}\web\assets\icon.ico"

[Run]
; Download the big parts in a visible console window so the user can see the progress
Filename: "{app}\python\python.exe"; Parameters: "-m hamoru.bootstrap --no-pause"; WorkingDir: "{app}"; StatusMsg: "{cm:RunBootstrap}"; Flags: waituntilterminated; Tasks: not ai
Filename: "{app}\python\python.exe"; Parameters: "-m hamoru.bootstrap --no-pause --ai"; WorkingDir: "{app}"; StatusMsg: "{cm:RunBootstrap}"; Flags: waituntilterminated; Tasks: ai
Filename: "{app}\{#AppExe}"; Parameters: """{app}\app.py"""; WorkingDir: "{app}"; Description: "{cm:LaunchApp}"; Flags: postinstall nowait skipifsilent

[UninstallDelete]
; Remove what pip added and Python caches. The data folder (separated songs, lyrics, settings) is kept on purpose.
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\hamoru\__pycache__"
Type: filesandordirs; Name: "{app}\installer"

[Code]
function UpdateReadyMemo(Space, NewLine, MemoUserInfoInfo, MemoDirInfo, MemoTypeInfo, MemoComponentsInfo, MemoGroupInfo, MemoTasksInfo: String): String;
begin
  Result := MemoDirInfo + NewLine + NewLine + MemoTasksInfo + NewLine + NewLine + CustomMessage('ReadyNote');
end;
