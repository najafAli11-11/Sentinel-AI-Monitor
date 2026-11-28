"""Process agent: who is running what (M3).

Rule: describe every process in the latest snapshot. Parent names come from
/proc/<ppid>/comm when available, otherwise "?". This agent never acts.
"""

from pathlib import Path


def parent_name(ppid):
    """Read /proc/<ppid>/comm; a missing parent is simply reported as '?'."""
    if ppid <= 0:
        return "?"
    try:
        return Path(f"/proc/{ppid}/comm").read_text().strip() or "?"
    except (OSError, ValueError):
        return "?"


def run(snapshots):
    latest = snapshots[-1] if snapshots else {}
    processes = []
    for process in latest.get("procs", []):
        ppid = int(process.get("ppid", 0) or 0)
        processes.append({
            "pid": process.get("pid", 0),
            "name": process.get("name", "?"),
            "state": process.get("state", "?"),
            "ppid": ppid,
            "parent_name": parent_name(ppid),
            "managed": bool(process.get("managed", False)),
        })
    return {
        "agent": "process",
        "summary": f"{len(processes)} processes in the latest snapshot",
        "processes": processes,
    }


if __name__ == "__main__":
    import sys

    from agents import load_snapshots, print_json

    print_json(run(load_snapshots(sys.argv[1:])))
