"""Deliberate CPU fault used in the demo (M1).

If the engine owns test_service.py, signal it (M2 behaviour). Otherwise burn CPU in
this process so M1 can demonstrate a high-CPU process without any service.
"""

import os
import signal
from pathlib import Path

PID_FILE = Path("run/test_service.pid")


def load_service_pid():
    """Return the managed service PID when it is alive, else None."""
    try:
        pid = int(PID_FILE.read_text().strip())
    except (OSError, ValueError):
        return None
    try:
        os.kill(pid, 0)
    except (OSError, ValueError):
        return None
    return pid


def main():
    pid = load_service_pid()
    if pid is not None:
        os.kill(pid, signal.SIGUSR1)
        print(f"signalled managed test service pid {pid}")
        return 0

    print("no managed test service; burning CPU in this process (Ctrl+C to stop)")
    try:
        while True:
            pass
    except KeyboardInterrupt:
        print("cpu_hog stopped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
