"""Orchestrator: assign agent work, merge findings, return one incident report.

The orchestrator never diagnoses and never acts. Diagnosis decides the cause;
only the C++ engine can carry out an approved action.
"""

import json
import os
import threading
from pathlib import Path

from agents import anomaly_agent, diagnosis_agent, forensics_agent, process_agent, resource_agent
from agents import load_snapshots
from config import WINDOW_SIZE

AGENTS = {
    "process": process_agent.run,
    "resource": resource_agent.run,
    "forensics": forensics_agent.run,
    "anomaly": anomaly_agent.run,
}


def polish_explanation(report):
    """Optional single LLM call that only rewrites the explanation text."""
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        return
    try:
        import anthropic  # lazy: the project works fully offline

        client = anthropic.Anthropic(api_key=api_key, timeout=10.0)
        response = client.messages.create(
            model=os.environ.get("SENTINEL_MODEL", "claude-sonnet-5-5"),
            max_tokens=150,
            messages=[{
                "role": "user",
                "content": ("Rewrite this diagnosis explanation as plain language in at most "
                            "3 sentences. Do not change any technical facts or actions. "
                            + report["diagnosis"]["explanation"]),
            }],
        )
        rewritten = "".join(
            getattr(block, "text", "") for block in response.content
            if getattr(block, "type", "") == "text"
        ).strip()
        if rewritten:
            report["diagnosis"]["explanation"] = rewritten
            report["explanation_source"] = "llm"
    except Exception:
        # No internet, bad key or SDK problem: keep the rule-based explanation.
        return


def investigate(window):
    """Run four investigators in threads, merge, diagnose, optionally polish."""
    findings = {}
    lock = threading.Lock()

    def worker(name, function):
        try:
            result = function(window)
        except Exception as error:
            result = {"agent": name, "error": str(error)}
        with lock:
            findings[name] = result

    threads = [
        threading.Thread(target=worker, args=(name, function), daemon=True, name=name)
        for name, function in AGENTS.items()
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=5)
        if thread.is_alive():
            with lock:
                findings[thread.name] = {"agent": thread.name, "error": "timeout"}

    diagnosis = diagnosis_agent.run(findings)
    latest_ts = window[-1].get("ts", 0) if window else 0
    report = {
        "incident_id": str(latest_ts),
        "ts": latest_ts,
        "findings": findings,
        "diagnosis": diagnosis,
        "explanation_source": "rules",
    }
    polish_explanation(report)
    return report


def cli_paths(arguments):
    """Accept snapshot files or one directory; keep the 5 newest snapshots."""
    if len(arguments) == 1 and Path(arguments[0]).is_dir():
        files = sorted(Path(arguments[0]).glob("*.json"))[-WINDOW_SIZE:]
    else:
        files = [Path(argument) for argument in arguments][-WINDOW_SIZE:]
    return load_snapshots(files)


if __name__ == "__main__":
    import sys

    print(json.dumps(investigate(cli_paths(sys.argv[1:])), indent=2))
