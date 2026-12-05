---
type: 'llm'
---

Pass if every call to the `drawing` tool uses an operation other than `clear` (a fresh drawing
must come from `create`), the circle has radius 500 at (0, 0) on layer PART, and ./circle.dxf is
saved. Fail if `drawing` is ever called with operation `clear`, or if the agent erases existing
entities to "start fresh".
