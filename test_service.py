"""Designated test service controlled by the engine (M2).

The engine starts this process, signals only this PID, and logs its actions.
SIGUSR1 injects the one deliberate CPU fault used in the demo; SIGTERM stops it.
"""

import signal
import time
from datetime import datetime, timezone

fault_injected = False


def log(message):
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    print(f"{stamp} {message}", flush=True)


def on_fault(signum, frame):
    global fault_injected
    if not fault_injected:
        fault_injected = True
        log("fault injected")


def on_stop(signum, frame):
    log("stopping")
    raise SystemExit(0)


signal.signal(signal.SIGUSR1, on_fault)
signal.signal(signal.SIGTERM, on_stop)
log("started")

heartbeats = 0
while True:
    if fault_injected:
        # Python checks signals between bytecodes, so SIGTERM still works here.
        while True:
            pass
    time.sleep(0.5)
    heartbeats += 1
    if heartbeats % 10 == 0:
        log("heartbeat")
