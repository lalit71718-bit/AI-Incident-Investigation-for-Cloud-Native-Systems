"""What both benchmark runners need: a company in AEGIS, an incident report, two investigations of it, and the eight checks. Needs httpx."""
import secrets
import time

import httpx
from proof import check
from score import score


class Company:
    """A new company with its own owner and one telemetry connection, made through the normal API."""

    def __init__(self, api: str, n: int, environment: str):
        self.web = httpx.Client(base_url=api, trust_env=False, timeout=60, headers={"x-forwarded-for": f"10.9.{n // 250}.{n % 250 + 1}"})
        tag, self.environment = secrets.token_hex(4), environment
        self.call("/api/auth/signup", {"name": "Benchmark", "email": f"bench-{tag}@example.com", "password": secrets.token_urlsafe(16)})
        self.org = self.call("/api/orgs", {"name": f"Benchmark {tag}"})["org"]["id"]
        self.key = self.call("/api/telemetry/connections", {"name": "benchmark", "environment": environment, "source": "synthetic"})["key"]

    def call(self, path: str, body: dict | None = None):
        r = self.web.get(path) if body is None else self.web.post(path, json=body)
        if r.status_code >= 300:
            raise RuntimeError(f"AEGIS answered {r.status_code} for {path}: {r.text[:300]}")
        return r.json()

    def judge(self, db: str, start: str, end: str, want: dict, interval_s: float) -> dict:
        """Reports the incident, investigates it twice and compares. AEGIS is told only the time and the environment."""
        iid = self.call("/api/incidents", {"title": "Problem in the shop", "alerts": "Please check this time.", "telemetryScope": {"start": start, "end": end, "environment": self.environment, "source": "synthetic"}})["incident"]["id"]
        t = time.perf_counter()
        first = self.call("/api/investigate", {"incidentId": iid})
        seconds = time.perf_counter() - t
        second = self.call("/api/investigate", {"incidentId": iid})
        shot = self.call(f"/api/incidents/{iid}/runs/{first['investigationId']}")["snapshot"]
        c = shot["content"]
        assert c["result"]["analysis"] == first["analysis"], "what is shown is not what was saved"
        same = all(first[k] == second[k] for k in ("analysis", "hypotheses"))
        return {"incident": iid, "engine": c["engine"], "scoringSha256": c["scoringSha256"], "settingsSha256": c["settingsSha256"], "records": c["scope"]["records"], "seconds": round(seconds, 3), "snapshotSha256": shot["sha256"],
                "confidence": [[x["service"], x["failure"], x.get("confidence")] for p in first["analysis"]["problems"] for x in p["causes"][:1]],
                "checks": score(want, first["analysis"], check(db, c, shot["sha256"], self.org), same, interval_s)}
