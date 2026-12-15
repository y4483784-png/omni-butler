---- MODULE BtRegistry ----
EXTENDS Integers

CONSTANT breakBridge, breakRefusal, breakConfirm, breakRead

VARIABLES kind, deferred, phase, bridges, claim, ran
vars == <<kind, deferred, phase, bridges, claim, ran>>

Kinds == {"read", "confirm", "invalid", "refused"}

Init ==
    /\ kind \in Kinds
    /\ deferred \in {0, 1}
    /\ phase = "start"
    /\ bridges = 0
    /\ claim = 0
    /\ ran = 0

\* job_tools. bridge_tool_defs returns nothing while deferred_count is 0.
\* breakBridge still appends the three bridge names.
Assemble ==
    /\ phase = "start"
    /\ phase' = "listed"
    /\ bridges' = IF breakBridge /\ deferred = 0 THEN 1 ELSE deferred
    /\ UNCHANGED <<kind, deferred, claim, ran>>

\* save_turn stores the call as pending.
Save ==
    /\ phase = "listed"
    /\ phase' = "saved"
    /\ UNCHANGED <<kind, deferred, bridges, claim, ran>>

\* record_dispatch_result. A schema or handoff refusal becomes a result.
Refuse ==
    /\ phase = "saved"
    /\ kind \in {"invalid", "refused"}
    /\ ~breakRefusal
    /\ phase' = "result"
    /\ claim' = 0
    /\ ran' = 0
    /\ UNCHANGED <<kind, deferred, bridges>>

\* breakRefusal opens a confirm claim instead of storing the result.
BadClaim ==
    /\ phase = "saved"
    /\ kind \in {"invalid", "refused"}
    /\ breakRefusal
    /\ phase' = "held"
    /\ claim' = 1
    /\ ran' = 0
    /\ UNCHANGED <<kind, deferred, bridges>>

\* claim_call is true, so _one_pass continues and does not call begin_read.
Hold ==
    /\ phase = "saved"
    /\ kind = "confirm"
    /\ ~breakConfirm
    /\ phase' = "held"
    /\ claim' = 1
    /\ ran' = 0
    /\ UNCHANGED <<kind, deferred, bridges>>

\* breakConfirm calls _invoke on a confirm row.
BadRun ==
    /\ phase = "saved"
    /\ kind = "confirm"
    /\ breakConfirm
    /\ phase' = "invoked"
    /\ claim' = 0
    /\ ran' = 1
    /\ UNCHANGED <<kind, deferred, bridges>>

\* begin_read then _invoke for a confirm=never server row.
Run ==
    /\ phase = "saved"
    /\ kind = "read"
    /\ ~breakRead
    /\ phase' = "invoked"
    /\ claim' = 0
    /\ ran' = 1
    /\ UNCHANGED <<kind, deferred, bridges>>

\* breakRead stores a result and never invokes the read.
BadDrop ==
    /\ phase = "saved"
    /\ kind = "read"
    /\ breakRead
    /\ phase' = "result"
    /\ claim' = 0
    /\ ran' = 0
    /\ UNCHANGED <<kind, deferred, bridges>>

\* open_cards after the pass, only for a call that was left pending.
Open ==
    /\ phase = "held"
    /\ phase' = "claimed"
    /\ UNCHANGED <<kind, deferred, bridges, claim, ran>>

Done ==
    /\ phase \in {"result", "claimed", "invoked"}
    /\ UNCHANGED vars

Next ==
    \/ Assemble
    \/ Save
    \/ Refuse
    \/ BadClaim
    \/ Hold
    \/ BadRun
    \/ Run
    \/ BadDrop
    \/ Open
    \/ Done

Spec == Init /\ [][Next]_vars

TypeOK ==
    /\ kind \in Kinds
    /\ deferred \in {0, 1}
    /\ phase \in {"start", "listed", "saved", "result", "held", "claimed", "invoked"}
    /\ bridges \in {0, 1}
    /\ claim \in {0, 1}
    /\ ran \in {0, 1}

\* Zero deferred rows means the model list has no tool_search, tool_describe, or tool_call.
BridgeHidden ==
    deferred = 0 => bridges = 0

\* A missing required argument or a handoff refusal does not open a claim and does not run.
NoClaimOnRefusal ==
    kind \in {"invalid", "refused"} =>
        claim = 0 /\ ran = 0 /\ phase \notin {"held", "claimed", "invoked"}

\* A confirm row waits for a card. It does not run.
ConfirmDoesNotRun ==
    kind = "confirm" /\ phase \in {"held", "claimed", "result", "invoked"} =>
        phase \in {"held", "claimed"} /\ claim = 1 /\ ran = 0

\* A server read still runs. Empty arguments are not a refusal.
ReadStillRuns ==
    kind = "read" /\ phase \in {"result", "held", "claimed", "invoked"} =>
        phase = "invoked" /\ claim = 0 /\ ran = 1

====
