# Drafting conventions for enjicad-mcp work

These are sensible defaults. The user's own standard (their template, office layer names,
TCVN/ISO sheet sizes) always wins: check `layer` `list` on an existing drawing first and reuse
its layers instead of inventing new ones.

## Units and scale

- Model space in **millimetres**, drawn 1:1. 1 m = 1000.
- Text height in model space = paper height × scale factor. At 1:100: 2.5 mm on paper → `250`;
  at 1:50 → `125`.
- Dimension positions: keep dimension lines 600–1000 off the object for a 1:100 plan, and
  chain them on one line per side.

## Layers (plans)

| Layer | Color | Linetype | Content |
|---|---|---|---|
| `WALL` | white (7) | CONTINUOUS | walls, columns |
| `DOOR` | yellow (2) | CONTINUOUS | door leaves and swings |
| `WINDOW` | cyan (4) | CONTINUOUS | windows |
| `GRID` | red (1) | CENTER | axis grid |
| `TEXT` | green (3) | CONTINUOUS | room names, notes |
| `DIM` | green (3) | CONTINUOUS | dimensions |
| `HATCH` | 8 | CONTINUOUS | wall/material fills |

Mechanical parts: `OUTLINE` (white), `HIDDEN` (HIDDEN linetype), `CENTER` (CENTER linetype),
`DIM`, `TEXT`.

Vietnamese names (`Tường`, `Cửa`) are fine in layers, text, MTEXT and attributes; the server
round-trips them. Keep block names and attribute tags ASCII (`DOOR-900`, `ROOM_NO`).

## Geometry habits

- Closed outlines as one closed polyline/rectangle (so hatch and area work).
- A door: leaf as a line, swing as a 90° `create_arc` centred on the hinge.
- Wall thickness: draw outer rectangle, then inner rectangle offset by the thickness (`offset`
  live, or computed coordinates headless), hatch between them only if asked.
- Repeated items (doors, columns, furniture): `block` `define` once, then insert.
- Read back key numbers with `entity` `get` before you report them.
