# LegalMetrics · Vision service

FastAPI processes photographs of packaged commodities for the LegalMetrics Rounds dashboard and field app. Gemini reads each panel. A separate Python assessment combines those readings into one source-linked, nine-category scorecard.

[Web dashboard and application API](https://github.com/AllikaSaiHarsha/legal-metrology-web) · [Android and Expo app](https://github.com/AllikaSaiHarsha/legal-metrology-app) · [API guide](docs/api.md) · [Assessment rules](docs/assessment.md) · [Worker modes](docs/rounds-worker.md)

## What this service owns

| Responsibility | Code |
| --- | --- |
| Validate content and normalize EXIF orientation | [Panel processor](app/services/panel.py) |
| Extract text, locations and model provenance | [Gemini client](app/services/gemini_service.py) |
| Normalize bounding boxes and reconcile declarations | [Assessment engine](app/services/assessment.py) |
| Process a signed panel from the hosted queue | [Panel endpoint](app/api/v1/endpoints/jobs.py) |
| Run the embedded or standalone consumer on other hosts | [Python worker](app/worker.py) |
| Validate startup settings and expose health and docs | [FastAPI application](app/main.py) |

The deployed Vercel profile uses a stateless FastAPI function. The [web consumer](https://github.com/AllikaSaiHarsha/legal-metrology-web/blob/main/src/lib/rounds/cloud-worker.ts) leases work in PostgreSQL, requests analysis and saves reports. Render's retained combined image instead runs a Python worker. Mobile clients always connect to the Next.js origin.

## Run locally

Use Python 3.12. Clone this repository and the [web project](https://github.com/AllikaSaiHarsha/legal-metrology-web/blob/main/docs/rounds-setup.md) for an end-to-end inspection. Only the backend is required to run its unit tests.

```sh
git clone https://github.com/AllikaSaiHarsha/legal-metrology-backend.git
cd legal-metrology-backend
python -m venv .venv
```

Activate with `.venv\Scripts\Activate.ps1` in PowerShell or `source .venv/bin/activate` in a POSIX shell. In a fresh checkout copy [.env.example](.env.example) to `.env` and keep it private. Never overwrite an existing configuration.

```sh
python -m pip install -r requirements.txt
python -m pip install flake8
python -m pytest -q
python -m flake8 app tests --select=E9,F63,F7,F82
```

For a local web inspection, set `ROUNDS_SERVICE_TOKEN` to the same private value as the web checkout. Set `ROUNDS_EMBEDDED_WORKER=1`, `ROUNDS_WEB_ORIGIN=http://localhost:3000` and `ROUNDS_LEGACY_ANALYZE=0`. Leave `ROUNDS_WORKER_MODE` unset. Supply a server-only Gemini key for live inference. Start the local web stack, then run one process.

```sh
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Visit [health](http://127.0.0.1:8000/api/v1/health), [Swagger](http://127.0.0.1:8000/docs) or [ReDoc](http://127.0.0.1:8000/redoc). A key count indicates configuration. Use a non-sensitive test package to verify the model itself. The [assessment example](docs/api.md#test-scoring-without-gemini) needs no Gemini request.

## Work on the service

Start from `main`. Keep extraction, consolidation and persistence distinct. A change to score semantics needs an explicit assessment version decision, fixtures for conflicting and incomplete evidence, and a check of report compatibility. A provider failure must leave the evidence unresolved.

[Backend CI](.github/workflows/ci.yml) runs lint and tests for pull requests and pushes to `main`. The container check on `main` tests local startup. Deployment is managed separately. The older Render backend remains on manual deploys as a fallback.

For a hosted change, review [worker configuration](docs/rounds-worker.md), [application operations](https://github.com/AllikaSaiHarsha/legal-metrology-web/blob/main/docs/operations.md) and the [release checklist](https://github.com/AllikaSaiHarsha/legal-metrology-web/blob/main/docs/rounds-parity.md).
