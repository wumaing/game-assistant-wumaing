# -*- coding: utf-8 -*-
"""v1.6.6 需求2：「查看路径」里的「复制完整路径」改为「打开目录」。

不启动 Tk：假 self + monkeypatch 掉资源管理器调用。
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app as app_module
from app import App

ROOT = Path(__file__).resolve().parents[1]


class FakeWidget:
    def __init__(self):
        self.options = {}

    def configure(self, **kwargs):
        self.options.update(kwargs)


class FakeSelf:
    def __init__(self, full_path=""):
        self._script_path_full = full_path
        self.script_path = ""
        self.logs = []
        self.script_path_label = FakeWidget()
        self.script_open_dir_btn = FakeWidget()

    def _log(self, text):
        self.logs.append(text)


def _patch_explorer(monkeypatch):
    calls = {"popen": [], "startfile": []}

    def fake_popen(args, *a, **kw):
        calls["popen"].append(args)

    def fake_startfile(path, *a, **kw):
        calls["startfile"].append(path)

    monkeypatch.setattr(app_module.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(app_module.os, "startfile", fake_startfile, raising=False)
    return calls


def test_saved_script_opens_explorer_and_selects_file(tmp_path, monkeypatch):
    script = tmp_path / "血猎循环.json"
    script.write_text("{}", encoding="utf-8")
    calls = _patch_explorer(monkeypatch)
    fake = FakeSelf(full_path=str(script))

    App._open_script_dir(fake)

    assert calls["popen"] == [["explorer", "/select,", os.path.normpath(str(script))]]
    assert calls["startfile"] == []
    assert any("已打开脚本所在目录并选中：血猎循环.json" in t for t in fake.logs)


def test_unsaved_script_opens_scripts_dir_and_logs(tmp_path, monkeypatch):
    calls = _patch_explorer(monkeypatch)
    monkeypatch.setattr(app_module.script_module, "script_dir", lambda: str(tmp_path))
    fake = FakeSelf(full_path="")

    App._open_script_dir(fake)

    assert calls["startfile"] == [str(tmp_path)]
    assert calls["popen"] == []
    assert any("尚未保存到本地" in t and str(tmp_path) in t for t in fake.logs)


def test_missing_file_falls_back_to_directory(tmp_path, monkeypatch):
    calls = _patch_explorer(monkeypatch)
    monkeypatch.setattr(app_module.script_module, "script_dir", lambda: str(tmp_path))
    fake = FakeSelf(full_path=str(tmp_path / "已被删掉.json"))

    App._open_script_dir(fake)

    assert calls["popen"] == []
    assert calls["startfile"] == [str(tmp_path)]


def test_explorer_failure_is_logged_not_raised(tmp_path, monkeypatch):
    script = tmp_path / "a.json"
    script.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(app_module.os, "startfile", lambda *a, **k: None, raising=False)

    def boom(*a, **kw):
        raise OSError("explorer 不可用")

    monkeypatch.setattr(app_module.subprocess, "Popen", boom)
    fake = FakeSelf(full_path=str(script))

    App._open_script_dir(fake)  # 不抛异常

    assert any(t.startswith("打开目录失败：") for t in fake.logs)


def test_startfile_failure_is_logged_not_raised(tmp_path, monkeypatch):
    monkeypatch.setattr(app_module.script_module, "script_dir", lambda: str(tmp_path))

    def boom(*a, **kw):
        raise OSError("没有资源管理器")

    monkeypatch.setattr(app_module.os, "startfile", boom, raising=False)
    fake = FakeSelf(full_path="")

    App._open_script_dir(fake)

    assert any(t.startswith("打开目录失败：") for t in fake.logs)


def test_refresh_keeps_open_dir_button_enabled_when_unsaved():
    fake = FakeSelf()
    fake.script_path = ""

    App._refresh_script_path(fake)

    assert fake.script_path_label.options["text"] == "尚未保存到本地"
    assert fake.script_open_dir_btn.options.get("state") == "normal"


def test_refresh_enables_button_and_shows_elided_path_when_saved(tmp_path):
    script = tmp_path / "新脚本.json"
    script.write_text("{}", encoding="utf-8")
    fake = FakeSelf()
    fake.script_path = str(script)

    App._refresh_script_path(fake)

    assert fake._script_path_full == str(script)
    assert fake.script_path_label.options["text"] == app_module.script_module.elide_path(str(script))
    assert fake.script_open_dir_btn.options.get("state") == "normal"


def test_source_replaces_copy_button_with_open_dir():
    src = (ROOT / "app.py").read_text(encoding="utf-8")
    assert "复制完整路径" not in src
    assert 'text="打开目录"' in src
    assert "command=self._open_script_dir)" in src
    assert "def _open_script_dir(self):" in src
    assert "import subprocess" in src
    # 路径条按钮不再被置灰
    refresh_body = src.split("def _refresh_script_path", 1)[1].split("\n    def ", 1)[0]
    assert 'state="disabled"' not in refresh_body