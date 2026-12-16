---
name: verify-bt-file-read-search
description: "Check that read_file and search_files are picked up on this desktop without a confirmation card, that an empty allowlist does not refuse a path, that a stored file result stays inside a non-empty allowlist, and that a crashed read runs at most twice. Use when editing the read-only pickup, path_guard, the tool rows for read_file or search_files, or the stored-result scrub."
---

# Verify file read and search pickup

`read_file` and `search_files` are package tools with `confirm="never"`. `_one_pass` parks them with `park_readonly` before `begin_read`, so no confirmation card opens. `_reject_uninvoked` returns `当前无法执行。` only when `list_devices` is empty. Several live registrations do not block the call. `claim_work` binds the registration the running desktop presents. `execute_claimed` writes the inflight file, then `path_guard.refusal`, and calls the Hermes tool only when that refusal is empty. An empty allowlist returns before `commonpath`. `recover` redoes a readonly inflight file once. The next crash stores `LOST_RESULT`. `bound_tool_result` scrubs the stored text with `redact_sensitive_text(..., force=True)`.

The question is an order of steps, so the check is TLC on a small model of those steps. The jar is the pinned file from `verification/tlc_jar.py`. Do not download another jar.

## When this applies

Run it when a change touches any of these:

- `backend/app/agents/tools/registry.py` (`_install_read_rows`, `_ORDER`)
- `backend/app/tasks/job.py` (`_one_pass`, `_reject_uninvoked`)
- `desktop/path_guard.py` (`allowed`, `_inside`)
- `desktop/tool_worker.py` (`execute_claimed`, `_READONLY`)
- `desktop/result_outbox.py` (`recover`)
- `backend/app/services/local_action.py` (`bound_tool_result`)
- `desktop/main.js` (`pythonExecutable`, the `desktop.tool_worker` spawn, no `desktop.confirm_local`)

## Run

From the repo root, with Java on PATH:

```sh
python verification/bt-file-read-search/check.py
python verification/bt-file-read-search/check.py --break-card
python verification/bt-file-read-search/check.py --break-retry
python verification/bt-file-read-search/check.py --break-guard
python verification/bt-file-read-search/check.py --break-empty
```

The held command exits 0. Each break command exits 1 and names `QuietContainedRead`. Exit 2 means the checker no longer matches the code, or TLC could not run.

Read a failing TLC trace with `/statechart`. Set `TLA2TOOLS` to the jar from `verification/tlc_jar.py` so that script does not download another TLC.

## What a failure means

`QuietContainedRead` says a file read never opens a confirmation card, runs at most twice, is not refused by an empty allowlist, stores file text only when the allowlist is empty or the path is inside it, and a finished file result belongs to the desktop that claimed it. The harm is a read that waits for a person to click, a third execution after two crashes, or file text from outside the allowlist being stored.

`breakCard` makes `Park` raise the card. In the trace, `card` becomes true while the phase is `queued`. In the code, `_install_read_rows` sets `confirm="never"` and `_one_pass` calls `park_readonly` before `begin_read`.

`breakRetry` makes `Recover` redo the read even after `retried` is set. In the trace, `runs` becomes 3. In the code, `recover` returns the readonly inflight record once and the next crash writes `LOST_RESULT`.

`breakGuard` stores `result = "real"` for an outside path while the allowlist is set. In the code, `execute_claimed` calls `path_guard.refusal` before `_run`.

`breakEmpty` stores `result = "outside"` while the allowlist is empty. In the code, `allowed` returns true when `roots` is empty, before `_inside`.

`TypeOK` says the variables stay in the sets in the spec. TLC also checks deadlock. `Done` stutters after `done` and `unavailable`.

If the trace cannot be replayed as `_reject_uninvoked`, `park_readonly`, `claim_work`, `execute_claimed`, `path_guard.allowed`, `result_outbox.recover`, and `bound_tool_result`, the model is wrong. Say so. Do not weaken the invariant to make the run pass.

Removing `if not roots: return True` from `desktop/path_guard.py` makes `check.py` exit 2 before TLC. That is the scratch break. Put the line back. The held run then passes again.

## What this does not cover

The model is one read, an allowlist that is empty or set, a path that is inside or outside, and either zero or two live registrations. It does not choose among computers. It does not model file bytes, symlink resolution, the Hermes `.env` block, HTTP status codes, `write_file`, `patch`, `terminal`, or `process_manage`. The chart at `verification/bt-file-read-search/statechart/chart.mmd` hides a claim that is lost before the read starts, the end stutter, the tool return that stays inside the read box, and the finish of a real result that stays inside "The model sees the file".

## Keep the check with the code

The anchors were confirmed at the commit recorded below. Move the confirmation forward only after reading the functions named above and seeing that the model still describes them. If the read tools start confirming, if an empty allowlist refuses a path, if the tool runs before the refusal, or if a readonly crash is redone without a bound, the checker exits 2. That is drift, not a passing run.

Confirmed at `b3eb4f6db04225495629d34aa451535d852d87cb`. The commit that records this line does not change the checked code.

For a later edit that did not recheck the model, read `/maintain-formal-verification-skill`.
