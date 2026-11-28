"""Anomaly agent: sustained per-process CPU rule (M3).

A PID is flagged only when its CPU is above 80% of one core in each of the
latest three snapshots. No machine learning, no execution.
"""

from config import ALERT_CONSECUTIVE, ALERT_CPU_PCT

RULE = "cpu_pct > 80 in each of the latest 3 snapshots"


def number(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def run(snapshots):
    window = snapshots[-ALERT_CONSECUTIVE:]
    flagged = []
    if len(window) == ALERT_CONSECUTIVE:
        counts = {}
        details = {}
        for snapshot in window:
            for process in snapshot.get("procs", []):
                pid = process.get("pid")
                cpu = number(process.get("cpu_pct"))
                if cpu <= ALERT_CPU_PCT:
                    continue
                counts[pid] = counts.get(pid, 0) + 1
                previous = details.get(pid)
                if previous is None or cpu > previous["peak_cpu_pct"]:
                    details[pid] = {
                        "pid": pid,
                        "name": process.get("name", "?"),
                        "managed": bool(process.get("managed", False)),
                        "peak_cpu_pct": cpu,
                    }
        for pid, count in counts.items():
            if count == ALERT_CONSECUTIVE:
                item = details[pid]
                flagged.append({
                    "pid": pid,
                    "name": item["name"],
                    "managed": item["managed"],
                    "peak_cpu_pct": item["peak_cpu_pct"],
                    "snapshots": count,
                })
        flagged.sort(key=lambda item: -item["peak_cpu_pct"])

    summary = (f"{len(flagged)} process(es) breached {RULE}"
               if flagged else "no sustained CPU anomaly")
    return {
        "agent": "anomaly",
        "summary": summary,
        "rule": RULE,
        "flagged": flagged,
    }


if __name__ == "__main__":
    import sys

    from agents import load_snapshots, print_json

    print_json(run(load_snapshots(sys.argv[1:])))
