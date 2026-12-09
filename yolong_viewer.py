"""Yolong Viewer - touch friendly image viewer for Windows (PySide6).

Copyright (c) 2026 sukhwan. MIT License, see LICENSE.
https://github.com/sukhwan/yolong-viewer

Gestures
  - 1 finger / mouse drag left-right : previous / next photo (when not zoomed)
  - 2 finger pinch                    : zoom in / out (pan with the fingers)
  - 1 finger / mouse drag when zoomed : move around the zoomed photo
  - double tap / double click         : zoom in at that point / back to fit
  - mouse wheel, touchpad pinch       : zoom
  - single tap in full screen         : show / hide the bars

Usage:  python yolong_viewer.py [image file or folder]
"""

import datetime
import hashlib
import html
import os
import random
import re
import shutil
import subprocess
import sys
import threading
import time
from collections import OrderedDict

from PySide6.QtCore import (
    QBuffer, QEasingCurve, QEvent, QFile, QIODevice, QLocale, QObject, QPointF, QRect, QRectF,
    QRunnable, QSettings, QPoint, QProcess, QSize, QStandardPaths, QSizeF, Qt, QThreadPool, QTimer,
    QVariantAnimation, Signal,
)
from PySide6.QtGui import (
    QAction, QActionGroup, QBrush, QColor, QCursor, QEventPoint, QFont, QFontDatabase,
    QFontMetrics, QGuiApplication, QIcon, QImage, QImageReader, QInputDevice, QKeySequence,
    QPainter, QPalette, QPen, QPixmap, QRegion, QTransform,
)
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import (
    QApplication, QDialog, QDialogButtonBox, QFileDialog, QInputDialog, QLineEdit, QLabel, QListView, QListWidget,
    QListWidgetItem, QMainWindow, QMenu, QMessageBox, QPlainTextEdit, QProgressDialog, QProxyStyle, QScroller,
    QSizePolicy, QStyle, QTextBrowser, QToolBar, QToolButton, QVBoxLayout, QWidget,
)

from yolong_i18n import LANGUAGES, TRANSLATIONS

__version__ = "1.0.0"

APP_NAME = "Yolong Viewer"
ORG_NAME = "YolongViewer"
HOMEPAGE = "https://github.com/sukhwan/yolong-viewer"
# assets/ sits next to this file, or inside PyInstaller's _internal folder
BASE_DIR = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
ICON_PATH = os.path.join(BASE_DIR, "assets", "yolong.ico")
# the Yolong character in the About box (the same picture as Yolong PDF Reader's)
BRAND_IMAGE = os.path.join(BASE_DIR, "assets", "brand", "yolong_icon_1024.png")
TITLE_BAR_COLOR = QColor("#232323")    # same as the toolbar -> one dark top area
TITLE_TEXT_COLOR = QColor("#EDEDED")


def keep_awake(on):
    """Stop Windows from turning off the screen or sleeping (slideshow)."""
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        ES_CONTINUOUS, ES_SYSTEM_REQUIRED, ES_DISPLAY_REQUIRED = 0x80000000, 0x1, 0x2
        flags = ES_CONTINUOUS | (ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED if on else 0)
        return bool(ctypes.windll.kernel32.SetThreadExecutionState(flags))
    except Exception:
        return False


def set_wallpaper(path):
    """Windows desktop background (the current fill / fit style is kept)."""
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        SPI_SETDESKWALLPAPER, SPIF_UPDATEINIFILE, SPIF_SENDCHANGE = 0x14, 0x1, 0x2
        return bool(ctypes.windll.user32.SystemParametersInfoW(
            SPI_SETDESKWALLPAPER, 0, path, SPIF_UPDATEINIFILE | SPIF_SENDCHANGE))
    except Exception:
        return False


def instance_name():
    """Pipe name shared by the Yolong Viewer windows of this Windows user."""
    user = os.environ.get("USERNAME") or os.environ.get("USER") or ""
    return "YolongViewer-" + hashlib.sha1(user.lower().encode("utf-8")).hexdigest()[:12]


def send_to_running(path, timeout=3000):
    """Give `path` (None: just come to the front) to a Yolong Viewer that is already
    open. True if it took it, False if none answered (then open a new window)."""
    sock = QLocalSocket()
    sock.connectToServer(instance_name())
    if not sock.waitForConnected(500):
        return False
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.user32.AllowSetForegroundWindow(-1)   # ASFW_ANY: let it come forward
        except Exception:
            pass
    sock.write((os.path.abspath(path) if path else "").encode("utf-8") + b"\n")
    data = b""
    if sock.waitForBytesWritten(timeout):
        deadline = time.time() + timeout / 1000
        while b"\n" not in data and time.time() < deadline:
            if not sock.waitForReadyRead(max(1, int((deadline - time.time()) * 1000))):
                break
            data += bytes(sock.readAll())
        data += bytes(sock.readAll())
    sock.abort()
    return data.startswith(b"ok")


def set_title_bar_color(widget, bg, fg):
    """Colour the native Windows title bar (Windows 11 22000+; ignored elsewhere)."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        from ctypes import wintypes
        hwnd = wintypes.HWND(int(widget.winId()))
        dwm = ctypes.windll.dwmapi
        for attr, c in ((35, bg), (36, fg), (34, bg)):   # caption, text, border
            ref = wintypes.DWORD(c.red() | (c.green() << 8) | (c.blue() << 16))
            dwm.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(ref), ctypes.sizeof(ref))
    except Exception:
        pass

BG_COLOR = QColor("#1b1b1b")
BACKGROUNDS = {"dark": "#1b1b1b", "black": "#000000", "gray": "#808080", "white": "#ffffff",
               "checker": "#1b1b1b"}     # checker: drawn under transparent photos only
GAP = 24                 # px between neighbouring photos while swiping
SWIPE_RATIO = 0.20       # drag farther than 20% of the width -> change photo
FLICK_SPEED = 0.45       # px/ms, a fast flick also changes photo
FLICK_MIN_DX = 30        # ... but only after at least this many px
TAP_MOVE = 12            # px a tap may move
TAP_TIME = 0.35          # s a tap may last
DOUBLE_TAP_TIME = 0.30   # s between two taps
DOUBLE_TAP_DIST = 40     # px between two taps
TAP_NAV_ZONE = 1 / 3     # tap in the left / right third: previous / next photo (option)
LONG_PRESS_TIME = 0.6    # s a finger must rest to open the menu (it opens when lifted)
MENU_AFTER_HOLD_MS = 150 # menu opens this long after the finger is lifted
HOLD_CLICK_GUARD = 1.0   # s after lifting: right clicks are Windows' long press emulation
CLOSE_BUTTON_MS = 3000   # full screen ✕ stays this long after the last touch / mouse move
BARS_CLICK_GUARD = 0.5   # s after the toolbar / thumbnails come back: clicks on them ignored
SIDE_BUTTONS = {Qt.MouseButton.BackButton: -1,      # mouse side buttons: previous / next
                Qt.MouseButton.ForwardButton: +1}
SLIDE_SECONDS = (1, 2, 3, 4, 5, 10, 15, 20, 30, 60)
THUMB_SIZE = QSize(96, 72)
THUMB_AHEAD = 40         # thumbnails loaded beyond each side of the visible strip
THUMB_KEEP = 150         # ... and kept in memory up to this far away

EXT_FMT = {                      # read by Qt itself
    ".jpg": "jpeg", ".jpeg": "jpeg", ".jpe": "jpeg", ".jfif": "jpeg",
    ".png": "png", ".bmp": "bmp", ".gif": "gif", ".webp": "webp",
    ".tif": "tiff", ".tiff": "tiff", ".ico": "ico",
}
PIL_EXTS = {".heic", ".heif", ".hif", ".avif", ".psd"}   # read by Pillow (+ pi-heif)
RAW_EXTS = {                     # camera RAW: the embedded JPEG preview is shown
    ".cr2", ".cr3", ".crw", ".nef", ".nrw", ".arw", ".srf", ".sr2", ".dng",
    ".orf", ".rw2", ".raf", ".pef", ".srw", ".rwl", ".3fr", ".erf", ".kdc", ".mrw",
}
ANIM_EXTS = {".gif", ".webp"}
ANIM_MAX_BYTES = 400 * 1024 * 1024   # bigger animations show only the first frame


# --------------------------------------------------------------------------
# UI text: the Windows language if there is a translation for it, English otherwise.
# Korean and English are here; the other languages are in yolong_i18n.py.
# Set YOLONG_LANG=<code> (ko, en, de, ...; see LANGUAGES) to force a language.
# --------------------------------------------------------------------------
from yolong_i18n import LGPL_URL as _LGPL_URL, QT_SRC_URL as _QT_SRC_URL  # noqa: E402
TEXT = {
    "drop_hint": ("사진을 열려면 '열기'를 누르거나\n사진 파일을 이 창에 끌어다 놓으세요",
                  "Click 'Open' or drag a photo\nonto this window"),
    "loading": ("불러오는 중…", "Loading…"),
    "cannot_open": ("이 파일을 열 수 없습니다", "This file can't be opened"),
    "toolbar": ("도구 모음", "Toolbar"),
    "open_tip": ("열기 (Ctrl+O)", "Open (Ctrl+O)"),
    "rotate_left_tip": ("왼쪽으로 90° 회전 (L)", "Rotate 90° counterclockwise (L)"),
    "rotate_tip": ("오른쪽으로 90° 회전 (R)", "Rotate 90° clockwise (R)"),
    "fit_tip": ("화면에 맞추기 (0)", "Fit to window (0)"),
    "fit_width_tip": ("폭 맞추기 켜기/끄기 (W)", "Fit to width on/off (W)"),
    "thumbs_tip": ("썸네일 줄 보이기/숨기기 (T)", "Show/hide thumbnails (T)"),
    "fullscreen_tip": ("전체 화면 (F11)", "Full screen (F11)"),
    "spread_tip": ("2장씩 보기 켜기/끄기 (D)", "Two pages side by side on/off (D)"),
    "about_tip": ("정보 (F1)", "About (F1)"),
    "print_tip": ("인쇄 (Ctrl+P)", "Print (Ctrl+P)"),
    "print_preview": ("인쇄 미리 보기 - {name}", "Print preview - {name}"),
    "delete_tip": ("휴지통으로 보내기 (Delete)", "Move to the Recycle Bin (Delete)"),
    "delete_title": ("사진 삭제", "Delete photo"),
    "delete_ask": ("이 사진을 휴지통으로 보낼까요?\n\n{name}",
                   "Move this photo to the Recycle Bin?\n\n{name}"),
    "delete_btn": ("삭제", "Delete"),
    "cancel": ("취소", "Cancel"),
    "delete_failed": ("휴지통으로 보내지 못했습니다:\n{name}",
                      "Couldn't move the photo to the Recycle Bin:\n{name}"),
    "m_open": ("열기…", "Open…"),
    "m_print": ("인쇄…", "Print…"),
    "m_delete": ("삭제", "Delete"),
    "m_about": ("프로그램 정보", "About"),
    "m_slideshow": ("슬라이드 쇼", "Slideshow"),
    "m_slide_start": ("시작", "Start"),
    "m_slide_stop": ("중지", "Stop"),
    "m_seconds": ("{n}초", "{n} s"),
    "m_in_order": ("순서대로", "In order"),
    "m_random": ("랜덤하게", "Random"),
    "m_repeat": ("반복하기", "Repeat"),
    "m_tr_slide": ("전환: 밀어서 넘기기", "Transition: slide"),
    "m_tr_fade": ("전환: 페이드", "Transition: fade"),
    "m_tr_none": ("전환: 없음", "Transition: none"),
    "m_info": ("파일 정보 / EXIF", "File info / EXIF"),
    "m_confirm_delete": ("삭제 시 확인 묻기", "Ask before deleting"),
    "m_explorer": ("탐색기에서 파일 위치 열기", "Show in File Explorer"),
    "m_wallpaper": ("바탕 화면 배경으로 설정", "Set as desktop background"),
    "wallpaper_done": ("바탕 화면 배경으로 설정했습니다", "Set as the desktop background"),
    "wallpaper_failed": ("바탕 화면 배경을 바꾸지 못했습니다", "Couldn't change the desktop background"),
    "m_rename": ("이름 바꾸기", "Rename"),
    "rename_label": ("새 이름:", "New name:"),
    "rename_invalid": ("파일 이름에는 다음 문자를 쓸 수 없습니다:\n\\ / : * ? \" < > |",
                       "A file name can't contain any of these characters:\n\\ / : * ? \" < > |"),
    "rename_exists": ("같은 이름의 파일이 이미 있습니다:\n{name}", "A file with this name already exists:\n{name}"),
    "rename_failed": ("이름을 바꾸지 못했습니다:\n{err}", "Couldn't rename the file:\n{err}"),
    "m_rotate": ("오른쪽으로 90° 회전", "Rotate 90° right"),
    "m_rotate_left": ("왼쪽으로 90° 회전", "Rotate 90° left"),
    "m_save_rot": ("회전한 상태로 저장", "Save rotation to file"),
    "m_rot_auto": ("회전하면 바로 파일에 저장", "Save to the file right away when rotating"),
    "rot_view_only": ("이 형식은 파일에 저장할 수 없어 화면에서만 돌렸습니다",
                      "This format can't be saved: rotated on screen only"),
    "rot_saved": ("회전을 파일에 저장했습니다", "Rotation saved to the file"),
    "rot_unsupported": ("이 형식은 회전을 저장할 수 없습니다 (JPEG, PNG, BMP만 가능)",
                        "Rotation can't be saved for this format (JPEG, PNG and BMP only)"),
    "rot_failed": ("회전을 저장하지 못했습니다:\n{err}", "Couldn't save the rotation:\n{err}"),
    "m_copy": ("클립보드로 복사", "Copy to clipboard"),
    "copied": ("클립보드에 복사했습니다", "Copied to the clipboard"),
    "m_wheel": ("마우스 휠", "Mouse wheel"),
    "m_wheel_zoom": ("확대 / 축소", "Zoom in / out"),
    "m_wheel_nav": ("이전 / 다음 사진 (Ctrl+휠: 확대)", "Previous / next photo (Ctrl+wheel: zoom)"),
    "m_sort": ("정렬", "Sort by"),
    "m_sort_name": ("이름", "Name"),
    "m_sort_mtime": ("수정한 날짜", "Date modified"),
    "m_sort_taken": ("촬영 날짜", "Date taken"),
    "m_sort_size": ("파일 크기", "File size"),
    "m_sort_asc": ("오름차순", "Ascending"),
    "m_sort_desc": ("내림차순", "Descending"),
    "m_bg": ("배경색", "Background"),
    "m_bg_dark": ("어두운 회색", "Dark gray"),
    "m_bg_black": ("검정", "Black"),
    "m_bg_gray": ("회색", "Gray"),
    "m_bg_white": ("흰색", "White"),
    "m_bg_checker": ("체크무늬 (투명한 부분 표시)", "Checkerboard (shows transparency)"),
    "m_small": ("작은 사진", "Small photos"),
    "m_small_actual": ("원래 크기로 보기", "Show at actual size"),
    "m_small_fit": ("화면에 맞게 확대", "Enlarge to fit the window"),
    "m_settings": ("설정", "Settings"),
    "filter_pdf": ("PDF", "PDF"),
    "pdf_page": ("{n}쪽", "page {n}"),
    "pdf_failed": ("PDF를 열 수 없습니다:\n{name}", "Couldn't open the PDF:\n{name}"),
    "pdf_password": ("암호가 걸린 PDF는 열 수 없습니다:\n{name}", "Password-protected PDFs can't be opened:\n{name}"),
    "pdf_blocked": ("PDF의 페이지는 삭제하거나 이름을 바꿀 수 없습니다",
                    "Pages of a PDF can't be deleted or renamed"),
    "i_pages": ("페이지", "Pages"),
    "i_page": ("이 페이지", "This page"),
    "i_page_size": ("페이지 크기", "Page size"),
    "i_title": ("제목", "Title"),
    "i_author": ("만든 사람", "Author"),
    "m_spread": ("2장씩 보기 (책)", "Two pages side by side (books)"),
    "m_spread_off": ("끄기 - 한 장씩", "Off - one page at a time"),
    "m_spread_cover": ("켜기 - 첫 장은 표지로 따로", "On - first page alone (cover)"),
    "m_spread_pairs": ("켜기 - 첫 장부터 두 장씩", "On - in pairs from the first page"),
    "spread_blocked": ("2장씩 보기에서는 할 수 없습니다 (설정 > 2장씩 보기 > 끄기)",
                       "Not available with two pages side by side (Settings > Two pages side by side > Off)"),
    "m_language": ("언어 (Language)", "Language (언어)"),
    "m_wrap": ("맨 처음/마지막으로 이어서 넘기기", "Wrap around (last → first)"),
    "m_exit_fs": ("⛶ 전체 화면 끝내기", "⛶ Leave full screen"),
    "exit_fs_tip": ("전체 화면 끝내기 (Esc)", "Leave full screen (Esc)"),
    "m_tap_nav": ("탭해서 넘기기", "Tap to turn"),
    "m_tap_off": ("끄기", "Off"),
    "m_tap_sides": ("화면 왼쪽/오른쪽을 눌러 이전/다음 사진", "Left / right side: previous / next photo"),
    "m_tap_image": ("사진을 누르면 다음 사진 (두 번 눌러 확대는 안 됨)",
                    "Tap the photo: next photo (no double tap zoom on it)"),
    "m_subfolders": ("하위 폴더의 사진도 함께 보기", "Include photos in subfolders"),
    "scanning": ("하위 폴더에서 사진을 찾는 중... {n}장", "Looking for photos in subfolders... {n} found"),
    "scan_stopped": ("찾기를 멈췄습니다: 찾은 {n}장만 열었습니다", "Search stopped: opened the {n} photos found so far"),
    "too_many": ("사진이 너무 많아 처음 {n}장만 열었습니다", "Too many photos: only the first {n} were opened"),
    "m_overlay": ("사진 위에 파일 이름과 촬영 정보 표시", "Show file name and shooting info on the photo"),
    "m_single": ("열려 있는 창에서 사진 열기 (새 창 띄우지 않기)", "Open photos in the window already open"),
    "info_title": ("파일 정보 - {name}", "File info - {name}"),
    "close": ("닫기", "Close"),
    "i_file": ("파일", "File"),
    "i_name": ("이름", "Name"),
    "i_folder": ("폴더", "Folder"),
    "i_size": ("파일 크기", "File size"),
    "i_bytes": ("{n} 바이트", "{n} bytes"),
    "i_dims": ("이미지 크기", "Dimensions"),
    "i_frames": ("프레임", "Frames"),
    "i_format": ("형식", "Format"),
    "i_modified": ("수정한 날짜", "Modified"),
    "i_created": ("만든 날짜", "Created"),
    "i_exif": ("EXIF", "EXIF"),
    "i_no_exif": ("EXIF 정보가 없습니다", "No EXIF information"),
    "i_taken": ("촬영 날짜", "Date taken"),
    "i_camera": ("카메라", "Camera"),
    "i_lens": ("렌즈", "Lens"),
    "i_exposure": ("노출 시간", "Exposure time"),
    "i_fnumber": ("조리개", "Aperture"),
    "i_iso": ("ISO", "ISO"),
    "i_focal": ("초점 거리", "Focal length"),
    "i_focal35": ("35mm 환산 {n} mm", "{n} mm in 35 mm"),
    "i_bias": ("노출 보정", "Exposure bias"),
    "i_flash": ("플래시", "Flash"),
    "i_flash_on": ("발광", "Fired"),
    "i_flash_off": ("발광 안 함", "Did not fire"),
    "i_wb": ("화이트 밸런스", "White balance"),
    "i_auto": ("자동", "Auto"),
    "i_manual": ("수동", "Manual"),
    "i_orient": ("방향", "Orientation"),
    "i_gps": ("GPS 위치", "GPS location"),
    "i_alt": ("고도", "Altitude"),
    "i_software": ("소프트웨어", "Software"),
    "open_title": ("사진 열기", "Open photo"),
    "filter_images": ("이미지", "Images"),
    "filter_all": ("모든 파일", "All files"),
    "not_found": ("찾을 수 없습니다:\n{path}", "Not found:\n{path}"),
    "cant_read_folder": ("폴더를 읽을 수 없습니다:\n{err}", "Can't read the folder:\n{err}"),
    "no_photos": ("이 폴더에는 볼 수 있는 사진이 없습니다",
                  "There are no photos to show in this folder"),
    "about_title": ("{app} 정보", "About {app}"),
    "tagline": ("터치스크린에서 휴대폰처럼 사진을 넘겨 보는 이미지 뷰어",
                "An image viewer that lets you swipe through photos "
                "on a touchscreen, like on a phone"),
    "about_licenses": (
        "이 프로그램은 Qt {qt} 및 PySide6 {pyside}를 "
        f"<a href='{_LGPL_URL}'>GNU LGPL v3</a>에 따라 사용합니다. "
        "Qt 라이브러리(DLL)는 프로그램 폴더에서 교체할 수 있으며, "
        f"소스 코드는 <a href='{_QT_SRC_URL}'>download.qt.io</a>에서 받을 수 있습니다.<br>"
        "HEIC/AVIF/PSD 읽기에는 Pillow, pi-heif, libheif(LGPL v3), libde265(LGPL v3)를 "
        "사용합니다.<br>"
        "그 밖의 라이선스는 프로그램 폴더의 THIRD_PARTY_NOTICES.txt를 참고하세요.",
        "This program uses Qt {qt} and PySide6 {pyside} under the "
        f"<a href='{_LGPL_URL}'>GNU LGPL v3</a>. "
        "The Qt libraries (DLLs) in the program folder can be replaced, and the "
        f"source code is available at <a href='{_QT_SRC_URL}'>download.qt.io</a>.<br>"
        "HEIC/AVIF/PSD support uses Pillow, pi-heif, libheif (LGPL v3) and "
        "libde265 (LGPL v3).<br>"
        "For the other licenses see THIRD_PARTY_NOTICES.txt in the program folder."),
    "about_ocr": ("글자 인식(OCR)에는 Windows OCR과 Tesseract(Apache License 2.0)를 사용합니다.",
                  "Text recognition (OCR) uses Windows OCR and Tesseract (Apache License 2.0)."),
    "ocr_tip": ("글자 인식 (O: 사진 전체, Shift+O: 영역 고르기)",
                "Recognize text (O: whole photo, Shift+O: pick an area)"),
    "m_ocr": ("글자 인식 (OCR)", "Recognize text (OCR)"),
    "m_ocr_area": ("영역을 골라 글자 인식", "Recognize text in an area"),
    "m_ocr_lang": ("글자 인식 언어", "Text recognition language"),
    "m_ocr_auto": ("자동 - 프로그램 언어 + English", "Automatic - program language + English"),
    "ocr_title": ("인식한 글자", "Recognized text"),
    "ocr_reading": ("글자를 읽는 중… (창을 닫으면 멈춥니다)",
                    "Reading the text… (close this window to stop)"),
    "ocr_done": ("인식한 글자입니다 ({langs}). 틀린 곳은 고친 뒤 복사하세요.",
                 "Recognized text ({langs}). Correct any mistakes, then copy it."),
    "ocr_from_pdf": ("PDF에 들어 있는 글자입니다.", "Text stored in the PDF."),
    "ocr_empty": ("글자를 찾지 못했습니다.", "No text was found."),
    "ocr_failed": ("글자를 인식하지 못했습니다: {err}", "Text recognition failed: {err}"),
    "ocr_timeout": ("시간이 너무 오래 걸려 멈췄습니다", "It took too long and was stopped"),
    "ocr_no_engine": ("글자 인식 프로그램(Tesseract)을 찾을 수 없습니다. 프로그램을 다시 설치해 주세요.",
                      "The text recognition engine (Tesseract) wasn't found. Please reinstall the program."),
    "ocr_download_ask": ("{lang} 글자 인식 데이터({size})를 내려받을까요?\n"
                         "한 번만 내려받으면 다음부터는 인터넷 없이 읽습니다.",
                         "Download the text recognition data for {lang} ({size})?\n"
                         "It is downloaded once; after that no internet connection is needed."),
    "ocr_win_tip": ("Windows 설정 > 시간 및 언어 > 언어 및 지역에서 이 언어를 추가하면, "
                    "내려받지 않고 Windows 글자 인식으로 더 정확하게 읽을 수 있습니다.",
                    "If you add this language in Windows Settings > Time & language > Language & region, "
                    "Windows' own text recognition reads it more accurately, without this download."),
    "ocr_downloading": ("{lang} 글자 인식 데이터를 내려받는 중… {pct}%",
                        "Downloading the text recognition data for {lang}… {pct}%"),
    "ocr_download_failed": ("내려받지 못했습니다: {err}\n인터넷 연결을 확인한 뒤 다시 시도하세요.",
                            "The download failed: {err}\nCheck the internet connection and try again."),
    "ocr_need_data": ("{lang} 글자 인식 데이터가 없어서 읽지 못했습니다.",
                      "The text can't be read without the text recognition data for {lang}."),
    "ocr_copy": ("복사", "Copy"),
    "ocr_copy_tip": ("고른 글자를 복사합니다 (고른 글자가 없으면 전체)",
                     "Copies the selected text (all of it if nothing is selected)"),
    "ocr_select_hint": ("읽을 부분을 손가락이나 마우스로 끌어서 고르세요 (Esc: 취소)",
                        "Drag over the part to read with a finger or the mouse (Esc: cancel)"),
    "ocr_cancelled": ("글자 인식을 취소했습니다", "Text recognition cancelled"),
    "orient_1": ("기본", "Normal"),
    "orient_2": ("좌우 반전", "Mirrored"),
    "orient_3": ("180°", "180°"),
    "orient_4": ("상하 반전", "Flipped"),
    "orient_5": ("반전 + 90°", "Mirrored + 90°"),
    "orient_6": ("시계 방향 90°", "90° clockwise"),
    "orient_7": ("반전 + 270°", "Mirrored + 270°"),
    "orient_8": ("반시계 방향 90°", "90° counter-clockwise"),
}
LANG_CODES = tuple(code for code, _ in LANGUAGES)
_lang = None


def system_lang():
    """Code of the Windows language if the program speaks it, else 'en'."""
    loc = QLocale.system()
    lang = loc.language()
    if lang == QLocale.Language.Chinese:
        trad = (loc.script() == QLocale.Script.TraditionalChineseScript
                or loc.name().split("_")[-1] in ("TW", "HK", "MO"))
        return "zh-hant" if trad else "zh-hans"
    return {QLocale.Language.Korean: "ko", QLocale.Language.German: "de",
            QLocale.Language.French: "fr", QLocale.Language.Spanish: "es",
            QLocale.Language.Russian: "ru", QLocale.Language.Mongolian: "mn",
            QLocale.Language.Japanese: "ja"}.get(lang, "en")


def ui_lang():
    """Language code (see LANGUAGES): YOLONG_LANG, else the choice saved in the menu
    (the installer stores the setup language there), else the Windows language."""
    global _lang
    if _lang is None:
        forced = os.environ.get("YOLONG_LANG", "").lower()
        saved = str(QSettings(ORG_NAME, ORG_NAME).value("language", "") or "").lower()
        if forced in LANG_CODES:
            _lang = forced
        elif saved in LANG_CODES:
            _lang = saved
        else:
            _lang = system_lang()
    return _lang


def set_ui_lang(lang):
    global _lang
    _lang = lang
    QSettings(ORG_NAME, ORG_NAME).setValue("language", lang)


def text_in(key, lang):
    """Text of `key` in `lang`; English where a translation is missing."""
    if lang == "ko":
        return TEXT[key][0]
    return TRANSLATIONS.get(lang, {}).get(key, TEXT[key][1])


def text_key(text):
    """TEXT key whose current-language text is `text` (None if there is none)."""
    lang = ui_lang()
    return next((k for k in TEXT if text_in(k, lang) == text and "{" not in text), None)


def tr(key, **kw):
    text = text_in(key, ui_lang())
    return text.format(**kw) if kw else text


def supported_exts():
    import importlib.util
    fmts = {bytes(f).decode().lower() for f in QImageReader.supportedImageFormats()}
    exts = {ext for ext, fmt in EXT_FMT.items() if fmt in fmts} | RAW_EXTS
    if importlib.util.find_spec("PIL") is not None:
        exts |= {".avif", ".psd"}
        if importlib.util.find_spec("pi_heif") is not None:
            exts |= PIL_EXTS
    return exts


def natural_key(name):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", name)]


def _tiff_date(t):
    """DateTimeOriginal (else DateTime) 'YYYY:MM:DD HH:MM:SS' from TIFF/EXIF data."""
    if t[:2] not in (b"II", b"MM"):
        return None
    bo = "little" if t[:2] == b"II" else "big"
    u16 = lambda o: int.from_bytes(t[o:o + 2], bo)
    u32 = lambda o: int.from_bytes(t[o:o + 4], bo)

    def entries(ifd):
        if not 0 < ifd < len(t) - 2:
            return {}
        out = {}
        for k in range(min(u16(ifd), 500)):
            e = ifd + 2 + 12 * k
            if e + 12 > len(t):
                break
            out[u16(e)] = e
        return out

    def ascii_at(e):
        n = u32(e + 4)
        off = e + 8 if n <= 4 else u32(e + 8)
        v = t[off:off + n].split(b"\0")[0].decode("ascii", "replace").strip()
        return v if re.match(r"\d{4}:\d\d:\d\d \d\d:\d\d:\d\d", v) and not v.startswith("0000") else None

    try:
        ifd0 = entries(u32(4))
        if 0x8769 in ifd0:
            exif = entries(u32(ifd0[0x8769] + 8))
            if 0x9003 in exif and (v := ascii_at(exif[0x9003])):
                return v
        if 0x0132 in ifd0:
            return ascii_at(ifd0[0x0132])
    except (ValueError, IndexError):
        pass
    return None


def exif_date(path):
    """Date taken from the start of a JPEG or TIFF based file (fast: 64 KB read), or None."""
    try:
        with open(path, "rb") as f:
            data = f.read(65536)
    except OSError:
        return None
    if data[:2] in (b"II", b"MM"):                 # TIFF, CR2, NEF, ARW, DNG, ...
        return _tiff_date(data)
    if data[:2] != b"\xff\xd8":
        return None
    i = 2
    while i + 4 <= len(data) and data[i] == 0xFF:
        marker, size = data[i + 1], int.from_bytes(data[i + 2:i + 4], "big")
        if marker == 0xE1 and data[i + 4:i + 10] == b"Exif\0\0":
            return _tiff_date(data[i + 10:i + 2 + size])
        if marker in (0xDA, 0xD9):
            break
        i += 2 + size
    return None


def format_time(ts, fmt="%Y-%m-%d %H:%M:%S"):
    """Local time text, or '' for dates Windows can't show (e.g. before 1970)."""
    try:
        return datetime.datetime.fromtimestamp(ts).strftime(fmt)
    except (OSError, OverflowError, ValueError):
        return ""


SORT_KEYS = ("name", "mtime", "taken", "size")


def sort_files(files, by="name", desc=False):
    """Sort paths by name (natural), date modified, date taken or size; ties by name."""
    def stat(f):
        try:
            return os.stat(f)
        except OSError:
            return None

    def key(f):
        # folder first: with subfolders, each folder's photos stay together
        name = (natural_key(os.path.dirname(f)), natural_key(os.path.basename(f)))
        if by == "name":
            return (name,)
        st = stat(f)
        if by == "size":
            return (st.st_size if st else 0, name)
        mtime = st.st_mtime if st else 0
        if by == "taken":
            d = exif_date(f) or format_time(mtime, "%Y:%m:%d %H:%M:%S")
            return (d, name)
        return (mtime, name)
    return sorted(files, key=key, reverse=desc)


MAX_FILES = 50000          # a whole drive opened with subfolders: stop here
SKIP_DIRS = {"$recycle.bin", "system volume information"}


def list_photos(folder, exts, subfolders=False, limit=MAX_FILES, progress=None):
    """(paths, cut): image files in folder, and below it when subfolders is on
    (hidden / system folders skipped). cut is True when `limit` was reached or
    progress(count) - called after each folder - returned False (cancelled).
    Raises OSError if `folder` itself can't be read."""
    def is_photo(e):
        try:
            return e.is_file() and os.path.splitext(e.name)[1].lower() in exts
        except OSError:
            return False

    if not subfolders:
        with os.scandir(folder) as it:
            return [e.path for e in it if is_photo(e)], False
    out, stack = [], [folder]
    while stack:
        d = stack.pop()
        try:
            with os.scandir(d) as it:
                entries = list(it)
        except OSError:
            if d == folder:
                raise
            continue
        subs = []
        for e in entries:
            if is_photo(e):
                out.append(e.path)
                continue
            try:
                if (not e.is_dir(follow_symlinks=False) or e.is_junction()
                        or e.name.startswith(".") or e.name.lower() in SKIP_DIRS
                        or getattr(e.stat(follow_symlinks=False), "st_file_attributes", 0) & 0x6):
                    continue          # 0x2 hidden, 0x4 system
            except OSError:
                continue
            subs.append(e.path)
        if len(out) >= limit:
            return out[:limit], True
        if progress is not None and not progress(len(out)):
            return out, True
        stack.extend(sorted(subs, key=lambda x: natural_key(os.path.basename(x)), reverse=True))
    return out, False


SPREAD_MAX_H = 4000        # two pages side by side: size of the joined full image
SPREAD_MAX_W = 8000
SPREAD_GAP_COLOR = QColor("#3a3a3a")


def compose_pages(images, max_h, max_w=None):
    """Book pages side by side, scaled to one height (at most max_h, and at most max_w
    wide in all). None stands for a page that could not be read (a gray area)."""
    ok = [im for im in images if im is not None and not im.isNull()]
    h = min(max(im.height() for im in ok), max_h)

    def widths(h):
        return [max(1, round(im.width() * h / im.height())) if im is not None and not im.isNull()
                else max(1, round(h * 0.7)) for im in images]
    ws = widths(h)
    if max_w and sum(ws) > max_w:
        h = max(1, int(h * max_w / sum(ws)))
        ws = widths(h)
    alpha = any(im.hasAlphaChannel() for im in ok)
    out = QImage(sum(ws), h, QImage.Format.Format_ARGB32_Premultiplied if alpha
                 else QImage.Format.Format_RGB32)
    out.fill(Qt.GlobalColor.transparent if alpha else SPREAD_GAP_COLOR)
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    x = 0
    for im, w in zip(images, ws):
        if im is None or im.isNull():
            p.fillRect(x, 0, w, h, SPREAD_GAP_COLOR)
        elif im.width() == w and im.height() == h:
            p.drawImage(x, 0, im)
        else:
            p.drawImage(QRectF(x, 0, w, h), im)
        x += w
    p.end()
    return out


def same_path(a, b):
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


# --------------------------------------------------------------------------
# Decoding (runs in worker threads)
# --------------------------------------------------------------------------
def _display_format(img):
    if img.isNull() or img.format() in (QImage.Format.Format_RGB32,
                                        QImage.Format.Format_ARGB32_Premultiplied):
        return img
    return img.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied
                               if img.hasAlphaChannel() else QImage.Format.Format_RGB32)


_pil_ready = False


def ensure_pil():
    """Import Pillow (+ pi-heif) on the GUI thread, only when first needed.
    Importing them from a worker thread can deadlock in PySide6's import hook."""
    global _pil_ready
    if not _pil_ready:
        try:
            from PIL import Image, ImageOps  # noqa: F401
        except ImportError:
            return False
        try:
            import pi_heif
            pi_heif.register_heif_opener()
        except ImportError:
            pass
        Image.init()                  # import all format plugins here, not in a worker
        _pil_ready = True
    return True


def _read_pil(path):
    """HEIC / HEIF / AVIF (and anything else Pillow knows) -> QImage."""
    if not _pil_ready:                       # see ensure_pil()
        return QImage()
    from PIL import Image, ImageOps
    with Image.open(path) as im:
        im = ImageOps.exif_transpose(im)
        if im.mode in ("RGBA", "LA", "PA") or "transparency" in im.info:
            im, fmt, ch = im.convert("RGBA"), QImage.Format.Format_RGBA8888, 4
        else:
            im, fmt, ch = im.convert("RGB"), QImage.Format.Format_RGB888, 3
        data = im.tobytes()
        return QImage(data, im.width, im.height, im.width * ch, fmt).copy()


_JPEG_SOF_OK = {0xC0, 0xC1, 0xC2}   # baseline / extended / progressive, not lossless


def _jpeg_streams(data):
    """[(width, height, start, end)] of the ordinary JPEG images embedded in a RAW file."""
    found, pos, n = [], 0, len(data)
    while True:
        s = data.find(b"\xff\xd8\xff", pos)
        if s < 0:
            return found
        pos, i, size = s + 2, s + 2, None
        while i + 4 <= n and data[i] == 0xFF:
            m = data[i + 1]
            if m == 0xFF:                          # fill byte
                i += 1
                continue
            seg = int.from_bytes(data[i + 2:i + 4], "big")
            if seg < 2:
                break
            if 0xC0 <= m <= 0xCF and m not in (0xC4, 0xC8, 0xCC):
                if m not in _JPEG_SOF_OK:          # lossless JPEG = raw sensor data
                    break
                h = int.from_bytes(data[i + 5:i + 7], "big")
                w = int.from_bytes(data[i + 7:i + 9], "big")
                size = (w, h)
            elif m == 0xDA:                        # scan data runs until EOI
                e = data.find(b"\xff\xd9", i + 2 + seg)
                if e > 0 and size and min(size) >= 64:
                    found.append((size[0], size[1], s, e + 2))
                    pos = e + 2                    # skip JPEGs nested inside this one
                break
            i += 2 + seg


def _tiff_orientation(data):
    """EXIF orientation (1-8) from the IFD0 of TIFF data, 0 if absent.
    Works for TIFF based RAW files (CR2, NEF, ARW, DNG...) and JPEG EXIF blocks."""
    if data[:2] not in (b"II", b"MM"):
        return 0
    bo = "little" if data[:2] == b"II" else "big"
    try:
        ifd = int.from_bytes(data[4:8], bo)
        for k in range(int.from_bytes(data[ifd:ifd + 2], bo)):
            e = ifd + 2 + 12 * k
            if int.from_bytes(data[e:e + 2], bo) == 0x0112:
                v = int.from_bytes(data[e + 8:e + 10], bo)
                return v if 1 <= v <= 8 else 0
    except (ValueError, IndexError):
        pass
    return 0


def _jpeg_orientation(jpg):
    """EXIF orientation inside a JPEG stream, 0 if it has none."""
    i = 2
    while i + 4 <= len(jpg) and jpg[i] == 0xFF:
        m = jpg[i + 1]
        seg = int.from_bytes(jpg[i + 2:i + 4], "big")
        if m == 0xDA or seg < 2:
            break
        if m == 0xE1 and jpg[i + 4:i + 10] == b"Exif\x00\x00":
            return _tiff_orientation(jpg[i + 10:i + 2 + seg])
        i += 2 + seg
    return 0


def _apply_orientation(img, o):
    if o in (2, 4, 5, 7):
        img = img.mirrored(o in (2, 5, 7), o == 4)
    deg = {3: 180, 5: 270, 6: 90, 7: 90, 8: 270}.get(o, 0)
    return img.transformed(QTransform().rotate(deg)) if deg else img


def _read_raw(path, thumb=None):
    """Camera RAW -> its largest embedded JPEG preview (for thumbnails: the
    smallest one that is still big enough).
    Uses QImage.fromData, not a Python-made QBuffer: a Python QIODevice calls back
    into Python while Qt holds its image plugin lock, which deadlocks worker threads."""
    with open(path, "rb") as f:
        data = f.read()
    streams = sorted(_jpeg_streams(data), key=lambda t: t[0] * t[1], reverse=True)
    if thumb is not None:
        big_enough = [t for t in streams if t[0] >= thumb.width() and t[1] >= thumb.height()]
        streams = big_enough[-1:] + streams
    raw_orient = _tiff_orientation(data)
    for _, _, s, e in streams:
        jpg = data[s:e]
        img = QImage.fromData(jpg, "JPEG")
        if img.isNull():
            continue
        orient = _jpeg_orientation(jpg) or raw_orient
        return _apply_orientation(img, orient) if orient > 1 else img
    return QImage()


# EXIF orientation as (mirrored, degrees clockwise) applied in that order
ORIENT_OPS = {1: (False, 0), 2: (True, 0), 3: (False, 180), 4: (True, 180),
              5: (True, 270), 6: (False, 90), 7: (True, 90), 8: (False, 270)}
ROT_SAVE_EXTS = {".jpg", ".jpeg", ".jpe", ".jfif", ".png", ".bmp"}


def rotated_orientation(o, degrees):
    """EXIF orientation after turning the photo `degrees` more clockwise."""
    mirrored, rot = ORIENT_OPS.get(o, (False, 0))
    want = (mirrored, (rot + degrees) % 360)
    return next(k for k, v in ORIENT_OPS.items() if v == want)


def _jpeg_exif_segment(data):
    """(start, end) of the EXIF APP1 segment, and where a new one may go."""
    if data[:2] != bytes([0xFF, 0xD8]):
        return None, 2
    i, insert_at = 2, 2
    while i + 4 <= len(data) and data[i] == 0xFF:
        marker = data[i + 1]
        size = int.from_bytes(data[i + 2:i + 4], "big")
        if marker == 0xE1 and data[i + 4:i + 10] == b"Exif" + bytes(2):
            return (i, i + 2 + size), insert_at
        if marker == 0xE0:
            insert_at = i + 2 + size          # after JFIF APP0
        if marker in (0xDA, 0xD9) or not 0xE0 <= marker <= 0xEF and marker != 0xFE:
            break
        i += 2 + size
    return None, insert_at


def jpeg_with_orientation(data, o):
    """JPEG bytes with EXIF orientation `o`; the image data is not touched (lossless)."""
    seg, insert_at = _jpeg_exif_segment(data)
    if seg is not None:
        t0 = seg[0] + 10                       # TIFF header inside the segment
        t = data[t0:seg[1]]
        if t[:2] in (b"II", b"MM"):
            bo = "little" if t[:2] == b"II" else "big"
            ifd = int.from_bytes(t[4:8], bo)
            n = int.from_bytes(t[ifd:ifd + 2], bo)
            for k in range(n):
                e = ifd + 2 + 12 * k
                if int.from_bytes(t[e:e + 2], bo) == 0x0112:      # patch the value in place
                    out = bytearray(data)
                    out[t0 + e + 8:t0 + e + 10] = o.to_bytes(2, bo)
                    return bytes(out)
    # no orientation tag yet: write the EXIF block again with it (needs Pillow)
    if not ensure_pil():
        raise OSError("Pillow is needed for this file")
    from PIL import Image
    exif = Image.Exif()
    if seg is not None:
        exif.load(data[seg[0] + 4:seg[1]])
    exif[0x0112] = o
    payload = exif.tobytes()                   # starts with Exif header
    if len(payload) + 2 > 0xFFFF:
        raise OSError("EXIF block too large")
    app1 = bytes([0xFF, 0xE1]) + (len(payload) + 2).to_bytes(2, "big") + payload
    if seg is not None:
        return data[:seg[0]] + app1 + data[seg[1]:]
    return data[:insert_at] + app1 + data[insert_at:]


def rotation_format(path):
    """'jpeg', 'png', 'bmp' if the rotation can be saved into this file, else None.
    Decided by the file's content, not its name (an iPhone HEIC may be called .jpg)."""
    try:
        with open(path, "rb") as f:
            head = f.read(8)
    except OSError:
        return None
    if head[:3] == bytes([0xFF, 0xD8, 0xFF]):
        return "jpeg"
    if head == bytes([0x89]) + b"PNG" + bytes([0x0D, 0x0A, 0x1A, 0x0A]):
        return "png"
    if head[:2] == b"BM":
        return "bmp"
    return None


def save_rotation(path, degrees):
    """Turn the file itself `degrees` clockwise. JPEG: EXIF orientation only (lossless);
    PNG / BMP: pixels are rewritten. Writes a temporary file, then replaces the original."""
    kind = rotation_format(path)
    if kind is None:
        raise ValueError("not a JPEG, PNG or BMP file")
    tmp = path + ".yolong-tmp"
    try:
        if kind in ("png", "bmp"):
            reader = QImageReader(path)
            reader.setAutoTransform(True)
            img = reader.read()
            if img.isNull():
                raise OSError(reader.errorString())
            if not img.transformed(QTransform().rotate(degrees)).save(tmp, kind.upper()):
                raise OSError("write failed")
            del reader                         # release the file before replacing it
        else:
            with open(path, "rb") as f:
                data = f.read()
            seg, _ = _jpeg_exif_segment(data)
            old = 1
            if seg is not None:
                old = _tiff_orientation(data[seg[0] + 10:seg[1]]) or 1
            with open(tmp, "wb") as f:
                f.write(jpeg_with_orientation(data, rotated_orientation(old, degrees)))
        for attempt in range(20):              # a thumbnail loader may have it open briefly
            try:
                os.replace(tmp, path)
                break
            except PermissionError:
                if attempt == 19:
                    raise
                time.sleep(0.05)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


PDF_SEP = "|"              # "book.pdf|3" = page 4 of book.pdf ("|" can't be in a Windows path)
PDF_FULL_PX = 3200         # long edge a PDF page is drawn at: sharp when zoomed in 2-3x
_pdf_local = threading.local()   # per thread: (path, mtime, generation, document, file)
_pdf_lock = threading.Lock()
_pdf_files = []            # the files those documents read from (all threads)
_pdf_gen = 0               # pdf_release() makes every held document stale


def pdf_page_path(pdf, n):
    return f"{pdf}{PDF_SEP}{n}"


def pdf_page(path):
    """(PDF path, page number from 0) for a PDF page entry, else None."""
    pdf, sep, n = path.rpartition(PDF_SEP)
    return (pdf, int(n)) if sep and n.isdigit() else None


def pdf_open(path):
    """(QPdfDocument or None, error key or None). One document is kept per thread; it reads
    from a file opened here, which pdf_release() closes (an open file can't be renamed or
    deleted in File Explorer)."""
    from PySide6.QtCore import QFile, QIODevice
    from PySide6.QtPdf import QPdfDocument
    try:
        stamp = os.stat(path).st_mtime_ns
    except OSError:
        return None, "pdf_failed"
    held = getattr(_pdf_local, "doc", None)
    if held is not None and held[:3] == (path, stamp, _pdf_gen):
        return held[3], None
    _pdf_local.doc = None
    if held is not None and held[2] == _pdf_gen:        # another PDF / changed file: let it go
        held[4].close()
        with _pdf_lock:
            if held[4] in _pdf_files:
                _pdf_files.remove(held[4])
    f = QFile(path)
    if not f.open(QIODevice.OpenModeFlag.ReadOnly):
        return None, "pdf_failed"
    doc = QPdfDocument()
    doc.load(f)
    if doc.status() != QPdfDocument.Status.Ready or doc.pageCount() < 1:
        err = doc.error()
        f.close()
        return None, ("pdf_password" if err in (QPdfDocument.Error.IncorrectPassword,
                                                QPdfDocument.Error.UnsupportedSecurityScheme)
                      else "pdf_failed")
    with _pdf_lock:
        gen = _pdf_gen
        _pdf_files.append(f)
    _pdf_local.doc = (path, stamp, gen, doc, f)
    return doc, None


def pdf_release():
    """Close the files of every PDF document held by any thread, so the PDF can be renamed
    or deleted. Call only while no thread is drawing a page; documents are opened again
    when needed."""
    global _pdf_gen
    with _pdf_lock:
        _pdf_gen += 1
        files = list(_pdf_files)
        _pdf_files.clear()
    for f in files:
        f.close()


def read_pdf_page(pdf, n, long_edge=PDF_FULL_PX):
    """Page n of a PDF drawn on white paper, its long edge `long_edge` pixels."""
    doc, _ = pdf_open(pdf)
    if doc is None or not 0 <= n < doc.pageCount():
        return QImage()
    pt = doc.pagePointSize(n)
    if pt.width() <= 0 or pt.height() <= 0:
        return QImage()
    k = long_edge / max(pt.width(), pt.height())
    size = QSize(max(1, round(pt.width() * k)), max(1, round(pt.height() * k)))
    page = doc.render(n, size)
    out = QImage(size, QImage.Format.Format_RGB32)
    out.fill(QColor("white"))                   # pages are drawn on a transparent background
    if not page.isNull():
        q = QPainter(out)
        q.drawImage(0, 0, page)
        q.end()
    return out


def read_image(path, thumb=None):
    """Decode any supported file (EXIF orientation applied). thumb: QSize hint."""
    page = pdf_page(path)
    if page is not None:
        try:
            return read_pdf_page(page[0], page[1],
                                 max(thumb.width(), thumb.height()) if thumb else PDF_FULL_PX)
        except Exception:
            return QImage()
    ext = os.path.splitext(path)[1].lower()
    try:
        if ext in RAW_EXTS:
            return _read_raw(path, thumb)
        if ext in PIL_EXTS:
            return _read_pil(path)
    except Exception:
        return QImage()
    reader = QImageReader(path)
    reader.setAutoTransform(True)
    if thumb is not None and reader.size().isValid():
        reader.setScaledSize(reader.size().scaled(thumb, Qt.AspectRatioMode.KeepAspectRatio))
    img = reader.read()
    if img.isNull():
        try:                    # e.g. an iPhone HEIC saved with a .jpg name
            img = _read_pil(path)
        except Exception:
            pass
    return img


def read_animation(path):
    """(frames, delays_ms) for animated GIF / WebP, or None for a still image."""
    reader = QImageReader(path)
    if not reader.supportsAnimation() or reader.imageCount() == 1:
        return None
    frames, delays, total = [], [], 0
    while len(frames) < 5000:
        img = reader.read()
        if img.isNull():
            break
        img = _display_format(img)
        total += img.sizeInBytes()
        if total > ANIM_MAX_BYTES:
            return None
        d = reader.nextImageDelay()
        frames.append(img)
        delays.append(d if d > 10 else 100)    # what browsers do with 0 / tiny delays
    return (frames, delays) if len(frames) > 1 else None


# --------------------------------------------------------------------------
# Background loading
# --------------------------------------------------------------------------
class LoaderSignals(QObject):
    image_loaded = Signal(str, object)           # path, Entry
    thumb_loaded = Signal(str, QImage)           # path, thumbnail


class ImageTask(QRunnable):
    def __init__(self, path, preview_px, signals):
        super().__init__()
        self.path = path
        self.preview_px = preview_px
        self.signals = signals
        self.setAutoDelete(False)   # the window keeps a reference (tryTake)

    def run(self):
        anim = None
        if os.path.splitext(self.path)[1].lower() in ANIM_EXTS:
            anim = read_animation(self.path)
        if anim:
            frames, delays = anim
            entry = Entry(frames[0], frames[0], frames, delays)
        else:
            img = _display_format(read_image(self.path))
            preview = img
            ps = self.preview_px
            if img.width() > ps or img.height() > ps:
                preview = img.scaled(ps, ps, Qt.AspectRatioMode.KeepAspectRatio,
                                     Qt.TransformationMode.SmoothTransformation)
            entry = Entry(img, preview)
        try:
            self.signals.image_loaded.emit(self.path, entry)
        except RuntimeError:   # window already closed
            pass


class ThumbTask(QRunnable):
    def __init__(self, path, box, signals):
        super().__init__()
        self.path = path
        self.box = box                # thumbnail size in device pixels
        self.signals = signals
        self.setAutoDelete(False)     # the window keeps a reference (tryTake)

    def run(self):
        box = self.box
        img = read_image(self.path, box)
        if not img.isNull() and (img.width() > box.width() or img.height() > box.height()):
            img = img.scaled(box, Qt.AspectRatioMode.KeepAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
        try:
            self.signals.thumb_loaded.emit(self.path, img)
        except RuntimeError:
            pass


# --------------------------------------------------------------------------
# Text recognition (OCR): Windows OCR, else Tesseract
# --------------------------------------------------------------------------
OCR_LANGS = {"ko": "kor", "en": "eng", "de": "deu", "es": "spa", "fr": "fra", "mn": "mon",
             "ru": "rus", "ja": "jpn", "zh-hans": "chi_sim", "zh-hant": "chi_tra"}
OCR_ENLARGE_BELOW = 2500   # px long edge: smaller pictures (screenshots) are read at 2x
OCR_TIMEOUT = 300          # s for one picture
OCR_BORDER = 24            # px of white put around a picked part
# Page segmentation "one block of text": the most accurate for documents and screenshots.
# The automatic mode (3) cut Korean pages into pieces and read them as noise. Lines of
# side-by-side columns get joined, so such pages are read one column at a time (pick it).
OCR_PSM = 6
_CJK = "぀-ヿ㐀-䶿一-鿿豈-﫿＀-￯"
_CJK_GAP = re.compile(f"(?<=[{_CJK}]) +(?=[{_CJK}])")   # Tesseract puts spaces between them
# Windows OCR (built into Windows 10/11) reads screens and photographed pages far better
# than Tesseract, and fast. It reads the languages added in the Windows settings; the
# others (and Mongolian, which it does not know) are read with Tesseract.
WIN_OCR_TAGS = {"ko": "ko", "en": "en", "de": "de", "es": "es", "fr": "fr", "ru": "ru",
                "ja": "ja", "zh-hans": "zh-hans", "zh-hant": "zh-hant"}
WIN_OCR_ENLARGE_BELOW = 1500   # px long edge: smaller pictures are read at 2x
# The program comes with Tesseract and its English data; other languages are downloaded
# the first time they are needed (tessdata_fast, this commit; SHA256, bytes).
OCR_DATA_URL = ("https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/"
                "87416418657359cb625c412a48b6e1d6d41c29bd/")
OCR_DATA = {
    "kor": ("6b85e11d9bbf07863b97b3523b1b112844c43e713df8b66418a081fd1060b3b2", 1677415),
    "eng": ("7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2", 4113088),
    "deu": ("19d219bbb6672c869d20a9636c6816a81eb9a71796cb93ebe0cb1530e2cdb22d", 1525436),
    "fra": ("ced037562e8c80c13122dece28dd477d399af80911a28791a66a63ac1e3445ca", 1130365),
    "spa": ("6f2e04d02774a18f01bed44b1111f2cd7f3ba7ac9dc4373cd3f898a40ea6b464", 2294433),
    "rus": ("e16e5e036cce1d9ec2b00063cf8b54472625b9e14d893a169e2b0dedeb4df225", 3861738),
    "mon": ("a151a3806d61ac43619cd383896d551ba5c3b07388ffec6fc83c8c604d677570", 2137042),
    "jpn": ("1f5de9236d2e85f5fdf4b3c500f2d4926f8d9449f28f5394472d9e8d83b91b4d", 2471260),
    "chi_sim": ("a5fcb6f0db1e1d6d8522f39db4e848f05984669172e584e8d76b6b3141e1f730", 2469156),
    "chi_tra": ("529c5b5797d64b126065cd55f2bb4c7fd7b15790798091b1ff259941a829330b", 2366642),
}
OCR_NEED_DATA = "\x00need-data"   # (engine error: the language data must be downloaded first)


def find_tesseract():
    """(tesseract.exe, its tessdata folder or None), or (None, None). The build puts it in
    the program folder; from source: the tesseract folder next to this file, the
    YOLONG_TESSERACT environment variable, or an installed Tesseract."""
    cands = [os.environ.get("YOLONG_TESSERACT", ""),
             os.path.join(BASE_DIR, "tesseract", "tesseract.exe"),
             shutil.which("tesseract") or ""]
    for var in ("ProgramFiles", "LOCALAPPDATA"):
        root = os.environ.get(var)
        if root:
            cands.append(os.path.join(root, "Tesseract-OCR", "tesseract.exe"))
            cands.append(os.path.join(root, "Programs", "Tesseract-OCR", "tesseract.exe"))
    for exe in cands:
        if exe and os.path.isfile(exe):
            data = os.path.join(os.path.dirname(exe), "tessdata")
            return exe, (data if os.path.isdir(data) else None)
    return None, None


def ocr_lang_code(choice):
    """Program language code to read for the OCR language setting ("auto": the UI's)."""
    code = choice if choice in OCR_LANGS else ui_lang()
    return code if code in OCR_LANGS else "en"


_win_ocr_langs = None


def win_ocr_lang(code):
    """Windows OCR language tag to read the program language `code` with, or None when
    Windows OCR is missing or doesn't have that language (YOLONG_NO_WINOCR=1: never)."""
    global _win_ocr_langs
    want = WIN_OCR_TAGS.get(code)
    if want is None or os.environ.get("YOLONG_NO_WINOCR"):
        return None
    if _win_ocr_langs is None:
        try:
            from winrt.windows.media.ocr import OcrEngine
            _win_ocr_langs = [lang.language_tag for lang in OcrEngine.available_recognizer_languages]
        except Exception:              # not Windows 10+, or the winrt packages are missing
            _win_ocr_langs = []
    for tag in _win_ocr_langs:         # "ko", "en-US", "zh-Hans-CN", ...
        if tag.lower() == want or tag.lower().startswith(want + "-"):
            return tag
    return None


def ocr_data_dir():
    """Where downloaded Tesseract language data goes (YolongViewer/tessdata in %LOCALAPPDATA%)."""
    return os.path.join(QStandardPaths.writableLocation(
        QStandardPaths.StandardLocation.GenericDataLocation), "YolongViewer", "tessdata")


def tesseract_setup(code):
    """(tesseract.exe or None, tessdata folder, [languages], [languages to download]) for
    the program language `code`, with English added. The data comes with the program
    (English) or was downloaded; Tesseract reads one folder, so when the download folder
    is used, English is copied there."""
    exe, bundled = find_tesseract()
    want = [OCR_LANGS[code]] + (["eng"] if code != "en" else [])
    has = lambda folder, lang: bool(folder) and os.path.isfile(os.path.join(folder, lang + ".traineddata"))
    if exe is None or all(has(bundled, lang) for lang in want):
        return exe, bundled, want, []
    if bundled is None and os.path.dirname(exe) != os.path.join(BASE_DIR, "tesseract"):
        bundled = os.path.join(os.path.dirname(exe), "tessdata")   # (an installed Tesseract)
    folder, missing = ocr_data_dir(), []
    for lang in want:
        if has(folder, lang):
            continue
        try:
            if not has(bundled, lang):
                raise OSError
            os.makedirs(folder, exist_ok=True)
            shutil.copyfile(os.path.join(bundled, lang + ".traineddata"),
                            os.path.join(folder, lang + ".traineddata"))
        except OSError:
            missing.append(lang)
    return exe, folder, want, missing


def ocr_flat(img, margin=0):
    """The picture on white (transparent parts white), with a white margin around it."""
    if not img.hasAlphaChannel() and not margin:
        return img
    flat = QImage(img.width() + 2 * margin, img.height() + 2 * margin, QImage.Format.Format_RGB32)
    flat.fill(QColor("white"))
    q = QPainter(flat)
    q.drawImage(margin, margin, img)
    q.end()
    return flat


def ocr_rows(lines):
    """Text of Windows OCR lines [(text, x, y, w, h)]: lines side by side (a table, a
    receipt, a phone screen) are put on one row, a tab between far apart parts. A page
    in text columns (several rows with two long lines) keeps the order Windows gives."""
    rows = []                                  # [top, bottom, [lines]]
    for ln in sorted(lines, key=lambda q: (q[2], q[1])):
        _, x, y, w, h = ln
        cy = y + h / 2
        for row in rows:
            if row[0] <= cy <= row[1] and all(x >= o[1] + o[3] or x + w <= o[1] for o in row[2]):
                row[2].append(ln)
                break
        else:
            rows.append([y, y + h, [ln]])
    long_line = lambda t: len(t.split()) >= 4 or len(t) >= 16
    if sum(1 for r in rows if sum(long_line(q[0]) for q in r[2]) >= 2) >= 3:
        return "\n".join(q[0] for q in lines)
    out = []
    for _, _, row in rows:
        row.sort(key=lambda q: q[1])
        text = row[0][0]
        for prev, ln in zip(row, row[1:]):
            gap = ln[1] - (prev[1] + prev[3])
            text += ("\t" if gap > 2 * max(prev[4], ln[4]) else " ") + ln[0]
        out.append(text)
    return "\n".join(out)


def win_ocr(img, tag, src_size, cut=False):
    """Text of the picture read with Windows OCR in the language `tag`. src_size: long
    edge of the whole picture (small ones, screenshots, are enlarged), None: as it is.
    cut: a picked part (given a white margin)."""
    from winrt.windows.globalization import Language
    from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
    from winrt.windows.media.ocr import OcrEngine
    from winrt.windows.storage.streams import DataWriter
    img = ocr_flat(img, OCR_BORDER if cut else 0)
    if src_size is not None and src_size < WIN_OCR_ENLARGE_BELOW:
        img = img.scaled(img.width() * 2, img.height() * 2, Qt.AspectRatioMode.IgnoreAspectRatio,
                         Qt.TransformationMode.SmoothTransformation)
    limit = OcrEngine.max_image_dimension
    if max(img.width(), img.height()) > limit:
        img = img.scaled(limit, limit, Qt.AspectRatioMode.KeepAspectRatio,
                         Qt.TransformationMode.SmoothTransformation)
    img = img.convertToFormat(QImage.Format.Format_RGBA8888)
    engine = OcrEngine.try_create_from_language(Language(tag))
    if engine is None:
        raise RuntimeError(f"Windows OCR: {tag}")
    w = DataWriter()
    w.write_bytes(bytes(img.constBits())[:img.sizeInBytes()])
    bmp = SoftwareBitmap.create_copy_from_buffer(w.detach_buffer(), BitmapPixelFormat.RGBA8,
                                                 img.width(), img.height())
    op = engine.recognize_async(bmp)
    try:
        result = op.get()              # (a worker thread)
    except RuntimeError:               # a single-threaded apartment (the GUI thread) can't block
        import asyncio

        async def recognize():
            return await op
        result = asyncio.run(recognize())
    lines = []
    for line in result.lines:
        boxes = [wd.bounding_rect for wd in line.words]
        if not boxes:
            continue
        x0, y0 = min(b.x for b in boxes), min(b.y for b in boxes)
        x1, y1 = max(b.x + b.width for b in boxes), max(b.y + b.height for b in boxes)
        lines.append((line.text, x0, y0, x1 - x0, y1 - y0))
    return ocr_rows(lines)


def ocr_prepare(img, enlarge, cut=False):
    """The picture as PNG bytes the way Tesseract reads it best: gray, enlarged 2x if
    asked (small text of screenshots), transparent parts white. cut: a picked part,
    given a white border (text cut close is read badly without one; whole pictures
    have their own margins and are read a little worse with one)."""
    img = ocr_flat(img, OCR_BORDER if cut else 0).convertToFormat(QImage.Format.Format_Grayscale8)
    if enlarge:                      # (after the gray: read better than the other way round)
        img = img.scaled(img.width() * 2, img.height() * 2, Qt.AspectRatioMode.IgnoreAspectRatio,
                         Qt.TransformationMode.SmoothTransformation)
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG", 90)                      # (90: fast, little compression)
    return bytes(buf.data())


def ocr_clean(text, langs=()):
    """Tidy recognized (or PDF) text: Unix line ends, no trailing spaces, at most one
    blank line, and no spaces between Chinese / Japanese characters."""
    text = text.replace("\f", "").replace("\r\n", "\n").replace("\r", "\n").replace("\u2029", "\n")
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(line.rstrip() for line in text.split("\n")))
    if any(lang in ("jpn", "chi_sim", "chi_tra") for lang in langs):
        text = _CJK_GAP.sub("", text)
    return text.strip()


def pdf_text(pdf, n, rect=None, stop=lambda: False):
    """Text stored in page n of a PDF ("" if there is none, e.g. a scanned page), lines
    as on the page. rect: only the characters inside this part of the page (0-1 of its
    size). stop(): True to give up ("" then)."""
    doc, _ = pdf_open(pdf)
    if doc is None or not 0 <= n < doc.pageCount():
        return ""
    try:
        sel = doc.getAllText(n)
        count = sel.endIndex() if sel.isValid() else 0
        pt = doc.pagePointSize(n)
        box = (QRectF(rect.x() * pt.width(), rect.y() * pt.height(),
                      rect.width() * pt.width(), rect.height() * pt.height()) if rect is not None else None)
        out, last, space = [], None, False
        for i in range(count):          # character by character: getAllText has no line breaks
            if i % 200 == 0 and stop():
                return ""
            c = doc.getSelectionAtIndex(n, i, 1)
            ch, r = c.text(), c.boundingRectangle()
            if not ch.strip() or r.isEmpty():          # spaces and line ends have no box
                space = True
                continue
            if box is not None and not box.contains(r.center()):
                space = True
                continue
            if last is not None:      # (boxes are the ink of each glyph, gaps vary)
                if r.center().y() > last.bottom() or r.bottom() < last.top():   # next line
                    out.append("\n")
                elif space or r.left() - last.right() > max(r.height(), last.height()):
                    out.append(" ")
            out.append(ch)
            last, space = r, False
        return ocr_clean("".join(out))
    except Exception:
        return ""


class OcrSignals(QObject):
    done = Signal(int, str, str, bool)  # job number, text, error message ("" if none), OCR used
    progress = Signal(int, int)         # job number, percent of the language data downloaded
    fetched = Signal(int, str)          # job number, error message ("" : downloaded)


class OcrTask(QRunnable):
    """Reads text in a worker thread. parts, joined by a blank line:
      ("img", QImage, size, cut)  read (size: long edge of the whole picture, small ones are
                                  enlarged; cut: a picked part)
      ("pdf", pdf, n, rect, rot)  PDF page n (rect: a part, 0-1 of the page, or None):
                                  its stored text, else the page drawn and read
    engine: ("win", language tag) for Windows OCR, ("tess", exe, tessdata) for Tesseract.
    langs: Tesseract language names. engine_error: why the engine can't be used ("" if it
    can), told only if needed."""

    def __init__(self, job, parts, engine, langs, engine_error, signals):
        super().__init__()
        self.job, self.parts, self.engine = job, parts, engine
        self.langs, self.engine_error, self.signals = langs, engine_error, signals
        self.used_ocr = False
        self.cancelled = False
        self._proc = None
        self._lock = threading.Lock()

    def cancel(self):
        """Stop at once (kills a running Tesseract); nothing is sent then."""
        with self._lock:
            self.cancelled = True
            proc = self._proc
        if proc is not None and proc.poll() is None:
            try:
                proc.kill()
            except OSError:
                pass

    def _read(self, img, size, cut=False):
        if self.engine_error:
            raise RuntimeError(self.engine_error)
        self.used_ocr = True
        if self.engine[0] == "win":
            return ocr_clean(win_ocr(img, self.engine[1], size, cut), self.langs)
        return self._tesseract(img, size is not None and size < OCR_ENLARGE_BELOW, cut)

    def _tesseract(self, img, enlarge, cut=False):
        _, exe, tessdata = self.engine
        png = ocr_prepare(img, enlarge, cut)
        cmd = [exe] + (["--tessdata-dir", tessdata] if tessdata else []) + [
            "stdin", "stdout", "-l", "+".join(self.langs), "--psm", str(OCR_PSM), "--dpi", "300"]
        flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        with self._lock:
            if self.cancelled:
                return ""
            self._proc = proc = subprocess.Popen(
                cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                creationflags=flags)
        try:
            out, err = proc.communicate(png, timeout=OCR_TIMEOUT)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.communicate()
            raise RuntimeError(tr("ocr_timeout"))
        if proc.returncode != 0 and not self.cancelled:
            lines = [ln for ln in err.decode("utf-8", "replace").splitlines() if ln.strip()]
            raise RuntimeError(lines[-1] if lines else f"exit code {proc.returncode}")
        return ocr_clean(out.decode("utf-8", "replace"), self.langs)

    def _pdf_part(self, pdf, n, rect, rot):
        text = pdf_text(pdf, n, rect, lambda: self.cancelled)
        if text or self.cancelled:
            return text
        img = read_pdf_page(pdf, n)                  # a scanned page: read the picture
        if img.isNull():
            return ""
        if rect is not None:
            w, h = img.width(), img.height()
            img = img.copy(QRect(int(rect.x() * w), int(rect.y() * h),
                                 max(1, round(rect.width() * w)), max(1, round(rect.height() * h))))
        if rot:
            img = img.transformed(QTransform().rotate(rot))
        return self._read(img, None, rect is not None)   # (drawn big enough already)

    def run(self):
        texts, error = [], ""
        try:
            for part in self.parts:
                if self.cancelled:
                    return
                if part[0] == "pdf":
                    texts.append(self._pdf_part(*part[1:]))
                else:
                    texts.append(self._read(*part[1:]))
        except Exception as ex:              # (OSError: tesseract.exe couldn't start)
            error = str(ex) or type(ex).__name__
        if self.cancelled:
            return
        try:
            self.signals.done.emit(self.job, "\n\n".join(t for t in texts if t), error, self.used_ocr)
        except RuntimeError:                 # window already closed
            pass


class OcrDataTask(QRunnable):
    """Downloads Tesseract language data (OCR_DATA) into `folder` in a worker thread;
    each file is checked with its SHA256 before it is used."""

    def __init__(self, job, langs, folder, signals):
        super().__init__()
        self.job, self.langs, self.folder, self.signals = job, langs, folder, signals
        self.cancelled = False

    def cancel(self):
        self.cancelled = True

    def run(self):
        import hashlib
        import urllib.request
        total = sum(OCR_DATA[lang][1] for lang in self.langs)
        got, error, tmp = 0, "", None
        try:
            os.makedirs(self.folder, exist_ok=True)
            for lang in self.langs:
                digest, _ = OCR_DATA[lang]
                dest = os.path.join(self.folder, lang + ".traineddata")
                tmp = dest + ".part"
                req = urllib.request.Request(OCR_DATA_URL + lang + ".traineddata",
                                             headers={"User-Agent": f"YolongViewer/{__version__}"})
                h = hashlib.sha256()
                with urllib.request.urlopen(req, timeout=30) as r, open(tmp, "wb") as f:
                    while block := r.read(1 << 16):
                        if self.cancelled:
                            raise InterruptedError
                        f.write(block)
                        h.update(block)
                        got += len(block)
                        self.signals.progress.emit(self.job, min(99, got * 100 // total))
                if h.hexdigest() != digest:
                    raise ValueError("SHA256")
                os.replace(tmp, dest)
                tmp = None
        except InterruptedError:
            pass
        except Exception as ex:
            error = str(ex) or type(ex).__name__
        if tmp is not None:
            try:
                os.remove(tmp)
            except OSError:
                pass
        if self.cancelled:
            return
        try:
            self.signals.fetched.emit(self.job, error)
        except RuntimeError:                 # window already closed
            pass


def _human_size(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024


def _ratio(v):
    try:
        return float(v)
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def _gps_deg(dms, ref):
    try:
        d, m_, s_ = (float(x) for x in dms)
    except (TypeError, ValueError, ZeroDivisionError):
        return None
    v = d + m_ / 60 + s_ / 3600
    return -v if str(ref).upper() in ("S", "W") else v


def _exif_text(v):
    if isinstance(v, bytes):
        v = v.decode("utf-8", "replace")
    return str(v).strip("\x00 ").strip()


def read_exif(path, raw=False):
    """EXIF fields as [(label, text)] (empty if none or Pillow is missing).
    raw: the TEXT key ("i_taken", ...) instead of the translated label."""
    if not ensure_pil():
        return []
    from PIL import ExifTags, Image
    try:
        with Image.open(path) as im:
            exif = im.getexif()
            ifd = exif.get_ifd(ExifTags.IFD.Exif)
            gps = exif.get_ifd(ExifTags.IFD.GPSInfo)
    except Exception:
        return []
    out = []

    def add(key, value):
        if value not in (None, ""):
            out.append((key if raw else tr(key), value))

    taken = _exif_text(ifd.get(0x9003) or exif.get(0x0132) or "")
    if re.match(r"\d{4}:\d\d:\d\d ", taken):
        taken = taken[:10].replace(":", "-") + taken[10:]     # 2026:05:01 -> 2026-05-01
    add("i_taken", taken)
    make, model = _exif_text(exif.get(0x010F, "")), _exif_text(exif.get(0x0110, ""))
    if make and model.lower().startswith(make.split()[0].lower()):
        make = ""                      # "Canon Canon EOS R5" -> "Canon EOS R5"
    add("i_camera", " ".join(x for x in (make, model) if x))
    add("i_lens", _exif_text(ifd.get(0xA434, "")))
    t = _ratio(ifd.get(0x829A))
    if t:
        add("i_exposure", f"1/{round(1 / t)} s" if t < 0.5 else f"{t:g} s")
    f = _ratio(ifd.get(0x829D))
    if f:
        add("i_fnumber", f"f/{f:.1f}")
    iso = ifd.get(0x8827)
    if isinstance(iso, (tuple, list)):
        iso = iso[0] if iso else None
    if iso:
        add("i_iso", str(iso))
    fl = _ratio(ifd.get(0x920A))
    if fl:
        text = f"{fl:g} mm"
        f35 = ifd.get(0xA405)
        if f35:
            text += f" ({tr('i_focal35', n=f35)})"
        add("i_focal", text)
    bias = _ratio(ifd.get(0x9204))
    if bias is not None and 0x9204 in ifd:
        add("i_bias", f"{bias:+.1f} EV")
    flash = ifd.get(0x9209)
    if isinstance(flash, int):
        add("i_flash", tr("i_flash_on") if flash & 1 else tr("i_flash_off"))
    wb = ifd.get(0xA403)
    if wb in (0, 1):
        add("i_wb", tr("i_manual") if wb else tr("i_auto"))
    o = exif.get(0x0112)
    if f"orient_{o}" in TEXT:
        add("i_orient", tr(f"orient_{o}"))
    lat, lon = _gps_deg(gps.get(2), gps.get(1)), _gps_deg(gps.get(4), gps.get(3))
    if lat is not None and lon is not None:
        add("i_gps", f"{lat:.6f}, {lon:.6f}")
        alt = _ratio(gps.get(6))
        if alt is not None:
            add("i_alt", f"{-alt if gps.get(5) == 1 else alt:.0f} m")
    add("i_software", _exif_text(exif.get(0x0131, "")))
    return out


class Entry:
    """A decoded photo: full resolution image + screen sized preview.
    Animated GIF / WebP keep all frames; `frame` is the one shown now."""
    __slots__ = ("frames", "delays", "frame", "_preview", "_pix", "_pix_frame")

    def __init__(self, full, preview, frames=None, delays=None):
        self.frames = frames or [full]
        self.delays = delays or []
        self.frame = 0
        self._preview = preview
        self._pix = None
        self._pix_frame = -1

    @property
    def animated(self):
        return len(self.frames) > 1

    @property
    def full(self):
        return self.frames[self.frame]

    @property
    def preview(self):
        return self.frames[self.frame] if self.animated else self._preview

    @property
    def ok(self):
        return not self.frames[0].isNull()

    def pixmap(self):
        if self._pix is None or self._pix_frame != self.frame:
            self._pix = QPixmap.fromImage(self.preview)
            self._pix_frame = self.frame
        return self._pix


# --------------------------------------------------------------------------
# The photo area: swipe, pinch, pan, double tap
# --------------------------------------------------------------------------
class ImageView(QWidget):
    request_nav = Signal(int)          # -1 previous, +1 next
    tapped = Signal()                  # single tap / click
    exit_requested = Signal()          # the full screen ✕
    menu_requested = Signal(QPoint)    # right click / long press, global position
    zoom_changed = Signal(float)       # percent of real pixels
    width_fit_changed = Signal(bool)   # fit to width turned on / off
    area_selected = Signal(QRectF)     # OCR: part picked, 0-1 of the unrotated picture
    select_cancelled = Signal()        # OCR: picking a part ended without one

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_AcceptTouchEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMinimumSize(300, 200)     # (the window has its own, bigger, minimum)
        self.setCursor(Qt.CursorShape.OpenHandCursor)

        self.cur = self.prev_e = self.next_e = None
        self.rot = self.rot_prev = self.rot_next = 0
        self.has_prev = self.has_next = False
        self.name = ""
        self.message = tr("drop_hint")

        self.scale = 1.0
        self.pan = QPointF()
        self.swipe_dx = 0.0
        # fit to width: the photo fills the window's width, top first; stays on for the
        # next photos and when the window changes size, until another zoom
        self.width_fit = False

        self.mode = None            # None | 'swipe' | 'pan' | 'pinch' | 'idle'
        self.wheel_nav = False      # wheel changes the photo instead of zooming
        self.bg = QColor(BG_COLOR)
        self.checker = False
        self._checker_brush = None
        self.enlarge_small = False  # fit small photos to the window instead of 100%
        self.overlay = []           # text lines drawn at the bottom left (file name, EXIF)
        self._no_overlay = False
        self._fade_pix = None       # previous picture fading out (slideshow)
        self._fade_alpha = 0.0
        self._fade_anim = None
        self._wheel_acc = 0
        self._touching = False
        self._mouse_down = False
        self._drag_id = None
        self._start = QPointF()
        self._last = QPointF()
        self._hist = []
        self._btn_touch = None

        self.select_mode = False      # OCR: a drag draws a box instead of moving the photo
        self._sel = None              # (start, end) of the box being drawn
        self._sel_id = None           # the finger drawing it
        self._sel_hover_y = None      # mouse height while picking: the hint keeps away

        self.tap_nav = "off"          # Settings > Tap to turn: "off", "sides" or "image"
        self._hold_pos = None         # long press: where the "lift for the menu" ring is
        self.hold_ended_t = 0.0       # when the last long press was lifted
        self._tap_valid = False
        self._tap_t0 = 0.0
        self._tap_pos = QPointF()
        self._last_tap_t = 0.0
        self._last_tap_pos = QPointF()
        self._single_tap_timer = QTimer(self, singleShot=True,
                                        interval=int(DOUBLE_TAP_TIME * 1000))
        self._single_tap_timer.timeout.connect(self.tapped.emit)
        self._long_press_timer = QTimer(self, singleShot=True,
                                        interval=int(LONG_PRESS_TIME * 1000))
        self._long_press_timer.timeout.connect(self._on_long_press)

        self._anim = None
        self._anim_step = None
        self._anim_done = None

        self._frame_timer = QTimer(self, singleShot=True)   # animated GIF / WebP
        self._frame_timer.timeout.connect(self._next_frame)

        self.btn_prev = self._make_nav_button("‹", -1)
        self.btn_next = self._make_nav_button("›", +1)
        self._update_buttons()

        # full screen: ✕ in the top right corner, shown for a few seconds on every touch
        self.btn_close = QToolButton(self)
        self.btn_close.setText("✕")
        f = QFont()
        f.setPointSize(16)
        self.btn_close.setFont(f)
        self.btn_close.setFixedSize(52, 52)
        self.btn_close.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_close.setStyleSheet(
            "QToolButton{background:rgba(0,0,0,130);color:white;border:none;border-radius:26px;}"
            "QToolButton:hover{background:rgba(0,0,0,190);}")
        self.btn_close.clicked.connect(self.exit_requested.emit)
        self.btn_close.hide()
        self._close_on = False
        self._last_mouse_gpos = QPointF()
        self._close_timer = QTimer(self, singleShot=True, interval=CLOSE_BUTTON_MS)
        self._close_timer.timeout.connect(self.btn_close.hide)
        self.setMouseTracking(True)   # a mouse move shows the ✕ too

    def set_close_button(self, on):
        """Full screen on / off: the ✕ shows now, and again whenever the screen is touched."""
        self._close_on = on
        if on:
            self.poke_close_button()
        else:
            self._close_timer.stop()
            self.btn_close.hide()

    def poke_close_button(self):
        if self._close_on:
            self.btn_close.show()
            self.btn_close.raise_()
            self._close_timer.start()

    # ---- nav buttons --------------------------------------------------
    def _make_nav_button(self, text, direction):
        b = QToolButton(self)
        b.setText(text)
        f = QFont()
        f.setPointSize(26)
        b.setFont(f)
        b.setFixedSize(52, 52)
        b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.setStyleSheet(
            "QToolButton{background:rgba(0,0,0,110);color:white;border:none;"
            "border-radius:26px;padding-bottom:6px;}"
            "QToolButton:hover{background:rgba(0,0,0,170);}")
        b.clicked.connect(lambda: self.step_nav(direction))
        return b

    def _update_buttons(self):
        self.btn_prev.setVisible(self.has_prev and not self.select_mode)
        self.btn_next.setVisible(self.has_next and not self.select_mode)

    def resizeEvent(self, e):
        y = (self.height() - self.btn_prev.height()) // 2
        self.btn_prev.move(12, y)
        self.btn_next.move(self.width() - self.btn_next.width() - 12, y)
        self.btn_close.move(self.width() - self.btn_close.width() - 16, 16)
        old = e.oldSize()
        if self.width_fit and self.cur is not None and self.cur.ok:
            # fit to width: refit, with the same line of the photo at the top of the window
            _, lh = self._logical_size(self.cur, self.rot)
            oh = old.height() if old.height() > 0 else self.height()
            top = (lh * self.scale / 2 - oh / 2 - self.pan.y()) / self.scale
            s = self.width_scale()
            changed = s != self.scale
            self.scale = s
            self.pan = self._clamp_pan(QPointF(0, lh * s / 2 - self.height() / 2 - top * s), s)
            if changed:
                self._emit_zoom()
            super().resizeEvent(e)
            return
        # zoomed in at the old size? (at the new, smaller size a fitted photo would look
        # zoomed, e.g. when the bars come back in full screen, and stay too big)
        if old.width() > 0 and old.height() > 0:
            zoomed = (self.cur is not None and self.cur.ok
                      and self.scale > self._fit_for(self.cur, self.rot, old) * 1.01)
        else:
            zoomed = self.is_zoomed()
        if zoomed and self.scale > self.fit_scale():   # (a bigger window may fit it whole)
            self.pan = self._clamp_pan(self.pan, self.scale)
        else:
            s = self.fit_scale()
            changed = s != self.scale
            self.scale = s
            self.pan = QPointF()
            if changed and self.cur is not None and self.cur.ok:
                self._emit_zoom()          # the zoom % in the toolbar follows the window size
        super().resizeEvent(e)

    # ---- content ------------------------------------------------------
    def set_images(self, cur, prev, nxt, rots, has_prev, has_next, name, reset):
        refit = reset or cur is not self.cur or rots[1] != self.rot
        if reset:
            self._cancel_anim()
            self.swipe_dx = 0.0
            if self.select_mode:                    # another photo: the box is off
                self.cancel_select()
                self.select_cancelled.emit()
        if cur is not self.cur:
            self._frame_timer.stop()
            if cur is not None and cur.animated:      # only the shown photo plays
                self._frame_timer.start(cur.delays[cur.frame])
        self.cur, self.prev_e, self.next_e = cur, prev, nxt
        self.rot_prev, self.rot, self.rot_next = rots
        self.has_prev, self.has_next = has_prev, has_next
        self.name = name
        if refit and self.mode not in ("pan", "pinch"):
            if self.width_fit and cur is not None and cur.ok:
                self.scale = self.width_scale()
                self.pan = self._width_top(self.scale)
            else:
                self.scale = self.fit_scale()
                self.pan = QPointF()
            self._emit_zoom()
        self._update_buttons()
        self.update()

    def _next_frame(self):
        e = self.cur
        if e is None or not e.animated:
            return
        e.frame = (e.frame + 1) % len(e.frames)
        self.update()
        self._frame_timer.start(e.delays[e.frame])

    def set_message(self, text):
        self.message = text
        self.update()

    def set_overlay(self, lines):
        lines = [t for t in lines if t]
        if lines != self.overlay:
            self.overlay = lines
            self.update()

    def _draw_overlay(self, p):
        p.save()
        p.setOpacity(1.0)
        f = QFont(self.font())
        f.setPixelSize(14)
        p.setFont(f)
        fm = p.fontMetrics()
        pad, margin, lh = 8, 12, fm.height()
        room = max(40, self.width() - 2 * margin - 2 * pad)
        lines = [fm.elidedText(t, Qt.TextElideMode.ElideMiddle, room) for t in self.overlay]
        tw = max(fm.horizontalAdvance(t) for t in lines)
        box = QRectF(margin, self.height() - margin - 2 * pad - lh * len(lines),
                     tw + 2 * pad, lh * len(lines) + 2 * pad)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 150))
        p.drawRoundedRect(box, 6, 6)
        p.setPen(QColor("#f2f2f2"))
        for k, t in enumerate(lines):
            p.drawText(QRectF(box.x() + pad, box.y() + pad + k * lh, tw + 2, lh),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, t)
            p.setPen(QColor("#c8c8c8"))          # shooting info a little dimmer than the name
        p.restore()

    # ---- geometry helpers ----------------------------------------------
    @staticmethod
    def _logical_size(e, rot):
        if e is None or not e.ok:
            return 1.0, 1.0
        w, h = e.full.width(), e.full.height()
        return (h, w) if rot % 180 else (w, h)

    def _photo_rect(self):
        """Where the photo is on screen (all of the view while loading or unreadable)."""
        if self.cur is None or not self.cur.ok:
            return QRectF(self.rect())
        lw, lh = self._logical_size(self.cur, self.rot)
        w, h = lw * self.scale, lh * self.scale
        c = self._center()
        return QRectF(c.x() - w / 2, c.y() - h / 2, w, h)

    def _fit_for(self, e, rot, size=None):
        lw, lh = self._logical_size(e, rot)
        w, h = (size.width(), size.height()) if size is not None else (self.width(), self.height())
        if w <= 0 or h <= 0:
            return 1.0
        s = min(w / lw, h / lh)
        return s if self.enlarge_small else min(s, 1.0)         # 1.0: never enlarge

    def fit_scale(self):
        return self._fit_for(self.cur, self.rot)

    def max_scale(self):
        return max(self.fit_scale() * 10, 4.0)

    def width_scale(self):
        """Scale at which the photo fills the window's width (small photos too)."""
        lw, _ = self._logical_size(self.cur, self.rot)
        if self.width() <= 0 or lw <= 0:
            return self.fit_scale()
        return min(max(self.width() / lw, self.fit_scale()), self.max_scale())

    def _width_top(self, s):
        """pan that shows the top of the photo at scale s."""
        _, lh = self._logical_size(self.cur, self.rot)
        return QPointF(0, max(0.0, (lh * s - self.height()) / 2))

    def _set_width_fit(self, on):
        if on != self.width_fit:
            self.width_fit = on
            self.width_fit_changed.emit(on)

    def _width_room(self):
        """Fit to width with nothing to pan sideways: a sideways swipe changes the photo."""
        lw, _ = self._logical_size(self.cur, self.rot)
        return self.width_fit and lw * self.scale <= self.width() + 1

    def is_zoomed(self):
        return self.cur is not None and self.cur.ok and self.scale > self.fit_scale() * 1.01

    def _center(self):
        return QPointF(self.width() / 2 + self.pan.x(), self.height() / 2 + self.pan.y())

    def _clamp_pan(self, pan, s):
        lw, lh = self._logical_size(self.cur, self.rot)
        ex = max(0.0, (lw * s - self.width()) / 2)
        ey = max(0.0, (lh * s - self.height()) / 2)
        return QPointF(min(max(pan.x(), -ex), ex), min(max(pan.y(), -ey), ey))

    def _pan_for(self, s2, anchor):
        """pan that keeps the image point under `anchor` fixed when zooming to s2."""
        c = self._center()
        ix = (anchor.x() - c.x()) / self.scale
        iy = (anchor.y() - c.y()) / self.scale
        newc = QPointF(anchor.x() - ix * s2, anchor.y() - iy * s2)
        pan = newc - QPointF(self.width() / 2, self.height() / 2)
        return self._clamp_pan(pan, s2)

    def _emit_zoom(self):
        self.zoom_changed.emit(self.scale * self.devicePixelRatioF() * 100)

    # ---- zoom API -----------------------------------------------------
    def zoom_to(self, s2, anchor=None, animate=False):
        if self.cur is None or not self.cur.ok:
            return
        self._set_width_fit(False)
        if anchor is None:
            anchor = QPointF(self.width() / 2, self.height() / 2)
        s2 = min(max(s2, self.fit_scale()), self.max_scale())
        if animate:
            self._animate_zoom(s2, anchor)
        else:
            self.pan = self._pan_for(s2, anchor)
            self.scale = s2
            self._emit_zoom()
            self.update()

    def zoom_by(self, factor, anchor=None):
        self.zoom_to(self.scale * factor, anchor)

    def fit(self, animate=True):
        self.zoom_to(self.fit_scale(), None, animate)

    def fit_width(self, animate=True):
        """Fit to width on (top of the photo first), or back to fit to window when on."""
        if self.cur is None or not self.cur.ok:
            return
        if self.width_fit:
            self.fit(animate)
            return
        self._finish_anim()
        s1 = self.width_scale()
        p1 = self._width_top(s1)
        self._set_width_fit(True)
        if not animate:
            self.scale, self.pan = s1, p1
            self._emit_zoom()
            self.update()
            return
        s0, p0 = self.scale, QPointF(self.pan)

        def step(v):
            self.scale = s0 + (s1 - s0) * v
            self.pan = p0 + (p1 - p0) * v
            self._emit_zoom()
            self.update()

        self._animate(220, step)

    def toggle_zoom(self, pos):
        if self.cur is None or not self.cur.ok:
            return
        if self.is_zoomed():
            self._animate_zoom(self.fit_scale(), pos)
            return
        fit = self.fit_scale()
        actual = 1.0 / self.devicePixelRatioF()          # 100% = real pixels
        target = actual if actual > fit * 1.6 else fit * 2.5
        self._animate_zoom(min(target, self.max_scale()), pos)

    # ---- animations ---------------------------------------------------
    def _animate(self, ms, step, done=None):
        self._finish_anim()
        a = QVariantAnimation(self)
        a.setStartValue(0.0)
        a.setEndValue(1.0)
        a.setDuration(ms)
        a.setEasingCurve(QEasingCurve.Type.OutCubic)
        a.valueChanged.connect(lambda v: step(float(v)))
        a.finished.connect(self._on_anim_finished)
        self._anim, self._anim_step, self._anim_done = a, step, done
        a.start()

    def _on_anim_finished(self):
        a, done = self._anim, self._anim_done
        self._anim = self._anim_step = self._anim_done = None
        if a is not None:
            a.deleteLater()
        if done:
            done()
        self.update()

    def _finish_anim(self):
        """Jump a running animation to its end (and run its completion)."""
        if self._anim is not None:
            step = self._anim_step
            self._anim.stop()
            step(1.0)
            self._on_anim_finished()

    def _cancel_anim(self):
        if self._anim is not None:
            self._anim.stop()
            self._anim.deleteLater()
            self._anim = self._anim_step = self._anim_done = None

    def _animate_zoom(self, s1, anchor):
        self._set_width_fit(False)
        s0, p0 = self.scale, QPointF(self.pan)
        p1 = self._pan_for(s1, anchor)

        def step(v):
            self.scale = s0 + (s1 - s0) * v
            self.pan = p0 + (p1 - p0) * v
            self._emit_zoom()
            self.update()

        self._animate(220, step)

    def _animate_swipe(self, target, direction):
        dx0 = self.swipe_dx

        def step(v):
            self.swipe_dx = dx0 + (target - dx0) * v
            self.update()

        def done():
            if direction:
                self.request_nav.emit(direction)   # window resets swipe_dx
            else:
                self.swipe_dx = 0.0

        ms = 120 + int(160 * min(1.0, abs(target - dx0) / max(1, self.width())))
        self._animate(ms, step, done)

    def step_nav(self, direction):
        """Previous / next photo at once, no slide (arrow buttons, keyboard, wheel).
        Only a swipe (and the slideshow's slide transition) slides."""
        if self.mode is not None:
            return
        self._finish_anim()
        if (direction < 0 and not self.has_prev) or (direction > 0 and not self.has_next):
            return
        self.request_nav.emit(direction)

    def animate_nav(self, direction):
        """Slide to the previous / next photo (slideshow "slide" transition)."""
        if self.mode is not None:
            return
        self._finish_anim()
        if (direction < 0 and not self.has_prev) or (direction > 0 and not self.has_next):
            return
        if self.is_zoomed() or not self.isVisible():
            self.request_nav.emit(direction)
            return
        self._animate_swipe(-direction * (self.width() + GAP), direction)

    # ---- gesture core (shared by touch and mouse) ------------------------
    def _gesture_start(self, pos):
        self._finish_anim()
        self._tap_valid = True
        self._tap_t0 = time.perf_counter()
        self._tap_pos = QPointF(pos)

    def _begin_drag(self, pos, allow_swipe=True, point_id=None):
        if allow_swipe and self.is_zoomed() and self._width_room():
            self.mode = "decide"          # sideways: next photo, up/down: scroll
        elif self.is_zoomed():
            self.mode = "pan"
        elif allow_swipe:
            self.mode = "swipe"
        else:
            self.mode = "idle"
        self._drag_id = point_id
        self._start = QPointF(pos) - QPointF(self.swipe_dx, 0)
        self._last = QPointF(pos)
        self._hist = [(time.perf_counter(), pos.x())]

    def _update_drag(self, pos):
        if (pos - self._tap_pos).manhattanLength() > TAP_MOVE:
            self._tap_valid = False
            self._long_press_timer.stop()
        d = pos - self._last
        self._last = QPointF(pos)
        now = time.perf_counter()
        self._hist.append((now, pos.x()))
        while len(self._hist) > 2 and now - self._hist[0][0] > 0.15:
            self._hist.pop(0)

        if self.mode == "decide":
            m = pos - self._start
            if m.manhattanLength() <= TAP_MOVE:
                return
            self.mode = "swipe" if abs(m.x()) > abs(m.y()) else "pan"
        if self.mode == "pan":
            self.pan = self._clamp_pan(self.pan + d, self.scale)
            self.update()
        elif self.mode == "swipe":
            dx = pos.x() - self._start.x()
            if (dx > 0 and not self.has_prev) or (dx < 0 and not self.has_next):
                dx *= 0.3                              # rubber band at the ends
            self.swipe_dx = dx
            self.update()

    def _velocity(self):
        h = self._hist
        if len(h) < 2:
            return 0.0
        t1, x1 = h[-1]
        t0, x0 = h[0]
        for t, x in h:
            if t1 - t <= 0.1:
                t0, x0 = t, x
                break
        dt = (t1 - t0) * 1000
        return (x1 - x0) / dt if dt > 0 else 0.0

    def _finish_swipe(self):
        w = self.width()
        dx = self.swipe_dx
        v = self._velocity()
        if self.has_next and (dx < -w * SWIPE_RATIO or (dx < -FLICK_MIN_DX and v < -FLICK_SPEED)):
            self._animate_swipe(-(w + GAP), +1)
        elif self.has_prev and (dx > w * SWIPE_RATIO or (dx > FLICK_MIN_DX and v > FLICK_SPEED)):
            self._animate_swipe(w + GAP, -1)
        elif dx != 0:
            self._animate_swipe(0.0, 0)

    def _begin_pinch(self, a, b):
        self._long_press_timer.stop()
        if self._hold_pos is not None:   # a second finger after a long press: no menu
            self._hold_pos = None
            self.update()
        self.swipe_dx = 0.0
        self._set_width_fit(False)
        self.mode = "pinch"
        self._tap_valid = False
        c = (a + b) / 2
        self._p_d0 = max(1.0, ((a.x() - b.x()) ** 2 + (a.y() - b.y()) ** 2) ** 0.5)
        self._p_s0 = self.scale
        center = self._center()
        self._p_ix = QPointF((c.x() - center.x()) / self.scale, (c.y() - center.y()) / self.scale)

    def _update_pinch(self, a, b):
        if self.cur is None or not self.cur.ok:
            return
        c = (a + b) / 2
        d = max(1.0, ((a.x() - b.x()) ** 2 + (a.y() - b.y()) ** 2) ** 0.5)
        s = self._p_s0 * d / self._p_d0
        s = min(max(s, self.fit_scale() * 0.6), self.max_scale())
        newc = QPointF(c.x() - self._p_ix.x() * s, c.y() - self._p_ix.y() * s)
        self.scale = s
        self.pan = self._clamp_pan(newc - QPointF(self.width() / 2, self.height() / 2), s)
        self._emit_zoom()
        self.update()

    def _end_gesture(self, pos):
        self._long_press_timer.stop()
        mode, self.mode = self.mode, None
        self._drag_id = None
        if mode == "swipe":
            self._finish_swipe()
        elif self.cur is not None and self.cur.ok and self.scale < self.fit_scale() * 0.999:
            self._animate_zoom(self.fit_scale(), QPointF(self.width() / 2, self.height() / 2))
        if self._tap_valid and time.perf_counter() - self._tap_t0 < TAP_TIME:
            self._handle_tap(pos)
        self._tap_valid = False
        self.update()

    def _handle_tap(self, pos):
        if self.tap_nav != "off" and not self.is_zoomed():
            # "sides": left / right third, previous / next; "image": on the photo, next.
            # At once, no wait for a double tap, so quick taps go on photo after photo;
            # elsewhere double tap and tap stay as they are
            if self.tap_nav == "sides":
                w = self.width()
                d = -1 if pos.x() < w * TAP_NAV_ZONE else 1 if pos.x() > w * (1 - TAP_NAV_ZONE) else 0
            else:
                d = 1 if self._photo_rect().contains(pos) else 0
            if d:
                self._single_tap_timer.stop()
                self._last_tap_t = 0.0
                self.step_nav(d)
                return
        now = time.perf_counter()
        if (now - self._last_tap_t < DOUBLE_TAP_TIME
                and (pos - self._last_tap_pos).manhattanLength() < DOUBLE_TAP_DIST):
            self._single_tap_timer.stop()
            self._last_tap_t = 0.0
            self.toggle_zoom(pos)
        else:
            self._last_tap_t = now
            self._last_tap_pos = QPointF(pos)
            self._single_tap_timer.start()

    def _on_long_press(self):
        # finger rested in place: a ring shows, and lifting the finger opens the menu.
        # (Opened while the finger was still down, the menu was closed by the right
        # click Windows makes when a long press ends.)
        if not self._touching or not self._tap_valid:
            return
        self._tap_valid = False
        self.mode = "idle"
        self.swipe_dx = 0.0
        self._hold_pos = QPointF(self._tap_pos)
        self.update()

    def _end_hold(self, cancelled):
        """Finger lifted after a long press: open the menu (a moment later, after the
        right click Windows sends for it has gone by)."""
        pos, self._hold_pos = self._hold_pos, None
        self.update()
        self.hold_ended_t = time.perf_counter()
        if not cancelled:
            gpos = self.mapToGlobal(pos.toPoint())
            QTimer.singleShot(MENU_AFTER_HOLD_MS, lambda: self.menu_requested.emit(gpos))

    # ---- OCR: picking a part of the photo --------------------------------
    def start_select(self):
        """Next drag (finger or mouse) draws a box; area_selected then gives the part
        of the photo inside it. Esc, a right click or a mere tap cancels."""
        self._finish_anim()
        self._long_press_timer.stop()
        self._single_tap_timer.stop()
        self.select_mode = True
        self._sel = self._sel_id = None
        pos = self.mapFromGlobal(QCursor.pos())
        self._sel_hover_y = pos.y() if self.rect().contains(pos) else None
        self.setCursor(Qt.CursorShape.CrossCursor)
        self._update_buttons()
        self.update()

    def cancel_select(self):
        if not self.select_mode:
            return
        self.select_mode = False
        self._sel = self._sel_id = None
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self._update_buttons()
        self.update()

    def _select_move(self, pos):
        if self._sel is not None:
            self._sel = (self._sel[0], QPointF(pos))
            self.update()

    def _select_end(self, pos):
        if self._sel is None:
            return
        box = QRectF(self._sel[0], QPointF(pos)).normalized()
        self.cancel_select()
        part = self.image_part(box) if box.width() >= 10 and box.height() >= 10 else None
        if part is not None:
            self.area_selected.emit(part)
        else:
            self.select_cancelled.emit()

    def image_part(self, box):
        """The part of the shown photo inside `box` (view coordinates) as 0-1 of the
        unrotated picture, or None if the box misses it."""
        e = self.cur
        if e is None or not e.ok:
            return None
        iw, ih = e.full.width(), e.full.height()
        c = self._center()
        t = QTransform()                     # picture pixel -> view, as _draw_entry draws
        t.translate(c.x(), c.y())
        t.rotate(self.rot)
        t.scale(self.scale, self.scale)
        t.translate(-iw / 2, -ih / 2)
        inv, ok = t.inverted()
        if not ok:
            return None
        r = inv.mapRect(box).intersected(QRectF(0, 0, iw, ih))
        if r.width() < 1 or r.height() < 1:
            return None
        return QRectF(r.x() / iw, r.y() / ih, r.width() / iw, r.height() / ih)

    def _select_touch(self, e):
        t = e.type()
        pts = e.points()
        if t == QEvent.Type.TouchBegin:
            self._touching = True
            if self._sel is None and pts:          # (more fingers later are ignored)
                self._sel_id = pts[0].id()
                self._sel = (pts[0].position(), pts[0].position())
                self.update()
        p = next((q for q in pts if q.id() == self._sel_id), None)
        if t == QEvent.Type.TouchCancel:
            self.cancel_select()
            self.select_cancelled.emit()
        elif p is not None and t != QEvent.Type.TouchBegin:
            if p.state() == QEventPoint.State.Released:
                self._select_end(p.position())
            else:
                self._select_move(p.position())
        if t in (QEvent.Type.TouchEnd, QEvent.Type.TouchCancel):
            self._touching = False
            self.hold_ended_t = time.perf_counter()   # (Windows' long press right click)

    def _draw_select(self, p):
        p.save()
        p.setOpacity(1.0)
        box = QRectF(*self._sel).normalized() if self._sel is not None else QRectF()
        shade = QRegion(self.rect())
        if not box.isEmpty():
            shade -= QRegion(box.toRect())
        p.setClipRegion(shade)
        p.fillRect(self.rect(), QColor(0, 0, 0, 120))   # all but the box a little darker
        p.setClipping(False)
        if not box.isEmpty():
            p.setPen(QPen(QColor("white"), 2, Qt.PenStyle.DashLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(box)
        if self._sel is None:          # the hint goes once the box is being drawn
            hint, text, flags = self._hint_rect()
            if self._hint_low():     # pointer up there: hint at the bottom
                hint.moveBottom(self.height() - 16)
            p.setFont(self._hint_font())
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(20, 20, 20, 215))
            p.drawRoundedRect(hint, 8, 8)
            p.setPen(QColor("white"))
            p.drawText(hint, flags, text)
        p.restore()

    def _hint_font(self):
        f = QFont(self.font())
        f.setPointSize(12)
        return f

    def _hint_rect(self):
        """(box at the top, text, flags) of the hint shown while picking a part."""
        text = tr("ocr_select_hint")
        fm = QFontMetrics(self._hint_font())
        tw = min(fm.horizontalAdvance(text) + 2, self.width() - 64)
        flags = Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap
        th = fm.boundingRect(QRect(0, 0, tw, 1000), flags, text).height()
        return QRectF((self.width() - tw) / 2 - 16, 16, tw + 32, th + 20), text, flags

    def _hint_low(self):
        """Whether the hint goes to the bottom: the mouse is near the top one."""
        y = self._sel_hover_y
        return y is not None and y < self._hint_rect()[0].bottom() + 48

    def contextMenuEvent(self, e):
        if self.select_mode:
            e.accept()                 # (a right click cancels picking a part)
            return
        if e.reason() == e.Reason.Mouse and (
                self._touching or time.perf_counter() - self.hold_ended_t < HOLD_CLICK_GUARD):
            return                     # touch uses the long press instead
        self.menu_requested.emit(e.globalPos())
        e.accept()

    # ---- touch ----------------------------------------------------------
    def event(self, e):
        t = e.type()
        if t in (QEvent.Type.TouchBegin, QEvent.Type.TouchUpdate,
                 QEvent.Type.TouchEnd, QEvent.Type.TouchCancel):
            self._handle_touch(e)
            e.accept()
            return True
        if t == QEvent.Type.NativeGesture:
            if e.gestureType() == Qt.NativeGestureType.ZoomNativeGesture:
                self.zoom_by(1.0 + e.value(), e.position())
                return True
        return super().event(e)

    def _button_at(self, pos):
        for b in (self.btn_close, self.btn_prev, self.btn_next):
            if b.isVisible() and b.geometry().contains(pos.toPoint()):
                return b
        return None

    def _handle_touch(self, e):
        if self.select_mode:
            self._select_touch(e)
            return
        t = e.type()
        live = [p for p in e.points() if p.state() != QEventPoint.State.Released]
        if t == QEvent.Type.TouchCancel:
            live = []

        if t == QEvent.Type.TouchBegin:
            self._touching = True
            pos = e.points()[0].position()
            # Touching a nav button: Qt sends the touch here, so click it ourselves.
            if len(e.points()) == 1 and self._button_at(pos):
                self._btn_touch = self._button_at(pos)
                self._btn_pos = pos
                self.poke_close_button()
                return
            self.poke_close_button()  # (after the check: a hidden ✕ can't be touched)
            self._btn_touch = None
            self._gesture_start(pos)
            if len(e.points()) == 1:
                self._long_press_timer.start()

        if self._btn_touch is not None:
            if live:
                self._btn_pos = live[0].position()
            else:
                b, self._btn_touch = self._btn_touch, None
                self._touching = False
                if t != QEvent.Type.TouchCancel and b.geometry().contains(self._btn_pos.toPoint()):
                    b.click()
            return

        if len(live) >= 2:
            a, b = live[0].position(), live[1].position()
            if self.mode != "pinch":
                self._begin_pinch(a, b)
            else:
                self._update_pinch(a, b)
        elif len(live) == 1:
            p = live[0]
            if self.mode is None:
                self._begin_drag(p.position(), True, p.id())
            elif self.mode == "pinch" or p.id() != self._drag_id:
                self._begin_drag(p.position(), False, p.id())   # finger left after pinch
            else:
                self._update_drag(p.position())
        else:
            last = e.points()[0].position() if e.points() else self._last
            if t == QEvent.Type.TouchCancel:
                self._tap_valid = False
            if self._hold_pos is not None:
                self._end_hold(t == QEvent.Type.TouchCancel)
            self._end_gesture(last)
            self._touching = False

    # ---- mouse ----------------------------------------------------------
    def _from_touch(self, e):
        if self._touching:
            return True
        dev = e.pointingDevice()
        return dev is not None and dev.type() == QInputDevice.DeviceType.TouchScreen

    def mousePressEvent(self, e):
        if e.button() in SIDE_BUTTONS:
            e.ignore()                 # mouse back / forward: the window turns the photo
            return
        if self.select_mode:
            if self._from_touch(e):
                return
            if e.button() == Qt.MouseButton.LeftButton:
                self._sel = (e.position(), e.position())
                self.update()
            elif self._sel is None:     # right click: cancel (and no menu after it)
                self.hold_ended_t = time.perf_counter()
                self.cancel_select()
                self.select_cancelled.emit()
            return
        if e.button() != Qt.MouseButton.LeftButton or self._from_touch(e):
            return
        self.poke_close_button()
        self._mouse_down = True
        self.setCursor(Qt.CursorShape.ClosedHandCursor)
        self._gesture_start(e.position())
        self._begin_drag(e.position())

    mouseDoubleClickEvent = mousePressEvent   # second press of a double click

    def mouseMoveEvent(self, e):
        gp = e.globalPosition()
        if not self._from_touch(e) and gp != self._last_mouse_gpos:
            self._last_mouse_gpos = gp     # (Windows also sends moves for a still cursor)
            self.poke_close_button()
        if self.select_mode:
            if not self._from_touch(e):
                if self._sel is None:          # the hint moves away from the pointer
                    was = self._hint_low()
                    self._sel_hover_y = e.position().y()
                    if self._hint_low() != was:
                        self.update()
                self._select_move(e.position())
            return
        if self._mouse_down and not self._from_touch(e):
            self._update_drag(e.position())

    def mouseReleaseEvent(self, e):
        if self.select_mode:
            if e.button() == Qt.MouseButton.LeftButton and not self._from_touch(e):
                self._select_end(e.position())
            return
        if e.button() != Qt.MouseButton.LeftButton or not self._mouse_down:
            return
        self._mouse_down = False
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self._end_gesture(e.position())

    def wheelEvent(self, e):
        if self.mode is not None:
            return
        delta = e.angleDelta().y() or e.pixelDelta().y()
        ctrl = e.modifiers() & Qt.KeyboardModifier.ControlModifier
        zoom = not self.wheel_nav or ctrl
        if delta and self.width_fit and not ctrl and self.cur is not None and self.cur.ok:
            self.pan = self._clamp_pan(self.pan + QPointF(0, delta), self.scale)   # scroll
            self.update()
        elif delta and zoom:
            self.zoom_by(1.0015 ** delta, e.position())
        elif delta:
            if (delta > 0) != (self._wheel_acc > 0):
                self._wheel_acc = 0            # direction changed
            self._wheel_acc += delta
            if abs(self._wheel_acc) >= 120:    # one notch (touchpads send smaller steps)
                self.step_nav(-1 if self._wheel_acc > 0 else +1)
                self._wheel_acc = 0
        e.accept()

    # ---- painting -------------------------------------------------------
    def _draw_text(self, p, rect, text):
        p.setPen(QColor("#9a9a9a"))
        f = p.font()
        f.setPointSize(12)
        p.setFont(f)
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)

    def _draw_entry(self, p, e, rot, cx, cy, s, smooth_full):
        w, h = self.width(), self.height()
        if e is None:
            self._draw_text(p, QRectF(cx - w / 2, 0, w, h), tr("loading"))
            return
        if not e.ok:
            self._draw_text(p, QRectF(cx - w / 2, 0, w, h), tr("cannot_open"))
            return
        iw, ih = e.full.width(), e.full.height()
        use_full = (e.preview.width() < iw
                    and s * self.devicePixelRatioF() * iw > e.preview.width() * 1.05)
        p.save()
        p.translate(cx, cy)
        if rot:
            p.rotate(rot)
        target = QRectF(-iw * s / 2, -ih * s / 2, iw * s, ih * s)
        if self.checker and e.full.hasAlphaChannel():
            p.fillRect(target, self._checker())
        if use_full:
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, smooth_full)
            p.drawImage(target, e.full)
        else:
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            pix = e.pixmap()
            p.drawPixmap(target, pix, QRectF(pix.rect()))
        p.restore()

    def fade_from_current(self, ms=700):
        """Keep a snapshot of what is shown now and fade it out over the next photo."""
        if not self.isVisible():
            return
        dpr = self.devicePixelRatioF()
        pix = QPixmap(self.size() * dpr)
        pix.setDevicePixelRatio(dpr)
        self._no_overlay = True       # the info box stays put, only the photo fades
        try:
            self.render(pix, QPoint(), QRegion(), QWidget.RenderFlag.DrawWindowBackground)   # no buttons
        finally:
            self._no_overlay = False
        self._fade_pix = pix
        if self._fade_anim is not None:
            self._fade_anim.stop()
        a = QVariantAnimation(self)
        a.setStartValue(1.0)
        a.setEndValue(0.0)
        a.setDuration(ms)
        a.setEasingCurve(QEasingCurve.Type.InOutQuad)

        def step(v):
            self._fade_alpha = v
            self.update()

        def done():
            self._fade_pix = None
            self._fade_anim = None
            self.update()
        a.valueChanged.connect(step)
        a.finished.connect(done)
        self._fade_alpha = 1.0
        self._fade_anim = a
        a.start()

    def set_enlarge_small(self, on):
        if on != self.enlarge_small:
            self.enlarge_small = on
            self.fit(False)

    def set_background(self, name):
        self.bg = QColor(BACKGROUNDS.get(name, BACKGROUNDS["dark"]))
        self.checker = name == "checker"
        self.update()

    def _checker(self):
        if self._checker_brush is None:
            pm = QPixmap(16, 16)
            pm.fill(QColor("#ffffff"))
            q = QPainter(pm)
            q.fillRect(0, 0, 8, 8, QColor("#cccccc"))
            q.fillRect(8, 8, 8, 8, QColor("#cccccc"))
            q.end()
            self._checker_brush = QBrush(pm)
        return self._checker_brush

    def paintEvent(self, ev):
        p = QPainter(self)
        p.fillRect(self.rect(), self.bg)
        w, h = self.width(), self.height()
        busy = self.mode is not None or self._anim is not None

        if self.cur is None and not (self.has_prev or self.has_next) and not self.name:
            self._draw_text(p, QRectF(0, 0, w, h), self.message)
            return

        c = self._center()
        self._draw_entry(p, self.cur, self.rot, c.x() + self.swipe_dx, c.y(),
                         self.scale, not busy)

        shift = w + GAP
        if self.swipe_dx > 0 and self.has_prev:
            s = self._fit_for(self.prev_e, self.rot_prev)
            self._draw_entry(p, self.prev_e, self.rot_prev, w / 2 - shift + self.swipe_dx,
                             h / 2, s, True)
        if self.swipe_dx < 0 and self.has_next:
            s = self._fit_for(self.next_e, self.rot_next)
            self._draw_entry(p, self.next_e, self.rot_next, w / 2 + shift + self.swipe_dx,
                             h / 2, s, True)
        if self._fade_pix is not None:
            p.setOpacity(self._fade_alpha)
            p.drawPixmap(0, 0, self._fade_pix)
        if self.overlay and not self._no_overlay:
            self._draw_overlay(p)
        if self.select_mode:
            self._draw_select(p)
        if self._hold_pos is not None:              # held long enough: lift for the menu
            p.setOpacity(1.0)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(QPen(QColor(255, 255, 255, 220), 3))
            p.setBrush(QColor(255, 255, 255, 60))
            p.drawEllipse(self._hold_pos, 34, 34)


# --------------------------------------------------------------------------
# Main window
# --------------------------------------------------------------------------
SMALL_GLYPHS = {"⟲", "⟳", "⤢", "↔", "⛶"}   # toolbar symbols that come out small at the same size


ICON_FONTS = ("Segoe Fluent Icons", "Segoe MDL2 Assets")   # Windows 11, Windows 10


def icon_glyph(code, fallback):
    """(text, font) for a toolbar button: the outline icon `code` from the Windows icon
    font, or `fallback` (an emoji / symbol in the normal font) where there is none."""
    families = QFontDatabase.families()
    for font in ICON_FONTS:
        if font in families and QFontMetrics(QFont(font)).inFontUcs4(code):
            return chr(code), font
    return fallback, None
TOOL_BUTTON_W = 36           # px: all 12 toolbar buttons fit in the smallest window...
MIN_WINDOW = QSize(500, 400)  # ...the photo number and zoom show only when there is room


class AppStyle(QProxyStyle):
    """Fusion, with the toolbar's « / » button (buttons that don't fit a narrow window are
    behind it) wide enough to touch and drawn light on the dark toolbar (Fusion's was
    12 px wide, left no room for its arrow and drew it dark). Set on the application,
    which owns it (a style owned by a widget crashed when Python quit)."""
    EXT_WIDTH = 40

    def __init__(self):
        super().__init__("Fusion")
        self._icons = {}

    def pixelMetric(self, metric, opt=None, widget=None):
        if metric == QStyle.PixelMetric.PM_ToolBarExtensionExtent:
            return self.EXT_WIDTH
        return super().pixelMetric(metric, opt, widget)

    def standardIcon(self, sp, opt=None, widget=None):
        if sp == QStyle.StandardPixmap.SP_ToolBarHorizontalExtensionButton:
            # « when the toolbar is laid out right to left (hidden buttons on the left)
            rtl = widget is not None and widget.layoutDirection() == Qt.LayoutDirection.RightToLeft
            if rtl not in self._icons:
                pm = QPixmap(48, 48)
                pm.fill(Qt.GlobalColor.transparent)
                p = QPainter(pm)
                p.setRenderHint(QPainter.RenderHint.Antialiasing)
                p.setPen(QPen(QColor("#dddddd"), 5, Qt.PenStyle.SolidLine,
                              Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
                for x in (12, 26):         # two chevrons: » (mirrored: «)
                    pts = [QPointF(x, 12), QPointF(x + 10, 24), QPointF(x, 36)]
                    p.drawPolyline([QPointF(48 - q.x(), q.y()) for q in pts] if rtl else pts)
                p.end()
                self._icons[rtl] = QIcon(pm)
            return self._icons[rtl]
        return super().standardIcon(sp, opt, widget)


class MainWindow(QMainWindow):
    def __init__(self, path=None):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.setAcceptDrops(True)
        self.settings = QSettings(ORG_NAME, ORG_NAME)

        self.exts = supported_exts()
        self.files = []
        self.pos = {}                 # path -> index
        self.index = -1
        self.folder = ""
        self.cache = OrderedDict()    # path -> Entry
        self.pending = {}             # path -> ImageTask
        self.rotations = {}           # path -> degrees (view only, not saved)
        self._stale = set()           # paths whose running decode is of the file before a save
        self._was_maximized = False
        self.slide_timer = QTimer(self, singleShot=True)
        self.slide_timer.timeout.connect(self._slide_next)
        self._i18n = []               # (setter, key, kwargs) for a live language change
        self._bars_guard_until = 0.0  # clicks on the toolbar / thumbnails ignored until then
        self.sort_by = self.settings.value("sort", "name")
        if self.sort_by not in SORT_KEYS:
            self.sort_by = "name"
        self.sort_desc = self.settings.value("sort_desc", False, type=bool)
        self.subfolders = self.settings.value("subfolders", False, type=bool)
        self._scanning = False        # listing subfolders (its progress window is open)
        self._slide_queue = []        # random order: paths still to show
        self._slide_started_random = False
        self._slide_on = False
        self._slide_fs = False        # the slideshow switched to full screen
        self.info_dlg = None
        self._server = None           # receives files opened while this window is open
        self._overlay_cache = {}      # path -> shooting info line
        self.spread = None            # two pages side by side: None, "cover" or "pairs"
        self.pdf = None               # the PDF whose pages are the list (None: photos)
        self._spread_cache = {}       # (paths, rotations, full) -> (page entries, joined Entry)
        self._thumb_tasks = {}        # path -> queued / running ThumbTask
        self._thumb_done = set()      # paths whose thumbnail is shown now
        self._thumb_timer = QTimer(self, singleShot=True, interval=60)
        self._thumb_timer.timeout.connect(self._load_visible_thumbs)

        screen = QGuiApplication.primaryScreen()
        sz = screen.size() * screen.devicePixelRatio()
        self.preview_px = int(min(4096, max(1600, sz.width(), sz.height())))

        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(max(2, min(4, os.cpu_count() or 2)))
        self.thumb_pool = QThreadPool(self)
        self.thumb_pool.setMaxThreadCount(2)
        self.signals = LoaderSignals()
        self.signals.image_loaded.connect(self._on_image_loaded)
        self.signals.thumb_loaded.connect(self._on_thumb_loaded)
        self.ocr_pool = QThreadPool(self)          # text recognition, one at a time
        self.ocr_pool.setMaxThreadCount(1)
        self.ocr_signals = OcrSignals()
        self.ocr_signals.done.connect(self._on_ocr_done)
        self.ocr_signals.progress.connect(self._on_ocr_progress)
        self.ocr_signals.fetched.connect(self._on_ocr_fetched)
        self._ocr_task = None
        self._ocr_job = 0
        self._ocr_ok_text = ""         # status line shown when the running job is done
        self._ocr_engine_error = ""    # why Tesseract can't be used for the running job
        self.ocr_dlg = None
        self.ocr_lang = self.settings.value("ocr_lang", "auto")
        if self.ocr_lang not in OCR_LANGS:
            self.ocr_lang = "auto"

        self.view = ImageView()
        self.view.request_nav.connect(lambda d: self.go(self._step(self.index, d)))
        self.view.tapped.connect(self._on_tap)
        self.view.exit_requested.connect(self._escape)   # full screen ✕: like Esc
        self.view.btn_close.setToolTip(tr("exit_fs_tip"))
        self._tr_reg(self.view.btn_close.setToolTip, "exit_fs_tip")
        self.view.menu_requested.connect(self.show_menu)
        self.view.zoom_changed.connect(self._on_zoom)
        self.view.area_selected.connect(self._ocr_area)
        self.view.select_cancelled.connect(lambda: self.show_toast(tr("ocr_cancelled")))

        self.thumbs = QListWidget()
        self.thumbs.viewport().installEventFilter(self)   # (clicks just after it comes back)
        self.thumbs.setViewMode(QListView.ViewMode.IconMode)
        self.thumbs.setFlow(QListView.Flow.LeftToRight)
        self.thumbs.setWrapping(False)
        self.thumbs.setMovement(QListView.Movement.Static)
        self.thumbs.setIconSize(THUMB_SIZE)
        self.thumbs.setGridSize(THUMB_SIZE + QSize(10, 10))
        self.thumbs.setUniformItemSizes(True)
        self.thumbs.setFixedHeight(THUMB_SIZE.height() + 30)
        self.thumbs.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.thumbs.setHorizontalScrollMode(QListView.ScrollMode.ScrollPerPixel)
        self.thumbs.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.thumbs.itemClicked.connect(lambda it: self.go(self.thumbs.row(it)))
        self.thumbs.horizontalScrollBar().valueChanged.connect(lambda _: self._thumb_timer.start())
        QScroller.grabGesture(self.thumbs.viewport(), QScroller.ScrollerGestureType.TouchGesture)
        ph = QPixmap(THUMB_SIZE)
        ph.fill(QColor("#2e2e2e"))
        self._thumb_placeholder = QIcon(ph)

        central = QWidget()
        lay = QVBoxLayout(central)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self.view, 1)
        lay.addWidget(self.thumbs)
        self.setCentralWidget(central)

        self._build_toolbar()
        self._build_shortcuts()
        self._build_menu()

        geo = self.settings.value("geometry")
        if geo is not None:
            self.restoreGeometry(geo)
        else:
            self.resize(1200, 800)
        self.setMinimumSize(MIN_WINDOW)

        if path:
            QTimer.singleShot(0, lambda: self.open_path(path))
        self.view.setFocus()

    def showEvent(self, e):
        super().showEvent(e)
        set_title_bar_color(self, TITLE_BAR_COLOR, TITLE_TEXT_COLOR)

    # ---- UI construction ------------------------------------------------
    def _tr_reg(self, setter, key, **kw):
        if key:
            self._i18n.append((setter, key, kw))

    def _action(self, text, slot, shortcuts=(), checkable=False, tip=None, i18n=True):
        a = QAction(text, self)
        if i18n:
            self._tr_reg(a.setText, text_key(text))
        if tip:
            self._tr_reg(a.setToolTip, text_key(tip))
        a.triggered.connect(slot)
        if shortcuts:
            a.setShortcuts([QKeySequence(s) for s in shortcuts])
        a.setCheckable(checkable)
        if tip:
            a.setToolTip(tip)
        self.addAction(a)             # shortcuts work even when the toolbar is hidden
        return a

    def _build_toolbar(self):
        tb = QToolBar(tr("toolbar"))
        self._tr_reg(tb.setWindowTitle, "toolbar")
        tb.setMovable(False)
        tb.setFloatable(False)
        tb.setContextMenuPolicy(Qt.ContextMenuPolicy.PreventContextMenu)
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, tb)
        self.toolbar = tb
        # Laid out right to left with the buttons added in reverse, so they show in the
        # order written below but a narrow window hides them from the LEFT end: full
        # screen always stays, the « button for the hidden ones is on the left.
        tb.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        front = [None]                            # each new item goes before the others

        def add(a):
            tb.insertAction(front[0], a)
            front[0] = a

        def add_widget(wdg):
            front[0] = tb.insertWidget(front[0], wdg)
            return front[0]

        def button(icon, slot, keys, tip, checkable=False):
            # only the symbol on the button; what it does is in the tooltip
            font = None
            if isinstance(icon, tuple):           # (code, fallback): Windows icon font
                icon, font = icon_glyph(*icon)
            a = self._action(icon, slot, keys, checkable=checkable, tip=tr(tip), i18n=False)
            add(a)
            wdg = tb.widgetForAction(a)
            # (style only the button: a bare "font-size" also made its tooltip big)
            if font:                              # a Windows icon font
                wdg.setStyleSheet(f'QToolButton {{ font-family:"{font}"; font-size:22px; }}')
            elif icon in SMALL_GLYPHS:            # drawn small in their font: as big as the emoji
                wdg.setStyleSheet("QToolButton { font-size:28px; }")
            wdg.ensurePolished()                  # (the style sheet sets a minimum width)
            wdg.setFixedWidth(TOOL_BUTTON_W)
            return a

        # Windows icon font codes: E838 open folder, E749 printer, E74D trash can,
        # E8A9 four squares, E736 open book
        button((0xE838, "📂"), self.open_dialog, ["Ctrl+O"], "open_tip")
        button((0xE749, "🖨"), self.print_photo, ["Ctrl+P"], "print_tip")
        self.act_delete = button((0xE74D, "🗑"), self.delete_photo, ["Delete"], "delete_tip")
        self.act_rotate_left = button("⟲", self.rotate_left, ["L", "Shift+R"], "rotate_left_tip")
        self.act_rotate = button("⟳", self.rotate, ["R"], "rotate_tip")
        button("⤢", lambda: self.view.fit(True), ["0"], "fit_tip")
        self.act_fit_width = button("↔", self._fit_width, ["W"], "fit_width_tip", checkable=True)
        self.view.width_fit_changed.connect(self.act_fit_width.setChecked)
        self.act_thumbs = button((0xE8A9, "▦"), self._toggle_thumbs, ["T"], "thumbs_tip",
                                 checkable=True)
        self.act_thumbs.setChecked(self.settings.value("thumbs", True, type=bool))
        self.thumbs.setVisible(self.act_thumbs.isChecked())
        self.act_spread = button((0xE736, "📖"), self._toggle_spread, ["D"], "spread_tip",
                                 checkable=True)
        # E8AC: an "A" in a box. A tap opens a menu: whole photo or a part of it
        self.act_ocr = button((0xE8AC, "🔤"), self.ocr_photo, ["O"], "ocr_tip")
        ocr_menu = QMenu(self)
        for key, slot in (("m_ocr", self.ocr_photo), ("m_ocr_area", self.ocr_area)):
            a = ocr_menu.addAction(tr(key), slot)
            self._tr_reg(a.setText, key)
        self.act_ocr.setMenu(ocr_menu)
        ocr_btn = tb.widgetForAction(self.act_ocr)
        ocr_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        ocr_btn.setStyleSheet(ocr_btn.styleSheet()        # no ▾: the icon stays centred
                              + " QToolButton::menu-indicator { image: none; width: 0px; }")
        button("ⓘ", self.show_about, ["F1"], "about_tip")

        spacer = QWidget()                        # the file name is in the window title
        spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        add_widget(spacer)

        self.index_label = QLabel("")
        self.index_label.setStyleSheet("color:#9a9a9a;")
        self.index_label.setContentsMargins(6, 0, 6, 0)
        self._label_acts = [add_widget(self.index_label)]
        self.zoom_label = QLabel("")
        self.zoom_label.setStyleSheet("color:#9a9a9a;")
        self.zoom_label.setMinimumWidth(56)
        self.zoom_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._label_acts.append(add_widget(self.zoom_label))

        self.act_fullscreen = button("⛶", self.toggle_fullscreen, ["F11", "F"], "fullscreen_tip")
        for a in tb.actions():
            wdg = tb.widgetForAction(a)
            if wdg is not None:
                wdg.setLayoutDirection(Qt.LayoutDirection.LeftToRight)   # (only the bar is RTL)
                wdg.installEventFilter(self)     # (clicks just after the bars come back)

    def _build_shortcuts(self):
        self._action("Previous", lambda: self.view.step_nav(-1), ["Left", "PgUp", "Backspace"], i18n=False)
        self._action("Next", lambda: self.view.step_nav(+1), ["Right", "PgDown", "Space"], i18n=False)
        self._action("First", lambda: self.go(0), ["Home"], i18n=False)
        self._action("Last", lambda: self.go(len(self.files) - 1), ["End"], i18n=False)
        self._action("Zoom in", lambda: self.view.zoom_by(1.25), ["+", "=", "Ctrl+="], i18n=False)
        self._action("Zoom out", lambda: self.view.zoom_by(0.8), ["-", "Ctrl+-"], i18n=False)
        self._action("Leave full screen", self._escape, ["Esc"], i18n=False)
        self._action("Slideshow", self.toggle_slideshow, ["F5"], i18n=False)
        self._action("File info", self.show_info, ["I"], i18n=False)
        self._action("Copy", self.copy_photo, ["Ctrl+C"], i18n=False)
        self._action("Rename", self.rename_photo, ["F2"], i18n=False)
        self._action("Show in Explorer", self.show_in_explorer, ["Ctrl+E"], i18n=False)
        self._action("Recognize text in an area", self.ocr_area, ["Shift+O"], i18n=False)

    def eventFilter(self, obj, e):
        # Menu opened by a long press: the right click Windows makes when the finger
        # is lifted must not close it (or pick an item)
        if (obj is getattr(self, "menu", None)
                and e.type() in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease,
                                 QEvent.Type.MouseButtonDblClick)
                and e.button() == Qt.MouseButton.RightButton
                and time.perf_counter() - self.view.hold_ended_t < HOLD_CLICK_GUARD):
            return True
        if (obj is self.thumbs.viewport()
                and e.type() in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick)
                and e.button() in SIDE_BUTTONS):
            self.view.step_nav(SIDE_BUTTONS[e.button()])   # (the strip would select instead)
            return True
        # Toolbar / thumbnails just shown again (full screen ✕ or tap): the rest of the
        # touch that did it lands on them, e.g. the ✕ tap on ⛶, which is in its place
        if (e.type() in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease,
                         QEvent.Type.MouseButtonDblClick)
                and time.perf_counter() < self._bars_guard_until
                and (obj is self.thumbs.viewport() or obj.parent() is self.toolbar)):
            return True
        return super().eventFilter(obj, e)

    def _menu_action(self, text, slot, shortcut=None):
        a = QAction(text, self.menu)
        self._tr_reg(a.setText, text_key(text))
        a.triggered.connect(slot)
        if shortcut:
            a.setShortcut(QKeySequence(shortcut))   # shown only; the window action handles the key
            a.setShortcutContext(Qt.ShortcutContext.WidgetShortcut)
        self.menu.addAction(a)
        return a

    def _build_menu(self):
        self.menu = QMenu(self)
        self.menu.installEventFilter(self)       # (Windows' long press right click)
        self.m_exit_fs = self._menu_action(tr("m_exit_fs"), self.toggle_fullscreen, "Esc")
        self.m_exit_fs_sep = self.menu.addSeparator()   # both shown in full screen only
        self.m_open = self._menu_action(tr("m_open"), self.open_dialog, "Ctrl+O")
        self.menu.addSeparator()
        self._build_slide_menu()
        self.m_info = self._menu_action(tr("m_info"), self.show_info, "I")
        self.m_copy = self._menu_action(tr("m_copy"), self.copy_photo, "Ctrl+C")
        self.m_ocr = self._menu_action(tr("m_ocr"), self.ocr_photo, "O")
        self.m_ocr_area = self._menu_action(tr("m_ocr_area"), self.ocr_area, "Shift+O")
        self.m_rotate = self._menu_action(tr("m_rotate"), self.rotate, "R")
        self.m_rotate_left = self._menu_action(tr("m_rotate_left"), self.rotate_left, "L")
        self.m_save_rot = self._menu_action(tr("m_save_rot"), self.save_rotation)
        self.m_wallpaper = self._menu_action(tr("m_wallpaper"), self.set_as_wallpaper)
        self.m_explorer = self._menu_action(tr("m_explorer"), self.show_in_explorer, "Ctrl+E")
        self.menu.addSeparator()
        self.m_print = self._menu_action(tr("m_print"), self.print_photo, "Ctrl+P")
        self.m_rename = self._menu_action(tr("m_rename"), self.rename_photo, "F2")
        self.m_delete = self._menu_action(tr("m_delete"), self.delete_photo, "Delete")
        self.menu.addSeparator()
        om = self.opt_menu = self.menu.addMenu(tr("m_settings"))     # options, saved
        self._tr_reg(om.setTitle, "m_settings")
        self.m_confirm = QAction(tr("m_confirm_delete"), om, checkable=True)
        self._tr_reg(self.m_confirm.setText, "m_confirm_delete")
        self.m_confirm.setChecked(self.settings.value("confirm_delete", True, type=bool))
        self.m_confirm.toggled.connect(lambda on: self.settings.setValue("confirm_delete", on))
        om.addAction(self.m_confirm)
        self.m_wrap = QAction(tr("m_wrap"), om, checkable=True)
        self._tr_reg(self.m_wrap.setText, "m_wrap")
        self.m_wrap.setChecked(self.settings.value("wrap", False, type=bool))
        self.m_wrap.toggled.connect(self._set_wrap)
        om.addAction(self.m_wrap)
        self.m_rot_auto = self._check_option("m_rot_auto", "rot_autosave", False)
        self.m_subfolders = self._check_option("m_subfolders", "subfolders", False,
                                               self._set_subfolders)
        self.m_overlay = self._check_option("m_overlay", "overlay", False,
                                            lambda on: self._update_overlay())
        self.m_single = self._check_option("m_single", "single_window", False,
                                           lambda on: on and self.start_instance_server())
        om.addSeparator()
        self._build_sort_menu()
        self.spread_menu = self._radio_menu(
            "m_spread", "spread", "off",
            [("off", "m_spread_off"), ("cover", "m_spread_cover"), ("pairs", "m_spread_pairs")],
            self._set_spread)
        self.tap_menu = self._radio_menu(
            "m_tap_nav", "tap_mode", "sides",
            [("off", "m_tap_off"), ("sides", "m_tap_sides"), ("image", "m_tap_image")],
            lambda v: setattr(self.view, "tap_nav", v))
        self._build_wheel_menu()
        self._build_ocr_lang_menu()
        self.small_menu = self._radio_menu(
            "m_small", "small_photos", "actual", [("actual", "m_small_actual"), ("fit", "m_small_fit")],
            lambda v: self.view.set_enlarge_small(v == "fit"))
        self.bg_menu = self._radio_menu(
            "m_bg", "background", "dark",
            [(k, "m_bg_" + k) for k in BACKGROUNDS], self.view.set_background)
        om.addSeparator()
        self._build_lang_menu()
        self.menu.addSeparator()
        self.m_about = self._menu_action(tr("m_about"), self.show_about, "F1")

    def _build_slide_menu(self):
        sm = self.menu.addMenu(tr("m_slideshow"))
        self._tr_reg(sm.setTitle, "m_slideshow")
        self.m_slide = QAction(tr("m_slide_start"), sm)
        self.m_slide.setShortcut(QKeySequence("F5"))
        self.m_slide.setShortcutContext(Qt.ShortcutContext.WidgetShortcut)
        self.m_slide.triggered.connect(self.toggle_slideshow)
        sm.addAction(self.m_slide)
        sm.addSeparator()

        cur = self.settings.value("slide_seconds", 10, type=int)
        if cur not in SLIDE_SECONDS:
            cur = 10
        self.slide_seconds = cur
        grp = QActionGroup(sm)
        for n in SLIDE_SECONDS:
            a = QAction(tr("m_seconds", n=n), grp, checkable=True)
            self._tr_reg(a.setText, "m_seconds", n=n)
            a.setChecked(n == cur)
            a.triggered.connect(lambda _=False, n=n: self._set_slide_seconds(n))
            sm.addAction(a)
        sm.addSeparator()

        self.slide_random = self.settings.value("slide_random", False, type=bool)
        grp = QActionGroup(sm)
        for rnd, key in ((False, "m_in_order"), (True, "m_random")):
            a = QAction(tr(key), grp, checkable=True)
            self._tr_reg(a.setText, key)
            a.setChecked(rnd == self.slide_random)
            a.triggered.connect(lambda _=False, rnd=rnd: self._set_slide_random(rnd))
            sm.addAction(a)
        sm.addSeparator()

        self.m_repeat = QAction(tr("m_repeat"), sm, checkable=True)
        self._tr_reg(self.m_repeat.setText, "m_repeat")
        self.m_repeat.setChecked(self.settings.value("slide_repeat", False, type=bool))
        self.m_repeat.toggled.connect(lambda on: self.settings.setValue("slide_repeat", on))
        sm.addAction(self.m_repeat)
        sm.addSeparator()
        self.slide_transition = "slide"
        self._radio_group(sm, "slide_transition", "slide",
                          [("slide", "m_tr_slide"), ("fade", "m_tr_fade"), ("none", "m_tr_none")],
                          lambda v: setattr(self, "slide_transition", v))
        self.slide_menu = sm

    def _check_option(self, key, setting, default, apply=None):
        """Checkable item in Settings, saved in QSettings."""
        a = QAction(tr(key), self.opt_menu, checkable=True)
        self._tr_reg(a.setText, key)
        a.setChecked(self.settings.value(setting, default, type=bool))

        def toggled(on):
            self.settings.setValue(setting, on)
            if apply is not None:
                apply(on)
        a.toggled.connect(toggled)
        self.opt_menu.addAction(a)
        return a

    def _radio_menu(self, title_key, setting, default, choices, apply):
        """Submenu of radio items [(value, text_key)], saved in QSettings."""
        sm = self.opt_menu.addMenu(tr(title_key))
        self._tr_reg(sm.setTitle, title_key)
        self._radio_group(sm, setting, default, choices, apply)
        return sm

    def _radio_group(self, sm, setting, default, choices, apply, initial=True):
        cur = self.settings.value(setting, default)
        if isinstance(default, bool):
            cur = str(cur).lower() in ("true", "1")
        if cur not in [v for v, _ in choices]:
            cur = default
        grp = QActionGroup(sm)
        for value, key in choices:
            a = QAction(tr(key), grp, checkable=True)
            self._tr_reg(a.setText, key)
            a.setChecked(value == cur)

            def chosen(_=False, value=value):
                self.settings.setValue(setting, value)
                apply(value)
            a.triggered.connect(chosen)
            sm.addAction(a)
        if initial:
            apply(cur)

    def _build_wheel_menu(self):
        def apply(v):
            self.view.wheel_nav = v == "nav"
        self.wheel_menu = self._radio_menu("m_wheel", "wheel", "zoom",
                                           [("zoom", "m_wheel_zoom"), ("nav", "m_wheel_nav")], apply)

    def _build_ocr_lang_menu(self):
        """Settings > Text recognition language: automatic (the program's language) or
        one of the program's languages; English is always read as well."""
        sm = self.opt_menu.addMenu(tr("m_ocr_lang"))
        self._tr_reg(sm.setTitle, "m_ocr_lang")
        grp = QActionGroup(sm)
        choices = [("auto", None)] + [(code, label) for code, label in LANGUAGES]
        for code, label in choices:
            if label is None:
                a = QAction(tr("m_ocr_auto"), grp, checkable=True)
                self._tr_reg(a.setText, "m_ocr_auto")
            else:
                a = QAction(label if code == "en" else f"{label} + English", grp, checkable=True)
            a.setChecked(code == self.ocr_lang)

            def chosen(_=False, code=code):
                self.ocr_lang = code
                self.settings.setValue("ocr_lang", code)
            a.triggered.connect(chosen)
            sm.addAction(a)
        self.ocr_lang_menu = sm

    def _build_sort_menu(self):
        sm = self.opt_menu.addMenu(tr("m_sort"))
        self._tr_reg(sm.setTitle, "m_sort")
        self._radio_group(sm, "sort", "name", [(k, "m_sort_" + k) for k in SORT_KEYS],
                          lambda v: self.set_sort(by=v), initial=False)
        sm.addSeparator()
        self._radio_group(sm, "sort_desc", False, [(False, "m_sort_asc"), (True, "m_sort_desc")],
                          lambda v: self.set_sort(desc=v), initial=False)
        self.sort_menu = sm

    def set_sort(self, by=None, desc=None):
        """Re-sort the open folder, staying on the same photo."""
        if by is not None:
            self.sort_by = by
        if desc is not None:
            self.sort_desc = bool(desc)
        if not self.files or self.pdf:          # a PDF's pages stay in page order
            return
        current = self.files[self.index]
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            self.files = sort_files(self.files, self.sort_by, self.sort_desc)
        finally:
            QApplication.restoreOverrideCursor()
        self.pos = {f: i for i, f in enumerate(self.files)}
        self._slide_queue = []
        i = self.pos[current]
        self._fill_thumbs(i)
        self.index = -1
        self.go(i)

    def _build_lang_menu(self):
        lm = self.opt_menu.addMenu(tr("m_language"))
        self._tr_reg(lm.setTitle, "m_language")
        grp = QActionGroup(lm)
        self.m_langs = {}
        for code, label in LANGUAGES:
            a = QAction(label, grp, checkable=True)     # each language in its own words
            a.setChecked(code == ui_lang())
            a.triggered.connect(lambda _=False, code=code: self.set_language(code))
            lm.addAction(a)
            self.m_langs[code] = a
        self.lang_menu = lm

    def set_language(self, code):
        """Switch the UI language now and remember it."""
        if code == ui_lang():
            return
        old = ui_lang()
        set_ui_lang(code)
        self.m_langs[code].setChecked(True)
        for setter, key, kw in self._i18n:
            setter(tr(key, **kw))
        for key in ("drop_hint", "no_photos"):        # message shown in the empty view
            if self.view.message == text_in(key, old):
                self.view.set_message(tr(key))
        self._overlay_cache.clear()
        self._update_overlay()
        if self.info_dlg is not None:                 # rebuilt in the new language
            was_open = self.info_dlg.isVisible()
            self.info_dlg.close()
            self.info_dlg.deleteLater()
            self.info_dlg = None
            if was_open and self.files:
                self.show_info()
        self.view.update()

    def show_menu(self, gpos):
        has = 0 <= self.index < len(self.files)
        self.m_exit_fs.setVisible(self.isFullScreen())
        self.m_exit_fs_sep.setVisible(self.isFullScreen())
        self.m_slide.setText(tr("m_slide_stop") if self.slideshow_running() else tr("m_slide_start"))
        self.m_slide.setEnabled(len(self.files) > 1 or self.slideshow_running())
        self.m_print.setEnabled(has)
        self.m_info.setEnabled(has)
        self.m_explorer.setEnabled(has)
        self.m_copy.setEnabled(self._print_image() is not None)
        self.m_ocr.setEnabled(has)
        self.m_ocr_area.setEnabled(self._print_image() is not None)
        self.m_wallpaper.setEnabled(self._print_image() is not None)
        single = has and not self.spread                 # two pages shown: no file changes
        self.m_delete.setEnabled(single and not self.pdf)
        self.m_rename.setEnabled(single and not self.pdf)
        self.m_rotate.setEnabled(single)
        self.m_rotate_left.setEnabled(single)
        self.m_save_rot.setEnabled(single and not self.pdf and self._rot(self.index) != 0)
        self.menu.popup(gpos)

    # ---- opening --------------------------------------------------------
    def open_dialog(self):
        start = self.folder or self.settings.value("last_folder", "")
        pattern = " ".join("*" + e for e in sorted(self.exts | {".pdf"}))
        path, _ = QFileDialog.getOpenFileName(
            self, tr("open_title"), start,
            f"{tr('filter_images')} ({pattern});;{tr('filter_pdf')} (*.pdf);;{tr('filter_all')} (*.*)")
        if path:
            self.open_path(path)

    def open_path(self, path, folder=None):
        """Open a photo (its folder becomes the list) or a folder. `folder`: list this
        folder instead of the photo's own (a photo in a subfolder of it)."""
        path = os.path.abspath(path)
        if os.path.isfile(path) and path.lower().endswith(".pdf"):
            self._open_pdf(path)
            return
        if os.path.isdir(path):
            folder, target = path, None
        elif os.path.isfile(path):
            folder, target = folder or os.path.dirname(path), path
        else:
            QMessageBox.warning(self, APP_NAME, tr("not_found", path=path))
            return
        if self._scanning:
            return
        error, dlg, progress = None, None, None
        if self.subfolders:           # can take long (a whole drive): show progress, allow cancel
            dlg = QProgressDialog(tr("scanning", n=0), tr("cancel"), 0, 0, self)
            dlg.setWindowTitle(APP_NAME)
            dlg.setWindowModality(Qt.WindowModality.WindowModal)
            dlg.setMinimumDuration(2 ** 30)       # shown by us below, not by its own timer
            dlg.setAutoClose(False)
            dlg.setAutoReset(False)
            dlg.hide()
            t0, last = time.time(), [0.0]

            def progress(n):
                now = time.time()
                if now - last[0] >= 0.1:
                    last[0] = now
                    if not dlg.isVisible() and now - t0 >= 0.4:
                        dlg.show()
                        if wait_cursor:
                            wait_cursor.pop()
                            QApplication.restoreOverrideCursor()   # normal cursor over Cancel
                    dlg.setLabelText(tr("scanning", n=f"{n:,}"))
                    QApplication.processEvents()
                return not dlg.wasCanceled()
        self._scanning = True
        wait_cursor = [True]
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            found, cut = list_photos(folder, self.exts, self.subfolders, progress=progress)
            files = sort_files(found, self.sort_by, self.sort_desc)
        except OSError as err:
            error = err
        finally:
            if wait_cursor:
                QApplication.restoreOverrideCursor()
            self._scanning = False
            stopped = dlg is not None and dlg.wasCanceled()
            if dlg is not None:
                dlg.close()
                dlg.deleteLater()
        if error is not None:
            QMessageBox.warning(self, APP_NAME, tr("cant_read_folder", err=error))
            return
        if target and not any(same_path(target, f) for f in files):
            files.append(target)          # unusual extension: still try to open it
        if not files:
            self.view.set_message(tr("no_photos"))
            return

        if any(os.path.splitext(f)[1].lower() in PIL_EXTS for f in files):
            ensure_pil()              # before any worker needs Pillow
        start = 0
        if target:
            start = next(i for i, f in enumerate(files) if same_path(target, f))
        self._show_files(folder, files, start)
        if stopped:
            self.show_toast(tr("scan_stopped", n=f"{len(files):,}"), 4000)
        elif cut:
            self.show_toast(tr("too_many", n=f"{MAX_FILES:,}"), 4000)

    def _open_pdf(self, path, page=0):
        """Open a PDF: its pages become the list, like the photos of a folder."""
        doc, err = pdf_open(path)
        if doc is None:
            QMessageBox.warning(self, APP_NAME, tr(err, name=os.path.basename(path)))
            return
        files = [pdf_page_path(path, k) for k in range(doc.pageCount())]
        self._show_files(os.path.dirname(path), files, min(page, len(files) - 1), pdf=path)

    def _show_files(self, folder, files, start, pdf=None):
        """Make `files` the list (photos of a folder, or pages of a PDF) and show one."""
        self.stop_slideshow()
        self.pool.clear()
        self._cancel_thumbs()
        self.thumb_pool.clear()
        if self.pdf and pdf != self.pdf:          # leaving a PDF: let go of its file
            self._cancel_ocr()
            self.pool.waitForDone()
            self.thumb_pool.waitForDone()
            self.ocr_pool.waitForDone()
            pdf_release()
        self._thumb_tasks.clear()
        self.cache.clear()
        self.pending.clear()
        self.folder = folder
        self.files = files
        self.pdf = pdf
        self.pos = {f: i for i, f in enumerate(files)}
        self._spread_cache.clear()
        self._slide_queue = []
        self.settings.setValue("last_folder", folder)
        self._update_actions()
        self._fill_thumbs(start)
        self.index = -1
        self.go(start)

    def _set_subfolders(self, on):
        """Reopen the folder with / without its subfolders, staying on the same photo."""
        self.subfolders = on
        if not self.files or self.pdf:          # a PDF's pages: nothing to reopen
            return
        cur = self.files[self.index]
        if not os.path.isfile(cur):
            self.open_path(self.folder)
        elif on:
            self.open_path(cur, folder=self.folder)
        else:
            self.open_path(cur)       # the folder of the photo on screen

    def _shown_name(self, path):
        """File name, with its subfolder when subfolders are included; for a PDF page
        "book.pdf · page 3"."""
        page = pdf_page(path)
        if page is not None:
            return f"{os.path.basename(page[0])} · {tr('pdf_page', n=page[1] + 1)}"
        if self.subfolders and self.folder:
            try:
                return os.path.relpath(path, self.folder)
            except ValueError:
                pass
        return os.path.basename(path)

    def _fill_thumbs(self, start):
        self._cancel_thumbs()
        self._thumb_done.clear()
        self.thumbs.clear()
        for f in self.files:
            it = QListWidgetItem(self._thumb_placeholder, "")
            it.setToolTip(self._shown_name(f))
            it.setSizeHint(THUMB_SIZE + QSize(10, 10))
            self.thumbs.addItem(it)
        self._thumb_timer.start()     # only the part of the strip that can be seen is loaded

    # ---- thumbnails: load what is visible, forget what is far away ------------
    def _visible_range(self):
        n = self.thumbs.count()
        if n == 0:
            return 0, -1
        vp = self.thumbs.viewport()
        y = vp.height() // 2
        a = self.thumbs.indexAt(QPoint(2, y)).row()
        b = self.thumbs.indexAt(QPoint(vp.width() - 3, y)).row()
        if a < 0 or b < 0:            # not laid out yet: around the current photo
            per = max(1, vp.width() // (THUMB_SIZE.width() + 10))
            c = max(0, self.index)
            a, b = max(0, c - per // 2), min(n - 1, c + per // 2)
        return min(a, b), max(a, b)

    def _thumb_box(self):
        return THUMB_SIZE * self.devicePixelRatioF()

    def _request_thumb(self, path, force=False):
        if force:
            self._thumb_done.discard(path)
            task = self._thumb_tasks.pop(path, None)
            if task is not None:
                self.thumb_pool.tryTake(task)
        if path in self._thumb_done or path in self._thumb_tasks:
            return
        task = ThumbTask(path, self._thumb_box(), self.signals)
        self._thumb_tasks[path] = task
        self.thumb_pool.start(task)

    def _cancel_thumbs(self, keep=None):
        for path, task in list(self._thumb_tasks.items()):
            if (keep is None or path not in keep) and self.thumb_pool.tryTake(task):
                del self._thumb_tasks[path]

    def _load_visible_thumbs(self):
        if not self.thumbs.isVisible() or not self.files:
            return
        a, b = self._visible_range()
        n = len(self.files)
        lo, hi = max(0, a - THUMB_AHEAD), min(n - 1, b + THUMB_AHEAD)
        want = sorted(range(lo, hi + 1), key=lambda k: (not a <= k <= b, abs(k - (a + b) / 2)))
        wanted = {self.files[k] for k in want}
        self._cancel_thumbs(keep=wanted)                 # scrolled past: not needed any more
        for k in want:
            self._request_thumb(self.files[k])
        keep_lo, keep_hi = a - THUMB_KEEP, b + THUMB_KEEP
        for path in list(self._thumb_done):              # free thumbnails far away
            k = self.pos.get(path)
            if k is None or not keep_lo <= k <= keep_hi:
                self._thumb_done.discard(path)
                if k is not None and self.thumbs.item(k) is not None:
                    self.thumbs.item(k).setIcon(self._thumb_placeholder)

    # ---- navigation -----------------------------------------------------
    def go(self, i):
        if not self.files:
            return
        i = max(0, min(len(self.files) - 1, i))
        i = self._unit(i)[0]          # two pages: the first page of its pair
        self.index = i
        wanted = [(2, k) for k in self._unit(i)] + [
            (1, k) for d in (1, -1) for k in self._unit_at(self._step(i, d))]
        wanted_paths = {self.files[k] for _, k in wanted if 0 <= k < len(self.files)}
        for path, task in list(self.pending.items()):      # drop stale queued loads
            if path not in wanted_paths and self.pool.tryTake(task):
                del self.pending[path]
        for prio, k in wanted:
            self._request(k, prio)
        self._trim_cache()
        self._push_view(reset=True)
        self._update_ui()
        if self._slide_on:
            self.slide_timer.start(self.slide_seconds * 1000)

    def _wraps(self):
        return self.m_wrap.isChecked() and self._unit_count() > 1

    # A "unit" is what is shown at once: one photo, or two pages side by side.
    def _unit(self, i):
        """Indexes of the photos shown together with photo i: [i], or its page pair."""
        n = len(self.files)
        if not self.spread or not 0 <= i < n:
            return [i]
        if self.spread == "cover":
            if i == 0:
                return [0]
            a = 1 + (i - 1) // 2 * 2
        else:
            a = i // 2 * 2
        return [a, a + 1] if a + 1 < n else [a]

    def _unit_at(self, i):
        return self._unit(i) if 0 <= i < len(self.files) else []

    def _unit_count(self):
        n = len(self.files)
        if not self.spread:
            return n
        return 1 + n // 2 if self.spread == "cover" else (n + 1) // 2

    def _unit_starts(self):
        n = len(self.files)
        if not self.spread:
            return range(n)
        return [0] + list(range(1, n, 2)) if self.spread == "cover" else range(0, n, 2)

    def _step(self, i, d, wrap=None):
        """Index of the photo (two pages: first page) d units from i, wrap-around applied
        when it is on; outside 0..n-1 when there is none."""
        n = len(self.files)
        if wrap is None:
            wrap = self._wraps()
        if not self.spread:
            return (i + d) % n if wrap else i + d
        k = self._unit(i)[0]
        for _ in range(abs(d)):
            if d > 0:
                k += len(self._unit(k))
                if k >= n:
                    if not wrap:
                        return n
                    k = 0
            else:
                if k == 0:
                    if not wrap:
                        return -1
                    k = n - 1
                else:
                    k -= 1
                k = self._unit(k)[0]
        return k

    def _dist(self, i):
        """How many units photo i is from the one shown (3 = far)."""
        if not self.spread:
            d = abs(i - self.index)
            return min(d, len(self.files) - d) if self._wraps() else d
        for d in range(3):
            for s in ((d, -d) if d else (0,)):
                if i in self._unit_at(self._step(self.index, s)):
                    return d
        return 3

    def _set_wrap(self, on):
        self.settings.setValue("wrap", on)
        if 0 <= self.index < len(self.files):
            for d in (1, -1):
                for k in self._unit_at(self._step(self.index, d)):
                    self._request(k, 1)
            self._push_view(reset=False)

    def _toggle_spread(self):
        """Toolbar 📖 / D: two pages on (the kind chosen last, cover alone at first) or off,
        through the Settings menu items so both stay the same."""
        want = "off" if self.spread else self.settings.value("spread_last", "cover")
        if want not in ("off", "cover", "pairs"):
            want = "cover"
        radios = [a for a in self.spread_menu.actions() if a.isCheckable()]
        radios[("off", "cover", "pairs").index(want)].trigger()

    def _set_spread(self, value):
        """Settings > Two pages side by side: off / cover page alone / in pairs."""
        self.spread = None if value == "off" else value
        if self.spread:
            self.settings.setValue("spread_last", self.spread)   # what the toolbar button turns on
        self.act_spread.setChecked(bool(self.spread))
        self._spread_cache.clear()
        self._update_actions()
        self._slide_queue = []
        self._slide_started_random = False
        if self.files:
            i = self.index
            self.index = -1
            self.go(i)

    def _update_actions(self):
        """Toolbar buttons that change files: off while two pages or PDF pages are shown."""
        for a in (self.act_rotate, self.act_rotate_left):
            a.setEnabled(not self.spread)
        self.act_delete.setEnabled(not self.spread and not self.pdf)

    def _spread_blocked(self, rotating=False):
        """True (with a notice) if a file change is asked for while two pages are shown,
        or a PDF page would be deleted / renamed (turning it on screen is fine)."""
        if self.spread:
            self.show_toast(tr("spread_blocked"), 2500)
            return True
        if self.pdf and not rotating:
            self.show_toast(tr("pdf_blocked"), 2500)
            return True
        return False

    def _request(self, i, prio):
        if not 0 <= i < len(self.files):
            return
        path = self.files[i]
        if path in self.cache or path in self.pending:
            return
        task = ImageTask(path, self.preview_px, self.signals)
        self.pending[path] = task
        self.pool.start(task, prio)

    def _trim_cache(self):
        keep = {self.files[k] for d in range(-2, 3) for k in self._unit_at(self._step(self.index, d))}
        for path in list(self.cache):
            if path not in keep:
                del self.cache[path]
        current = tuple(self.files[k] for k in self._unit(self.index))
        for key in list(self._spread_cache):      # joined pages: full size only for the shown pair
            paths, _, full = key
            if not all(f in keep for f in paths) or (full and paths != current):
                del self._spread_cache[key]

    def _entry(self, i, full=True):
        """What is shown for photo i (two pages: both joined), or None while loading.
        full=False: a screen sized one is enough (the photos next to the shown one)."""
        if not 0 <= i < len(self.files):
            return None
        if not self.spread:
            return self.cache.get(self.files[i])
        pages = self._unit(i)
        entries = tuple(self.cache.get(self.files[k]) for k in pages)
        if any(e is None for e in entries):
            return None
        rots = tuple(self.rotations.get(self.files[k], 0) for k in pages)
        if len(entries) == 1 and not rots[0]:
            return entries[0]
        key = (tuple(self.files[k] for k in pages), rots, full)
        hit = self._spread_cache.get(key)
        if hit is not None and all(a is b for a, b in zip(hit[0], entries)):
            return hit[1]
        if not any(e.ok for e in entries):
            joined = entries[0]                   # none readable: "can't open"
        else:
            def images(attr):
                out = []
                for e, r in zip(entries, rots):
                    im = getattr(e, attr) if e.ok else None
                    out.append(im.transformed(QTransform().rotate(r)) if im is not None and r else im)
                return out
            preview = compose_pages(images("preview"), self.preview_px, 2 * self.preview_px)
            big = compose_pages(images("full"), SPREAD_MAX_H, SPREAD_MAX_W) if full else preview
            joined = Entry(big, preview)
        self._spread_cache[key] = (entries, joined)
        return joined

    def _rot(self, i):
        """View rotation of photo i (two pages: already turned in the joined image)."""
        if self.spread or not 0 <= i < len(self.files):
            return 0
        return self.rotations.get(self.files[i], 0)

    def _push_view(self, reset):
        i = self.index
        n = len(self.files)
        p, nx = self._step(i, -1), self._step(i, +1)
        self.view.set_images(
            self._entry(i), self._entry(p, full=False), self._entry(nx, full=False),
            (self._rot(p), self._rot(i), self._rot(nx)),
            0 <= p < n, 0 <= nx < n,
            self._unit_name(), reset)

    def _unit_name(self):
        """Name of what is shown: file name(s), or "book.pdf · page 2–3"."""
        pages = self._unit(self.index)
        if self.pdf:
            shown = "–".join(str(k + 1) for k in (pages[0], pages[-1])[:len(pages)])
            return f"{os.path.basename(self.pdf)} · {tr('pdf_page', n=shown)}"
        return " · ".join(self._shown_name(self.files[k]) for k in pages)

    def _update_ui(self):
        pages = self._unit(self.index)
        name = self._unit_name()
        shown = "–".join(str(k + 1) for k in (pages[0], pages[-1])[:len(pages)])
        self.index_label.setText(f"{shown} / {len(self.files)}")
        self._fit_toolbar()
        self.setWindowTitle(f"{name} - {APP_NAME}")
        self.thumbs.setCurrentRow(self.index)
        item = self.thumbs.item(self.index)
        if item is not None:
            self.thumbs.scrollToItem(item, QListWidget.ScrollHint.PositionAtCenter)
        if self.info_dlg is not None and self.info_dlg.isVisible():
            self._fill_info()          # the info window follows the photo
        self._update_overlay()
        self._thumb_timer.start()

    def _update_overlay(self):
        """File name and shooting info over the photo (Settings option)."""
        if not self.m_overlay.isChecked() or not 0 <= self.index < len(self.files):
            self.view.set_overlay([])
            return
        path = self.files[self.index]           # two pages: the first one's shooting info
        info = "" if self.pdf else self._overlay_cache.get(path)
        if info is None:
            ex = dict(read_exif(path, raw=True))
            iso = ex.get("i_iso")
            parts = (ex.get("i_taken"), ex.get("i_camera"), ex.get("i_exposure"), ex.get("i_fnumber"),
                     f"ISO {iso}" if iso else None, ex.get("i_focal", "").split(" (")[0])
            info = "  ·  ".join(x for x in parts if x)
            if len(self._overlay_cache) > 500:
                self._overlay_cache.clear()
            self._overlay_cache[path] = info
        self.view.set_overlay([self._unit_name(), info])

    # ---- file info / EXIF ---------------------------------------------------
    def show_info(self):
        if not self.files:
            return
        if self.info_dlg is None:
            dlg = QDialog(self)
            dlg.resize(460, 560)
            lay = QVBoxLayout(dlg)
            self.info_text = QTextBrowser()
            self.info_text.setOpenLinks(False)
            self.info_text.setStyleSheet("QTextBrowser { background:#1e1e1e; color:#dddddd;"
                                         " border:1px solid #3a3a3a; font-size:13px; }")
            lay.addWidget(self.info_text)
            bb = QDialogButtonBox()
            bb.addButton(tr("close"), QDialogButtonBox.ButtonRole.RejectRole)
            bb.rejected.connect(dlg.close)
            lay.addWidget(bb)
            self.info_dlg = dlg
        self._fill_info()
        self.info_dlg.show()
        self.info_dlg.raise_()
        self.info_dlg.activateWindow()

    def _fill_pdf_info(self, pdf, n):
        from PySide6.QtPdf import QPdfDocument
        name = os.path.basename(pdf)
        rows = [(tr("i_name"), name), (tr("i_folder"), os.path.dirname(pdf))]
        try:
            size = os.stat(pdf).st_size
            rows.append((tr("i_size"), f"{_human_size(size)} ({tr('i_bytes', n=f'{size:,}')})"))
        except OSError:
            pass
        doc, _ = pdf_open(pdf)
        if doc is not None:
            for field, key in ((QPdfDocument.MetaDataField.Title, "i_title"),
                               (QPdfDocument.MetaDataField.Author, "i_author")):
                v = str(doc.metaData(field) or "").strip()
                if v:
                    rows.append((tr(key), v))
            rows.append((tr("i_pages"), str(doc.pageCount())))
            rows.append((tr("i_page"), str(n + 1)))
            pt = doc.pagePointSize(n)
            rows.append((tr("i_page_size"), f"{pt.width() * 25.4 / 72:.0f} × {pt.height() * 25.4 / 72:.0f} mm"))
        h = "<table cellspacing='0' cellpadding='4'>" + "".join(
            f"<tr><td style='color:#9a9a9a;'>{html.escape(k)}</td><td>{html.escape(v)}</td></tr>"
            for k, v in rows) + "</table>"
        self.info_text.setHtml(h)
        self.info_dlg.setWindowTitle(tr("info_title", name=name))

    def _fill_info(self):
        path = self.files[self.index]
        page = pdf_page(path)
        if page is not None:
            self._fill_pdf_info(*page)
            return
        name = os.path.basename(path)
        rows = [(tr("i_name"), name), (tr("i_folder"), os.path.dirname(path))]
        try:
            st = os.stat(path)
            rows.append((tr("i_size"), f"{_human_size(st.st_size)} "
                                       f"({tr('i_bytes', n=f'{st.st_size:,}')})"))
        except OSError:
            st = None
        e = self.cache.get(path)
        if e is not None and e.ok:
            size = e.full.size()
        else:
            size = QImageReader(path).size()
        if size.isValid() and size.width() > 0:
            mp = size.width() * size.height() / 1e6
            rows.append((tr("i_dims"), f"{size.width()} × {size.height()}  ({mp:.1f} MP)"))
        if e is not None and e.animated:
            rows.append((tr("i_frames"), str(len(e.frames))))
        rows.append((tr("i_format"), os.path.splitext(name)[1].lstrip(".").upper()))
        if st is not None:
            for key, ts in (("i_modified", st.st_mtime), ("i_created", st.st_ctime)):
                if format_time(ts):
                    rows.append((tr(key), format_time(ts)))
        exif = read_exif(path)

        def table(items):
            return "<table cellspacing='0' cellpadding='4' width='100%'>" + "".join(
                f"<tr><td style='color:#9a9a9a; white-space:nowrap;' width='34%'>{html.escape(k)}</td>"
                f"<td>{html.escape(str(v))}</td></tr>" for k, v in items) + "</table>"

        h = f"<h3 style='color:#ffffff;'>{html.escape(tr('i_file'))}</h3>" + table(rows)
        h += f"<h3 style='color:#ffffff;'>{html.escape(tr('i_exif'))}</h3>"
        h += table(exif) if exif else f"<p style='color:#9a9a9a;'>{html.escape(tr('i_no_exif'))}</p>"
        self.info_text.setHtml(h)
        self.info_dlg.setWindowTitle(tr("info_title", name=name))

    # ---- rename -------------------------------------------------------------
    def rename_photo(self):
        """Rename the current file (F2). The name part is selected, the extension kept."""
        if not self.files or self._spread_blocked():
            return
        i = self.index
        old = self.files[i]
        name = os.path.basename(old)
        dlg = QInputDialog(self)
        dlg.setWindowTitle(tr("m_rename"))
        dlg.setLabelText(tr("rename_label"))
        dlg.setTextValue(name)
        dlg.resize(max(420, dlg.sizeHint().width()), dlg.sizeHint().height())
        stem = len(os.path.splitext(name)[0])
        QTimer.singleShot(0, lambda: dlg.findChild(QLineEdit) and dlg.findChild(QLineEdit).setSelection(0, stem))
        while True:
            if dlg.exec() != QDialog.DialogCode.Accepted:
                return
            new_name = dlg.textValue().strip().rstrip(".")
            if new_name and not os.path.splitext(new_name)[1]:
                new_name += os.path.splitext(name)[1]          # extension removed: keep it
            if not new_name or new_name == name:
                return
            if re.search(r'[\\/:*?"<>|]', new_name):
                QMessageBox.warning(self, APP_NAME, tr("rename_invalid"))
                continue
            new = os.path.join(os.path.dirname(old), new_name)
            if os.path.exists(new) and not same_path(new, old):    # same_path: only the case changed
                QMessageBox.warning(self, APP_NAME, tr("rename_exists", name=new_name))
                continue
            try:
                os.rename(old, new)
            except OSError as err:
                QMessageBox.warning(self, APP_NAME, tr("rename_failed", err=err.strerror or err))
                continue
            break
        self._renamed(i, old, new)

    def _renamed(self, i, old, new):
        self.files[i] = new
        self.pos = {f: k for k, f in enumerate(self.files)}
        if old in self.cache:
            self.cache[new] = self.cache.pop(old)
        task = self.pending.pop(old, None)
        if task is not None and not self.pool.tryTake(task):
            pass                          # running: its result (old path) is ignored
        if old in self.rotations:
            self.rotations[new] = self.rotations.pop(old)
        self._slide_queue = [new if f == old else f for f in self._slide_queue]
        item = self.thumbs.item(i)
        if item is not None:
            item.setToolTip(os.path.basename(new))
        self._thumb_done.discard(old)
        task = self._thumb_tasks.pop(old, None)
        if task is not None:
            self.thumb_pool.tryTake(task)
        self._request_thumb(new, force=True)
        if new not in self.cache:
            self._request(i, 2)
        self._push_view(reset=False)
        self._update_ui()

    # ---- delete -------------------------------------------------------------
    def delete_photo(self):
        """Move the current photo to the Recycle Bin (asking first unless turned off)."""
        if not self.files or self._spread_blocked():
            return
        path = self.files[self.index]
        name = os.path.basename(path)
        if self.m_confirm.isChecked():
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Icon.Question)
            box.setWindowTitle(tr("delete_title"))
            box.setText(tr("delete_ask", name=name))
            yes = box.addButton(tr("delete_btn"), QMessageBox.ButtonRole.AcceptRole)
            box.addButton(tr("cancel"), QMessageBox.ButtonRole.RejectRole)
            box.setDefaultButton(yes)        # Delete, Enter: quick when sorting photos
            box.exec()
            if box.clickedButton() is not yes:
                return
        result = QFile.moveToTrash(path)
        ok = result[0] if isinstance(result, tuple) else bool(result)
        if not ok or os.path.exists(path):
            QMessageBox.warning(self, APP_NAME, tr("delete_failed", name=name))
            return
        i = self.pos.get(path)                # by path: the shown photo may have changed meanwhile
        if i is not None:
            self._remove_file(i)

    def _remove_file(self, i):
        path = self.files.pop(i)
        task = self.pending.pop(path, None)
        if task is not None:
            self.pool.tryTake(task)          # a running load is ignored when it ends
        self.cache.pop(path, None)
        self.rotations.pop(path, None)
        self._thumb_done.discard(path)
        task = self._thumb_tasks.pop(path, None)
        if task is not None:
            self.thumb_pool.tryTake(task)
        self.pos = {f: k for k, f in enumerate(self.files)}
        self.thumbs.takeItem(i)
        if self.files:
            self.index = -1
            self.go(min(i, len(self.files) - 1))   # the next photo, or the new last one
            return
        self.index = -1
        self.view.set_images(None, None, None, (0, 0, 0), False, False, "", True)
        self.view.set_message(tr("no_photos"))
        self.index_label.setText("")
        self.zoom_label.setText("")
        self._fit_toolbar()
        self.setWindowTitle(APP_NAME)
        self.stop_slideshow()
        if self.info_dlg is not None:
            self.info_dlg.close()

    # ---- loader callbacks -------------------------------------------------
    def _on_image_loaded(self, path, entry):
        self.pending.pop(path, None)
        idx = self.pos.get(path)
        if path in self._stale:       # decoded before the rotation was saved: decode again
            self._stale.discard(path)
            if idx is not None and self._dist(idx) <= 2:
                self._request(idx, 2)
            return
        if idx is None or self._dist(idx) > 2:
            return
        if not entry.ok and not _pil_ready and ensure_pil():
            self._request(idx, 2)     # retry with Pillow: e.g. a HEIC named .jpg
            return
        self.cache[path] = entry
        if self._dist(idx) <= 1:
            self._push_view(reset=False)

    def _on_thumb_loaded(self, path, img):
        self._thumb_tasks.pop(path, None)
        idx = self.pos.get(path)
        if idx is None:
            return
        a, b = self._visible_range()
        if not a - THUMB_KEEP <= idx <= b + THUMB_KEEP:
            return                                       # scrolled far away meanwhile
        self._thumb_done.add(path)                       # (also when unreadable: no retry)
        item = self.thumbs.item(idx)
        if item is not None and not img.isNull():
            pix = QPixmap.fromImage(img)
            pix.setDevicePixelRatio(self.devicePixelRatioF())
            icon = QIcon(pix)
            icon.addPixmap(pix, QIcon.Mode.Selected)     # no blue tint: the white frame marks it
            item.setIcon(icon)

    # ---- actions ----------------------------------------------------------
    def _print_image(self):
        """The photo on screen as it is shown: current frame, view rotation applied."""
        e = self._entry(self.index) if self.files else None
        if e is None or not e.ok:
            return None
        img = e.full
        rot = self._rot(self.index)
        return img.transformed(QTransform().rotate(rot)) if rot else img

    def show_in_explorer(self):
        """Open the photo's folder in File Explorer with the file selected."""
        if not self.files:
            return
        page = pdf_page(self.files[self.index])
        path = os.path.normpath(page[0] if page else self.files[self.index])
        if sys.platform == "win32":
            QProcess.startDetached("explorer.exe", ["/select,", path])
        else:
            from PySide6.QtGui import QDesktopServices
            from PySide6.QtCore import QUrl
            QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(path)))

    def set_as_wallpaper(self):
        """Save the photo as shown to a copy (any format, rotation applied) and use it
        as the desktop background, so deleting or moving the original is safe."""
        img = self._print_image()
        if img is None:
            return
        folder = os.path.join(QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.GenericDataLocation), "YolongViewer")   # %LOCALAPPDATA%
        os.makedirs(folder, exist_ok=True)
        path = os.path.normpath(os.path.join(folder, "wallpaper.jpg"))
        if img.hasAlphaChannel():                     # JPEG has no transparency: put it on black
            flat = QImage(img.size(), QImage.Format.Format_RGB32)
            flat.fill(QColor("black"))
            p = QPainter(flat)
            p.drawImage(0, 0, img)
            p.end()
            img = flat
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            ok = img.save(path, "JPG", 95) and set_wallpaper(path)
        finally:
            QApplication.restoreOverrideCursor()
        self.show_toast(tr("wallpaper_done") if ok else tr("wallpaper_failed"))

    def copy_photo(self):
        img = self._print_image()
        if img is None:
            return
        QGuiApplication.clipboard().setImage(img)
        self.show_toast(tr("copied"))

    # ---- text recognition (OCR) ---------------------------------------------
    def ocr_photo(self):
        """Read the text of what is shown (two pages: both). A PDF page that has text
        in it gives that text; other pages and photos are read with Tesseract."""
        if not self.files:
            return
        self.view.cancel_select()
        parts = []
        for k in self._unit(self.index):
            path = self.files[k]
            rot = self.rotations.get(path, 0)
            page = pdf_page(path)
            if page is not None:
                parts.append(("pdf", page[0], page[1], None, rot))
                continue
            e = self.cache.get(path)
            if e is None:
                self.show_toast(tr("loading"))
                return
            if not e.ok:
                continue
            img = e.full
            parts.append(("img", img.transformed(QTransform().rotate(rot)) if rot else img,
                          max(img.width(), img.height()), False))
        if not parts:
            self.show_toast(tr("cannot_open"))
            return
        self._start_ocr(parts)

    def ocr_area(self):
        """Let the user draw a box over the part of the photo to read."""
        if self._print_image() is None:
            if self.files:
                self.show_toast(tr("loading"))
            return
        self.view.start_select()
        self.activateWindow()          # Esc here, not in the result window
        self.view.setFocus()

    def _ocr_area(self, r):
        """Read the part r (0-1 of the shown, unrotated picture) the user picked."""
        e = self.view.cur
        if e is None or not e.ok or not self.files:
            return
        page = pdf_page(self.files[self.index]) if not self.spread else None
        if page is not None:
            self._start_ocr([("pdf", page[0], page[1], r, self.view.rot)])
            return
        img = e.full
        w, h = img.width(), img.height()
        box = QRect(int(r.left() * w), int(r.top() * h),
                    max(1, round(r.width() * w)), max(1, round(r.height() * h))).intersected(img.rect())
        crop = img.copy(box)
        if self.view.rot:
            crop = crop.transformed(QTransform().rotate(self.view.rot))
        self._start_ocr([("img", crop, max(w, h), True)])

    def _start_ocr(self, parts):
        """Read the parts (see OcrTask) in the background; the result window shows them.
        Windows OCR reads the language if Windows has it, else Tesseract (its language
        data is downloaded first if needed: asked when the reading gets to it)."""
        self._cancel_ocr()
        self._ocr_parts = parts
        code = ocr_lang_code(self.ocr_lang)
        names = {OCR_LANGS[c]: label for c, label in LANGUAGES}
        tag, error = win_ocr_lang(code), ""
        if tag:
            engine, langs, how = ("win", tag), [OCR_LANGS[code]], "Windows OCR"
        else:
            exe, data, langs, self._ocr_missing = tesseract_setup(code)
            engine, how = ("tess", exe, data), "Tesseract"
            if exe is None:
                error = tr("ocr_no_engine")
            elif self._ocr_missing:
                error = OCR_NEED_DATA
        if error and all(p[0] == "img" for p in parts):     # (PDF text may do without)
            self._on_ocr_done(self._ocr_job, "", error, True, engine_error=error)
            return
        self._ocr_engine_error = error
        self._ocr_ok_text = tr("ocr_done", langs=" + ".join(names.get(x, x) for x in langs) + f" · {how}")
        self._show_ocr_result("", tr("ocr_reading"), busy=True)
        task = OcrTask(self._ocr_job, parts, engine, langs, error, self.ocr_signals)
        self._ocr_task = task
        self.ocr_pool.start(task)

    def _ocr_lang_name(self):
        return dict(LANGUAGES)[ocr_lang_code(self.ocr_lang)]

    def _ask_ocr_download(self):
        """The language data Tesseract needs is not there: offer to download it."""
        name = self._ocr_lang_name()
        size = _human_size(sum(OCR_DATA[lang][1] for lang in self._ocr_missing))
        text = tr("ocr_download_ask", lang=name, size=size)
        if ocr_lang_code(self.ocr_lang) in WIN_OCR_TAGS:     # Windows OCR could read it
            text += "\n\n" + tr("ocr_win_tip")
        parent = self.ocr_dlg if self.ocr_dlg is not None and self.ocr_dlg.isVisible() else self
        yes = QMessageBox.StandardButton.Yes
        if QMessageBox.question(parent, tr("ocr_title"), text,
                                yes | QMessageBox.StandardButton.No, yes) != yes:
            self._show_ocr_result("", tr("ocr_need_data", lang=name))
            return
        self._show_ocr_result("", tr("ocr_downloading", lang=name, pct=0), busy=True)
        task = OcrDataTask(self._ocr_job, list(self._ocr_missing), ocr_data_dir(), self.ocr_signals)
        self._ocr_task = task
        self.ocr_pool.start(task)

    def _on_ocr_progress(self, job, pct):
        if job == self._ocr_job and self.ocr_dlg is not None:
            self.ocr_status.setText(tr("ocr_downloading", lang=self._ocr_lang_name(), pct=pct))

    def _on_ocr_fetched(self, job, error):
        if job != self._ocr_job:
            return
        self._ocr_task = None
        if error:
            self._show_ocr_result("", tr("ocr_download_failed", err=error))
        else:
            self._start_ocr(self._ocr_parts)         # now with the data

    def _cancel_ocr(self):
        self._ocr_job += 1                 # whatever is still running is not shown
        if self._ocr_task is not None:
            self._ocr_task.cancel()
            self._ocr_task = None
            self.ocr_status.setText(tr("ocr_cancelled"))
            self.ocr_text.setReadOnly(False)
            self.ocr_text.viewport().setCursor(Qt.CursorShape.IBeamCursor)

    def _on_ocr_done(self, job, text, error, used_ocr, engine_error=None):
        if job != self._ocr_job:
            return
        self._ocr_task = None
        if engine_error is None:
            engine_error = self._ocr_engine_error
        if error == OCR_NEED_DATA:
            self._ask_ocr_download()
            return
        if error and error == engine_error:
            status = error                          # (said as it is, not "failed: ...")
        elif error:
            status = tr("ocr_failed", err=error)
        elif not text:
            status = tr("ocr_empty")
        else:
            status = self._ocr_ok_text if used_ocr else tr("ocr_from_pdf")
        self._show_ocr_result(text, status)

    def _ocr_dialog(self):
        if self.ocr_dlg is None:
            dlg = QDialog(self)
            dlg.setWindowTitle(tr("ocr_title"))
            self._tr_reg(dlg.setWindowTitle, "ocr_title")
            dlg.resize(560, 600)
            lay = QVBoxLayout(dlg)
            self.ocr_status = QLabel()
            self.ocr_status.setWordWrap(True)
            self.ocr_status.setStyleSheet("color:#b0b0b0; font-size:13px;")
            lay.addWidget(self.ocr_status)
            self.ocr_text = QPlainTextEdit()
            self.ocr_text.setStyleSheet("QPlainTextEdit { background:#1e1e1e; color:#e6e6e6;"
                                        " border:1px solid #3a3a3a; font-size:15px; }")
            # a finger scrolls the text (select with the mouse, or copy it all)
            QScroller.grabGesture(self.ocr_text.viewport(), QScroller.ScrollerGestureType.TouchGesture)
            lay.addWidget(self.ocr_text, 1)
            bb = QDialogButtonBox()
            self.ocr_copy_btn = bb.addButton(tr("ocr_copy"), QDialogButtonBox.ButtonRole.ActionRole)
            self._tr_reg(self.ocr_copy_btn.setText, "ocr_copy")
            self.ocr_copy_btn.setToolTip(tr("ocr_copy_tip"))
            self._tr_reg(self.ocr_copy_btn.setToolTip, "ocr_copy_tip")
            self.ocr_copy_btn.clicked.connect(self._ocr_copy)
            close = bb.addButton(tr("close"), QDialogButtonBox.ButtonRole.RejectRole)
            self._tr_reg(close.setText, "close")
            for b in (self.ocr_copy_btn, close):
                b.setMinimumSize(96, 40)                 # big enough for a finger
            bb.rejected.connect(dlg.close)
            lay.addWidget(bb)
            dlg.finished.connect(lambda _: self._cancel_ocr())   # closing stops the reading
            self.ocr_dlg = dlg
        return self.ocr_dlg

    def _show_ocr_result(self, text, status, busy=False):
        dlg = self._ocr_dialog()
        self.ocr_status.setText(status)
        self.ocr_text.setPlainText(text)
        self.ocr_text.setReadOnly(busy)
        self.ocr_copy_btn.setEnabled(bool(text))
        if busy:
            self.ocr_text.viewport().setCursor(Qt.CursorShape.BusyCursor)
        else:
            self.ocr_text.viewport().setCursor(Qt.CursorShape.IBeamCursor)
        if not dlg.isVisible():
            dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def _ocr_copy(self):
        """Copy the selected text, or all of it when nothing is selected."""
        cur = self.ocr_text.textCursor()
        text = (cur.selectedText().replace("\u2029", "\n") if cur.hasSelection()
                else self.ocr_text.toPlainText())
        if text:
            QGuiApplication.clipboard().setText(text)
            self.ocr_status.setText(tr("copied"))

    def show_toast(self, text, ms=1500):
        """Short message over the photo."""
        if getattr(self, "_toast", None) is None:
            self._toast = QLabel(self.view)
            self._toast.setStyleSheet("background:rgba(20,20,20,215); color:#ffffff; font-size:14px;"
                                      " padding:10px 18px; border-radius:8px;")
            self._toast_timer = QTimer(self, singleShot=True)
            self._toast_timer.timeout.connect(self._toast.hide)
        t = self._toast
        t.setText(text)
        t.adjustSize()
        t.move((self.view.width() - t.width()) // 2, self.view.height() - t.height() - 40)
        t.show()
        t.raise_()
        self._toast_timer.start(ms)

    def print_photo(self):
        img = self._print_image()
        if img is None:
            return
        from PySide6.QtGui import QPageLayout
        from PySide6.QtPrintSupport import QPrinter, QPrintPreviewDialog
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        name = self._unit_name()
        printer.setDocName(name)
        printer.setPageOrientation(QPageLayout.Orientation.Landscape
                                   if img.width() > img.height()
                                   else QPageLayout.Orientation.Portrait)
        dlg = QPrintPreviewDialog(printer, self)
        dlg.setWindowTitle(tr("print_preview", name=name))
        dlg.paintRequested.connect(lambda pr: paint_photo_page(pr, img))
        dlg.resize(1000, 800)
        dlg.exec()

    def rotate(self):
        self._rotate_by(90)

    def rotate_left(self):
        self._rotate_by(-90)

    def _rotate_by(self, degrees):
        """Turn the photo on screen (90 right, -90 left), and the file too when
        "save to the file right away" is on. (No-argument slots above: Qt actions
        pass `checked` to their slot.)"""
        if not self.files or self._spread_blocked(rotating=True):
            return
        path = self.files[self.index]
        self.rotations[path] = (self.rotations.get(path, 0) + degrees) % 360
        self._push_view(reset=False)
        if self.m_rot_auto.isChecked():
            self.save_rotation(auto=True)

    def save_rotation(self, auto=False):
        """Write the view rotation into the file (menu: Save rotation to file).
        auto: right after rotating (Settings option); an unsupported format then
        just stays rotated on screen, with a short notice instead of a question box."""
        if not self.files or self._spread_blocked(rotating=True):
            return
        path = self.files[self.index]
        rot = self._rot(self.index)
        if not rot:
            return
        e = self.cache.get(path)
        if (os.path.splitext(path)[1].lower() not in ROT_SAVE_EXTS
                or rotation_format(path) is None         # e.g. a HEIC named .jpg
                or (e is not None and e.animated)):
            if auto:
                self.show_toast(tr("rot_view_only"), 2500)
            else:
                QMessageBox.information(self, APP_NAME, tr("rot_unsupported"))
            return
        task = self.pending.get(path)
        if task is not None:          # still decoding the file as it was: that result is stale
            if self.pool.tryTake(task):
                del self.pending[path]
            else:
                self._stale.add(path)
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            save_rotation(path, rot)
        except Exception as err:
            QApplication.restoreOverrideCursor()
            QMessageBox.warning(self, APP_NAME, tr("rot_failed", err=err))
            return
        QApplication.restoreOverrideCursor()
        # the file is now turned: show it unrotated, from a fresh decode
        self.rotations.pop(path, None)
        if e is not None and e.ok:
            self.cache[path] = Entry(e.full.transformed(QTransform().rotate(rot)),
                                     e.preview.transformed(QTransform().rotate(rot)))
        self._request_thumb(path, force=True)
        if path not in self.cache:
            self._request(self.index, 2)
        self._push_view(reset=True)
        self.show_toast(tr("rot_saved"))

    def _on_zoom(self, pct):
        self.zoom_label.setText(f"{round(pct)}%" if self.files else "")
        self._fit_toolbar()

    def _fit_toolbar(self):
        """Photo number and zoom only when the window is wide enough for them as well as
        all the buttons (a big folder's "1234 / 5000" needs more room)."""
        tb = getattr(self, "toolbar", None)
        if tb is None or not hasattr(self, "zoom_label"):
            return
        lay = tb.layout()
        sp, mg = lay.spacing(), lay.contentsMargins()
        buttons = [w for w in (tb.widgetForAction(a) for a in tb.actions())
                   if isinstance(w, QToolButton)]
        need = (mg.left() + mg.right() + sp                       # (+ the gap at the spacer)
                + sum(b.sizeHint().width() + sp for b in buttons)
                + sum(lb.sizeHint().width() + sp for lb in (self.index_label, self.zoom_label)))
        show = self.width() >= need
        for a in self._label_acts:
            if a.isVisible() != show:
                a.setVisible(show)

    def _fit_width(self):
        self.view.fit_width(True)
        self.act_fit_width.setChecked(self.view.width_fit)   # (no photo: stays off)

    def _toggle_thumbs(self):
        show = self.act_thumbs.isChecked()
        self.settings.setValue("thumbs", show)
        if not self.isFullScreen() or self.toolbar.isVisible():
            self.thumbs.setVisible(show)
        self._thumb_timer.start()

    def _set_bars(self, visible):
        if visible and not self.toolbar.isVisible():
            self._bars_guard_until = time.perf_counter() + BARS_CLICK_GUARD
        self.toolbar.setVisible(visible)
        self.thumbs.setVisible(visible and self.act_thumbs.isChecked())
        self._thumb_timer.start()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._thumb_timer.start()      # a wider strip shows more thumbnails
        self._fit_toolbar()

    def toggle_fullscreen(self):
        if self.isFullScreen():
            self._set_bars(True)
            if self._was_maximized:
                self.showMaximized()
            else:
                self.showNormal()
        else:
            self._was_maximized = self.isMaximized()
            self._set_bars(False)
            self.showFullScreen()
        self.view.set_close_button(self.isFullScreen())
        self.view.setFocus()

    def show_about(self):
        import PySide6
        from PySide6.QtCore import qVersion
        box = QMessageBox(self)
        box.setWindowTitle(tr("about_title", app=APP_NAME))
        pix = QPixmap(BRAND_IMAGE)
        if pix.isNull():
            box.setIconPixmap(self.windowIcon().pixmap(64, 64))
        else:                                # 128 px, sharp on high-DPI screens
            ratio = self.devicePixelRatioF()
            pix = pix.scaled(round(128 * ratio), round(128 * ratio),
                             Qt.AspectRatioMode.KeepAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
            pix.setDevicePixelRatio(ratio)
            box.setIconPixmap(pix)
        box.setTextFormat(Qt.TextFormat.RichText)
        html = (
            f"<h3>{APP_NAME} {__version__}</h3>"
            f"<p>{tr('tagline')}</p>"
            f"<p><a href='{HOMEPAGE}'>{HOMEPAGE}</a></p>"
            "<p>Copyright © 2026 sukhwan<br>MIT License</p>"
            "<hr>"
            f"<p>{tr('about_licenses', qt=qVersion(), pyside=PySide6.__version__)}<br>"
            f"{tr('about_ocr')}</p>")
        box.setText(html.replace("<a href=", "<a style='color:#0b57d0;' href="))
        box.setStandardButtons(QMessageBox.StandardButton.Ok)
        # light box: links are hard to read on the dark theme
        box.setPalette(light_palette())      # link colours
        box.setStyleSheet(
            "QMessageBox { background:#f7f7f7; }"
            "QMessageBox QLabel { color:#1b1b1b; background:transparent; }"
            "QMessageBox QPushButton { color:#1b1b1b; background:#e8e8e8; border:1px solid #b8b8b8;"
            " border-radius:4px; padding:5px 22px; min-width:60px; }"
            "QMessageBox QPushButton:hover { background:#dcdcdc; }")
        for lab in box.findChildren(QLabel):
            lab.setOpenExternalLinks(True)
        box.exec()

    # ---- slideshow --------------------------------------------------------
    def slideshow_running(self):
        return self._slide_on

    def _set_slide_seconds(self, n):
        self.slide_seconds = n
        self.settings.setValue("slide_seconds", n)
        if self._slide_on:
            self.slide_timer.start(n * 1000)

    def _set_slide_random(self, rnd):
        self.slide_random = rnd
        self.settings.setValue("slide_random", rnd)
        self._slide_queue = []
        self._slide_started_random = False

    def toggle_slideshow(self):
        if self._slide_on:
            self.stop_slideshow()
        else:
            self.start_slideshow()

    def start_slideshow(self):
        if len(self.files) < 2:
            return
        self._slide_on = True
        self._slide_queue = []
        self._slide_started_random = False
        self._slide_fs = not self.isFullScreen()
        if self._slide_fs:
            self.toggle_fullscreen()
        keep_awake(True)
        self.slide_timer.start(self.slide_seconds * 1000)

    def stop_slideshow(self):
        if not self._slide_on:
            return
        self._slide_on = False
        self.slide_timer.stop()
        keep_awake(False)
        if self._slide_fs and self.isFullScreen():
            self.toggle_fullscreen()
        self._slide_fs = False

    def _slide_target(self):
        """Index of the next photo, or None when the show is over."""
        n = len(self.files)
        if self._unit_count() < 2:
            return None
        if not self.slide_random:
            k = self._step(self.index, +1, wrap=False)
            if k < n:
                return k
            return 0 if self.m_repeat.isChecked() else None
        current = self.files[self.index] if 0 <= self.index < n else None
        self._slide_queue = [f for f in self._slide_queue if f in self.pos]   # deleted files
        if not self._slide_queue:
            if self._slide_started_random and not self.m_repeat.isChecked():
                return None
            self._slide_started_random = True
            self._slide_queue = [self.files[k] for k in self._unit_starts()
                                 if self.files[k] != current]
            random.shuffle(self._slide_queue)
        return self.pos[self._slide_queue.pop()]

    def _slide_next(self):
        if not self._slide_on:
            return
        if QApplication.activeModalWidget() is not None or self.menu.isVisible():
            self.slide_timer.start(self.slide_seconds * 1000)   # a question / menu is open: wait
            return
        self.view._finish_anim()       # a slide still running: land on its photo first
        i = self._slide_target()
        if i is None:
            self.stop_slideshow()
            return
        if (self.slide_transition == "slide" and i == self._step(self.index, +1)
                and not self.view.is_zoomed()):
            self.view.animate_nav(+1)
        else:
            if self.slide_transition == "fade":
                self.view.fade_from_current()
            self.go(i)
        self.slide_timer.start(self.slide_seconds * 1000)

    def _escape(self):
        if self.view.select_mode:
            self.view.cancel_select()
            self.show_toast(tr("ocr_cancelled"))
        elif self._slide_on:
            self.stop_slideshow()
        elif self.isFullScreen():
            self.toggle_fullscreen()

    def _on_tap(self):
        if self.isFullScreen():
            self._set_bars(not self.toolbar.isVisible())

    # ---- one window: photos opened later come here ---------------------------
    def start_instance_server(self):
        """Listen for later starts of the program ("open photos in the window already
        open"). False if another window is already listening."""
        if self._server is not None:
            return True
        probe = QLocalSocket()        # Windows lets a second window listen on the same name
        probe.connectToServer(instance_name())
        if probe.waitForConnected(300):
            probe.abort()
            return False
        server = QLocalServer(self)
        server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        if not server.listen(instance_name()):
            server.deleteLater()
            return False
        server.newConnection.connect(self._on_instance_connection)
        self._server = server
        return True

    def _on_instance_connection(self):
        while self._server.hasPendingConnections():
            sock = self._server.nextPendingConnection()
            buf = bytearray()
            done = []

            def ready(sock=sock, buf=buf, done=done):
                if done:
                    return
                buf += bytes(sock.readAll())
                if b"\n" not in buf:
                    return
                done.append(True)
                path = bytes(buf).split(b"\n", 1)[0].decode("utf-8", "replace")
                sock.write(b"ok\n")
                sock.disconnectFromServer()          # after "ok" has been sent
                QTimer.singleShot(0, lambda: self._open_from_other(path))
            sock.readyRead.connect(ready)
            sock.disconnected.connect(sock.deleteLater)
            ready()

    def _open_from_other(self, path):
        if self.isMinimized():
            self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
        self.show()
        self.raise_()
        self.activateWindow()
        if not path:
            return
        if QApplication.activeModalWidget() is not None:     # a question is open: after it
            QTimer.singleShot(300, lambda: self._open_from_other(path))
            return
        self.menu.close()
        self.open_path(path)

    def mousePressEvent(self, e):
        """Mouse back / forward button (over the photo or the toolbar): previous / next.
        (A quick second press comes as a double click, which lands here too.)"""
        if e.button() in SIDE_BUTTONS:
            self.view.step_nav(SIDE_BUTTONS[e.button()])
            e.accept()
            return
        super().mousePressEvent(e)

    # ---- drag & drop --------------------------------------------------------
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        for url in e.mimeData().urls():
            if url.isLocalFile():
                self.open_path(url.toLocalFile())
                break

    def closeEvent(self, e):
        self.stop_slideshow()
        if self._server is not None:
            self._server.close()
            self._server = None
        if not self.isFullScreen():
            self.settings.setValue("geometry", self.saveGeometry())
        self.pool.clear()
        self.thumb_pool.clear()
        self._cancel_ocr()
        super().closeEvent(e)


def dark_palette():
    pal = QPalette()
    base, alt, text = QColor("#232323"), QColor("#2b2b2b"), QColor("#dddddd")
    pal.setColor(QPalette.ColorRole.Window, base)
    pal.setColor(QPalette.ColorRole.WindowText, text)
    pal.setColor(QPalette.ColorRole.Base, QColor("#1e1e1e"))
    pal.setColor(QPalette.ColorRole.AlternateBase, alt)
    pal.setColor(QPalette.ColorRole.Text, text)
    pal.setColor(QPalette.ColorRole.Button, alt)
    pal.setColor(QPalette.ColorRole.ButtonText, text)
    pal.setColor(QPalette.ColorRole.ToolTipBase, alt)
    pal.setColor(QPalette.ColorRole.ToolTipText, text)
    pal.setColor(QPalette.ColorRole.Highlight, QColor("#3d6fb4"))
    pal.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
    pal.setColor(QPalette.ColorRole.PlaceholderText, QColor("#888888"))
    return pal


def paint_photo_page(printer, img):
    """Draw img as large as fits on the printable area, centred, aspect kept."""
    p = QPainter(printer)
    area = QRectF(p.viewport())
    size = QSizeF(img.size()).scaled(area.size(), Qt.AspectRatioMode.KeepAspectRatio)
    target = QRectF(area.x() + (area.width() - size.width()) / 2,
                    area.y() + (area.height() - size.height()) / 2,
                    size.width(), size.height())
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    p.drawImage(target, img)
    p.end()


def light_palette():
    """Light colours for the About box, so dark text and blue links read well."""
    pal = QPalette()
    for role, color in (
            (QPalette.ColorRole.Window, "#f7f7f7"), (QPalette.ColorRole.WindowText, "#1b1b1b"),
            (QPalette.ColorRole.Base, "#ffffff"), (QPalette.ColorRole.Text, "#1b1b1b"),
            (QPalette.ColorRole.Button, "#e8e8e8"), (QPalette.ColorRole.ButtonText, "#1b1b1b"),
            (QPalette.ColorRole.Link, "#0b57d0"), (QPalette.ColorRole.LinkVisited, "#6a3ab2"),
            (QPalette.ColorRole.Highlight, "#3d6fb4"),
            (QPalette.ColorRole.HighlightedText, "#ffffff")):
        pal.setColor(role, QColor(color))
    return pal


STYLE = """
QToolBar { background:#232323; border:none; border-bottom:1px solid #333; padding:4px; spacing:4px; }
QToolBar QToolButton { color:#dddddd; padding:4px 2px; min-width:30px; min-height:34px; border-radius:6px; font-size:20px; }
QToolBar QToolButton:hover { background:#333333; }
QToolBar QToolButton:checked { background:#3a3a3a; }
QToolBar QToolButton:disabled { color:#666666; }
QToolBar QToolButton#qt_toolbar_ext_button { padding:0px; }
QToolBar QLabel { font-size:14px; }
QListWidget { background:#232323; border:none; border-top:1px solid #333; }
QListWidget::item { border:2px solid transparent; border-radius:4px; }
QListWidget::item:selected { border:2px solid #ffffff; background:transparent; }
QMenu { background:#2b2b2b; color:#e6e6e6; border:1px solid #444; padding:4px; font-size:14px; }
QMenu::item { padding:8px 28px 8px 24px; border-radius:4px; }
QMenu::item:selected { background:#3d5a80; }
QMenu::item:disabled { color:#777777; }
QMenu::separator { height:1px; background:#444; margin:4px 8px; }
QMenu::indicator { width:14px; height:14px; left:6px; }
"""


def main():
    if sys.platform == "win32":
        # own taskbar button/icon instead of grouping under python.exe
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("sukhwan.YolongViewer")
        except Exception:
            pass
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName(ORG_NAME)
    if os.path.exists(ICON_PATH):
        app.setWindowIcon(QIcon(ICON_PATH))
    app.setStyle(AppStyle())
    app.setPalette(dark_palette())
    app.setStyleSheet(STYLE)
    QImageReader.setAllocationLimit(1024)   # MB, allow very large photos

    path = sys.argv[1] if len(sys.argv) > 1 else None
    if (QSettings(ORG_NAME, ORG_NAME).value("single_window", False, type=bool)
            and send_to_running(path)):
        return                        # the window already open shows it
    win = MainWindow(path)
    win.start_instance_server()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
