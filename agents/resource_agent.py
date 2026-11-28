"""Resource agent: who uses the most CPU and memory (M3).

Rule: rank the latest snapshot only. This agent reports numbers, not decisions.
"""

def number(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def run(snapshots):
    latest = snapshots[-1] if snapshots else {}
    system = {
        "cpu_pct": number(latest.get("cpu_pct")),
        "mem_pct": number(latest.get("mem_pct")),
    }
    processes = latest.get("procs", [])
    by_cpu = sorted(processes, key=lambda p: -number(p.get("cpu_pct")))[:3]
    by_mem = sorted(processes, key=lambda p: -number(p.get("rss_mb")))[:3]
    top_cpu = [{"pid": p.get("pid", 0), "name": p.get("name", "?"),
                "cpu_pct": number(p.get("cpu_pct"))} for p in by_cpu]
    top_mem = [{"pid": p.get("pid", 0), "name": p.get("name", "?"),
                "rss_mb": number(p.get("rss_mb"))} for p in by_mem]
    leader = top_cpu[0]["name"] if top_cpu else "none"
    return {
        "agent": "resource",
        "summary": f"system cpu {system['cpu_pct']:.1f}%, mem {system['mem_pct']:.1f}%; top CPU: {leader}",
        "system": system,
        "top_cpu": top_cpu,
        "top_mem": top_mem,
    }


if __name__ == "__main__":
    import sys

    from agents import load_snapshots, print_json

    print_json(run(load_snapshots(sys.argv[1:])))
