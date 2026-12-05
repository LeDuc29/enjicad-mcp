"""End-to-end test: start the enjicad-mcp server over stdio (as an MCP client such as
Claude does) and drive a running enjiCAD through every main tool.
Not collected by pytest: it needs a live CAD.

    .venv\\Scripts\\python.exe tests\\e2e\\run_e2e.py [--out DIR]

Prerequisite: enjiCAD is running with a drawing open, no dialog open, no command running.
The first step opens a NEW drawing tab (drawing.create), so the user's drawings are not
modified; results (dwg/dxf/pdf/png + e2e-report.json) go to --out.
Exit code 0 only when no step fails.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parents[2]
PYTHON = Path(sys.executable)


def parse(result) -> dict:
    texts = [c.text for c in result.content if getattr(c, "type", "") == "text"]
    try:
        data = json.loads(texts[0]) if texts else {}
    except json.JSONDecodeError:
        data = {"ok": False, "error": f"non-JSON: {texts[0][:200]}"}
    if not isinstance(data, dict):
        data = {"ok": True, "payload": data}
    return data


def close_test_documents(out: Path, unsaved_names: set[str]) -> list[str]:
    """Close (without saving) the tabs this run opened: files under OUT and the
    unsaved DrawingN tabs it created. The user's own drawings are left alone."""
    try:
        import pythoncom
        import win32com.client

        from enjicad_mcp.native_input import com_progids

        pythoncom.CoInitialize()
        app = None
        for progid in com_progids():
            try:
                app = win32com.client.GetActiveObject(progid)
                break
            except Exception:
                continue
        if app is None:
            return []
        root = os.path.normcase(str(out.resolve()))
        closed = []
        for doc in list(app.Documents):
            full = os.path.normcase(str(doc.FullName or ""))
            if (full and full.startswith(root)) or (not full and str(doc.Name) in unsaved_names):
                name = str(doc.Name)
                doc.Close(False)
                closed.append(name)
        return closed
    except Exception as exc:  # cleanup must never hide the test result
        print("cleanup failed:", exc)
        return []


def has(text):
    return lambda p, d: None if text in json.dumps(p) else f"{text!r} not in {json.dumps(p)[:120]}"


async def main(out: Path) -> int:
    out.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "ENJICAD_MCP_BACKEND": "file_ipc"}
    params = StdioServerParameters(command=str(PYTHON), args=["-m", "enjicad_mcp"], env=env, cwd=str(ROOT))
    rows: list[tuple[str, bool | None, float, str]] = []
    ctx: dict[str, str] = {}

    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            init = await session.initialize()
            print("server:", init.serverInfo.name, init.serverInfo.version)
            tools = sorted(t.name for t in (await session.list_tools()).tools)
            print("tools:", ", ".join(tools))

            async def step(name, tool, args, check=None, save=None, known=None, stop_on_fail=False):
                """known: substring of an error that is a documented limitation -> SKIP."""
                t0 = time.monotonic()
                try:
                    data = parse(await session.call_tool(tool, args))
                    ok = bool(data.get("ok", "error" not in data))
                    payload = data.get("payload")
                    if not ok and known and known in str(data.get("error")):
                        rows.append((name, None, time.monotonic() - t0, f"known limitation: {data.get('error')}"[:160]))
                        print(f"SKIP {name:<30} {rows[-1][3]}")
                        return payload
                    if ok and check:
                        msg = check(payload, data)
                        if msg:
                            ok, data["error"] = False, msg
                    if ok and save:
                        for key, field in save.items():
                            ctx[key] = str(payload[field])
                    note = str(data.get("error"))[:160] if not ok else json.dumps(payload, default=str)[:110]
                except Exception as exc:
                    ok, payload, note = False, None, f"EXC {type(exc).__name__}: {exc}"[:160]
                rows.append((name, ok, time.monotonic() - t0, note))
                print(f"{'PASS' if ok else 'FAIL'} {name:<30} {note}")
                if stop_on_fail and not ok:
                    raise SystemExit(f"aborting: {name} failed")
                return payload

            def e(op, **kw):
                return {"operation": op, **kw}

            # --- setup: a NEW drawing tab, never the user's drawing ---
            await step("system.health", "system", e("health"), stop_on_fail=True)
            await step("system.status", "system", e("status"),
                       check=lambda p, d: None if p.get("input_transport") == "com_sendcommand" else f"transport={p.get('input_transport')}")
            await step("drawing.create (new tab)", "drawing", e("create"), check=has("new_document"), save={"doc": "drawing"}, stop_on_fail=True)
            await step("drawing.info (empty)", "drawing", e("info"),
                       check=lambda p, d: None if p.get("entity_count") == 0 else f"not empty: {p}", stop_on_fail=True)
            await step("drawing.get_variables", "drawing", e("get_variables", data={"names": ["ACADVER", "DWGNAME", "INSUNITS"]}),
                       check=lambda p, d: None if p.get("DWGNAME") == ctx["doc"] else f"wrong doc {p.get('DWGNAME')}")

            # --- layers ---
            await step("layer.create E2E-A", "layer", e("create", data={"name": "E2E-A", "color": "red"}))
            await step("layer.create E2E-B", "layer", e("create", data={"name": "E2E-B", "color": 3, "linetype": "CONTINUOUS"}))
            await step("layer.set_current E2E-A", "layer", e("set_current", data={"name": "E2E-A"}))
            await step("layer.set_properties", "layer", e("set_properties", data={"name": "E2E-B", "color": "blue", "lineweight": 0.35}))
            await step("layer.list", "layer", e("list"), check=has("E2E-B"))

            # --- entity create ---
            await step("entity.create_line", "entity", e("create_line", x1=0, y1=0, x2=1000, y2=0, layer="E2E-A"), save={"line": "handle"})
            await step("entity.create_line 2", "entity", e("create_line", x1=0, y1=0, x2=0, y2=800, layer="E2E-A"), save={"line2": "handle"})
            await step("entity.create_circle E2E-B", "entity", e("create_circle", data={"cx": 500, "cy": 400, "radius": 150}, layer="E2E-B"), save={"circle": "handle"})
            await step("CLAYER kept after layer=…", "drawing", e("get_variables", data={"names": ["CLAYER"]}),
                       check=lambda p, d: None if p.get("CLAYER") == "E2E-A" else f"CLAYER={p.get('CLAYER')}")
            await step("entity.create_rectangle", "entity", e("create_rectangle", x1=1200, y1=0, x2=1800, y2=400), save={"rect": "handle"})
            await step("rectangle on current layer", "entity", e("get", entity_id=ctx.get("rect", "")),
                       check=lambda p, d: None if p.get("layer") == "E2E-A" else f"layer={p.get('layer')}")
            await step("entity.create_polyline", "entity", e("create_polyline", points=[[0, 1000], [400, 1200], [800, 1000]]), save={"pline": "handle"})
            await step("entity.create_arc", "entity", e("create_arc", data={"cx": 2200, "cy": 200, "radius": 200, "start_angle": 0, "end_angle": 180}))
            await step("entity.create_ellipse", "entity", e("create_ellipse", data={"cx": 2800, "cy": 200, "major_x": 300, "major_y": 0, "ratio": 0.5}))
            await step("entity.create_mtext", "entity", e("create_mtext", data={"x": 0, "y": -300, "width": 800, "text": "E2E enjiCAD MTEXT", "height": 50}))
            await step("entity.create_hatch", "entity", e("create_hatch", entity_id=ctx.get("rect", ""), data={"pattern": "ANSI31", "scale": 10}))

            # --- entity read ---
            await step("entity.count", "entity", e("count"), check=lambda p, d: None if p.get("count") == 9 else f"count={p}")
            await step("entity.list layer E2E-B", "entity", e("list", layer="E2E-B"), check=has(ctx.get("circle", "?")))
            await step("entity.get rectangle area", "entity", e("get", entity_id=ctx.get("rect", "")),
                       check=lambda p, d: None if abs(float(p.get("area") or 0) - 240000) < 1 else f"area={p.get('area')}")

            # --- entity modify ---
            await step("entity.copy", "entity", e("copy", entity_id=ctx.get("circle", ""), data={"dx": 0, "dy": -600}), save={"circle2": "handle"})
            await step("entity.move", "entity", e("move", entity_id=ctx.get("circle", ""), data={"dx": 50, "dy": 0}))
            await step("entity.rotate", "entity", e("rotate", entity_id=ctx.get("pline", ""), data={"cx": 0, "cy": 1000, "angle": 15}))
            await step("entity.scale", "entity", e("scale", entity_id=ctx.get("circle", ""), data={"cx": 550, "cy": 400, "factor": 1.2}))
            await step("entity.mirror", "entity", e("mirror", entity_id=ctx.get("pline", ""), x1=1000, y1=0, x2=1000, y2=100))
            await step("entity.offset", "entity", e("offset", entity_id=ctx.get("rect", ""), data={"distance": 50}))
            await step("entity.array", "entity", e("array", entity_id=ctx.get("circle2", ""), data={"rows": 2, "cols": 3, "row_dist": -400, "col_dist": 400}))
            await step("entity.fillet", "entity", e("fillet", data={"id1": ctx.get("line", ""), "id2": ctx.get("line2", ""), "radius": 0}))
            await step("entity.create_line 3", "entity", e("create_line", x1=4000, y1=0, x2=4600, y2=0), save={"l3": "handle"})
            await step("entity.create_line 4", "entity", e("create_line", x1=4000, y1=0, x2=4000, y2=600), save={"l4": "handle"})
            await step("entity.chamfer", "entity", e("chamfer", data={"id1": ctx.get("l3", ""), "id2": ctx.get("l4", ""), "dist1": 100, "dist2": 100}))

            # --- annotation ---
            await step("annotation.create_text", "annotation", e("create_text", data={"x": 0, "y": -500, "text": "E2E TEXT", "height": 60}))
            await step("annotation.dim_linear", "annotation", e("create_dimension_linear", data={"x1": 1200, "y1": 0, "x2": 1800, "y2": 0, "dim_x": 1500, "dim_y": -150}))
            await step("annotation.dim_aligned", "annotation", e("create_dimension_aligned", data={"x1": 1800, "y1": 0, "x2": 1800, "y2": 400, "offset": 150}))
            await step("annotation.dim_angular", "annotation", e("create_dimension_angular", data={"cx": 0, "cy": 0, "x1": 500, "y1": 0, "x2": 0, "y2": 500}))
            await step("annotation.dim_radius", "annotation", e("create_dimension_radius", data={"cx": 2200, "cy": 200, "radius": 200, "angle": 45}))
            await step("annotation.create_leader", "annotation", e("create_leader", data={"points": [[500, 400], [800, 700], [1000, 700]], "text": "E2E LEADER"}))

            # --- blocks & attributes ---
            await step("block.define (with ATTDEF)", "block", e("define", data={"name": "E2E_VALVE", "entities": [
                {"type": "circle", "cx": 0, "cy": 0, "radius": 50},
                {"type": "line", "x1": -50, "y1": 0, "x2": 50, "y2": 0},
                {"type": "polyline", "points": [[-50, -50], [50, 50]]},
                {"type": "attdef", "tag": "TAG", "x": 0, "y": 70, "prompt": "Tag", "default": "V-0", "height": 20}]}),
                check=has("E2E_VALVE"))
            await step("block.define (redefine)", "block", e("define", data={"name": "E2E_PLAIN", "entities": [
                {"type": "circle", "cx": 0, "cy": 0, "radius": 30}]}))
            await step("block.list", "block", e("list"), check=has("E2E_VALVE"))
            await step("block.insert", "block", e("insert", data={"name": "E2E_PLAIN", "x": 3500, "y": 200, "scale": 2, "rotation": 30}))
            await step("block.insert_with_attributes", "block", e("insert_with_attributes", data={
                "name": "E2E_VALVE", "x": 3500, "y": 800, "attributes": {"TAG": "V-101"}}), save={"valve": "handle"})
            await step("block.get_attributes", "block", e("get_attributes", data={"entity_id": ctx.get("valve", "")}), check=has("V-101"))
            await step("block.update_attribute", "block", e("update_attribute", data={"entity_id": ctx.get("valve", ""), "tag": "TAG", "value": "V-202"}))
            await step("attribute updated", "block", e("get_attributes", data={"entity_id": ctx.get("valve", "")}), check=has("V-202"))

            # --- layer state ops on a non-current layer ---
            for op in ("lock", "unlock", "freeze", "thaw"):
                await step(f"layer.{op}", "layer", e(op, data={"name": "E2E-B"}))

            # --- lisp / undo ---
            await step("system.execute_lisp", "system", e("execute_lisp", data={"code": "(+ 40 2)"}), check=has("42"))
            await step("entity.erase", "entity", e("erase", entity_id=ctx.get("line2", "")))
            await step("drawing.undo", "drawing", e("undo"))
            await step("drawing.redo", "drawing", e("redo"))

            # --- view / output ---
            await step("view.zoom_extents", "view", e("zoom_extents"))
            await step("view.zoom_window", "view", e("zoom_window", x1=-200, y1=-800, x2=4800, y2=1500))
            await step("view.get_screenshot", "view", e("get_screenshot", data={"screenshot_path": str(out / f"e2e-{int(time.time())}.png")}))
            await step("drawing.purge", "drawing", e("purge"))
            dwg, dxf, pdf = out / "e2e.dwg", out / "e2e.dxf", out / "e2e.pdf"
            await step("drawing.save", "drawing", e("save", data={"path": str(dwg)}),
                       check=lambda p, d: None if dwg.exists() else "e2e.dwg not on disk")
            await step("drawing.save_as_dxf", "drawing", e("save_as_dxf", data={"path": str(dxf)}),
                       check=lambda p, d: None if dxf.exists() else "e2e.dxf not on disk")
            await step("drawing.plot_pdf", "drawing", e("plot_pdf", data={"path": str(pdf)}),
                       check=lambda p, d: None if pdf.exists() and pdf.stat().st_size > 1000 else "e2e.pdf missing/empty")
            final = await step("drawing.info (final)", "drawing", e("info"))

            # --- open / clear, in their own new tab ---
            await step("drawing.create (2nd tab)", "drawing", e("create"), check=has("new_document"), save={"doc2": "drawing"})
            await step("drawing.open e2e.dwg", "drawing", e("open", data={"path": str(dwg)}))
            await step("opened drawing content", "drawing", e("info"),
                       check=lambda p, d: None if final and p.get("entity_count") == final.get("entity_count") else f"{p} vs {final}")
            await step("drawing.create (3rd tab)", "drawing", e("create"), check=has("new_document"), save={"doc3": "drawing"})
            await step("line before clear", "entity", e("create_line", x1=0, y1=0, x2=10, y2=10))
            await step("drawing.clear", "drawing", e("clear"))
            await step("cleared", "entity", e("count"), check=lambda p, d: None if p.get("count") == 0 else f"count={p}")

    closed = close_test_documents(out, {ctx.get("doc2"), ctx.get("doc3")} - {None})
    print("closed test tabs:", ", ".join(closed) or "-")

    passed = sum(1 for r in rows if r[1] is True)
    skipped = sum(1 for r in rows if r[1] is None)
    failed = len(rows) - passed - skipped
    print(f"\n{passed} passed, {failed} failed, {skipped} skipped (known limitations)")
    report = out / "e2e-report.json"
    report.write_text(json.dumps([dict(step=n, ok=o, seconds=round(s, 2), note=t) for n, o, s, t in rows],
                                 indent=2, ensure_ascii=False), encoding="utf-8")
    print("report:", report)
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=ROOT / "e2e-output" / time.strftime("%Y%m%d-%H%M%S"))
    sys.exit(asyncio.run(main(ap.parse_args().out)))
