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


def test_thumb_menu_reuses_cached_window(tk_root):
    """P1-3：菜单窗口只建一次，关闭只 withdraw，再打开复用同一个窗口。"""
    import customtkinter as ctk
    from app import ThumbOptionMenu

    holder = ctk.CTkFrame(tk_root)
    holder.pack()
    items = [{"label": "未选模板", "path": None},
             {"label": "a.png", "path": None},
             {"label": "b.png", "path": None}]
    menu = ThumbOptionMenu(holder, items, width=140)
    menu.pack()
    tk_root.update_idletasks()

    menu._open()
    first_win = menu._menu
    assert first_win is not None and first_win is menu._menu_cache
    assert len(menu._menu_rows) == 3
    menu._close()
    tk_root.update_idletasks()
    assert menu._menu is None

    menu.set("b.png")                              # 关了之后换值 → 重开时高亮要跟着挪
    menu._open()
    tk_root.update_idletasks()
    assert menu._menu is first_win                 # 同一个窗口，没有重建
    assert menu._menu_sel == "b.png"
    assert menu._menu_rows[2][0].cget("fg_color") == "#17352e"
    assert menu._menu_rows[0][0].cget("fg_color") == "transparent"
    menu._close()
    tk_root.update_idletasks()

    menu.set("未选模板")
    menu._open()
    tk_root.update_idletasks()
    assert menu._menu_sel == "未选模板"
    assert menu._menu_rows[0][0].cget("fg_color") == "#17352e"
    assert menu._menu_rows[2][0].cget("fg_color") == "transparent"
    menu._close()
    holder.destroy()


def test_thumb_menu_pick_invokes_constructor_command(tk_root):
    """选中某项要真的调到构造时传的 command。

    回归：CTkButton.__init__ 会把 self._command 覆盖成它自己的按钮回调（_toggle），
    旧实现把用户回调也存在 self._command，_pick 时变成 _toggle(值, item) → TypeError，
    下拉看着选上了但回调（写回 step、刷新列表）根本没跑。
    """
    import customtkinter as ctk
    from app import ThumbOptionMenu

    holder = ctk.CTkFrame(tk_root)
    holder.pack()
    picked = []
    items = [{"label": "未选模板", "path": None}, {"label": "a.png", "path": None}]
    menu = ThumbOptionMenu(holder, items, command=lambda v, it: picked.append((v, it)),
                           width=140, current="未选模板")
    menu.pack()
    tk_root.update_idletasks()

    menu._pick(items[1])                           # 和点击菜单行完全同一条路径
    assert picked == [("a.png", items[1])]
    assert menu.get() == "a.png"
    assert menu.cget("text") == "a.png"
    assert callable(menu._command) and menu._command == menu._toggle   # 按钮点击回调没被动过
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


# ----------------------------------------------------------------------
# P1-2 画布：底图缓存 + 叠加层分层 + 拖 ROI 只改矩形坐标
# ----------------------------------------------------------------------
def _canvas_fixture(tk_root):
    import customtkinter as ctk
    import numpy as np
    from modules.ui_canvas import ScreenCanvas

    holder = ctk.CTkFrame(tk_root)
    holder.pack()
    cv = ScreenCanvas(holder, width=300, max_height=200)      # 默认 view 模式
    cv.pack()
    cv.shot = np.zeros((540, 960, 3), dtype=np.uint8)
    cv.redraw()
    tk_root.update_idletasks()
    return holder, cv


def test_canvas_reuses_base_photo_across_marks_and_mode(tk_root):
    holder, cv = _canvas_fixture(tk_root)
    photo1 = cv._photo
    base_items = cv.canvas.find_withtag("base")
    assert len(base_items) == 1

    cv.set_marks([{"kind": "roi", "box": [10, 10, 100, 100],
                   "color": "#2fd6b0", "label": "识别区域"}])
    assert cv._photo is photo1                       # 底图没被重建
    cv.set_mode("roi", "拖框圈识别区域")
    assert cv._photo is photo1
    cv.set_marks([{"kind": "point", "xy": (100, 100), "color": "#ffb020"}])
    assert cv._photo is photo1
    assert cv.canvas.find_withtag("base") == base_items
    cv.set_marks([])
    assert cv._photo is photo1

    # 换了新截图才重建底图
    cv.shot = cv.shot.copy()
    cv.redraw()
    assert cv._photo is not photo1
    holder.destroy()


def test_canvas_roi_drag_moves_only_the_rectangle(tk_root):
    import types
    holder, cv = _canvas_fixture(tk_root)
    moved = []
    cv.on_roi_moved = lambda box: moved.append(list(box))
    cv.set_marks([{"kind": "roi", "box": [100, 100, 300, 300],
                   "color": "#2fd6b0", "label": "识别区域"}])
    photo1 = cv._photo
    rect_id = cv.canvas.find_withtag("overlay")[0]   # 第一个叠加 item 就是 ROI 矩形

    cv._on_press(types.SimpleNamespace(x=50, y=50))    # 按在框内（view 模式拖已有框）
    cv._on_drag(types.SimpleNamespace(x=60, y=55))
    assert cv._photo is photo1                         # 拖动过程中底图不重建
    assert cv._drag["mark"]["box"] == [132, 116, 332, 316]
    x1, y1, x2, y2 = cv.canvas.coords(rect_id)
    assert abs(x1 - 132 * 0.3125) < 0.01 and abs(y2 - 316 * 0.3125) < 0.01
    cv._on_release(types.SimpleNamespace(x=60, y=55))
    assert moved == [[132, 116, 332, 316]]
    holder.destroy()


# ----------------------------------------------------------------------
# P1-4 步骤列表增量刷新：复用行控件，只原地更新
# ----------------------------------------------------------------------
def _step_list_stub(tk_root, steps):
    import types
    import customtkinter as ctk
    from app import App

    holder = ctk.CTkFrame(tk_root)
    holder.pack()
    step_list = ctk.CTkScrollableFrame(holder)
    step_list.pack(fill="both", expand=True)
    step_empty = ctk.CTkLabel(step_list, text="空")
    stub = types.SimpleNamespace(
        step_list=step_list, step_empty=step_empty, step_rows=[], _hl_index=None,
        selected_step=-1, script={"steps": list(steps)},
        _STEP_BADGE_COLORS=App._STEP_BADGE_COLORS)
    for name in ("_refresh_step_list", "_build_step_row", "_update_step_row",
                 "_update_step_thumb", "_bind_step_row", "_highlight_step",
                 "_set_step_row_state"):
        setattr(stub, name, types.MethodType(getattr(App, name), stub))
    stub.deleted = []
    stub.moved = []
    stub._delete_step = lambda i: stub.deleted.append(i)
    stub._move_step = lambda i, d: stub.moved.append((i, d))
    for cb in ("_on_step_press", "_on_step_motion", "_on_step_release",
               "_on_step_enter", "_on_step_leave"):
        setattr(stub, cb, lambda *a, **k: None)
    return holder, stub


def _row_buttons(frame):
    import customtkinter as ctk
    return [w for w in frame.winfo_children() if isinstance(w, ctk.CTkButton)]


def test_refresh_step_list_reuses_row_widgets(tk_root):
    holder, stub = _step_list_stub(tk_root, [
        {"type": "click", "target": "last_match"},
        {"type": "wait", "mode": "fixed", "ms": 500},
        {"type": "click", "target": "coords", "x": 10, "y": 20},
    ])
    stub._refresh_step_list()
    first = [r["frame"] for r in stub.step_rows]
    assert [r["num"].cget("text") for r in stub.step_rows] == ["01", "02", "03"]
    assert stub.step_rows[1]["badge"].cget("text") == "等待"

    # 改内容再刷：行对象一个都没换（没有销毁重建），文字/徽标原地更新
    stub.script["steps"][1] = {"type": "find_pic", "templates": []}
    stub._refresh_step_list()
    assert [r["frame"] for r in stub.step_rows] == first
    assert stub.step_rows[1]["badge"].cget("text") == "找图"
    assert stub.step_rows[1]["thumb"] is not None          # 找图步出现缩略图（缺图占位）
    assert stub.step_rows[1]["summary"].cget("text").startswith("未选模板")

    # 删掉一步：少的那一行销毁，前面的行原地接管新内容与新序号（行是按下标复用的）
    stub.script["steps"].pop(0)
    stub._refresh_step_list()
    assert [r["frame"] for r in stub.step_rows] == first[:2]
    assert [r["num"].cget("text") for r in stub.step_rows] == ["01", "02"]
    assert [r["index"] for r in stub.step_rows] == [0, 1]
    assert not first[2].winfo_exists()
    assert stub.step_rows[0]["thumb"] is not None          # 第 01 步现在是找图 → 有缩略图
    assert stub.step_rows[1]["thumb"] is None              # 第 02 步是点击 → 缩略图已移除

    # 行被复用后，按钮命令必须按 item["index"] 的当前值走，不能用创建时的旧下标
    buttons = _row_buttons(stub.step_rows[0]["frame"])
    assert len(buttons) == 3
    buttons[0]._command()                                  # ✕ → _delete_step(0)
    buttons[1]._command()                                  # ↓ → _move_step(0, 1)
    buttons[2]._command()                                  # ↑ → _move_step(0, -1)
    assert stub.deleted == [0]
    assert stub.moved == [(0, 1), (0, -1)]

    # 清空步骤：行全部销毁，空提示回来
    stub.script["steps"].clear()
    stub._refresh_step_list()
    assert stub.step_rows == []
    assert stub.step_empty.winfo_manager() == "pack"
    holder.destroy()