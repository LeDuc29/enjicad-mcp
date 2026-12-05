"""Unit tests for the enjiCAD-specific parts (no CAD needed)."""

from __future__ import annotations

import importlib
import sys
import threading

import pytest

from enjicad_mcp.block_builder import BlockDefinitionError, build_block_lisp
from enjicad_mcp.config import CAD_FRAME_CLASS_PREFIXES, is_cad_title
from enjicad_mcp.lisp_preflight import validate


# --- window detection -------------------------------------------------------

@pytest.mark.parametrize("title", [
    "enjiCAD 2027 Professional[Trial day left 30] - [Drawing1.dwg]",
    "Autodesk AutoCAD LT 2025 - [Drawing1.dwg]",
    "GstarCAD 2025 - [plan.dwg]",
])
def test_supported_cad_titles(title):
    assert is_cad_title(title)


@pytest.mark.parametrize("title, expected", [
    ("enjiCAD 2027 Professional - [e2e.dxf]", True),
    ("enjiCAD 2027 Professional - [template.dwt]", True),
    ("enjiCAD 2027 Professional - [Drawing1.dwg]", True),
    ("enjiCAD 2027 Professional", False),  # start page, no document
])
def test_open_document_markers(title, expected):
    from enjicad_mcp.config import has_open_document

    assert has_open_document(title) is expected


def test_unrelated_title_rejected():
    assert not is_cad_title("Notepad - notes.dwg")


def test_enjicad_frame_class_accepted():
    assert "Afx:00007FF75ACA0000:8:0000000000010003".startswith(CAD_FRAME_CLASS_PREFIXES)
    assert "AfxMDIFrame140u".startswith(CAD_FRAME_CLASS_PREFIXES)


def test_title_keywords_env(monkeypatch):
    import enjicad_mcp.config as config

    monkeypatch.setenv("AUTOCAD_MCP_TITLE_KEYWORDS", "mycad")
    reloaded = importlib.reload(config)
    try:
        assert reloaded.is_cad_title("MyCAD 1.0 - [a.dwg]")
        assert not reloaded.is_cad_title("enjiCAD 2027 - [a.dwg]")
    finally:
        monkeypatch.delenv("AUTOCAD_MCP_TITLE_KEYWORDS")
        importlib.reload(config)


def test_enjicad_env_alias(monkeypatch):
    monkeypatch.setenv("ENJICAD_MCP_IPC_TIMEOUT", "12")
    monkeypatch.delenv("AUTOCAD_MCP_IPC_TIMEOUT", raising=False)
    import os

    import enjicad_mcp

    try:
        importlib.reload(enjicad_mcp)
        assert os.environ["AUTOCAD_MCP_IPC_TIMEOUT"] == "12"
    finally:
        # set by the package via os.environ, not monkeypatch: remove it ourselves
        os.environ.pop("AUTOCAD_MCP_IPC_TIMEOUT", None)


def test_default_transport_is_com(monkeypatch):
    import enjicad_mcp.config as config

    monkeypatch.delenv("AUTOCAD_MCP_TRANSPORT", raising=False)
    assert importlib.reload(config).IPC_TRANSPORT == "com"


# --- block.define -----------------------------------------------------------

def test_block_lisp_is_valid_and_complete():
    code = build_block_lisp("VALVE", [
        {"type": "line", "x1": -50, "y1": 0, "x2": 50, "y2": 0},
        {"type": "CIRCLE", "cx": 0, "cy": 0, "radius": 25},
        {"type": "arc", "cx": 0, "cy": 0, "radius": 10, "start_angle": 0, "end_angle": 180},
        {"type": "polyline", "points": [[0, 0], [10, 0], [10, 10]], "closed": True},
        {"type": "text", "x": 0, "y": -40, "text": 'Say "hi" \\ there', "height": 5},
        {"type": "attdef", "tag": "tag-no", "x": 0, "y": 40, "prompt": "Tag?", "default": "V-1"},
    ])
    validate(code)  # balanced, terminated strings
    assert code.count("(entmake") == 8  # BLOCK + 6 entities + ENDBLK
    assert '(cons 2 "TAG-NO")' in code
    assert "(cons 70 2)" in code  # block has attributes
    assert '\\"hi\\"' in code and "\\\\ there" in code
    assert code.rstrip().endswith('"VALVE" nil))')


def test_block_without_attdef_has_flag_zero():
    code = build_block_lisp("B1", [{"type": "LINE", "x1": 0, "y1": 0, "x2": 1, "y2": 1}])
    assert '(cons 2 "B1") (cons 70 0)' in code


@pytest.mark.parametrize("name, entities, message", [
    ("", [{"type": "LINE"}], "invalid block name"),
    ("*U1", [{"type": "LINE"}], "invalid block name"),
    ('BAD"NAME', [{"type": "LINE"}], "invalid block name"),
    ("OK", [], "at least one entity"),
    ("OK", [{"type": "SPLINE"}], "unsupported entity type"),
    ("OK", [{"type": "LINE", "x1": 0, "y1": 0, "x2": "abc", "y2": 0}], "must be a number"),
    ("OK", [{"type": "LINE", "x1": 0, "y1": 0, "x2": float("nan"), "y2": 0}], "must be finite"),
    ("OK", [{"type": "CIRCLE", "cx": 0, "cy": 0}], "'radius' is required"),
    ("OK", [{"type": "POLYLINE", "points": [[0, 0]]}], "at least 2 points"),
    ("OK", [{"type": "ATTDEF", "tag": "A B", "x": 0, "y": 0}], "invalid tag"),
    ("OK", [{"type": "TEXT", "x": 0, "y": 0, "text": "a\nb"}], "control characters"),
])
def test_block_definition_rejected(name, entities, message):
    with pytest.raises(BlockDefinitionError, match=message):
        build_block_lisp(name, entities)


# --- COM transport safety ---------------------------------------------------

class _Doc:
    def __init__(self, cmdactive=0, block=False):
        self.Name = "Drawing2.dwg"
        self._cmdactive = cmdactive
        self._block = block
        self.sent = []

    def GetVariable(self, name):
        return {"CMDACTIVE": self._cmdactive, "CMDNAMES": "-PLOT"}[name]

    def SendCommand(self, text):
        self.sent.append(text)
        if self._block:
            threading.Event().wait(5)  # enjiCAD blocks while a command waits for input


class _App:
    def __init__(self, doc):
        self.ActiveDocument = doc


@pytest.fixture
def com(monkeypatch):
    if sys.platform != "win32":
        pytest.skip("pywin32 required")
    import enjicad_mcp.native_input as ni
    import win32gui

    monkeypatch.setattr(win32gui, "IsWindow", lambda h: True)
    monkeypatch.setattr(win32gui, "IsWindowEnabled", lambda h: True)
    monkeypatch.setattr(ni, "modal_dialogs", lambda h: [])

    def install(doc):
        monkeypatch.setattr(ni, "get_com_application", lambda: (_App(doc), "Gcad.Application"))
        return ni

    return install


def test_com_sends_expression(com):
    doc = _Doc()
    ni = com(doc)
    out = ni.send_command_com(1, "(ping)")
    for _ in range(50):
        if doc.sent:
            break
        threading.Event().wait(0.02)
    assert doc.sent == ["(ping)\r"]
    assert out["mode"] == "com_sendcommand" and out["document"] == "Drawing2.dwg"


def test_com_refuses_when_command_active(com):
    ni = com(_Doc(cmdactive=1))
    with pytest.raises(RuntimeError, match="AUTOCAD_COMMAND_ACTIVE"):
        ni.send_command_com(1, "(ping)")


def test_com_does_not_block_when_sendcommand_blocks(com):
    import time

    ni = com(_Doc(block=True))
    started = time.monotonic()
    ni.send_command_com(1, "(ping)")
    assert time.monotonic() - started < 2.0


def test_com_refuses_modal_dialog(com, monkeypatch):
    ni = com(_Doc())
    monkeypatch.setattr(ni, "modal_dialogs", lambda h: ["Create for Plot File"])
    with pytest.raises(RuntimeError, match="AUTOCAD_MODAL_DIALOG_OPEN"):
        ni.send_command_com(1, "(ping)")


def test_com_refuses_disabled_window(com, monkeypatch):
    import win32gui

    ni = com(_Doc())
    monkeypatch.setattr(win32gui, "IsWindowEnabled", lambda h: False)
    with pytest.raises(RuntimeError, match="AUTOCAD_WINDOW_UNAVAILABLE"):
        ni.send_command_com(1, "(ping)")


def test_run_com_times_out(monkeypatch):
    if sys.platform != "win32":
        pytest.skip("pywin32 required")
    import enjicad_mcp.native_input as ni

    monkeypatch.setattr(ni, "get_com_application", lambda: (object(), "x"))
    with pytest.raises(RuntimeError, match="COM_CALL_TIMEOUT"):
        ni.run_com(lambda app: threading.Event().wait(3), timeout=0.2)
