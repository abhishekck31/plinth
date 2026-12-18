# Roadmap

## v0.1

- Plan format, validation and JSON Schema.
- Builder: walls, openings, floors, ceilings, stairs, columns, rule-based furniture, one `.glb`.
- Web app: dashboard, plan editor with scanned-plan underlay, 3D viewer (orbit, top, walk, floors,
  labels), branded share pages, API tokens.
- API with versioned plans, a build queue, S3-compatible storage and share links.
- Claude skill. Docker Compose for self-hosting.

## v0.2

- Baked lighting: Cycles CPU lightmaps per floor in the `.glb`, applied by the viewer.
- Photo mode: a path tracer in the browser for still images of any view, denoised with
  OpenImageDenoise on browsers with WebGPU.
- Photographed CC0 textures, scanned furniture, a real sky, room details (skirting, curtains,
  switches, downlights) and ambient occlusion, bloom and anti-aliasing in the live view.
- Importer: DXF and vector PDF plans to a draft plan, from the CLI, the API and the editor.
- Estimates: quantity takeoff and a priced bill of quantities with a studio rate card, CSV export,
  and an optional estimate on the share link.
- Website embed for share links.

## Next

- **Scanned plans**: wall detection on raster drawings, feeding the same recogniser as the importer.
- Importer: stairs, columns, several floors from one file, and DWG via a converter.
- Per-room material swatches in the viewer, picking from the photographed CC0 texture kit.
- Scanned furniture for kitchens, bathrooms and dining rooms (they still use the parametric pieces),
  and per-room reflection probes so glossy floors reflect their own room.
- **Prompt furnishing** (`Furnisher`): "warm minimal, light oak, family of four" → style and
  furniture per room, previewed before it's applied.
- Editor: curved walls, sloped and partial ceilings, balconies with railings, staircase presets
  (dog-leg, L, spiral), copy a floor's outline to a new floor, measurements on export.
- Viewer: an evening bake, a guided tour of chosen views, a short walkthrough video rendered from the
  path tracer, WebXR.
- Draco or meshopt compression in the build (needs a full Blender, or gltf-transform as a
  post-process). This matters more now: scanned furniture makes up most of a model's size.
- Studio features: invites and roles in the UI, client comments pinned to rooms, view analytics on
  share links.
- Hosted service: Razorpay checkout for the Studio tier, usage limits, custom domains for share pages.
