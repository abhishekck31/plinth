# plinth-import

Reads a floor plan drawn in CAD and writes a Plinth plan. No AI and no guessing
service: the same drawing always gives the same plan.

```bash
plinth-import house.dxf --out house.json            # units from the DXF header
plinth-import house.pdf --out house.json --scale 100  # a 1:100 PDF; omit --scale to infer it
```

What it recognises

* **Walls**: pairs of parallel lines 7 to 50 cm apart. The centre line and the
  thickness come from the pair; collinear pieces are joined, and wall ends are
  carried to the centre of the wall they meet.
* **Doors**: a gap in a wall with a swing arc at one side. The hinge and the
  side it opens to come from the arc.
* **Windows**: a stretch of wall with extra lines (the glazing) between its two faces.
* **Openings**: any other gap up to 1.8 m.
* **Rooms**: the closed spaces between wall centre lines, named from the text
  inside them (`KITCHEN`, `M.BED`, `TOILET` and so on set the room type too).
* **Scale for PDFs**: given with `--scale`, or worked out so the most common wall
  thickness is a standard 230 mm (snapped to 1:50, 1:75, 1:100 or 1:200).

What it leaves for the editor: stairs, columns, levels other than the first, and
anything drawn as a raster image. Scanned plans still go through the trace
editor. Every import lists what it could not read in `meta.source.warnings`.
