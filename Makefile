# Plinth developer tasks. Python 3.13 is required for Blender's bpy.
PY ?= python3.13
VENV := .venv
BIN := $(VENV)/bin
DEV_ENV := PLINTH_ENV=dev PLINTH_STORAGE=s3 PLINTH_S3_ENDPOINT=http://localhost:9000 PLINTH_S3_REGION=us-east-1 \
	PLINTH_S3_ACCESS_KEY=plinth PLINTH_S3_SECRET_KEY=plinth-minio-secret \
	PLINTH_BUILDER_CMD="$(abspath $(BIN))/python -m plinth_builder"

.PHONY: setup dev-services api worker web check lint typecheck test test-web walk-test schema up down clean

setup:
	$(PY) -m venv $(VENV)
	$(BIN)/pip install -U pip
	$(BIN)/pip install -e packages/planspec -e "packages/builder[blender]" -e packages/importer -e "apps/api[test]" ruff mypy pytest
	cd apps/web && npm ci

dev-services:
	docker compose -f deploy/docker-compose.dev.yml up -d

api:
	cd apps/api && $(DEV_ENV) ../../$(BIN)/alembic upgrade head && $(DEV_ENV) ../../$(BIN)/uvicorn plinth_api.main:app --reload --port 8000

worker:
	cd apps/api && $(DEV_ENV) ../../$(BIN)/plinth-worker

web:
	cd apps/web && PLINTH_API_URL=http://localhost:8000 npm run dev

lint:
	$(BIN)/ruff check . && $(BIN)/ruff format --check .
	cd apps/web && npm run lint && npx prettier --check src

typecheck:
	$(BIN)/mypy
	cd apps/web && npm run typecheck

test:
	$(BIN)/pytest packages/planspec/tests packages/builder/tests packages/importer/tests skill/tests
	cd apps/api && ../../$(BIN)/pytest

test-web:
	cd apps/web && npm test && npm run build

walk-test:
	$(BIN)/plinth-build examples/plans/demo-duplex.json --out build/demo --texture-size 256 --quality draft
	cd apps/web && PLINTH_TEST_GLB=$(abspath build/demo/model.glb) npx vitest run src/viewer/walk.test.ts

check: lint typecheck test test-web walk-test

schema:
	$(BIN)/plinth-plan schema > schema/plan.schema.json

up:
	docker compose up -d --build

down:
	docker compose down

clean:
	rm -rf build apps/web/dist .mypy_cache .ruff_cache .pytest_cache
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
