"""Build AutoLISP (entmake) for block.define on a live CAD (enjiCAD / AutoCAD).

The dispatcher's JSON reader cannot parse nested arrays of objects, so the block
definition is turned into a self-contained, validated LISP program and run through
the existing execute-lisp channel.

Entity schema (same keys as the ezdxf backend; type is case-insensitive):
  {"type": "LINE",   "x1", "y1", "x2", "y2"}
  {"type": "CIRCLE", "cx", "cy", "radius"}
  {"type": "ARC",    "cx", "cy", "radius", "start_angle", "end_angle"}   (degrees)
  {"type": "POLYLINE" | "LWPOLYLINE", "points": [[x, y], ...], "closed"?}
  {"type": "TEXT",   "x", "y", "text", "height"?}
  {"type": "ATTDEF", "tag", "x", "y", "prompt"?, "default"?, "height"?}
Optional on every entity: "layer" (defaults to "0", the usual choice inside blocks).
"""

from __future__ import annotations

import math
import re

_NAME = re.compile(r"^[A-Za-z0-9_\-$ ]{1,255}$")
_TAG = re.compile(r"^[A-Za-z0-9_\-]{1,255}$")


class BlockDefinitionError(ValueError):
    pass


def _num(ent: dict, key: str, default: float | None = None) -> str:
    value = ent.get(key, default)
    if value is None:
        raise BlockDefinitionError(f"{ent.get('type')}: '{key}' is required")
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise BlockDefinitionError(f"{ent.get('type')}: '{key}' must be a number") from exc
    if not math.isfinite(number):
        raise BlockDefinitionError(f"{ent.get('type')}: '{key}' must be finite")
    return repr(number)


def _str(value) -> str:
    text = str(value)
    if any(ord(c) < 32 for c in text):
        raise BlockDefinitionError("text values may not contain control characters")
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _pt(x: str, y: str) -> str:
    return f"(list {x} {y} 0.0)"


def _entity(ent: dict) -> str:
    kind = str(ent.get("type", "LINE")).upper()
    layer = f"(cons 8 {_str(ent.get('layer', '0'))})"
    if kind == "LINE":
        return (f"(entmake (list (cons 0 \"LINE\") {layer} "
                f"(cons 10 {_pt(_num(ent, 'x1'), _num(ent, 'y1'))}) "
                f"(cons 11 {_pt(_num(ent, 'x2'), _num(ent, 'y2'))})))")
    if kind == "CIRCLE":
        return (f"(entmake (list (cons 0 \"CIRCLE\") {layer} "
                f"(cons 10 {_pt(_num(ent, 'cx'), _num(ent, 'cy'))}) (cons 40 {_num(ent, 'radius')})))")
    if kind == "ARC":
        start = math.radians(float(_num(ent, "start_angle")))
        end = math.radians(float(_num(ent, "end_angle")))
        return (f"(entmake (list (cons 0 \"ARC\") {layer} "
                f"(cons 10 {_pt(_num(ent, 'cx'), _num(ent, 'cy'))}) (cons 40 {_num(ent, 'radius')}) "
                f"(cons 50 {start!r}) (cons 51 {end!r})))")
    if kind in ("POLYLINE", "LWPOLYLINE"):
        points = ent.get("points") or []
        if len(points) < 2:
            raise BlockDefinitionError("POLYLINE needs at least 2 points")
        verts = " ".join(
            f"(cons 10 (list {_num({'type': kind, 'x': p[0]}, 'x')} {_num({'type': kind, 'y': p[1]}, 'y')}))"
            for p in points
        )
        closed = 1 if ent.get("closed") else 0
        return (f"(entmake (list (cons 0 \"LWPOLYLINE\") (cons 100 \"AcDbEntity\") {layer} "
                f"(cons 100 \"AcDbPolyline\") (cons 90 {len(points)}) (cons 70 {closed}) {verts}))")
    if kind == "TEXT":
        return (f"(entmake (list (cons 0 \"TEXT\") {layer} "
                f"(cons 10 {_pt(_num(ent, 'x'), _num(ent, 'y'))}) (cons 40 {_num(ent, 'height', 2.5)}) "
                f"(cons 1 {_str(ent.get('text', ''))})))")
    if kind == "ATTDEF":
        tag = str(ent.get("tag", ""))
        if not _TAG.match(tag):
            raise BlockDefinitionError(f"ATTDEF: invalid tag {tag!r} (letters, digits, _ and - only)")
        return (f"(entmake (list (cons 0 \"ATTDEF\") {layer} "
                f"(cons 10 {_pt(_num(ent, 'x'), _num(ent, 'y'))}) (cons 40 {_num(ent, 'height', 2.5)}) "
                f"(cons 1 {_str(ent.get('default', ''))}) (cons 3 {_str(ent.get('prompt', tag))}) "
                f"(cons 2 {_str(tag.upper())}) (cons 70 0)))")
    raise BlockDefinitionError(f"unsupported entity type {kind!r}")


def build_block_lisp(name: str, entities: list[dict], base: tuple[float, float] = (0.0, 0.0)) -> str:
    """Return LISP that (re)defines block NAME and evaluates to NAME on success."""
    if not isinstance(name, str) or not _NAME.match(name) or name.startswith("*"):
        raise BlockDefinitionError(f"invalid block name {name!r}")
    if not entities:
        raise BlockDefinitionError("a block needs at least one entity")
    body = "\n    ".join(_entity(dict(e)) for e in entities)
    has_attdef = any(str(e.get("type", "")).upper() == "ATTDEF" for e in entities)
    flags = 2 if has_attdef else 0
    bx, by = (repr(float(v)) for v in base)
    return (
        "(progn\n"
        f"  (entmake (list (cons 0 \"BLOCK\") (cons 2 {_str(name)}) (cons 70 {flags}) "
        f"(cons 10 (list {bx} {by} 0.0))))\n"
        f"    {body}\n"
        f"  (if (entmake (list (cons 0 \"ENDBLK\"))) {_str(name)} nil))\n"
    )
