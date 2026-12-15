---- MODULE FileReadSearch ----
EXTENDS Integers

CONSTANT breakCard, breakRetry, breakGuard, breakEmpty

VARIABLES desktops, allow, path, phase, card, runs, retried, inflight, pending, result, bound
vars == <<desktops, allow, path, phase, card, runs, retried, inflight, pending, result, bound>>

Phase == {
    "offered", "unavailable", "queued", "claimed", "reading", "ran",
    "down", "stored", "refused", "lost", "done"
}
Result == {"none", "real", "outside", "lost", "unavailable"}

\* An empty allowlist lets the path through. A non-empty allowlist lets an
\* inside path through. breakGuard skips that check. breakEmpty refuses even
\* when the allowlist is empty.
guardAllows ==
    \/ breakGuard
    \/ (~breakEmpty /\ (allow = "empty" \/ path = "inside"))

Init ==
    /\ desktops \in {0, 2}
    /\ allow \in {"empty", "set"}
    /\ path \in {"inside", "outside"}
    /\ phase = "offered"
    /\ card = FALSE
    /\ runs = 0
    /\ retried = FALSE
    /\ inflight = FALSE
    /\ pending = FALSE
    /\ result = "none"
    /\ bound = 0

NoDesktop ==
    /\ phase = "offered"
    /\ desktops = 0
    /\ phase' = "unavailable"
    /\ result' = "unavailable"
    /\ UNCHANGED <<desktops, allow, path, card, runs, retried, inflight, pending, bound>>

Park ==
    /\ phase = "offered"
    /\ desktops = 2
    /\ card' = breakCard
    /\ phase' = "queued"
    /\ bound' = 0
    /\ UNCHANGED <<desktops, allow, path, runs, retried, inflight, pending, result>>

Claim ==
    /\ phase = "queued"
    /\ bound' = 1
    /\ phase' = "claimed"
    /\ UNCHANGED <<desktops, allow, path, card, runs, retried, inflight, pending, result>>

Reconcile ==
    /\ phase = "claimed"
    /\ inflight = FALSE
    /\ phase' = "queued"
    /\ bound' = 0
    /\ UNCHANGED <<desktops, allow, path, card, runs, retried, inflight, pending, result>>

Begin ==
    /\ phase = "claimed"
    /\ inflight = FALSE
    /\ inflight' = TRUE
    /\ phase' = "reading"
    /\ UNCHANGED <<desktops, allow, path, card, runs, retried, pending, result, bound>>

Refuse ==
    /\ phase = "reading"
    /\ result = "none"
    /\ inflight = TRUE
    /\ ~guardAllows
    /\ pending' = TRUE
    /\ inflight' = FALSE
    /\ phase' = "refused"
    /\ result' = "outside"
    /\ UNCHANGED <<desktops, allow, path, card, runs, retried, bound>>

Read ==
    /\ phase = "reading"
    /\ result = "none"
    /\ inflight = TRUE
    /\ guardAllows
    /\ runs' = runs + 1
    /\ phase' = "ran"
    /\ UNCHANGED <<desktops, allow, path, card, retried, inflight, pending, result, bound>>

Store ==
    /\ phase = "ran"
    /\ inflight = TRUE
    /\ pending' = TRUE
    /\ inflight' = FALSE
    /\ phase' = "stored"
    /\ result' = "real"
    /\ UNCHANGED <<desktops, allow, path, card, runs, retried, bound>>

Crash ==
    /\ phase \in {"reading", "ran"}
    /\ inflight = TRUE
    /\ pending = FALSE
    /\ phase' = "down"
    /\ UNCHANGED <<desktops, allow, path, card, runs, retried, inflight, pending, result, bound>>

Recover ==
    /\ phase = "down"
    /\ IF ~retried \/ breakRetry
       THEN /\ retried' = TRUE
            /\ phase' = "reading"
            /\ inflight' = TRUE
            /\ pending' = FALSE
            /\ result' = "none"
            /\ UNCHANGED <<desktops, allow, path, card, runs, bound>>
       ELSE /\ phase' = "lost"
            /\ result' = "lost"
            /\ pending' = TRUE
            /\ inflight' = FALSE
            /\ UNCHANGED <<desktops, allow, path, card, runs, retried, bound>>

Finish ==
    /\ phase \in {"stored", "refused", "lost"}
    /\ pending = TRUE
    /\ phase' = "done"
    /\ pending' = FALSE
    /\ UNCHANGED <<desktops, allow, path, card, runs, retried, inflight, result, bound>>

Done ==
    /\ phase \in {"done", "unavailable"}
    /\ UNCHANGED vars

Next ==
    \/ NoDesktop
    \/ Park
    \/ Claim
    \/ Reconcile
    \/ Begin
    \/ Refuse
    \/ Read
    \/ Store
    \/ Crash
    \/ Recover
    \/ Finish
    \/ Done

Spec == Init /\ [][Next]_vars

Bound == runs <= 3

TypeOK ==
    /\ desktops \in {0, 2}
    /\ allow \in {"empty", "set"}
    /\ path \in {"inside", "outside"}
    /\ phase \in Phase
    /\ card \in BOOLEAN
    /\ runs \in 0..4
    /\ retried \in BOOLEAN
    /\ inflight \in BOOLEAN
    /\ pending \in BOOLEAN
    /\ result \in Result
    /\ bound \in {0, 1}

\* A file read does not open a confirmation card, runs at most twice, is not
\* refused by an empty allowlist, and stores file text only when the allowlist
\* is empty or the path is inside it. The stored text belongs to the desktop
\* that claimed the read.
QuietContainedRead ==
    /\ card = FALSE
    /\ runs <= 2
    /\ (allow = "empty" => result # "outside")
    /\ (result = "real" => allow = "empty" \/ path = "inside")
    /\ (phase = "done" /\ result = "real" => bound = 1)
    /\ (phase = "unavailable" => runs = 0 /\ result = "unavailable" /\ bound = 0)

====
