---- MODULE Confirm ----
EXTENDS Integers

VARIABLES kind, card, claim, worker, result

vars == <<kind, card, claim, worker, result>>

Init ==
  /\ kind = "none"
  /\ card = "none"
  /\ claim = "none"
  /\ worker = "up"
  /\ result = "none"

ParkReadonly ==
  /\ kind = "none"
  /\ worker = "up"
  /\ kind' = "readonly"
  /\ claim' = "queued"
  /\ UNCHANGED <<card, worker, result>>

OpenCard ==
  /\ kind = "none"
  /\ worker = "up"
  /\ kind' = "confirm"
  /\ card' = "open"
  /\ claim' = "open"
  /\ UNCHANGED <<worker, result>>

ClaimReadonly ==
  /\ kind = "readonly"
  /\ claim = "queued"
  /\ worker = "up"
  /\ claim' = "claimed"
  /\ UNCHANGED <<kind, card, worker, result>>

FinishReadonly ==
  /\ kind = "readonly"
  /\ claim = "claimed"
  /\ worker = "up"
  /\ claim' = "done"
  /\ result' = "done"
  /\ UNCHANGED <<kind, card, worker>>

ConfirmCard ==
  /\ kind = "confirm"
  /\ card = "open"
  /\ worker = "up"
  /\ card' = "confirmed"
  /\ claim' = "armed"
  /\ UNCHANGED <<kind, worker, result>>

FinishConfirm ==
  /\ kind = "confirm"
  /\ claim = "armed"
  /\ worker = "up"
  /\ claim' = "written"
  /\ result' = "done"
  /\ UNCHANGED <<kind, card, worker>>

CrashAfterArm ==
  /\ claim = "armed"
  /\ worker = "up"
  /\ worker' = "down"
  /\ UNCHANGED <<kind, card, claim, result>>

RecoverLost ==
  /\ worker = "down"
  /\ claim = "armed"
  /\ worker' = "up"
  /\ claim' = "written"
  /\ result' = "lost"
  /\ UNCHANGED <<kind, card>>

CrashReadonly ==
  /\ kind = "readonly"
  /\ claim = "claimed"
  /\ worker = "up"
  /\ worker' = "down"
  /\ UNCHANGED <<kind, card, claim, result>>

RedoReadonly ==
  /\ worker = "down"
  /\ kind = "readonly"
  /\ claim = "claimed"
  /\ worker' = "up"
  /\ result' = "redo"
  /\ UNCHANGED <<kind, card, claim>>

WebConfirm ==
  /\ kind = "confirm"
  /\ card = "open"
  /\ result' = "denied"
  /\ UNCHANGED <<kind, card, claim, worker>>

Done ==
  /\ \/ result \in {"done", "lost", "denied"}
     \/ result = "redo" /\ claim = "claimed"
  /\ UNCHANGED vars

Next ==
  \/ ParkReadonly
  \/ OpenCard
  \/ ClaimReadonly
  \/ FinishReadonly
  \/ ConfirmCard
  \/ FinishConfirm
  \/ CrashAfterArm
  \/ RecoverLost
  \/ CrashReadonly
  \/ RedoReadonly
  \/ WebConfirm
  \/ Done

Spec == Init /\ [][Next]_vars

TypeOK ==
  /\ kind \in {"none", "readonly", "confirm"}
  /\ card \in {"none", "open", "confirmed"}
  /\ claim \in {"none", "queued", "claimed", "open", "armed", "written", "done"}
  /\ worker \in {"up", "down"}
  /\ result \in {"none", "done", "lost", "redo", "denied"}

ReadonlyNeedsNoCard ==
  kind = "readonly" => card = "none"

ConfirmNeedsCard ==
  kind = "confirm" => card \in {"open", "confirmed"}

LostOnlyAfterArmCrash ==
  result = "lost" => kind = "confirm" /\ claim = "written"
====
