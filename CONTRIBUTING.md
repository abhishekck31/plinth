# Contributing

Thanks for helping. Plinth is a monorepo with three Python packages and one web app.

## Set up

You need Python 3.13 (Blender's `bpy` wheel requires it), Node 22, and Docker for Postgres, Redis
and MinIO.

```bash
make setup         # .venv with every Python package in editable mode, plus npm install
make dev-services  # Postgres :5432, Redis :6379, MinIO :9000 in Docker
```

## Checks

```bash
make check         # ruff, mypy, pytest (planspec, builder, api, skill), web lint, typecheck, tests, build
make walk-test     # builds the demo model, then tests walk mode against it in Node
```

API tests use SQLite and a fake builder by default; set `PLINTH_TEST_DATABASE_URL` to run them on
Postgres. Builder tests skip when `bpy` isn't installed.

## Conventions

- Plan coordinates: x right, y down, in the plan's units. Model coordinates: metres, y up.
- The plan format is the contract between the editor, the API, the builder and the skill. Change
  it in `packages/planspec` first, regenerate `schema/plan.schema.json` with
  `plinth-plan schema > schema/plan.schema.json`, and keep old plans loading.
- Python: ruff for lint and format (line length 120), type hints everywhere.
- Web: ESLint and Prettier (`npm run format`), strict TypeScript, plain CSS with the design tokens
  in `src/styles/base.css`.
- Keep the builder deterministic: the same plan must give the same model.

## Pull requests

One change per pull request, with tests. Describe what a person would see before and after. By
contributing you agree that your contribution is licensed under Apache-2.0.
