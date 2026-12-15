---- MODULE BtIoProtocol ----
EXTENDS Integers

CONSTANT breakAffinity, breakDouble, breakRetry, breakFabricate

VARIABLES kind, devices, actor, phase, bound, runs, retried, result, replayed, finishedBy
vars == <<kind, devices, actor, phase, bound, runs, retried, result, replayed, finishedBy>>

Kind == {"read", "write"}
Phase == {
    "asked", "unavailable", "card", "armed", "queued", "claimed",
    "inflight", "pending", "done", "lost", "cancelled"
}
Result == {"none", "real", "lost", "unavailable", "fabricated"}

Init ==
    /\ kind \in Kind
    /\ devices \in 0..2
    /\ actor \in 1..2
    /\ devices = 0 \/ actor <= devices
    /\ phase = "asked"
    /\ bound = 0
    /\ runs = 0
    /\ retried = 0
    /\ result = "none"
    /\ replayed = 0
    /\ finishedBy = 0

NoDesktop ==
    /\ phase = "asked"
    /\ devices = 0
    /\ phase' = "unavailable"
    /\ result' = "unavailable"
    /\ UNCHANGED <<kind, devices, actor, bound, runs, retried, replayed, finishedBy>>

Offer ==
    /\ phase = "asked"
    /\ devices >= 1
    /\ bound' = 0
    /\ phase' = IF kind = "write" THEN "card" ELSE "queued"
    /\ UNCHANGED <<kind, devices, actor, runs, retried, result, replayed, finishedBy>>

Switch ==
    /\ devices = 2
    /\ phase \notin {"unavailable", "done", "lost", "cancelled"}
    /\ actor' = 3 - actor
    /\ UNCHANGED <<kind, devices, phase, bound, runs, retried, result, replayed, finishedBy>>

Bind ==
    /\ phase = "card"
    /\ actor <= devices
    /\ bound' = actor
    /\ runs' = 1
    /\ phase' = "armed"
    /\ UNCHANGED <<kind, devices, actor, retried, result, replayed, finishedBy>>

Replay ==
    /\ phase = "armed"
    /\ actor = bound
    /\ replayed = 0
    /\ replayed' = 1
    /\ runs' = IF breakDouble THEN runs + 1 ELSE runs
    /\ UNCHANGED <<kind, devices, actor, phase, bound, retried, result, finishedBy>>

Execute ==
    /\ phase = "armed"
    /\ kind = "write"
    /\ actor = bound
    /\ phase' = "inflight"
    /\ UNCHANGED <<kind, devices, actor, bound, runs, retried, result, replayed, finishedBy>>

Claim ==
    /\ phase = "queued"
    /\ kind = "read"
    /\ actor <= devices
    /\ bound' = actor
    /\ phase' = "claimed"
    /\ UNCHANGED <<kind, devices, actor, runs, retried, result, replayed, finishedBy>>

Reconcile ==
    /\ phase = "claimed"
    /\ actor = bound
    /\ phase' = "queued"
    /\ bound' = 0
    /\ UNCHANGED <<kind, devices, actor, runs, retried, result, replayed, finishedBy>>

Begin ==
    /\ phase = "claimed"
    /\ actor = bound
    /\ phase' = "inflight"
    /\ runs' = runs + 1
    /\ UNCHANGED <<kind, devices, actor, bound, retried, result, replayed, finishedBy>>

Return ==
    /\ phase = "inflight"
    /\ actor = bound
    /\ phase' = "pending"
    /\ result' = IF breakFabricate THEN "fabricated" ELSE "real"
    /\ finishedBy' = actor
    /\ UNCHANGED <<kind, devices, actor, bound, runs, retried, replayed>>

Recover ==
    \/ /\ phase = "inflight"
       /\ kind = "read"
       /\ IF breakRetry THEN runs < 3 ELSE retried = 0
       /\ phase' = "inflight"
       /\ runs' = runs + 1
       /\ retried' = IF breakRetry THEN 0 ELSE 1
       /\ UNCHANGED <<kind, devices, actor, bound, result, replayed, finishedBy>>
    \/ /\ phase = "inflight"
       /\ ~ (kind = "read" /\ (IF breakRetry THEN runs < 3 ELSE retried = 0))
       /\ phase' = "lost"
       /\ result' = IF breakFabricate THEN "fabricated" ELSE "lost"
       /\ UNCHANGED <<kind, devices, actor, bound, runs, retried, replayed, finishedBy>>

FinishBound ==
    /\ phase \in {"armed", "pending"}
    /\ actor = bound
    /\ phase' = "done"
    /\ result' = IF result = "none"
         THEN (IF breakFabricate THEN "fabricated" ELSE "real")
         ELSE result
    /\ finishedBy' = IF finishedBy = 0 THEN actor ELSE finishedBy
    /\ UNCHANGED <<kind, devices, actor, bound, runs, retried, replayed>>

FinishOther ==
    /\ phase \in {"armed", "pending", "claimed", "inflight"}
    /\ bound # 0
    /\ actor # bound
    /\ actor <= devices
    /\ IF breakAffinity THEN
         /\ phase' = "done"
         /\ result' = "real"
         /\ finishedBy' = actor
       ELSE
         UNCHANGED <<phase, result, finishedBy>>
    /\ UNCHANGED <<kind, devices, actor, bound, runs, retried, replayed>>

Cancel ==
    /\ phase \in {"queued", "claimed"}
    /\ phase' = "cancelled"
    /\ result' = "unavailable"
    /\ UNCHANGED <<kind, devices, actor, bound, runs, retried, replayed, finishedBy>>

Done ==
    /\ phase \in {"unavailable", "done", "lost", "cancelled"}
    /\ UNCHANGED vars

Next ==
    \/ NoDesktop
    \/ Offer
    \/ Switch
    \/ Bind
    \/ Replay
    \/ Execute
    \/ Claim
    \/ Reconcile
    \/ Begin
    \/ Return
    \/ Recover
    \/ FinishBound
    \/ FinishOther
    \/ Cancel
    \/ Done

Spec == Init /\ [][Next]_vars

TypeOK ==
    /\ kind \in Kind
    /\ devices \in 0..2
    /\ actor \in 1..2
    /\ phase \in Phase
    /\ bound \in 0..2
    /\ runs \in 0..3
    /\ retried \in 0..1
    /\ result \in Result
    /\ replayed \in 0..1
    /\ finishedBy \in 0..2

DeviceAffinity ==
    /\ (result = "real" => finishedBy = bound /\ bound \in 1..devices)
    /\ (phase \in {"card", "queued"} => bound = 0)
    /\ (phase = "unavailable" => devices = 0 /\ result = "unavailable")

MutatingSingleExecution ==
    kind = "write" => runs <= 1

ReadOnlyAtMostOneRetry ==
    /\ (kind = "read" => runs <= 2)
    /\ (retried = 1 => kind = "read" /\ runs = 2)

\* A new desktop tool does not store 已写入 as its result.
NoFabricatedOutput ==
    result # "fabricated"

====
