"""Fills the saved evidence of the test company Rival Ltd with real investigations until AEGIS reports the wanted level.
Usage: python harness/browser/fill.py DATABASE_URL API_URL WEB_URL SEED.json notice|strong-warning|full"""
import json
import sys

import httpx
import psycopg

db, api, web, seed, want = sys.argv[1:6]
seed = json.load(open(seed))
c = httpx.Client(base_url=api, headers={"origin": web}, cookies={"aegis_session": seed["sessions"]["rival"]}, timeout=60, trust_env=False)
ORDER = ["ok", "notice", "strong-warning", "full"]
with psycopg.connect(db, autocommit=True) as conn:
    for n in range(400):
        now = c.get("/api/telemetry/snapshots").json()
        if ORDER.index(now["level"]) >= ORDER.index(want):
            break
        conn.execute("DELETE FROM run_quota")  # the hourly limit has its own tests
        r = c.post("/api/investigate", json={"incidentId": seed["ids"]["theirs"]})
        assert r.status_code == 200, r.text[:300]
assert now["level"] == want, now
print(f"{n} more investigations: {now}")
