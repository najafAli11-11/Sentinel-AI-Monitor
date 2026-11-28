"""Controller: engine subprocess, alert loop and approval gate (M5).

Headless only: it publishes state.json for the dashboard. Agents suggest; the
controller sends an action to the engine only after the approval flag exists.
"""

import json
import os
import queue
import subprocess
import threading
import time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path

from agents import anomaly_agent
from config import (ACTION_TIMEOUT_S, ALERT_CPU_PCT, RECOVERED_DISPLAY_S,
                    WINDOW_SIZE)
from orchestrator import investigate

APPROVE_FLAG = Path("run/approve.flag")
STATE_FILE = Path("state.json")
ENGINE = Path("engine/sentinel_engine")


def request_approval():
    """Create the explicit approval flag used by the dashboard and `make approve`."""
    APPROVE_FLAG.parent.mkdir(parents=True, exist_ok=True)
    APPROVE_FLAG.touch()
    return APPROVE_FLAG


def stamp():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Controller:
    def __init__(self):
        for folder in ("snapshots", "logs", "run"):
            Path(folder).mkdir(parents=True, exist_ok=True)
        APPROVE_FLAG.unlink(missing_ok=True)  # stale approvals are never honoured

        if not ENGINE.exists():
            raise SystemExit("engine/sentinel_engine is missing; run make build first")
        self.engine = subprocess.Popen(
            [str(ENGINE)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            text=True, bufsize=1,
        )
        self.window = deque(maxlen=WINDOW_SIZE)
        self.latest = {}
        self.results = queue.Queue()
        self.steps = queue.Queue()
        self.deferred = []
        self.lock = threading.Lock()
        self.status = "normal"
        self.status_entered = time.time()
        self.message = "monitoring"
        self.incident = None
        self.pending_action = None
        self.result = None
        self.write_state()

    def write_state(self):
        state = {
            "status": self.status,
            "updated": int(time.time()),
            "message": self.message,
            "latest": self.latest,
            "incident": self.incident,
            "pending_action": self.pending_action,
            "result": self.result,
        }
        temporary = STATE_FILE.with_suffix(".json.tmp")
        temporary.write_text(json.dumps(state))
        os.replace(temporary, STATE_FILE)

    def set_status(self, status, message):
        self.status = status
        self.status_entered = time.time()
        self.message = message
        print(f"{stamp()} STATUS {status}: {message}", flush=True)
        self.write_state()

    def read_engine(self):
        """Reader thread: snapshots feed the window; results feed the queue."""
        try:
            for line in self.engine.stdout:
                try:
                    message = json.loads(line)
                except json.JSONDecodeError:
                    continue
                kind = message.get("type")
                if kind == "snapshot":
                    with self.lock:
                        self.window.append(message)
                        self.latest = message
                    self.steps.put(("snapshot", message))
                elif kind == "result":
                    self.results.put(message)
        finally:
            self.steps.put(("exit", None))

    def send(self, command):
        self.engine.stdin.write(json.dumps(command) + "\n")
        self.engine.stdin.flush()

    def wait_for_result(self, cmd, timeout):
        """Return the matching engine result, buffering unrelated results."""
        deadline = time.monotonic() + timeout
        for index, item in enumerate(self.deferred):
            if item.get("cmd") == cmd:
                return self.deferred.pop(index)
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return None
            try:
                item = self.results.get(timeout=min(0.5, remaining))
            except queue.Empty:
                continue
            if item.get("cmd") == cmd:
                return item
            self.deferred.append(item)

    def apply_fix(self):
        """Only place in Python that asks the engine to mutate the service."""
        action = self.pending_action
        self.deferred.clear()
        self.send({"cmd": action, "approved": True})
        self.set_status("fixing", f"sending approved {action}")
        with self.lock:
            self.window.clear()  # old hog snapshots must not re-trigger an alert

        fix_result = self.wait_for_result(action, ACTION_TIMEOUT_S)
        self.send({"cmd": "verify"})
        verified = self.wait_for_result("verify", ACTION_TIMEOUT_S)
        ok = bool(verified and verified.get("ok"))
        recovered = bool(ok and verified.get("recovered"))
        self.result = {
            "cmd": "verify",
            "ok": ok,
            "recovered": recovered,
            "detail": (verified or {}).get("detail", "verify timeout"),
        }
        if fix_result is None:
            self.result["detail"] = "action timeout"
        if recovered:
            self.set_status("recovered", "verify says the service recovered")
        else:
            self.set_status("failed", "fix did not recover the service")

    def start_investigation(self):
        self.set_status("investigating", "five agents are investigating")
        report = investigate(list(self.window))
        self.incident = report
        print(f"{stamp()} INCIDENT {json.dumps(report)}", flush=True)
        action = report["diagnosis"]["recommended_action"]
        self.pending_action = action
        if action == "restart_service":
            self.set_status("awaiting_approval", "approval required before restart_service")
        else:
            self.set_status("alert", "manual attention needed")

    def on_snapshot(self, snapshot):
        self.write_state()  # every snapshot refreshes latest state
        now = time.time()

        if self.status != "awaiting_approval":
            APPROVE_FLAG.unlink(missing_ok=True)  # ignore clicks outside the gate

        if self.status in ("recovered", "failed"):
            if now - self.status_entered >= RECOVERED_DISPLAY_S:
                self.set_status("normal", "monitoring resumed")
                return

        if self.status == "normal":
            findings = anomaly_agent.run(list(self.window))
            if findings["flagged"]:
                self.set_status("alert", findings["summary"])
                time.sleep(0.3)  # brief pause so the dashboard can show Alert
                self.start_investigation()
            return

        if self.status == "alert":
            # Direct managed-only rule check: a new managed fault is actionable even
            # while an unrelated outside process keeps this status alive.
            window = list(self.window)
            managed_streak = len(window) >= 3 and all(
                any(process.get("managed") and
                    float(process.get("cpu_pct", 0)) > ALERT_CPU_PCT
                    for process in item.get("procs", []))
                for item in window[-3:]
            )
            if managed_streak:
                self.set_status("alert", "managed test_service fault detected")
                self.start_investigation()
            elif not any(float(process.get("cpu_pct", 0)) > ALERT_CPU_PCT
                         for process in snapshot.get("procs", [])):
                self.set_status("normal", "CPU anomaly cleared")
            return

        if self.status == "awaiting_approval" and APPROVE_FLAG.exists():
            APPROVE_FLAG.unlink()
            self.apply_fix()

    def run(self):
        reader = threading.Thread(target=self.read_engine, daemon=True, name="engine-reader")
        reader.start()
        print(f"{stamp()} STATUS normal: controller started", flush=True)
        try:
            while True:
                try:
                    kind, payload = self.steps.get(timeout=0.5)
                except queue.Empty:
                    continue
                if kind == "exit":
                    break
                self.on_snapshot(payload)
        except KeyboardInterrupt:
            pass
        finally:
            if self.engine.stdin and not self.engine.stdin.closed:
                self.engine.stdin.close()
            try:
                self.engine.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.engine.terminate()
                self.engine.wait(timeout=5)
            if self.engine.stdout:
                self.engine.stdout.close()
            print(f"{stamp()} STATUS stopped: controller exited", flush=True)


if __name__ == "__main__":
    Controller().run()
