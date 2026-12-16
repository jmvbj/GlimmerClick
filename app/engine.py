from __future__ import annotations

import os
import threading
import time
from typing import Dict, List, Optional, Tuple

import cv2
import mss
import numpy as np
from PySide6.QtCore import QObject, Signal

from .models import ActionStep, ConditionGroup, ConditionItem, Rule
from .win_input import click_at, send_hotkey


class TemplateCache:
    """缓存已读取的模板图（按路径+修改时间），避免高频磁盘 IO"""

    def __init__(self):
        self._cache: Dict[Tuple[str, bool], Tuple[float, np.ndarray]] = {}

    def get(self, path: str, grayscale: bool = False) -> Optional[np.ndarray]:
        if not path or not os.path.isfile(path):
            return None
        mtime = os.path.getmtime(path)
        key = (path, grayscale)
        cached = self._cache.get(key)
        if cached and cached[0] == mtime:
            return cached[1]
        buf = np.fromfile(path, dtype=np.uint8)
        flag = cv2.IMREAD_GRAYSCALE if grayscale else cv2.IMREAD_COLOR
        img = cv2.imdecode(buf, flag)
        if img is not None:
            self._cache[key] = (mtime, img)
        return img


def match_in_region(
    sct: mss.mss,
    cache: TemplateCache,
    region: Optional[List[int]],
    template_path: str,
    grayscale: bool = False,
) -> Tuple[float, Optional[Tuple[int, int]]]:
    """在指定区域内进行模板匹配，返回 (相似度, 匹配中心绝对坐标)"""
    if not region or len(region) != 4:
        return 0.0, None
    tpl = cache.get(template_path, grayscale=grayscale)
    if tpl is None:
        return 0.0, None

    rx, ry, rw, rh = region
    th, tw = tpl.shape[:2]
    if tw > rw or th > rh or rw <= 0 or rh <= 0:
        return 0.0, None

    raw = sct.grab({"left": rx, "top": ry, "width": rw, "height": rh})
    arr = np.array(raw)
    if grayscale:
        frame = cv2.cvtColor(arr, cv2.COLOR_BGRA2GRAY)
    else:
        frame = cv2.cvtColor(arr, cv2.COLOR_BGRA2BGR)

    res = cv2.matchTemplate(frame, tpl, cv2.TM_CCOEFF_NORMED)
    _, max_val, _, max_loc = cv2.minMaxLoc(res)
    cx = rx + max_loc[0] + tw // 2
    cy = ry + max_loc[1] + th // 2
    return float(max_val), (cx, cy)


class AutomationEngine(QObject):
    """后台视觉监控与动作链执行引擎"""

    # rule_id, status_text, best_score, run_count, auto_finished
    rule_status_changed = Signal(str, str, float, int, bool)
    # level ("INFO"|"OK"|"WARN"), message
    log_emitted = Signal(str, str)
    # running state
    running_changed = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._running = False
        self._lock = threading.Lock()
        self._rules: List[Rule] = []
        self._thread: Optional[threading.Thread] = None
        self._cache = TemplateCache()
        # 每条规则的运行时状态
        self._run_counts: Dict[str, int] = {}
        self._cooldown_until: Dict[str, float] = {}
        self._next_check: Dict[str, float] = {}
        self._hold_since: Dict[str, Optional[float]] = {}
        self._finished_ids: set[str] = set()

    @property
    def is_running(self) -> bool:
        return self._running

    def update_rules(self, rules: List[Rule]):
        with self._lock:
            self._rules = rules

    def start(self, rules: List[Rule]):
        if self._running:
            return
        with self._lock:
            self._rules = rules
            self._run_counts = {r.id: 0 for r in rules}
            self._cooldown_until = {}
            self._next_check = {}
            self._hold_since = {}
            self._finished_ids = set()
        self._running = True
        self.running_changed.emit(True)
        self.log_emitted.emit("INFO", f"监控已启动，共 {sum(1 for r in rules if r.enabled)} 条启用规则")
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self):
        if not self._running:
            return
        self._running = False
        self.running_changed.emit(False)
        self.log_emitted.emit("INFO", "监控已停止")

    def run_single_action_async(self, rule: Rule, step: ActionStep):
        """用于编辑页的“单步测试”按钮"""
        def _task():
            with mss.mss() as sct:
                self._execute_step(sct, rule, step, {}, is_test=True)

        threading.Thread(target=_task, daemon=True).start()

    def _evaluate_item(
        self, sct: mss.mss, rule: Rule, item: ConditionItem
    ) -> Tuple[bool, float, Optional[Tuple[int, int]]]:
        eff_region = item.region or rule.region
        score, center = match_in_region(
            sct, self._cache, eff_region, item.template_abs_path(), item.grayscale
        )
        found = score >= item.threshold
        passed = found if item.expect == "present" else (not found)
        return passed, score, (center if found else None)

    def _evaluate_group(
        self,
        sct: mss.mss,
        rule: Rule,
        group: ConditionGroup,
        matched_centers: Dict[str, Tuple[int, int]],
    ) -> Tuple[bool, float]:
        if not group.items:
            return False, 0.0
        results = []
        scores = []
        for item in group.items:
            passed, score, center = self._evaluate_item(sct, rule, item)
            results.append(passed)
            scores.append(score)
            if center is not None:
                matched_centers[item.id] = center
        group_ok = all(results) if group.logic == "AND" else any(results)
        best_score = max(scores) if scores else 0.0
        return group_ok, best_score

    def _evaluate_rule(
        self, sct: mss.mss, rule: Rule
    ) -> Tuple[bool, float, Dict[str, Tuple[int, int]]]:
        valid_groups = [g for g in rule.groups if g.items]
        if not valid_groups:
            return False, 0.0, {}
        matched_centers: Dict[str, Tuple[int, int]] = {}
        g_results = []
        g_scores = []
        for g in valid_groups:
            ok, sc = self._evaluate_group(sct, rule, g, matched_centers)
            g_results.append(ok)
            g_scores.append(sc)
        rule_ok = all(g_results) if rule.group_logic == "AND" else any(g_results)
        return rule_ok, (max(g_scores) if g_scores else 0.0), matched_centers

    def _execute_step(
        self,
        sct: mss.mss,
        rule: Rule,
        step: ActionStep,
        matched_centers: Dict[str, Tuple[int, int]],
        is_test: bool = False,
    ) -> bool:
        prefix = "[测试] " if is_test else f"[{rule.name}] "
        if step.type == "click_element":
            if step.source == "point":
                tx, ty = step.x + step.offset_x, step.y + step.offset_y
                click_at(tx, ty, button=step.button, restore_cursor=rule.restore_cursor)
                self.log_emitted.emit("OK", f"{prefix}点击固定点「{step.name}」坐标 {tx}, {ty}")
                return True

            eff_region = step.region or rule.region
            score, center = match_in_region(
                sct, self._cache, eff_region, step.template_abs_path(), step.grayscale
            )
            if center is None or score < step.threshold:
                self.log_emitted.emit(
                    "WARN",
                    f"{prefix}未找到目标元素「{step.name}」，匹配度 {score:.2f} 低于阈值 {step.threshold:.2f}",
                )
                return True
            tx, ty = center[0] + step.offset_x, center[1] + step.offset_y
            click_at(tx, ty, button=step.button, restore_cursor=rule.restore_cursor)
            self.log_emitted.emit("OK", f"{prefix}点击「{step.name}」中心坐标 {tx}, {ty}")
            return True

        if step.type == "wait_click_element":
            eff_region = step.region or rule.region
            deadline = time.time() + max(0.2, step.timeout)
            while (self._running or is_test) and time.time() < deadline:
                score, center = match_in_region(
                    sct, self._cache, eff_region, step.template_abs_path(), step.grayscale
                )
                if center and score >= step.threshold:
                    tx, ty = center[0] + step.offset_x, center[1] + step.offset_y
                    click_at(tx, ty, button=step.button, restore_cursor=rule.restore_cursor)
                    self.log_emitted.emit(
                        "OK", f"{prefix}等待命中并点击「{step.name}」坐标 {tx}, {ty}，匹配度 {score:.2f}"
                    )
                    return True
                time.sleep(0.1)
            self.log_emitted.emit("WARN", f"{prefix}等待「{step.name}」超时，已等待 {step.timeout:.1f} 秒")
            return step.on_timeout != "abort"

        if step.type == "click_pos":
            click_at(step.x, step.y, button=step.button, restore_cursor=rule.restore_cursor)
            self.log_emitted.emit("OK", f"{prefix}点击固定坐标 {step.x}, {step.y}")
            return True

        if step.type == "wait":
            end_t = time.time() + max(0.05, step.seconds)
            while (self._running or is_test) and time.time() < end_t:
                time.sleep(0.05)
            return True

        if step.type == "hotkey":
            if step.keys:
                send_hotkey(step.keys)
                self.log_emitted.emit("OK", f"{prefix}发送按键 {' + '.join(step.keys)}")
            return True

        return True

    def _loop(self):
        with mss.mss() as sct:
            while self._running:
                now = time.time()
                with self._lock:
                    active_rules = [
                        r for r in self._rules if r.enabled and r.id not in self._finished_ids
                    ]

                if not active_rules:
                    time.sleep(0.2)
                    continue

                did_work = False
                for rule in active_rules:
                    if not self._running:
                        break
                    if now < self._cooldown_until.get(rule.id, 0.0):
                        continue
                    if now < self._next_check.get(rule.id, 0.0):
                        continue

                    did_work = True
                    self._next_check[rule.id] = now + max(0.1, rule.interval)
                    count = self._run_counts.get(rule.id, 0)

                    try:
                        matched, score, centers = self._evaluate_rule(sct, rule)
                    except Exception as e:
                        self.log_emitted.emit("WARN", f"[{rule.name}] 检测异常: {e}")
                        continue

                    if matched:
                        if rule.hold_seconds > 0:
                            start_hold = self._hold_since.get(rule.id)
                            if start_hold is None:
                                self._hold_since[rule.id] = now
                                self.rule_status_changed.emit(
                                    rule.id, f"持续确认中...", score, count, False
                                )
                                continue
                            if now - start_hold < rule.hold_seconds:
                                self.rule_status_changed.emit(
                                    rule.id,
                                    f"持续确认 {now - start_hold:.1f}/{rule.hold_seconds:.1f}s",
                                    score,
                                    count,
                                    False,
                                )
                                continue
                        # 条件命中，执行动作链
                        self._hold_since[rule.id] = None
                        self.log_emitted.emit("INFO", f"[{rule.name}] 条件满足，开始执行动作链")
                        for step in rule.actions:
                            if not self._running:
                                break
                            keep_going = self._execute_step(sct, rule, step, centers)
                            if not keep_going:
                                break

                        count += 1
                        self._run_counts[rule.id] = count
                        cd = max(0.0, rule.cooldown)
                        self._cooldown_until[rule.id] = time.time() + cd

                        finished = (not rule.continuous) and (count >= max(1, rule.max_runs))
                        if finished:
                            self._finished_ids.add(rule.id)
                            self.log_emitted.emit(
                                "OK", f"[{rule.name}] 已完成设定的 {rule.max_runs} 次执行，自动停止"
                            )
                            self.rule_status_changed.emit(rule.id, "已完成", score, count, True)
                        else:
                            st_txt = "已触发，冷却中" if cd > 0 else "已触发"
                            self.rule_status_changed.emit(rule.id, st_txt, score, count, False)
                    else:
                        self._hold_since[rule.id] = None
                        self.rule_status_changed.emit(rule.id, "监控中", score, count, False)

                if not did_work:
                    time.sleep(0.05)
