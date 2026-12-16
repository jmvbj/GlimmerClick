import json
import os
import sys
import threading
import time

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
for p in (os.path.join(BASE_DIR, "libs"), r"D:\1谷歌cli\pylibs"):
    if os.path.isdir(p) and p not in sys.path:
        sys.path.insert(0, p)

import cv2
import mss
import numpy as np
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QApplication,
    QCheckBox,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from app.overlay import RegionOverlay, capture_region_to_file
from app.win_input import click_at, enable_dpi_awareness


CONFIG_PATH = os.path.join(BASE_DIR, "config.json")
TEMPLATE_PATH = os.path.join(BASE_DIR, "template.png")
ICON_PATH = os.path.join(BASE_DIR, "assets", "app_icon.png")

LIGHT_QSS = """
QWidget#root {
    background-color: #F8FAFC;
    font-family: "Microsoft YaHei UI";
    font-size: 12px;
    color: #0F172A;
}
QFrame#card {
    background-color: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 10px;
}
QPushButton {
    background-color: #FFFFFF;
    border: 1px solid #CBD5E1;
    border-radius: 7px;
    padding: 5px 10px;
    color: #1E293B;
}
QPushButton:hover {
    background-color: #F1F5F9;
    border-color: #94A3B8;
}
QPushButton#primaryBtn {
    background-color: #2563EB;
    border: none;
    border-radius: 9px;
    color: #FFFFFF;
    font-weight: 600;
    font-size: 13px;
    padding: 8px 14px;
}
QPushButton#primaryBtn:hover {
    background-color: #1D4ED8;
}
QPushButton#stopBtn {
    background-color: #EF4444;
    border: none;
    border-radius: 9px;
    color: #FFFFFF;
    font-weight: 600;
    font-size: 13px;
    padding: 8px 14px;
}
QPushButton#stopBtn:hover {
    background-color: #DC2626;
}
QDoubleSpinBox {
    background-color: #FFFFFF;
    border: 1px solid #CBD5E1;
    border-radius: 6px;
    padding: 2px 6px;
    min-height: 22px;
}
QLabel#muted {
    color: #64748B;
    font-size: 11px;
}
QLabel#preview {
    background-color: #F8FAFC;
    border: 1px dashed #CBD5E1;
    border-radius: 6px;
    color: #94A3B8;
    font-size: 11px;
}
"""


class LiteAutoClicker(QWidget):
    status_updated = Signal(str)

    def __init__(self):
        super().__init__()
        self.setObjectName("root")
        self.setWindowTitle("微光点击 · 极简版")
        if os.path.isfile(ICON_PATH):
            self.setWindowIcon(QIcon(ICON_PATH))
        self.setFixedWidth(316)

        self.region = None
        self.template_bgr = None
        self.running = False
        self.click_count = 0
        self._overlay = None

        self._build_ui()
        self.setStyleSheet(LIGHT_QSS)
        self.status_updated.connect(self.status_lbl.setText)

        self._load_config()
        self._apply_topmost()
        self.adjustSize()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)

        # 1. 监控区域卡
        c1 = QFrame()
        c1.setObjectName("card")
        l1 = QHBoxLayout(c1)
        l1.setContentsMargins(10, 8, 10, 8)
        l1.setSpacing(8)
        v1 = QVBoxLayout()
        v1.setSpacing(2)
        t1 = QLabel("监控区域")
        t1.setStyleSheet("font-weight: 600;")
        self.region_lbl = QLabel("未框选")
        self.region_lbl.setObjectName("muted")
        v1.addWidget(t1)
        v1.addWidget(self.region_lbl)
        l1.addLayout(v1, 1)
        btn_reg = QPushButton("框选区域")
        btn_reg.clicked.connect(self.select_region)
        l1.addWidget(btn_reg)
        root.addWidget(c1)

        # 2. 触发特征卡
        c2 = QFrame()
        c2.setObjectName("card")
        l2 = QHBoxLayout(c2)
        l2.setContentsMargins(10, 8, 10, 8)
        l2.setSpacing(8)
        self.preview_lbl = QLabel("未截图")
        self.preview_lbl.setObjectName("preview")
        self.preview_lbl.setFixedSize(76, 44)
        self.preview_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        l2.addWidget(self.preview_lbl)

        v2 = QVBoxLayout()
        v2.setSpacing(2)
        t2 = QLabel("点击特征")
        t2.setStyleSheet("font-weight: 600;")
        self.tpl_lbl = QLabel("识别后点中心")
        self.tpl_lbl.setObjectName("muted")
        v2.addWidget(t2)
        v2.addWidget(self.tpl_lbl)
        l2.addLayout(v2, 1)

        btn_tpl = QPushButton("截取特征")
        btn_tpl.clicked.connect(self.select_template)
        l2.addWidget(btn_tpl)
        root.addWidget(c2)

        # 3. 精简参数卡
        c3 = QFrame()
        c3.setObjectName("card")
        l3 = QVBoxLayout(c3)
        l3.setContentsMargins(10, 8, 10, 8)
        l3.setSpacing(7)

        r_sim = QHBoxLayout()
        r_sim.setSpacing(6)
        r_sim.addWidget(QLabel("相似度"))
        self.thresh_slider = QSlider(Qt.Orientation.Horizontal)
        self.thresh_slider.setRange(50, 99)
        self.thresh_slider.setValue(85)
        self.thresh_val = QLabel("0.85")
        self.thresh_val.setFixedWidth(30)
        self.thresh_slider.valueChanged.connect(lambda v: self.thresh_val.setText(f"{v/100:.2f}"))
        r_sim.addWidget(self.thresh_slider, 1)
        r_sim.addWidget(self.thresh_val)
        l3.addLayout(r_sim)

        r_time = QHBoxLayout()
        r_time.setSpacing(6)
        r_time.addWidget(QLabel("间隔"))
        self.interval_spin = QDoubleSpinBox()
        self.interval_spin.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        self.interval_spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.interval_spin.setRange(0.1, 30.0)
        self.interval_spin.setSingleStep(0.1)
        self.interval_spin.setDecimals(1)
        self.interval_spin.setSuffix(" 秒")
        self.interval_spin.setValue(0.5)
        self.interval_spin.setFixedWidth(72)
        self.interval_spin.setToolTip("鼠标滚轮滑动或直接输入调整")
        r_time.addWidget(self.interval_spin)

        r_time.addSpacing(8)
        r_time.addWidget(QLabel("点完停"))
        self.cooldown_spin = QDoubleSpinBox()
        self.cooldown_spin.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        self.cooldown_spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.cooldown_spin.setRange(0.0, 60.0)
        self.cooldown_spin.setSingleStep(0.5)
        self.cooldown_spin.setDecimals(1)
        self.cooldown_spin.setSuffix(" 秒")
        self.cooldown_spin.setValue(1.5)
        self.cooldown_spin.setFixedWidth(72)
        self.cooldown_spin.setToolTip("鼠标滚轮滑动或直接输入调整")
        r_time.addWidget(self.cooldown_spin)
        r_time.addStretch()
        l3.addLayout(r_time)

        r_opt = QHBoxLayout()
        r_opt.setSpacing(12)
        self.restore_cb = QCheckBox("点完鼠标归位")
        self.restore_cb.setChecked(True)
        self.topmost_cb = QCheckBox("窗口置顶")
        self.topmost_cb.setChecked(True)
        self.topmost_cb.stateChanged.connect(self._apply_topmost)
        r_opt.addWidget(self.restore_cb)
        r_opt.addStretch()
        r_opt.addWidget(self.topmost_cb)
        l3.addLayout(r_opt)

        root.addWidget(c3)

        # 4. 开始/停止按钮与状态栏
        self.toggle_btn = QPushButton("开始监控")
        self.toggle_btn.setObjectName("primaryBtn")
        self.toggle_btn.clicked.connect(self.toggle_monitor)
        root.addWidget(self.toggle_btn)

        self.status_lbl = QLabel("待机  ·  匹配度 --  ·  已点 0 次")
        self.status_lbl.setObjectName("muted")
        self.status_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(self.status_lbl)

    def _apply_topmost(self):
        was_visible = self.isVisible()
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, self.topmost_cb.isChecked())
        if was_visible:
            self.show()

    def _with_hidden(self, fn):
        if self.running:
            self.stop_monitor()
        self.hide()
        QTimer.singleShot(130, fn)

    def _restore(self):
        self.show()
        self.activateWindow()
        self.raise_()

    def select_region(self):
        def _launch():
            self._overlay = RegionOverlay("框选要监控的窗口区域", "#10B981", self._on_region_done)
            self._overlay.show()

        self._with_hidden(_launch)

    def _on_region_done(self, rect):
        if rect:
            self.region = list(rect)
            x, y, w, h = rect
            self.region_lbl.setText(f"{x}, {y}  尺寸 {w}×{h}")
            self._save_config()
        self._restore()

    def select_template(self):
        def _launch():
            self._overlay = RegionOverlay("框选要自动点击的特征图案", "#F43F5E", self._on_template_done)
            self._overlay.show()

        self._with_hidden(_launch)

    def _on_template_done(self, rect):
        if rect:
            if capture_region_to_file(rect, TEMPLATE_PATH):
                self._load_template()
                self._save_config()
        self._restore()

    def _load_template(self):
        if not os.path.isfile(TEMPLATE_PATH):
            return
        buf = np.fromfile(TEMPLATE_PATH, dtype=np.uint8)
        img = cv2.imdecode(buf, cv2.IMREAD_COLOR)
        if img is None:
            return
        self.template_bgr = img
        h, w = img.shape[:2]
        self.tpl_lbl.setText(f"已截取 {w}×{h}")
        pix = QPixmap(TEMPLATE_PATH)
        if not pix.isNull():
            self.preview_lbl.setPixmap(
                pix.scaled(72, 40, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            )
            self.preview_lbl.setText("")

    def toggle_monitor(self):
        if self.running:
            self.stop_monitor()
        else:
            self.start_monitor()

    def start_monitor(self):
        if not self.region:
            QMessageBox.warning(self, "提示", "请先点击【框选区域】画出监控范围。")
            return
        if self.template_bgr is None:
            QMessageBox.warning(self, "提示", "请先点击【截取特征】框选要点击的图案。")
            return
        _, _, rw, rh = self.region
        th, tw = self.template_bgr.shape[:2]
        if tw > rw or th > rh:
            QMessageBox.warning(self, "提示", "特征图比监控区域更大，请重新框选更大的监控区域。")
            return

        self._save_config()
        self.running = True
        self.toggle_btn.setText("停止监控")
        self.toggle_btn.setObjectName("stopBtn")
        self.setStyleSheet(LIGHT_QSS)
        threading.Thread(target=self._loop, daemon=True).start()

    def stop_monitor(self):
        self.running = False
        self.toggle_btn.setText("开始监控")
        self.toggle_btn.setObjectName("primaryBtn")
        self.setStyleSheet(LIGHT_QSS)
        self.status_updated.emit(f"已停止  ·  已点 {self.click_count} 次")

    def _loop(self):
        rx, ry, rw, rh = self.region
        tpl = self.template_bgr
        th, tw = tpl.shape[:2]
        mon = {"left": rx, "top": ry, "width": rw, "height": rh}

        with mss.mss() as sct:
            while self.running:
                try:
                    raw = sct.grab(mon)
                    frame = cv2.cvtColor(np.array(raw), cv2.COLOR_BGRA2BGR)
                    res = cv2.matchTemplate(frame, tpl, cv2.TM_CCOEFF_NORMED)
                    _, max_val, _, max_loc = cv2.minMaxLoc(res)

                    threshold = self.thresh_slider.value() / 100.0
                    if max_val >= threshold:
                        cx = rx + max_loc[0] + tw // 2
                        cy = ry + max_loc[1] + th // 2
                        click_at(cx, cy, button="left", restore_cursor=self.restore_cb.isChecked())
                        self.click_count += 1
                        self.status_updated.emit(
                            f"命中点击 {cx}, {cy}  ·  匹配度 {max_val:.2f}  ·  已点 {self.click_count} 次"
                        )
                        cd = max(0.0, float(self.cooldown_spin.value()))
                        end_t = time.time() + cd
                        while self.running and time.time() < end_t:
                            time.sleep(0.05)
                    else:
                        self.status_updated.emit(
                            f"监控中  ·  匹配度 {max_val:.2f}  ·  已点 {self.click_count} 次"
                        )
                        iv = max(0.1, float(self.interval_spin.value()))
                        end_t = time.time() + iv
                        while self.running and time.time() < end_t:
                            time.sleep(0.05)
                except Exception as e:
                    self.status_updated.emit(f"异常：{e}")
                    time.sleep(1.0)

    def _save_config(self):
        data = {
            "region": self.region,
            "threshold": round(self.thresh_slider.value() / 100.0, 2),
            "interval": round(float(self.interval_spin.value()), 2),
            "cooldown": round(float(self.cooldown_spin.value()), 2),
            "restore_cursor": self.restore_cb.isChecked(),
            "topmost": self.topmost_cb.isChecked(),
        }
        try:
            with open(CONFIG_PATH, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    def _load_config(self):
        if os.path.isfile(CONFIG_PATH):
            try:
                with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                    d = json.load(f)
                if d.get("region") and len(d["region"]) == 4:
                    self.region = [int(v) for v in d["region"]]
                    x, y, w, h = self.region
                    self.region_lbl.setText(f"{x}, {y}  尺寸 {w}×{h}")
                if "threshold" in d:
                    v = int(round(float(d["threshold"]) * 100))
                    self.thresh_slider.setValue(max(50, min(99, v)))
                if "interval" in d:
                    self.interval_spin.setValue(float(d["interval"]))
                if "cooldown" in d:
                    self.cooldown_spin.setValue(float(d["cooldown"]))
                if "restore_cursor" in d:
                    self.restore_cb.setChecked(bool(d["restore_cursor"]))
                if "topmost" in d:
                    self.topmost_cb.setChecked(bool(d["topmost"]))
            except Exception:
                pass
        self._load_template()

    def closeEvent(self, event):
        self.running = False
        self._save_config()
        super().closeEvent(event)


def main():
    enable_dpi_awareness()
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    win = LiteAutoClicker()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
