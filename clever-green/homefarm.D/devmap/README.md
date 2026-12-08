# devmap — developer workflow map of homefarm.C + homefarm.D (W0, static)

A page for the developer, not for app users. It shows how one shelf photo travels today
(input → code → models → stores → outputs) across C and D, and where the two are **not** connected.

## Rebuild

```
python homefarm.D/devmap/build_map.py        # writes workflow.json, gaps.csv, and the data block inside view.html
python homefarm.D/devmap/test_build_map.py   # schema, evidence lines, no key-like strings, rebuild is identical
```

Standard library only (the test uses `jsonschema` if it is installed). Nothing is run: no model, no server,
no Roboflow, no Kaggle. Weights are hashed read-only (sha256). `farm_env.*`, `api.txt` and `.env*` are never read.

## Open

Double-click `view.html` (works offline, no CDN; the map data is copied inside it on every rebuild).
Drag to pan, wheel to zoom, click a card for path:line, inputs/outputs, model block, switches and evidence.

## What the files mean

| file | |
|---|---|
| `build_map.py` | the map. Nodes and edges are written as **anchors** (file + regex); line numbers are found at build time. Inventory (routes, env switches, weights, Supabase tables, contract fields) is scanned. |
| `workflow.schema.json` | schema of `workflow.json` |
| `workflow.json` | generated: `nodes`, `edges`, `inventory` |
| `gaps.csv` | generated: unreached nodes, unverified edges, docs-only models, unregistered weights, fields one side writes and the other never reads, tables with no writer |
| `view.html` | viewer |

Rules used by the builder:

- `verified = true` only when every evidence anchor is found in code. An edge whose only evidence is a doc or a
  comment promise is `verified = false`.
- `lane = app`: reachable along `data` edges from `d.input.photo` (the D scan screen). Gated edges are followed
  (the switch is shown on the line; greyed when the default in code does not take that path).
  `side_track`: model1 / model2 scripts. Everything else: `unreached`.
- Switch default = the value written in code. Values in env files are not read.
- Edge kinds: `data` (runtime call / flow), `copy` (weights file copied, sha256 compared), `port` (code re-written in the other repo).

To add a node or edge: add a line to `NODES` / `EDGES` in `build_map.py` with an anchor regex, rebuild, run the test.
