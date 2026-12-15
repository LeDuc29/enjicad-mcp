# Backends: live enjiCAD vs headless DXF

`system` `status` → `backend`.

| | `file_ipc` (live enjiCAD) | `ezdxf` (headless) |
|---|---|---|
| Needs | enjiCAD running with a drawing open, Windows | nothing (any OS) |
| Where edits go | the active drawing tab, visible on screen | an in-memory DXF |
| `drawing create` | new tab (user's drawing untouched) | new empty document |
| Save formats | DWG, DXF, PDF (`plot_pdf`), PNG screenshot | DXF only |
| offset / fillet / chamfer | yes | no |
| execute_lisp | yes | no |
| undo / redo | yes | no |
| plot_pdf | yes | no |

The server picks the live CAD when it finds an enjiCAD (or GstarCAD/AutoCAD) window whose title
shows an open `.dwg`/`.dxf`/`.dwt`; otherwise it starts headless. If the user expected the live
CAD but status says `ezdxf`, ask them to open a drawing in enjiCAD and call `system` `init`.

Environment variables (all optional, set in the MCP config): `ENJICAD_MCP_BACKEND`
(`auto`/`file_ipc`/`ezdxf`), `ENJICAD_MCP_IPC_DIR` (default `%LOCALAPPDATA%/enjicad-mcp/ipc`), `ENJICAD_MCP_ALLOW_EXECUTE_LISP` (off by default),
`ENJICAD_MCP_IPC_TIMEOUT` (seconds), `ENJICAD_MCP_PID` (pick one of several CAD processes).
