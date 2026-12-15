"""Gates for arbitrary-code operations and the per-user IPC directory."""

import json
from pathlib import Path

import pytest

from enjicad_mcp.backends.file_ipc import FileIPCBackend


def _call(operation, data=None):
    from enjicad_mcp.server import system

    return system(operation=operation, data=data)


@pytest.mark.asyncio
@pytest.mark.parametrize("operation", ["execute_lisp", "job"])
async def test_gated_operations_off_by_default(monkeypatch, operation):
    for name in ("AUTOCAD_MCP_ALLOW_EXECUTE_LISP", "AUTOCAD_MCP_ALLOW_JOB"):
        monkeypatch.delenv(name, raising=False)
    result = await _call(operation, {"code": "(princ)"})
    text = result if isinstance(result, str) else json.dumps(result, default=str)
    assert "OPERATION_DISABLED" in text
    assert "ENJICAD_MCP_ALLOW_" in text


@pytest.mark.asyncio
async def test_execute_lisp_runs_when_enabled(monkeypatch):
    monkeypatch.setenv("AUTOCAD_MCP_ALLOW_EXECUTE_LISP", "1")
    result = await _call("execute_lisp", {})  # no code: passes the gate, then fails validation
    text = result if isinstance(result, str) else json.dumps(result, default=str)
    assert "OPERATION_DISABLED" not in text


def test_gate_other_system_operations_untouched(monkeypatch):
    from enjicad_mcp.server import _GATED_OPERATIONS

    assert set(_GATED_OPERATIONS) == {"execute_lisp", "job"}


def test_default_ipc_dir_is_per_user_on_windows(monkeypatch):
    import sys

    from enjicad_mcp import config

    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", "C:/Users/someone/AppData/Local")
    assert config.default_ipc_dir() == Path("C:/Users/someone/AppData/Local/enjicad-mcp/ipc")
    monkeypatch.delenv("LOCALAPPDATA")
    assert config.default_ipc_dir() == Path("C:/temp")


def test_trigger_sets_dispatcher_ipc_dir(tmp_path, monkeypatch):
    sent = []
    backend = FileIPCBackend(transport="legacy")
    backend._ipc_dir = tmp_path
    backend._post_text = sent.append
    backend._type_dispatch_trigger("abc123")
    assert sent, "trigger was not sent"
    expected = tmp_path.as_posix().rstrip("/") + "/"
    assert sent[0].startswith(f'(progn (setq *mcp-ipc-dir* "{expected}")')
    assert '(mcp-dispatch-v3 "abc123")' in sent[0]


@pytest.mark.parametrize("bad", ['C:/Users/Lê Đức/ipc', 'C:/tmp/a"b'])
def test_unsupported_ipc_dir_is_refused(bad):
    backend = FileIPCBackend(transport="legacy")
    backend._ipc_dir = Path(bad)
    with pytest.raises(RuntimeError, match="IPC_DIR_UNSUPPORTED"):
        backend._lisp_ipc_dir()


def test_dispatcher_keeps_server_set_dir():
    from enjicad_mcp.config import LISP_DIR

    text = (LISP_DIR / "mcp_dispatch.lsp").read_text(encoding="utf-8", errors="replace")
    assert '(if (not *mcp-ipc-dir*) (setq *mcp-ipc-dir* "C:/temp/"))' in text
    assert '\n(setq *mcp-ipc-dir* "C:/temp/")' not in text
