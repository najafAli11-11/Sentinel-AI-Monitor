"""Diagnosis agent: turn merged findings into a safe suggestion (M3).

Rule-based only. The diagnosis never executes an action; it only recommends
restart_service for the engine-managed test service.
"""

from config import SNAPSHOT_INTERVAL_S

from agents import anomaly_agent, forensics_agent, process_agent, resource_agent


def number(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def run(findings):
    anomaly = findings.get("anomaly") or {}
    flagged = anomaly.get("flagged") or []
    if not flagged:
        return {
            "cause": "No sustained CPU anomaly was found in the snapshot window",
            "severity": "low",
            "recommended_action": "none",
            "target": None,
            "explanation": "No process stayed above the CPU rule, so no action is recommended.",
        }

    # Prefer the engine-managed process when both it and an outside process are flagged.
    ordered = sorted(flagged, key=lambda item: (
        not bool(item.get("managed", False)), -number(item.get("peak_cpu_pct"))
    ))
    item = ordered[0]
    pid = item.get("pid", 0)
    name = item.get("name", "?")
    peak = number(item.get("peak_cpu_pct"))
    snapshots = int(item.get("snapshots", 3) or 3)
    duration = snapshots * SNAPSHOT_INTERVAL_S
    managed = bool(item.get("managed", False))
    severity = "high" if peak >= 95 else "medium"
    cause = f"{name} pid {pid} used {peak:.0f}% CPU for {duration} seconds"

    if managed:
        return {
            "cause": cause,
            "severity": severity,
            "recommended_action": "restart_service",
            "target": "test_service",
            "explanation": (f"{name} pid {pid} used {peak:.0f}% CPU for {duration} seconds; "
                            "SENTINEL can safely restart its managed test_service."),
        }
    return {
        "cause": cause,
        "severity": severity,
        "recommended_action": "none",
        "target": None,
        "explanation": (f"{name} pid {pid} used {peak:.0f}% CPU for {duration} seconds; "
                        "it is outside SENTINEL's safe scope and needs manual action."),
    }


if __name__ == "__main__":
    import sys

    from agents import load_snapshots, print_json

    snapshots = load_snapshots(sys.argv[1:])
    merged = {
        "process": process_agent.run(snapshots),
        "resource": resource_agent.run(snapshots),
        "forensics": forensics_agent.run(snapshots),
        "anomaly": anomaly_agent.run(snapshots),
    }
    print_json(run(merged))
