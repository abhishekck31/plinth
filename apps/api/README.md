# plinth-api

FastAPI service behind the Plinth web app and the Claude skill.

* **Projects** live in a workspace. Each save of a plan is an immutable,
  numbered version; schema errors are refused, plan problems (a window past
  the end of a wall) are stored and block building until fixed.
* **Builds** run the builder in a separate process from an RQ worker, with a
  hard timeout, and put `model.glb` + `manifest.json` in S3-compatible storage.
* **Share links** are unguessable tokens; turning a link off or rotating it
  retires the old URL at once. The public endpoint returns only what the
  viewer needs.
* **Auth**: e-mail and password (scrypt) with an httpOnly session cookie and a
  CSRF header for browser writes, or `Authorization: Bearer plt_...` API
  tokens for scripts and the Claude skill.
* **Billing** is off by default (self-hosted = no limits). A Razorpay
  provider skeleton verifies webhooks and maps subscriptions to tiers.

```bash
pip install -e ../../packages/planspec -e ../../packages/builder -e ".[test]"
alembic upgrade head
uvicorn plinth_api.main:app --reload       # API on :8000, docs at /api/docs
python -m plinth_api.worker                # build worker (needs Redis and bpy)
pytest                                     # SQLite + a fake builder; set PLINTH_TEST_DATABASE_URL for Postgres
```

All settings are environment variables starting with `PLINTH_`; see
`src/plinth_api/config.py` and the repository's `.env.example`.
