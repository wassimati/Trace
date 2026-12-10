"""Minimal process supervisor for the staging image (combined and multi-queue worker modes).

    python supervise.py [--wait-port PORT] CMD [ARGS...] :: CMD [ARGS...] :: ...

Why Python and not sh: POSIX sh cannot wait for "whichever child exits first" (`wait -n` is a
bash extension) and `kill -0` cannot tell a dead, unreaped child from a live one, so a shell
loop would either miss a crashed worker or poll /proc. Python is already in the image; this
file uses the standard library only and costs one small extra process (measured in
docs/infrastructure/staging-image.md).

Behaviour:
* children start in their own process groups, so a terminal Ctrl+C reaches them once (via
  this supervisor) and uvicorn does not see a second signal as "force exit";
* SIGTERM/SIGINT are forwarded as SIGTERM to every child. uvicorn drains requests, a worker
  finishes its current job. After TRACE_STOP_GRACE_S (default 50) the rest get SIGKILL; a
  killed worker's job is recovered by the lease reaper (attempt + 1). A second signal kills
  at once. Exit 0 when every child stopped cleanly (exit 0, or death by the forwarded
  SIGTERM, which uvicorn re-raises after its graceful shutdown), else 1;
* staggered start: with --wait-port, the first command (uvicorn) starts alone and the others
  start once 127.0.0.1:PORT accepts connections (at most TRACE_START_TIMEOUT_S, default 300,
  else fail). On a 0.1-CPU instance the processes otherwise share the CPU while importing and
  the API answers much later (measured in the doc above);
* fail fast: if any child exits while no stop was requested, whatever the code, the others are
  stopped the same way and the supervisor exits non-zero, so the platform restarts the whole
  container. An API without workers (jobs queued forever) or workers without an API is never
  left running;
* as PID 1 it reaps every child, including orphans.

Logs are one JSON object per line on stderr, like the workers.
"""

from __future__ import annotations

import contextlib
import json
import math
import os
import signal
import socket
import sys
import time

SEPARATOR = "::"


def _log(event: str, **fields: object) -> None:
    line = json.dumps({"event": f"supervisor.{event}", **fields}, sort_keys=True)
    print(line, file=sys.stderr, flush=True)


def parse(argv: list[str]) -> list[list[str]]:
    commands: list[list[str]] = [[]]
    for arg in argv:
        if arg == SEPARATOR:
            commands.append([])
        else:
            commands[-1].append(arg)
    commands = [c for c in commands if c]
    if not commands:
        raise SystemExit("supervise.py: no command given")
    return commands


def _exit_code(status: int) -> int:
    code = os.waitstatus_to_exitcode(status)
    return code if code >= 0 else 128 - code  # killed by signal N -> 128 + N


class Supervisor:
    def __init__(
        self,
        commands: list[list[str]],
        grace_s: float,
        *,
        wait_port: int | None = None,
        start_timeout_s: float = 300,
    ) -> None:
        self.commands = commands
        self.grace_s = grace_s
        self.wait_port = wait_port
        self.start_timeout_s = start_timeout_s
        self.children: dict[int, str] = {}
        self.stopping = False
        self.failed = False
        self.started = time.monotonic()

    def _signal_all(self, sig: signal.Signals) -> None:
        for pid in list(self.children):
            with contextlib.suppress(ProcessLookupError):
                os.kill(pid, sig)

    def stop(self, reason: str) -> None:
        if self.stopping:
            return
        self.stopping = True
        children = sorted(self.children.values())
        _log("stopping", reason=reason, grace_s=self.grace_s, children=children)
        self._signal_all(signal.SIGTERM)
        signal.alarm(max(1, math.ceil(self.grace_s)))

    def _on_signal(self, signum: int, _frame: object) -> None:
        if self.stopping:
            _log("second_signal_kill", signal=signum, children=sorted(self.children.values()))
            self._signal_all(signal.SIGKILL)
            return
        self.stop(f"signal {signal.Signals(signum).name}")

    def _on_alarm(self, _signum: int, _frame: object) -> None:
        _log("grace_expired_kill", children=sorted(self.children.values()))
        self._signal_all(signal.SIGKILL)

    def _spawn(self, argv: list[str]) -> None:
        pid = os.posix_spawnp(argv[0], argv, os.environ, setpgroup=0)
        self.children[pid] = " ".join(argv)
        _log("started", pid=pid, command=self.children[pid])

    def _reaped(self, pid: int, status: int) -> None:
        name = self.children.pop(pid, None)
        if name is None:
            return  # an adopted orphan (PID 1 duty)
        code = _exit_code(status)
        _log("exited", pid=pid, command=name, code=code)
        # uvicorn re-raises the SIGTERM it handled after a graceful shutdown (exit 143): once we
        # asked children to stop, death by SIGTERM/SIGINT is a clean stop, not a failure.
        if code not in (0, 128 + signal.SIGTERM, 128 + signal.SIGINT):
            self.failed = True
        if not self.stopping:
            self.failed = True
            uptime = round(time.monotonic() - self.started, 1)
            _log("unexpected_exit", command=name, code=code, uptime_s=uptime)
            self.stop(f"child exited: {name}")

    def _await_port(self, port: int) -> None:
        deadline = time.monotonic() + self.start_timeout_s
        while not self.stopping:
            with contextlib.suppress(ChildProcessError):
                pid, status = os.waitpid(-1, os.WNOHANG)
                if pid:
                    self._reaped(pid, status)
                    continue
            try:
                socket.create_connection(("127.0.0.1", port), timeout=1).close()
            except OSError:
                if time.monotonic() > deadline:
                    self.failed = True
                    self.stop(f"port {port} not open after {self.start_timeout_s:g} s")
                    return
                time.sleep(0.5)
                continue
            _log("port_open", port=port, after_s=round(time.monotonic() - self.started, 1))
            return

    def run(self) -> int:
        signal.signal(signal.SIGTERM, self._on_signal)
        signal.signal(signal.SIGINT, self._on_signal)
        signal.signal(signal.SIGALRM, self._on_alarm)
        first, rest = self.commands[0], self.commands[1:]
        self._spawn(first)
        if self.wait_port is not None and rest:
            self._await_port(self.wait_port)
        for argv in rest:
            if self.stopping:
                break
            self._spawn(argv)
        while self.children:
            try:
                pid, status = os.waitpid(-1, 0)
            except ChildProcessError:
                break
            self._reaped(pid, status)
        signal.alarm(0)
        code = 1 if self.failed else 0
        _log("stopped", code=code)
        return code


def main(argv: list[str]) -> int:
    grace = float(os.environ.get("TRACE_STOP_GRACE_S", "50"))
    start_timeout = float(os.environ.get("TRACE_START_TIMEOUT_S", "300"))
    if not (0 < grace <= 3600 and 0 < start_timeout <= 3600):
        raise SystemExit("supervise.py: TRACE_STOP_GRACE_S/TRACE_START_TIMEOUT_S in (0, 3600]")
    wait_port = None
    if argv[:1] == ["--wait-port"]:
        wait_port, argv = int(argv[1]), argv[2:]
    return Supervisor(parse(argv), grace, wait_port=wait_port, start_timeout_s=start_timeout).run()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
