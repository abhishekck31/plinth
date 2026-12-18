# Plinth

[![CI](https://github.com/abhishekck31/plinth/actions/workflows/ci.yml/badge.svg)](https://github.com/abhishekck31/plinth/actions/workflows/ci.yml)
[![Licence: Apache-2.0](https://img.shields.io/badge/licence-Apache--2.0-blue.svg)](LICENSE)
![Python 3.13](https://img.shields.io/badge/python-3.13-3776ab.svg)
![TypeScript](https://img.shields.io/badge/typescript-5-3178c6.svg)

Turn a 2D floor plan into a 3D model your client can explore in the browser.

**Live demo:** [two-storey duplex](https://abhishekck31.github.io/plinth/) ·
[single-storey bungalow](https://abhishekck31.github.io/plinth/?model=bungalow/model.glb). Both are
made-up sample plans, built and priced by the real pipeline on every push. The demo is the
viewer a client gets on a share link: orbit, top view, walk mode, floors, room labels, photo mode
and the estimate. The plan editor, CAD import, projects and share links need the API server, so
run the full app with `docker compose up` (below).

Plinth is built for the firms that sell a house before it exists: builders and developers showing
buyers a flat, realtors listing a plot with a design, and interior studios walking a client through
the plan. You import or trace the plan once, Plinth builds a light 3D model of it with baked
lighting, and you send the client a link. They can orbit the house, look at it from the top like a
drawing, switch floors, tap a room to jump to it, walk through it on a laptop or a phone, and save
path-traced photos of any view.

Everything is plain code. There is no AI model and no GPU server: the same plan always gives the
same model, the lighting is baked once on an ordinary CPU, and the client's own browser draws it.

- **Import**: read a clean DXF or vector PDF export straight into a plan (walls, doors with their
  swing, windows and named rooms), or trace a scanned plan in the editor.
- **Plan editor**: draw walls, rooms, doors, windows and stairs over a scanned plan, with snapping,
  scale calibration, undo, and a live list of problems to fix.
- **Builder**: headless Blender turns the plan into a single `.glb`, with furniture by room type
  and sunlight, sky and ceiling downlights baked into lightmaps with Cycles on the CPU (draft,
  standard or high quality). Floors, walls, wood, stone and fabric use photographed CC0 textures,
  living rooms, bedrooms and studies get scanned CC0 furniture, and every room gets skirting,
  curtains, switch plates and downlights. A furnished two-storey house is about 150k triangles and
  9 MB with 256 px textures, or 39k triangles and 2.7 MB with the photographed kit turned off.
- **Viewer**: orbit, top view and walk modes, floor switching, room labels, screenshots, a real sky
  behind the windows, ambient occlusion, bloom and anti-aliasing in the live view, and a
  **photo mode** that path-traces the current view in the browser and denoises it (on browsers
  with WebGPU) for a still that looks like a render.
- **Estimates**: quantities measured from the plan (flooring by finish, paint net of openings,
  bathroom tiles, skirting, masonry, doors, windows), priced with your studio's own rate card, as a
  table or a CSV, and optionally shown to the client on the share link.
- **Share links** per project, with your studio's name, colour and contact, that you can turn off or
  replace, plus an `<iframe>` snippet to put the model on your own listing or website.
- **Claude skill** to go from a room list or a plan file to a share link in one step.
- **Open core**: Apache-2.0, self-hostable with one `docker compose up`.

| | |
| --- | --- |
| ![Baked interior of the sample duplex](docs/images/baked-interior.png) | ![Share page with the estimate open](docs/images/share-page-with-estimate.png) |
| Baked sunlight and bounce light, drawn by the browser | What the client sees on a share link, with the estimate |
| ![Estimate tab](docs/images/estimate-tab.png) | ![A plan imported from DXF](docs/images/imported-from-dxf.png) |
| Bill of quantities priced with the studio's rate card | A two-room DXF export, imported and built with no hand tracing |

## How it works

```
 DXF / vector PDF ─┐
 scanned plan ─────┼─► plan JSON ─► validate ─► Blender (headless) ─► model.glb + manifest.json ─► browser viewer
 editor / Claude ──┘   (planspec)                 walls, furniture,        lightmaps baked             orbit · walk ·
                                                  Cycles CPU bake          with Cycles                 photo mode
                         └──► quantities ─► rate card ─► estimate (table, CSV, share link)
```

The plan is the single source of truth. Every output, the model, the drawing and the estimate, is
computed from it by deterministic code, so a changed plan rebuilds to the same result every time.

## Quick start

```bash
cp .env.example .env          # set PLINTH_SECRET_KEY and the passwords
docker compose up -d --build
open http://localhost:8080    # create a studio, then "New project" > "Sample duplex"
```

Behind a TLS-inspecting proxy, see [docs/self-hosting.md](docs/self-hosting.md#building-behind-a-proxy).

## Build a model without the server

```bash
python3.13 -m venv .venv && . .venv/bin/activate     # bpy needs Python 3.13
pip install -e packages/planspec -e "packages/builder[blender]" -e packages/importer
python3 scripts/fetch_assets.py    # the photographed CC0 kit, ~55 MB, checked by SHA-256; skip it and
                                   # the builder falls back to textures and furniture made in code
plinth-plan validate examples/plans/demo-duplex.json
plinth-build examples/plans/demo-duplex.json --out out/ --quality draft   # ~45 s; standard ~2 min
# out/model.glb opens in any glTF viewer; out/manifest.json lists floors, rooms and the walk start point
plinth-import my-plan.dxf --out my-plan.json        # or a vector PDF: --scale 100 if it isn't 1:100
plinth-plan estimate examples/plans/demo-duplex.json --csv > quote.csv
```

## Repository

| Path | What it is |
| --- | --- |
| [`packages/planspec`](packages/planspec) | The plan format: models, validation, geometry, SVG drawing, quantities and estimates. Pure Python. |
| [`packages/builder`](packages/builder) | Plan → `model.glb` + `manifest.json` with headless Blender, lightmaps baked with Cycles. |
| [`packages/importer`](packages/importer) | DXF and vector PDF → plan. Pure Python (ezdxf, pdfminer.six, shapely). |
| [`apps/api`](apps/api) | FastAPI service: studios, projects, plan versions, build queue, storage, share links, estimates, CAD import, billing hook. |
| [`apps/web`](apps/web) | React + three.js app: dashboard, plan editor, 3D viewer with photo mode, estimates, share page, settings. |
| [`skill/plinth`](skill/plinth) | Claude skill: draft, check, build and share a plan. |
| [`examples/plans`](examples/plans) | Two synthetic sample plans, one in metres and one in feet. |
| [`schema`](schema) | JSON Schema of the plan format. |
| [`deploy`](deploy) | Dockerfiles, nginx config and the production compose file. |
| [`docs`](docs) | [Architecture](docs/architecture.md), [plan format](docs/plan-format.md), [self-hosting](docs/self-hosting.md), [roadmap](docs/roadmap.md). |

## Develop

```bash
make setup        # Python venv (3.13) + npm install
make dev-services # Postgres and Redis in Docker
make api          # API on :8000 (docs at /api/docs)
make worker       # build worker
make web          # web app on :5173, proxying /api to :8000
make check        # lint, type-check and every test
```

See [CONTRIBUTING.md](CONTRIBUTING.md). Security reports: [SECURITY.md](SECURITY.md).

## Licence

Apache-2.0. The builder uses Blender's Python module (`bpy`, GPL), installed separately and not
distributed with this source. Photo mode uses three-gpu-pathtracer (MIT); the importer uses ezdxf,
pdfminer.six and shapely (MIT and BSD).
