# Yolong Viewer (요롱 뷰어)

터치스크린 노트북에서 **휴대폰처럼 손가락으로 사진을 넘겨 보는** Windows용 이미지 뷰어입니다.

A touch-friendly image viewer for Windows: swipe left/right to change photos and pinch to zoom, like on a phone.

## 다운로드

[최신 버전 받기 (Releases)](https://github.com/sukhwan/yolong-viewer/releases/latest)

- **설치 파일 (추천):** `YolongViewer-버전-Setup.exe`를 받아 실행하세요. 시작 메뉴와 바탕 화면 바로 가기가 만들어지고, Windows 설정의 **앱**에서 제거할 수 있습니다. 관리자 권한 없이 "나만 사용"으로 설치할 수도 있습니다.
- **압축 파일 (설치 없이 사용):** `YolongViewer-버전-win64.zip`을 받아 압축을 풀고 `YolongViewer.exe`를 실행하세요. exe 옆의 `_internal` 폴더가 있어야 실행되니 폴더째 옮기세요.

> **"Windows의 PC 보호" 경고가 뜨는 경우**
> 이 프로그램은 아직 코드 서명이 되어 있지 않아 처음 실행할 때 SmartScreen 경고가 뜰 수 있습니다.
> **추가 정보 → 실행**을 누르거나, 받은 파일을 오른쪽 클릭 → 속성 → **차단 해제**를 체크하세요.

## 조작법

| 동작 | 터치 | 마우스 / 키보드 |
|---|---|---|
| 다음 / 이전 사진 | 좌우로 쓸기 (화면 폭 20% 이상 또는 빠르게 튕기기) | 좌우 드래그, ← →, PgUp/PgDn, Space/Backspace, 화살표 버튼 |
| 확대 / 축소 | 두 손가락 벌리기 / 오므리기 | 마우스 휠, 터치패드 핀치, + / - |
| 확대한 사진 이동 | 한 손가락으로 끌기 | 드래그 |
| 확대 ↔ 화면 맞춤 | 두 번 탭 | 더블클릭, 0 (맞춤) |
| 회전 (보기만, 파일 저장 안 함) | ⟳ 회전 | R |
| 전체 화면 | ⛶ 전체 화면, 전체 화면에서 한 번 탭하면 도구 모음 보이기/숨기기 | F11 / F, Esc 로 끝내기 |
| 썸네일 줄 | ▦ 썸네일, 썸네일 줄은 손가락으로 밀어서 스크롤 | T |
| 처음 / 마지막 사진 | | Home / End |
| 정보 | ⓘ | F1 |

확대한 상태에서는 쓸어도 사진이 넘어가지 않고 사진 안에서 이동합니다. 두 번 탭해서 화면 맞춤으로 돌아간 뒤 넘기세요.

## 지원 형식

jpg, jpeg, png, bmp, gif(첫 프레임), webp, tif/tiff, ico. 사진의 EXIF 회전 정보를 따릅니다. HEIC는 지원하지 않습니다.

## 사진 더블클릭 시 이 뷰어로 열기

설치 파일로 설치했다면 사진 파일을 오른쪽 클릭 → **연결 프로그램** 목록에 Yolong Viewer가 나옵니다.
기본 앱으로 정하려면 **다른 앱 선택** → **Yolong Viewer** → **항상**을 누르거나,
Windows 설정 → **앱** → **기본 앱** → **Yolong Viewer**에서 형식별로 고르세요.

압축 파일 버전은 **다른 앱 선택** → **PC에서 앱 선택** → `YolongViewer.exe`를 고르면 됩니다.
jpg, png 등 형식마다 한 번씩 지정해야 합니다.

## 소스에서 실행

```powershell
pip install -r requirements.txt
python yolong_viewer.py "C:\사진\IMG_0001.jpg"
```

`run.bat`은 콘솔 창 없이 실행합니다.

## exe 만들기

```powershell
pip install pyinstaller
build_exe.bat
```

결과: `dist\YolongViewer\YolongViewer.exe` (폴더 통째로 배포하세요)

설치 파일은 [Inno Setup 6](https://jrsoftware.org/isinfo.php)으로 만듭니다 (`winget install JRSoftware.InnoSetup`).

```powershell
build_installer.bat
```

결과: `dist\YolongViewer-버전-Setup.exe` (버전은 `yolong_viewer.py`의 `__version__`)

GitHub에 `v1.0.0` 같은 태그를 push하면 GitHub Actions가 빌드해서 Releases에 설치 파일과 zip을 자동으로 올립니다.

## 라이선스

- Yolong Viewer: [MIT License](LICENSE) © 2026 sukhwan
- Qt / PySide6: GNU LGPL v3 (Qt 라이브러리는 프로그램 폴더에서 교체할 수 있습니다)
- 그 밖의 구성 요소: [THIRD_PARTY_NOTICES.txt](THIRD_PARTY_NOTICES.txt)
