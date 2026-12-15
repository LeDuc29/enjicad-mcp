# Recovery: busy CAD, pending requests, wrong results

## How a request travels

The server writes a request file to its IPC directory (`%LOCALAPPDATA%\enjicad-mcp\ipc`), sends `(mcp-dispatch-v3 "<id>")` to enjiCAD
through COM, and waits for the dispatcher's result file. Two failure classes matter:

1. **Refused before sending** — nothing reached the CAD, nothing changed, the next call is free.
   - `AUTOCAD_COMMAND_ACTIVE; a command is running in the CAD (LINE)` — the user (or an earlier
     interrupted call) left a command waiting for input.
   - `AUTOCAD_MODAL_DIALOG_OPEN` — a dialog is open (Plot, Save As, an alert).
   - `AUTOCAD_WINDOW_UNAVAILABLE` — the window is disabled or gone.
   - `COM_APPLICATION_NOT_FOUND` — enjiCAD is not running, or not with a drawing open.

   Ask the user to press **Esc** (twice) or close the dialog, then make the same call again.

2. **Uncertain** — the request was sent but no result came back in time
   (`IPC_INPUT_DELIVERY_TIMEOUT`, a timeout, a crash). The command may have run. Every later
   call is then refused with `IPC_UNCERTAIN_RECONCILE_REQUIRED` until a human-checked
   acknowledgement. This is deliberate: resending a "create" could duplicate geometry.

## Reconciling an uncertain request

1. `system` `desktop` → shows the pending `request_id`, its command and params, and the CAD
   window state. Add `data.screenshot_path` to see the screen.
2. Look at the drawing: `entity` `count` / `list`, or `entity` `get` on the expected handle, to
   decide whether the command ran.
3. If it ran twice or wrongly, fix it (`erase`, `undo`). If it did not run and is still
   wanted, you will redo it after step 4.
4. `system` `acknowledge` with `data.request_id`. This clears the fence; it never replays.
5. Continue. Tell the user what happened and what you checked.

Never acknowledge blindly in a loop; one pending request means one check.

## Wrong geometry in a live drawing

- `drawing` `undo` reverts the last changing MCP call made by this server in the active
  drawing, however many reads came after it, and anything the user did by hand after that
  call. Call it again to go further back. `NOTHING_TO_UNDO` means this server has made no
  change in that drawing (since it started).
- `drawing` `redo` re-applies what `undo` just reverted, but only as the very next call: any
  other call in between, even a read, ends the redo chance (`NOTHING_TO_REDO`).
- Prefer erasing a known handle when the mistake is a single entity.
- A failed create returns an error such as `create-dimension-linear: the CAD created nothing
  (invalid input?)`. Nothing was added; correct the input (coincident points, missing circle for
  a radius dimension, zero-length line) and call again.

## Headless (ezdxf) quirks

- Unsupported there: `offset`, `fillet`, `chamfer`, `execute_lisp`, `plot_pdf`. Do the geometry
  arithmetic yourself (e.g. draw the offset rectangle directly) and say so.
- Nothing is on disk until `drawing` `save_as_dxf` (or `save` with a `.dxf` path).
