---
name: verify-bt-file-write-patch
description: Re-check that one confirmed write_file or patch runs at most once on this desktop, and that a protected or disallowed path is not written. Use after changing the confirm card, tool_worker.py, or path_guard.py.
---

# Confirm a file write

A person confirms `write_file` or `patch` on a card that has no device id. This desktop's resident worker commits with its own registration. The server arms that registration once. The worker then writes the server's bytes, or refuses a protected file and a path outside a non-empty allowlist. An empty allowlist does not refuse an ordinary path. A crash after the confirm is in flight does not run the tool. A second click does not write again.

The harm if this drifts: a second click or a crash recovery writes the file twice, a protected file such as `AGENTS.md` is overwritten, a patch header escapes the allowlist, or the click is sent to a different computer.

## Run

```bash
python verification/bt-file-write-patch/check.py
```

Exit 0 means the anchors still match the code and the held model finds no error. Exit 1 means a real break: the model reached a second write, a protected write, an outside write, a write after a crash, or a write for a different registration. Exit 2 means the code anchors drifted or TLC did not run.

Each flag below is a known break. It must exit 1.

```bash
python verification/bt-file-write-patch/check.py --break-twice
python verification/bt-file-write-patch/check.py --break-crash
python verification/bt-file-write-patch/check.py --break-guard
python verification/bt-file-write-patch/check.py --break-protected
python verification/bt-file-write-patch/check.py --break-device
```

`--break-twice` lets the second click run the tool. `--break-crash` runs the tool while recovering an in-flight confirm. `--break-guard` writes a path outside a set allowlist. `--break-protected` writes a protected instruction file. `--break-device` arms a registration that is not this desktop.

## Read a counterexample

A failing trace is a sequence of clicks and checks, not a proof failure. Read it with /statechart. The steps use the same words as the code: the person confirms, this desktop is armed, the path is allowed or refused, the file is written once, the model receives the result. A crash before the write and a second click stay off that line.

The model starts from a card with no device id. It does not choose among computers. `ran` is how many times the tool body runs. `lost` means the confirm was in flight and the tool had not run. The model does not cover a crash after the bytes are already on disk; that recovery resends the stored result and does not run the tool again.

The chart at `verification/bt-file-write-patch/statechart/chart.mmd` hides the end stutter on a refused write, a lost output, and a second click. Those steps stay inside one box.

## When the code changes

The check fails closed when these anchors move:

- `execute_confirmed` returns before `begin_inflight` when `kind != "armed"`.
- The in-flight confirm record sets `channel` to `confirm` and `mutating` to true before `path_guard.refusal`, and `_run_write` comes after that refusal.
- `parse_confirm` returns only `confirm_token`, `action`, and `fingerprint`.
- `path_guard.refusal` returns `None` for an empty root list before it checks a path, and patch headers go through `_collect_v4a_header_paths`.
- The preload worker click sends no `device_id`. `desktop-confirm` reaches `confirmViaWorker` before `runPackage(["confirm"])`. `desktop.run` still uses `desktop.confirm_local`.
- `write_file` is not installed in the read-tool span, and `terminal` is not installed with the writes.

Update `FileWritePatch.tla` only after the behavior those anchors name has actually changed. Then move the line below.

Coverage: `desktop/tool_worker.py` `execute_confirmed` and `parse_confirm`; `desktop/path_guard.py` `refusal`; `desktop/preload.js` worker click; `desktop/main.js` `desktop-confirm`; `backend/app/agents/tools/registry.py` `_install_write_rows`.

Confirmed at `d8b7a74799e42c823c3845f831fcdc2a321cec16`. The commit that records this line does not change the checked code.

## Keep it current

Read /maintain-formal-verification-skill before editing this skill. Read /statechart before changing the diagram. Do not copy either skill's commands into this file.
