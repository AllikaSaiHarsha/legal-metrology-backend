# Rounds vision API and worker

Install the requirements in an isolated environment. Configure Gemini, the web origin and the service token shared with Next.js. The web API leases jobs in PostgreSQL and supplies short-lived evidence URLs. The worker needs no database or storage credentials.

## Private worker service

Use the root Dockerfile, one instance, one Uvicorn process and a **private** port (7860 by default). Use `GET /api/v1/health` for a probe. This endpoint does not query the database. Give the vision service these runtime variables.

```dotenv
ROUNDS_EMBEDDED_WORKER=1
ROUNDS_WEB_ORIGIN=http://web:3000
ROUNDS_WORKER_SWEEP_SECONDS=3600
ROUNDS_LEGACY_ANALYZE=0
ROUNDS_SERVICE_TOKEN=<same random secret as web>
GEMINI_API_KEY=<private key>
```

Set `ROUNDS_VISION_ORIGIN=http://vision:7860` and `ROUNDS_WORKER_WAKE=1` on the paired web branch. For local use, replace the internal addresses with loopback URLs and start `python -m uvicorn app.main:app --port 8000`. Run only the embedded worker in this mode. Stop any old two-second pollers, including local processes pointing to the same web API.

## Timing and delivery

The worker checks once at startup. After each durable commit, manual retry or committed replacement, Next.js sends an empty `POST /api/v1/jobs/wake` authenticated by `X-Rounds-Service`. A 204 means the process accepted a wake signal. Only the upload receipt confirms persistence. Signals coalesce, and the worker drains every available job. A delayed retry or active lease sets the next check based on the server clock. An empty queue sleeps until a signal or the recovery timer. On shutdown, an unfinished lease remains recoverable.

The default one-hour sweep means 24 scheduled checks per idle day plus startup. A lost notification can wait up to the next sweep when both services are healthy. Set an interval from 5 to 86400 seconds. A shorter value such as 300 is reasonable on an always-on database. For Neon Free keep the interval well above its [five-minute idle window](https://neon.com/docs/introduction/scale-to-zero). Other traffic and restarts also consume compute. Never point a frequent uptime probe at the jobs endpoint.

For an existing standalone installation, leave `ROUNDS_EMBEDDED_WORKER=0`, set `ROUNDS_WORKER_WAKE=0` on web and run `python -m app.worker` separately. With no inbound signal, idle delays double from two seconds up to the configured sweep. Set a shorter ceiling if that delay is unacceptable, or use the embedded mode for immediate scans. Transport failures back off exponentially in both modes. A 401 indicates a token mismatch and a 503 from the wake route indicates no active embedded worker.

See the paired [web setup guide](https://github.com/AllikaSaiHarsha/legal-metrology-web/blob/codex/rounds-redesign/docs/northflank.md) for PostgreSQL, private storage, first login and rollback.

Use `ROUNDS_MAX_IMAGE_BYTES` and `ROUNDS_MAX_IMAGE_PIXELS` to adjust evidence limits. JPEG, PNG and WebP are decoded and validated before model inference. Orientation is normalized for inference. Assessments retain raw text, source panels, model information, box coordinates and unresolved readings. In the legacy response, original_width and original_height identify the historical normalized canvas. Use real_width and real_height for source dimensions.

The single-panel endpoint retains the documented route and response fields. Legacy callers must use the authenticated application flow for private evidence. A development instance may opt into anonymous standalone analysis with `ROUNDS_LEGACY_ANALYZE=1`. Keep this setting disabled on shared or production instances.

Run `python -m pytest -q` and `python -m flake8 app tests --jobs 1 --select=E9,F63,F7,F82`. Model-independent tests use synthetic detections.

## Production configuration

Use [northflank-vision.env.example](../northflank-vision.env.example) for the private service named `vision` and the paired [production guide](https://github.com/AllikaSaiHarsha/legal-metrology-web/blob/codex/rounds-redesign/docs/northflank-production.md). Set secrets only in Northflank. With `ROUNDS_ENV=production` startup rejects a missing Gemini key, a short token, a different web origin, anonymous analysis or a disabled worker. Key presence does not confirm model access or available quota. Keep one process, one replica and private port 7860.

## Private Oracle deployment

Use the same container with `HOST` and `PORT` as needed. The web container receives `ROUNDS_VISION_ORIGIN`. The vision container receives the reverse `ROUNDS_WEB_ORIGIN`. Both are private origins without an API path. Use Docker DNS service names or internal names. The public HTTPS gateway forwards officer requests to web and never publishes the worker API. The worker sends the shared token only on queue requests. Never publish the worker port on the public internet. The app connects only to the authenticated web origin and short-lived signed uploads.

## Render Free with the web process

The web repository's Render image pins this worker and starts Uvicorn on loopback only.
With `ROUNDS_SINGLE_CONTAINER=1` and production checks enabled, the worker accepts
only an HTTP web origin on 127.0.0.1 with an explicit port and processes one panel at
a time. The regular two-service configuration continues to use private DNS.
Use the [web setup guide](https://github.com/AllikaSaiHarsha/legal-metrology-web/blob/codex/rounds-redesign/docs/render-supabase.md).
The free instance can sleep. New requests restart the process and the startup
queue check resumes pending work or waits for orphaned leases to expire.
No keep-alive service or separate paid worker is required.
