# Rounds vision API and worker

Install the requirements in an isolated environment. Set your Gemini configuration, the origin of the web application, and the service token shared with Next.js. Run `python -m uvicorn app.main:app --port 8000` for the API and `python -m app.worker` as a separate process. The worker claims via the application API, which transactionally leases jobs in PostgreSQL and supplies short-lived evidence URLs. The worker requires no database credentials.

Use `ROUNDS_MAX_IMAGE_BYTES` and `ROUNDS_MAX_IMAGE_PIXELS` to adjust evidence limits. JPEG, PNG and WebP are decoded and validated before model inference. Orientation is normalized for inference. Assessments retain raw text, source panels, model information, box coordinates and unresolved readings. In the legacy response, original_width and original_height identify the historical normalized canvas. Use real_width and real_height for source dimensions.

The single-panel endpoint retains the documented route and response fields. Legacy callers must use the authenticated application flow for private evidence. A development instance may opt into anonymous standalone analysis with `ROUNDS_LEGACY_ANALYZE=1`. Keep this setting disabled on shared or production instances.

Run `python -m pytest -q` and `python -m flake8 app tests --jobs 1 --select=E9,F63,F7,F82`. Model-independent tests use synthetic detections.
