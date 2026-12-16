"""Run with python -m app.worker. The application API owns job state."""
from concurrent.futures import ThreadPoolExecutor
import logging
import os
from threading import Event, Thread
from uuid import uuid4

from fastapi import HTTPException
import httpx

from app.core.config import web_origin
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


class Worker:
    """An event is only a hint. The web API holds all durable queue state."""

    def __init__(self, *, embedded=False):
        self.api = web_origin() + "/api/v2/jobs"
        self.token = os.environ["ROUNDS_SERVICE_TOKEN"]
        if not self.token:
            raise ValueError("Set ROUNDS_WEB_ORIGIN and ROUNDS_SERVICE_TOKEN")
        self.sweep = int(os.getenv("ROUNDS_WORKER_SWEEP_SECONDS", "3600"))
        if not 5 <= self.sweep <= 86400:
            raise ValueError("ROUNDS_WORKER_SWEEP_SECONDS must be between 5 and 86400")
        # Single-container hosts share their memory budget with Next.js.
        self.concurrency = 1 if os.getenv("ROUNDS_SINGLE_CONTAINER") == "1" else 2
        self.embedded = embedded
        self.worker_id = str(uuid4())
        self.wake = Event()
        self.stopping = Event()
        self.thread = Thread(target=self.run, name="rounds-worker", daemon=True)

    def stop(self):
        self.stopping.set()
        self.wake.set()

    def claim_and_process(self, client, pool):
        headers = {"X-Rounds-Service": self.token}
        claim = client.post(self.api + "/claim", headers=headers, json={"workerId": self.worker_id})
        claim.raise_for_status()
        payload = claim.json()
        job = payload["job"]
        if job is None:
            due = payload.get("nextCheckSeconds")
            return None if due is None else max(1, min(self.sweep, int(due)))
        results = list(pool.map(lambda panel: process(client, panel), job["panels"]))
        panels = {panel["panelId"]: panel for panel in job["previous"]}
        panels.update({panel["panelId"]: panel for panel in results})
        assessment = assess(list(panels.values()), job["applicability"], job["reviews"])
        done = client.post(self.api + "/" + job["id"] + "/finish", headers=headers, json={
            "leaseToken": job["leaseToken"], "panels": results, "assessment": assessment})
        if done.status_code == 409:
            log.info("Job lease elapsed job_id=%s", job["id"])
        else:
            done.raise_for_status()
        return 0  # Drain the queue and discover any scheduled retries immediately.

    def run(self):
        logging.getLogger("httpx").setLevel(logging.WARNING)  # Do not log signed URLs.
        with httpx.Client(timeout=30) as client, ThreadPoolExecutor(max_workers=self.concurrency) as pool:
            self.drain(client, pool)

    def drain(self, client, pool):
        idle, backoff = 2, 5
        while True:
            # Clear before claiming. A notification during the request must survive
            # until wait(), even if the request returns an empty snapshot.
            self.wake.clear()
            if self.stopping.is_set():
                return
            try:
                delay = self.claim_and_process(client, pool)
                backoff = 5
                if delay is None:
                    delay = self.sweep if self.embedded else min(idle, self.sweep)
                    idle = min(idle * 2, self.sweep)
                else:
                    idle = 2
                    if not self.embedded:
                        delay = min(delay, 60, self.sweep)
            except Exception as exc:
                # A broken panel/response must not kill the consumer or expose a URL.
                log.warning("Worker attempt failed (%s), retrying in %ds", type(exc).__name__, backoff)
                delay = backoff
                backoff = min(backoff * 2, self.sweep)
            if delay:
                self.wake.wait(delay)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    Worker().run()
