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
# P1-5B 全局绘制方式：polygon_shapes（画布条目少 ~80%）
# ----------------------------------------------------------------------
def test_polygon_shapes_drawing_method_set_before_widgets():
    """import app 之后 CTk 的绘制方式必须是 polygon_shapes，且设置行在任何控件/类定义之前。"""
    import customtkinter as ctk
    import app  # noqa: F401  (import 即生效)

    assert ctk.DrawEngine.preferred_drawing_method == "polygon_shapes"
    set_line = APP_SRC.index('ctk.DrawEngine.preferred_drawing_method = "polygon_shapes"')
    assert set_line < APP_SRC.index("class ThumbOptionMenu")      # 模块级、建任何控件之前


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


# ----------------------------------------------------------------------
# P1-5A 表单同类型复用：结构不变只灌值（不销毁重建），变了才重建
# ----------------------------------------------------------------------
def _form_stub(tk_root, steps, selected=-1):
    """只建「步骤参数表单」这一个控件的 App 替身（不建整个 App）。"""
    import types
    import customtkinter as ctk
    from app import App

    holder = ctk.CTkFrame(tk_root)
    holder.pack()
    form = ctk.CTkScrollableFrame(holder)
    form.pack(fill="both", expand=True)
    stub = types.SimpleNamespace(
        step_form=form, script={"steps": steps}, selected_step=selected,
        form_widgets={}, form_spec={}, form_maps={},
        _form_roi=None, _form_templates=[], branch_rows=[], _branch_model_dirty=False,
        jump_hint=None, step_rows=[], _hl_index=None)
    for name in ("_render_step_form", "_form_signature", "_fill_step_form",
                 "_form_set_entry", "_form_show_option", "_fill_branch_rows",
                 "_form_row", "_form_field_text", "_form_field_number",
                 "_form_field_option", "_form_field_hotkey", "_form_field_key_list",
                 "_form_clear_button", "_form_template_picker", "_form_branch_cases",
                 "_form_roi_picker", "_form_jump_hint", "_refresh_jump_hint",
                 "_collect_form_into_step", "_collect_branch_cases",
                 "_entry", "_set_entry", "_template_names", "_current_form_step",
                 "_canvas_sync"):
        setattr(stub, name, types.MethodType(getattr(App, name), stub))
    stub._script_save = lambda *a, **k: None           # 「保存脚本」按钮的 command（不点）
    stub._add_branch_case = lambda *a, **k: None       # 「＋ 加一个分支」按钮的 command（不点）
    return holder, stub


def test_form_signature_splits_only_layout_changing_fields():
    """会增删字段的子模式 / 分支条数必须进签名；同结构的普通取值差异不影响签名。"""
    import types
    from app import App

    stub = types.SimpleNamespace()
    sig = lambda step: App._form_signature(stub, step)
    assert sig({"type": "find_pic", "threshold": 0.9}) == sig({"type": "find_pic"})
    assert sig({"type": "click"}) != sig({"type": "click", "target": "coords"})
    assert sig({"type": "find_color"}) != sig({"type": "find_color", "mode": "nearest"})
    assert sig({"type": "wait"}) != sig({"type": "wait", "mode": "stable"})
    assert sig({"type": "branch", "cases": [{}]}) == sig({"type": "branch"})      # 空 cases 也渲染 1 行
    assert sig({"type": "branch", "cases": [{}, {}]}) != sig({"type": "branch", "cases": [{}]})
    assert sig({"type": "key"}) != sig({"type": "goto"})


def test_fill_step_form_updates_values_in_place(tk_root):
    holder, stub = _form_stub(tk_root, [
        {"type": "click", "target": "last_match", "anchor_x": 0.2, "hold_ms": 123},
        {"type": "click", "target": "last_match", "anchor_x": 0.8, "hold_ms": 77,
         "button": "right"},
    ], selected=0)
    stub._render_step_form()
    kids = list(stub.step_form.winfo_children())
    anchor_entry = stub.form_widgets["anchor_x"]

    stub.selected_step = 1
    stub._render_step_form()
    assert list(stub.step_form.winfo_children()) == kids            # 一个控件都没重建
    assert stub.form_widgets["anchor_x"] is anchor_entry            # 还是同一个输入框对象
    assert anchor_entry.get() == "0.8"                              # 值已经换成新步骤的
    assert stub.form_widgets["hold_ms"].get() == "77"
    assert stub.form_widgets["button"].get() == "右键"
    assert stub._form_header.cget("text") == "第 2 步 · 点击"
    holder.destroy()


def test_render_step_form_rebuilds_when_signature_changes(tk_root):
    holder, stub = _form_stub(tk_root, [
        {"type": "click", "target": "last_match"},
        {"type": "click", "target": "coords", "x": 1, "y": 2},
        {"type": "wait", "mode": "fixed"},
    ], selected=0)
    stub._render_step_form()
    old_hold = stub.form_widgets["hold_ms"]

    stub.selected_step = 1
    stub._render_step_form()                                        # 子模式变了 → 必须重建
    assert "x" in stub.form_widgets and "anchor_x" not in stub.form_widgets
    assert stub.form_widgets["hold_ms"] is not old_hold

    stub.selected_step = 2
    stub._render_step_form()                                        # 类型变了 → 重建
    assert set(stub.form_widgets) == {"mode", "ms", "on_fail", "retry", "snapshot"}
    holder.destroy()


def test_template_pick_after_reuse_writes_to_current_step(tk_root):
    """表单被复用后，模板下拉回调必须写到「当前选中」的步骤，而不是建表时捕获的旧步骤。"""
    holder, stub = _form_stub(tk_root, [
        {"type": "find_pic", "templates": ["templates/old.png"]},
        {"type": "find_pic", "templates": []},
    ], selected=0)
    stub._refresh_step_list = lambda: None
    stub._highlight_step = lambda i: None
    stub._render_step_form()

    stub.selected_step = 1
    stub._render_step_form()
    stub.template_menu._pick({"label": "new.png", "path": None})    # 在「第 2 步」的界面上选模板
    assert stub.script["steps"][1]["templates"] == ["templates/new.png"]
    assert stub.script["steps"][0]["templates"] == ["templates/old.png"]
    holder.destroy()


# (「整表重建」用作对照的步骤, 同签名但字段缺省的步骤)
_FILL_PAIRS = [
    ({"type": "find_pic", "threshold": 0.77, "scales": [1.0, 1.1], "timeout_ms": 1234,
      "templates": ["templates/不存在_a.png"], "roi": [1, 2, 30, 40]},
     {"type": "find_pic"}),
    ({"type": "find_color", "colors": ["#112233"], "mode": "ratio", "min_ratio": 0.5,
      "tolerance": 20, "roi": [5, 6, 50, 60]},
     {"type": "find_color"}),
    ({"type": "find_color", "colors": ["#112233"], "mode": "nearest", "tolerance": 9},
     {"type": "find_color", "mode": "nearest"}),
    ({"type": "click", "target": "last_match", "anchor_x": 0.2, "dy_px": 12,
      "hold_ms": 100, "button": "right"},
     {"type": "click"}),
    ({"type": "click", "target": "coords", "x": 111, "y": 222},
     {"type": "click", "target": "coords"}),
    ({"type": "key", "key": "f", "hold_ms": 80, "repeat": 3, "interval_ms": 50},
     {"type": "key"}),
    ({"type": "burst", "keys": ["right", "e"], "duration_ms": 5000},
     {"type": "burst", "keys": ["q"]}),
    ({"type": "wait", "mode": "fixed", "ms": 750},
     {"type": "wait"}),
    ({"type": "wait", "mode": "stable", "stable_ms": 500, "timeout_ms": 9000, "diff": 15},
     {"type": "wait", "mode": "stable"}),
    ({"type": "if", "cond": "not_found", "goto": 3, "on_fail": "pause", "retry": 4},
     {"type": "if"}),
    ({"type": "goto", "target": 4},
     {"type": "goto"}),
    ({"type": "branch", "timeout_ms": 4000, "else_goto": 6,
      "cases": [{"templates": ["templates/不存在_a.png"], "goto": 2},
                {"templates": [], "goto": 3}]},
     {"type": "branch", "cases": [{"goto": 5}, {"templates": ["templates/不存在_b.png"], "goto": 1}]}),
]


@pytest.mark.parametrize("full,minimal", _FILL_PAIRS,
                         ids=[p[0]["type"] + ("-" + str(p[0].get("mode", p[0].get("target", "")))
                                              if p[0]["type"] in ("find_color", "click", "wait") else "")
                              for p in _FILL_PAIRS])
def test_fill_step_form_equivalent_to_rebuild(tk_root, full, minimal):
    """同签名切换走复用（fill），显示的每个字段 + 回写结果都必须和整表重建完全一致。

    覆盖每种类型 + 所有子模式 + 字段缺省（新步骤没有该键时回显默认值，不能把上一步的值留下来）。
    """
    import copy
    from app import App

    assert App._form_signature(None, full) == App._form_signature(None, minimal)

    # 路径 A：先按 full 建好整张表单，再切到同签名的 minimal → 走 _fill_step_form（不重建）
    holder_a, stub_a = _form_stub(tk_root, [copy.deepcopy(full), copy.deepcopy(minimal)], selected=0)
    stub_a._render_step_form()
    kids = list(stub_a.step_form.winfo_children())
    widgets = dict(stub_a.form_widgets)
    stub_a.selected_step = 1
    stub_a._render_step_form()
    assert list(stub_a.step_form.winfo_children()) == kids          # 没销毁重建
    assert stub_a.form_widgets == widgets                            # 控件对象还是同一批
    shown_fill = {k: w.get() for k, w in stub_a.form_widgets.items()}
    tpl_fill = stub_a.template_menu.get() if stub_a.template_menu is not None else None
    stub_a._collect_form_into_step()
    via_fill = stub_a.script["steps"][1]

    # 路径 B：对着 minimal 从零建表（原路径，整表重建）→ 同样的收集
    holder_b, stub_b = _form_stub(tk_root, [copy.deepcopy(minimal), copy.deepcopy(full)], selected=0)
    stub_b._render_step_form()
    shown_build = {k: w.get() for k, w in stub_b.form_widgets.items()}
    tpl_build = stub_b.template_menu.get() if stub_b.template_menu is not None else None
    stub_b._collect_form_into_step()
    via_build = stub_b.script["steps"][0]

    assert shown_fill == shown_build
    assert tpl_fill == tpl_build
    assert via_fill == via_build
    holder_a.destroy()
    holder_b.destroy()


# ----------------------------------------------------------------------
# P2-1 切页卸载：只留当前页挂 grid（mapped），其余页 grid_remove
# ----------------------------------------------------------------------
def test_show_page_unmaps_other_pages(tk_root):
    """切页后只有当前页还挂在 grid 里；其余页摘掉（unmapped 不参与最小化还原的整树重排），切回来能复位。"""
    import types
    import customtkinter as ctk
    from app import App, ACCENT, MUTED

    host = ctk.CTkFrame(tk_root)
    host.pack()
    host.grid_rowconfigure(0, weight=1)
    host.grid_columnconfigure(0, weight=1)
    pages = {}
    for key in ("a", "b", "c"):
        page = ctk.CTkFrame(host)
        page.grid(row=0, column=0, sticky="nsew")        # 建时全 grid（和 _build_shell 一样）
        pages[key] = page
    nav = {k: ctk.CTkButton(host, text=k) for k in pages}
    stub = types.SimpleNamespace(pages=pages, nav_buttons=nav)
    stub._show_page = types.MethodType(App._show_page, stub)

    stub._show_page("a")
    assert [k for k, p in pages.items() if p.grid_info()] == ["a"]      # 其余页被 grid_remove
    assert pages["b"].winfo_manager() == ""

    stub._show_page("b")
    assert [k for k, p in pages.items() if p.grid_info()] == ["b"]
    info = pages["b"].grid_info()
    assert info.get("row") == 0 and info.get("column") == 0
    assert set(info.get("sticky")) == set("nsew")        # Tk 会把 "nsew" 归一成 "nesw"，按集合比
    assert nav["b"].cget("text_color") == ACCENT and nav["a"].cget("text_color") == MUTED

    stub._show_page("a")                                # 切回来：重新挂回同一格
    assert [k for k, p in pages.items() if p.grid_info()] == ["a"]
    assert nav["a"].cget("text_color") == ACCENT
    host.destroy()