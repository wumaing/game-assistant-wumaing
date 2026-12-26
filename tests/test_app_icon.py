# -*- coding: utf-8 -*-
"""应用图标资源与接线检查（不启动 Tk，不需要桌面环境）。"""
from __future__ import annotations

import os
from pathlib import Path

from PIL import Image

from modules import app_icon

ROOT = Path(__file__).resolve().parents[1]


def test_icon_assets_exist_and_have_multi_sizes():
    ico = ROOT / "assets" / "icon.ico"
    png = ROOT / "assets" / "icon.png"
    assert ico.is_file() and png.is_file()

    with Image.open(ico) as im:
        sizes = {s[0] for s in im.info.get("sizes", [])}
    # 16：标题栏/托盘；20-48：不同 DPI 的任务栏；256：资源管理器大图标
    assert {16, 20, 24, 32, 40, 48, 64, 128, 256} <= sizes

    with Image.open(png) as im:
        assert im.size == (256, 256)


def test_icon_path_resolves_in_source_tree():
    path = app_icon.icon_path()
    assert path is not None
    assert os.path.isfile(path)
    assert Path(path).parent.name == "assets"
    assert app_icon.icon_png_path() is not None


def test_icon_path_none_when_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(app_icon, "resource_dir", lambda: str(tmp_path))
    assert app_icon.icon_path() is None
    assert app_icon.icon_png_path() is None


def test_app_wires_icon_before_window_and_sets_aumid():
    src = (ROOT / "app.py").read_text(encoding="utf-8")
    assert "app_icon.apply_window_icon(self)" in src
    # AUMID 必须在创建窗口（App()）之前设置
    main_src = src.split("def main():", 1)[1]
    assert main_src.index("set_app_user_model_id()") < main_src.index("app = App()")


def test_packaging_script_references_icon_and_assets():
    bat = (ROOT / "打包.bat").read_text(encoding="utf-8")
    assert "--icon" in bat and "assets\\icon.ico" in bat
    assert "--add-data" in bat and "assets;assets" in bat
