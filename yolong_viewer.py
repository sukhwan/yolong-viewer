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

import os
import re
import sys
import time
from collections import OrderedDict

from PySide6.QtCore import (
    QEasingCurve, QEvent, QObject, QPointF, QRectF, QRunnable, QSettings,
    QSize, Qt, QThreadPool, QTimer, QVariantAnimation, Signal,
)
from PySide6.QtGui import (
    QAction, QColor, QEventPoint, QFont, QGuiApplication, QIcon, QImage,
    QImageReader, QInputDevice, QKeySequence, QPainter, QPalette, QPixmap,
)
from PySide6.QtWidgets import (
    QApplication, QFileDialog, QLabel, QListView, QListWidget,
    QListWidgetItem, QMainWindow, QMessageBox, QScroller, QSizePolicy,
    QToolBar, QToolButton, QVBoxLayout, QWidget,
)

__version__ = "1.0.0"

APP_NAME = "Yolong Viewer"
ORG_NAME = "YolongViewer"
HOMEPAGE = "https://github.com/sukhwan/yolong-viewer"
# assets/ sits next to this file, or inside PyInstaller's _internal folder
BASE_DIR = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
ICON_PATH = os.path.join(BASE_DIR, "assets", "yolong.ico")
TITLE_BAR_COLOR = QColor("#232323")    # same as the toolbar -> one dark top area
TITLE_TEXT_COLOR = QColor("#EDEDED")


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
GAP = 24                 # px between neighbouring photos while swiping
SWIPE_RATIO = 0.20       # drag farther than 20% of the width -> change photo
FLICK_SPEED = 0.45       # px/ms, a fast flick also changes photo
FLICK_MIN_DX = 30        # ... but only after at least this many px
TAP_MOVE = 12            # px a tap may move
TAP_TIME = 0.35          # s a tap may last
DOUBLE_TAP_TIME = 0.30   # s between two taps
DOUBLE_TAP_DIST = 40     # px between two taps
THUMB_SIZE = QSize(96, 72)

EXT_FMT = {
    ".jpg": "jpeg", ".jpeg": "jpeg", ".jpe": "jpeg", ".jfif": "jpeg",
    ".png": "png", ".bmp": "bmp", ".gif": "gif", ".webp": "webp",
    ".tif": "tiff", ".tiff": "tiff", ".ico": "ico",
}


def supported_exts():
    fmts = {bytes(f).decode().lower() for f in QImageReader.supportedImageFormats()}
    return {ext for ext, fmt in EXT_FMT.items() if fmt in fmts}


def natural_key(name):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", name)]


def same_path(a, b):
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


# --------------------------------------------------------------------------
# Background loading
# --------------------------------------------------------------------------
class LoaderSignals(QObject):
    image_loaded = Signal(str, QImage, QImage)   # path, full image, preview
    thumb_loaded = Signal(str, QImage)           # path, thumbnail


class ImageTask(QRunnable):
    def __init__(self, path, preview_px, signals):
        super().__init__()
        self.path = path
        self.preview_px = preview_px
        self.signals = signals
        self.setAutoDelete(False)   # the window keeps a reference (tryTake)

    def run(self):
        reader = QImageReader(self.path)
        reader.setAutoTransform(True)          # honour EXIF orientation
        img = reader.read()
        preview = img
        if not img.isNull():
            if img.format() not in (QImage.Format.Format_RGB32,
                                    QImage.Format.Format_ARGB32_Premultiplied):
                img = img.convertToFormat(
                    QImage.Format.Format_ARGB32_Premultiplied if img.hasAlphaChannel()
                    else QImage.Format.Format_RGB32)
            preview = img
            ps = self.preview_px
            if img.width() > ps or img.height() > ps:
                preview = img.scaled(ps, ps, Qt.AspectRatioMode.KeepAspectRatio,
                                     Qt.TransformationMode.SmoothTransformation)
        try:
            self.signals.image_loaded.emit(self.path, img, preview)
        except RuntimeError:   # window already closed
            pass


class ThumbTask(QRunnable):
    def __init__(self, path, signals):
        super().__init__()
        self.path = path
        self.signals = signals

    def run(self):
        reader = QImageReader(self.path)
        reader.setAutoTransform(True)
        size = reader.size()
        if size.isValid():
            reader.setScaledSize(size.scaled(THUMB_SIZE * 2, Qt.AspectRatioMode.KeepAspectRatio))
        img = reader.read()
        if img.isNull():
            return
        if img.width() > THUMB_SIZE.width() * 2 or img.height() > THUMB_SIZE.height() * 2:
            img = img.scaled(THUMB_SIZE * 2, Qt.AspectRatioMode.KeepAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
        try:
            self.signals.thumb_loaded.emit(self.path, img)
        except RuntimeError:
            pass


class Entry:
    """A decoded photo: full resolution image + screen sized preview."""
    __slots__ = ("full", "preview", "_pix")

    def __init__(self, full, preview):
        self.full = full
        self.preview = preview
        self._pix = None

    @property
    def ok(self):
        return not self.full.isNull()

    def pixmap(self):
        if self._pix is None:
            self._pix = QPixmap.fromImage(self.preview)
        return self._pix


# --------------------------------------------------------------------------
# The photo area: swipe, pinch, pan, double tap
# --------------------------------------------------------------------------
class ImageView(QWidget):
    request_nav = Signal(int)          # -1 previous, +1 next
    tapped = Signal()                  # single tap / click
    zoom_changed = Signal(float)       # percent of real pixels

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_AcceptTouchEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMinimumSize(200, 150)
        self.setCursor(Qt.CursorShape.OpenHandCursor)

        self.cur = self.prev_e = self.next_e = None
        self.rot = self.rot_prev = self.rot_next = 0
        self.has_prev = self.has_next = False
        self.name = ""
        self.message = "사진을 열려면 '열기'를 누르거나\n사진 파일을 이 창에 끌어다 놓으세요"

        self.scale = 1.0
        self.pan = QPointF()
        self.swipe_dx = 0.0

        self.mode = None            # None | 'swipe' | 'pan' | 'pinch' | 'idle'
        self._touching = False
        self._mouse_down = False
        self._drag_id = None
        self._start = QPointF()
        self._last = QPointF()
        self._hist = []
        self._btn_touch = None

        self._tap_valid = False
        self._tap_t0 = 0.0
        self._tap_pos = QPointF()
        self._last_tap_t = 0.0
        self._last_tap_pos = QPointF()
        self._single_tap_timer = QTimer(self, singleShot=True,
                                        interval=int(DOUBLE_TAP_TIME * 1000))
        self._single_tap_timer.timeout.connect(self.tapped.emit)

        self._anim = None
        self._anim_step = None
        self._anim_done = None

        self.btn_prev = self._make_nav_button("‹", -1)
        self.btn_next = self._make_nav_button("›", +1)
        self._update_buttons()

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
        b.clicked.connect(lambda: self.animate_nav(direction))
        return b

    def _update_buttons(self):
        self.btn_prev.setVisible(self.has_prev)
        self.btn_next.setVisible(self.has_next)

    def resizeEvent(self, e):
        y = (self.height() - self.btn_prev.height()) // 2
        self.btn_prev.move(12, y)
        self.btn_next.move(self.width() - self.btn_next.width() - 12, y)
        if self.is_zoomed():
            self.pan = self._clamp_pan(self.pan, self.scale)
        else:
            self.scale = self.fit_scale()
            self.pan = QPointF()
        super().resizeEvent(e)

    # ---- content ------------------------------------------------------
    def set_images(self, cur, prev, nxt, rots, has_prev, has_next, name, reset):
        refit = reset or cur is not self.cur or rots[1] != self.rot
        if reset:
            self._cancel_anim()
            self.swipe_dx = 0.0
        self.cur, self.prev_e, self.next_e = cur, prev, nxt
        self.rot_prev, self.rot, self.rot_next = rots
        self.has_prev, self.has_next = has_prev, has_next
        self.name = name
        if refit and self.mode not in ("pan", "pinch"):
            self.scale = self.fit_scale()
            self.pan = QPointF()
            self._emit_zoom()
        self._update_buttons()
        self.update()

    def set_message(self, text):
        self.message = text
        self.update()

    # ---- geometry helpers ----------------------------------------------
    @staticmethod
    def _logical_size(e, rot):
        if e is None or not e.ok:
            return 1.0, 1.0
        w, h = e.full.width(), e.full.height()
        return (h, w) if rot % 180 else (w, h)

    def _fit_for(self, e, rot):
        lw, lh = self._logical_size(e, rot)
        if self.width() <= 0 or self.height() <= 0:
            return 1.0
        return min(self.width() / lw, self.height() / lh, 1.0)   # never enlarge

    def fit_scale(self):
        return self._fit_for(self.cur, self.rot)

    def max_scale(self):
        return max(self.fit_scale() * 10, 4.0)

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

    def animate_nav(self, direction):
        """Slide to the previous / next photo (arrow buttons, keyboard)."""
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
        if self.is_zoomed():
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
        d = pos - self._last
        self._last = QPointF(pos)
        now = time.perf_counter()
        self._hist.append((now, pos.x()))
        while len(self._hist) > 2 and now - self._hist[0][0] > 0.15:
            self._hist.pop(0)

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
        self.swipe_dx = 0.0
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
        for b in (self.btn_prev, self.btn_next):
            if b.isVisible() and b.geometry().contains(pos.toPoint()):
                return b
        return None

    def _handle_touch(self, e):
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
                return
            self._btn_touch = None
            self._gesture_start(pos)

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
            self._end_gesture(last)
            self._touching = False

    # ---- mouse ----------------------------------------------------------
    def _from_touch(self, e):
        if self._touching:
            return True
        dev = e.pointingDevice()
        return dev is not None and dev.type() == QInputDevice.DeviceType.TouchScreen

    def mousePressEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton or self._from_touch(e):
            return
        self._mouse_down = True
        self.setCursor(Qt.CursorShape.ClosedHandCursor)
        self._gesture_start(e.position())
        self._begin_drag(e.position())

    mouseDoubleClickEvent = mousePressEvent   # second press of a double click

    def mouseMoveEvent(self, e):
        if self._mouse_down and not self._from_touch(e):
            self._update_drag(e.position())

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton or not self._mouse_down:
            return
        self._mouse_down = False
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self._end_gesture(e.position())

    def wheelEvent(self, e):
        if self.mode is not None:
            return
        delta = e.angleDelta().y() or e.pixelDelta().y()
        if delta:
            self.zoom_by(1.0015 ** delta, e.position())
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
            self._draw_text(p, QRectF(cx - w / 2, 0, w, h), "불러오는 중…")
            return
        if not e.ok:
            self._draw_text(p, QRectF(cx - w / 2, 0, w, h), "이 파일을 열 수 없습니다")
            return
        iw, ih = e.full.width(), e.full.height()
        use_full = (e.preview.width() < iw
                    and s * self.devicePixelRatioF() * iw > e.preview.width() * 1.05)
        p.save()
        p.translate(cx, cy)
        if rot:
            p.rotate(rot)
        target = QRectF(-iw * s / 2, -ih * s / 2, iw * s, ih * s)
        if use_full:
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, smooth_full)
            p.drawImage(target, e.full)
        else:
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            pix = e.pixmap()
            p.drawPixmap(target, pix, QRectF(pix.rect()))
        p.restore()

    def paintEvent(self, ev):
        p = QPainter(self)
        p.fillRect(self.rect(), BG_COLOR)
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


# --------------------------------------------------------------------------
# Main window
# --------------------------------------------------------------------------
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
        self._was_maximized = False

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

        self.view = ImageView()
        self.view.request_nav.connect(lambda d: self.go(self.index + d))
        self.view.tapped.connect(self._on_tap)
        self.view.zoom_changed.connect(self._on_zoom)

        self.thumbs = QListWidget()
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

        geo = self.settings.value("geometry")
        if geo is not None:
            self.restoreGeometry(geo)
        else:
            self.resize(1200, 800)

        if path:
            QTimer.singleShot(0, lambda: self.open_path(path))
        self.view.setFocus()

    def showEvent(self, e):
        super().showEvent(e)
        set_title_bar_color(self, TITLE_BAR_COLOR, TITLE_TEXT_COLOR)

    # ---- UI construction ------------------------------------------------
    def _action(self, text, slot, shortcuts=(), checkable=False, tip=None):
        a = QAction(text, self)
        a.triggered.connect(slot)
        if shortcuts:
            a.setShortcuts([QKeySequence(s) for s in shortcuts])
        a.setCheckable(checkable)
        if tip:
            a.setToolTip(tip)
        self.addAction(a)             # shortcuts work even when the toolbar is hidden
        return a

    def _build_toolbar(self):
        tb = QToolBar("도구 모음")
        tb.setMovable(False)
        tb.setFloatable(False)
        tb.setContextMenuPolicy(Qt.ContextMenuPolicy.PreventContextMenu)
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, tb)
        self.toolbar = tb

        tb.addAction(self._action("📂 열기", self.open_dialog, ["Ctrl+O"], tip="열기 (Ctrl+O)"))

        self.name_label = QLabel("")
        self.name_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.name_label.setContentsMargins(10, 0, 10, 0)
        tb.addWidget(self.name_label)
        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        tb.addWidget(spacer)

        self.index_label = QLabel("")
        self.index_label.setStyleSheet("color:#9a9a9a;")
        self.index_label.setContentsMargins(6, 0, 6, 0)
        tb.addWidget(self.index_label)
        self.zoom_label = QLabel("")
        self.zoom_label.setStyleSheet("color:#9a9a9a;")
        self.zoom_label.setMinimumWidth(56)
        self.zoom_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        tb.addWidget(self.zoom_label)

        tb.addAction(self._action("⟳ 회전", self.rotate, ["R"], tip="오른쪽으로 90° 회전 (R)"))
        tb.addAction(self._action("⤢ 맞춤", lambda: self.view.fit(True), ["0"],
                                  tip="화면에 맞추기 (0)"))
        self.act_thumbs = self._action("▦ 썸네일", self._toggle_thumbs, ["T"], checkable=True,
                                       tip="썸네일 줄 보이기/숨기기 (T)")
        self.act_thumbs.setChecked(self.settings.value("thumbs", True, type=bool))
        self.thumbs.setVisible(self.act_thumbs.isChecked())
        tb.addAction(self.act_thumbs)
        tb.addAction(self._action("⛶ 전체 화면", self.toggle_fullscreen, ["F11", "F"],
                                  tip="전체 화면 (F11)"))
        tb.addAction(self._action("ⓘ", self.show_about, ["F1"], tip="정보 (F1)"))

    def _build_shortcuts(self):
        self._action("이전", lambda: self.view.animate_nav(-1), ["Left", "PgUp", "Backspace"])
        self._action("다음", lambda: self.view.animate_nav(+1), ["Right", "PgDown", "Space"])
        self._action("처음", lambda: self.go(0), ["Home"])
        self._action("마지막", lambda: self.go(len(self.files) - 1), ["End"])
        self._action("확대", lambda: self.view.zoom_by(1.25), ["+", "=", "Ctrl+="])
        self._action("축소", lambda: self.view.zoom_by(0.8), ["-", "Ctrl+-"])
        self._action("전체 화면 끝내기", self._escape, ["Esc"])

    # ---- opening --------------------------------------------------------
    def open_dialog(self):
        start = self.folder or self.settings.value("last_folder", "")
        pattern = " ".join("*" + e for e in sorted(self.exts))
        path, _ = QFileDialog.getOpenFileName(self, "사진 열기", start,
                                              f"이미지 ({pattern});;모든 파일 (*.*)")
        if path:
            self.open_path(path)

    def open_path(self, path):
        path = os.path.abspath(path)
        if os.path.isdir(path):
            folder, target = path, None
        elif os.path.isfile(path):
            folder, target = os.path.dirname(path), path
        else:
            QMessageBox.warning(self, APP_NAME, f"찾을 수 없습니다:\n{path}")
            return
        try:
            names = [e.name for e in os.scandir(folder)
                     if e.is_file() and os.path.splitext(e.name)[1].lower() in self.exts]
        except OSError as err:
            QMessageBox.warning(self, APP_NAME, f"폴더를 읽을 수 없습니다:\n{err}")
            return
        names.sort(key=natural_key)
        files = [os.path.join(folder, n) for n in names]
        if target and not any(same_path(target, f) for f in files):
            files.append(target)          # unusual extension: still try to open it
        if not files:
            self.view.set_message("이 폴더에는 볼 수 있는 사진이 없습니다")
            return

        self.pool.clear()
        self.thumb_pool.clear()
        self.cache.clear()
        self.pending.clear()
        self.folder = folder
        self.files = files
        self.pos = {f: i for i, f in enumerate(files)}
        self.settings.setValue("last_folder", folder)

        start = 0
        if target:
            start = next(i for i, f in enumerate(files) if same_path(target, f))
        self._fill_thumbs(start)
        self.index = -1
        self.go(start)

    def _fill_thumbs(self, start):
        self.thumbs.clear()
        for f in self.files:
            it = QListWidgetItem(self._thumb_placeholder, "")
            it.setToolTip(os.path.basename(f))
            it.setSizeHint(THUMB_SIZE + QSize(10, 10))
            self.thumbs.addItem(it)
        # load thumbnails starting at the current photo and working outward
        n = len(self.files)
        order = [start]
        for k in range(1, n):
            if start + k < n:
                order.append(start + k)
            if start - k >= 0:
                order.append(start - k)
        for i in order:
            self.thumb_pool.start(ThumbTask(self.files[i], self.signals))

    # ---- navigation -----------------------------------------------------
    def go(self, i):
        if not self.files:
            return
        i = max(0, min(len(self.files) - 1, i))
        self.index = i
        wanted = [i, i + 1, i - 1]
        wanted_paths = {self.files[k] for k in wanted if 0 <= k < len(self.files)}
        for path, task in list(self.pending.items()):      # drop stale queued loads
            if path not in wanted_paths and self.pool.tryTake(task):
                del self.pending[path]
        for prio, k in zip((2, 1, 1), wanted):
            self._request(k, prio)
        self._trim_cache()
        self._push_view(reset=True)
        self._update_ui()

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
        keep = {self.files[k] for k in range(self.index - 2, self.index + 3)
                if 0 <= k < len(self.files)}
        for path in list(self.cache):
            if path not in keep:
                del self.cache[path]

    def _entry(self, i):
        if 0 <= i < len(self.files):
            return self.cache.get(self.files[i])
        return None

    def _rot(self, i):
        if 0 <= i < len(self.files):
            return self.rotations.get(self.files[i], 0)
        return 0

    def _push_view(self, reset):
        i = self.index
        self.view.set_images(
            self._entry(i), self._entry(i - 1), self._entry(i + 1),
            (self._rot(i - 1), self._rot(i), self._rot(i + 1)),
            i > 0, i < len(self.files) - 1,
            os.path.basename(self.files[i]), reset)

    def _update_ui(self):
        name = os.path.basename(self.files[self.index])
        self.name_label.setText(name)
        self.name_label.setToolTip(self.files[self.index])
        self.index_label.setText(f"{self.index + 1} / {len(self.files)}")
        self.setWindowTitle(f"{name} - {APP_NAME}")
        self.thumbs.setCurrentRow(self.index)
        item = self.thumbs.item(self.index)
        if item is not None:
            self.thumbs.scrollToItem(item, QListWidget.ScrollHint.PositionAtCenter)

    # ---- loader callbacks -------------------------------------------------
    def _on_image_loaded(self, path, full, preview):
        self.pending.pop(path, None)
        idx = self.pos.get(path)
        if idx is None or abs(idx - self.index) > 2:
            return
        self.cache[path] = Entry(full, preview)
        if abs(idx - self.index) <= 1:
            self._push_view(reset=False)

    def _on_thumb_loaded(self, path, img):
        idx = self.pos.get(path)
        if idx is None:
            return
        item = self.thumbs.item(idx)
        if item is not None:
            item.setIcon(QIcon(QPixmap.fromImage(img)))

    # ---- actions ----------------------------------------------------------
    def rotate(self):
        if not self.files:
            return
        path = self.files[self.index]
        self.rotations[path] = (self.rotations.get(path, 0) + 90) % 360
        self._push_view(reset=False)

    def _on_zoom(self, pct):
        self.zoom_label.setText(f"{round(pct)}%" if self.files else "")

    def _toggle_thumbs(self):
        show = self.act_thumbs.isChecked()
        self.settings.setValue("thumbs", show)
        if not self.isFullScreen() or self.toolbar.isVisible():
            self.thumbs.setVisible(show)

    def _set_bars(self, visible):
        self.toolbar.setVisible(visible)
        self.thumbs.setVisible(visible and self.act_thumbs.isChecked())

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
        self.view.setFocus()

    def show_about(self):
        import PySide6
        from PySide6.QtCore import qVersion
        QMessageBox.about(
            self, f"{APP_NAME} 정보",
            f"<h3>{APP_NAME} {__version__}</h3>"
            "<p>터치스크린에서 휴대폰처럼 사진을 넘겨 보는 이미지 뷰어</p>"
            f"<p><a href='{HOMEPAGE}'>{HOMEPAGE}</a></p>"
            "<p>Copyright © 2026 sukhwan<br>MIT License</p>"
            "<hr>"
            f"<p>이 프로그램은 Qt {qVersion()} 및 PySide6 {PySide6.__version__}를 "
            "<a href='https://www.gnu.org/licenses/lgpl-3.0.html'>GNU LGPL v3</a>에 따라 "
            "사용합니다. Qt 라이브러리(DLL)는 프로그램 폴더에서 교체할 수 있으며, "
            "소스 코드는 <a href='https://download.qt.io/official_releases/QtForPython/'>"
            "download.qt.io</a>에서 받을 수 있습니다.<br>"
            "그 밖의 라이선스는 프로그램 폴더의 THIRD_PARTY_NOTICES.txt를 참고하세요.</p>")

    def _escape(self):
        if self.isFullScreen():
            self.toggle_fullscreen()

    def _on_tap(self):
        if self.isFullScreen():
            self._set_bars(not self.toolbar.isVisible())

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
        if not self.isFullScreen():
            self.settings.setValue("geometry", self.saveGeometry())
        self.pool.clear()
        self.thumb_pool.clear()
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


STYLE = """
QToolBar { background:#232323; border:none; border-bottom:1px solid #333; padding:4px; spacing:4px; }
QToolBar QToolButton { color:#dddddd; padding:6px 12px; min-height:30px; border-radius:6px; font-size:14px; }
QToolBar QToolButton:hover { background:#333333; }
QToolBar QToolButton:checked { background:#3a3a3a; }
QToolBar QLabel { font-size:14px; }
QListWidget { background:#232323; border:none; border-top:1px solid #333; }
QListWidget::item { border:2px solid transparent; border-radius:4px; }
QListWidget::item:selected { border:2px solid #ffffff; background:transparent; }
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
    app.setStyle("Fusion")
    app.setPalette(dark_palette())
    app.setStyleSheet(STYLE)
    QImageReader.setAllocationLimit(1024)   # MB, allow very large photos

    path = sys.argv[1] if len(sys.argv) > 1 else None
    win = MainWindow(path)
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
