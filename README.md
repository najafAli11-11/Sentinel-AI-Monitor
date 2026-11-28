# SENTINEL AI Monitor

An AI team that watches your computer, finds what is going wrong, and helps fix it safely.

SENTINEL AI Monitor is a small Ubuntu/Linux demo of this flow:

**Watch -> Collect evidence -> Investigate (5 agents) -> Diagnose -> Fix with consent -> Verify**

It reads `/proc`, saves timestamped snapshots, runs five rule-based Python agents in parallel, and asks for approval before the C++ engine restarts its own test service. It works offline and without an LLM key.

## Prerequisites

- Ubuntu 22.04+ (Linux `/proc` and `journalctl`)
- `g++` with C++17 support
- Python 3.10+
- `make`

Optional LLM: set `ANTHROPIC_API_KEY` before starting the controller to enable one Claude call in Diagnosis. It only rewrites the final explanation text; it never detects the fault, chooses severity or selects an action. Without a key, or if the API call fails, the rule-based explanation is used automatically.

## Setup

From the project root:

```bash
make setup
```

This creates `.venv` and installs `streamlit` and the optional `anthropic` package from `requirements.txt`.

## Run

Use three terminals from the project root.

Terminal 1 — engine and controller:

```bash
make run
```

Terminal 2 — dashboard:

```bash
make dashboard
```

Open `http://localhost:8501`.

Terminal 3 — deliberate CPU fault:

```bash
make fault
```

Wait until the dashboard badge is **Normal** before running the fault.

## Demo flow

1. **Normal:** CPU, memory, snapshots and the top 10 processes are live.
2. **Alert:** `make fault` pushes the managed test service above 80% CPU.
3. **Investigating:** four investigator agents run in threads and Forensics builds a timeline.
4. **Awaiting Approval:** Diagnosis reports cause, severity and recommended action.
5. Click **Approve** in the dashboard, or run:

   ```bash
   make approve
   ```

6. **Fixing:** the engine restarts `test_service.py`, then runs `verify`.
7. **Recovered:** the dashboard shows the verified result and `logs/audit.log` shows every request, approval, rejection and result.

## Make targets

| Command | Purpose |
|---|---|
| `make setup` | create `.venv` and install Python dependencies |
| `make build` | compile `engine/sentinel_engine.cpp` |
| `make run` | build and start the engine plus controller |
| `make dashboard` | start the Streamlit dashboard on port 8501 |
| `make fault` | inject the controlled CPU fault into the managed test service |
| `make approve` | create the approval flag for the pending action |
| `make test` | run the agent and engine tests |
| `make clean` | remove the built binary and runtime files |

For a headless dashboard on a different port:

```bash
.venv/bin/python -m streamlit run dashboard.py --server.headless true --server.port 8502
```

## Architecture

```text
Streamlit dashboard  <--state.json-->  controller.py
                                          |  runs orchestrator + agents in threads
                                          |  JSON lines over stdin/stdout pipe (IPC)
                                          v
                                   sentinel_engine (C++)
                                   - monitor thread
                                   - command thread
                                          |
                                          v
                              /proc, test_service.py, logs/
```

The C++ engine parses `/proc/stat`, `/proc/meminfo` and `/proc/[pid]/{stat,statm,comm}` every 2 seconds. Each snapshot is written to `snapshots/<unix_ts>.json`. The dashboard reads `state.json`; the controller coordinates investigation, approval and verification.

## Agents

| Agent | Job |
|---|---|
| Process | who is running what, parent/child relationships and process states |
| Resource | top CPU and memory processes |
| Forensics | timestamped timeline from snapshots and `journalctl` |
| Anomaly | flags a process above 80% CPU in each of the latest 3 snapshots |
| Diagnosis | returns cause, severity, recommended action, target and explanation |

The orchestrator runs the four investigators in parallel threads, merges their findings, then calls Diagnosis. Agents only suggest; the engine acts.

## Real scenario detection

Detection is not limited to the demo fault. The engine continuously samples real `/proc` data, and the Anomaly agent flags any process whose CPU stays above 80% in the latest three snapshots. A genuine high-CPU workload can therefore produce a real alert, timeline and diagnosis. The bundled `make fault` command is only a safe way to demonstrate that path.

For safety, automatic fixing is restricted to the engine-owned `test_service.py`. If a real external process is the cause, the report marks it as manual attention needed and no action is sent to the engine.

## Safety

- The engine whitelist is exactly `start_service`, `stop_service`, `restart_service` and `verify`.
- The only controllable target is `test_service.py`, started and owned by the engine.
- Mutating commands require `"approved": true`; `verify` never mutates.
- No sudo, no arbitrary commands, no other PIDs, no system setting changes.
- Every fix is followed by `verify`.
- Every request, approval, rejection and result is written to `logs/audit.log`.

## OS concepts

| Concept | Where it appears |
|---|---|
| Processes | `/proc` parsing, `test_service.py` as managed child, `cpu_hog.py` as deliberate fault |
| Threads | C++ monitor/command threads, Python investigator threads, controller reader thread |
| IPC | JSON lines over stdin/stdout between Python and C++; `run/approve.flag` for approval |
| Memory | system memory from `MemTotal`/`MemAvailable`; process RSS from `statm` |
| Logging | `logs/audit.log` for actions and `logs/test_service.log` for service events |

## Troubleshooting

- **No dashboard data:** start `make run` first and wait for the first snapshots.
- **Port 8501 busy:** stop the other Streamlit process or use `--server.port 8502`.
- **No approval button:** it appears only in `awaiting_approval`; run `make fault` and wait.
- **Manual attention needed:** an unrelated high-CPU process was flagged outside the safe scope. Rerun `make fault` after system CPU settles.
- **Leftover service:** close the controller with Ctrl+C; it stops its managed child. As a last resort, kill only the PID in `run/test_service.pid`.
- **Plain wording:** expected with no `ANTHROPIC_API_KEY` or no internet. Set the key before `make run` to enable optional explanation polishing.

All commands assume the current directory is the project root.
