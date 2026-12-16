from __future__ import annotations

import copy
import ctypes
from ctypes import wintypes
from datetime import datetime
from typing import Dict, List, Optional

from PySide6.QtCore import QAbstractNativeEventFilter, QPoint, Qt, Signal
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    BodyLabel,
    CaptionLabel,
    CardWidget,
    ComboBox,
    FluentIcon,
    FluentWindow,
    InfoBar,
    InfoBarPosition,
    NavigationItemPosition,
    PlainTextEdit,
    PrimaryPushButton,
    PushButton,
    ScrollArea,
    StrongBodyLabel,
    SubtitleLabel,
    SwitchButton,
    Theme,
    TransparentToolButton,
    setTheme,
    setThemeColor,
)

from .engine import AutomationEngine
from .key_recorder import HotkeyRecorderButton
from .models import (
    AppSettings,
    Rule,
    create_default_rule,
    load_rules,
    load_settings,
    new_id,
    save_rules,
    save_settings,
)
from .ui_editor import RuleEditorPage
from .win_input import parse_hotkey_for_register, user32


WM_HOTKEY = 0x0312
HOTKEY_ID = 1001


def build_app_icon() -> QIcon:
    """加载高清渐变玻璃风应用图标（兼容源码运行与 PyInstaller 打包态）"""
    import os
    import sys

    candidates = []
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
        candidates.append(os.path.join(meipass, "assets", "app_icon.png"))
        candidates.append(os.path.join(os.path.dirname(sys.executable), "assets", "app_icon.png"))
    else:
        base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        candidates.append(os.path.join(base, "assets", "app_icon.png"))

    for path in candidates:
        if os.path.isfile(path):
            return QIcon(path)

    pix = QPixmap(64, 64)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#2563EB"))
    p.drawRoundedRect(4, 4, 56, 56, 16, 16)
    p.end()
    return QIcon(pix)


class GlobalHotkeyFilter(QAbstractNativeEventFilter):
    def __init__(self, on_trigger):
        super().__init__()
        self._on_trigger = on_trigger

    def nativeEventFilter(self, event_type, message):
        if event_type == b"windows_generic_MSG":
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == WM_HOTKEY and msg.wParam == HOTKEY_ID:
                self._on_trigger()
                return True, 0
        return False, 0


class MiniOverlayWindow(QWidget):
    """极简缩小悬浮窗：仅显示运行规则、已点击次数、启停与还原按钮，极少遮挡屏幕"""

    toggle_run_requested = Signal()
    restore_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(None)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedWidth(248)

        self._drag_offset: Optional[QPoint] = None
        self._is_dark = False
        self._rule_counts: Dict[str, int] = {}
        self._rules: List[Rule] = []
        self._running = False

        outer = QVBoxLayout(self)
        outer.setContentsMargins(6, 6, 6, 6)

        self.panel = QFrame(self)
        self.panel.setObjectName("miniPanel")
        play = QVBoxLayout(self.panel)
        play.setContentsMargins(12, 10, 10, 10)
        play.setSpacing(6)

        # 顶行：状态点 + 标题 + 启停 + 还原
        top = QHBoxLayout()
        top.setSpacing(6)

        self.dot = QLabel("●")
        self.dot.setFixedWidth(12)
        top.addWidget(self.dot)

        self.header_lbl = QLabel("待机中")
        self.header_lbl.setStyleSheet("font-weight: 600; font-size: 12px;")
        top.addWidget(self.header_lbl, 1)

        self.toggle_btn = TransparentToolButton(FluentIcon.PLAY)
        self.toggle_btn.setFixedSize(26, 26)
        self.toggle_btn.setToolTip("启动或停止监控")
        self.toggle_btn.clicked.connect(self.toggle_run_requested.emit)
        top.addWidget(self.toggle_btn)

        self.restore_btn = TransparentToolButton(FluentIcon.FULL_SCREEN)
        self.restore_btn.setFixedSize(26, 26)
        self.restore_btn.setToolTip("还原主窗口")
        self.restore_btn.clicked.connect(self.restore_requested.emit)
        top.addWidget(self.restore_btn)
        play.addLayout(top)

        # 规则与点击次数精简列表
        self.rows_layout = QVBoxLayout()
        self.rows_layout.setSpacing(3)
        play.addLayout(self.rows_layout)

        outer.addWidget(self.panel)
        self.apply_theme(False)

    def apply_theme(self, is_dark: bool):
        self._is_dark = is_dark
        if is_dark:
            self.panel.setStyleSheet(
                """
                QFrame#miniPanel {
                    background-color: rgba(24, 28, 38, 215);
                    border: 1px solid rgba(255, 255, 255, 36);
                    border-radius: 12px;
                }
                QLabel { color: #F1F5F9; background: transparent; }
                """
            )
        else:
            self.panel.setStyleSheet(
                """
                QFrame#miniPanel {
                    background-color: rgba(255, 255, 255, 224);
                    border: 1px solid rgba(15, 23, 42, 28);
                    border-radius: 12px;
                }
                QLabel { color: #0F172A; background: transparent; }
                """
            )
        self._refresh_view()

    def sync_state(self, running: bool, rules: List[Rule], counts: Dict[str, int]):
        self._running = running
        self._rules = [r for r in rules if r.enabled]
        self._rule_counts = dict(counts)
        self._refresh_view()

    def update_count(self, rule_id: str, count: int):
        self._rule_counts[rule_id] = count
        self._refresh_view()

    def _refresh_view(self):
        if self._running:
            self.dot.setStyleSheet("color: #10B981; font-size: 11px; background: transparent;")
            self.header_lbl.setText("运行中")
            self.toggle_btn.setIcon(FluentIcon.PAUSE)
        else:
            self.dot.setStyleSheet("color: #94A3B8; font-size: 11px; background: transparent;")
            self.header_lbl.setText("待机中")
            self.toggle_btn.setIcon(FluentIcon.PLAY)

        while self.rows_layout.count():
            it = self.rows_layout.takeAt(0)
            if it.widget():
                it.widget().deleteLater()

        sub_color = "#CBD5E1" if self._is_dark else "#475569"
        if not self._rules:
            lbl = QLabel("暂无启用规则")
            lbl.setStyleSheet(f"color: {sub_color}; font-size: 11px; background: transparent;")
            self.rows_layout.addWidget(lbl)
        else:
            for r in self._rules[:5]:
                cnt = self._rule_counts.get(r.id, 0)
                row = QWidget()
                row.setStyleSheet("background: transparent;")
                rl = QHBoxLayout(row)
                rl.setContentsMargins(0, 0, 0, 0)
                rl.setSpacing(6)
                n_lbl = QLabel(r.name)
                n_lbl.setStyleSheet(f"color: {sub_color}; font-size: 11px; background: transparent;")
                c_lbl = QLabel(f"已点 {cnt} 次")
                c_lbl.setStyleSheet("color: #2563EB; font-size: 11px; font-weight: 600; background: transparent;")
                rl.addWidget(n_lbl, 1)
                rl.addWidget(c_lbl)
                self.rows_layout.addWidget(row)
            if len(self._rules) > 5:
                more = QLabel(f"其余 {len(self._rules) - 5} 条规则运行中")
                more.setStyleSheet(f"color: {sub_color}; font-size: 10px; background: transparent;")
                self.rows_layout.addWidget(more)

        self.adjustSize()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event):
        if self._drag_offset is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            self.move(event.globalPosition().toPoint() - self._drag_offset)

    def mouseReleaseEvent(self, _event):
        self._drag_offset = None

    def mouseDoubleClickEvent(self, _event):
        self.restore_requested.emit()


class DashboardPage(QWidget):
    """任务总览页：清爽卡片式规则列表"""

    toggle_run_requested = Signal()
    mini_mode_requested = Signal()
    new_rule_requested = Signal()
    edit_rule_requested = Signal(str)
    duplicate_rule_requested = Signal(str)
    delete_rule_requested = Signal(str)
    rule_toggled = Signal(str, bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("dashboard_page")
        self._status_labels: Dict[str, CaptionLabel] = {}
        self._switches: Dict[str, SwitchButton] = {}

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 18)
        lay.setSpacing(16)

        # 顶部控制卡
        hero = CardWidget(self)
        hero.setBorderRadius(14)
        hlay = QHBoxLayout(hero)
        hlay.setContentsMargins(20, 16, 20, 16)
        hlay.setSpacing(14)

        left = QVBoxLayout()
        left.setSpacing(4)
        self.hero_title = SubtitleLabel("待机中")
        self.hero_sub = CaptionLabel("点击右侧【开始监控】或按下全局热键启动自动化")
        left.addWidget(self.hero_title)
        left.addWidget(self.hero_sub)
        hlay.addLayout(left, 1)

        self.mini_btn = PushButton(FluentIcon.MINIMIZE, "缩小悬浮")
        self.mini_btn.setToolTip("切换为极简小窗，仅显示运行规则与点击次数，不挡屏幕")
        self.mini_btn.clicked.connect(self.mini_mode_requested.emit)
        hlay.addWidget(self.mini_btn)

        self.new_btn = PushButton(FluentIcon.ADD, "新建规则")
        self.new_btn.clicked.connect(self.new_rule_requested.emit)
        hlay.addWidget(self.new_btn)

        self.run_btn = PrimaryPushButton(FluentIcon.PLAY, "开始监控")
        self.run_btn.setFixedWidth(132)
        self.run_btn.clicked.connect(self.toggle_run_requested.emit)
        hlay.addWidget(self.run_btn)
        lay.addWidget(hero)

        # 规则卡片滚动列表
        self.scroll = ScrollArea(self)
        self.scroll.setWidgetResizable(True)
        self.scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        self.list_container = QWidget()
        self.list_container.setStyleSheet("background: transparent;")
        self.list_layout = QVBoxLayout(self.list_container)
        self.list_layout.setContentsMargins(2, 2, 10, 20)
        self.list_layout.setSpacing(12)
        self.scroll.setWidget(self.list_container)
        lay.addWidget(self.scroll, 1)

    def set_running_state(self, running: bool, enabled_count: int, hotkey_text: str):
        if running:
            self.hero_title.setText("正在后台监控中")
            self.hero_sub.setText(f"当前运行 {enabled_count} 条规则  ·  按 {hotkey_text} 可随时停止")
            self.run_btn.setText("停止监控")
            self.run_btn.setIcon(FluentIcon.PAUSE)
        else:
            self.hero_title.setText("待机中")
            self.hero_sub.setText(f"已启用 {enabled_count} 条规则  ·  按 {hotkey_text} 可随时启动")
            self.run_btn.setText("开始监控")
            self.run_btn.setIcon(FluentIcon.PLAY)

    def refresh_rules(self, rules: List[Rule]):
        self._status_labels.clear()
        self._switches.clear()
        while self.list_layout.count():
            it = self.list_layout.takeAt(0)
            if it.widget():
                it.widget().deleteLater()

        if not rules:
            empty = CardWidget(self.list_container)
            empty.setBorderRadius(14)
            elay = QVBoxLayout(empty)
            elay.setContentsMargins(28, 42, 28, 42)
            elay.setSpacing(12)
            elay.setAlignment(Qt.AlignmentFlag.AlignCenter)
            elay.addWidget(SubtitleLabel("还没有自动化规则"), alignment=Qt.AlignmentFlag.AlignCenter)
            elay.addWidget(
                CaptionLabel("支持多组元素自由组合条件与多步点击按键动作链"),
                alignment=Qt.AlignmentFlag.AlignCenter,
            )
            btn = PrimaryPushButton(FluentIcon.ADD, "创建第一条规则")
            btn.clicked.connect(self.new_rule_requested.emit)
            elay.addWidget(btn, alignment=Qt.AlignmentFlag.AlignCenter)
            self.list_layout.addWidget(empty)
            self.list_layout.addStretch()
            return

        for rule in rules:
            card = CardWidget(self.list_container)
            card.setBorderRadius(12)
            clay = QHBoxLayout(card)
            clay.setContentsMargins(18, 14, 16, 14)
            clay.setSpacing(14)

            sw = SwitchButton()
            sw.setChecked(rule.enabled)
            sw.setOnText("")
            sw.setOffText("")
            sw.checkedChanged.connect(lambda checked, rid=rule.id: self.rule_toggled.emit(rid, checked))
            self._switches[rule.id] = sw
            clay.addWidget(sw)

            info = QVBoxLayout()
            info.setSpacing(4)
            info.addWidget(StrongBodyLabel(rule.name))

            n_items = len(rule.all_condition_items())
            mode_txt = "持续监控" if rule.continuous else f"执行 {rule.max_runs} 次"
            reg_txt = f"监控区域 {rule.region[2]}×{rule.region[3]}" if rule.region else "未设监控区域"
            meta = f"{reg_txt}  ·  {n_items} 个条件  ·  {len(rule.actions)} 步动作  ·  {mode_txt}"
            info.addWidget(CaptionLabel(meta))

            st_lbl = CaptionLabel("状态：待机")
            self._status_labels[rule.id] = st_lbl
            info.addWidget(st_lbl)
            clay.addLayout(info, 1)

            edit_btn = PushButton(FluentIcon.EDIT, "编辑")
            edit_btn.clicked.connect(lambda _c=False, rid=rule.id: self.edit_rule_requested.emit(rid))
            clay.addWidget(edit_btn)

            dup_btn = TransparentToolButton(FluentIcon.COPY)
            dup_btn.setToolTip("复制规则")
            dup_btn.clicked.connect(lambda _c=False, rid=rule.id: self.duplicate_rule_requested.emit(rid))
            clay.addWidget(dup_btn)

            del_btn = TransparentToolButton(FluentIcon.DELETE)
            del_btn.setToolTip("删除规则")
            del_btn.clicked.connect(lambda _c=False, rid=rule.id: self.delete_rule_requested.emit(rid))
            clay.addWidget(del_btn)

            self.list_layout.addWidget(card)

        self.list_layout.addStretch()

    def update_rule_status(self, rule_id: str, status_text: str, score: float, count: int):
        lbl = self._status_labels.get(rule_id)
        if lbl:
            lbl.setText(f"状态：{status_text}  ·  当前最高匹配度 {score:.2f}  ·  已执行 {count} 次")


class LogPage(QWidget):
    """运行日志页"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("log_page")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 18)
        lay.setSpacing(12)

        top = QHBoxLayout()
        top.addWidget(SubtitleLabel("运行日志"))
        top.addStretch()
        clear_btn = PushButton(FluentIcon.DELETE, "清空日志")
        clear_btn.clicked.connect(self.clear)
        top.addWidget(clear_btn)
        lay.addLayout(top)

        self.text_edit = PlainTextEdit(self)
        self.text_edit.setReadOnly(True)
        lay.addWidget(self.text_edit, 1)

    def append_log(self, level: str, message: str):
        ts = datetime.now().strftime("%H:%M:%S")
        tag = {"OK": "✓", "WARN": "!", "INFO": "·"}.get(level, "·")
        self.text_edit.appendPlainText(f"{ts}  {tag}  {message}")

    def clear(self):
        self.text_edit.clear()


class SettingsPage(QWidget):
    """设置页"""

    theme_changed = Signal(str)
    hotkey_changed = Signal(list)
    tray_changed = Signal(bool)
    restore_cursor_changed = Signal(bool)

    def __init__(self, settings: AppSettings, parent=None):
        super().__init__(parent)
        self.setObjectName("settings_page")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 18)
        lay.setSpacing(14)

        lay.addWidget(SubtitleLabel("软件设置"))

        # 主题设置卡
        c1 = CardWidget(self)
        c1.setBorderRadius(12)
        l1 = QHBoxLayout(c1)
        l1.setContentsMargins(18, 14, 18, 14)
        v1 = QVBoxLayout()
        v1.addWidget(StrongBodyLabel("界面外观"))
        v1.addWidget(CaptionLabel("切换浅色清爽风格或深色护眼风格"))
        l1.addLayout(v1, 1)
        self.theme_cb = ComboBox()
        self.theme_cb.addItem("浅色清爽", userData="light")
        self.theme_cb.addItem("深色护眼", userData="dark")
        self.theme_cb.setCurrentIndex(0 if settings.theme == "light" else 1)
        self.theme_cb.setFixedWidth(150)
        self.theme_cb.currentIndexChanged.connect(
            lambda _i: self.theme_changed.emit(self.theme_cb.currentData() or "light")
        )
        l1.addWidget(self.theme_cb)
        lay.addWidget(c1)

        # 全局热键卡
        c2 = CardWidget(self)
        c2.setBorderRadius(12)
        l2 = QHBoxLayout(c2)
        l2.setContentsMargins(18, 14, 18, 14)
        v2 = QVBoxLayout()
        v2.addWidget(StrongBodyLabel("全局启停快捷键"))
        v2.addWidget(CaptionLabel("在任意软件界面按下该快捷键即可一键启动或停止监控"))
        l2.addLayout(v2, 1)
        self.hotkey_btn = HotkeyRecorderButton(settings.toggle_hotkey)
        self.hotkey_btn.setFixedWidth(180)
        self.hotkey_btn.keys_changed.connect(self.hotkey_changed.emit)
        l2.addWidget(self.hotkey_btn)
        lay.addWidget(c2)

        # 系统托盘卡
        c3 = CardWidget(self)
        c3.setBorderRadius(12)
        l3 = QHBoxLayout(c3)
        l3.setContentsMargins(18, 14, 18, 14)
        v3 = QVBoxLayout()
        v3.addWidget(StrongBodyLabel("关闭窗口时最小化到系统托盘"))
        v3.addWidget(CaptionLabel("保持后台静默监控不占任务栏，右键托盘图标可彻底退出"))
        l3.addLayout(v3, 1)
        self.tray_sw = SwitchButton()
        self.tray_sw.setChecked(settings.minimize_to_tray)
        self.tray_sw.checkedChanged.connect(self.tray_changed.emit)
        l3.addWidget(self.tray_sw)
        lay.addWidget(c3)

        # 默认鼠标归位卡
        c4 = CardWidget(self)
        c4.setBorderRadius(12)
        l4 = QHBoxLayout(c4)
        l4.setContentsMargins(18, 14, 18, 14)
        v4 = QVBoxLayout()
        v4.addWidget(StrongBodyLabel("新建规则默认开启「点完鼠标归位」"))
        v4.addWidget(CaptionLabel("自动点击完成后将鼠标瞬间还原到原位置，减少对正常操作的打断"))
        l4.addLayout(v4, 1)
        self.rc_sw = SwitchButton()
        self.rc_sw.setChecked(settings.default_restore_cursor)
        self.rc_sw.checkedChanged.connect(self.restore_cursor_changed.emit)
        l4.addWidget(self.rc_sw)
        lay.addWidget(c4)

        lay.addStretch()


class MainWindow(FluentWindow):
    def __init__(self):
        super().__init__()
        self.settings = load_settings()
        self.rules: List[Rule] = load_rules()
        self.engine = AutomationEngine(self)
        self._force_quit = False

        # 应用主题与柔和现代蓝
        setThemeColor("#2563EB")
        setTheme(Theme.DARK if self.settings.theme == "dark" else Theme.LIGHT)
        self.setMicaEffectEnabled(False)

        self.setWindowTitle("微光点击 · 视觉自动化")
        self.setWindowIcon(build_app_icon())
        self.resize(1040, 700)
        self.navigationInterface.setExpandWidth(175)
        self.stackedWidget.setStyleSheet("background: transparent;")

        # 子页面
        self.dashboard = DashboardPage(self)
        self.editor = RuleEditorPage(lambda: self, self)
        self.log_page = LogPage(self)
        self.settings_page = SettingsPage(self.settings, self)

        self.addSubInterface(self.dashboard, FluentIcon.HOME, "任务总览")
        self.addSubInterface(self.editor, FluentIcon.EDIT, "规则编辑")
        self.addSubInterface(self.log_page, FluentIcon.DOCUMENT, "运行日志")
        self.addSubInterface(
            self.settings_page, FluentIcon.SETTING, "设置", NavigationItemPosition.BOTTOM
        )

        # 绑定信号
        self.dashboard.toggle_run_requested.connect(self.toggle_running)
        self.dashboard.mini_mode_requested.connect(self.enter_mini_mode)
        self.dashboard.new_rule_requested.connect(self.create_new_rule)
        self.dashboard.edit_rule_requested.connect(self.open_rule_editor)
        self.dashboard.duplicate_rule_requested.connect(self.duplicate_rule)
        self.dashboard.delete_rule_requested.connect(self.delete_rule)
        self.dashboard.rule_toggled.connect(self.on_rule_toggled)

        self.editor.saved.connect(self.on_rule_saved)
        self.editor.back_requested.connect(lambda: self.switchTo(self.dashboard))
        self.editor.test_action_requested.connect(self.engine.run_single_action_async)

        self.settings_page.theme_changed.connect(self.on_theme_changed)
        self.settings_page.hotkey_changed.connect(self.on_hotkey_changed)
        self.settings_page.tray_changed.connect(self.on_tray_changed)
        self.settings_page.restore_cursor_changed.connect(self.on_default_rc_changed)

        self.engine.rule_status_changed.connect(self.on_engine_rule_status)
        self.engine.log_emitted.connect(self.log_page.append_log)
        self.engine.running_changed.connect(self.on_running_changed)

        # 极简缩小悬浮窗
        self._rule_counts: Dict[str, int] = {}
        self.mini_win = MiniOverlayWindow()
        self.mini_win.toggle_run_requested.connect(self.toggle_running)
        self.mini_win.restore_requested.connect(self.exit_mini_mode)
        self.mini_win.apply_theme(self.settings.theme == "dark")

        # 托盘与全局热键
        self._init_tray()
        self._hotkey_filter = GlobalHotkeyFilter(self.toggle_running)
        QApplication.instance().installNativeEventFilter(self._hotkey_filter)
        self._register_global_hotkey()

        # 初始化展示
        self._apply_glass_style()
        self._refresh_dashboard()
        if self.rules:
            self.editor.load_rule(self.rules[0])
        else:
            self.editor.load_rule(
                create_default_rule("新建规则", restore_cursor=self.settings.default_restore_cursor)
            )

    def _normalBackgroundColor(self):
        return QColor(0, 0, 0, 0)

    def _apply_glass_style(self):
        """应用 Win11 亚克力毛玻璃半透明背景与柔和磨砂圆角卡片样式"""
        is_dark = self.settings.theme == "dark"
        self.setBackgroundColor(QColor(0, 0, 0, 0))
        try:
            self.windowEffect.removeBackgroundEffect(self.winId())
            gradient = "1A1E28C2" if is_dark else "F4F8FCA8"
            self.windowEffect.setAcrylicEffect(self.winId(), gradientColor=gradient, enableShadow=True)
        except Exception:
            pass

        if is_dark:
            card_qss = """
                CardWidget {
                    background-color: rgba(34, 39, 50, 148);
                    border: 1px solid rgba(255, 255, 255, 28);
                    border-radius: 12px;
                }
                PlainTextEdit {
                    background-color: rgba(24, 28, 38, 150);
                    border: 1px solid rgba(255, 255, 255, 26);
                    border-radius: 10px;
                }
            """
            tooltip_qss = """
                QToolTip {
                    background-color: #1F2430;
                    color: #F1F5F9;
                    border: 1px solid rgba(255, 255, 255, 38);
                    border-radius: 6px;
                    padding: 5px 10px;
                    font-family: "Microsoft YaHei UI";
                    font-size: 12px;
                }
            """
        else:
            card_qss = """
                CardWidget {
                    background-color: rgba(255, 255, 255, 152);
                    border: 1px solid rgba(255, 255, 255, 200);
                    border-radius: 12px;
                }
                PlainTextEdit {
                    background-color: rgba(255, 255, 255, 156);
                    border: 1px solid rgba(255, 255, 255, 200);
                    border-radius: 10px;
                }
            """
            tooltip_qss = """
                QToolTip {
                    background-color: #FFFFFF;
                    color: #1E293B;
                    border: 1px solid #CBD5E1;
                    border-radius: 6px;
                    padding: 5px 10px;
                    font-family: "Microsoft YaHei UI";
                    font-size: 12px;
                }
            """
        self.stackedWidget.setStyleSheet("background: transparent;" + card_qss)
        app_inst = QApplication.instance()
        if app_inst is not None:
            app_inst.setStyleSheet(tooltip_qss)

    def _init_tray(self):
        self.tray = QSystemTrayIcon(build_app_icon(), self)
        self.tray.setToolTip("微光点击 · 视觉自动化")
        menu = QMenu()
        act_show = QAction("打开主窗口", self)
        act_show.triggered.connect(self._show_from_tray)
        act_mini = QAction("迷你悬浮模式", self)
        act_mini.triggered.connect(self.enter_mini_mode)
        self.act_tray_toggle = QAction("开始监控", self)
        self.act_tray_toggle.triggered.connect(self.toggle_running)
        act_quit = QAction("彻底退出", self)
        act_quit.triggered.connect(self._quit_app)
        menu.addAction(act_show)
        menu.addAction(act_mini)
        menu.addAction(self.act_tray_toggle)
        menu.addSeparator()
        menu.addAction(act_quit)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()

    def _on_tray_activated(self, reason):
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self._show_from_tray()

    def _show_from_tray(self):
        self.mini_win.hide()
        self.showNormal()
        self.activateWindow()
        self.raise_()

    def enter_mini_mode(self):
        self.mini_win.sync_state(self.engine.is_running, self.rules, self._rule_counts)
        self.hide()
        screen = QApplication.primaryScreen().availableGeometry()
        self.mini_win.adjustSize()
        self.mini_win.move(screen.right() - self.mini_win.width() - 18, screen.top() + 18)
        self.mini_win.show()
        self.mini_win.raise_()

    def exit_mini_mode(self):
        self.mini_win.hide()
        self.showNormal()
        self.activateWindow()
        self.raise_()

    def _register_global_hotkey(self):
        hwnd = int(self.winId())
        user32.UnregisterHotKey(hwnd, HOTKEY_ID)
        mods, vk = parse_hotkey_for_register(self.settings.toggle_hotkey)
        if vk:
            user32.RegisterHotKey(hwnd, HOTKEY_ID, mods, vk)

    def _hotkey_text(self) -> str:
        return " + ".join(self.settings.toggle_hotkey) if self.settings.toggle_hotkey else "未设置"

    def _refresh_dashboard(self):
        self.dashboard.refresh_rules(self.rules)
        enabled_cnt = sum(1 for r in self.rules if r.enabled)
        self.dashboard.set_running_state(self.engine.is_running, enabled_cnt, self._hotkey_text())

    def toggle_running(self):
        if self.engine.is_running:
            self.engine.stop()
        else:
            enabled = [r for r in self.rules if r.enabled]
            if not enabled:
                InfoBar.warning(
                    "无启用规则",
                    "请先创建并启用至少一条规则。",
                    duration=2200,
                    position=InfoBarPosition.TOP,
                    parent=self,
                )
                return
            self.engine.start(self.rules)

    def on_running_changed(self, running: bool):
        if running:
            self._rule_counts = {r.id: 0 for r in self.rules}
        enabled_cnt = sum(1 for r in self.rules if r.enabled)
        self.dashboard.set_running_state(running, enabled_cnt, self._hotkey_text())
        self.act_tray_toggle.setText("停止监控" if running else "开始监控")
        self.mini_win.sync_state(running, self.rules, self._rule_counts)

    def on_engine_rule_status(
        self, rule_id: str, status_text: str, score: float, count: int, _finished: bool
    ):
        self._rule_counts[rule_id] = count
        self.dashboard.update_rule_status(rule_id, status_text, score, count)
        if self.mini_win.isVisible():
            self.mini_win.update_count(rule_id, count)

    def create_new_rule(self):
        idx = len(self.rules) + 1
        rule = create_default_rule(
            f"规则 {idx}", restore_cursor=self.settings.default_restore_cursor
        )
        self.rules.append(rule)
        save_rules(self.rules)
        self._refresh_dashboard()
        self.editor.load_rule(rule)
        self.switchTo(self.editor)

    def open_rule_editor(self, rule_id: str):
        for r in self.rules:
            if r.id == rule_id:
                self.editor.load_rule(r)
                self.switchTo(self.editor)
                return

    def duplicate_rule(self, rule_id: str):
        for r in self.rules:
            if r.id == rule_id:
                dup = copy.deepcopy(r)
                dup.id = new_id()
                dup.name = f"{r.name} 副本"
                self.rules.append(dup)
                save_rules(self.rules)
                self._refresh_dashboard()
                return

    def delete_rule(self, rule_id: str):
        self.rules = [r for r in self.rules if r.id != rule_id]
        save_rules(self.rules)
        self.engine.update_rules(self.rules)
        self._refresh_dashboard()

    def on_rule_toggled(self, rule_id: str, enabled: bool):
        for r in self.rules:
            if r.id == rule_id:
                r.enabled = enabled
                break
        save_rules(self.rules)
        self.engine.update_rules(self.rules)
        enabled_cnt = sum(1 for r in self.rules if r.enabled)
        self.dashboard.set_running_state(self.engine.is_running, enabled_cnt, self._hotkey_text())

    def on_rule_saved(self, rule: Rule):
        if all(r.id != rule.id for r in self.rules):
            self.rules.append(rule)
        save_rules(self.rules)
        self.engine.update_rules(self.rules)
        self._refresh_dashboard()

    def on_theme_changed(self, theme_name: str):
        self.settings.theme = theme_name
        save_settings(self.settings)
        setTheme(Theme.DARK if theme_name == "dark" else Theme.LIGHT)
        self._apply_glass_style()
        self.mini_win.apply_theme(theme_name == "dark")

    def on_hotkey_changed(self, keys: List[str]):
        self.settings.toggle_hotkey = keys
        save_settings(self.settings)
        self._register_global_hotkey()
        enabled_cnt = sum(1 for r in self.rules if r.enabled)
        self.dashboard.set_running_state(self.engine.is_running, enabled_cnt, self._hotkey_text())

    def on_tray_changed(self, enabled: bool):
        self.settings.minimize_to_tray = enabled
        save_settings(self.settings)

    def on_default_rc_changed(self, enabled: bool):
        self.settings.default_restore_cursor = enabled
        save_settings(self.settings)

    def closeEvent(self, event):
        if not self._force_quit and self.settings.minimize_to_tray:
            event.ignore()
            self.hide()
            self.tray.showMessage(
                "微光点击已最小化到托盘",
                f"可继续在后台运行，按 {self._hotkey_text()} 随时启停，右键托盘图标可退出。",
                QSystemTrayIcon.MessageIcon.Information,
                2200,
            )
            return
        self.engine.stop()
        self.mini_win.hide()
        user32.UnregisterHotKey(int(self.winId()), HOTKEY_ID)
        self.tray.hide()
        super().closeEvent(event)

    def _quit_app(self):
        self._force_quit = True
        self.close()
        QApplication.quit()
