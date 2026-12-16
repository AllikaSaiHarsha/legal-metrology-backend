# Rounds vision API and worker

[Main guide](../README.md) · [Service API](api.md) · [Field definitions](assessment.md)

| Profile | Job owner | Python process | Typical use |
| --- | --- | --- | --- |
| Vercel | Web queue consumer | Stateless request handlers | Current hosted workspace |
| Embedded | Python worker woken by the web server | Single Uvicorn process | Local development and combined Render fallback |
| Standalone | Separate Python process | FastAPI plus `python -m app.worker` | Self-managed development installations |

Only the embedded and standalone profiles claim work over the web service API. The hosted consumer leases rows directly through Prisma. In all profiles PostgreSQL is authoritative for receipts and job state.

Install the requirements in an isolated environment. Configure Gemini, the web origin and the service token shared with Next.js. The web API leases jobs in PostgreSQL and supplies short-lived evidence URLs. The worker needs no database or storage credentials.

## Vercel queue processing

Deploy this repository at its root with Python 3.12 and the checked-in FastAPI configuration. The web project is the only public URL that the Android app needs. FastAPI's machine endpoints require the server token. Preserve the separate Render deployment and configuration when migrating.

Configure these production environment variables in the vision project.

- Set `ROUNDS_ENV=production`, `ROUNDS_WORKER_MODE=vercel`, `ROUNDS_EMBEDDED_WORKER=0` and `ROUNDS_LEGACY_ANALYZE=0`.
- Set `SUPABASE_PROJECT_REF` and `S3_BUCKET` to the same project and private bucket as Next.js. The vision project needs neither a database connection nor storage keys.
- Use a random private `ROUNDS_SERVICE_TOKEN` with at least 32 characters shared with the Vercel web server. Keep the previous Render token separate.
- Set `GEMINI_API_KEY` or `GEMINI_API_KEYS` server-side only. For a free test workspace, confirm billing is disabled for that project. Send only sample packages approved for processing by the model.

Set the web project's `ROUNDS_VISION_ORIGIN` to this stable HTTPS deployment origin. Check `GET /api/v1/health` for status and key count, then verify a real test inspection through the web API. Do not rely on health alone to confirm inference.

The Next.js Vercel Queue consumer leases the job in PostgreSQL, sends the inspection ID, panel ID and a short-lived URL to `POST /api/v1/jobs/panel`, then calls `POST /api/v1/assessment`. The panel endpoint accepts only the signed HTTPS object path for that panel in the configured Supabase bucket. It disables redirects and reuses the existing image validation and Gemini pipeline. The consumer persists the assessment and handles retries. This profile has no continuous worker thread. Review saves invoke assessment without another Gemini request.

Run `python -m pytest -q` and `python -m flake8 app tests --select=E9,F63,F7,F82`. The Vercel tests check startup settings, server authorization and evidence location. A live smoke test should also reopen the photo, correct a reading and verify the saved report revision.

To revert the migration, restore the previous web deployment that forwarded API calls to Render. Allow in-flight jobs to settle first. Keep Supabase data and evidence intact. The embedded worker instructions below apply to the original deployment profile.

### Delivery and recovery on Vercel

1. The [publisher](https://github.com/AllikaSaiHarsha/legal-metrology-web/blob/main/src/lib/rounds/enqueue.ts) sends a job ID after commit. If dispatch fails, the receipt remains durable.
2. The [queue callback](https://github.com/AllikaSaiHarsha/legal-metrology-web/blob/main/src/app/api/queues/analysis/route.ts) scopes its claim to that job. A duplicate delivery of a finished job performs no analysis. The lease lasts six minutes.
3. The consumer processes two photos at a time and reserves time to commit inside its 300-second limit. It merges new panel results with previous successes. The assessment service applies the latest decisions.
4. Recoverable failures retry the affected panel IDs with backoff up to four job attempts. A delivery can also be deferred while another lease is active. Queue delivery count and model attempts are different.
5. If publishing failed or a lease expired, opening an overdue inspection requests recovery. Inspect the job, assessment state and retry time before starting a second inspection.

### Operational checks

| Symptom | First check |
| --- | --- |
| Health succeeds, jobs never start | Confirm the production queue trigger, web mode, job ID and receipt. |
| Panel endpoint returns 401 | Compare server configuration in both projects without printing the shared value. |
| Evidence download fails | Check project reference, private bucket, signed URL age and panel ID. Renew access through the worker. |
| A review fails while a photo is readable | Check the assessment route and revision. Repeating image inference is unnecessary. |
| A worker disappears during analysis | Wait for lease recovery. Recheck the same inspection and confirm one receipt. |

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

## Timing and delivery for Python workers

The worker checks once at startup. After each durable commit, manual retry or committed replacement, Next.js sends an empty `POST /api/v1/jobs/wake` authenticated by `X-Rounds-Service`. A 204 means the process accepted a wake signal. Only the upload receipt confirms persistence. Signals coalesce, and the worker drains every available job. A delayed retry or active lease sets the next check based on the server clock. An empty queue sleeps until a signal or the recovery timer. On shutdown, an unfinished lease remains recoverable.

The default one-hour sweep means 24 scheduled checks per idle day plus startup. A lost notification can wait up to the next sweep when both services are healthy. Set an interval from 5 to 86400 seconds. A shorter value such as 300 is reasonable on an always-on database. For Neon Free keep the interval well above its [five-minute idle window](https://neon.com/docs/introduction/scale-to-zero). Other traffic and restarts also consume compute. Never point a frequent uptime probe at the jobs endpoint.

For an existing standalone installation, leave `ROUNDS_EMBEDDED_WORKER=0`, set `ROUNDS_WORKER_WAKE=0` on web and run `python -m app.worker` separately. With no inbound signal, idle delays double from two seconds up to the configured sweep. Set a shorter ceiling if that delay is unacceptable, or use the embedded mode for immediate scans. Transport failures back off exponentially in both modes. A 401 indicates a token mismatch and a 503 from the wake route indicates no active embedded worker.

See the paired [web setup guide](https://github.com/AllikaSaiHarsha/legal-metrology-web/blob/main/docs/northflank.md) for PostgreSQL, private storage, first login and rollback.

Use `ROUNDS_MAX_IMAGE_BYTES` and `ROUNDS_MAX_IMAGE_PIXELS` to adjust evidence limits. JPEG, PNG and WebP are decoded and validated before model inference. Orientation is normalized for inference. Assessments retain raw text, source panels, model information, box coordinates and unresolved readings. In the legacy response, original_width and original_height identify the historical normalized canvas. Use real_width and real_height for source dimensions.

The single-panel endpoint retains the documented route and response fields. Legacy callers must use the authenticated application flow for private evidence. A development instance may opt into anonymous standalone analysis with `ROUNDS_LEGACY_ANALYZE=1`. Keep this setting disabled on shared or production instances.

Run `python -m pytest -q` and `python -m flake8 app tests --jobs 1 --select=E9,F63,F7,F82`. Model-independent tests use synthetic detections.

## Alternative private container configuration

Use [the environment example](../.env.example) and the embedded settings above for the private service named `vision` and the paired [production guide](https://github.com/AllikaSaiHarsha/legal-metrology-web/blob/main/docs/northflank-production.md). Set secrets only in Northflank. With `ROUNDS_ENV=production` startup rejects a missing Gemini key, a short token, a different web origin, anonymous analysis or a disabled worker. Key presence does not confirm model access or available quota. Keep one process, one replica and private port 7860.

## Optional private Oracle deployment

Use the same container with `HOST` and `PORT` as needed. The web container receives `ROUNDS_VISION_ORIGIN`. The vision container receives the reverse `ROUNDS_WEB_ORIGIN`. Both are private origins without an API path. Use Docker DNS service names or internal names. The public HTTPS gateway forwards officer requests to web and never publishes the worker API. The worker sends the shared token only on queue requests. Never publish the worker port on the public internet. The app connects only to the authenticated web origin and short-lived signed uploads.

## Render Free with the web process

The retained combined service and the earlier vision-only backend both use manual deploys. The image pins an earlier backend revision. Updating this repository alone does not rebuild the combined image. See the [rollback procedure](https://github.com/AllikaSaiHarsha/legal-metrology-web/blob/main/docs/operations.md#rollback) before changing traffic.

The web repository's Render image pins this worker and starts Uvicorn on loopback only.
With `ROUNDS_SINGLE_CONTAINER=1` and production checks enabled, the worker accepts
only an HTTP web origin on 127.0.0.1 with an explicit port and processes one panel at
a time. The regular two-service configuration continues to use private DNS.
Use the [web setup guide](https://github.com/AllikaSaiHarsha/legal-metrology-web/blob/main/docs/render-supabase.md).
The free instance can sleep. New requests restart the process and the startup
queue check resumes pending work or waits for orphaned leases to expire.
No keep-alive service or separate paid worker is required.
