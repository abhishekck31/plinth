# plinth-planspec

The Plinth plan format: Pydantic models, unit handling, wall-join geometry, validation, a
summary of rooms and areas, and an SVG drawing of each floor. Pure Python, no Blender.

```bash
pip install -e packages/planspec
plinth-plan validate examples/plans/demo-duplex.json
plinth-plan summary  examples/plans/demo-duplex.json
plinth-plan svg      examples/plans/demo-duplex.json --level GF -o ground.svg
plinth-plan schema   > plan.schema.json
```

```python
from plinth_planspec import validate_data, summarize

plan, report = validate_data(json_data)
if report.ok:
    print(summarize(plan))
```

The format is described in [docs/plan-format.md](../../docs/plan-format.md).
