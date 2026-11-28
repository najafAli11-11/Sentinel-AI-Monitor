"""Forensics agent: build a timestamped incident timeline (M3).

Evidence comes from snapshots plus journalctl (or the test service log).
This agent only reads evidence; it never changes or executes anything.
"""

import subprocess
from pathlib import Path

from config import ACTION_TIMEOUT_S, FORENSICS_LOG_LINES


def collect_log_lines(log_lines):
    """Return (source, tail) using injected lines, journalctl, or the service log."""
    limit = FORENSICS_LOG_LINES
    if log_lines is not None:
        return "test_service.log", [str(line).strip() for line in log_lines if str(line).strip()][-limit:]

    try:
        result = subprocess.run(
            ["journalctl", "-n", str(limit), "--no-pager"],
            capture_output=True, text=True, timeout=min(5, ACTION_TIMEOUT_S), check=False,
        )
        lines = [line.strip() for line in result.stdout.splitlines() if line.strip()]
        if result.returncode == 0 and lines and "-- No entries --" not in result.stdout:
            return "journalctl", lines[-limit:]
    except (OSError, subprocess.SubprocessError):
        pass  # journalctl is absent in containers and in the demo VM

    try:
        lines = [line.strip() for line in Path("logs/test_service.log").read_text().splitlines()
                 if line.strip()]
    except OSError:
        lines = []
    if lines:
        return "test_service.log", lines[-limit:]
    return "none", []


def number(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def build_timeline(snapshots, log_tail):
    events = []
    first_seen = set()
    peaks = {}
    for snapshot in snapshots:
        ts = snapshot.get("ts", 0)
        for process in snapshot.get("procs", []):
            pid = process.get("pid")
            cpu = number(process.get("cpu_pct"))
            if cpu <= 80:
                continue
            name = process.get("name", "?")
            if pid not in first_seen:
                first_seen.add(pid)
                events.append((ts, f"cpu above 80%: {name} pid {pid} at {cpu:.0f}%"))
            previous = peaks.get(pid)
            if previous is None or cpu > previous[0]:
                peaks[pid] = (cpu, ts, name)

    for pid, (cpu, ts, name) in peaks.items():
        events.append((ts, f"peak cpu {cpu:.0f}%: {name} pid {pid}"))

    latest_ts = snapshots[-1].get("ts", 0) if snapshots else 0
    notable = ("fault", "error", "fail", "stop", "start", "restart", "warn")
    for line in log_tail:
        if any(keyword in line.lower() for keyword in notable):
            events.append((latest_ts, line))

    events.sort(key=lambda item: item[0])
    return [{"ts": ts, "event": event} for ts, event in events[:10]]


def run(snapshots, log_lines=None):
    log_source, log_tail = collect_log_lines(log_lines)
    timeline = build_timeline(snapshots, log_tail)
    return {
        "agent": "forensics",
        "summary": f"{len(timeline)} timeline events from {log_source}",
        "log_source": log_source,
        "timeline": timeline,
        "log_tail": log_tail[-10:],
    }


if __name__ == "__main__":
    import sys

    from agents import load_snapshots, print_json

    print_json(run(load_snapshots(sys.argv[1:])))
