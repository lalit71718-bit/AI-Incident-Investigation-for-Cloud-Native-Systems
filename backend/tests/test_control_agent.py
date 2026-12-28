"""The agent of the test shop (lab/control.py): what it refuses. Docker is replaced; the live demo uses the real one."""
import sys
import threading
import uuid
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "lab"))
import control  # noqa: E402

TOKEN = "k" * 32


@pytest.fixture()
def agent(monkeypatch):
    """Docker answers for one container per service. Every command is recorded."""
    commands, state = [], {"n": 0}

    def docker(*args, seconds=30):
        commands.append(args)
        if args[0] == "ps":
            return "c-" + args[-1].split("=")[-1] + "\n"
        if args[0] == "inspect":
            return f'[{{"State": {{"Status": "running", "Health": {{"Status": "healthy"}}, "StartedAt": "t{state["n"]}"}}}}]'
        state["n"] += 1
        return ""

    monkeypatch.setattr(control, "docker", docker)
    s = control.server(TOKEN, control.Shop(), 0)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    with httpx.Client(base_url=f"http://127.0.0.1:{s.server_port}", headers={"authorization": f"Bearer {TOKEN}"}, trust_env=False) as c:
        c.commands, c.address = commands, s.server_address
        yield c
    s.shutdown()
    s.server_close()


def order(**k):
    return {"operation": "restart", "service": "payment-service", "run": str(uuid.uuid4())} | k


def test_a_restart_and_the_same_run_again(agent):
    o = order()
    r = agent.post("/run", json=o)
    assert r.status_code == 200 and r.json() == {"operation": "restart", "service": "payment-service", "state": "running", "startedBefore": "t0", "startedAfter": "t1"}
    assert agent.post("/run", json=o).json() == r.json() and [c for c in agent.commands if c[0] == "restart"] == [("restart", "--time", "5", "c-payment-service")]
    assert agent.post("/run", json=o | {"service": "api-gateway"}).status_code == 409
    assert agent.address[0] == "127.0.0.1"


@pytest.mark.parametrize("bad", [{"operation": "stop"}, {"operation": "exec"}, {"service": "postgres"}, {"service": "payment-service; rm -rf /"}, {"service": "--all"}, {"service": "../x"}, {"run": "1"}, {"run": "x" * 36}, {"command": "ls"}, {"service": ["payment-service"]}, {"service": None}])
def test_anything_else_reaches_no_command(agent, bad):
    assert agent.post("/run", json=order(**bad)).status_code == 400 and agent.commands == []


def test_the_token(agent):
    for h in ({}, {"authorization": "Bearer x"}, {"authorization": TOKEN}, {"authorization": f"Bearer {TOKEN}x"}):
        for call in (lambda: httpx.get(agent.base_url.join("/status"), headers=h, trust_env=False), lambda: httpx.post(agent.base_url.join("/run"), json=order(), headers=h, trust_env=False)):
            assert call().status_code == 401
    assert agent.commands == []
    with pytest.raises(SystemExit):
        control.server("short", control.Shop(), 0)


def test_broken_orders(agent):
    for body in (b"", b"{", b"[]", b"1", b"x" * 2000):
        assert agent.post("/run", content=body).status_code == 400
    assert agent.get("/etc/passwd").status_code == 404 and agent.post("/status", json={}).status_code == 404 and agent.commands == []


def test_a_docker_error_tells_no_details(agent, monkeypatch):
    def broken(*_, **__):
        raise RuntimeError("secret path /var/run")
    monkeypatch.setattr(control, "docker", broken)
    r = agent.post("/run", json=order())
    assert r.status_code == 500 and "secret" not in r.text and r.json()["attempted"]
    assert agent.get("/status").status_code == 500


def test_only_the_fixed_docker_commands():
    text = Path(control.__file__).read_text(encoding="utf8")
    assert text.count("subprocess.run(") == 1 and "shell=" not in text and text.count("docker(\"") == 3 and "os.system" not in text
