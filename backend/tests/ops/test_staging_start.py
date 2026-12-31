"""Staging image entry point (ops/staging): mode guards of start.sh and the supervisor's
signal forwarding, fail-fast and grace behaviour. Runs real processes; POSIX only."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

STAGING = Path(__file__).resolve().parents[3] / "ops" / "staging"
START = STAGING / "start.sh"
SUPERVISOR = STAGING / "supervise.py"

pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX process semantics")

BASE_ENV = {"PATH": os.environ.get("PATH", "/usr/bin:/bin")}
DB = {"TRACE_DATABASE_URL": "postgresql+psycopg://unused"}


def start(**env: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["sh", str(START)], env={**BASE_ENV, **env}, capture_output=True, text=True, timeout=20
    )


@pytest.mark.parametrize(
    ("env", "message"),
    [
        ({"TRACE_PROCESS_MODE": "migrate"}, "needs TRACE_MIGRATION_DATABASE_URL"),
        ({"TRACE_PROCESS_MODE": "worker"}, "needs TRACE_DATABASE_URL"),
        ({"TRACE_PROCESS_MODE": "combined"}, "needs TRACE_DATABASE_URL"),
        ({"TRACE_PROCESS_MODE": "nope"}, "unknown TRACE_PROCESS_MODE"),
        (
            {**DB, "TRACE_PROCESS_MODE": "worker", "TRACE_WORKER_QUEUES": "cpu gpu"},
            "unknown queue 'gpu'",
        ),
        (
            {**DB, "TRACE_PROCESS_MODE": "combined", "TRACE_WORKER_QUEUES": "  "},
            "TRACE_WORKER_QUEUES is empty",
        ),
        ({"TRACE_DEV_AUTH": "True"}, "forbidden in production"),
        ({"TRACE_DEV_AUTH": "1", "TRACE_ENV": "production"}, "forbidden in production"),
    ],
)
def test_start_refuses_unsafe_or_incomplete_configuration(env, message):
    result = start(**env)
    assert result.returncode == 2, result
    assert message in result.stderr


def supervise(*commands: list[str], grace: str = "5") -> subprocess.Popen:
    argv = [sys.executable, str(SUPERVISOR)]
    for i, command in enumerate(commands):
        argv += ([] if i == 0 else ["::"]) + command
    env = {**BASE_ENV, "TRACE_STOP_GRACE_S": grace}
    return subprocess.Popen(argv, env=env, stderr=subprocess.PIPE, text=True)


PY = sys.executable
GRACEFUL = [
    PY,
    "-c",
    "import signal,sys,time; signal.signal(15, lambda *a: sys.exit(0)); time.sleep(60)",
]
STUBBORN = [PY, "-c", "import signal,time; signal.signal(15, signal.SIG_IGN); time.sleep(60)"]


def test_a_crashed_child_stops_the_others_and_fails_the_container():
    t = time.monotonic()
    proc = supervise(GRACEFUL, ["sh", "-c", "sleep 0.5; exit 3"])
    _, err = proc.communicate(timeout=20)
    assert proc.returncode == 1
    assert '"supervisor.unexpected_exit"' in err and '"code": 3' in err
    assert time.monotonic() - t < 10  # the graceful sibling stopped on SIGTERM, no grace wait


def test_a_clean_exit_while_running_is_still_unexpected():
    proc = supervise(GRACEFUL, ["true"])
    proc.communicate(timeout=20)
    assert proc.returncode == 1


def test_sigterm_is_forwarded_and_a_clean_stop_exits_zero():
    proc = supervise(GRACEFUL, GRACEFUL)
    time.sleep(1.0)
    proc.send_signal(signal.SIGTERM)
    _, err = proc.communicate(timeout=20)
    assert proc.returncode == 0, err
    assert err.count('"supervisor.exited"') == 2


def test_death_by_the_forwarded_sigterm_is_a_clean_stop():
    # uvicorn re-raises SIGTERM after its graceful shutdown; a default-action child does too
    proc = supervise(GRACEFUL, ["sleep", "60"])
    time.sleep(1.0)
    proc.send_signal(signal.SIGTERM)
    _, err = proc.communicate(timeout=20)
    assert proc.returncode == 0, err
    assert '"code": 143' in err


def test_a_child_ignoring_sigterm_is_killed_after_the_grace_period():
    proc = supervise(GRACEFUL, STUBBORN, grace="1")
    time.sleep(1.0)
    t = time.monotonic()
    proc.send_signal(signal.SIGTERM)
    _, err = proc.communicate(timeout=20)
    assert proc.returncode == 1
    assert '"supervisor.grace_expired_kill"' in err and '"code": 137' in err
    assert 0.9 < time.monotonic() - t < 8


def test_wait_port_starts_the_rest_only_once_the_first_command_listens(tmp_path):
    import socket

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    marker = tmp_path / "second-started"
    server = [
        PY,
        "-c",
        "import socket,sys,time; time.sleep(1.5);"
        " s=socket.create_server(('127.0.0.1', int(sys.argv[1]))); time.sleep(60)",
        str(port),
    ]
    second = ["sh", "-c", f"touch {marker}; exec sleep 60"]
    argv = [PY, str(SUPERVISOR), "--wait-port", str(port), *server, "::", *second]
    proc = subprocess.Popen(
        argv, env={**BASE_ENV, "TRACE_STOP_GRACE_S": "2"}, stderr=subprocess.PIPE, text=True
    )
    time.sleep(0.8)
    assert not marker.exists()  # the port is not open yet
    deadline = time.monotonic() + 15
    while not marker.exists() and time.monotonic() < deadline:
        time.sleep(0.1)
    assert marker.exists()
    proc.send_signal(signal.SIGTERM)
    _, err = proc.communicate(timeout=20)
    assert '"supervisor.port_open"' in err


def test_first_command_dying_before_its_port_opens_fails_fast():
    argv = [PY, str(SUPERVISOR), "--wait-port", "1", "sh", "-c", "exit 4", "::", "sleep", "60"]
    proc = subprocess.run(argv, env=BASE_ENV, capture_output=True, text=True, timeout=20)
    assert proc.returncode == 1
    assert '"code": 4' in proc.stderr and proc.stderr.count('"supervisor.started"') == 1
