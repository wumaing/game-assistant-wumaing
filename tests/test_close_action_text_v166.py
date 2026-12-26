# -*- coding: utf-8 -*-
"""v1.6.6：设置页「点 × 的行为」下拉文案改为「最小化到托盘」，与托盘行为一致。

app.py 里下拉 values / 回显 / 保存比较是 3 处独立字面量，任意一处漏改都会让
「选最小化 → 保存后变回收 复真正退出」或回显错乱，这里做源码级护栏。
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from modules import config

ROOT = Path(__file__).resolve().parents[1]
APP_SRC = (ROOT / "app.py").read_text(encoding="utf-8")

MIN_TEXT = "最小化到托盘"
MAX_TEXT = "真正退出"


def test_close_action_dropdown_text_is_tray_not_taskbar():
    assert f'values=["{MAX_TEXT}", "{MIN_TEXT}"]' in APP_SRC
    assert "最小化到任务栏" not in APP_SRC
    assert "收到任务栏" not in APP_SRC


def test_close_action_three_literals_are_consistent():
    # 回显：config value -> 下拉显示文案
    assert f'.set("{MIN_TEXT}" if close_action == "minimize" else "{MAX_TEXT}")' in APP_SRC
    # 保存：下拉显示文案 -> config value（不依赖下拉顺序，直接比较文案）
    assert f'== "{MIN_TEXT}" else "exit"' in APP_SRC
    # config 层取值不变，老配置仍兼容
    assert config.DEFAULT_CONFIG["settings"]["close_action"] == "exit"