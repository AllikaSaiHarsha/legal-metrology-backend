# LegalMetrics Vision Service · Rounds

See [Vercel queue processing](docs/rounds-worker.md#vercel-queue-processing) for the hosted FastAPI profile and how it differs from the Render worker.

This FastAPI service uses Google Gemini to read package declarations and find their position in the source image. The assessment normalizes observations across photos, preserves conflicting readings for review and produces the scorecard used by the web and mobile clients.

The API serves health and OpenAPI documentation, the compatibility single-photo analyzer and the shared assessment endpoint. The separate worker receives authenticated job leases from the application, reads authorized photos, runs inference and submits its results. The application stores records and report revisions in PostgreSQL.

- [API, worker and configuration](docs/rounds-worker.md)
- [Web dashboard](https://github.com/AllikaSaiHarsha/legal-metrology-web)
- [Field app](https://github.com/AllikaSaiHarsha/legal-metrology-app)

Run `python -m pytest -q` for the mocked assessment and endpoint checks.
