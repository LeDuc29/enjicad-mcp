# enjicad-mcp tool reference

Every tool takes `operation` plus either top-level fields or a `data` object, exactly as below.
Coordinates are drawing units (assume mm). Angles are degrees, counter-clockwise from +X.
Every create returns `{"handle": "..."}` (sometimes `entity_type` too); keep the handles.

## drawing

| operation | parameters | notes |
|---|---|---|
| `create` | — | enjiCAD: opens a new drawing tab, returns `new_document: true`. Headless: new in-memory DXF. |
| `open` | `data.path` | Activates the drawing if it is already open (`already_open`). |
| `info` | — | extents, entity count, layers, blocks |
| `save` | `data.path?` | `.dwg` path, or QSAVE when omitted |
| `save_as_dxf` | `data.path` | |
| `plot_pdf` | `data.path` | Extents, fit to page, landscape; uses the CAD's PDF plotter API (no dialogs). |
| `purge` | — | removes unused layers/blocks/styles |
| `get_variables` | `data.names: [..]` | e.g. `["CLAYER","INSUNITS"]` |
| `undo` / `redo` | — | `undo` reverts the last **changing** MCP call in this drawing (reads in between are skipped); `redo` works only straight after `undo`, before any other call. `NOTHING_TO_UNDO` when this server has made no change in the drawing. |
| `clear` | — | **erases everything** in the active drawing |

## entity

| operation | parameters |
|---|---|
| `create_line` | `x1, y1, x2, y2, layer?` |
| `create_circle` | `data: {cx, cy, radius}, layer?` |
| `create_polyline` | `points: [[x,y],...], data: {closed?}, layer?` |
| `create_rectangle` | `x1, y1, x2, y2, layer?` (two opposite corners) |
| `create_arc` | `data: {cx, cy, radius, start_angle, end_angle}, layer?` |
| `create_ellipse` | `data: {cx, cy, major_x, major_y, ratio}, layer?` — `(major_x, major_y)` is the absolute end point of the major axis; `ratio` = minor/major |
| `create_mtext` | `data: {x, y, width, text, height?}, layer?` |
| `create_hatch` | `entity_id` (closed boundary), `data: {pattern?, scale?, angle?}` |
| `list` / `count` | `layer?` |
| `get` | `entity_id` → type, layer and geometry (see below) |
| `copy` / `move` | `entity_id, data: {dx, dy}` (copy returns the new handle) |
| `rotate` | `entity_id, data: {cx, cy, angle}` |
| `scale` | `entity_id, data: {cx, cy, factor}` |
| `mirror` | `entity_id, x1, y1, x2, y2` (mirror line; returns the new handle) |
| `offset` | `entity_id, data: {distance}` — live CAD only |
| `array` | `entity_id, data: {rows, cols, row_dist, col_dist}` (rectangular) |
| `fillet` | `data: {id1, id2, radius}` — live CAD only; `radius: 0` makes a sharp corner |
| `chamfer` | `data: {id1, id2, dist1, dist2}` — live CAD only |
| `erase` | `entity_id` |

`get` returns, by type: LINE `start, end, length`; CIRCLE `center, radius`; ARC `center,
radius, start_angle, end_angle`; LWPOLYLINE `points, closed, area, length`; ELLIPSE `center,
major_axis` (vector), `ratio`; TEXT/MTEXT `text, insert, height`; INSERT `block, insert, scale,
rotation, has_attributes`; DIMENSION `measurement, unit, dim_type, text_override`; HATCH
`area`, `boundaries`.

Fillet and chamfer pick each object at its midpoint, so the half containing the midpoint is the
part that is kept. They fail with an error when nothing changed (parallel lines, too short).

## layer

`list`; `create {name, color?, linetype?}`; `set_current {name}`;
`set_properties {name, color?, linetype?, lineweight?}`; `freeze`/`thaw`/`lock`/`unlock {name}`.
Colors: ACI number 1–255 or a name (`red`, `yellow`, `green`, `cyan`, `blue`, `magenta`,
`white`, …). Linetypes are loaded on demand (`DASHED`, `CENTER`, `HIDDEN`, …). Lineweight in mm.

## block

| operation | parameters |
|---|---|
| `list` | — |
| `define` | `data: {name, entities: [...]}` — entity `type`: `LINE {x1,y1,x2,y2}`, `CIRCLE {cx,cy,radius}`, `ARC {cx,cy,radius,start_angle,end_angle}`, `POLYLINE {points, closed?}`, `TEXT {x,y,text,height?}`, `ATTDEF {tag,x,y,prompt?,default?,height?}`; each may carry `layer`. Coordinates are relative to the base point (0,0). Redefining an existing name replaces it. |
| `insert` | `data: {name, x, y, scale?, rotation?}` |
| `insert_with_attributes` | `data: {name, x, y, scale?, rotation?, attributes: {TAG: value}}` |
| `get_attributes` | `data: {entity_id}` |
| `update_attribute` | `data: {entity_id, tag, value}` |

## annotation

| operation | parameters |
|---|---|
| `create_text` | `data: {x, y, text, height?, rotation?, layer?}` |
| `create_dimension_linear` | `data: {x1, y1, x2, y2, dim_x, dim_y}` — horizontal when the dimension line point is above/below, vertical when left/right |
| `create_dimension_aligned` | `data: {x1, y1, x2, y2, offset}` |
| `create_dimension_angular` | `data: {cx, cy, x1, y1, x2, y2}` — vertex then one point on each leg |
| `create_dimension_radius` | `data: {cx, cy, radius, angle}` — needs an existing circle/arc at that center and radius |
| `create_leader` | `data: {points: [[x,y],...], text}` |

Dimensions use the drawing's current dimension style. Put them on a `DIM` layer by making it
current first (`layer` `set_current`), then restore.

## view

`zoom_extents`; `zoom_window {x1,y1,x2,y2}`; `get_screenshot {screenshot_path?}` (absolute new
`.png`; the CAD window is restored if minimised).

## system

`status`, `health`, `runtime`, `init`; `desktop` (window and pending-request state without
sending anything); `acknowledge {request_id}`; `execute_lisp {code}` (live CAD only; a result
string starting with `ERROR:` is reported as a failure).
