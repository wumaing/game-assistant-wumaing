# -*- coding: utf-8 -*-
"""v1.6.6 性能重构的回归测试（控件的增量刷新 / 复用 / 分层重绘）。

这些用例只创建被测的那一个控件（不建整个 App），有图形环境才跑；
没有显示环境时整组 skip，不影响其它纯逻辑用例。
"""
from __future__ import annotations

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP_SRC = open(os.path.join(ROOT, "app.py"), encoding="utf-8").read()


@pytest.fixture(scope="module")
def tk_root():
    """一个真实的 CTk 根窗口；拿不到就 skip 整组。"""
    ctk = pytest.importorskip("customtkinter")
    try:
        root = ctk.CTk()
    except Exception as exc:                       # 无图形环境的 CI / 服务器
        pytest.skip(f"没有可用的图形环境：{exc}")
    root.withdraw()
    yield root
    try:
        root.destroy()
    except Exception:
        pass


# ----------------------------------------------------------------------
# ThumbOptionMenu._root 遮蔽 bug：第二次打开模板下拉直接 TypeError
# ----------------------------------------------------------------------
def test_thumb_menu_uses_menu_root_not_misc_root():
    """不能再用 self._root 当实例属性：它盖住了 tkinter.Misc._root 方法。"""
    assert "self._root =" not in APP_SRC
    assert "self._menu_root = self.winfo_toplevel()" in APP_SRC


def test_thumb_menu_can_open_twice(tk_root):
    """打开 → 关闭 → 再打开，不能抛 TypeError: 'App' object is not callable。"""
    import customtkinter as ctk
    from app import ThumbOptionMenu

    holder = ctk.CTkFrame(tk_root)
    holder.pack()
    menu = ThumbOptionMenu(holder, [{"label": "未选模板", "path": None}], width=140)
    menu.pack()
    tk_root.update_idletasks()

    menu._open()
    tk_root.update_idletasks()
    assert menu._menu is not None
    menu._close()
    tk_root.update_idletasks()

    menu._open()                                   # 修复前：第二次 _open 抛 TypeError
    tk_root.update_idletasks()
    assert menu._menu is not None
    menu._close()
    tk_root.update_idletasks()

    # Misc._root 方法仍然可用（没被实例属性遮蔽）
    assert callable(menu._root)
    assert menu._root() is tk_root
    holder.destroy()


# ----------------------------------------------------------------------
# P1-1 步骤高亮增量：只改「旧高亮行 + 新高亮行」
# ----------------------------------------------------------------------
class _FakeWidget:
    def __init__(self):
        self.calls = []

    def configure(self, **kw):
        self.calls.append(kw)


def _fake_rows(n: int):
    return [{"index": i, "frame": _FakeWidget(), "stripe": _FakeWidget(), "num": _FakeWidget()}
            for i in range(n)]


def _row_calls(row) -> int:
    return len(row["frame"].calls) + len(row["stripe"].calls) + len(row["num"].calls)


def _reset_calls(rows):
    for row in rows:
        for key in ("frame", "stripe", "num"):
            row[key].calls.clear()


def test_highlight_only_touches_old_and_new_row():
    import types
    from app import App, ACCENT

    rows = _fake_rows(19)
    stub = types.SimpleNamespace(step_rows=rows, _hl_index=None, selected_step=-1)
    stub._set_step_row_state = types.MethodType(App._set_step_row_state, stub)

    App._highlight_step(stub, 5)                       # 从无高亮 → 高亮第 5 行
    assert stub._hl_index == 5
    assert _row_calls(rows[5]) == 3
    assert sum(_row_calls(r) for i, r in enumerate(rows) if i != 5) == 0
    assert rows[5]["frame"].calls[-1]["border_color"] == "#2a5a4f"

    _reset_calls(rows)
    App._highlight_step(stub, 7)                       # 换行：旧行恢复 + 新行点亮 = 6 次
    assert _row_calls(rows[5]) == 3 and _row_calls(rows[7]) == 3
    assert sum(_row_calls(r) for i, r in enumerate(rows) if i not in (5, 7)) == 0
    assert rows[5]["frame"].calls[-1]["border_color"] == "#1c2634"
    assert rows[5]["num"].calls[-1]["fg_color"] == "transparent"
    assert rows[7]["num"].calls[-1]["fg_color"] == ACCENT

    _reset_calls(rows)
    App._highlight_step(stub, 7)                       # 同一行重复调用：不碰控件
    assert sum(_row_calls(r) for r in rows) == 0

    _reset_calls(rows)
    App._highlight_step(stub, -1)                      # 清掉高亮：只恢复旧行
    assert _row_calls(rows[7]) == 3 and stub._hl_index is None
    assert sum(_row_calls(r) for i, r in enumerate(rows) if i != 7) == 0


def test_highlight_state_reset_when_rows_rebuilt():
    """行重建后所有行都是默认态，_hl_index 必须归零，否则会漏亮新行。"""
    assert "self._hl_index = None" in APP_SRC