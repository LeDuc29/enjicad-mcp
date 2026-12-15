"""Shared fixtures for enjicad-mcp tests."""

import pytest


@pytest.fixture(autouse=True)
def _isolate_backend(monkeypatch):
    """Reset the backend singleton between tests."""
    import enjicad_mcp.client as client_mod
    monkeypatch.setattr(client_mod, "_backend", None)
    # Force ezdxf backend for tests (not on Windows or no AutoCAD)
    monkeypatch.setenv("AUTOCAD_MCP_BACKEND", "ezdxf")


@pytest.fixture(autouse=True)
def _allow_gated_operations(monkeypatch):
    """Existing tests exercise execute_lisp/job; test_hardening.py covers the disabled default."""
    monkeypatch.setenv("AUTOCAD_MCP_ALLOW_EXECUTE_LISP", "1")
    monkeypatch.setenv("AUTOCAD_MCP_ALLOW_JOB", "1")
