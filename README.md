# Yorong Viewer (요롱 뷰어)

터치스크린 노트북에서 **휴대폰처럼 손가락으로 사진을 넘겨 보는** Windows용 이미지 뷰어입니다.

A touch-friendly image viewer for Windows: swipe left/right to change photos and pinch to zoom, like on a phone.

## 다운로드

[Releases](https://github.com/sukhwan/yorong-viewer/releases) 페이지에서 `YorongViewer-버전-win64.zip`을 받아 압축을 풀고 `YorongViewer.exe`를 실행하세요.

> **"Windows의 PC 보호" 경고가 뜨는 경우**
> 이 프로그램은 아직 코드 서명이 되어 있지 않아 처음 실행할 때 SmartScreen 경고가 뜰 수 있습니다.
> **추가 정보 → 실행**을 누르거나, 압축을 풀기 전에 zip 파일을 오른쪽 클릭 → 속성 → **차단 해제**를 체크하세요.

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

1. 사진 파일 오른쪽 클릭 → **연결 프로그램** → **다른 앱 선택**
2. **PC에서 앱 선택** → `YorongViewer.exe` 선택
3. **항상** 선택

jpg, png 등 형식마다 한 번씩 지정해야 합니다.

## 소스에서 실행

```powershell
pip install -r requirements.txt
python yorong_viewer.py "C:\사진\IMG_0001.jpg"
```

`run.bat`은 콘솔 창 없이 실행합니다.

## exe 만들기

```powershell
pip install pyinstaller
build_exe.bat
```

결과: `dist\YorongViewer\YorongViewer.exe` (폴더 통째로 배포하세요)

GitHub에 `v1.0.0` 같은 태그를 push하면 GitHub Actions가 exe를 빌드해서 Releases에 zip을 자동으로 올립니다.

## 라이선스

- Yorong Viewer: [MIT License](LICENSE) © 2026 sukhwan
- Qt / PySide6: GNU LGPL v3 (Qt 라이브러리는 프로그램 폴더에서 교체할 수 있습니다)
- 그 밖의 구성 요소: [THIRD_PARTY_NOTICES.txt](THIRD_PARTY_NOTICES.txt)
