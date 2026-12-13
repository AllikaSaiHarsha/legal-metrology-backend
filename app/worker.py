"""Run with python -m app.worker. The application API owns job state."""
from concurrent.futures import ThreadPoolExecutor
import logging
import os
import time
from uuid import uuid4

from fastapi import HTTPException
import httpx

from app.services.assessment import assess
from app.services.panel import analyze_panel, MAX_BYTES

log = logging.getLogger("rounds.worker")


def read_evidence(client, uri):
    contents = bytearray()
    with client.stream("GET", uri) as response:
        response.raise_for_status()
        for chunk in response.iter_bytes():
            contents.extend(chunk)
            if len(contents) > MAX_BYTES:
                raise HTTPException(413, "Evidence exceeds the upload limit")
    return bytes(contents)


def process(client, panel):
    try:
        result = analyze_panel(read_evidence(client, panel["url"]), panel["id"])
    except HTTPException as error:
        return {"panelId": panel["id"], "state": "failed", "observations": [],
                "retryable": error.status_code in (429, 500, 502, 503, 504),
                "error": "Evidence cannot be analyzed" if error.status_code < 429 else "Analysis unavailable"}
    except (httpx.HTTPError, OSError):
        return {"panelId": panel["id"], "state": "failed", "observations": [],
                "retryable": True, "error": "Evidence unavailable"}
    return result


def main():
    logging.basicConfig(level=logging.INFO)
    api = os.environ["ROUNDS_WEB_ORIGIN"].rstrip("/") + "/api/v2/jobs"
    token = os.environ["ROUNDS_SERVICE_TOKEN"]
    worker_id = str(uuid4())
    headers = {"X-Rounds-Service": token}
    with httpx.Client(timeout=30) as client, ThreadPoolExecutor(max_workers=2) as pool:
        while True:
            try:
                claim = client.post(api + "/claim", headers=headers, json={"workerId": worker_id})
                claim.raise_for_status()
                job = claim.json().get("job")
                if job is None:
                    time.sleep(2)
                    continue
                results = list(pool.map(lambda panel: process(client, panel), job["panels"]))
                panels = {panel["panelId"]: panel for panel in job["previous"]}
                panels.update({panel["panelId"]: panel for panel in results})
                assessment = assess(list(panels.values()), job["applicability"], job["reviews"])
                done = client.post(api + "/" + job["id"] + "/finish", headers=headers, json={
                    "leaseToken": job["leaseToken"], "panels": results, "assessment": assessment})
                if done.status_code == 409:
                    log.info("Job lease elapsed job_id=%s", job["id"])
                else:
                    done.raise_for_status()
            except (httpx.HTTPError, ValueError, KeyError):
                log.warning("Worker request failed; retrying")
                time.sleep(5)


if __name__ == "__main__":
    main()
