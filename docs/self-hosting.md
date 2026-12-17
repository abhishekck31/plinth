# Self-hosting

Plinth runs as six containers: `web` (nginx serving the app and proxying `/api`), `api`, `worker`
(runs the builder), `db` (Postgres 16), `redis` and `minio` (S3-compatible storage). One machine
with 2 CPUs and 4 GB of memory is plenty for a studio; a build takes about a second of CPU and
under 1 GB of memory.

## Start

```bash
cp .env.example .env
# set PLINTH_SECRET_KEY (openssl rand -hex 32), POSTGRES_PASSWORD and MINIO_ROOT_PASSWORD
docker compose up -d --build
docker compose ps          # migrate and minio-init exit 0; the rest are running
open http://localhost:8080
```

The first person to sign up creates a studio. Set `PLINTH_SIGNUP_OPEN=false` once your team is in.

## Put it on the internet

Put a TLS-terminating proxy (Caddy, Traefik, a cloud load balancer) in front of port 8080, then set:

```
PLINTH_PUBLIC_URL=https://plinth.example.com   # used to build share links
PLINTH_COOKIE_SECURE=true
```

Share pages (`/s/...`) are public by design and are marked `noindex`. Everything else needs a sign-in.

## Use R2 or S3 instead of MinIO

Set `PLINTH_S3_ENDPOINT`, `PLINTH_S3_REGION`, `PLINTH_S3_BUCKET`, `PLINTH_S3_ACCESS_KEY` and
`PLINTH_S3_SECRET_KEY` in `.env`, remove them from the `x-app` environment block in
`docker-compose.yml`, and delete the `minio` and `minio-init` services. The bucket can stay private:
models are streamed through the API, or set `PLINTH_ARTIFACT_REDIRECT=true` to redirect to
short-lived presigned URLs instead.

## Back up

- Postgres: `docker compose exec db pg_dump -U plinth plinth > plinth.sql`
- Storage: the `minio` volume (or your bucket). Builds can be re-run from plan versions, so the
  database is the part that matters most.

## Upgrade

```bash
git pull
docker compose up -d --build     # the migrate service applies database migrations first
```

## Building behind a proxy

If your network inspects TLS, pass its CA certificate to the image builds:

```bash
docker build --secret id=ca,src=/path/to/ca.crt -f deploy/Dockerfile.api -t plinth-api:local .
docker build --secret id=ca,src=/path/to/ca.crt -f deploy/Dockerfile.web -t plinth-web:local .
docker compose up -d
```

## Settings

Every setting is an environment variable starting with `PLINTH_`; the full list with defaults is in
[`apps/api/src/plinth_api/config.py`](../apps/api/src/plinth_api/config.py).

| Setting | Default | Notes |
| --- | --- | --- |
| `PLINTH_SECRET_KEY` | dev value | Required in production. Signs sessions. |
| `PLINTH_PUBLIC_URL` | `http://localhost:8080` | Base of share links. |
| `PLINTH_SIGNUP_OPEN` | `true` | Allow new studios to sign up. |
| `PLINTH_STORAGE` | `s3` | `s3` or `local` (a directory, `PLINTH_STORAGE_DIR`). |
| `PLINTH_QUEUE` | `rq` | `rq` (Redis) or `inline` (build inside the API process). |
| `PLINTH_BUILD_TIMEOUT_S` | `900` | Hard limit per build. Baked lighting takes about a minute for a duplex at standard quality. |
| `PLINTH_MAX_PLAN_BYTES` | `2000000` | Largest plan accepted. |
| `PLINTH_MAX_UNDERLAY_BYTES` | `10000000` | Largest scanned plan image. |
| `PLINTH_BILLING_PROVIDER` | `none` | `none` (no limits) or `razorpay`. |
