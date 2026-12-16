# FastAPI service contract

[Overview](../README.md) · [Assessment](assessment.md) · [Deployment profiles](rounds-worker.md) · [Officer API](https://github.com/AllikaSaiHarsha/legal-metrology-web/blob/main/docs/rounds-api.md)

Use these routes from a trusted server. Officers sign in to the web application's `/api/v2`. A mobile access token cannot authorize model calls. The backend compares `X-Rounds-Service` with its configured service token. Keep this value out of client bundles, screenshots, logs and committed examples.

## Endpoints

| Route | Access | Result |
| --- | --- | --- |
| GET `/` | Public | Service name, status and links to docs and health |
| GET `/api/v1/health` | Public | `status` and `keys_configured`. Does not call Google or test storage. |
| GET `/docs`, `/redoc`, `/openapi.json` | Public | Interactive docs and schema for published operations |
| POST `/api/v1/analyze` | Service | Multipart `file` and optional `panel_id`. Returns a legacy-compatible single-panel result, normalized observations and an assessment. |
| POST `/api/v1/assessment` | Service | Consolidates up to 40 panel dictionaries and applies known applicability and review decisions. No model call. |
| POST `/api/v1/jobs/panel` | Service, Vercel mode | Downloads one approved object and returns its panel result. Omitted from the public schema. |
| POST `/api/v1/jobs/wake` | Service, embedded worker | Empty request. A 204 acknowledges a wake signal. A missing or stopped consumer returns 503. |

Keep `ROUNDS_LEGACY_ANALYZE=0`. The development-only legacy switch permits an unauthenticated single-file analysis without a panel ID. Production startup rejects that switch.

## Test scoring without Gemini

Start a local service with a private service token. Leave the worker off if testing this calculation in isolation. From the backend root, with the virtual environment active, run this Python example. The input is synthetic and no inspection is saved.

```python
import os
import httpx
from dotenv import load_dotenv

load_dotenv(".env")
reading = {
    "id": "front:0",
    "panelId": "front",
    "field": "mrp",
    "text": "INR 100",
    "outcome": "passed",
    "box": {"x": 150, "y": 200, "width": 180, "height": 65},
}
body = {"panels": [{"panelId": "front", "state": "complete", "observations": [reading]}]}
response = httpx.post(
    "http://127.0.0.1:8000/api/v1/assessment",
    headers={"X-Rounds-Service": os.environ["ROUNDS_SERVICE_TOKEN"]},
    json=body,
    timeout=15,
)
response.raise_for_status()
result = response.json()
assert result["version"] == "rounds-1"
assert len(result["fields"]) == 9
assert result["counts"]["passed"] == 1
assert result["provisional"] is True
print(result["verdict"], result["score"])
```

For this input, six categories default to applicable. Only the price passes, so the rounded score is 17 and the verdict is `needs_review`. Missing readings do not produce eight violations.

## Single-panel results

The analyzer reads the encoded image, enforces byte and pixel limits, validates its actual format and applies EXIF orientation before inference. The normalized `panel` includes `panelId`, `state`, `width`, `height`, `model`, `observations`, `productName` and `manufacturer`. Observation fields include an ID, source panel ID, canonical field, original text, outcome and a nullable box.

The compatibility response keeps `detections`, `product_name`, `manufacturer`, `filename`, `request_id` and `assessment`. Use `real_width` and `real_height` for oriented pixel dimensions. The legacy `original_width` and `original_height` are both 1000 and describe the coordinate reference. An empty `image_url` does not identify permanent storage.

## Hosted panel calls

The queue consumer provides `inspectionId` and `id` as UUIDs and a short-lived `url`. The required HTTPS host derives from `SUPABASE_PROJECT_REF`. The path binds `S3_BUCKET`, the inspection UUID and the panel UUID. The request must include a signature, and redirects are disabled. The server reads at most the configured number of bytes. Never accept an arbitrary user-supplied image URL in this flow.

A valid job request can return HTTP 200 with `state: failed`. Inspect the panel state and `retryable` flag. The caller owns the lease, retry decision and final persistence. Send the full set of current panels to the assessment route, including successful results from prior attempts.

## Diagnosing failures

| Signal | Check |
| --- | --- |
| 400 or 422 | Missing image, malformed request, invalid IDs, unapproved evidence location or invalid review shape |
| 401 | Service token mismatch or omitted header |
| 404 on the panel endpoint | Wrong worker profile |
| 413 or 415 | Encoded size, decoded dimensions, file type or failed decoding |
| 429, provider timeout or 5xx | Availability and quotas. Let bounded retry logic work before manual resubmission. |
| Health succeeds but scan fails | Check the actual model request, storage read, signed URL lifetime and job lease separately. |

Responses carry `X-Request-ID`. The analyzer also generates a request identifier in its JSON result. Record the timestamp, route and response status for troubleshooting without including the photo, signed URL or authorization headers.
