"""End-to-end test of enjicad-mcp against a live enjiCAD, through the real MCP stdio
protocol (as Claude or any MCP client uses it). Not collected by pytest.

    .venv\\Scripts\\python.exe tests\\e2e\\run_e2e.py [--out DIR] [--skip-busy] [--skip-headless]

Prerequisite: enjiCAD running with a drawing open, no dialog, no command running.
The run works only in drawing tabs it opens itself, checks at the end that the drawing
the user had active is unchanged, and closes its own tabs without saving.

Phases
  1 setup          server handshake, tool list, new tab, units
  2 layers         create / current / properties / lock / freeze
  3 geometry       every creator, read back and measured
  4 transforms     move rotate scale mirror copy offset array fillet chamfer, measured
  5 text           Vietnamese / symbols / quotes round trip (TEXT, MTEXT, layer names)
  6 annotation     linear / aligned / angular / radius dims (measured values) and leader
  7 blocks         define with ATTDEF, insert, attributes read / update
  8 lifecycle      erase, undo, redo
  9 errors         invalid handles, missing block / layer / file, bad input: clean errors
 10 robustness     parallel calls, 100-entity batch timing, CAD busy refusal, server restart
 11 output         save DWG, DXF, PDF, PNG; DXF re-read with ezdxf and cross-checked
 12 documents      open / clear in own tabs; the user's drawing unchanged
 13 headless       the same server on the ezdxf backend (no CAD)
Exit code 0 only when no step fails.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import subprocess
import sys
import time
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parents[2]
PYTHON = Path(sys.executable)
TOL = 1e-3


# --------------------------------------------------------------------------- helpers

def parse(result) -> dict:
    texts = [c.text for c in result.content if getattr(c, "type", "") == "text"]
    try:
        data = json.loads(texts[0]) if texts else {}
    except json.JSONDecodeError:
        data = {"ok": False, "error": f"non-JSON: {texts[0][:200]}"}
    if not isinstance(data, dict):
        data = {"ok": True, "payload": data}
    return data


def near(a, b, tol=TOL):
    return abs(float(a) - float(b)) <= tol


def pt_near(p, q, tol=TOL):
    return bool(p) and len(p) >= 2 and near(p[0], q[0], tol) and near(p[1], q[1], tol)


def has(text):
    return lambda p: None if text in json.dumps(p, ensure_ascii=False) else f"{text!r} not in {json.dumps(p, ensure_ascii=False)[:140]}"


def com_app():
    import pythoncom
    import win32com.client

    from enjicad_mcp.native_input import com_progids

    pythoncom.CoInitialize()
    for progid in com_progids():
        try:
            return win32com.client.GetActiveObject(progid)
        except Exception:
            continue
    raise SystemExit("no running CAD reachable over COM")


def user_document_snapshot() -> dict:
    doc = com_app().ActiveDocument
    return {"name": str(doc.Name), "full": str(doc.FullName or ""), "count": int(doc.ModelSpace.Count),
            "saved": bool(doc.Saved)}


def close_test_documents(out: Path, created: set[str]) -> list[str]:
    """Close (without saving) the tabs this run opened: files under OUT and the
    unsaved DrawingN tabs it created. The user's own drawings are left alone."""
    try:
        app = com_app()
        root = os.path.normcase(str(out.resolve()))
        closed = []
        for doc in list(app.Documents):
            full = os.path.normcase(str(doc.FullName or ""))
            if (full and full.startswith(root)) or (not full and str(doc.Name) in created):
                name = str(doc.Name)
                doc.Close(False)
                closed.append(name)
        return closed
    except Exception as exc:  # cleanup must never hide the test result
        print("cleanup failed:", exc)
        return []


class Run:
    def __init__(self, session, rows, ctx, prefix=""):
        self.session, self.rows, self.ctx, self.prefix = session, rows, ctx, prefix

    async def call(self, tool, args):
        return parse(await self.session.call_tool(tool, args))

    async def step(self, name, tool, args, check=None, save=None, expect_error=None, stop_on_fail=False):
        """check(payload) -> None or a failure message.  expect_error: substring the
        call's error must contain (a negative case passes when it fails cleanly)."""
        name = self.prefix + name
        t0 = time.monotonic()
        payload = None
        try:
            data = await self.call(tool, args)
            ok = bool(data.get("ok", "error" not in data))
            payload = data.get("payload")
            if expect_error is not None:
                err = str(data.get("error"))
                if ok:
                    ok, note = False, f"expected an error containing {expect_error!r}, got success: {json.dumps(payload)[:100]}"
                elif expect_error.lower() not in err.lower():
                    ok, note = False, f"wrong error: {err[:140]}"
                else:
                    ok, note = True, f"clean error: {err[:120]}"
            else:
                if ok and check:
                    msg = check(payload)
                    if msg:
                        ok, data["error"] = False, msg
                if ok and save:
                    for key, field in save.items():
                        self.ctx[key] = payload[field]
                note = str(data.get("error"))[:170] if not ok else json.dumps(payload, default=str, ensure_ascii=False)[:120]
        except Exception as exc:
            ok, note = False, f"EXC {type(exc).__name__}: {exc}"[:170]
        self.record(name, ok, time.monotonic() - t0, note)
        if stop_on_fail and not ok:
            raise SystemExit(f"aborting: {name} failed")
        return payload

    def record(self, name, ok, seconds, note):
        self.rows.append((name, ok, seconds, note))
        print(f"{'PASS' if ok else 'FAIL'} {name:<38} {note}")

    async def get(self, handle):
        data = await self.call("entity", {"operation": "get", "entity_id": str(handle)})
        return data.get("payload") or {}


def e(op, **kw):
    return {"operation": op, **kw}


def server_params(**env_overrides):
    env = {**os.environ, **env_overrides}
    return StdioServerParameters(command=str(PYTHON), args=["-m", "enjicad_mcp"], env=env, cwd=str(ROOT))


# --------------------------------------------------------------------------- live phases

async def live_phases(r: Run, out: Path, opts) -> None:
    c = r.ctx

    # 1 setup
    await r.step("system.health", "system", e("health"), stop_on_fail=True)
    await r.step("system.status: COM transport", "system", e("status"),
                 check=lambda p: None if p.get("input_transport") == "com_sendcommand" else f"transport={p.get('input_transport')}")
    await r.step("drawing.create (new tab)", "drawing", e("create"), check=has("new_document"), save={"doc": "drawing"}, stop_on_fail=True)
    c.setdefault("created_docs", set()).add(c["doc"])
    await r.step("new tab is empty", "drawing", e("info"),
                 check=lambda p: None if p.get("entity_count") == 0 else f"not empty: {p}", stop_on_fail=True)
    await r.step("get_variables bound to new tab", "drawing", e("get_variables", data={"names": ["DWGNAME", "INSUNITS", "ACADVER"]}),
                 check=lambda p: None if p.get("DWGNAME") == c["doc"] else f"DWGNAME={p.get('DWGNAME')}")

    # 2 layers
    await r.step("layer.create E2E-A red", "layer", e("create", data={"name": "E2E-A", "color": "red"}))
    await r.step("layer.create E2E-B", "layer", e("create", data={"name": "E2E-B", "color": 3}))
    await r.step("layer.create again = existed", "layer", e("create", data={"name": "E2E-A", "color": "red"}),
                 check=lambda p: None if p.get("existed") is True else f"{p}")
    await r.step("layer.set_current E2E-A", "layer", e("set_current", data={"name": "E2E-A"}))
    await r.step("layer.set_properties blue", "layer", e("set_properties", data={"name": "E2E-B", "color": "blue", "lineweight": 0.35}),
                 check=lambda p: None if p.get("color") == 5 else f"{p}")
    await r.step("layer.list", "layer", e("list"), check=has("E2E-B"))

    # 3 geometry, each read back and measured
    async def create_and_check(name, args, key, check):
        p = await r.step(name, "entity", args, save={key: "handle"})
        if p and key in c:
            g = await r.get(c[key])
            msg = check(g)
            r.record(f"  measured {key}", msg is None, 0.0, msg or json.dumps(g, ensure_ascii=False)[:120])

    await create_and_check("create_line", e("create_line", x1=0, y1=0, x2=1000, y2=0, layer="E2E-A"), "line",
                           lambda g: None if pt_near(g["start"], (0, 0)) and pt_near(g["end"], (1000, 0)) and g["layer"] == "E2E-A" else f"{g}")
    await create_and_check("create_line 2", e("create_line", x1=0, y1=0, x2=0, y2=800, layer="E2E-A"), "line2",
                           lambda g: None if pt_near(g["end"], (0, 800)) else f"{g}")
    await create_and_check("create_circle on E2E-B", e("create_circle", data={"cx": 500, "cy": 400, "radius": 150}, layer="E2E-B"), "circle",
                           lambda g: None if pt_near(g["center"], (500, 400)) and near(g["radius"], 150) and g["layer"] == "E2E-B" else f"{g}")
    await r.step("CLAYER unchanged by layer=", "drawing", e("get_variables", data={"names": ["CLAYER"]}),
                 check=lambda p: None if p.get("CLAYER") == "E2E-A" else f"CLAYER={p.get('CLAYER')}")
    await create_and_check("create_rectangle", e("create_rectangle", x1=1200, y1=0, x2=1800, y2=400), "rect",
                           lambda g: None if near(g["area"], 240000) and near(g["length"], 2000) and g["closed"] and g["layer"] == "E2E-A" else f"{g}")
    await create_and_check("create_polyline", e("create_polyline", points=[[0, 1000], [400, 1200], [800, 1000]]), "pline",
                           lambda g: None if len(g["points"]) == 3 and pt_near(g["points"][1], (400, 1200)) else f"{g}")
    await create_and_check("create_arc", e("create_arc", data={"cx": 2200, "cy": 200, "radius": 200, "start_angle": 0, "end_angle": 180}), "arc",
                           lambda g: None if near(g["radius"], 200) and near(g["start_angle"], 0) and near(g["end_angle"], 180) else f"{g}")
    await create_and_check("create_ellipse", e("create_ellipse", data={"cx": 2800, "cy": 200, "major_x": 3100, "major_y": 200, "ratio": 0.5}), "ellipse",
                           lambda g: None if pt_near(g["center"], (2800, 200)) and near(g["ratio"], 0.5) and pt_near(g["major_axis"], (300, 0)) else f"{g}")
    await create_and_check("create_mtext", e("create_mtext", data={"x": 0, "y": -300, "width": 800, "text": "E2E MTEXT", "height": 50}), "mtext",
                           lambda g: None if g.get("text") == "E2E MTEXT" and near(g["height"], 50) else f"{g}")
    await r.step("create_hatch SOLID-free ANSI31", "entity", e("create_hatch", entity_id=c.get("rect", ""), data={"pattern": "ANSI31", "scale": 10}), save={"hatch": "handle"})
    if "hatch" in c:
        g = await r.get(c["hatch"])
        r.record("  measured hatch area", near(g.get("area") or 0, 240000, 1), 0.0, f"area={g.get('area')}")
    await r.step("entity.count = 9", "entity", e("count"), check=lambda p: None if p.get("count") == 9 else f"{p}")
    await r.step("entity.list by layer E2E-B", "entity", e("list", layer="E2E-B"),
                 check=lambda p: None if [x["handle"] for x in p["entities"]] == [c.get("circle")] else f"{p}")

    # 4 transforms, measured
    await r.step("copy circle dy=-600", "entity", e("copy", entity_id=c["circle"], data={"dx": 0, "dy": -600}), save={"circle2": "handle"})
    g = await r.get(c.get("circle2", ""))
    r.record("  measured copy", pt_near(g.get("center", (0, 0)), (500, -200)) and near(g.get("radius", 0), 150), 0.0, f"{g.get('center')} r={g.get('radius')}")
    await r.step("move circle dx=50", "entity", e("move", entity_id=c["circle"], data={"dx": 50, "dy": 0}))
    g = await r.get(c["circle"])
    r.record("  measured move", pt_near(g["center"], (550, 400)), 0.0, f"{g['center']}")
    await r.step("scale circle x1.2", "entity", e("scale", entity_id=c["circle"], data={"cx": 550, "cy": 400, "factor": 1.2}))
    g = await r.get(c["circle"])
    r.record("  measured scale", near(g["radius"], 180), 0.0, f"r={g['radius']}")
    await r.step("rotate polyline 15deg", "entity", e("rotate", entity_id=c["pline"], data={"cx": 0, "cy": 1000, "angle": 15}))
    g = await r.get(c["pline"])
    a = math.radians(15)
    want = (400 * math.cos(a) - 200 * math.sin(a), 1000 + 400 * math.sin(a) + 200 * math.cos(a))
    r.record("  measured rotate", pt_near(g["points"][0], (0, 1000)) and pt_near(g["points"][1], want), 0.0, f"{g['points'][1]} want {want}")
    await r.step("mirror polyline about x=1000", "entity", e("mirror", entity_id=c["pline"], x1=1000, y1=0, x2=1000, y2=100), save={"mirror": "handle"})
    g = await r.get(c.get("mirror", ""))
    r.record("  measured mirror", bool(g.get("points")) and pt_near(g["points"][0], (2000, 1000)), 0.0, f"{g.get('points', [None])[0]}")
    await r.step("offset rectangle 50", "entity", e("offset", entity_id=c["rect"], data={"distance": 50}), save={"offset": "handle"})
    g = await r.get(c.get("offset", ""))
    r.record("  measured offset", near(g.get("area", 0), 350000) or near(g.get("area", 0), 150000), 0.0, f"area={g.get('area')} (700x500 or 500x300)")
    before = (await r.call("entity", e("count"))).get("payload", {}).get("count", 0)
    await r.step("array 2x3", "entity", e("array", entity_id=c["circle2"], data={"rows": 2, "cols": 3, "row_dist": -400, "col_dist": 400}))
    after = (await r.call("entity", e("count"))).get("payload", {}).get("count", 0)
    r.record("  measured array (+5)", after - before == 5, 0.0, f"{before} -> {after}")
    p3 = await r.step("line for chamfer A", "entity", e("create_line", x1=4000, y1=0, x2=4600, y2=0), save={"l3": "handle"})
    p4 = await r.step("line for chamfer B", "entity", e("create_line", x1=4000, y1=0, x2=4000, y2=600), save={"l4": "handle"})
    if p3 and p4:
        await r.step("chamfer 100/100", "entity", e("chamfer", data={"id1": c["l3"], "id2": c["l4"], "dist1": 100, "dist2": 100}))
        g3, g4 = await r.get(c["l3"]), await r.get(c["l4"])
        ends3 = [tuple(g3.get("start", ())), tuple(g3.get("end", ()))]
        ends4 = [tuple(g4.get("start", ())), tuple(g4.get("end", ()))]
        ok = any(pt_near(p, (4100, 0)) for p in ends3) and any(pt_near(p, (4000, 100)) for p in ends4)
        r.record("  measured chamfer", ok, 0.0, f"A={ends3} B={ends4}")
    await r.step("line for fillet A", "entity", e("create_line", x1=5000, y1=0, x2=5600, y2=0), save={"f1": "handle"})
    await r.step("line for fillet B", "entity", e("create_line", x1=5000, y1=100, x2=5000, y2=700), save={"f2": "handle"})
    await r.step("fillet r=0 (close the gap)", "entity", e("fillet", data={"id1": c.get("f1", ""), "id2": c.get("f2", ""), "radius": 0}))
    g1, g2 = await r.get(c.get("f1", "")), await r.get(c.get("f2", ""))
    ok = bool(g1.get("start")) and any(pt_near(p, (5000, 0)) for p in (g2.get("start", (0, 0)), g2.get("end", (0, 0))))
    r.record("  measured fillet", ok, 0.0, f"B={g2.get('start')}..{g2.get('end')}")

    # 5 text round trip
    for label, txt in [("vietnamese", "Phòng khách 25m² – Tầng 1"), ("symbols", "Ø50 ±0.1 ° ≥ ≤"),
                       ("quotes+backslash", 'Say "hi" \\ C:\\path'), ("accents upper", "ĐƯỜNG ỐNG CẤP NƯỚC")]:
        p = await r.step(f"create_text {label}", "annotation", e("create_text", data={"x": 0, "y": -600 - 120 * len(c.setdefault('texts', [])), "text": txt, "height": 60}))
        if p:
            c["texts"].append(p.get("handle", ""))
            g = await r.get(p.get("handle", ""))
            r.record(f"  round trip {label}", g.get("text") == txt, 0.0, f"{g.get('text')!r}")
    p = await r.step("create_mtext vietnamese", "entity", e("create_mtext", data={"x": 2500, "y": -600, "width": 1500, "text": "Mặt bằng tầng 1 – tỉ lệ 1:100", "height": 60}))
    if p:
        g = await r.get(p.get("handle", ""))
        r.record("  round trip mtext", g.get("text") == "Mặt bằng tầng 1 – tỉ lệ 1:100", 0.0, f"{g.get('text')!r}")
    await r.step("layer with Vietnamese name", "layer", e("create", data={"name": "Tường-Gạch", "color": "red"}))
    await r.step("  line on that layer", "entity", e("create_line", x1=0, y1=-1200, x2=500, y2=-1200, layer="Tường-Gạch"), save={"vnline": "handle"})
    g = await r.get(c.get("vnline", ""))
    r.record("  layer name round trip", g.get("layer") == "Tường-Gạch", 0.0, f"{g.get('layer')!r}")

    # 6 annotation, measured
    async def dim(name, args, expect, unit="drawing"):
        p = await r.step(name, "annotation", args)
        if p and p.get("handle"):
            g = await r.get(p.get("handle", ""))
            ok = g.get("measurement") is not None and near(g["measurement"], expect, 1e-2) and g.get("unit") == unit
            r.record(f"  measured {name}", ok, 0.0, f"{g.get('measurement')} {g.get('unit')} (want {expect} {unit})")
        elif p is not None:
            r.record(f"  handle for {name}", False, 0.0, f"no handle: {p}")

    await dim("dim_linear 600", e("create_dimension_linear", data={"x1": 1200, "y1": 0, "x2": 1800, "y2": 0, "dim_x": 1500, "dim_y": -150}), 600)
    await dim("dim_aligned 400", e("create_dimension_aligned", data={"x1": 1800, "y1": 0, "x2": 1800, "y2": 400, "offset": 150}), 400)
    await dim("dim_angular 90", e("create_dimension_angular", data={"cx": 0, "cy": 0, "x1": 500, "y1": 0, "x2": 0, "y2": 500}), 90, "deg")
    await dim("dim_radius 200", e("create_dimension_radius", data={"cx": 2200, "cy": 200, "radius": 200, "angle": 45}), 200)
    await r.step("leader", "annotation", e("create_leader", data={"points": [[550, 400], [800, 700], [1000, 700]], "text": "Ghi chú E2E"}), check=has("handle"))

    # 7 blocks
    await r.step("block.define with ATTDEF", "block", e("define", data={"name": "E2E_VALVE", "entities": [
        {"type": "circle", "cx": 0, "cy": 0, "radius": 50},
        {"type": "line", "x1": -50, "y1": 0, "x2": 50, "y2": 0},
        {"type": "arc", "cx": 0, "cy": 0, "radius": 30, "start_angle": 0, "end_angle": 90},
        {"type": "polyline", "points": [[-50, -50], [50, 50]]},
        {"type": "text", "x": -40, "y": -80, "text": "Van", "height": 15},
        {"type": "attdef", "tag": "TAG", "x": 0, "y": 70, "prompt": "Tag", "default": "V-0", "height": 20}]}),
        check=has("E2E_VALVE"))
    await r.step("block.define plain", "block", e("define", data={"name": "E2E_PLAIN", "entities": [{"type": "circle", "cx": 0, "cy": 0, "radius": 30}]}))
    await r.step("block.list", "block", e("list"), check=lambda p: None if {"E2E_VALVE", "E2E_PLAIN"} <= set(p["blocks"]) else f"{p}")
    p = await r.step("block.insert scale 2 rot 30", "block", e("insert", data={"name": "E2E_PLAIN", "x": 3500, "y": 200, "scale": 2, "rotation": 30}))
    if p:
        g = await r.get(p.get("handle", ""))
        r.record("  measured insert", g.get("block") == "E2E_PLAIN" and near(g.get("scale", 0), 2) and near(g.get("rotation", 0), 30)
                 and pt_near(g.get("insert", (0, 0)), (3500, 200)), 0.0, f"{g}")
    await r.step("insert_with_attributes", "block", e("insert_with_attributes", data={"name": "E2E_VALVE", "x": 3500, "y": 800, "attributes": {"TAG": "V-101"}}), save={"valve": "handle"})
    await r.step("get_attributes = V-101", "block", e("get_attributes", data={"entity_id": c.get("valve", "")}), check=has("V-101"))
    await r.step("update_attribute Vietnamese", "block", e("update_attribute", data={"entity_id": c.get("valve", ""), "tag": "TAG", "value": "Van-Cấp-01"}))
    await r.step("get_attributes updated", "block", e("get_attributes", data={"entity_id": c.get("valve", "")}), check=has("Van-Cấp-01"))
    await r.step("block.define redefine E2E_PLAIN", "block", e("define", data={"name": "E2E_PLAIN", "entities": [{"type": "circle", "cx": 0, "cy": 0, "radius": 45}]}))

    # 8 lifecycle
    await r.step("erase line2", "entity", e("erase", entity_id=c["line2"]))
    await r.step("get erased -> error", "entity", e("get", entity_id=c["line2"]), expect_error="not found")
    await r.step("undo (skips the read-only get)", "drawing", e("undo"))
    await r.step("get after undo -> back", "entity", e("get", entity_id=c["line2"]), check=lambda p: None if pt_near(p.get("end"), (0, 800)) else f"{p}")
    await r.step("redo after a read -> refused", "drawing", e("redo"), expect_error="NOTHING_TO_REDO")
    await r.step("erase line2 again", "entity", e("erase", entity_id=c["line2"]))
    await r.step("undo", "drawing", e("undo"))
    await r.step("redo straight after undo", "drawing", e("redo"))
    await r.step("get after redo -> gone", "entity", e("get", entity_id=c["line2"]), expect_error="not found")
    for op in ("lock", "unlock", "freeze", "thaw"):
        await r.step(f"layer.{op} E2E-B", "layer", e(op, data={"name": "E2E-B"}),
                     check=lambda p, op=op: None if p.get({"lock": "locked", "unlock": "locked", "freeze": "frozen", "thaw": "frozen"}[op]) == (op in ("lock", "freeze")) else f"{p}")

    # 9 errors: every bad input must fail cleanly, never "succeed"
    await r.step("ERR get unknown handle", "entity", e("get", entity_id="FFFFFF"), expect_error="not found")
    await r.step("ERR move unknown handle", "entity", e("move", entity_id="FFFFFF", data={"dx": 1, "dy": 1}), expect_error="not found")
    await r.step("ERR circle radius -5", "entity", e("create_circle", data={"cx": 0, "cy": 0, "radius": -5}), expect_error="")
    await r.step("ERR insert missing block", "block", e("insert", data={"name": "NO_SUCH_BLOCK", "x": 0, "y": 0}), expect_error="not found")
    await r.step("ERR set_current missing layer", "layer", e("set_current", data={"name": "NO_SUCH_LAYER"}), expect_error="CLAYER")
    await r.step("ERR radius dim, no circle", "annotation", e("create_dimension_radius", data={"cx": 99999, "cy": 99999, "radius": 7, "angle": 0}), expect_error="no circle")
    await r.step("ERR block.define bad type", "block", e("define", data={"name": "BAD", "entities": [{"type": "SPLINE"}]}), expect_error="unsupported entity type")
    await r.step("ERR block.define bad name", "block", e("define", data={"name": 'A"B', "entities": [{"type": "LINE", "x1": 0, "y1": 0, "x2": 1, "y2": 1}]}), expect_error="invalid block name")
    await r.step("ERR open missing file", "drawing", e("open", data={"path": str(out / "does-not-exist.dwg")}), expect_error="not found")
    await r.step("ERR unknown operation", "entity", e("explode_everything"), expect_error="Unknown entity operation")
    await r.step("ERR lisp syntax", "system", e("execute_lisp", data={"code": "(+ 1 2"}), expect_error="LISP_PREFLIGHT")
    await r.step("still healthy after errors", "drawing", e("info"), check=lambda p: None if p.get("entity_count", 0) > 0 else f"{p}")

    # 10 robustness
    t0 = time.monotonic()
    results = await asyncio.gather(*[r.call("entity", e("create_line", x1=6000 + 10 * i, y1=0, x2=6000 + 10 * i, y2=100)) for i in range(5)])
    handles = [x.get("payload", {}).get("handle") for x in results]
    r.record("5 parallel calls serialized", all(x.get("ok") for x in results) and len(set(handles)) == 5, time.monotonic() - t0, f"{handles}")
    t0 = time.monotonic()
    ok = True
    for i in range(100):
        res = await r.call("entity", e("create_line", x1=7000, y1=i * 10, x2=7500, y2=i * 10))
        ok = ok and bool(res.get("ok"))
    dt = time.monotonic() - t0
    r.record("100 sequential creates", ok, dt, f"{dt:.1f}s = {1000 * dt / 100:.0f} ms/call")
    t0 = time.monotonic()
    code = "(progn (setq i 0) (repeat 100 (entmake (list (cons 0 \"LINE\") (list 10 8000.0 (* i 10.0) 0.0) (list 11 8500.0 (* i 10.0) 0.0))) (setq i (1+ i))) i)"
    await r.step("100 lines via one execute_lisp", "system", e("execute_lisp", data={"code": code}), check=has("100"))
    r.rows[-1] = (r.rows[-1][0], r.rows[-1][1], time.monotonic() - t0, r.rows[-1][3] + f" ({time.monotonic() - t0:.1f}s)")
    if not opts.skip_busy:
        await busy_refusal(r)

    # 11 output
    dwg, dxf, pdf, png = out / "e2e.dwg", out / "e2e.dxf", out / "e2e.pdf", out / "e2e.png"
    await r.step("view.zoom_extents", "view", e("zoom_extents"))
    await r.step("view.get_screenshot", "view", e("get_screenshot", data={"screenshot_path": str(png)}),
                 check=lambda p: None if png.exists() and png.stat().st_size > 10_000 else "png missing/small")
    final = await r.step("drawing.info before save", "drawing", e("info"))
    await r.step("drawing.purge", "drawing", e("purge"))
    await r.step("save DWG", "drawing", e("save", data={"path": str(dwg)}), check=lambda p: None if dwg.exists() else "no file")
    await r.step("save DXF", "drawing", e("save_as_dxf", data={"path": str(dxf)}), check=lambda p: None if dxf.exists() else "no file")
    await r.step("plot PDF", "drawing", e("plot_pdf", data={"path": str(pdf)}),
                 check=lambda p: None if pdf.exists() and pdf.read_bytes()[:5] == b"%PDF-" and pdf.stat().st_size > 5000 else "not a PDF")
    c["final"] = final
    verify_dxf(r, dxf, final)

    # 12 documents
    await r.step("create 2nd tab", "drawing", e("create"), check=has("new_document"), save={"doc2": "drawing"})
    c["created_docs"].add(c.get("doc2"))
    await r.step("open saved DWG", "drawing", e("open", data={"path": str(dwg)}), check=has("e2e.dwg"))
    await r.step("opened DWG has same content", "drawing", e("info"),
                 check=lambda p: None if final and p.get("entity_count") == final.get("entity_count") else f"{p} vs {final}")
    await r.step("open again = already_open", "drawing", e("open", data={"path": str(dwg)}), check=lambda p: None if p.get("already_open") else f"{p}")
    await r.step("create 3rd tab", "drawing", e("create"), check=has("new_document"), save={"doc3": "drawing"})
    c["created_docs"].add(c.get("doc3"))
    await r.step("line before clear", "entity", e("create_line", x1=0, y1=0, x2=10, y2=10))
    await r.step("drawing.clear", "drawing", e("clear"))
    await r.step("cleared -> 0 entities", "entity", e("count"), check=lambda p: None if p.get("count") == 0 else f"{p}")


async def busy_refusal(r: Run) -> None:
    """Leave enjiCAD inside a LINE command, call the server, then finish the command."""
    import threading

    def start_line():
        app = com_app()
        app.ActiveDocument.SendCommand("_.LINE\n9000,9000\n")  # blocks until LINE ends

    threading.Thread(target=start_line, daemon=True).start()
    await asyncio.sleep(2.0)
    t0 = time.monotonic()
    data = await r.call("entity", e("create_line", x1=0, y1=0, x2=1, y2=1))
    dt = time.monotonic() - t0
    err = str(data.get("error"))
    r.record("busy CAD: refused, not hung", not data.get("ok") and "AUTOCAD_COMMAND_ACTIVE" in err and dt < 5, dt, err[:120])
    r.record("busy CAD: no fence left", bool((data.get("payload") or {}).get("fence_cleared")), 0.0, f"{data.get('payload')}"[:120])
    enter = ("import win32com.client as w\n"
             "w.GetActiveObject('Gcad.Application').ActiveDocument.SendCommand(chr(13))\n")
    subprocess.run([str(PYTHON), "-c", enter], timeout=30)
    await asyncio.sleep(1.0)
    data = await r.call("entity", e("count"))
    r.record("busy CAD: works again after Enter", bool(data.get("ok")), 0.0, f"{data.get('payload') or data.get('error')}"[:120])


def verify_dxf(r: Run, dxf: Path, final: dict | None) -> None:
    """Re-read the exported DXF with ezdxf (independent of the CAD) and cross-check."""
    try:
        import ezdxf

        doc = ezdxf.readfile(dxf)
        msp = doc.modelspace()
        counts: dict[str, int] = {}
        for ent in msp:
            counts[ent.dxftype()] = counts.get(ent.dxftype(), 0) + 1
        r.record("DXF: readable by ezdxf", True, 0.0, json.dumps(counts))
        total = sum(counts.values())
        r.record("DXF: entity count = CAD count", final is not None and total == final.get("entity_count"), 0.0,
                 f"dxf={total} cad={final and final.get('entity_count')}")
        layers = {layer.dxf.name for layer in doc.layers}
        r.record("DXF: layers incl. Vietnamese", {"E2E-A", "E2E-B", "Tường-Gạch"} <= layers, 0.0, f"{sorted(layers)}")
        texts = {t.dxf.text for t in msp.query("TEXT")}
        r.record("DXF: Vietnamese TEXT intact", "Phòng khách 25m² – Tầng 1" in texts and "ĐƯỜNG ỐNG CẤP NƯỚC" in texts, 0.0, f"{sorted(texts)[:4]}")
        attribs = {a.dxf.tag: a.dxf.text for ins in msp.query("INSERT") for a in ins.attribs}
        r.record("DXF: attribute value", attribs.get("TAG") == "Van-Cấp-01", 0.0, f"{attribs}")
        blocks = {b.name for b in doc.blocks}
        r.record("DXF: block definitions", {"E2E_VALVE", "E2E_PLAIN"} <= blocks, 0.0, f"{sorted(x for x in blocks if not x.startswith('*'))}")
        plain = [ent for ent in doc.blocks["E2E_PLAIN"] if ent.dxftype() == "CIRCLE"]
        r.record("DXF: redefinition applied (r=45)", len(plain) == 1 and near(plain[0].dxf.radius, 45), 0.0,
                 f"{[round(x.dxf.radius, 3) for x in plain]}")
        dims = [d for d in msp.query("DIMENSION")]
        r.record("DXF: 4 dimensions", len(dims) == 4, 0.0, f"{len(dims)}")
    except Exception as exc:
        r.record("DXF: verification", False, 0.0, f"EXC {type(exc).__name__}: {exc}"[:160])


async def restart_phase(rows, ctx) -> None:
    """A second, fresh server process attaches to the same CAD without any setup."""
    async with stdio_client(server_params(ENJICAD_MCP_BACKEND="file_ipc")) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            r = Run(session, rows, ctx, prefix="[restart] ")
            await r.step("new server process: health", "system", e("health"))
            await r.step("new server: reads same tab", "drawing", e("get_variables", data={"names": ["DWGNAME"]}),
                         check=lambda p: None if p.get("DWGNAME") else f"{p}")
            await r.step("new server: creates", "entity", e("create_line", x1=0, y1=0, x2=5, y2=5), check=has("handle"))


async def headless_phase(rows, out: Path) -> None:
    """Same server, ezdxf backend: no CAD involved."""
    ctx: dict = {}
    dxf = out / "headless.dxf"
    async with stdio_client(server_params(ENJICAD_MCP_BACKEND="ezdxf")) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            r = Run(session, rows, ctx, prefix="[headless] ")
            await r.step("status: ezdxf backend", "system", e("status"), check=lambda p: None if p.get("backend") == "ezdxf" else f"{p}")
            await r.step("create (new doc)", "drawing", e("create"))
            await r.step("layer.create", "layer", e("create", data={"name": "Tường", "color": "red"}))
            await r.step("create_rectangle", "entity", e("create_rectangle", x1=0, y1=0, x2=6000, y2=4000, layer="Tường"), save={"rect": "handle"})
            await r.step("rectangle area", "entity", e("get", entity_id=str(ctx.get("rect", ""))),
                         check=lambda p: None if near(p.get("area", 0), 24_000_000) else f"{p}")
            await r.step("create_text Vietnamese", "annotation", e("create_text", data={"x": 100, "y": 100, "text": "Phòng ngủ", "height": 200}))
            await r.step("dim_linear", "annotation", e("create_dimension_linear", data={"x1": 0, "y1": 0, "x2": 6000, "y2": 0, "dim_x": 3000, "dim_y": -500}))
            await r.step("block.define + attributes", "block", e("define", data={"name": "DOOR", "entities": [
                {"type": "line", "x1": 0, "y1": 0, "x2": 900, "y2": 0},
                {"type": "arc", "cx": 0, "cy": 0, "radius": 900, "start_angle": 0, "end_angle": 90},
                {"type": "attdef", "tag": "MARK", "x": 0, "y": -200, "height": 100}]}))
            await r.step("insert_with_attributes", "block", e("insert_with_attributes", data={"name": "DOOR", "x": 1000, "y": 0, "attributes": {"MARK": "D1"}}))
            await r.step("save DXF", "drawing", e("save_as_dxf", data={"path": str(dxf)}), check=lambda p: None if dxf.exists() else "no file")
            await r.step("execute_lisp refused (no CAD)", "system", e("execute_lisp", data={"code": "(+ 1 2)"}), expect_error="")
    try:
        import ezdxf

        doc = ezdxf.readfile(dxf)
        msp = doc.modelspace()
        types = sorted(x.dxftype() for x in msp)
        ok = {"LWPOLYLINE", "TEXT", "DIMENSION", "INSERT"} <= set(types) and any(
            a.dxf.text == "D1" for i in msp.query("INSERT") for a in i.attribs)
        Run(None, rows, ctx, prefix="[headless] ").record("DXF re-read", ok, 0.0, f"{types}")
    except Exception as exc:
        Run(None, rows, ctx, prefix="[headless] ").record("DXF re-read", False, 0.0, f"EXC {exc}"[:150])


# --------------------------------------------------------------------------- main

async def main(out: Path, opts) -> int:
    out.mkdir(parents=True, exist_ok=True)
    rows: list[tuple[str, bool, float, str]] = []
    ctx: dict = {}
    user_before = user_document_snapshot()
    print("user's active drawing:", user_before)
    try:
        async with stdio_client(server_params(ENJICAD_MCP_BACKEND="file_ipc")) as (read, write):
            async with ClientSession(read, write) as session:
                init = await session.initialize()
                tools = sorted(t.name for t in (await session.list_tools()).tools)
                print("server:", init.serverInfo.name, init.serverInfo.version, "| tools:", ", ".join(tools))
                r = Run(session, rows, ctx)
                r.record("handshake: name + 8 tools", init.serverInfo.name == "enjicad-mcp" and len(tools) == 8, 0.0, f"{tools}")
                await live_phases(r, out, opts)
        await restart_phase(rows, ctx)
    except SystemExit as stop:
        print(stop)
    finally:
        closed = close_test_documents(out, {d for d in ctx.get("created_docs", set()) if d})
        print("closed test tabs:", ", ".join(closed) or "-")

    # the user's drawing must be exactly as it was
    try:
        app = com_app()
        doc = next(d for d in app.Documents if str(d.Name) == user_before["name"]
                   and str(d.FullName or "") == user_before["full"])
        after = {"name": str(doc.Name), "full": str(doc.FullName or ""), "count": int(doc.ModelSpace.Count), "saved": bool(doc.Saved)}
        Run(None, rows, ctx).record("user's drawing untouched", after["count"] == user_before["count"], 0.0, f"{user_before} -> {after}")
    except StopIteration:
        Run(None, rows, ctx).record("user's drawing untouched", False, 0.0, "user's drawing is no longer open")

    if not opts.skip_headless:
        await headless_phase(rows, out)

    passed = sum(1 for x in rows if x[1])
    failed = [x for x in rows if not x[1]]
    print(f"\n{passed} passed, {len(failed)} failed")
    for name, _, _, note in failed:
        print(f"  FAILED {name}: {note}")
    report = out / "e2e-report.json"
    report.write_text(json.dumps([dict(step=n, ok=o, seconds=round(s, 3), note=t) for n, o, s, t in rows],
                                 indent=2, ensure_ascii=False), encoding="utf-8")
    print("report:", report)
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=ROOT / "e2e-output" / time.strftime("%Y%m%d-%H%M%S"))
    ap.add_argument("--skip-busy", action="store_true", help="skip the CAD-busy refusal test")
    ap.add_argument("--skip-headless", action="store_true", help="skip the ezdxf backend phase")
    args = ap.parse_args()
    sys.exit(asyncio.run(main(args.out, args)))
