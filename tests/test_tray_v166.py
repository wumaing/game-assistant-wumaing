# -*- coding: utf-8 -*-
"""v1.6.6 需求4：最小化进系统托盘 + 单击恢复置前 + 右键菜单「显示主界面 / 退出」+ 退出清理。

- TrayIcon 真实消息窗行为测试（Windows + pywin32 可用时）：post 托盘消息验证回调派发；
- App 侧用假 self 验证 <Unmap>/<Configure>/_restore_from_tray/_on_close 的分支；
- 源码护栏钉住接线（protocol / bind / _poll 事件分支）。
"""
from __future__ import annotations

import ctypes
import os
import queue
import sys
import threading
import time
import types
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app as app_module
from app import App
from modules import tray as tray_module

ROOT = Path(__file__).resolve().parents[1]


def _wait_until(pred, timeout=2.0):
    end = time.time() + timeout
    while time.time() < end:
        if pred():
            return True
        time.sleep(0.01)
    return pred()


# ---------------------------------------------------------------------------
# TrayIcon：参数校验 / 回调安全 / 真实消息窗行为
# ---------------------------------------------------------------------------
def test_tray_start_rejects_missing_icon_file(tmp_path):
    tray = tray_module.TrayIcon("")
    assert tray.start() is False
    assert not tray.is_alive()
    tray2 = tray_module.TrayIcon(str(tmp_path / "没有这个文件.ico"))
    assert tray2.start() is False
    # 没启动也能安全 stop / 重复 stop
    tray.stop()
    tray2.stop()


def test_tray_menu_texts_match_requirement():
    assert tray_module.MENU_SHOW_TEXT == "显示主界面"
    assert tray_module.MENU_EXIT_TEXT == "退出"


def test_tray_fire_swallows_callback_errors():
    logs = []

    def boom():
        raise RuntimeError("回调炸了")

    tray = tray_module.TrayIcon("", log=types.SimpleNamespace(info=logs.append))
    tray._fire(boom)          # 不抛异常
    tray._fire(None)
    assert any("托盘回调执行失败" in t for t in logs)


@pytest.mark.skipif(sys.platform != "win32" or tray_module.win32gui is None,
                    reason="仅 Windows + pywin32")
def test_tray_menu_has_show_and_exit_items():
    icon = str(ROOT / "assets" / "icon.ico")
    tray = tray_module.TrayIcon(icon)
    menu = tray._build_menu()
    try:
        assert tray_module.win32gui.GetMenuItemCount(menu) == 2
        user32 = ctypes.windll.user32
        buf = ctypes.create_unicode_buffer(64)
        # MF_BYCOMMAND = 0x0
        user32.GetMenuStringW(menu, tray_module.MENU_SHOW_ID, buf, 64, 0)
        assert buf.value == "显示主界面"
        user32.GetMenuStringW(menu, tray_module.MENU_EXIT_ID, buf, 64, 0)
        assert buf.value == "退出"
    finally:
        tray_module.win32gui.DestroyMenu(menu)


@pytest.mark.skipif(sys.platform != "win32" or tray_module.win32gui is None,
                    reason="仅 Windows + pywin32")
def test_tray_dispatches_show_and_exit_messages():
    icon = str(ROOT / "assets" / "icon.ico")
    events = []
    tray = tray_module.TrayIcon(icon, on_show=lambda: events.append("show"),
                                on_exit=lambda: events.append("exit"))
    assert tray.start() is True
    try:
        assert tray._ready.wait(2.0), "托盘消息窗未在 2s 内就绪"
        hwnd = tray._hwnd
        if not hwnd:
            pytest.skip("当前会话无法创建托盘窗口（无桌面环境）")
        # 左键单击托盘图标 → on_show
        tray_module.win32gui.PostMessage(hwnd, tray_module.WM_TRAY_NOTIFY, 0,
                                         tray_module.win32con.WM_LBUTTONUP)
        assert _wait_until(lambda: "show" in events), "单击托盘图标没有触发 on_show"
        # 右键菜单「显示主界面」→ WM_COMMAND
        tray_module.win32gui.PostMessage(hwnd, tray_module.win32con.WM_COMMAND,
                                         tray_module.MENU_SHOW_ID, 0)
        assert _wait_until(lambda: events.count("show") >= 2)
        # 右键菜单「退出」→ WM_COMMAND
        tray_module.win32gui.PostMessage(hwnd, tray_module.win32con.WM_COMMAND,
                                         tray_module.MENU_EXIT_ID, 0)
        assert _wait_until(lambda: "exit" in events), "右键「退出」没有触发 on_exit"
    finally:
        tray.stop()
    assert not tray.is_alive()
    assert tray._hwnd is None


# ---------------------------------------------------------------------------
# App 侧：假 self 驱动的分支测试
# ---------------------------------------------------------------------------
class FakeEvent:
    def __init__(self, widget):
        self.widget = widget


class FakeTray:
    def __init__(self):
        self.stop_calls = 0

    def stop(self):
        self.stop_calls += 1


class FakeSelf:
    """只实现 _on_close / _restore_from_tray / _on_window_* 用到的那几个方法。"""

    def __init__(self, close_action="exit", zoomed=False):
        self.cfg = {"settings": {"close_action": close_action}}
        self._tray_hidden = False
        self._win_zoomed = zoomed
        self.tray = FakeTray()
        self.mouse_hotkey = None
        self.logs = []
        self.calls = []
        self.destroyed = False
        self._after = []

    # 替身
    def _log(self, text):
        self.logs.append(text)

    def _stop_all_backend(self):
        self.calls.append("stop_all_backend")
        return False

    def state(self, newstate=None):
        if newstate is not None:
            self.calls.append(("state", newstate))
        return "zoomed" if self._win_zoomed else "normal"

    def withdraw(self):
        self.calls.append("withdraw")

    def deiconify(self):
        self.calls.append("deiconify")

    def iconify(self):
        self.calls.append("iconify")

    def lift(self):
        self.calls.append("lift")

    def focus_force(self):
        self.calls.append("focus_force")

    def attributes(self, name, value):
        self.calls.append(("attributes", name, value))

    def after(self, ms, fn):
        self._after.append((ms, fn))

    def destroy(self):
        self.destroyed = True
        self.calls.append("destroy")


def _fake_keyboard(monkeypatch):
    calls = []
    mod = types.SimpleNamespace(unhook_all_hotkeys=lambda: calls.append("unhook_hotkeys"))
    monkeypatch.setitem(sys.modules, "keyboard", mod)
    return calls


def test_unmap_iconic_withdraws_to_tray():
    fake = FakeSelf()
    fake.state = lambda newstate=None: "iconic"
    app_module.App._on_window_unmap(fake, FakeEvent(fake))
    assert fake.calls == ["withdraw"]
    assert fake._tray_hidden is True
    assert any("托盘" in t for t in fake.logs)


def test_unmap_ignores_child_widget_and_non_iconic_states():
    fake = FakeSelf()
    app_module.App._on_window_unmap(fake, FakeEvent(object()))   # 子控件冒上来的
    assert fake.calls == []
    assert fake._tray_hidden is False

    # 窗口正常态（withdraw() 触发的第二次 <Unmap> 也是这个状态）不处理
    fake.state = lambda newstate=None: "withdrawn"
    app_module.App._on_window_unmap(fake, FakeEvent(fake))
    assert fake.calls == []
    assert fake._tray_hidden is False


def test_configure_tracks_zoomed_only_for_self():
    fake = FakeSelf(zoomed=True)
    app_module.App._on_window_configure(fake, FakeEvent(object()))
    assert fake._win_zoomed is True          # 子控件事件不改状态

    fake.state = lambda newstate=None: "normal"
    app_module.App._on_window_configure(fake, FakeEvent(fake))
    assert fake._win_zoomed is False


def test_restore_from_tray_shows_and_raises_window():
    fake = FakeSelf(zoomed=True)
    fake._tray_hidden = True
    app_module.App._restore_from_tray(fake)
    assert fake._tray_hidden is False
    assert fake.calls[:2] == ["deiconify", ("state", "zoomed")]
    assert "lift" in fake.calls and "focus_force" in fake.calls
    assert ("attributes", "-topmost", True) in fake.calls
    # 短暂置顶后要取消
    assert fake._after and fake._after[-1][0] == 60
    fake._after[-1][1]()
    assert ("attributes", "-topmost", False) in fake.calls


def test_restore_from_tray_keeps_normal_size_when_not_zoomed():
    fake = FakeSelf(zoomed=False)
    app_module.App._restore_from_tray(fake)
    assert ("state", "zoomed") not in fake.calls


def test_close_with_minimize_action_just_iconifies():
    fake = FakeSelf(close_action="minimize")
    app_module.App._on_close(fake)
    assert fake.calls == ["iconify"]
    assert fake.destroyed is False
    assert fake.tray.stop_calls == 0


def test_tray_exit_forces_full_cleanup_even_when_close_action_is_minimize(monkeypatch):
    fake = FakeSelf(close_action="minimize")
    kb_calls = _fake_keyboard(monkeypatch)
    release_calls = []
    monkeypatch.setattr(app_module.inputs, "release_all", lambda: release_calls.append(1))

    class FakeMouseHook:
        def __init__(self):
            self.stopped = 0

        def stop(self):
            self.stopped += 1

    hook = FakeMouseHook()
    fake.mouse_hotkey = hook
    tray = fake.tray

    app_module.App._on_close(fake, force_exit=True)

    assert "iconify" not in fake.calls
    assert "stop_all_backend" in fake.calls
    assert kb_calls == ["unhook_hotkeys"]
    assert hook.stopped == 1 and fake.mouse_hotkey is None
    assert release_calls == [1]
    assert tray.stop_calls == 1 and fake.tray is None
    assert fake.destroyed is True
    assert fake._tray_hidden is False


def test_close_with_default_exit_action_cleans_everything(monkeypatch):
    fake = FakeSelf(close_action="exit")
    _fake_keyboard(monkeypatch)
    monkeypatch.setattr(app_module.inputs, "release_all", lambda: None)
    tray = fake.tray
    app_module.App._on_close(fake)
    assert "iconify" not in fake.calls
    assert "stop_all_backend" in fake.calls
    assert tray.stop_calls == 1
    assert fake.tray is None
    assert fake.destroyed is True


def test_start_tray_queues_events_for_main_thread(monkeypatch):
    created = {}

    class FakeTrayIcon:
        def __init__(self, icon_path, tip="", on_show=None, on_exit=None, log=None):
            created["icon"] = icon_path
            created["tip"] = tip
            created["on_show"] = on_show
            created["on_exit"] = on_exit

        def start(self):
            return True

    monkeypatch.setattr(app_module.tray_module, "TrayIcon", FakeTrayIcon)
    fake = types.SimpleNamespace(
        tray=None,
        ui_events=queue.Queue(),
        _log=lambda text: None,
    )
    app_module.App._start_tray(fake)
    assert fake.tray is not None
    assert created["tip"] == "游戏助手"
    assert created["icon"].endswith("icon.ico")
    created["on_show"]()
    created["on_exit"]()
    assert fake.ui_events.get_nowait() == ("tray", "show")
    assert fake.ui_events.get_nowait() == ("tray", "exit")


# ---------------------------------------------------------------------------
# 源码护栏：接线不能被改断
# ---------------------------------------------------------------------------
def test_source_wires_tray_and_minimize_flow():
    src = (ROOT / "app.py").read_text(encoding="utf-8")
    assert "def _start_tray(self):" in src
    assert 'self.bind("<Unmap>", self._on_window_unmap)' in src
    assert 'self.bind("<Configure>", self._on_window_configure)' in src
    assert '"tray", "show"' in src and '"tray", "exit"' in src
    assert "self._restore_from_tray()" in src
    assert "self._on_close(force_exit=True)" in src
    assert "def _on_close(self, force_exit: bool = False):" in src
    assert 'if close_action == "minimize" and not force_exit:' in src
    assert "self.tray.stop()" in src
    # 窗口已销毁时 _poll 不能再排下一次
    tray_branch = src.split('elif kind == "tray":', 1)[1].split("except queue.Empty:", 1)[0]
    assert "return" in tray_branch
    # 托盘线程回调只塞队列，不碰 Tk
    start_body = src.split("def _start_tray(self):", 1)[1].split("\n    def ", 1)[0]
    assert "ui_events.put" in start_body
    assert "self.after" not in start_body