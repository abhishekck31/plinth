---
name: plinth
description: Turn a 2D floor plan into an interactive 3D model that clients can orbit, view from the top and walk through in a browser, using Plinth. Use when someone wants a plan, a room list or a sketch turned into a 3D house model, wants to update or rebuild a Plinth project, or wants a share link for a client. Writes Plinth plan JSON, checks it, builds a .glb locally or on a Plinth server, and returns the share link.
---

# Plinth: plan to interactive 3D

Plinth builds a light 3D model (`model.glb` + `manifest.json`) from a plan file and shows it in a
browser viewer with orbit, top view, first-person walk, floor switching and room labels. There are
no rendered videos: the model is built once and the viewer draws it live.

Everything here goes through one helper, `scripts/plinth_tool.py` (standard library only):

| Command | What it does |
| --- | --- |
| `quickplan spec.json -o plan.json` | Drafts a one-storey plan from rooms laid out in rows. |
| `validate plan.json [--api URL]` | Checks a plan. Exit code 0 means no errors. |
| `summary plan.json` | Rooms, areas and openings per floor (needs `plinth_planspec`). |
| `build plan.json -o out/` | Builds the model on this machine (needs `plinth-builder` with Blender's `bpy`). |
| `publish plan.json --api URL [--share]` | Uploads, builds on the server and prints the share link. |
| `status --api URL --project ID` | Latest build and share link of a project. |

## Workflow

1. **Get the plan into Plinth's format.** The format is in `references/plan-format.md`; read it
   before writing a plan by hand. Coordinates are in the plan's units (`ft` or `m`), x to the right,
   y down the page. Walls are centrelines with a thickness; doors and windows sit on walls at an
   offset from the wall's start; rooms are polygons; floors stack by elevation.
   - From a list of rooms and rough sizes: write a rows spec (see `examples/2bhk-rows.json`) and run
     `quickplan`. Rows go from the back of the house (top of the page) to the front; the front door
     goes on the room named in `front_door`. It is a starting draft, not a design.
   - From a drawn plan: read the dimensions off the drawing and write walls, openings and rooms by
     hand, one floor at a time. Plinth v1 does not read drawings by itself, so state any dimension
     you had to guess and leave it easy to correct in the editor.
   - From an existing Plinth project: `GET /api/projects/{id}/plan` returns the current plan.
2. **Validate** and fix every error. Warnings are worth a look (rooms without doors, very small
   rooms, openings near wall ends) but do not block a build.
3. **Build.** With a Plinth server, `publish` creates the project (or updates `--project ID`),
   starts the build, waits for it and prints JSON with `share_url`, `editor_url` and stats. Without a
   server, `build` writes `model.glb` and `manifest.json` that any glTF viewer can open, and the
   Plinth web app can show.
4. **Report** the link and what to check: room names and sizes, where doors and stairs went, and any
   dimension you assumed. Point them to the editor link to refine the plan by hand.

## Rules

- A share link makes the model viewable by anyone who has the link. Turn it on (`--share`) only when
  the person asked for a link to send. Client plans can be private: do not upload a plan to a server
  the person did not name.
- The API token comes from `--token` or `PLINTH_TOKEN` (created under Settings > API tokens). Never
  print it, store it in a plan, or send it anywhere but the `--api` server.
- Keep the plan's units as the drawing has them. Do not mix feet and metres in one plan.
- One plan per building. Floors are `levels` with an `elevation`; stairs are `stairs` flights on the
  lower floor, rising from `z_start` to `z_end` (usually the next floor's elevation).
- Furniture is placed automatically by room type unless a room sets `"furnish": false` or lists its
  own `furniture`. Room `type` drives furniture and floor finish, so set it carefully.
- After a build, read `warnings` in the result and pass on any that matter.

## Example

```bash
python scripts/plinth_tool.py quickplan examples/2bhk-rows.json -o plan.json
python scripts/plinth_tool.py validate plan.json --api http://localhost:8080
PLINTH_TOKEN=plt_... python scripts/plinth_tool.py publish plan.json \
  --api http://localhost:8080 --client "Client name" --share
```

## Extending

The builder has two seams for later work, documented in `docs/architecture.md` of the repo:
a **plan reader** (an image or PDF in, a draft plan out, for review in the editor) and a
**furnisher** (a prompt such as "Scandinavian, light oak" in, `furniture` lists and a style out).
Both return ordinary plan JSON, so everything above keeps working.
