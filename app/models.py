from __future__ import annotations

import json
import os
import sys
import uuid
from dataclasses import asdict, dataclass, field
from typing import List, Optional, Tuple


if getattr(sys, "frozen", False):
    BASE_DIR = os.path.dirname(sys.executable)
else:
    BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data")
TEMPLATES_DIR = os.path.join(DATA_DIR, "templates")
RULES_PATH = os.path.join(DATA_DIR, "rules.json")
SETTINGS_PATH = os.path.join(DATA_DIR, "settings.json")


def ensure_dirs():
    os.makedirs(TEMPLATES_DIR, exist_ok=True)


def new_id() -> str:
    return uuid.uuid4().hex[:8]


@dataclass
class ConditionItem:
    id: str = field(default_factory=new_id)
    name: str = "元素 1"
    region: Optional[List[int]] = None  # [x, y, w, h]
    template_file: str = ""  # 相对 TEMPLATES_DIR 的文件名
    expect: str = "present"  # "present" (出现) | "absent" (未出现)
    threshold: float = 0.85
    grayscale: bool = False

    def template_abs_path(self) -> str:
        if not self.template_file:
            return ""
        return os.path.join(TEMPLATES_DIR, self.template_file)


@dataclass
class ConditionGroup:
    id: str = field(default_factory=new_id)
    logic: str = "AND"  # "AND" (全部满足) | "OR" (任一满足)
    items: List[ConditionItem] = field(default_factory=list)


@dataclass
class ActionStep:
    id: str = field(default_factory=new_id)
    # "click_element" | "wait_click_element" | "click_pos" | "wait" | "hotkey"
    type: str = "click_element"
    # click_element
    source: str = "custom"
    element_id: str = ""
    # click_element / wait_click_element / click_pos
    button: str = "left"  # "left" | "double" | "right"
    offset_x: int = 0
    offset_y: int = 0
    # wait_click_element
    name: str = "目标元素"
    region: Optional[List[int]] = None
    template_file: str = ""
    threshold: float = 0.85
    grayscale: bool = False
    timeout: float = 5.0
    on_timeout: str = "continue"  # "continue" | "abort"
    # click_pos
    x: int = 0
    y: int = 0
    # wait
    seconds: float = 0.5
    # hotkey
    keys: List[str] = field(default_factory=list)

    def template_abs_path(self) -> str:
        if not self.template_file:
            return ""
        return os.path.join(TEMPLATES_DIR, self.template_file)


@dataclass
class Rule:
    id: str = field(default_factory=new_id)
    name: str = "新建规则"
    enabled: bool = True
    region: Optional[List[int]] = None  # 规则统一的主监控区域 [x, y, w, h]
    group_logic: str = "AND"  # 多个条件组之间的关系: "AND" | "OR"
    groups: List[ConditionGroup] = field(default_factory=list)
    actions: List[ActionStep] = field(default_factory=list)
    hold_seconds: float = 0.0  # 防闪现：持续满足 N 秒才触发
    interval: float = 0.4  # 检测间隔（秒）
    cooldown: float = 1.5  # 触发后冷却（秒）
    continuous: bool = True  # True=持续监控, False=限次执行
    max_runs: int = 1  # 非持续监控时的执行次数
    restore_cursor: bool = True

    def all_condition_items(self) -> List[ConditionItem]:
        items: List[ConditionItem] = []
        for g in self.groups:
            items.extend(g.items)
        return items

    def find_condition_item(self, item_id: str) -> Optional[ConditionItem]:
        for g in self.groups:
            for item in g.items:
                if item.id == item_id:
                    return item
        return None


@dataclass
class AppSettings:
    theme: str = "light"  # "light" | "dark"
    toggle_hotkey: List[str] = field(default_factory=lambda: ["F9"])
    minimize_to_tray: bool = True
    default_restore_cursor: bool = True


def rule_from_dict(d: dict) -> Rule:
    groups = []
    for gd in d.get("groups", []):
        items = [ConditionItem(**it) for it in gd.get("items", [])]
        groups.append(ConditionGroup(id=gd.get("id", new_id()), logic=gd.get("logic", "AND"), items=items))
    actions = [ActionStep(**ad) for ad in d.get("actions", [])]
    return Rule(
        id=d.get("id", new_id()),
        name=d.get("name", "新建规则"),
        enabled=bool(d.get("enabled", True)),
        region=d.get("region"),
        group_logic=d.get("group_logic", "AND"),
        groups=groups,
        actions=actions,
        hold_seconds=float(d.get("hold_seconds", 0.0)),
        interval=float(d.get("interval", 0.4)),
        cooldown=float(d.get("cooldown", 1.5)),
        continuous=bool(d.get("continuous", True)),
        max_runs=int(d.get("max_runs", 1)),
        restore_cursor=bool(d.get("restore_cursor", True)),
    )


def load_rules() -> List[Rule]:
    ensure_dirs()
    if not os.path.isfile(RULES_PATH):
        return []
    try:
        with open(RULES_PATH, "r", encoding="utf-8") as f:
            raw = json.load(f)
        return [rule_from_dict(item) for item in raw]
    except Exception:
        return []


def save_rules(rules: List[Rule]):
    ensure_dirs()
    with open(RULES_PATH, "w", encoding="utf-8") as f:
        json.dump([asdict(r) for r in rules], f, ensure_ascii=False, indent=2)


def load_settings() -> AppSettings:
    ensure_dirs()
    if not os.path.isfile(SETTINGS_PATH):
        return AppSettings()
    try:
        with open(SETTINGS_PATH, "r", encoding="utf-8") as f:
            raw = json.load(f)
        return AppSettings(
            theme=raw.get("theme", "light"),
            toggle_hotkey=raw.get("toggle_hotkey", ["F9"]),
            minimize_to_tray=bool(raw.get("minimize_to_tray", True)),
            default_restore_cursor=bool(raw.get("default_restore_cursor", True)),
        )
    except Exception:
        return AppSettings()


def save_settings(settings: AppSettings):
    ensure_dirs()
    with open(SETTINGS_PATH, "w", encoding="utf-8") as f:
        json.dump(asdict(settings), f, ensure_ascii=False, indent=2)


def create_default_rule(name: str = "新建规则", restore_cursor: bool = True) -> Rule:
    first_item = ConditionItem(name="条件 1")
    first_group = ConditionGroup(logic="AND", items=[first_item])
    first_action = ActionStep(type="click_element", source="custom", name="点击目标 1", button="left")
    return Rule(
        name=name,
        enabled=True,
        group_logic="AND",
        groups=[first_group],
        actions=[first_action],
        restore_cursor=restore_cursor,
    )
