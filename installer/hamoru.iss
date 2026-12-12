; Hamoru Beat installer (v1.5 / DEVLOG #72, #74, #75)
; Build: ISCC installer\hamoru.iss /DAppVersion=1.5.0   (GitHub Actions does this: .github/workflows/installer.yml)
; Before building, the workflow prepares:
;   build\python\        embeddable Python with pip and pywebview already inside (for the setup window)
;   build\get-pip.py     (kept for "Repair")
;   installer\ChineseSimplified.isl   (unofficial Inno Setup translation)
; Big parts (PyTorch etc.) are NOT in the installer; the setup window (hamoru.setup_ui) downloads them at the end.
; Saved as UTF-8 with BOM so Inno Setup 6 reads the Japanese / Chinese messages correctly.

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
DisableDirPage=no
DisableWelcomePage=no
UsePreviousAppDir=yes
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
WizardImageFile=wizard-large.bmp,wizard-large-200.bmp
WizardSmallImageFile=wizard-small.bmp,wizard-small-200.bmp
WizardImageStretch=no
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
LicenseFile=..\LICENSE
ShowLanguageDialog=auto
; Close a running Hamoru Beat before updating it
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "ja"; MessagesFile: "compiler:Languages\Japanese.isl"
Name: "zh"; MessagesFile: "ChineseSimplified.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
ja.TaskAi=AI で歌詞の時間を合わせる部品も入れる（約 1GB・あとからでも入れられます）
zh.TaskAi=同时安装 AI 歌词对时间组件（约 1GB，之后也可以再装）
en.TaskAi=Also install the AI lyric timing parts (about 1 GB, can be added later)
ja.TaskDesktop=デスクトップにアイコンを作る
zh.TaskDesktop=在桌面创建图标
en.TaskDesktop=Create a desktop icon
ja.RunSetup=部品を準備しています…
zh.RunSetup=正在准备组件…
en.RunSetup=Preparing components...
ja.Repair=Hamoru Beat の修復（部品を入れ直す）
zh.Repair=修复 Hamoru Beat（重新安装组件）
en.Repair=Repair Hamoru Beat (reinstall components)
ja.AddAi=AI で歌詞の時間を合わせる部品を入れる
zh.AddAi=安装 AI 歌词对时间组件
en.AddAi=Install AI lyric timing parts
ja.ReadyNote=このあと「部品の準備」の画面が開き、インターネットから部品（NVIDIA GPU の場合 約 2〜3GB）をダウンロードします。終わるまでその画面を閉じないでください。
zh.ReadyNote=接下来会打开「准备组件」窗口，从网络下载组件（NVIDIA 显卡约 2～3GB）。完成前请不要关闭那个窗口。
en.ReadyNote=Next, a setup window opens and downloads components from the internet (about 2-3 GB with an NVIDIA GPU). Please keep it open until it finishes.
ja.WelcomeTitle=Hamoru Beat へようこそ
zh.WelcomeTitle=欢迎使用 Hamoru Beat
en.WelcomeTitle=Welcome to Hamoru Beat
ja.WelcomeText=歌い手・配信者のための伴奏ツールです。曲を入れるだけで、メインの声・ハモリ・伴奏を分け、歌詞を配信に映せます。%n%n処理はすべてこのパソコンの中で行います。管理者の権限はいりません。
zh.WelcomeText=这是为翻唱和直播主准备的伴奏工具。放入歌曲，就能分离主唱、和声和伴奏，还能把歌词显示到直播画面上。%n%n所有处理都在这台电脑里完成，不需要管理员权限。
en.WelcomeText=A backing-track tool for singers and streamers. Drop in a song to split the lead vocal, harmony and backing, and show lyrics on your stream.%n%nEverything runs on this computer. No administrator rights needed.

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
Name: "{autoprograms}\{#AppName} Tools\{cm:Repair}"; Filename: "{app}\{#AppExe}"; Parameters: "-m hamoru.setup_ui --repair --lang {language}"; WorkingDir: "{app}"; IconFilename: "{app}\web\assets\icon.ico"
Name: "{autoprograms}\{#AppName} Tools\{cm:AddAi}"; Filename: "{app}\{#AppExe}"; Parameters: "-m hamoru.setup_ui --ai --lang {language}"; WorkingDir: "{app}"; IconFilename: "{app}\web\assets\icon.ico"

[Run]
; The setup window (same design as the app) downloads the big parts and shows the progress.
; It has its own "Open Hamoru Beat" button; after an in-app update (/UPDATE=1) it opens the app by itself.
Filename: "{app}\{#AppExe}"; Parameters: "-m hamoru.setup_ui --lang {language}"; WorkingDir: "{app}"; StatusMsg: "{cm:RunSetup}"; Flags: waituntilterminated; Check: not IsUpdate; Tasks: not ai
Filename: "{app}\{#AppExe}"; Parameters: "-m hamoru.setup_ui --lang {language} --ai"; WorkingDir: "{app}"; StatusMsg: "{cm:RunSetup}"; Flags: waituntilterminated; Check: not IsUpdate; Tasks: ai
Filename: "{app}\{#AppExe}"; Parameters: "-m hamoru.setup_ui --lang {language} --update"; WorkingDir: "{app}"; StatusMsg: "{cm:RunSetup}"; Flags: waituntilterminated; Check: IsUpdate

[UninstallDelete]
; Remove what pip added and Python caches. The data folder (separated songs, lyrics, settings) is kept on purpose.
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\hamoru\__pycache__"
Type: filesandordirs; Name: "{app}\installer"

[Code]
const
  // Hamoru colors (Inno uses $BBGGRR)
  ColBg = $171210;      // #101217
  ColCard = $1F1916;    // #16191f
  ColText = $F6F1EE;    // #eef1f6
  ColMist = $CCC0B9;    // #b9c0cc

function IsUpdate: Boolean;
begin
  // Started from "Update now" inside the app: HamoruBeat-Setup-x.y.z.exe /SILENT ... /UPDATE=1
  Result := ExpandConstant('{param:UPDATE|0}') = '1';
end;

procedure InitializeWizard;
begin
  // Dark theme in Hamoru colors
  WizardForm.Color := ColBg;
  WizardForm.InnerPage.Color := ColBg;
  WizardForm.MainPanel.Color := ColCard;
  WizardForm.WelcomePage.Color := ColBg;
  WizardForm.FinishedPage.Color := ColBg;
  WizardForm.Bevel.Visible := False;
  WizardForm.Bevel1.Visible := False;
  WizardForm.PageNameLabel.Font.Color := ColText;
  WizardForm.PageDescriptionLabel.Font.Color := ColMist;
  WizardForm.WelcomeLabel1.Font.Color := ColText;
  WizardForm.WelcomeLabel2.Font.Color := ColMist;
  WizardForm.FinishedHeadingLabel.Font.Color := ColText;
  WizardForm.FinishedLabel.Font.Color := ColMist;
  WizardForm.SelectDirLabel.Font.Color := ColMist;
  WizardForm.SelectDirBrowseLabel.Font.Color := ColMist;
  WizardForm.DiskSpaceLabel.Font.Color := ColMist;
  WizardForm.SelectTasksLabel.Font.Color := ColMist;
  WizardForm.ReadyLabel.Font.Color := ColMist;
  WizardForm.StatusLabel.Font.Color := ColMist;
  WizardForm.FilenameLabel.Font.Color := ColMist;
  WizardForm.LicenseLabel1.Font.Color := ColMist;
  WizardForm.TasksList.Color := ColCard;
  WizardForm.TasksList.Font.Color := ColText;
  WizardForm.ReadyMemo.Color := ColCard;
  WizardForm.ReadyMemo.Font.Color := ColText;
  WizardForm.LicenseMemo.Color := ColCard;
  WizardForm.LicenseMemo.Font.Color := ColMist;
  WizardForm.LicenseAcceptedRadio.Font.Color := ColText;
  WizardForm.LicenseNotAcceptedRadio.Font.Color := ColText;
  WizardForm.WelcomeLabel1.Caption := CustomMessage('WelcomeTitle');
  WizardForm.WelcomeLabel2.Caption := CustomMessage('WelcomeText');
end;

function UpdateReadyMemo(Space, NewLine, MemoUserInfoInfo, MemoDirInfo, MemoTypeInfo, MemoComponentsInfo, MemoGroupInfo, MemoTasksInfo: String): String;
begin
  Result := MemoDirInfo + NewLine + NewLine + MemoTasksInfo + NewLine + NewLine + CustomMessage('ReadyNote');
end;
