"""Backend detection and environment configuration."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import structlog

log = structlog.get_logger()

# Paths
# Repo checkout: <root>/lisp-code. Installed wheel: copied into the package (pyproject force-include).
_REPO_LISP = Path(__file__).resolve().parent.parent.parent / "lisp-code"
_PACKAGE_LISP = Path(__file__).resolve().parent / "lisp-code"
LISP_DIR = _REPO_LISP if (_REPO_LISP / "mcp_dispatch.lsp").is_file() else _PACKAGE_LISP


def default_ipc_dir() -> Path:
    """Per-user IPC directory (inherits the user-only ACL of %LOCALAPPDATA%), not shared C:/temp."""
    base = os.environ.get("LOCALAPPDATA")
    if sys.platform == "win32" and base:
        return Path(base) / "enjicad-mcp" / "ipc"
    return Path("C:/temp")


IPC_DIR = Path(os.environ.get("AUTOCAD_MCP_IPC_DIR") or default_ipc_dir())

# Backend selection
BACKEND_DEFAULT = "auto"  # auto | file_ipc | ezdxf

# IPC timeout (seconds), clamped to [1, 300]
IPC_TIMEOUT = max(1.0, min(300.0, float(os.environ.get("AUTOCAD_MCP_IPC_TIMEOUT", "30.0"))))
# Long-running operations (execute_lisp, plot) get at least this much time
IPC_LONG_TIMEOUT = max(IPC_TIMEOUT, min(600.0, float(os.environ.get("AUTOCAD_MCP_IPC_LONG_TIMEOUT", "120.0"))))

# Load mcp_dispatch.lsp into the active drawing automatically when it does not answer
# (it is per-document: switching drawing tabs leaves the new one without it)
AUTOLOAD_DISPATCHER = os.environ.get("AUTOCAD_MCP_AUTOLOAD", "1").lower() not in ("0", "false", "no")

# Screenshot
ONLY_TEXT_FEEDBACK = os.environ.get("AUTOCAD_MCP_ONLY_TEXT", "").lower() in ("1", "true", "yes")

# Win32 availability
WIN32_AVAILABLE = sys.platform == "win32"

# CAD host: words that may appear in the main window title (case-insensitive).
# enjiCAD 2027 (gcad.exe, GstarCAD-based): "enjiCAD 2027 Professional - [Drawing1.dwg]"
CAD_TITLE_KEYWORDS = tuple(
    k.strip().lower()
    for k in os.environ.get("AUTOCAD_MCP_TITLE_KEYWORDS", "autocad,enjicad,gstarcad").split(",")
    if k.strip()
)
# Main frame class prefixes: AutoCAD uses AfxMDIFrame*, enjiCAD/GstarCAD uses Afx:*
CAD_FRAME_CLASS_PREFIXES = ("AfxMDIFrame", "Afx:")

# Input transport:
#   "com"    (default) Document.SendCommand over COM — works with enjiCAD/GstarCAD and AutoCAD.
#   "legacy" types (mcp-dispatch-v3 ...) into AutoCAD's window (AutoCAD LT only).
#   "worker" upstream native queue worker, needs a manual bootstrap inside the CAD.
IPC_TRANSPORT = os.environ.get("AUTOCAD_MCP_TRANSPORT", "com").strip().lower()


def is_cad_title(title: str) -> bool:
    """True when a window title belongs to a supported CAD host."""
    text = title.lower()
    return any(k in text for k in CAD_TITLE_KEYWORDS)


DOCUMENT_TITLE_MARKERS = (".dwg", ".dxf", ".dwt", "drawing")


def has_open_document(title: str) -> bool:
    """True when the CAD main window title shows an open drawing (dwg, dxf or dwt)."""
    text = title.lower()
    return any(m in text for m in DOCUMENT_TITLE_MARKERS)


def _current_backend_env() -> str:
    """Read backend selection from env with normalization."""
    return os.environ.get("AUTOCAD_MCP_BACKEND", BACKEND_DEFAULT).strip().lower()


def _is_wsl() -> bool:
    """Detect WSL Linux runtime."""
    if os.environ.get("WSL_INTEROP"):
        return True
    try:
        return "microsoft" in os.uname().release.lower()
    except AttributeError:
        return False


def _write_debug_snapshot(backend_env: str):
    """Optionally write backend detection debug information.

    Set AUTOCAD_MCP_DEBUG_DETECT_FILE to enable.
    """
    debug_file = os.environ.get("AUTOCAD_MCP_DEBUG_DETECT_FILE", "").strip()
    if not debug_file:
        return

    try:
        debug_path = Path(debug_file)
        debug_path.parent.mkdir(parents=True, exist_ok=True)
        with debug_path.open("w", encoding="utf-8") as f:
            f.write(f"sys.platform={sys.platform}\n")
            f.write(f"WIN32_AVAILABLE={WIN32_AVAILABLE}\n")
            f.write(f"BACKEND_ENV={backend_env}\n")
            f.write(f"python={sys.executable}\n")
    except Exception:
        # Best-effort only; never fail backend detection due debug writes.
        pass


def detect_backend() -> str:
    """Return the backend name to use: 'file_ipc' or 'ezdxf'.

    Raises RuntimeError with actionable message if explicit backend fails.
    """
    backend_env = _current_backend_env()
    _write_debug_snapshot(backend_env)

    if backend_env == "ezdxf":
        return "ezdxf"

    if backend_env in ("auto", "file_ipc"):
        if WIN32_AVAILABLE:
            try:
                from enjicad_mcp.backends.file_ipc import find_autocad_window

                hwnd = find_autocad_window()
                if hwnd:
                    log.info("autocad_window_found", hwnd=hwnd)
                    return "file_ipc"
                elif backend_env == "file_ipc":
                    raise RuntimeError(
                        "AUTOCAD_MCP_BACKEND=file_ipc but no CAD window found. "
                        "Start enjiCAD (or AutoCAD) and open a drawing."
                    )
            except ImportError:
                if backend_env == "file_ipc":
                    raise RuntimeError(
                        "AUTOCAD_MCP_BACKEND=file_ipc requires pywin32. "
                        "Install with: pip install pywin32"
                    )
                log.info("win32_deps_missing_fallback_ezdxf")
        elif backend_env == "file_ipc":
            raise RuntimeError(
                "AUTOCAD_MCP_BACKEND=file_ipc requires Windows. "
                "Use AUTOCAD_MCP_BACKEND=ezdxf for headless mode."
            )
        elif _is_wsl():
            log.info(
                "wsl_linux_python_fallback_ezdxf",
                platform=sys.platform,
                python=sys.executable,
                hint="Launch MCP with Windows python.exe for File IPC backend.",
            )

    log.info("using_ezdxf_backend")
    return "ezdxf"
