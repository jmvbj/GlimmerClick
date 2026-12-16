from __future__ import annotations

from typing import Callable, List, Optional, Tuple

import cv2
import mss
import numpy as np
from PySide6.QtCore import QPoint, QRect, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPainter, QPen, QScreen
from PySide6.QtWidgets import QWidget

from .win_input import get_cursor_pos


def capture_region_to_file(region: Tuple[int, int, int, int], save_path: str) -> bool:
    x, y, w, h = region
    if w < 4 or h < 4:
        return False
    with mss.mss() as sct:
        raw = sct.grab({"left": int(x), "top": int(y), "width": int(w), "height": int(h)})
        img_bgr = cv2.cvtColor(np.array(raw), cv2.COLOR_BGRA2BGR)
    ok, buf = cv2.imencode(".png", img_bgr)
    if not ok:
        return False
    buf.tofile(save_path)
    return True


class _SingleScreenRegionOverlay(QWidget):
    """单屏全屏遮罩，完美贴合所在显示器的分辨率与 DPI 缩放"""

    def __init__(
        self,
        screen: QScreen,
        prompt: str,
        accent: QColor,
        on_finish: Callable[[Optional[Tuple[int, int, int, int]]], None],
    ):
        super().__init__(None)
        self._screen = screen
        self._prompt = prompt
        self._accent = accent
        self._on_finish = on_finish

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setCursor(Qt.CursorShape.CrossCursor)

        geo = screen.geometry()
        self.setGeometry(geo)
        self.setFixedSize(geo.size())

        self._dragging = False
        self._start_local = QPoint()
        self._end_local = QPoint()
        self._start_phys = (0, 0)
        self._end_phys = (0, 0)

    def show_on_screen(self):
        self.show()
        if self.windowHandle():
            self.windowHandle().setScreen(self._screen)
        geo = self._screen.geometry()
        self.setGeometry(geo)
        self.raise_()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        p.fillRect(self.rect(), QColor(15, 23, 42, 92))

        # 每块屏顶部居中都展示清晰提示条
        p.setFont(QFont("Microsoft YaHei UI", 11, QFont.Weight.DemiBold))
        hint = f"{self._prompt}   |   左键拖拽框选，右键或 ESC 取消"
        fm = p.fontMetrics()
        tw = fm.horizontalAdvance(hint) + 36
        th = 40
        pill = QRect((self.width() - tw) // 2, 32, tw, th)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(24, 24, 27, 215))
        p.drawRoundedRect(pill, 20, 20)
        p.setPen(QColor(255, 255, 255))
        p.drawText(pill, Qt.AlignmentFlag.AlignCenter, hint)

        if self._dragging:
            sel = QRect(self._start_local, self._end_local).normalized()
            p.fillRect(sel, QColor(255, 255, 255, 28))
            p.setPen(QPen(self._accent, 2.5))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(sel)

            pw = abs(self._end_phys[0] - self._start_phys[0])
            ph = abs(self._end_phys[1] - self._start_phys[1])
            size_txt = f"{pw} × {ph}"
            p.setFont(QFont("Microsoft YaHei UI", 9, QFont.Weight.Bold))
            sfm = p.fontMetrics()
            sw = sfm.horizontalAdvance(size_txt) + 18
            sh = 26
            bx = sel.left()
            by = sel.top() - sh - 6 if sel.top() > sh + 10 else sel.bottom() + 6
            badge = QRect(bx, by, sw, sh)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(self._accent)
            p.drawRoundedRect(badge, 6, 6)
            p.setPen(QColor(255, 255, 255))
            p.drawText(badge, Qt.AlignmentFlag.AlignCenter, size_txt)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.RightButton:
            self._on_finish(None)
            return
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self._start_local = event.position().toPoint()
            self._end_local = self._start_local
            self._start_phys = get_cursor_pos()
            self._end_phys = self._start_phys
            self.update()

    def mouseMoveEvent(self, event):
        if self._dragging:
            self._end_local = event.position().toPoint()
            self._end_phys = get_cursor_pos()
            self.update()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self._dragging:
            self._dragging = False
            self._end_phys = get_cursor_pos()
            x1 = min(self._start_phys[0], self._end_phys[0])
            y1 = min(self._start_phys[1], self._end_phys[1])
            w = abs(self._end_phys[0] - self._start_phys[0])
            h = abs(self._end_phys[1] - self._start_phys[1])
            if w >= 5 and h >= 5:
                self._on_finish((x1, y1, w, h))
            else:
                self._on_finish(None)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self._on_finish(None)


class RegionOverlay:
    """多显示器独立遮罩协调器：每块屏各自独立全屏，彻底兼容不同分辨率与异构 DPI"""

    def __init__(
        self,
        prompt: str,
        accent_hex: str,
        on_done: Callable[[Optional[Tuple[int, int, int, int]]], None],
    ):
        self._on_done = on_done
        self._finished = False
        self._windows: List[_SingleScreenRegionOverlay] = []
        accent = QColor(accent_hex)
        for screen in QGuiApplication.screens():
            w = _SingleScreenRegionOverlay(screen, prompt, accent, self._handle_finish)
            self._windows.append(w)

    def show(self):
        for w in self._windows:
            w.show_on_screen()
        if self._windows:
            self._windows[0].activateWindow()
            self._windows[0].setFocus()

    def _handle_finish(self, result: Optional[Tuple[int, int, int, int]]):
        if self._finished:
            return
        self._finished = True
        for w in self._windows:
            w.hide()
            w.deleteLater()
        self._windows.clear()
        QTimer.singleShot(90, lambda: self._on_done(result))


class _SingleScreenPointOverlay(QWidget):
    """单屏十字坐标拾取遮罩"""

    def __init__(
        self,
        screen: QScreen,
        on_finish: Callable[[Optional[Tuple[int, int]]], None],
    ):
        super().__init__(None)
        self._screen = screen
        self._on_finish = on_finish
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setMouseTracking(True)

        geo = screen.geometry()
        self.setGeometry(geo)
        self.setFixedSize(geo.size())

        self._hovering = False
        self._mouse_local = QPoint(0, 0)
        self._mouse_phys = get_cursor_pos()

    def show_on_screen(self):
        self.show()
        if self.windowHandle():
            self.windowHandle().setScreen(self._screen)
        self.setGeometry(self._screen.geometry())
        self.raise_()

    def enterEvent(self, event):
        self._hovering = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hovering = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor(15, 23, 42, 65))

        if self._hovering:
            p.setPen(QPen(QColor(56, 189, 248, 210), 1.5, Qt.PenStyle.DashLine))
            mx, my = self._mouse_local.x(), self._mouse_local.y()
            p.drawLine(mx, 0, mx, self.height())
            p.drawLine(0, my, self.width(), my)

            txt = f"左键拾取坐标 {self._mouse_phys[0]}, {self._mouse_phys[1]}  |  右键或 ESC 取消"
            p.setFont(QFont("Microsoft YaHei UI", 10, QFont.Weight.DemiBold))
            fm = p.fontMetrics()
            tw = fm.horizontalAdvance(txt) + 24
            bx = mx + 14 if mx + 14 + tw < self.width() else mx - tw - 14
            by = my + 14 if my + 44 < self.height() else my - 44
            badge = QRect(bx, by, tw, 30)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(15, 23, 42, 220))
            p.drawRoundedRect(badge, 8, 8)
            p.setPen(QColor(255, 255, 255))
            p.drawText(badge, Qt.AlignmentFlag.AlignCenter, txt)

    def mouseMoveEvent(self, event):
        self._hovering = True
        self._mouse_local = event.position().toPoint()
        self._mouse_phys = get_cursor_pos()
        self.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.RightButton:
            self._on_finish(None)
        elif event.button() == Qt.MouseButton.LeftButton:
            self._on_finish(get_cursor_pos())

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self._on_finish(None)


class PointPickerOverlay:
    """多显示器坐标拾取协调器"""

    def __init__(self, on_done: Callable[[Optional[Tuple[int, int]]], None]):
        self._on_done = on_done
        self._finished = False
        self._windows: List[_SingleScreenPointOverlay] = []
        for screen in QGuiApplication.screens():
            self._windows.append(_SingleScreenPointOverlay(screen, self._handle_finish))

    def show(self):
        for w in self._windows:
            w.show_on_screen()
        if self._windows:
            self._windows[0].activateWindow()
            self._windows[0].setFocus()

    def _handle_finish(self, pt: Optional[Tuple[int, int]]):
        if self._finished:
            return
        self._finished = True
        for w in self._windows:
            w.hide()
            w.deleteLater()
        self._windows.clear()
        QTimer.singleShot(60, lambda: self._on_done(pt))
