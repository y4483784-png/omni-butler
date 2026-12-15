---
name: verify-bt-registry
description: "Check that one tool table decides the model list, that a schema or handoff refusal stores a result with no confirm card, that a confirm row does not run, and that a server read still runs. Use when editing the tool table, job_tools, dispatch_refusal, or _one_pass."
---

# Verify the single tool table

`job_tools` walks `model_rows` and appends `bridge_tool_defs`. `bridge_tool_defs` returns an empty list while `deferred_count` is 0, so `tool_search`, `tool_describe`, and `tool_call` stay off the model list. `_one_pass` calls `dispatch_refusal` and, when that returns a string, `record_dispatch_result`, before `_reject_uninvoked`, `claim_call`, and `begin_read`. `record_dispatch_result` stores `ToolCall.state` as `result` through `SAVE_RESULT` and does not open a card. `needs_confirm` returns true for `confirm="always"` and does not call `execute`. A `confirm="never"` server row returns from `dispatch_refusal` before `check_tool_args`, so an empty web call still reaches `_invoke`. `get_tool` returns none when `execute` is none, so `desktop.open` stays off the gateway execute path. `register` raises when a name in `BASIC_TOOLS` has `visibility` other than `always`.

The question is an order of steps, so the check is TLC on a small model of those steps. The jar is the pinned file from `verification/tlc_jar.py`. Do not download another jar.

## When this applies

Run it when a change touches any of these:

- `backend/app/agents/tools/registry.py` (`ToolRow`, `register`, `get_tool`, `bridge_tool_defs`, `dispatch_refusal`, `needs_confirm`)
- `backend/app/services/loop_round.py` (`job_tools`, `claim_call`, `record_dispatch_result`, the `SAVE_RESULT` edge)
- `backend/app/tasks/job.py` (`_one_pass`)
- `backend/app/services/local_action.py` (`_local_actions`)

## Run

From the repo root, with Java on PATH:

```sh
python verification/bt-registry/check.py
python verification/bt-registry/check.py --break-bridge
python verification/bt-registry/check.py --break-refusal
python verification/bt-registry/check.py --break-confirm
python verification/bt-registry/check.py --break-read
```

The held command exits 0. Each break command exits 1 and names its invariant. Exit 2 means the checker no longer matches the code, or TLC could not run.

Read a failing TLC trace with `/statechart`. Set `TLA2TOOLS` to the jar from `verification/tlc_jar.py` so that script does not download another TLC.

## What a failure means

`BridgeHidden` says that after the list is built, `bridges` stays 0 when `deferred` is 0. The harm is `tool_search`, `tool_describe`, and `tool_call` appearing while every row is `visibility="always"`. In the trace, `Assemble` sets `bridges` to 1 while `deferred` is 0 when `breakBridge` is true. In the code, `bridge_tool_defs` returns `[]` before it imports the catalog names.

`NoClaimOnRefusal` says a kind of `invalid` or `refused` never has `claim` 1 and never reaches `held`, `claimed`, or `invoked`. The harm is a missing required argument or a handoff refusal opening a confirm card or running the tool. In the trace, `BadClaim` sets `phase` to `held` and `claim` to 1 when `breakRefusal` is true. In the code, `_one_pass` calls `record_dispatch_result` and returns before `claim_call` and `begin_read`.

`ConfirmDoesNotRun` says a confirm row that has left `saved` is `held` or `claimed`, with `claim` 1 and `ran` 0. The harm is `_invoke` running `mail.send`, `errand.place`, `desktop.open`, or `desktop.run` before the person confirms. In the trace, `BadRun` sets `phase` to `invoked` and `ran` to 1 when `breakConfirm` is true. In the code, `claim_call` continues, and `open_cards` runs after the loop.

`ReadStillRuns` says a read row that has left `saved` is `invoked` with `ran` 1 and `claim` 0. The harm is an empty `web` call being stored as an error and never invoked. In the trace, `BadDrop` sets `phase` to `result` and `ran` to 0 when `breakRead` is true. In the code, `dispatch_refusal` returns `None` for `confirm="never"` and `runner="server"` before `_schema_refusal`.

`TypeOK` says the variables stay in the sets above. TLC also checks deadlock. `Done` stutters after `result`, `claimed`, or `invoked`.

If the trace cannot be replayed as `job_tools`, `save_turn`, `dispatch_refusal`, `record_dispatch_result`, `claim_call`, `open_cards`, and `begin_read` plus `_invoke`, the model is wrong. Say so. Do not weaken the invariant to make the run pass.

## What this does not cover

The model is one call. The kind is `read`, `confirm`, `invalid`, or `refused`. `deferred` is 0 or 1. It does not model a second call in the same turn, a stale hold, a web-forbid denial, the calendar confirm HTTP path, a desktop package, or the six basic tools actually registered. `get_tool` returning none for `execute=None` is an anchor, not a separate kind. Live lanes are not part of this check.

## Keep the check with the code

The anchors were confirmed at the commit recorded below. Move the confirmation forward only after reading `job_tools`, `bridge_tool_defs`, `dispatch_refusal`, `needs_confirm`, `record_dispatch_result`, the `SAVE_RESULT` edge, `_one_pass`, and `_local_actions`, and seeing that the model still describes them. If bridge names are listed while `deferred_count` is 0, if `claim_call` or `begin_read` runs before a refusal is stored, if `needs_confirm` calls `execute`, or if a `confirm="never"` server row reaches `check_tool_args`, the checker exits 2. That is drift, not a passing run.

Confirmed at `41f924f2a5d7fc0fd8bbaa180c3f01d3bdd9fa93`. The commit that records this line does not change the checked code.

For a later edit that did not recheck the model, read `/maintain-formal-verification-skill`.
