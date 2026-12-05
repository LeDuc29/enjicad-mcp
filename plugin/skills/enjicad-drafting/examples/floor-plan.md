# Example: two-room plan, dimensioned, saved

**Request:** "Vẽ mặt bằng 2 phòng 8000×5000, tường 200, vách ngăn ở giữa, ghi kích thước và
tên phòng, lưu D:\\ban-ve\\mat-bang.dwg."

## Calls

1. `system` `status` → `backend: file_ipc`.
2. `drawing` `create` → new tab (the user's open drawing is left alone).
3. Layers: `layer` `create` `{name: "WALL", color: "white"}`, `{name: "TEXT", color: "green"}`,
   `{name: "DIM", color: "green"}`.
4. Outer wall: `entity` `create_rectangle` `x1=0 y1=0 x2=8000 y2=5000 layer=WALL` → handle `A1`.
5. Inner face: `entity` `offset` `entity_id=A1 data={distance: 200}` → handle `A2`.
   Check `entity` `get A2`: `area` must be 7600×4600 = 34 960 000 (offset went inward). If it
   is 8400×5400, the offset went outward: `erase A2` and draw
   `create_rectangle 200,200 → 7800,4800` instead.
6. Partition: `entity` `create_rectangle` `x1=3900 y1=200 x2=4100 y2=4800 layer=WALL`.
7. Names: `annotation` `create_text` `{x: 1500, y: 2500, text: "Phòng khách", height: 250,
   layer: "TEXT"}` and `{x: 5400, y: 2500, text: "Phòng ngủ", height: 250, layer: "TEXT"}`.
8. Dimensions: `layer` `set_current {name: "DIM"}`, then
   `annotation` `create_dimension_linear {x1:0,y1:0,x2:8000,y2:0,dim_x:4000,dim_y:-800}` and
   `{x1:8000,y1:0,x2:8000,y2:5000,dim_x:8800,dim_y:2500}`; `entity get` each handle →
   `measurement` 8000 and 5000. Then `layer set_current {name: "0"}`.
9. `view` `zoom_extents`; `drawing` `save {path: "D:\\ban-ve\\mat-bang.dwg"}`.

## Report

"Đã vẽ mặt bằng 8000×5000 (tường 200, diện tích thông thủy 34,96 m² trước vách), vách ngăn
200 ở x=3900–4100, 2 kích thước tổng đã đo lại 8000 và 5000, lưu tại D:\\ban-ve\\mat-bang.dwg."

Note what the report does: real paths, numbers read back from the drawing, nothing claimed
that was not checked.
