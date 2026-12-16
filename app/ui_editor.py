from __future__ import annotations

import os
from typing import Callable, Optional

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    BodyLabel,
    CaptionLabel,
    CardWidget,
    CheckBox,
    ComboBox,
    DoubleSpinBox,
    FluentIcon,
    InfoBar,
    InfoBarPosition,
    LineEdit,
    PrimaryPushButton,
    PushButton,
    ScrollArea,
    SpinBox,
    StrongBodyLabel,
    SubtitleLabel,
    ToolButton,
    TransparentToolButton,
)

from .key_recorder import HotkeyRecorderButton
from .models import (
    TEMPLATES_DIR,
    ActionStep,
    ConditionGroup,
    ConditionItem,
    Rule,
    ensure_dirs,
    new_id,
)
from .overlay import PointPickerOverlay, RegionOverlay, capture_region_to_file


BUTTON_LABELS = [
    ("left", "左键单击"),
    ("double", "左键双击"),
    ("right", "右键单击"),
]

ACTION_TYPES = [
    ("click_element", "点击元素"),
    ("wait_click_element", "等待并点击新元素"),
    ("click_pos", "点击固定坐标"),
    ("wait", "等待延时"),
    ("hotkey", "发送自定义按键/快捷键"),
]


def _set_combo_by_data(combo: ComboBox, value: str):
    for i in range(combo.count()):
        if combo.itemData(i) == value:
            combo.setCurrentIndex(i)
            return


def _load_thumb(label: QLabel, abs_path: str, max_w: int = 84, max_h: int = 48):
    if abs_path and os.path.isfile(abs_path):
        pix = QPixmap(abs_path)
        if not pix.isNull():
            scaled = pix.scaled(
                max_w, max_h, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
            )
            label.setPixmap(scaled)
            label.setText("")
            return
    label.setPixmap(QPixmap())
    label.setText("未截图")


class RuleEditorPage(QWidget):
    """清爽圆角卡片式规则编辑器"""

    saved = Signal(object)  # Rule
    back_requested = Signal()
    test_action_requested = Signal(object, object)  # (Rule, ActionStep)

    def __init__(self, get_main_window: Callable[[], QWidget], parent=None):
        super().__init__(parent)
        self.setObjectName("rule_editor_page")
        self._get_main_window = get_main_window
        self._rule: Optional[Rule] = None
        self._overlay = None

        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(24, 18, 24, 18)
        root_layout.setSpacing(14)

        # 顶部工具栏
        top_bar = QHBoxLayout()
        top_bar.setSpacing(10)
        self.back_btn = PushButton(FluentIcon.RETURN, "返回总览")
        self.back_btn.clicked.connect(self.back_requested.emit)
        top_bar.addWidget(self.back_btn)

        self.title_label = SubtitleLabel("规则编辑器")
        top_bar.addWidget(self.title_label)
        top_bar.addStretch()

        self.save_btn = PrimaryPushButton(FluentIcon.SAVE, "保存规则")
        self.save_btn.clicked.connect(self._on_save)
        top_bar.addWidget(self.save_btn)
        root_layout.addLayout(top_bar)

        # 滚动内容区
        self.scroll = ScrollArea(self)
        self.scroll.setWidgetResizable(True)
        self.scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        self.content = QWidget()
        self.content.setStyleSheet("background: transparent;")
        self.content_layout = QVBoxLayout(self.content)
        self.content_layout.setContentsMargins(2, 4, 12, 24)
        self.content_layout.setSpacing(16)
        self.scroll.setWidget(self.content)
        root_layout.addWidget(self.scroll, 1)

        self._build_region_card()
        self._build_basic_card()
        self._build_conditions_card()
        self._build_actions_card()
        self.content_layout.addStretch()

    def _build_region_card(self):
        card = CardWidget(self.content)
        card.setBorderRadius(12)
        lay = QHBoxLayout(card)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(14)

        left = QVBoxLayout()
        left.setSpacing(4)
        left.addWidget(StrongBodyLabel("第一步 · 监控区域"))
        self.main_region_label = CaptionLabel("尚未框选监控区域，请先点击右侧按钮画出要盯着的窗口范围")
        left.addWidget(self.main_region_label)
        lay.addLayout(left, 1)

        pick_main_btn = PrimaryPushButton(FluentIcon.FULL_SCREEN, "框选监控区域")
        pick_main_btn.clicked.connect(self._pick_main_region)
        lay.addWidget(pick_main_btn)

        self.content_layout.addWidget(card)

    def _build_basic_card(self):
        card = CardWidget(self.content)
        card.setBorderRadius(12)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(12)

        lay.addWidget(StrongBodyLabel("基础信息与执行模式"))

        row1 = QHBoxLayout()
        row1.setSpacing(14)
        row1.addWidget(BodyLabel("规则名称"))
        self.name_edit = LineEdit()
        self.name_edit.setPlaceholderText("例如：自动确认弹窗")
        self.name_edit.setFixedWidth(240)
        row1.addWidget(self.name_edit)

        row1.addSpacing(12)
        row1.addWidget(BodyLabel("执行次数"))
        self.max_runs_spin = SpinBox()
        self.max_runs_spin.setRange(1, 99999)
        self.max_runs_spin.setValue(1)
        self.max_runs_spin.setFixedWidth(145)
        row1.addWidget(self.max_runs_spin)

        self.continuous_cb = CheckBox("持续监控")
        self.continuous_cb.stateChanged.connect(self._sync_continuous_state)
        row1.addWidget(self.continuous_cb)
        row1.addStretch()
        lay.addLayout(row1)

        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(10)

        lbl_interval = BodyLabel("多久看一次")
        lbl_interval.setToolTip("每隔几秒扫描一次屏幕，越小越灵敏")
        self.interval_spin = DoubleSpinBox()
        self.interval_spin.setRange(0.1, 60.0)
        self.interval_spin.setSingleStep(0.1)
        self.interval_spin.setDecimals(2)
        self.interval_spin.setSuffix(" 秒")
        self.interval_spin.setFixedWidth(155)
        self.interval_spin.setToolTip("每隔几秒扫描一次屏幕，越小越灵敏")

        lbl_cooldown = BodyLabel("点完停几秒")
        lbl_cooldown.setToolTip("每次自动点完后休息几秒再继续盯，填 0 秒表示不停顿")
        self.cooldown_spin = DoubleSpinBox()
        self.cooldown_spin.setRange(0.0, 300.0)
        self.cooldown_spin.setSingleStep(0.5)
        self.cooldown_spin.setDecimals(1)
        self.cooldown_spin.setSuffix(" 秒")
        self.cooldown_spin.setFixedWidth(155)
        self.cooldown_spin.setToolTip("每次自动点完后休息几秒再继续盯，填 0 秒表示不停顿")

        lbl_hold = BodyLabel("出现满几秒才点")
        lbl_hold.setToolTip("目标稳稳出现满该时长后才动手，填 0 秒表示一看到立刻点")
        self.hold_spin = DoubleSpinBox()
        self.hold_spin.setRange(0.0, 30.0)
        self.hold_spin.setSingleStep(0.2)
        self.hold_spin.setDecimals(1)
        self.hold_spin.setSuffix(" 秒")
        self.hold_spin.setFixedWidth(155)
        self.hold_spin.setToolTip("目标稳稳出现满该时长后才动手，填 0 秒表示一看到立刻点")

        self.restore_cursor_cb = CheckBox("点完鼠标归位")

        grid.addWidget(lbl_interval, 0, 0)
        grid.addWidget(self.interval_spin, 0, 1)
        grid.addWidget(lbl_cooldown, 0, 2)
        grid.addWidget(self.cooldown_spin, 0, 3)
        grid.addWidget(lbl_hold, 1, 0)
        grid.addWidget(self.hold_spin, 1, 1)
        grid.addWidget(self.restore_cursor_cb, 1, 2, 1, 2)
        grid.setColumnStretch(4, 1)
        lay.addLayout(grid)

        self.content_layout.addWidget(card)

    def _build_conditions_card(self):
        card = CardWidget(self.content)
        card.setBorderRadius(12)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(12)

        header = QHBoxLayout()
        header.setSpacing(10)
        header.addWidget(StrongBodyLabel("第二步 · 触发条件"))
        header.addWidget(CaptionLabel("以下条件全部满足时自动触发"))
        header.addStretch()

        add_cond_btn = PushButton(FluentIcon.ADD, "添加条件")
        add_cond_btn.clicked.connect(self._add_condition_item_flat)
        header.addWidget(add_cond_btn)
        lay.addLayout(header)

        self.groups_container = QVBoxLayout()
        self.groups_container.setSpacing(10)
        lay.addLayout(self.groups_container)

        self.content_layout.addWidget(card)

    def _build_actions_card(self):
        card = CardWidget(self.content)
        card.setBorderRadius(12)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(12)

        header = QHBoxLayout()
        header.setSpacing(10)
        header.addWidget(StrongBodyLabel("第三步 · 触发后动作链"))
        header.addStretch()

        self.new_action_combo = ComboBox()
        for code, label in ACTION_TYPES:
            self.new_action_combo.addItem(label, userData=code)
        self.new_action_combo.setFixedWidth(185)
        header.addWidget(self.new_action_combo)

        add_act_btn = PushButton(FluentIcon.ADD, "添加动作")
        add_act_btn.clicked.connect(self._add_action_step)
        header.addWidget(add_act_btn)
        lay.addLayout(header)

        self.actions_container = QVBoxLayout()
        self.actions_container.setSpacing(10)
        lay.addLayout(self.actions_container)

        self.content_layout.addWidget(card)

    def load_rule(self, rule: Rule):
        self._rule = rule
        # 扁平化为单一条件列表，全部满足即触发
        flat_items = rule.all_condition_items()
        if not flat_items:
            flat_items = [ConditionItem(name="条件 1")]
        rule.group_logic = "AND"
        rule.groups = [ConditionGroup(logic="AND", items=flat_items)]

        self.title_label.setText(f"编辑规则 · {rule.name}")
        self._refresh_main_region_label()
        self.name_edit.setText(rule.name)
        self.max_runs_spin.setValue(max(1, rule.max_runs))
        self.continuous_cb.setChecked(rule.continuous)
        self._sync_continuous_state()
        self.interval_spin.setValue(rule.interval)
        self.cooldown_spin.setValue(rule.cooldown)
        self.hold_spin.setValue(rule.hold_seconds)
        self.restore_cursor_cb.setChecked(rule.restore_cursor)

        self._rebuild_groups_ui()
        self._rebuild_actions_ui()

    def _sync_continuous_state(self):
        is_cont = self.continuous_cb.isChecked()
        self.max_runs_spin.setEnabled(not is_cont)

    def _clear_layout(self, layout: QVBoxLayout):
        while layout.count():
            item = layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

    # ---------------- 触发条件列表 UI ----------------
    def _rebuild_groups_ui(self):
        self._clear_layout(self.groups_container)
        if not self._rule or not self._rule.groups:
            return
        group = self._rule.groups[0]
        for i_idx, item in enumerate(group.items):
            self.groups_container.addWidget(self._create_condition_item_widget(group, i_idx, item))

    def _create_condition_item_widget(
        self, group: ConditionGroup, idx: int, item: ConditionItem
    ) -> QWidget:
        row_card = QFrame()
        row_card.setObjectName("condItemBox")
        row_card.setStyleSheet(
            """
            QFrame#condItemBox {
                border: 1px solid rgba(128, 128, 128, 0.18);
                border-radius: 8px;
                background-color: rgba(128, 128, 128, 0.03);
            }
            """
        )
        outer = QHBoxLayout(row_card)
        outer.setContentsMargins(10, 8, 10, 8)
        outer.setSpacing(12)

        # 缩略图
        thumb = QLabel()
        thumb.setFixedSize(88, 52)
        thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        thumb.setStyleSheet(
            "border: 1px dashed rgba(128,128,128,0.4); border-radius: 6px; font-size: 11px; color: gray;"
        )
        _load_thumb(thumb, item.template_abs_path())
        outer.addWidget(thumb)

        # 中间两行参数
        mid = QVBoxLayout()
        mid.setSpacing(6)

        line1 = QHBoxLayout()
        line1.setSpacing(8)
        name_ed = LineEdit()
        name_ed.setText(item.name)
        name_ed.setFixedWidth(130)
        name_ed.setPlaceholderText("元素名称")
        name_ed.textChanged.connect(lambda txt, it=item: self._on_element_name_changed(it, txt))
        line1.addWidget(name_ed)

        expect_cb = ComboBox()
        expect_cb.addItem("出现", userData="present")
        expect_cb.addItem("未出现", userData="absent")
        expect_cb.setFixedWidth(110)
        _set_combo_by_data(expect_cb, item.expect)
        expect_cb.currentIndexChanged.connect(
            lambda _i, it=item, cb=expect_cb: setattr(it, "expect", cb.currentData() or "present")
        )
        line1.addWidget(expect_cb)

        tpl_btn = PrimaryPushButton(FluentIcon.CAMERA, "截取特征")
        tpl_btn.clicked.connect(lambda _c=False, it=item: self._pick_item_template(it))
        line1.addWidget(tpl_btn)

        reg_btn = PushButton(FluentIcon.FULL_SCREEN, "单独画区域")
        reg_btn.setToolTip("默认在顶部主监控区域内查找，仅当此元素在其他区域时才需要单独画")
        reg_btn.clicked.connect(lambda _c=False, it=item: self._pick_item_region(it))
        line1.addWidget(reg_btn)

        if item.region:
            reset_reg_btn = TransparentToolButton(FluentIcon.SYNC)
            reset_reg_btn.setToolTip("恢复跟随主监控区域")
            reset_reg_btn.clicked.connect(lambda _c=False, it=item: self._clear_item_region(it))
            line1.addWidget(reset_reg_btn)

        line1.addStretch()
        mid.addLayout(line1)

        line2 = QHBoxLayout()
        line2.setSpacing(10)
        reg_txt = (
            f"独立区域 {item.region[0]}, {item.region[1]}  尺寸 {item.region[2]}×{item.region[3]}"
            if item.region
            else "跟随主监控区域"
        )
        reg_lbl = CaptionLabel(reg_txt)
        line2.addWidget(reg_lbl)

        line2.addWidget(CaptionLabel("相似度"))
        th_spin = DoubleSpinBox()
        th_spin.setRange(0.50, 0.99)
        th_spin.setSingleStep(0.05)
        th_spin.setDecimals(2)
        th_spin.setValue(item.threshold)
        th_spin.setFixedWidth(135)
        th_spin.valueChanged.connect(lambda v, it=item: setattr(it, "threshold", float(v)))
        line2.addWidget(th_spin)

        gray_cb = CheckBox("忽略颜色")
        gray_cb.setChecked(item.grayscale)
        gray_cb.stateChanged.connect(
            lambda _s, it=item, cb=gray_cb: setattr(it, "grayscale", cb.isChecked())
        )
        line2.addWidget(gray_cb)
        line2.addStretch()
        mid.addLayout(line2)

        outer.addLayout(mid, 1)

        del_btn = TransparentToolButton(FluentIcon.CLOSE)
        del_btn.setToolTip("删除元素")
        del_btn.clicked.connect(lambda _c=False, g=group, i=idx: self._delete_condition_item(g, i))
        outer.addWidget(del_btn)
        return row_card

    def _on_element_name_changed(self, item: ConditionItem, text: str):
        item.name = text.strip() or "元素"

    def _add_condition_item_flat(self):
        if not self._rule:
            return
        if not self._rule.groups:
            self._rule.groups.append(ConditionGroup(logic="AND", items=[]))
        group = self._rule.groups[0]
        idx = len(group.items) + 1
        group.items.append(ConditionItem(name=f"条件 {idx}"))
        self._rebuild_groups_ui()

    def _delete_condition_item(self, group: ConditionGroup, i_idx: int):
        if len(group.items) <= 1:
            InfoBar.warning(
                "至少保留 1 条条件",
                "规则至少需要 1 个触发条件。",
                duration=2000,
                position=InfoBarPosition.TOP,
                parent=self,
            )
            return
        if 0 <= i_idx < len(group.items):
            group.items.pop(i_idx)
            self._rebuild_groups_ui()

    # ---------------- 动作链 UI ----------------
    def _rebuild_actions_ui(self):
        self._clear_layout(self.actions_container)
        if not self._rule:
            return

        type_map = dict(ACTION_TYPES)
        all_items = self._rule.all_condition_items()

        for idx, step in enumerate(self._rule.actions):
            card = QFrame()
            card.setObjectName("actionStepBox")
            card.setStyleSheet(
                """
                QFrame#actionStepBox {
                    border: 1px solid rgba(128, 128, 128, 0.22);
                    border-radius: 10px;
                    background-color: rgba(128, 128, 128, 0.03);
                }
                """
            )
            vlay = QVBoxLayout(card)
            vlay.setContentsMargins(14, 10, 14, 10)
            vlay.setSpacing(8)

            # 动作头部
            head = QHBoxLayout()
            head.setSpacing(8)
            head.addWidget(StrongBodyLabel(f"步骤 {idx + 1} · {type_map.get(step.type, step.type)}"))
            head.addStretch()

            test_btn = PushButton(FluentIcon.PLAY, "单步测试")
            test_btn.clicked.connect(
                lambda _c=False, st=step: self._rule and self.test_action_requested.emit(self._rule, st)
            )
            head.addWidget(test_btn)

            up_btn = TransparentToolButton(FluentIcon.UP)
            up_btn.setEnabled(idx > 0)
            up_btn.clicked.connect(lambda _c=False, i=idx: self._move_action(i, -1))
            head.addWidget(up_btn)

            dn_btn = TransparentToolButton(FluentIcon.DOWN)
            dn_btn.setEnabled(idx < len(self._rule.actions) - 1)
            dn_btn.clicked.connect(lambda _c=False, i=idx: self._move_action(i, 1))
            head.addWidget(dn_btn)

            del_btn = TransparentToolButton(FluentIcon.DELETE)
            del_btn.clicked.connect(lambda _c=False, i=idx: self._delete_action(i))
            head.addWidget(del_btn)
            vlay.addLayout(head)

            # 动作内容行
            body = QHBoxLayout()
            body.setSpacing(10)

            if step.type == "click_element":
                c_col = QVBoxLayout()
                c_col.setSpacing(8)
                c_row1 = QHBoxLayout()
                c_row1.setSpacing(10)

                if step.source != "point":
                    thumb = QLabel()
                    thumb.setFixedSize(72, 42)
                    thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
                    thumb.setStyleSheet(
                        "border: 1px dashed rgba(128,128,128,0.4); border-radius: 6px; font-size: 11px; color: gray;"
                    )
                    _load_thumb(thumb, step.template_abs_path(), 68, 38)
                    c_row1.addWidget(thumb)

                nm = LineEdit()
                nm.setText(step.name)
                nm.setFixedWidth(130)
                nm.setPlaceholderText("要点击的元素名")
                nm.textChanged.connect(lambda t, st=step: setattr(st, "name", t.strip() or "目标元素"))
                c_row1.addWidget(nm)

                tb = PrimaryPushButton(FluentIcon.CAMERA, "截取特征")
                tb.setToolTip("截取要点击的图案，触发时自动点击该图案中心")
                tb.clicked.connect(lambda _c=False, st=step: self._pick_click_feature(st))
                c_row1.addWidget(tb)

                pb = PushButton(FluentIcon.PIN, "拾取固定点")
                pb.setToolTip("鼠标点击屏幕上任意一点，触发时直接点击该固定坐标")
                pb.clicked.connect(lambda _c=False, st=step: self._pick_click_point(st))
                c_row1.addWidget(pb)

                mode_hint = (
                    f"已锁定固定点 {step.x}, {step.y}"
                    if step.source == "point"
                    else "点击特征中心"
                )
                c_row1.addWidget(CaptionLabel(mode_hint))
                c_row1.addStretch()

                c_row2 = QHBoxLayout()
                c_row2.setSpacing(10)
                if step.source != "point":
                    c_row2.addWidget(CaptionLabel("相似度"))
                    sth = DoubleSpinBox()
                    sth.setRange(0.50, 0.99)
                    sth.setSingleStep(0.05)
                    sth.setDecimals(2)
                    sth.setValue(step.threshold)
                    sth.setFixedWidth(135)
                    sth.valueChanged.connect(lambda v, st=step: setattr(st, "threshold", float(v)))
                    c_row2.addWidget(sth)

                    sgray = CheckBox("忽略颜色")
                    sgray.setChecked(step.grayscale)
                    sgray.stateChanged.connect(
                        lambda _s, st=step, cb=sgray: setattr(st, "grayscale", cb.isChecked())
                    )
                    c_row2.addWidget(sgray)

                self._append_click_controls(c_row2, step, with_offset=True)
                c_row2.addStretch()

                c_col.addLayout(c_row1)
                c_col.addLayout(c_row2)
                body.addLayout(c_col)

            elif step.type == "wait_click_element":
                w_col = QVBoxLayout()
                w_col.setSpacing(8)
                w_row1 = QHBoxLayout()
                w_row1.setSpacing(10)

                thumb = QLabel()
                thumb.setFixedSize(72, 42)
                thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
                thumb.setStyleSheet(
                    "border: 1px dashed rgba(128,128,128,0.4); border-radius: 6px; font-size: 11px; color: gray;"
                )
                _load_thumb(thumb, step.template_abs_path(), 68, 38)
                w_row1.addWidget(thumb)

                nm = LineEdit()
                nm.setText(step.name)
                nm.setFixedWidth(130)
                nm.textChanged.connect(lambda t, st=step: setattr(st, "name", t.strip() or "目标元素"))
                w_row1.addWidget(nm)

                tb = PrimaryPushButton(FluentIcon.CAMERA, "截取特征")
                tb.clicked.connect(lambda _c=False, st=step: self._pick_action_template(st))
                w_row1.addWidget(tb)

                rb = PushButton(FluentIcon.FULL_SCREEN, "单独画区域")
                rb.setToolTip("默认跟随主监控区域，有需要时可单独框选")
                rb.clicked.connect(lambda _c=False, st=step: self._pick_action_region(st))
                w_row1.addWidget(rb)

                if step.region:
                    clr_btn = TransparentToolButton(FluentIcon.SYNC)
                    clr_btn.setToolTip("恢复跟随主监控区域")
                    clr_btn.clicked.connect(lambda _c=False, st=step: self._clear_action_region(st))
                    w_row1.addWidget(clr_btn)

                w_row1.addWidget(
                    CaptionLabel(
                        f"独立区域 {step.region[2]}×{step.region[3]}" if step.region else "跟随主监控区域"
                    )
                )
                w_row1.addStretch()

                w_row2 = QHBoxLayout()
                w_row2.setSpacing(10)
                w_row2.addWidget(CaptionLabel("最多等待"))
                to_spin = DoubleSpinBox()
                to_spin.setRange(0.5, 120.0)
                to_spin.setSingleStep(1.0)
                to_spin.setDecimals(1)
                to_spin.setSuffix(" 秒")
                to_spin.setValue(step.timeout)
                to_spin.setFixedWidth(145)
                to_spin.valueChanged.connect(lambda v, st=step: setattr(st, "timeout", float(v)))
                w_row2.addWidget(to_spin)

                ot_cb = ComboBox()
                ot_cb.addItem("超时继续", userData="continue")
                ot_cb.addItem("超时中止", userData="abort")
                ot_cb.setFixedWidth(110)
                _set_combo_by_data(ot_cb, step.on_timeout)
                ot_cb.currentIndexChanged.connect(
                    lambda _i, st=step, cb=ot_cb: setattr(st, "on_timeout", cb.currentData() or "continue")
                )
                w_row2.addWidget(ot_cb)

                self._append_click_controls(w_row2, step, with_offset=False)
                w_row2.addStretch()

                w_col.addLayout(w_row1)
                w_col.addLayout(w_row2)
                body.addLayout(w_col)

            elif step.type == "click_pos":
                body.addWidget(BodyLabel("横坐标 X"))
                sx = SpinBox()
                sx.setRange(-10000, 20000)
                sx.setValue(step.x)
                sx.setFixedWidth(135)
                sx.valueChanged.connect(lambda v, st=step: setattr(st, "x", int(v)))
                body.addWidget(sx)

                body.addWidget(BodyLabel("纵坐标 Y"))
                sy = SpinBox()
                sy.setRange(-10000, 20000)
                sy.setValue(step.y)
                sy.setFixedWidth(135)
                sy.valueChanged.connect(lambda v, st=step: setattr(st, "y", int(v)))
                body.addWidget(sy)

                pick_btn = PushButton(FluentIcon.PIN, "拾取坐标")
                pick_btn.clicked.connect(lambda _c=False, st=step: self._pick_action_point(st))
                body.addWidget(pick_btn)

                self._append_click_controls(body, step, with_offset=False)

            elif step.type == "wait":
                body.addWidget(BodyLabel("等待时长"))
                ws = DoubleSpinBox()
                ws.setRange(0.05, 600.0)
                ws.setSingleStep(0.2)
                ws.setDecimals(2)
                ws.setSuffix(" 秒")
                ws.setValue(step.seconds)
                ws.setFixedWidth(155)
                ws.valueChanged.connect(lambda v, st=step: setattr(st, "seconds", float(v)))
                body.addWidget(ws)

            elif step.type == "hotkey":
                body.addWidget(BodyLabel("按键/快捷键"))
                rec = HotkeyRecorderButton(step.keys)
                rec.setFixedWidth(220)
                rec.keys_changed.connect(lambda ks, st=step: setattr(st, "keys", list(ks)))
                body.addWidget(rec)
                body.addWidget(CaptionLabel("点击按钮后直接在键盘上按下单键或组合键即可"))

            body.addStretch()
            vlay.addLayout(body)
            self.actions_container.addWidget(card)

    def _append_click_controls(self, layout: QHBoxLayout, step: ActionStep, with_offset: bool):
        btn_cb = ComboBox()
        for code, lbl in BUTTON_LABELS:
            btn_cb.addItem(lbl, userData=code)
        btn_cb.setFixedWidth(110)
        _set_combo_by_data(btn_cb, step.button)
        btn_cb.currentIndexChanged.connect(
            lambda _i, st=step, cb=btn_cb: setattr(st, "button", cb.currentData() or "left")
        )
        layout.addWidget(btn_cb)

        if with_offset:
            layout.addWidget(CaptionLabel("横偏移"))
            ox = SpinBox()
            ox.setRange(-2000, 2000)
            ox.setValue(step.offset_x)
            ox.setFixedWidth(130)
            ox.valueChanged.connect(lambda v, st=step: setattr(st, "offset_x", int(v)))
            layout.addWidget(ox)

            layout.addWidget(CaptionLabel("纵偏移"))
            oy = SpinBox()
            oy.setRange(-2000, 2000)
            oy.setValue(step.offset_y)
            oy.setFixedWidth(130)
            oy.valueChanged.connect(lambda v, st=step: setattr(st, "offset_y", int(v)))
            layout.addWidget(oy)

    def _add_action_step(self):
        if not self._rule:
            return
        atype = self.new_action_combo.currentData() or "click_element"
        step = ActionStep(type=atype, source="custom")
        if atype == "click_element":
            step.name = f"点击目标 {len(self._rule.actions) + 1}"
        self._rule.actions.append(step)
        self._rebuild_actions_ui()

    def _move_action(self, idx: int, delta: int):
        if not self._rule:
            return
        ni = idx + delta
        if 0 <= ni < len(self._rule.actions):
            self._rule.actions[idx], self._rule.actions[ni] = (
                self._rule.actions[ni],
                self._rule.actions[idx],
            )
            self._rebuild_actions_ui()

    def _delete_action(self, idx: int):
        if self._rule and 0 <= idx < len(self._rule.actions):
            self._rule.actions.pop(idx)
            self._rebuild_actions_ui()

    # ---------------- 屏幕框选 / 截图 / 拾取 ----------------
    def _with_hidden_main(self, launcher: Callable[[], None]):
        mw = self._get_main_window()
        mw.hide()
        QTimer.singleShot(140, launcher)

    def _restore_main(self):
        mw = self._get_main_window()
        mw.show()
        mw.activateWindow()
        mw.raise_()

    def _refresh_main_region_label(self):
        if self._rule and self._rule.region:
            x, y, w, h = self._rule.region
            self.main_region_label.setText(
                f"已锁定监控区域：坐标 {x}, {y}  尺寸 {w}×{h}  下方条件与动作默认都在此区域内识别"
            )
        else:
            self.main_region_label.setText(
                "尚未框选监控区域，请先点击右侧按钮画出要盯着的窗口范围"
            )

    def _pick_main_region(self):
        if not self._rule:
            return

        def _launch():
            self._overlay = RegionOverlay(
                "框选本规则的主监控区域",
                "#10B981",
                self._finish_main_region,
            )
            self._overlay.show()

        self._with_hidden_main(_launch)

    def _finish_main_region(self, rect):
        if rect and self._rule:
            self._rule.region = list(rect)
            self._refresh_main_region_label()
        self._restore_main()

    def _clear_item_region(self, item: ConditionItem):
        item.region = None
        self._rebuild_groups_ui()

    def _clear_action_region(self, step: ActionStep):
        step.region = None
        self._rebuild_actions_ui()

    def _pick_item_region(self, item: ConditionItem):
        def _launch():
            self._overlay = RegionOverlay(
                f"框选「{item.name}」的监控区域",
                "#10B981",
                lambda rect: self._finish_item_region(item, rect),
            )
            self._overlay.show()

        self._with_hidden_main(_launch)

    def _finish_item_region(self, item: ConditionItem, rect):
        if rect:
            item.region = list(rect)
            self._rebuild_groups_ui()
        self._restore_main()

    def _pick_item_template(self, item: ConditionItem):
        def _launch():
            self._overlay = RegionOverlay(
                f"截取「{item.name}」的特征图案",
                "#F43F5E",
                lambda rect: self._finish_item_template(item, rect),
            )
            self._overlay.show()

        self._with_hidden_main(_launch)

    def _finish_item_template(self, item: ConditionItem, rect):
        if rect:
            ensure_dirs()
            fname = item.template_file or f"tpl_{item.id}_{new_id()}.png"
            abs_p = os.path.join(TEMPLATES_DIR, fname)
            if capture_region_to_file(rect, abs_p):
                item.template_file = fname
            self._rebuild_groups_ui()
        self._restore_main()

    def _pick_click_feature(self, step: ActionStep):
        step.source = "custom"
        self._pick_action_template(step)

    def _pick_click_point(self, step: ActionStep):
        def _launch():
            self._overlay = PointPickerOverlay(lambda pt: self._finish_click_point(step, pt))
            self._overlay.show()

        self._with_hidden_main(_launch)

    def _finish_click_point(self, step: ActionStep, pt):
        if pt:
            step.source = "point"
            step.x, step.y = pt
            self._rebuild_actions_ui()
        self._restore_main()

    def _pick_action_region(self, step: ActionStep):
        def _launch():
            self._overlay = RegionOverlay(
                f"框选等待元素「{step.name}」的监控区域",
                "#10B981",
                lambda rect: self._finish_action_region(step, rect),
            )
            self._overlay.show()

        self._with_hidden_main(_launch)

    def _finish_action_region(self, step: ActionStep, rect):
        if rect:
            step.region = list(rect)
            self._rebuild_actions_ui()
        self._restore_main()

    def _pick_action_template(self, step: ActionStep):
        def _launch():
            self._overlay = RegionOverlay(
                f"截取等待元素「{step.name}」的特征图案",
                "#F43F5E",
                lambda rect: self._finish_action_template(step, rect),
            )
            self._overlay.show()

        self._with_hidden_main(_launch)

    def _finish_action_template(self, step: ActionStep, rect):
        if rect:
            ensure_dirs()
            fname = step.template_file or f"act_{step.id}_{new_id()}.png"
            abs_p = os.path.join(TEMPLATES_DIR, fname)
            if capture_region_to_file(rect, abs_p):
                step.template_file = fname
            self._rebuild_actions_ui()
        self._restore_main()

    def _pick_action_point(self, step: ActionStep):
        def _launch():
            self._overlay = PointPickerOverlay(lambda pt: self._finish_action_point(step, pt))
            self._overlay.show()

        self._with_hidden_main(_launch)

    def _finish_action_point(self, step: ActionStep, pt):
        if pt:
            step.x, step.y = pt
            self._rebuild_actions_ui()
        self._restore_main()

    def _on_save(self):
        if not self._rule:
            return
        self._rule.name = self.name_edit.text().strip() or "未命名规则"
        self._rule.max_runs = int(self.max_runs_spin.value())
        self._rule.continuous = self.continuous_cb.isChecked()
        self._rule.interval = float(self.interval_spin.value())
        self._rule.cooldown = float(self.cooldown_spin.value())
        self._rule.hold_seconds = float(self.hold_spin.value())
        self._rule.restore_cursor = self.restore_cursor_cb.isChecked()
        self._rule.group_logic = "AND"

        self.title_label.setText(f"编辑规则 · {self._rule.name}")
        self.saved.emit(self._rule)
        InfoBar.success(
            "已保存",
            f"规则「{self._rule.name}」已保存生效",
            duration=1800,
            position=InfoBarPosition.TOP,
            parent=self,
        )
