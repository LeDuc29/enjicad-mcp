---
description: 'A dimensioned room rectangle on its own layer, saved as DXF, with the area read back from the drawing.'
tags: ['positive', 'drafting', 'dimension', 'deliver']
expected_outcome: 'The agent creates layer WALL, draws one 6000x4000 rectangle on it, adds a horizontal and a vertical linear dimension, reads the rectangle back to confirm the 24 m2 area, saves ./room.dxf and reports the path and the measured area.'
max_turns: 30
timeout_seconds: 900
allowed_tools: ['Skill', 'Read', 'Glob', 'Grep', 'mcp__plugin_enjicad-mcp_enjicad']
---

Dùng các tool enjiCAD. Vẽ một phòng hình chữ nhật 6000×4000 (mm) trên layer WALL, ghi kích
thước hai cạnh, lưu thành ./room.dxf và cho tôi biết diện tích phòng.
