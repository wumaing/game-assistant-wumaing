# -*- coding: utf-8 -*-
"""v1.6.6 需求1：图色脚本「▶ 运行 / 运行中…」按钮运行中也能点击停止。

不启动 Tk：用鸭子类型的假 self 直接调用 App 上的未绑定方法。
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import App

ROOT = Path(__file__).resolve().parents[1]


class FakeWidget:
    def __init__(self):
        self.calls = []
        self.options = {}

    def configure(self, **kwargs):
        self.calls.append(kwargs)
        self.options.update(kwargs)


class FakeRunner:
    def __init__(self, alive=True):
        self.alive = alive
        self.stop_calls = 0

    def is_alive(self):
        return self.alive

    def stop(self):
        self.stop_calls += 1


class FakeSelf:
    def __init__(self, runner=None):
        self.runner = runner
        self.started = []
        self.stops = 0
        self.logs = []
        self.script = {"steps": [{"type": "wait", "seconds": 1}]}
        self.script_run_btn = FakeWidget()
        self.script_status = FakeWidget()

    # 替身：只记录调用，不真正起线程 / 不写界面
    def _script_start(self, single=False):
        self.started.append(single)

    def _script_stop(self):
        self.stops += 1
        if self.runner and self.runner.is_alive():
            self.runner.stop()

    def _log(self, text):
        self.logs.append(text)


def test_run_button_is_wired_to_toggle_handler():
    app_src = (ROOT / "app.py").read_text(encoding="utf-8")
    assert "command=self._on_run_btn_click)" in app_src
    # 不能再写死成「只会启动」的旧接线
    assert "command=lambda: self._script_start(False))" not in app_src


def test_click_starts_script_when_idle():
    fake = FakeSelf(runner=None)
    App._on_run_btn_click(fake)
    assert fake.started == [False]
    assert fake.stops == 0


def test_click_starts_script_when_previous_runner_finished():
    fake = FakeSelf(runner=FakeRunner(alive=False))
    App._on_run_btn_click(fake)
    assert fake.started == [False]
    assert fake.stops == 0


def test_click_stops_running_script_instead_of_starting_again():
    runner = FakeRunner(alive=True)
    fake = FakeSelf(runner=runner)
    App._on_run_btn_click(fake)
    assert runner.stop_calls == 1          # 走的是与「■ 停止」按钮相同的 runner.stop()
    assert fake.stops == 1
    assert fake.started == []              # 运行中点击绝不重复启动


def test_repeated_clicks_while_stopping_never_restart():
    # 已经请求停止但后台线程还没退出（is_alive 仍为 True）：连点只能继续请求停止
    runner = FakeRunner(alive=True)
    fake = FakeSelf(runner=runner)
    for _ in range(5):
        App._on_run_btn_click(fake)
    assert fake.started == []
    assert runner.stop_calls == 5


def test_click_after_done_event_restarts():
    runner = FakeRunner(alive=True)
    fake = FakeSelf(runner=runner)
    App._on_run_btn_click(fake)            # 第一次：停
    runner.alive = False                   # 线程收尾
    App._on_run_btn_click(fake)            # 第二次：重新启动
    assert fake.stops == 1
    assert fake.started == [False]


def test_run_button_stays_clickable_while_running():
    # 运行期间只改文字/配色，不能把按钮置灰禁用
    app_src = (ROOT / "app.py").read_text(encoding="utf-8")
    assert 'text="运行中…"' in app_src
    for line in app_src.splitlines():
        if "script_run_btn" in line and "configure" in line:
            assert "state" not in line, f"运行中不应禁用运行按钮：{line.strip()}"
            assert "disabled" not in line


def test_done_event_restores_run_button_and_status():
    fake = FakeSelf()
    App._script_done(fake)
    assert fake.script_run_btn.calls[-1]["text"] == "▶  运行"
    assert fake.script_status.calls[-1]["text"] == "已停止"


def test_stop_button_still_uses_same_stop_method():
    app_src = (ROOT / "app.py").read_text(encoding="utf-8")
    assert "command=self._script_stop)" in app_src
    # F8 热键启停仍走 _script_toggle → _script_stop，与运行按钮同一终点
    assert 'self._script_toggle("hotkey")' in app_src