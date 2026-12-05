"""enjiCAD MCP server — drive enjiCAD (GstarCAD-based) from MCP clients over COM + file IPC,
with an ezdxf headless fallback. Forked from puran-water/autocad-mcp (MIT)."""

import os as _os

__version__ = "0.1.0"

# ENJICAD_MCP_* is the public spelling; the code reads the upstream AUTOCAD_MCP_* names.
for _key, _value in list(_os.environ.items()):
    if _key.startswith("ENJICAD_MCP_"):
        _os.environ.setdefault("AUTOCAD_MCP_" + _key[len("ENJICAD_MCP_"):], _value)
