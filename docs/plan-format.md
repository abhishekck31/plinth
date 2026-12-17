# Plinth plan format (schema 1.0)

A plan is one JSON document per building. The full JSON Schema is in
[`schema/plan.schema.json`](../schema/plan.schema.json) and is served by a running API at
`GET /api/plan-schema`. The reference implementation is `packages/planspec`.

## Coordinates and units

- `units` is `"ft"` (default) or `"m"`. Every length in the plan is in those units. Do not mix them.
- Plan coordinates are `[x, y]`: x to the right, **y down the page**, as on a drawing.
- Heights (`elevation`, `height`, `sill`, `head`, `z_start`, `z_end`) are in the same units.
- The builder converts to metres. In the 3D model, glTF x = plan x, glTF y = height, glTF z = plan y.

## Top level

```json
{
  "schema_version": "1.0",
  "name": "Demo duplex",
  "units": "m",
  "style": { "preset": "warm-modern" },
  "site": { "ground": true, "ground_finish": "grass", "margin": 4 },
  "levels": [ ... ],
  "meta": { "source": "anything you like" }
}
```

| Field | Notes |
| --- | --- |
| `style.preset` | `warm-modern`, `minimal`, `earthy`, `monochrome`. Optional colour overrides: `wall_interior`, `wall_exterior`, `accent`, `trim` as `#rrggbb`. |
| `site` | `ground` draws a ground plane `margin` past the building; `ground_finish` is `grass`, `paving` or `none`. |
| `meta` | Free-form. Not used by the builder. |

## Levels

```json
{ "id": "GF", "name": "Ground floor", "elevation": 0, "height": 3.0, "slab": 0.15,
  "walls": [], "rooms": [], "columns": [], "stairs": [] }
```

`elevation` is the finished floor level above the site. `height` is floor to ceiling (default 3 m /
10 ft). Levels are drawn in elevation order; the viewer hides levels above the one in view.

## Walls and openings

```json
{ "id": "g_n", "start": [0, 0], "end": [10, 0], "thickness": 0.23, "kind": "exterior",
  "openings": [
    { "id": "g_n_win", "type": "window", "offset": 7.2, "width": 1.6, "sill": 1.05, "head": 2.1 },
    { "id": "g_n_door", "type": "door", "offset": 1.0, "width": 0.9, "hinge": "start", "swing": "left" }
  ] }
```

- A wall is a centreline from `start` to `end` with a `thickness`. `kind` is `exterior`, `interior`
  or `parapet` (a low wall on a balcony or terrace). Optional `height` and `base`.
- Walls that meet end to end, in an L, T or X, are joined automatically. Draw each straight run once.
- `offset` is measured along the wall from `start` to the near edge of the opening.
- `type` is `door`, `sliding_door`, `window` or `opening` (a framed gap with no leaf).
- Doors default to sill 0 and head 2.1 m / 7 ft; windows to sill 0.9 m / 3 ft and head 2.1 m / 7 ft.
- `hinge` (`start`/`end`) is the end of the opening that carries the hinge; `swing` (`left`/`right`)
  is the side the leaf opens into, looking from the wall's start to its end. `leaves: 2` for a
  double door. `panes` (1–8) for windows.

## Rooms

```json
{ "id": "g_liv", "name": "Living", "type": "living", "polygon": [[0,0],[6,0],[6,5],[0,5]],
  "floor": "wood", "ceiling": true, "furnish": true }
```

- `polygon` is the room's outline, usually the wall centrelines around it.
- `type` drives the floor finish and the furniture: `living`, `dining`, `kitchen`, `bedroom`,
  `master_bedroom`, `kids_bedroom`, `bathroom`, `toilet`, `study`, `balcony`, `utility`, `foyer`,
  `corridor`, `pooja`, `store`, `staircase`, `parking`, `terrace`, `other`.
- `floor` overrides the finish: `marble`, `wood`, `tile`, `bath_tile`, `stone`, `outdoor`,
  `concrete`, `carpet`.
- Furniture is placed automatically unless `furnish` is false or `furniture` lists items:
  `{ "type": "sofa", "position": [3, 4], "rotation": 0, "size": [2.2, 0.9, 0.8] }`. Rotation is
  degrees clockwise in plan view; 0 faces down the page. Catalogue: armchair, bed, bookshelf, car,
  chair, coffee_table, counter, desk, dining_table, dresser, fridge, hob, lounge_chair, nightstand,
  plant, pooja_unit, rug, shelf, shower, side_table, sink, sofa, tv_unit, upper_cabinet, vanity,
  wardrobe, washing_machine, wc.

## Columns and stairs

```json
{ "id": "c1", "center": [5, 5], "size": [0.3, 0.3] }
{ "id": "g_stair", "start": [5.25, 4.2], "end": [5.25, 0.45], "width": 1.0, "z_start": 0, "z_end": 3.15, "steps": 18 }
```

A stair flight lives on the lower level. It runs along the line from `start` (bottom step) to `end`
(top step), rising from `z_start` to `z_end` above that level's floor. Use two flights for a
dog-leg stair. The upper floor needs a room or gap where the stair arrives.

## Validation

`plinth-plan validate plan.json` (or `POST /api/plans/validate`) returns errors and warnings with a
`code`, a JSON `path` and the `element_id` they concern.

| Code | Severity | Meaning |
| --- | --- | --- |
| `schema` | error | A field is missing or has the wrong type, or two elements share an id (ids are unique across the plan). |
| `wall_too_short` | error | A wall has no length. |
| `opening_outside_wall` | error | An opening runs past the end of its wall. |
| `opening_head_below_sill` | error | An opening's head is below its sill. |
| `opening_taller_than_wall` | error | An opening is taller than its wall. |
| `openings_overlap` | error | Two openings on one wall overlap. |
| `room_self_intersects` | error | A room outline crosses itself. |
| `plan_too_large` | error | Too many elements for one build. |
| `wide_door_leaf` | warning | A single door leaf is very wide. |
| `window_at_floor` | warning | A window starts at the floor. |
| `room_tiny` | warning | A room is under about 1 m². |
| `rooms_overlap` | warning | Two room outlines overlap. |
| `level_empty` | warning | A level has no walls or rooms. |

## Build output

The builder writes `model.glb` and `manifest.json`. Every node carries glTF `extras`:
`plinth_kind` (`level`, `walls`, `frames`, `glass`, `doors`, `columns`, `stairs`, `floors`,
`ceiling`, `furniture`, `site`), `plinth_level` and, where it applies, `plinth_room`. The manifest
(`"format": "plinth-manifest", "version": 1`) lists levels, rooms with label points and areas,
stairs, bounds, a spawn point for walk mode, stats and warnings. The viewer needs nothing else.
