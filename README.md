# Yolong Viewer (요롱 뷰어)

터치스크린 노트북에서 **휴대폰처럼 손가락으로 사진을 넘겨 보는** Windows용 이미지 뷰어입니다.

A touch-friendly image viewer for Windows: swipe left/right to change photos and pinch to zoom, like on a phone.

## Download

[Get the latest version (Releases)](https://github.com/sukhwan/yolong-viewer/releases/latest)

- **Installer (recommended):** download and run `YolongViewer-<version>-Setup.exe`. It creates Start menu and desktop shortcuts and can be removed from Windows **Settings > Apps**. You can also install it "just for me" without administrator rights.
- **Zip (no installation):** download `YolongViewer-<version>-win64.zip`, extract it and run `YolongViewer.exe`. The exe needs the `_internal` folder next to it, so always move the whole folder.

The program speaks Korean, English, German, Spanish, French, Mongolian, Russian, Japanese and Chinese (Simplified and Traditional). It starts in the language you chose in the installer (the zip version follows the Windows language, or English if Windows uses another language). You can switch at any time with right click > **Settings > Language**.

> **If "Windows protected your PC" appears**
> The program is not code-signed yet, so SmartScreen may warn you the first time you run it.
> Click **More info > Run anyway**, or right-click the downloaded file > **Properties** > tick **Unblock**.

## Controls

The toolbar shows only symbols: 📂 Open, 🖨 Print, 🗑 Delete, ⟲ / ⟳ Rotate, ⤢ Fit, ↔ Fit to width, ▦ Thumbnails, 📖 Two pages, ⓘ About, and ⛶ Full screen at the right end (hold the mouse over a button to see what it does). On Windows 10 and 11, Open, Print, Delete, Thumbnails and Two pages are drawn as the white outline icons of Windows (folder, printer, trash can, four squares, open book). All buttons fit even in the smallest window (500 × 400); when the window is too narrow, the photo number and zoom next to ⛶ are hidden.

| Action | Touch | Mouse / keyboard |
|---|---|---|
| Next / previous photo (only a swipe or drag slides; keys, arrow buttons and the wheel switch at once) | Swipe left or right (over 20% of the width, or a quick flick) | Drag left/right, ← →, PgUp/PgDn, Space/Backspace, arrow buttons, mouse back / forward side buttons |
| Next / previous photo with a tap (not while zoomed in; choose in **Settings > Tap to turn**: Off, Left / right side (default), or Tap the photo) | Left / right side: tap the right third of the screen (next) or the left third (previous). Tap the photo: a tap anywhere on the photo shows the next one (double tap doesn't zoom on the photo then) | Click the same places |
| Zoom in / out | Pinch with two fingers | Mouse wheel (or Ctrl+wheel, see below), touchpad pinch, + / - |
| Mouse wheel changes the photo instead of zooming | | Right click > Settings > Mouse wheel > Previous / next photo |
| Move around a zoomed photo | Drag with one finger | Drag |
| Zoom ↔ fit to window | Double tap (with Tap to turn: in the middle third, or beside the photo) | Double click (likewise), 0 (fit) |
| Fit to width (the photo fills the window's width, top first; good for tall scans and webtoons). Stays on for the next photos and when the window changes size; drag up/down or use the wheel to scroll (Ctrl+wheel zooms), swipe sideways for the next photo. ↔ again, ⤢ or any zoom turns it off | ↔; drag up/down; swipe sideways | W, mouse wheel |
| Small photos: actual size or enlarged to fit the window | Menu > Settings > Small photos | Right click > Settings > Small photos |
| Rotate 90° right / left (on screen only; turn on **Settings > Save to the file right away when rotating** to also save it to the file) | ⟲ / ⟳ in the toolbar, Menu > Rotate 90° left / right | R (right), L or Shift+R (left) |
| Save the rotation to the file (JPEG: lossless, only the EXIF orientation changes; PNG / BMP: rewritten) | Menu > Save rotation to file | Right click > Save rotation to file |
| Full screen | ⛶ at the right end of the toolbar; in full screen a single tap (with Tap to turn: in the middle third, or beside the photo) shows/hides the toolbar. To leave: tap the ✕ in the top right corner (it shows for a few seconds whenever you touch the screen), or touch and hold > Leave full screen | F11 / F, Esc to leave |
| Thumbnail strip | ▦; scroll the strip with your finger | T |
| Background: dark gray, black, gray, white, or a checkerboard under transparent images | Menu > Settings > Background | Right click > Settings > Background |
| First / last photo | | Home / End |
| Sort by name, date modified, date taken (EXIF) or file size, ascending or descending | Menu > Settings > Sort by | Right click > Settings > Sort by |
| Go from the last photo to the first (and back) | Turn on **Settings > Wrap around** in the menu, then swipe as usual | ← → as usual |
| Two pages side by side, like an open book (scanned books; off by default; the first page can stay alone as the cover; rotate, rename and delete are off while two pages are shown) | 📖 (turns on the kind chosen last in Menu > Settings > Two pages side by side) | D, or right click > Settings > Two pages side by side |
| Show the file name and shooting info (date, camera, exposure, aperture, ISO, focal length) on the photo (off by default) | Menu > Settings > Show file name and shooting info on the photo | Right click > Settings > Show file name and shooting info on the photo |
| Include photos in subfolders (off by default; hidden and system folders are skipped, a long search can be cancelled) | Menu > Settings > Include photos in subfolders | Right click > Settings > Include photos in subfolders |
| Open photos in the window already open instead of a new window (off by default) | Menu > Settings > Open photos in the window already open | Right click > Settings > Open photos in the window already open |
| Rename the file | Menu > Rename | F2 |
| Copy to clipboard (as shown, rotation included) | Menu > Copy to clipboard | Ctrl+C |
| Show the file in File Explorer | Menu > Show in File Explorer | Ctrl+E |
| Set as desktop background (as shown, any format) | Menu > Set as desktop background | Right click > Set as desktop background |
| Print (as shown, rotation included, fitted to the page) | 🖨 | Ctrl+P |
| Delete (moves the photo to the Recycle Bin; turn off **Settings > Ask before deleting** in the menu to skip the question) | 🗑 | Delete, then Enter |
| About | ⓘ | F1 |
| Slideshow (full screen, the screen stays on; interval, in order / random, repeat and slide / fade transition in the menu) | Menu > Slideshow | F5, Esc to stop |
| File info / EXIF (camera, exposure, GPS, ...; follows the photo you are viewing) | Menu > File info / EXIF | I |
| Menu (Open, Slideshow, File info, Copy, Rotate, Print, Rename, Delete, Settings, About) | Touch and hold until a ring shows, then lift the finger | Right click |

While a photo is zoomed in, swiping moves around inside the photo instead of changing it. Double tap to go back to fit, then swipe.

## Supported formats

| Kind | Formats |
|---|---|
| Common images | jpg, jpeg, png, bmp, tif/tiff, ico |
| Phone photos | **HEIC / HEIF** (iPhone, Galaxy), **AVIF** |
| Animated images | **GIF, WebP** (animation plays) |
| Camera RAW | CR2, CR3, NEF, NRW, ARW, DNG, ORF, RW2, RAF, PEF, SRW and more |
| Photoshop | PSD (8-bit RGB / CMYK / grayscale) |
| PDF | **PDF** (each page is shown like a photo: swipe, zoom, thumbnails, two pages side by side) |

- The EXIF orientation of photos is respected.
- For RAW files the JPEG preview that the camera embeds in the file is shown. It is fast and good enough for viewing, but some older cameras embed only a small preview.
- For PSD files the merged image of all layers is shown. Files saved in Photoshop with **Maximize Compatibility** turned off may show a blank image, and 16/32-bit PSD and PSB files can't be opened.
- Very large animations (over 400 MB for all frames together) show only the first frame.
- Opening a PDF lists its pages instead of the folder's photos. Pages are shown as pictures, so text can't be selected or searched (use a PDF reader such as Edge for that), and password-protected PDFs can't be opened. Pages can be turned on screen and copied or printed as shown, but not deleted or renamed.

## Open photos with this viewer on double-click

If you used the installer, Yolong Viewer appears when you right-click a photo > **Open with**.
To make it the default app, choose **Choose another app** > **Yolong Viewer** > **Always**,
or pick it per file type in Windows **Settings > Apps > Default apps > Yolong Viewer**.

With the zip version, choose **Choose another app** > **Choose an app on your PC** > `YolongViewer.exe`.
You have to do this once for each file type (jpg, png, ...).

## Run from source

```powershell
pip install -r requirements.txt
python yolong_viewer.py "C:\Photos\IMG_0001.jpg"
```

`run.bat` starts it without a console window. Set the environment variable `YOLONG_LANG` to `ko`, `en`, `de`, `es`, `fr`, `mn`, `ru`, `ja`, `zh-hans` or `zh-hant` to force the UI language (it overrides the menu setting). The Korean and English texts are in `yolong_viewer.py`, the other languages in `yolong_i18n.py`.

## Build the exe

```powershell
pip install pyinstaller
build_exe.bat
```

Result: `dist\YolongViewer\YolongViewer.exe` (distribute the whole folder)

The installer is built with [Inno Setup 6](https://jrsoftware.org/isinfo.php) (`winget install JRSoftware.InnoSetup`):

```powershell
build_installer.bat
```

Result: `dist\YolongViewer-<version>-Setup.exe` (the version comes from `__version__` in `yolong_viewer.py`)

Pushing a tag such as `v1.0.0` to GitHub makes GitHub Actions build everything and attach the installer and the zip to a new Release.

## License

- Yolong Viewer: [MIT License](LICENSE) © 2026 sukhwan
- Qt / PySide6: GNU LGPL v3 (the Qt libraries in the program folder can be replaced)
- Other components: [THIRD_PARTY_NOTICES.txt](THIRD_PARTY_NOTICES.txt)
