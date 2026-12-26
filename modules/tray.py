# -*- coding: utf-8 -*-
"""系统托盘图标（v1.6.6）。

纯 pywin32 实现（项目已有依赖，零新增包）：
- 独立 daemon 线程 + 隐藏消息窗，用 Shell_NotifyIcon 挂图标；
- 左键单击 → on_show；
- 右键 → 弹出菜单「显示主界面」「退出」；
- stop() 发 WM_CLOSE，消息循环退出时 NIM_DELETE 移除图标，不留幽灵图标；
- 资源管理器重启（TaskbarCreated 广播）自动重新挂上图标。

回调（on_show / on_exit）在托盘线程里执行：只允许往线程安全队列塞事件，
不要在回调里直接碰 Tk 控件（和 keyboard 热键回调同一约定）。
"""
from __future__ import annotations

import os
import threading

try:
    import win32api
    import win32con
    import win32gui
except Exception:  # pragma: no cover - 非 Windows / 缺少 pywin32
    win32api = win32con = win32gui = None

WM_TRAY_NOTIFY = (win32con.WM_USER + 20) if win32con else 1044
MENU_SHOW_ID = 1001
MENU_EXIT_ID = 1002
MENU_SHOW_TEXT = "显示主界面"
MENU_EXIT_TEXT = "退出"


class TrayIcon:
    """Windows 通知区域托盘图标（一个实例 = 一个图标 + 一条消息循环线程）。"""

    def __init__(self, icon_path: str, tip: str = "游戏助手",
                 on_show=None, on_exit=None, log=None):
        self.icon_path = icon_path or ""
        self.tip = (tip or "游戏助手")[:127]
        self._on_show = on_show
        self._on_exit = on_exit
        self._log = log
        self._thread: threading.Thread | None = None
        self._hwnd = None
        self._hicon = None
        self._nid = None
        self._taskbar_created = 0
        self._ready = threading.Event()

    # ------------------------------------------------------------------
    # 对外接口
    # ------------------------------------------------------------------
    def is_alive(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> bool:
        """启动托盘线程并挂上图标；缺 pywin32 或图标文件时返回 False（只记日志不抛异常）。"""
        if win32gui is None:
            self._safe_log("未安装 pywin32，系统托盘不可用")
            return False
        if not self.icon_path or not os.path.isfile(self.icon_path):
            self._safe_log(f"托盘图标文件不存在（{self.icon_path!r}），系统托盘不可用")
            return False
        if self.is_alive():
            return True
        self._ready.clear()
        self._thread = threading.Thread(target=self._run, name="tray-icon", daemon=True)
        self._thread.start()
        return True

    def stop(self, timeout: float = 2.0) -> None:
        """退出托盘线程并移除图标（可重复调用；在回调线程里调用也不会自锁）。"""
        thread = self._thread
        hwnd = self._hwnd
        if thread is not None and thread.is_alive() and not hwnd:
            # 线程刚起来、窗口句柄还没就绪：等它就绪再发 WM_CLOSE，避免关不掉
            self._ready.wait(1.5)
            hwnd = self._hwnd
        if hwnd:
            try:
                win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
            except Exception:
                pass
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=timeout)
        self._thread = None
        self._hwnd = None

    # ------------------------------------------------------------------
    # 内部实现
    # ------------------------------------------------------------------
    def _safe_log(self, text: str) -> None:
        if self._log is None:
            return
        try:
            self._log.info(text)
        except Exception:
            pass

    def _fire(self, callback) -> None:
        if callback is None:
            return
        try:
            callback()
        except Exception as exc:
            self._safe_log(f"托盘回调执行失败：{exc}")

    def _build_menu(self):
        menu = win32gui.CreatePopupMenu()
        win32gui.AppendMenu(menu, win32con.MF_STRING, MENU_SHOW_ID, MENU_SHOW_TEXT)
        win32gui.AppendMenu(menu, win32con.MF_STRING, MENU_EXIT_ID, MENU_EXIT_TEXT)
        return menu

    def _add_icon(self) -> None:
        if not self._nid:
            return
        try:
            if not win32gui.Shell_NotifyIcon(win32gui.NIM_ADD, self._nid):
                win32gui.Shell_NotifyIcon(win32gui.NIM_MODIFY, self._nid)
        except Exception as exc:
            self._safe_log(f"托盘图标挂载失败：{exc}")

    def _remove_icon(self) -> None:
        if not self._nid:
            return
        try:
            win32gui.Shell_NotifyIcon(win32gui.NIM_DELETE, self._nid)
        except Exception:
            pass

    def _popup_menu(self, hwnd) -> None:
        menu = self._build_menu()
        try:
            x, y = win32gui.GetCursorPos()
            # 先把隐藏窗口设到前台，否则点菜单外面时菜单不会自动消失（Windows 托盘菜单惯例）
            win32gui.SetForegroundWindow(hwnd)
            win32gui.TrackPopupMenu(
                menu, win32con.TPM_LEFTALIGN | win32con.TPM_RIGHTBUTTON, x, y, 0, hwnd, None)
            win32gui.PostMessage(hwnd, win32con.WM_NULL, 0, 0)
        except Exception as exc:
            self._safe_log(f"托盘右键菜单弹出失败：{exc}")
        finally:
            try:
                win32gui.DestroyMenu(menu)
            except Exception:
                pass

    def _wndproc(self, hwnd, msg, wparam, lparam):
        if msg == WM_TRAY_NOTIFY:
            if lparam == win32con.WM_LBUTTONUP:
                self._fire(self._on_show)
            elif lparam in (win32con.WM_RBUTTONUP, win32con.WM_CONTEXTMENU):
                self._popup_menu(hwnd)
            return 0
        if msg == win32con.WM_COMMAND:
            cmd = win32gui.LOWORD(wparam)
            if cmd == MENU_SHOW_ID:
                self._fire(self._on_show)
            elif cmd == MENU_EXIT_ID:
                self._fire(self._on_exit)
            return 0
        if self._taskbar_created and msg == self._taskbar_created:
            self._add_icon()
            return 0
        if msg == win32con.WM_CLOSE:
            win32gui.DestroyWindow(hwnd)
            return 0
        if msg == win32con.WM_DESTROY:
            win32gui.PostQuitMessage(0)
            return 0
        return win32gui.DefWindowProc(hwnd, msg, wparam, lparam)

    def _run(self) -> None:
        try:
            self._run_message_loop()
        except Exception as exc:
            self._safe_log(f"系统托盘初始化失败：{exc}")
        finally:
            self._ready.set()
            self._hwnd = None

    def _run_message_loop(self) -> None:
        cls_name = f"GameAutoTrayIcon_{os.getpid()}_{id(self)}"
        hinst = win32api.GetModuleHandle(None)
        wc = win32gui.WNDCLASS()
        wc.lpszClassName = cls_name
        wc.hInstance = hinst
        wc.lpfnWndProc = self._wndproc
        wc.hCursor = win32gui.LoadCursor(0, win32con.IDC_ARROW)
        atom = win32gui.RegisterClass(wc)
        hwnd = win32gui.CreateWindow(atom, "游戏助手托盘", win32con.WS_OVERLAPPED,
                                     0, 0, 0, 0, 0, 0, hinst, None)
        self._hwnd = hwnd
        self._taskbar_created = win32gui.RegisterWindowMessage("TaskbarCreated")

        # 按系统当前 DPI 的小图标尺寸取 ico 帧（16/20/24…），托盘里不发虚
        cx = win32api.GetSystemMetrics(win32con.SM_CXSMICON) or 16
        cy = win32api.GetSystemMetrics(win32con.SM_CYSMICON) or 16
        hicon = win32gui.LoadImage(hinst, self.icon_path, win32con.IMAGE_ICON, cx, cy,
                                   win32con.LR_LOADFROMFILE)
        if not hicon:
            hicon = win32gui.LoadImage(hinst, self.icon_path, win32con.IMAGE_ICON, 0, 0,
                                       win32con.LR_LOADFROMFILE | win32con.LR_DEFAULTSIZE)
        self._hicon = hicon
        self._nid = (hwnd, 0,
                     win32gui.NIF_ICON | win32gui.NIF_MESSAGE | win32gui.NIF_TIP,
                     WM_TRAY_NOTIFY, hicon, self.tip)
        self._add_icon()
        self._ready.set()
        try:
            win32gui.PumpMessages()
        finally:
            self._remove_icon()
            self._nid = None
            try:
                if hicon:
                    win32gui.DestroyIcon(hicon)
            except Exception:
                pass
            self._hicon = None