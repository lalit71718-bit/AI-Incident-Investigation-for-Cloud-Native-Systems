"""The software cycle of the test shop: a Git repository, a pipeline (test, build, deploy), and the message to AEGIS that a new version is live. Standard library only.

    python lab/pipeline.py start            makes the repository with version 1.0.0, if it is not there, and builds it
    python lab/pipeline.py release          a developer pushes version 1.1.0. All its tests pass, but it breaks every UPI payment
    python lab/pipeline.py undo             the developer takes the newest version back by hand, without AEGIS
    python lab/pipeline.py log              the history in Git

Everything is in lab/.shop, which the Git repository of AEGIS ignores: `payment.git` is the Git server, `work` the folder of a developer, `build` the folder of the pipeline.
AEGIS never runs this program. It asks the agent (control.py) to take one commit back, and only after a person approved it."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
HOME = Path(os.environ.get("AEGIS_SHOP_REPOSITORY") or HERE / ".shop")
SERVER, WORK, BUILD = HOME / "payment.git", HOME / "work", HOME / "build"
SERVICE, PROJECT, IMAGE = "payment-service", "aegis-lab", "aegis-lab-payment"
FILES = [x for f in ("compose.yaml", "compose.faults.yaml", "compose.remediation.yaml", "compose.release.yaml") for x in ("-f", str(HERE / f))]
SHA = re.compile(r"[0-9a-f]{40}")
PEOPLE = {"developer": ("Ravi Developer", "ravi@shop.example"), "aegis": ("AEGIS", "aegis@shop.example")}
MAX_DIFF = 3000


class Stopped(Exception):
    """A stage of the pipeline failed. The text is for people. `touched`: the running service may have changed."""

    def __init__(self, message: str, touched: bool = False):
        super().__init__(message)
        self.touched = touched


def run(*args: str, cwd: Path | None = None, seconds: int = 60, env: dict | None = None) -> str:
    r = subprocess.run(args, cwd=cwd, capture_output=True, text=True, timeout=seconds, stdin=subprocess.DEVNULL, env={**os.environ, **(env or {})})
    if r.returncode:
        raise Stopped((r.stderr or r.stdout).strip()[-600:])
    return r.stdout.strip()


def git(*args: str, cwd: Path | None = None, who: str = "developer") -> str:
    name, mail = PEOPLE[who]
    return run("git", "-c", f"user.name={name}", "-c", f"user.email={mail}", "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", *args, cwd=cwd or WORK)


# ---------- the repository ----------

def start() -> None:
    """The Git server and the first version. Does nothing when they exist."""
    if SERVER.exists():
        return
    HOME.mkdir(parents=True, exist_ok=True)
    run("git", "init", "--bare", "--initial-branch=main", str(SERVER))
    run("git", "clone", "--quiet", str(SERVER), str(WORK))
    git("checkout", "-B", "main")
    _copy("v1.0.0")
    git("add", "-A")
    git("commit", "-m", "Payment service 1.0.0")
    git("push", "--quiet", "origin", "main")
    run("git", "clone", "--quiet", str(SERVER), str(BUILD))


def _copy(version: str) -> None:
    # copyfile gives the files a new time. With their old time, Git can overlook a change of the same length.
    shutil.copytree(HERE / "release" / version, WORK, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__"), copy_function=shutil.copyfile)


def push_release() -> str:
    """What a developer does: change the code, commit, push."""
    git("fetch", "--quiet", "origin")
    git("checkout", "--quiet", "-B", "main", "origin/main")
    _copy("v1.1.0")
    git("read-tree", "--empty")  # Git reads every file again. By size and time alone it can overlook that 1.0.0 became 1.1.0
    git("add", "-A")
    if not git("status", "--porcelain"):
        raise Stopped("Version 1.1.0 is on main already. Take it back first, in AEGIS or by hand: python lab/pipeline.py undo")
    git("commit", "-m", "Print the bank name on the receipt")
    git("push", "--quiet", "origin", "main")
    return git("rev-parse", "HEAD")


def history() -> str:
    return git("log", "--graph", "--date=format:%H:%M:%S", "--format=%h %ad %an: %s", "origin/main", cwd=_fetched())


def _fetched() -> Path:
    git("fetch", "--quiet", "origin", cwd=BUILD)
    return BUILD


# ---------- the pipeline ----------

def _deployed() -> dict | None:
    """What really runs: the labels that the pipeline gave to the image of the running container."""
    ids = run("docker", "ps", "-q", "--filter", f"label=com.docker.compose.project={PROJECT}", "--filter", f"label=com.docker.compose.service={SERVICE}").split()
    if len(ids) != 1:
        return None
    c = json.loads(run("docker", "inspect", ids[0]))[0]
    labels = c["Config"]["Labels"] or {}
    return {"commit": labels.get("shop.commit"), "version": labels.get("shop.version"), "startedAt": c["State"]["StartedAt"], "health": (c["State"].get("Health") or {}).get("Status"), "image": c["Config"]["Image"]}


def deployed() -> dict | None:
    try:
        d = _deployed()
    except (Stopped, subprocess.TimeoutExpired, KeyError, ValueError):
        return None
    return d if d and d["commit"] else None


def check(commit: str) -> str:
    """Checkout and tests of one commit. Returns its version."""
    if not SHA.fullmatch(commit):
        raise Stopped("This is not a commit.")
    git("checkout", "--quiet", "--detach", commit, cwd=_fetched())
    git("clean", "-fdq", cwd=BUILD)
    version = (BUILD / "VERSION").read_text(encoding="utf8").strip()
    say("test", f"version {version}, commit {commit[:7]}")
    try:
        out = subprocess.run([sys.executable, "-B", "-m", "unittest", "-v"], cwd=BUILD, capture_output=True, text=True, timeout=60)
    except subprocess.TimeoutExpired:
        raise Stopped("The tests did not end.") from None
    if out.returncode:
        raise Stopped(f"The tests failed, so nothing was built: {out.stderr.strip()[-300:]}")
    done("test", " ".join(re.findall(r"Ran \d+ tests?", out.stderr)[-1:]) + ", all passed")
    return version


def build(commit: str) -> tuple[str, str]:
    """Tests and image of one commit. Returns the image and the version."""
    version = check(commit)
    image = f"{IMAGE}:{commit[:12]}"
    say("build", image)
    run("docker", "build", "--quiet", "-t", image, "--label", f"shop.commit={commit}", "--label", f"shop.version={version}", ".", cwd=BUILD, seconds=180)
    done("build", "the image is ready")
    return image, version


def deploy(image: str) -> dict:
    say("deploy", f"{SERVICE} gets the new image")
    env = {"PAYMENT_IMAGE": image, "AEGIS_CONNECTION_KEY": os.environ.get("AEGIS_CONNECTION_KEY", "not-needed-here")}
    run("docker", "compose", *FILES, "up", "-d", "--no-deps", "--no-build", SERVICE, seconds=120, env=env)
    until = time.monotonic() + 60
    while time.monotonic() < until:
        now = _deployed()
        if now and now["image"] == image and now["health"] == "healthy":
            done("deploy", f"version {now['version']} is live since {now['startedAt'][11:19]} UTC")
            return now
        time.sleep(0.5)
    raise Stopped("The new version did not become healthy.", touched=True)


def pipeline(commit: str, why: str = "") -> dict:
    """Test, build, deploy, and tell AEGIS. A failed stage stops everything after it, so a version that fails its tests never reaches customers."""
    before = deployed()
    image, version = build(commit)
    now = deploy(image)
    tell(commit, version, before, now["startedAt"], why)
    return {"commit": commit, "version": version, "startedAfter": now["startedAt"], "startedBefore": before["startedAt"] if before else None}


def changed(old: str | None, new: str) -> tuple[list[str], str]:
    """The files and the changed lines between two versions, without the tests."""
    if not old or old == new:
        return [], ""
    names = git("diff", "--name-only", old, new, cwd=BUILD).split()
    text = git("diff", "--unified=2", "--no-color", old, new, "--", ".", ":(exclude)test_*", ":(exclude)VERSION", ":(exclude).github", cwd=BUILD)
    text = "\n".join(line for line in text.splitlines() if not line.startswith(("index ", "diff --git")))
    return names, text[:MAX_DIFF]


def tell(commit: str, version: str, before: dict | None, live_since: str, why: str = "") -> None:
    """One log record in the normal intake of AEGIS, with the same key as the telemetry. Any pipeline can send this. It uses names of the OpenTelemetry conventions where they exist."""
    key, address = os.environ.get("AEGIS_CONNECTION_KEY"), os.environ.get("AEGIS_URL", "http://127.0.0.1:8000")
    files, diff = changed((before or {}).get("commit"), commit)
    facts = {"event.name": "deployment", "service.version": version, "vcs.ref.head.revision": commit, "vcs.change.title": git("log", "-1", "--format=%s", commit, cwd=BUILD), 
             "vcs.change.files": ", ".join(files), "vcs.change.diff": diff, "deployment.reason": why}
    if before:
        facts |= {"service.version.previous": before["version"], "vcs.ref.base.revision": before["commit"]}
    t = datetime.fromisoformat(live_since[:19] + "+00:00")
    record = {"timeUnixNano": str(int(t.timestamp()) * 10**9 + int((live_since[20:29].rstrip("Z") or "0").ljust(9, "0"))), "severityNumber": 9, "severityText": "INFO",
              "body": {"stringValue": f"deployment: version {version} is live (commit {commit[:7]}: {facts['vcs.change.title']})"}, "attributes": [{"key": k, "value": {"stringValue": v}} for k, v in facts.items() if v]}
    resource = {"attributes": [{"key": "service.name", "value": {"stringValue": SERVICE}}, {"key": "deployment.environment.name", "value": {"stringValue": os.environ.get("LAB_ENVIRONMENT", "lab")}}]}
    say("tell AEGIS", f"version {version} is live")
    if not key:
        return done("tell AEGIS", "skipped: no connection key")
    ask = urllib.request.Request(f"{address}/api/otlp/v1/logs", json.dumps({"resourceLogs": [{"resource": resource, "scopeLogs": [{"scope": {"name": "pipeline"}, "logRecords": [record]}]}]}).encode(),
                                 {"content-type": "application/json", "authorization": f"Bearer {key}"})
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(ask, timeout=15) as r:
            done("tell AEGIS", "received" if r.status == 200 else f"answer {r.status}")
    except OSError as e:
        done("tell AEGIS", f"not received ({e}). The version is live all the same")


# ---------- taking a change back ----------

def take_back(commit: str, who: str = "aegis") -> dict:
    """A new commit that undoes one commit, then the normal pipeline. The history stays: nothing is deleted."""
    if not SHA.fullmatch(commit):
        raise Stopped("This is not a commit.")
    now = deployed()
    if not now or now["commit"] != commit:
        raise Stopped("Another version is live than the one that should be taken back.")
    git("fetch", "--quiet", "origin")
    if git("rev-parse", "origin/main") != commit:
        raise Stopped("main has newer commits. A person has to look at them first.")
    branch = f"{who}/take-back-{commit[:7]}"
    title = git("log", "-1", "--format=%s", commit)
    git("checkout", "--quiet", "-B", branch, "origin/main")
    try:
        git("revert", "--no-commit", commit)
    except Stopped:
        git("reset", "--hard", "--quiet", "origin/main")
        raise Stopped("Git could not take the change back by itself. A person has to do it.") from None
    said = "Approved by a person in AEGIS. The reason and the evidence are in the incident." if who == "aegis" else "Taken back by hand."
    git("commit", "-m", f'Take back "{title}"\n\nThis reverts commit {commit}.\n{said}', who=who)
    git("push", "--quiet", "--force", "origin", branch)
    new = git("rev-parse", "HEAD")
    say("git", f"branch {branch}, commit {new[:7]} takes back {commit[:7]}")
    check(new)  # the tests run on the branch first: main gets only what passed
    git("push", "--quiet", "origin", f"{new}:refs/heads/main")
    done("git", "tests passed, main has the new commit")
    try:
        return pipeline(new, f"takes back {commit[:7]}") | {"branch": branch, "takenBack": commit}
    except (Stopped, subprocess.TimeoutExpired) as e:  # main has the commit already
        raise Stopped(f"main has the new commit {new[:7]}, but it did not go live. {e if isinstance(e, Stopped) else 'A stage took too long.'}", touched=True) from None


# ---------- words on the screen ----------

def say(stage: str, what: str) -> None:
    print(f"{time.strftime('%H:%M:%S')}  [{stage:>10}]  {what}", flush=True)


def done(stage: str, what: str) -> None:
    print(f"{time.strftime('%H:%M:%S')}  [{stage:>10}]  OK: {what}", flush=True)


def main() -> None:
    what = sys.argv[1] if len(sys.argv) == 2 else ""
    try:
        if what == "start":
            start()
            image, _ = build(git("rev-parse", "origin/main", cwd=_fetched()))
            (HOME / "image").write_text(image, encoding="utf8")
        elif what == "release":
            start()
            commit = push_release()
            say("git", f"{PEOPLE['developer'][0]} pushed {commit[:7]}: {git('log', '-1', '--format=%s', commit)}")
            pipeline(commit)
        elif what == "log":
            print(history())
        elif what == "undo":
            now = deployed()
            if not now:
                raise Stopped("No version from this pipeline is running.")
            if now["commit"] in git("rev-list", "--max-parents=0", "origin/main", cwd=_fetched()).split():
                raise Stopped("The first version is running. There is nothing to take back.")
            take_back(now["commit"], who="developer")
        else:
            sys.exit(__doc__.split("\n\nEverything")[0])
    except Stopped as e:
        sys.exit(f"The pipeline stopped. {e}")


if __name__ == "__main__":
    main()
