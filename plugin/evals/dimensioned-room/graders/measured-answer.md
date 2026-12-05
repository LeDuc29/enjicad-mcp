---
type: 'llm'
---

Pass if the room is drawn as a single closed rectangle or polyline (not four loose lines), two
linear dimensions are added (one horizontal, one vertical), the answer states the area as 24 m²
(24 000 000 mm²) and that figure comes from reading the entity back (an entity `get` result
with the area) or is explicitly computed from the confirmed corner points, and the answer names
the saved ./room.dxf. Fail if the area is wrong, if the drawing is never read back before
reporting, or if the answer claims a file that was not saved.
