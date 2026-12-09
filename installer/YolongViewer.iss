; Inno Setup script for Yolong Viewer  (https://jrsoftware.org/isinfo.php)
; Build:  build_installer.bat   (needs dist\YolongViewer from build_exe.bat)
;   or:   ISCC /DAppVersion=1.0.0 installer\YolongViewer.iss

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#define AppName    "Yolong Viewer"
#define AppExe     "YolongViewer.exe"
#define AppURL     "https://github.com/sukhwan/yolong-viewer"
#define ProgId     "YolongViewer.Image"
#define CapKey     "Software\YolongViewer\Capabilities"

[Setup]
; AppId identifies the app for upgrades/uninstall - never change it
AppId={{E284279B-CC0D-4CF8-A3A6-BF178DE56D59}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=sukhwan
AppPublisherURL={#AppURL}
AppSupportURL={#AppURL}/issues
AppUpdatesURL={#AppURL}/releases
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
; no admin needed: the user may install just for themselves or for all users
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
SetupIconFile=..\assets\yolong.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}
OutputDir=..\dist
OutputBaseFilename=YolongViewer-{#AppVersion}-Setup
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ChangesAssociations=yes
CloseApplications=yes
; the language value below goes to the installing user's settings, also for all-users installs
UsedUserAreasWarning=no

[Languages]
Name: "korean"; MessagesFile: "compiler:Languages\Korean.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "german"; MessagesFile: "compiler:Languages\German.isl"
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"
Name: "french"; MessagesFile: "compiler:Languages\French.isl"
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"
Name: "japanese"; MessagesFile: "compiler:Languages\Japanese.isl"
; not shipped with Inno Setup (only as unofficial translations): used if present. Without
; them setup runs in English and LangCode() below picks the program language from Windows
#define HasZhHans FileExists(CompilerPath + "Languages\ChineseSimplified.isl")
#define HasZhHant FileExists(CompilerPath + "Languages\ChineseTraditional.isl")
#define HasMn     FileExists(CompilerPath + "Languages\Mongolian.isl")
#if HasZhHans
Name: "chinesesimplified"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"
#endif
#if HasZhHant
Name: "chinesetraditional"; MessagesFile: "compiler:Languages\ChineseTraditional.isl"
#endif
#if HasMn
Name: "mongolian"; MessagesFile: "compiler:Languages\Mongolian.isl"
#endif

[CustomMessages]
korean.AssocTask=사진 파일의 '연결 프로그램' 목록에 {#AppName} 추가
korean.AssocGroup=파일 연결:
korean.ImageType=이미지
english.AssocTask=Add {#AppName} to the "Open with" list for photos
english.AssocGroup=File association:
english.ImageType=Image
german.AssocTask={#AppName} zur Liste „Öffnen mit“ für Fotos hinzufügen
german.AssocGroup=Dateizuordnung:
german.ImageType=Bild
spanish.AssocTask=Añadir {#AppName} a la lista «Abrir con» de las fotos
spanish.AssocGroup=Asociación de archivos:
spanish.ImageType=Imagen
french.AssocTask=Ajouter {#AppName} à la liste « Ouvrir avec » des photos
french.AssocGroup=Association de fichiers :
french.ImageType=Image
russian.AssocTask=Добавить {#AppName} в список «Открыть с помощью» для фото
russian.AssocGroup=Сопоставление файлов:
russian.ImageType=Изображение
japanese.AssocTask=写真の［プログラムから開く］の一覧に {#AppName} を追加
japanese.AssocGroup=ファイルの関連付け:
japanese.ImageType=画像
#if HasZhHans
chinesesimplified.AssocTask=将 {#AppName} 添加到照片的“打开方式”列表
chinesesimplified.AssocGroup=文件关联：
chinesesimplified.ImageType=图像
chinesesimplified.LangCode=zh-hans
#endif
#if HasZhHant
chinesetraditional.AssocTask=將 {#AppName} 新增至相片的「開啟檔案」清單
chinesetraditional.AssocGroup=檔案關聯：
chinesetraditional.ImageType=影像
chinesetraditional.LangCode=zh-hant
#endif
#if HasMn
mongolian.AssocTask=Зургийн «Нээх программ» жагсаалтад {#AppName}-г нэмэх
mongolian.AssocGroup=Файлын холбоо:
mongolian.ImageType=Зураг
mongolian.LangCode=mn
#endif
; UI language of the program = language chosen in setup (until changed in its menu)
korean.LangCode=ko
english.LangCode=en
german.LangCode=de
spanish.LangCode=es
french.LangCode=fr
russian.LangCode=ru
japanese.LangCode=ja

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"
Name: "assoc"; Description: "{cm:AssocTask}"; GroupDescription: "{cm:AssocGroup}"

[Files]
Source: "..\dist\YolongViewer\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Registry]
; program settings (QSettings): start in the setup language; never overwrite the user's choice
Root: HKCU; Subkey: "Software\YolongViewer\YolongViewer"; ValueType: string; ValueName: "language"; ValueData: "{code:LangCode}"; Flags: createvalueifdoesntexist
; ProgID used by "Open with" and Default apps
Root: HKA; Subkey: "Software\Classes\{#ProgId}"; ValueType: string; ValueName: ""; ValueData: "{cm:ImageType} ({#AppName})"; Flags: uninsdeletekey; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\{#ProgId}\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\{#AppExe},0"; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\{#ProgId}\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\{#AppExe}"" ""%1"""; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\Applications\{#AppExe}"; ValueType: string; ValueName: "FriendlyAppName"; ValueData: "{#AppName}"; Flags: uninsdeletekey; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\Applications\{#AppExe}\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\{#AppExe}"" ""%1"""; Tasks: assoc
; Registered application -> listed in Settings > Apps > Default apps
Root: HKA; Subkey: "Software\YolongViewer"; Flags: uninsdeletekey; Tasks: assoc
Root: HKA; Subkey: "{#CapKey}"; ValueType: string; ValueName: "ApplicationName"; ValueData: "{#AppName}"; Tasks: assoc
Root: HKA; Subkey: "{#CapKey}"; ValueType: string; ValueName: "ApplicationDescription"; ValueData: "Touch friendly image viewer"; Tasks: assoc
Root: HKA; Subkey: "{#CapKey}"; ValueType: string; ValueName: "ApplicationIcon"; ValueData: "{app}\{#AppExe},0"; Tasks: assoc
Root: HKA; Subkey: "Software\RegisteredApplications"; ValueType: string; ValueName: "{#AppName}"; ValueData: "{#CapKey}"; Flags: uninsdeletevalue; Tasks: assoc
#define Exts "jpg jpeg jpe jfif png bmp gif webp tif tiff heic heif hif avif psd cr2 cr3 nef nrw arw dng orf rw2 raf pef srw pdf "
#define Rest Exts
#define Ext ""
#sub AssocExt
Root: HKA; Subkey: "Software\Classes\.{#Ext}\OpenWithProgids"; ValueType: string; ValueName: "{#ProgId}"; ValueData: ""; Flags: uninsdeletevalue; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\Applications\{#AppExe}\SupportedTypes"; ValueType: string; ValueName: ".{#Ext}"; ValueData: ""; Tasks: assoc
Root: HKA; Subkey: "{#CapKey}\FileAssociations"; ValueType: string; ValueName: ".{#Ext}"; ValueData: "{#ProgId}"; Tasks: assoc
#endsub
#for {Ext = Copy(Rest, 1, Pos(" ", Rest) - 1); Pos(" ", Rest) > 0; Rest = Copy(Rest, Pos(" ", Rest) + 1, Len(Rest)), Ext = Copy(Rest, 1, Pos(" ", Rest) - 1)} AssocExt

[UninstallDelete]
; copy made by "Set as desktop background" (Windows keeps its own copy of the wallpaper)
Type: files; Name: "{localappdata}\YolongViewer\wallpaper.jpg"
; text recognition language data downloaded when first needed (Mongolian, ...)
Type: filesandordirs; Name: "{localappdata}\YolongViewer\tessdata"
Type: dirifempty; Name: "{localappdata}\YolongViewer"

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent

[Code]
{ Program language to store: the setup language, except when setup ran in English on a
  Chinese or Mongolian Windows because it has no such translation (see [Languages]) }
function LangCode(Param: String): String;
var
  Id: Integer;
begin
  Result := ExpandConstant('{cm:LangCode}');
  if ActiveLanguage <> 'english' then
    Exit;
  Id := GetUILanguage;
  if (Id and $3FF) = $04 then
  begin
    { zh-TW, zh-HK, zh-MO and the neutral zh-Hant: traditional; the others: simplified }
    if (Id = $0404) or (Id = $0C04) or (Id = $1404) or (Id = $7C04) then
      Result := 'zh-hant'
    else
      Result := 'zh-hans';
  end
  else if (Id and $3FF) = $50 then
    Result := 'mn';
end;
