# plinth-builder

Turns a Plinth plan (see `plinth-planspec`) into a lightweight interactive
3D model: a single `model.glb` plus a `manifest.json` describing levels,
rooms, bounds and the walk-mode start point.

```bash
pip install -e ../planspec -e ".[blender]"   # bpy is Blender as a Python module
plinth-build ../../examples/plans/demo-duplex.json --out out/
```

* Runs headless on CPU, no GPU or Blender install needed.
* Deterministic: the same plan gives the same model.
* Built for the browser: a furnished two-storey house is about 9k triangles
  and under 1 MB, with tileable procedural floor textures in metres.
* Rooms with no `furniture` list are furnished by rules in
  `furniture/layout.py` (bed against the quietest wall, wardrobes off door
  swings, kitchen L with sink under a window, and so on). Set
  `"furnish": false` on a room to leave it empty.

The glTF keeps custom properties as `extras`, which three.js exposes as
`userData`: `plinth_kind` (`level`, `walls`, `glass`, `ceiling`,
`furniture`, ...), `plinth_level` and `plinth_room`. The viewer uses them
to switch floors and hide ceilings.

`--draco` asks for Draco mesh compression. The PyPI `bpy` wheel ships
without the Draco library, so the builder warns and exports uncompressed
there; a full Blender install compresses.
