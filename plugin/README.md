# enjicad-mcp — Claude Code plugin

One install gives Claude Code:

- the **enjicad-mcp** MCP server (run with `uvx` from this repository), and
- the **enjicad-drafting** skill: how to use the tools well (which drawing to work in, layers
  and units, exact parameters, reading geometry back, safe undo, recovery from a busy CAD).

## Install

```text
/plugin marketplace add baclv609/enjicad-mcp
/plugin install enjicad-mcp@enjicad-mcp
```

Requirements: Windows, [uv](https://docs.astral.sh/uv/), and enjiCAD 2027 open with a drawing.
Without a running CAD the server works headless on DXF files.

To run the server from a local checkout instead of GitHub, set `ENJICAD_MCP_SOURCE` to the
checkout path (any `uvx --from` source works) before starting Claude Code.

## Layout

```
plugin/
├── .claude-plugin/plugin.json   manifest
├── .mcp.json                    server "enjicad" (tools: mcp__plugin_enjicad-mcp_enjicad__*)
├── skills/enjicad-drafting/     SKILL.md, references/, examples/
└── evals/                       eval cases for `claude plugin eval`
```

## Evals

Each case in `evals/` has a `prompt.md` and `graders/`. The cases need the real server, so run
them with mocks off and the server's tools allowed. Runs are billed to your account; cap them:

```powershell
claude plugin eval ./plugin --mocks off --allow-tools "mcp__plugin_enjicad-mcp_enjicad__*" --runs 1 --max-cost-usd 3 --no-publish
```

The eval sandbox has no enjiCAD window, so the cases exercise the headless backend
(`headless-fillet-honesty` depends on that).
