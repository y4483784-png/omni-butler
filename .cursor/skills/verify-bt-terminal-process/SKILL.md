---
name: verify-bt-terminal-process
description: Re-check that a background command on this desktop writes its log from the start, survives a worker crash, accepts input only on a live terminal, and does not signal a reused process id. Use after changing terminal, process_manage, tool_worker.py, or the process registry.
---

# A background command stays on this desktop

`terminal` and `process_manage` run on this desktop's resident worker. A background command that is not a live terminal opens its output log before the worker can crash. After a crash, the next worker start adopts that command and the log is still there. Input is accepted only while that terminal is live. A kill refuses a process id whose start time no longer matches.

The harm if this drifts: a background command's output disappears when the worker crashes, input is sent to a command that has no live terminal, or a kill signals a process id that now belongs to something else.

## Run

```bash
python verification/desktop/process_lifecycle_check.py
```

Exit 0 means the anchors still match the code and the held model finds no error. Exit 1 means a real break: the log was not open from the start, input was accepted without a live terminal, or a reused process id was signaled. Exit 2 means the code anchors drifted or TLC did not run.

Each flag below is a known break. It must exit 1.

```bash
python verification/desktop/process_lifecycle_check.py --break-log
python verification/desktop/process_lifecycle_check.py --break-stdin
python verification/desktop/process_lifecycle_check.py --break-reuse
```

`--break-log` starts a background command without opening its log. `--break-stdin` accepts input when the terminal is not live. `--break-reuse` signals a process id after it has been reused.

## Read a counterexample

A failing trace is a sequence of starts, crashes, and signals, not a proof failure. Read it with /statechart. The steps use the same words as the code: a background command starts and opens its log, the worker crashes and the command keeps writing, input is sent only to a live terminal, a reused process id is left alone.

The model is one computer. It does not choose among computers. It does not cover a live PTY's bytes, the confirmation card text, or a kill that the operating system refuses for a reason other than a changed start time.

The chart at `verification/desktop/process-lifecycle-chart/chart.mmd` keeps one main line: the desktop is ready, a background command opens its log, the worker can crash, the command is stopped. Input and a reused process id sit to the side. The chart hides the end stutter, a crash that does not change what you see, and input refused from a command that is already running.

## When the code changes

The check fails closed when these anchors move:

- `desktop/tool_worker.py` calls `recover_from_checkpoint()` on startup and does not set the worker-process flag that turns PTY off.
- A non-PTY command assigns `session.id` plus `.log` only after the PTY attempt in `process_registry.py`.
- The PTY sidecar does not assign `session.output_log`.
- `pid_exists_stdlib` does not call `os.kill(pid, 0)` and still checks `/proc`.
- `desktop/confirm_local.py` is absent, and the confirm card lists `terminal` and `process_manage`.

Update `ProcessLifecycle.tla` only after the behavior those anchors name has actually changed. Then move the line below.

Coverage: `desktop/tool_worker.py` startup; `packages/hermes_basic_tools/vendor/terminal_backends/process_registry.py` pipe log; `packages/hermes_basic_tools/vendor/tools/process_registry_stdin.py`; `packages/hermes_basic_tools/vendor/hermes_cli/_subprocess_compat.py` `pid_exists_stdlib`; `desktop/actions.js`.

Confirmed at `b3eb4f6db04225495629d34aa451535d852d87cb`. The commit that records this line does not change the checked code.

## Keep it current

Read /maintain-formal-verification-skill before editing this skill. Read /statechart before changing the diagram. Do not copy either skill's commands into this file.
