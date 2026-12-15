---
name: verify-bt-io-protocol
description: "Check that a new desktop tool fails only when no desktop is registered, binds the registration the running desktop presents, arms a write once, retries a crashed read at most once, and stores the desktop's own result. Use when editing desktop commit, work pickup, the result outbox, or the job park for awaiting_desktop."
---

# Verify the desktop tool result protocol

A new package tool is not `desktop.open` or `desktop.run`. `_reject_uninvoked` still requires an explicit device for those two names. For any other package tool it returns `当前无法执行。` only when `list_devices` is empty. One or more live registrations continue, and the card built by `_card_body` has a fingerprint and a summary and no `device_id`. `commit_package` binds `proof.device_id` on the first commit and later returns `already_armed` instead of `armed`. `finish_package` stores `tool_result` on the claim. A package read is parked by `park_readonly` as `awaiting_desktop` with a queued `DesktopWorkItem` whose `device_id` is empty, and the job leaves through `leave_for_desktop` as `waiting_resource`. `claim_work` binds the presented registration. `reconcile_work` returns a claimed row that is not inflight to `queued`. `result_outbox.recover` redoes a readonly inflight file once and otherwise writes the lost-output text. `repair_desktop_work` copies `result_text` and does not invent `已写入`. `_RESERVE_RESOURCE` wakes `waiting_resource` only when that job's desktop work is finished.

The question is an order of steps, so the check is TLC on a small model of those steps. The jar is the pinned file from `verification/tlc_jar.py`. Do not download another jar.

## When this applies

Run it when a change touches any of these:

- `backend/app/tasks/job.py` (`_one_pass`, `_reject_uninvoked`)
- `backend/app/services/schedule_confirm.py` (`write_parts`)
- `backend/app/services/local_action.py` (`commit_package`, `finish_package`)
- `backend/app/services/loop_round.py` (`note_unknown`, `_desktop_result_text`, `_card_body`, the `PARK_DESKTOP` and `AWAITING_DESKTOP` edges)
- `backend/app/services/desktop_work.py` (`claim_work`, `reconcile_work`, `repair_desktop_work`)
- `backend/app/services/resume.py` (`_RESERVE_RESOURCE`)
- `desktop/result_outbox.py` (`recover`)

## Run

From the repo root, with Java on PATH:

```sh
python verification/bt-io-protocol/check.py
python verification/bt-io-protocol/check.py --break-affinity
python verification/bt-io-protocol/check.py --break-double
python verification/bt-io-protocol/check.py --break-retry
python verification/bt-io-protocol/check.py --break-fabricate
```

The held command exits 0. Each break command exits 1 and names its invariant. Exit 2 means the checker no longer matches the code, or TLC could not run.

Read a failing TLC trace with `/statechart`. Set `TLA2TOOLS` to the jar from `verification/tlc_jar.py` so that script does not download another TLC.

## What a failure means

`DeviceAffinity` says a real result names the registration bound at commit or claim, a confirm card and a queued read have not picked a device, and the unavailable refusal happens only when no desktop is registered. The harm is a second computer's finish being stored, or a card that already chose a computer. In the trace, `FinishOther` stores `result = "real"` for `actor` 2 while `bound` is 1 when `breakAffinity` is true. In the code, `commit_package`, `finish_package`, `finish_work`, and `claim_work` require `device_id` to equal `proof.device_id`, and a later call also requires the stored `device_id`.

`MutatingSingleExecution` says a write's `runs` never exceeds 1. The harm is a repeat commit executing the write again. In the trace, `Replay` sets `runs` to 2 while the phase stays `armed` when `breakDouble` is true. In the code, a claim that is already `unknown` returns `already_armed` and does not call `arm_remote_claim`.

`ReadOnlyAtMostOneRetry` says a read's `runs` never exceeds 2, and `retried = 1` only on that second run. The harm is a crashed read being executed again after the one allowed redo. In the trace, `Recover` fires twice from `inflight` and leaves `runs` at 3 when `breakRetry` is true. In the code, `recover` sets `retried` and returns the readonly record once; the next crash stores `LOST_RESULT` and does not return it as a redo.

`NoFabricatedOutput` says `result` is never `fabricated`. The harm is the model being told `已写入` when the desktop did not return that text. In the trace, `FinishBound` sets `result` to `fabricated` when `breakFabricate` is true. In the code, `finish_package` writes `bound_tool_result`, `_desktop_result_text` returns `claim.result_text` when it is present, and `repair_desktop_work` copies `item.result_text` or `当前无法执行。`.

`TypeOK` says the variables stay in the sets above. TLC also checks deadlock. `Done` stutters after `unavailable`, `done`, `lost`, or `cancelled`.

If the trace cannot be replayed as `_reject_uninvoked`, `commit_package`, `claim_work`, `reconcile_work`, `result_outbox.recover`, `finish_package`, `finish_work`, and `repair_desktop_work`, the model is wrong. Say so. Do not weaken the invariant to make the run pass.

## What this does not cover

The model is one call and at most two live registrations. It does not model the six basic tools, a Windows desktop, a second call in the same turn, the 20-minute stale cutoff, HTTP status codes, or the bytes of a file. `已写入` remains the fallback for an old claim whose `result_text` is null. The chart hides a desktop switch, a repeat commit that does not arm again, a mismatched finish that changes nothing, and the end stutter.

## Keep the check with the code

The anchors were confirmed at the commit recorded below. Move the confirmation forward only after reading the functions named above and seeing that the model still describes them. If the old desktop names lose their device check, if a repeat commit returns `armed`, if a readonly crash is redone without a bound, or if a new card carries `device_id`, the checker exits 2. That is drift, not a passing run.

Confirmed at `8f59c5af5e575fe6accd70978232bebe61acba54`. The commit that records this line does not change the checked code.

For a later edit that did not recheck the model, read `/maintain-formal-verification-skill`.
