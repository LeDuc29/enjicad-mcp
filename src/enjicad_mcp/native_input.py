"""Checked, targeted AutoCAD input. No global keys, focus changes or ESC."""

from __future__ import annotations


class InputRefused(RuntimeError):
    """Refused before any input reached the CAD (busy, dialog, no CAD): safe to retry."""


def post_expression(hwnd: int, expression: str, gui=None, process=None) -> dict:
    if gui is None:
        import win32gui as gui
    if process is None:
        import win32process as process

    if not gui.IsWindow(hwnd) or not gui.IsWindowEnabled(hwnd):
        raise RuntimeError("AUTOCAD_WINDOW_UNAVAILABLE")
    title = gui.GetWindowText(hwnd)
    from enjicad_mcp.config import has_open_document, is_cad_title

    if not is_cad_title(title) or not has_open_document(title):
        raise RuntimeError("AUTOCAD_DRAWING_WINDOW_REQUIRED")
    _, pid = process.GetWindowThreadProcessId(hwnd)
    targets = []

    def collect(child, _):
        if (
            gui.GetClassName(child) == "MDIClient"
            and gui.GetParent(child) == hwnd
            and gui.IsWindowVisible(child)
            and gui.IsWindowEnabled(child)
            and process.GetWindowThreadProcessId(child)[1] == pid
        ):
            targets.append(child)
        return True

    # Resolve for every expression; drawing/application switches can invalidate handles.
    gui.EnumChildWindows(hwnd, collect, None)
    if len(targets) != 1:
        raise RuntimeError("AUTOCAD_COMMAND_TARGET_AMBIGUOUS")
    target = targets[0]
    # A modal owned window disables its owner. Refuse the whole frame above, and
    # refuse visible native dialogs even when an unusual host leaves it enabled.
    dialogs = []

    def dialog(window, _):
        if (
            gui.IsWindowVisible(window)
            and gui.GetClassName(window) == "#32770"
            and process.GetWindowThreadProcessId(window)[1] == pid
        ):
            dialogs.append(window)
        return True

    gui.EnumWindows(dialog, None)
    if dialogs:
        raise RuntimeError("AUTOCAD_MODAL_DIALOG_OPEN")
    # pywin32 checks PostMessage's return value and raises on invalid handle,
    # access denied, or queue exhaustion. Do not swallow or retry partial delivery.
    sent = 0
    try:
        for character in expression + "\r":
            gui.PostMessage(target, 0x0102, ord(character), 1)
            sent += 1
    except Exception as exc:
        raise RuntimeError(f"IPC_INPUT_DELIVERY_FAILED after {sent} characters: {exc}") from exc
    return {"hwnd": hwnd, "target": target, "pid": pid, "title": title, "characters": sent}


DEFAULT_COM_PROGIDS = "Gcad.Application,GStarCAD.Application,AutoCAD.Application"


def com_progids() -> list[str]:
    import os

    raw = os.environ.get("AUTOCAD_MCP_COM_PROGID", DEFAULT_COM_PROGIDS)
    return [p.strip() for p in raw.split(",") if p.strip()]


def get_com_application():
    """Return (application, progid) for the first running CAD in com_progids().

    Caller must have initialised COM on the current thread.
    """
    import win32com.client

    errors = []
    for progid in com_progids():
        try:
            return win32com.client.GetActiveObject(progid), progid
        except Exception as exc:  # not registered / not running
            errors.append(f"{progid}: {exc}")
    raise InputRefused("COM_APPLICATION_NOT_FOUND; " + " | ".join(errors))


def modal_dialogs(hwnd: int, gui=None, process=None) -> list[str]:
    """Titles of visible native dialogs owned by the CAD process."""
    if gui is None:
        import win32gui as gui
    if process is None:
        import win32process as process
    _, pid = process.GetWindowThreadProcessId(hwnd)
    found = []

    def dialog(window, _):
        if (
            gui.IsWindowVisible(window)
            and gui.GetClassName(window) == "#32770"
            and process.GetWindowThreadProcessId(window)[1] == pid
        ):
            found.append(gui.GetWindowText(window))
        return True

    gui.EnumWindows(dialog, None)
    return found


def run_com(fn, timeout: float = 60.0):
    """Run fn(app) on a fresh COM thread with a timeout; never blocks forever."""
    import threading

    state: dict = {}

    def worker():
        import pythoncom

        pythoncom.CoInitialize()
        try:
            app, _ = get_com_application()
            state["value"] = fn(app)
        except Exception as exc:
            state["error"] = exc
        finally:
            pythoncom.CoUninitialize()

    thread = threading.Thread(target=worker, name="cad-com", daemon=True)
    thread.start()
    thread.join(timeout)
    if thread.is_alive():
        raise RuntimeError("COM_CALL_TIMEOUT; the CAD did not answer (busy or a dialog is open?)")
    if "error" in state:
        raise RuntimeError(f"COM_CALL_FAILED: {state['error']}") from state["error"]
    return state.get("value")


def send_command_com(hwnd: int, expression: str, accept_timeout: float = 10.0) -> dict:
    """Send a LISP expression through the CAD's COM API (Document.SendCommand).

    enjiCAD/GstarCAD do not route WM_CHAR posted to MDIClient into the command
    processor, but their COM object (Gcad.Application) accepts SendCommand.

    enjiCAD's SendCommand does not return until the command line is idle again, and
    never returns while a command waits for input or a modal dialog is open. So:
    refuse when the CAD is busy, and run SendCommand on its own thread. This call
    returns once the expression is handed over; the file-IPC claim/result protocol
    decides completion. It never blocks the MCP server.
    """
    import threading

    import win32gui

    if not win32gui.IsWindow(hwnd) or not win32gui.IsWindowEnabled(hwnd):
        # A disabled main frame means a modal window owns the CAD.
        raise InputRefused(
            "AUTOCAD_WINDOW_UNAVAILABLE; close any open dialog in the CAD and retry"
        )
    dialogs = modal_dialogs(hwnd)
    if dialogs:
        raise InputRefused(f"AUTOCAD_MODAL_DIALOG_OPEN: {dialogs!r}; close it in the CAD and retry")

    state: dict = {}
    accepted = threading.Event()

    def worker():
        import pythoncom

        pythoncom.CoInitialize()
        try:
            app, progid = get_com_application()
            doc = app.ActiveDocument
            if int(doc.GetVariable("CMDACTIVE")) & 1:
                raise InputRefused(
                    "AUTOCAD_COMMAND_ACTIVE; a command is running in the CAD "
                    f"({doc.GetVariable('CMDNAMES')}); finish or cancel it (Esc) and retry"
                )
            state.update(progid=progid, document=str(doc.Name))
            accepted.set()
            doc.SendCommand(expression + "\r")  # may block until the command ends
        except Exception as exc:
            state["error"] = exc
            accepted.set()
        finally:
            state["finished"] = True
            pythoncom.CoUninitialize()

    thread = threading.Thread(target=worker, name="cad-sendcommand", daemon=True)
    thread.start()
    if not accepted.wait(accept_timeout):
        raise InputRefused("IPC_INPUT_DELIVERY_TIMEOUT; the CAD did not answer over COM (busy?)")
    if "error" in state:
        exc = state["error"]
        if isinstance(exc, RuntimeError):
            raise exc  # InputRefused stays InputRefused
        raise RuntimeError(f"IPC_INPUT_DELIVERY_FAILED via COM: {exc}") from exc
    return {"hwnd": hwnd, "mode": "com_sendcommand", "progid": state["progid"],
            "document": state["document"], "characters": len(expression) + 1}
