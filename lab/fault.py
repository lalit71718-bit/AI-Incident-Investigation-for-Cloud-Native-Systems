"""Injects one known fault into the running test shop, waits until it is over, and records its real start and end. Standard library only.

    python lab/fault.py errors payment-service --share 0.5 --seconds 60
    python lab/fault.py --list

Needs the shop started with compose.faults.yaml. Only the faults below exist and only the containers of the test shop can be chosen; nothing
from the command line is run as a command. The record goes to lab/truth.jsonl, which AEGIS never receives: a benchmark compares against it."""
import argparse
import contextlib
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
TRUTH = HERE / "truth.jsonl"
SERVICES = ("api-gateway", "order-service", "inventory-service", "payment-service")
MAX_SECONDS = 120
FAULTS = {  # name: (what happens, which services)
    "slow": ("answers a share of the requests later (--share, --ms)", SERVICES),
    "errors": ("fails a share of the requests with an exception (--share)", SERVICES),
    "cpu": ("calculates in a loop, up to the container's limit of half a core", SERVICES),
    "memory": ("fills its memory up to 90% of the container's limit", SERVICES),
    "down": ("the container is stopped, then started again", SERVICES),
    "db-down": ("the shop's database stops answering, then goes on", ("inventory-service",)),
    "db-busy": ("other queries use all 5 database connections (--ms each)", ("inventory-service",)),
    "two": ("payment-service fails, and separately the stock question at inventory-service is slow", ("payment-service",)),
}


def compose(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    env = {"AEGIS_CONNECTION_KEY": "not-needed-here", **os.environ}
    r = subprocess.run(["docker", "compose", "-f", str(HERE / "compose.yaml"), "-f", str(HERE / "compose.faults.yaml"), *args], env=env, capture_output=True, text=True, timeout=60)
    if check and r.returncode:
        raise RuntimeError((r.stderr or r.stdout).strip()[-500:])
    return r


def tell(service: str, **order) -> None:
    compose("exec", "-T", service, "python", "faults.py", json.dumps(order))


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


@contextlib.contextmanager
def inject(name: str, service: str | None = None, share: float = 1.0, ms: int = 500, seconds: int = 30):
    """The fault is active inside the `with` block, at most `seconds` long. The shop is normal again afterwards, whatever happens."""
    if name not in FAULTS:
        raise ValueError(f"unknown fault: {name}")
    service = service or FAULTS[name][1][0]
    if service not in FAULTS[name][1]:
        raise ValueError(f"{name} is not possible for {service}")
    if not 1 <= seconds <= MAX_SECONDS:
        raise ValueError(f"seconds must be between 1 and {MAX_SECONDS}")
    tell("inventory-service", stop=True)  # also shows whether the shop was started with faults
    back = {"down": ("start", service), "db-down": ("unpause", "stock-db")}.get(name)
    guard = None
    try:
        if back:  # a separate process brings the container back even if this one is killed
            guard = subprocess.Popen([sys.executable, __file__, "--bring-back", name, service, str(seconds + 5)], start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            began = now()
            compose(*({"down": ("stop", "-t", "3", service), "db-down": ("pause", "stock-db")}[name]))
        elif name == "two":
            began = now()
            tell("payment-service", kind="errors", share=share, seconds=seconds)
            tell("inventory-service", kind="slow", route="/stock", ms=ms, seconds=seconds)
        else:
            began = now()
            tell(service, kind=name, seconds=seconds, **({"share": 0.9} if name == "memory" else {"share": share, "ms": ms}))
        yield
    finally:
        if back:
            compose(*back, check=False)
            guard.kill()
            guard.wait()
        else:
            for s in {service, "inventory-service"}:
                tell(s, stop=True)
        with contextlib.suppress(UnboundLocalError):
            record = {"fault": name, "service": service, "share": share, "ms": ms, "start": began, "end": now()}
            with TRUTH.open("a", encoding="utf-8") as f:
                f.write(json.dumps(record) + "\n")


def main() -> None:
    if sys.argv[1:2] == ["--bring-back"]:
        name, service, wait = sys.argv[2], sys.argv[3], min(float(sys.argv[4]), MAX_SECONDS + 5)
        time.sleep(wait)
        compose(*({"down": ("start", service), "db-down": ("unpause", "stock-db")}[name]), check=False)
        return
    p = argparse.ArgumentParser(description="Injects one known fault into the test shop.")
    p.add_argument("fault", nargs="?", choices=FAULTS)
    p.add_argument("service", nargs="?", choices=SERVICES)
    p.add_argument("--share", type=float, default=1.0)
    p.add_argument("--ms", type=int, default=500)
    p.add_argument("--seconds", type=int, default=30)
    p.add_argument("--list", action="store_true")
    a = p.parse_args()
    if a.list or not a.fault:
        for n, (what, where) in FAULTS.items():
            print(f"{n:9} {what}  [{', '.join(where)}]")
        return
    try:
        with inject(a.fault, a.service, a.share, a.ms, a.seconds):
            print(f"{a.fault} is active for {a.seconds} seconds")
            time.sleep(a.seconds)
    except (ValueError, RuntimeError) as e:
        sys.exit(str(e))
    print("The shop is normal again. Real times:", TRUTH.read_text(encoding="utf-8").splitlines()[-1])


if __name__ == "__main__":
    main()
