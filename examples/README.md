# Example plans

Both plans are synthetic: they were drawn for Plinth and describe no real property.

| File | What it is |
| --- | --- |
| `demo-duplex.json` | A two-storey house in metres, with a stair, a terrace and a parking bay. Used by the demo page and most tests. |
| `sample-bungalow-ft.json` | A single-storey three-room bungalow drawn in feet, to exercise unit conversion. |

Try one:

```bash
plinth-plan validate examples/plans/demo-duplex.json
plinth-plan svg examples/plans/sample-bungalow-ft.json -o bungalow.svg
plinth-plan estimate examples/plans/demo-duplex.json --csv > quote.csv
plinth-build examples/plans/demo-duplex.json --out out/ --quality draft
```

The JSON format is described in [`docs/plan-format.md`](../docs/plan-format.md) and by the
schema that `plinth-plan schema` prints.
