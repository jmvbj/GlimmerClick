from __future__ import annotations

from typing import List

from PySide6.QtCore import Qt, Signal
from qfluentwidgets import PushButton


QT_KEY_TO_NAME = {
    Qt.Key.Key_Return: "Enter",
    Qt.Key.Key_Enter: "Enter",
    Qt.Key.Key_Escape: "Esc",
    Qt.Key.Key_Space: "Space",
    Qt.Key.Key_Tab: "Tab",
    Qt.Key.Key_Backspace: "Backspace",
    Qt.Key.Key_Delete: "Delete",
    Qt.Key.Key_Insert: "Insert",
    Qt.Key.Key_Home: "Home",
    Qt.Key.Key_End: "End",
    Qt.Key.Key_PageUp: "PageUp",
    Qt.Key.Key_PageDown: "PageDown",
    Qt.Key.Key_Up: "Up",
    Qt.Key.Key_Down: "Down",
    Qt.Key.Key_Left: "Left",
    Qt.Key.Key_Right: "Right",
    Qt.Key.Key_CapsLock: "CapsLock",
    Qt.Key.Key_Print: "PrintScreen",
    Qt.Key.Key_Minus: "-",
    Qt.Key.Key_Equal: "=",
    Qt.Key.Key_BracketLeft: "[",
    Qt.Key.Key_BracketRight: "]",
    Qt.Key.Key_Backslash: "\\",
    Qt.Key.Key_Semicolon: ";",
    Qt.Key.Key_Apostrophe: "'",
    Qt.Key.Key_Comma: ",",
    Qt.Key.Key_Period: ".",
    Qt.Key.Key_Slash: "/",
    Qt.Key.Key_QuoteLeft: "`",
}

for _i in range(1, 13):
    QT_KEY_TO_NAME[getattr(Qt.Key, f"Key_F{_i}")] = f"F{_i}"
for _c in range(ord("A"), ord("Z") + 1):
    QT_KEY_TO_NAME[getattr(Qt.Key, f"Key_{chr(_c)}")] = chr(_c)
for _d in range(ord("0"), ord("9") + 1):
    QT_KEY_TO_NAME[getattr(Qt.Key, f"Key_{chr(_d)}")] = chr(_d)

MODIFIER_KEYS = {
    Qt.Key.Key_Control,
    Qt.Key.Key_Shift,
    Qt.Key.Key_Alt,
    Qt.Key.Key_Meta,
}


class HotkeyRecorderButton(PushButton):
    """点击进入录制模式，支持捕获任意自定义单键或组合快捷键"""

    keys_changed = Signal(list)

    def __init__(self, keys: List[str] | None = None, parent=None):
        super().__init__(parent)
        self._keys: List[str] = list(keys) if keys else []
        self._recording = False
        self.setCheckable(True)
        self.clicked.connect(self._toggle_record)
        self._refresh_text()

    def keys(self) -> List[str]:
        return list(self._keys)

    def set_keys(self, keys: List[str]):
        self._keys = list(keys)
        self._recording = False
        self.setChecked(False)
        self._refresh_text()

    def _toggle_record(self):
        self._recording = not self._recording
        self.setChecked(self._recording)
        if self._recording:
            self.setText("请按下按键，右键取消")
            self.setFocus()
        else:
            self._refresh_text()

    def _refresh_text(self):
        if self._keys:
            self.setText(" + ".join(self._keys))
        else:
            self.setText("点击录制按键")

    def mousePressEvent(self, event):
        if self._recording and event.button() == Qt.MouseButton.RightButton:
            self._recording = False
            self.setChecked(False)
            self._refresh_text()
            return
        super().mousePressEvent(event)

    def focusOutEvent(self, event):
        if self._recording:
            self._recording = False
            self.setChecked(False)
            self._refresh_text()
        super().focusOutEvent(event)

    def keyPressEvent(self, event):
        if not self._recording:
            super().keyPressEvent(event)
            return

        key = Qt.Key(event.key())
        if key in MODIFIER_KEYS:
            return

        name = QT_KEY_TO_NAME.get(key)
        if not name:
            return

        mods = event.modifiers()
        result: List[str] = []
        if mods & Qt.KeyboardModifier.ControlModifier:
            result.append("Ctrl")
        if mods & Qt.KeyboardModifier.AltModifier:
            result.append("Alt")
        if mods & Qt.KeyboardModifier.ShiftModifier:
            result.append("Shift")
        if mods & Qt.KeyboardModifier.MetaModifier:
            result.append("Win")
        result.append(name)

        self._keys = result
        self._recording = False
        self.setChecked(False)
        self._refresh_text()
        self.keys_changed.emit(self._keys)
