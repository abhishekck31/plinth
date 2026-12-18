# Architecture

```
          browser                                    server                               storage
 ┌───────────────────────┐   /api (same origin)  ┌──────────────┐   enqueue   ┌────────┐
 │ web app (React)       │ ────────────────────▶ │ API (FastAPI)│ ──────────▶ │ Redis  │
 │  dashboard · editor   │ ◀──────────────────── │  auth, plans │             └───┬────┘
 │  viewer · share page  │     model.glb,        │  builds,     │                 │ RQ job
 └──────────┬────────────┘     manifest.json     │  share links │                 ▼
            │                                    └──────┬───────┘          ┌─────────────┐
            │ three.js draws the model live             │ SQL              │ worker      │
            ▼                                           ▼                  │  runs       │
   orbit · top · walk · floors                   ┌────────────┐            │  plinth-    │
                                                 │ Postgres   │◀───────────│  build      │
                                                 └────────────┘  status    │ (Blender    │
                                                 ┌────────────┐            │  as bpy)    │
                                                 │ volume or  │◀───────────┴─────────────┘
                                                 │ S3 / R2    │   model.glb + manifest.json
                                                 └────────────┘
```

## The pipeline

1. **Plan.** A plan is a JSON document ([format](plan-format.md)) owned by a project. Every save is
   an immutable, numbered version. Schema errors are refused at the door; plan problems (a window
   past the end of its wall, rooms that overlap) are stored with the version and shown in the
   editor, and errors block building until fixed.
2. **Build.** `POST /api/projects/{id}/builds` records a build and enqueues it on Redis. A worker
   writes the plan to a temp directory and runs the builder **in a separate process**
   (`PLINTH_BUILDER_CMD`, default `python -m plinth_builder`) with a hard timeout, reading
   `[ 42.0%] stage` lines from its stderr as progress. A Blender crash or leak can't take the worker
   down. The outputs go to object storage under `projects/{project}/builds/{build}/`.
3. **View.** The web app fetches `manifest.json` and `model.glb` (streamed through the API, or a
   presigned redirect with `PLINTH_ARTIFACT_REDIRECT=true`) and draws them with three.js.
4. **Share.** Each project has one unguessable share token. `/s/{token}` is a public page that loads
   the latest successful build. Turning the link off or rotating it retires the old URL at once; the
   public endpoint returns only what the viewer needs (no plan, no notes, no other projects).

## Builder (`packages/builder`)

- `architecture.py` turns walls into solid runs between openings, with joined corners, lintels, sills,
  door leaves at their open angle, window frames and glass, floors and ceilings per room, slabs,
  columns and stair flights. Geometry is built as plain vertex/index arrays (`mesh.py`) and handed to
  Blender once per material batch, which keeps builds near a second.
- `furniture/` holds a small parametric catalogue (beds, sofas, kitchens, bathrooms, ...) built from
  boxes and cylinders, and rule-based layouts per room type that avoid door swings and windows.
- `scene.py` assembles one object per (level, kind, material) with glTF `extras` (`plinth_kind`,
  `plinth_level`, `plinth_room`), and `build.py` exports a single `.glb` plus a manifest: levels
  with elevations, rooms with label points and areas, stairs, bounds and a walk-mode spawn point.
- Materials come from a photographed CC0 kit when it is present: Poly Haven textures (colour,
  normal, roughness) for floors, walls, wood, stone and fabric, scanned furniture models for living
  rooms, bedrooms and studies, and one sky panorama. `assets/assets.lock.json` pins every file by
  size and SHA-256, `scripts/fetch_assets.py` downloads them into `assets/cache/` (CI and the API
  image do this), and `assets.py` finds them. Textures are tinted to the palette colour, so a finish
  keeps its colour while gaining real grain; models are fitted to the slot the layout gives them
  and decimated to a fixed triangle budget. Without the kit (or with `PLINTH_NO_ASSETS=1`) the
  builder uses small tileable textures generated in code and the parametric furniture, as before.
- `details.py` adds what every real room has: skirting on indoor wall faces (cut at doors),
  curtain rods and pleated curtains at windows and sliding doors, a switch plate on the latch side
  of each door, and a grid of ceiling downlights. Edges get a small bevel so they catch the light.
- `lighting.py` bakes the light. Each floor's surfaces (and the site) are welded into one temporary
  mesh, unwrapped into a single lightmap atlas, and Cycles renders a CPU `DIFFUSE` bake (direct and
  indirect) from a fixed sun and the sky panorama (clamped so the sun disc doesn't double the
  sun lamp), with a soft spot light at every downlight. The result is denoised with OpenImageDenoise, the empty texels
  are filled push-pull so seams don't bleed, and each atlas is stored as an sRGB JPEG with a scale
  factor. `glb.py` writes the atlases into the `.glb` and tags every lit node with
  `extras.plinth_lightmap` and `plinth_lightmap_scale`; lit meshes carry a second UV set
  (`TEXCOORD_1`). Quality presets trade time for noise: draft (~45 s for the sample duplex with the
  photographed kit, ~15 s without), standard (~2 min), high (several minutes). `--lighting live` skips the bake.
- The manifest's `lighting` block records the mode, quality, sun and a suggested exposure, so every
  viewer shows a build the same way.

## Importer (`packages/importer`)

- `readers.py` turns a DXF (ezdxf, following block inserts and skipping dimension, furniture and
  hatch layers) or a vector PDF (pdfminer.six, sampling Bézier curves) into plain segments, arcs and
  text labels. A PDF's scale is worked out from wall thicknesses (most walls are 0.1 to 0.3 m) and
  snapped to a standard scale, unless one is given.
- `recognize.py` groups segments by direction, pairs parallel lines 7 to 50 cm apart into wall
  pieces, joins collinear pieces into walls across door and window gaps, reads a gap with a quarter
  arc as a door (hinge and swing from the arc) and a gap with inner glazing lines as a window, marks
  walls on the outline as exterior, and polygonises the wall centre lines into rooms. Labels inside
  a room name it, and words like "bed", "kitchen" or "toilet" set its type.
- The output is an ordinary plan with `meta.source` counts and warnings, opened in the editor to
  check and fix. Scanned drawings still go through the trace editor.

## Estimates (`packages/planspec/quantities.py`)

- `takeoff()` measures each floor of the resolved plan: floor area by finish, ceiling area, paint
  per wall face net of openings (exterior walls have one face out), bathroom wall tiles to 2.1 m,
  skirting on room perimeters, masonry volume net of openings, and door and window counts.
- `estimate()` prices those with a `RateCard` (currency, per-finish floor rates, paint, tile,
  masonry, doors, windows, contingency and tax). A studio's rate card lives on its workspace; the
  share page shows clients the lines and totals but never the rate card.

## Viewer (`apps/web/src/viewer`)

- `model.ts` indexes the scene by `extras`: levels, ceilings, what blocks walking (walls, doors,
  glass, frames, columns, furniture) and what can be stood on (floors, stairs, site).
- Orbit uses `OrbitControls` with animated focus on a room; top view is an orthographic camera with
  map controls; walk mode is a capsule with eye height 1.6 m, collision rays at three heights that
  slide along walls, gravity, a 25 cm step-up for stairs, and a refusal to walk off a drop.
- Levels above the current one are hidden, so every floor reads like a plan from above. Ceilings
  show only in walk mode.
- Room labels are DOM elements (crisp text, screen readers, click to jump there).
- With baked lighting the viewer turns off its live lights, applies each node's lightmap on UV
  channel 1 and uses AgX tone mapping at the manifest's exposure. Builds without a bake keep a live
  sun and soft shadows.
- Photo mode (`PhotoMode.tsx`) hands the same scene to `three-gpu-pathtracer` (WebGL2): a sun,
  warm area lights in each room up to the visible floor, and a sky gradient. It refines the view
  progressively, restarts when the camera moves, and saves a PNG.
- `walk.test.ts` loads a real built `.glb` in Node and checks that the walker stays inside, is
  stopped by walls and can climb every stair in the manifest.

## Editor (`apps/web/src/editor`)

A zustand store holds the plan, the selection and an undo history of snapshots. The canvas is SVG
in plan units, so zoom is a `viewBox` change and hit-testing is exact. Drawing walls snaps to
endpoints, then to other walls, then to the axes, then to the grid (Shift draws freely). Rooms are
re-detected from the wall graph after every wall edit, keeping the names you gave them. A scanned
plan can sit underneath at a calibrated scale.

## API (`apps/api`)

- **Data**: users, workspaces (studios), memberships with roles (owner, editor, viewer), API tokens,
  projects, plan versions, builds. Alembic migrations; tested on SQLite and Postgres.
- **Auth**: e-mail and password (scrypt). Browsers get an httpOnly session cookie, and every
  cookie-authenticated write must carry `X-Plinth-CSRF: 1`, which a cross-site page can't add
  without a CORS preflight that the API doesn't grant. Scripts and the Claude skill use
  `Authorization: Bearer plt_...` tokens, stored hashed.
- **Storage**: a local directory (a Docker volume by default) or any S3-compatible bucket (R2, S3).
- **Import**: `POST /api/plans/import` takes a DXF or PDF upload (checked by its first bytes, 25 MB
  limit) and returns a draft plan and its validation report.
- **Estimates**: `POST /api/plans/estimate` prices any plan; `GET /api/projects/{id}/estimate`
  (`?format=csv` for a file) prices the latest version with the studio's rate card, set with
  `PATCH /api/workspace {"rates": ...}`. `share_quote` on a project adds the estimate to its share
  page.
- **Embedding**: `/s/{token}?embed=1` drops the page chrome for an `<iframe>`. The bundled nginx
  config allows framing of `/s/` only and sends `frame-ancestors 'none'` for the rest of the app.
- **Queue**: RQ on Redis, or inline for tests and tiny installs.
- **Billing**: off by default; self-hosted installs have no limits. `billing.py` defines tiers and a
  `BillingProvider` protocol with a Razorpay skeleton that verifies webhook signatures and maps
  subscription events to tiers. Hosted checkout is not wired up yet.

## Extension points

`plinth_planspec.extensions` defines two plug-in seams, both producing ordinary plan JSON that then
goes through validation, the editor and the builder like any hand-made plan:

- `PlanReader.read(Drawing) -> PlanDraft`: a drawing (image or PDF) in, a draft plan and notes for a
  person to check out. This is where automatic plan reading (a vision model, or classic CV) plugs in.
- `Furnisher.furnish(FurnishRequest) -> FurnishResult`: a prompt such as "Scandinavian, light oak"
  in, a style and per-room `furniture` lists out.

Implementations register by name or through the `plinth.readers` / `plinth.furnishers` entry-point
groups. v1 ships none: nothing calls a model or a remote service.

## Coordinates

Plan: x right, y **down** the page, in the plan's units. Model (glTF): metres, x = plan x,
y = height, z = plan y. The viewer and the manifest use model coordinates.
