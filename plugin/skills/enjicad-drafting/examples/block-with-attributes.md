# Example: a tagged valve symbol, inserted three times

**Request:** "Make a gate-valve symbol with a tag, put V-101, V-102, V-103 along y=0 every 1000."

## Calls

1. `block` `define`:

   ```json
   {"operation": "define", "data": {"name": "GATE-VALVE", "entities": [
     {"type": "POLYLINE", "points": [[-100, -60], [100, 60], [100, -60], [-100, 60]], "closed": true},
     {"type": "LINE", "x1": 0, "y1": 0, "x2": 0, "y2": 120},
     {"type": "ATTDEF", "tag": "TAG", "x": 0, "y": 160, "prompt": "Valve tag", "default": "V-?", "height": 60}
   ]}}
   ```

   Coordinates are relative to the insertion point (0,0). Tags must be ASCII without spaces.
2. `block` `insert_with_attributes` three times:
   `{name: "GATE-VALVE", x: 0, y: 0, attributes: {TAG: "V-101"}}`, then x 1000 and 2000.
3. Verify one: `block` `get_attributes {entity_id: <handle>}` → `{"TAG": "V-102"}`.
4. To rename later: `block` `update_attribute {entity_id, tag: "TAG", value: "V-102A"}`.

## Pitfalls

- `insert` (without attributes) leaves attribute values at their defaults.
- Redefining `GATE-VALVE` replaces the definition; existing inserts update their graphics,
  not their attribute values.
- Block names may use letters, digits, `-`, `_`, `$` and spaces; `*`, quotes and other symbols are rejected.
