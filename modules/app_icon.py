# -*- coding: utf-8 -*-
"""
应用图标与任务栏身份。

图标源文件固定放在 `assets/icon.ico`（多尺寸 16/20/24/32/40/48/64/128/256），
由 `tools/make_icon.py` 生成；窗口标题栏、任务栏、PyInstaller 打包的 exe 都引用它。

- 源码运行：直接从项目根 `assets/` 读取；
- 打包运行：PyInstaller 把 `assets/` 解压到 `sys._MEIPASS`，从那里读取；
- `set_app_user_model_id()` 必须在本进程创建任何窗口之前调用，否则 Windows
  会把源码运行的程序归到 python.exe 的图标/分组下。
"""
from __future__ import annotations

import ctypes
import os
import sys

APP_USER_MODEL_ID = "GameHelper.GameAuto.Desktop"

_ICON_REL = ("assets", "icon.ico")
_ICON_PNG_REL = ("assets", "icon.png")

_WM_SETICON = 0x0080
_ICON_SMALL = 0
_ICON_BIG = 1
_ICON_SMALL2 = 2
_IMAGE_ICON = 1
_LR_LOADFROMFILE = 0x0010
_SM_CXICON, _SM_CYICON = 11, 12
_SM_CXSMICON, _SM_CYSMICON = 49, 50
_GA_ROOT = 2
_SWP_NOMOVE = 0x0002
_SWP_NOSIZE = 0x0001
_SWP_NOZORDER = 0x0004
_SWP_NOACTIVATE = 0x0010
_SWP_FRAMECHANGED = 0x0020


def resource_dir() -> str:
    """资源根目录：打包后是 PyInstaller 解压目录，源码运行是项目根目录。"""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return meipass
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def icon_path() -> str | None:
    """`assets/icon.ico` 的绝对路径；不存在返回 None（调用方自行降级）。"""
    path = os.path.join(resource_dir(), *_ICON_REL)
    return path if os.path.isfile(path) else None


def icon_png_path() -> str | None:
    """`assets/icon.png` 的绝对路径；iconphoto 兜底用。"""
    path = os.path.join(resource_dir(), *_ICON_PNG_REL)
    return path if os.path.isfile(path) else None


def set_app_user_model_id(app_id: str = APP_USER_MODEL_ID) -> None:
    """设置进程 AppUserModelID；在创建任何窗口之前调用。失败静默（非 Windows）。"""
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(ctypes.c_wchar_p(app_id))
    except Exception:
        pass


def _ctypes_args():
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    user32.LoadImageW.argtypes = [
        wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT,
        ctypes.c_int, ctypes.c_int, wintypes.UINT,
    ]
    user32.LoadImageW.restype = wintypes.HANDLE
    user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, ctypes.c_size_t, ctypes.c_ssize_t]
    user32.SendMessageW.restype = ctypes.c_ssize_t
    user32.GetSystemMetrics.argtypes = [ctypes.c_int]
    user32.GetSystemMetrics.restype = ctypes.c_int
    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetAncestor.restype = wintypes.HWND
    user32.SetWindowPos.argtypes = [
        wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
        ctypes.c_int, ctypes.c_int, wintypes.UINT,
    ]
    user32.SetWindowPos.restype = wintypes.BOOL
    return user32


def apply_window_icon(window, path: str | None = None) -> bool:
    """给 Tk / CTk 窗口设置标题栏 + 任务栏图标，并把图标设为后续 Toplevel 的默认图标。

    返回是否至少成功应用了一种方式。任何异常都吞掉：图标失败不能影响程序启动。
    """
    path = path or icon_path()
    if not path:
        return False

    applied = False
    # 1) Tk 默认图标：之后新建的 Toplevel（菜单、预览、选点弹窗）自动继承
    try:
        window.iconbitmap(default=path)
        applied = True
    except Exception:
        pass

    # 2) Win32 直接按系统当前 DPI 尺寸加载 ico 并设置大/小图标：
    #    标题栏左上角（16/20）与任务栏（32/48）各取合适的帧，不糊
    try:
        user32 = _ctypes_args()
        hwnd = window.winfo_id()
        root = user32.GetAncestor(hwnd, _GA_ROOT) or hwnd
        cx_small = user32.GetSystemMetrics(_SM_CXSMICON) or 16
        cy_small = user32.GetSystemMetrics(_SM_CYSMICON) or 16
        cx_big = user32.GetSystemMetrics(_SM_CXICON) or 32
        cy_big = user32.GetSystemMetrics(_SM_CYICON) or 32
        h_small = user32.LoadImageW(None, path, _IMAGE_ICON, cx_small, cy_small, _LR_LOADFROMFILE)
        h_big = user32.LoadImageW(None, path, _IMAGE_ICON, cx_big, cy_big, _LR_LOADFROMFILE)
        icons = []
        for target in (root, hwnd):
            if h_small:
                user32.SendMessageW(target, _WM_SETICON, _ICON_SMALL, h_small)
                icons.append(h_small)
            if h_big:
                user32.SendMessageW(target, _WM_SETICON, _ICON_BIG, h_big)
                icons.append(h_big)
            if h_small:
                user32.SendMessageW(target, _WM_SETICON, _ICON_SMALL2, h_small)
        if icons:
            # 句柄交给窗口持有，避免被 Python 回收；同时刷新一次非客户区
            try:
                window._app_icon_handles = tuple(icons)
            except Exception:
                pass
            user32.SetWindowPos(root, None, 0, 0, 0, 0,
                                _SWP_NOMOVE | _SWP_NOSIZE | _SWP_NOZORDER
                                | _SWP_NOACTIVATE | _SWP_FRAMECHANGED)
            applied = True
    except Exception:
        pass

    # 3) 非 Windows 或上面都失败：用 PNG 走 iconphoto
    if not applied:
        png = icon_png_path()
        if png:
            try:
                from PIL import Image, ImageTk
                image = ImageTk.PhotoImage(Image.open(png))
                window._app_icon_photo = image
                window.iconphoto(True, image)
                applied = True
            except Exception:
                pass
    return applied
