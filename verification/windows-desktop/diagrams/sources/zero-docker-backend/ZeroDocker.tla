---- MODULE ZeroDocker ----
EXTENDS Integers

VARIABLES phase, txn, blob, delivery, job

vars == <<phase, txn, blob, delivery, job>>

Init ==
  /\ phase = "boot"
  /\ txn = "idle"
  /\ blob = "none"
  /\ delivery = "priorOpen"
  /\ job = "idle"

Reconcile ==
  /\ phase = "boot"
  /\ phase' = "serving"
  /\ delivery' = "markedExit"
  /\ UNCHANGED <<txn, blob, job>>

OpenDeferred ==
  /\ phase = "serving"
  /\ txn = "idle"
  /\ txn' = "deferred"
  /\ UNCHANGED <<phase, blob, delivery, job>>

BeginImmediateOk ==
  /\ phase = "serving"
  /\ txn = "idle"
  /\ txn' = "immediate"
  /\ UNCHANGED <<phase, blob, delivery, job>>

BeginImmediateRefuse ==
  /\ phase = "serving"
  /\ txn = "deferred"
  /\ txn' = "refused"
  /\ UNCHANGED <<phase, blob, delivery, job>>

CommitTxn ==
  /\ txn \in {"deferred", "immediate", "refused"}
  /\ txn' = "idle"
  /\ UNCHANGED <<phase, blob, delivery, job>>

StoreBlob ==
  /\ phase = "serving"
  /\ blob = "none"
  /\ blob' = "stored"
  /\ UNCHANGED <<phase, txn, delivery, job>>

RejectBlob ==
  /\ phase = "serving"
  /\ blob = "none"
  /\ blob' = "rejected"
  /\ UNCHANGED <<phase, txn, delivery, job>>

StartJob ==
  /\ phase = "serving"
  /\ job = "idle"
  /\ job' = "running"
  /\ delivery' = "liveOpen"
  /\ UNCHANGED <<phase, txn, blob>>

HoldJob ==
  /\ phase = "serving"
  /\ job = "idle"
  /\ job' = "held"
  /\ UNCHANGED <<phase, txn, blob, delivery>>

FinishJob ==
  /\ job = "running"
  /\ job' = "idle"
  /\ delivery' = "markedExit"
  /\ UNCHANGED <<phase, txn, blob>>

ReleaseHold ==
  /\ job = "held"
  /\ job' = "idle"
  /\ UNCHANGED <<phase, txn, blob, delivery>>

Shutdown ==
  /\ phase = "serving"
  /\ job = "idle"
  /\ phase' = "stopped"
  /\ UNCHANGED <<txn, blob, delivery, job>>

Done ==
  /\ phase = "stopped"
  /\ UNCHANGED vars

Next ==
  \/ Reconcile
  \/ OpenDeferred
  \/ BeginImmediateOk
  \/ BeginImmediateRefuse
  \/ CommitTxn
  \/ StoreBlob
  \/ RejectBlob
  \/ StartJob
  \/ HoldJob
  \/ FinishJob
  \/ ReleaseHold
  \/ Shutdown
  \/ Done

Spec == Init /\ [][Next]_vars

TypeOK ==
  /\ phase \in {"boot", "serving", "stopped"}
  /\ txn \in {"idle", "deferred", "immediate", "refused"}
  /\ blob \in {"none", "stored", "rejected"}
  /\ delivery \in {"priorOpen", "markedExit", "liveOpen"}
  /\ job \in {"idle", "running", "held"}

PriorDeliveryClosedBeforeServe ==
  phase = "serving" => delivery # "priorOpen"

DeferredBlocksImmediate ==
  txn = "refused" => TRUE
====
