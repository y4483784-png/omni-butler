---- MODULE Startup ----
EXTENDS Integers

VARIABLES lock, identity, backend, worker, window, parent

vars == <<lock, identity, backend, worker, window, parent>>

Init ==
  /\ lock = "none"
  /\ identity = "none"
  /\ backend = "down"
  /\ worker = "down"
  /\ window = "none"
  /\ parent = "alive"

AcquireLock ==
  /\ lock = "none"
  /\ lock' = "held"
  /\ UNCHANGED <<identity, backend, worker, window, parent>>

RefuseLock ==
  /\ lock = "none"
  /\ lock' = "refused"
  /\ UNCHANGED <<identity, backend, worker, window, parent>>

LoadIdentity ==
  /\ lock = "held"
  /\ identity = "none"
  /\ identity' = "loaded"
  /\ window' = "start"
  /\ UNCHANGED <<lock, backend, worker, parent>>

IdentityFail ==
  /\ lock = "held"
  /\ identity = "none"
  /\ identity' = "failed"
  /\ window' = "start"
  /\ UNCHANGED <<lock, backend, worker, parent>>

StartBackend ==
  /\ identity = "loaded"
  /\ backend = "down"
  /\ parent = "alive"
  /\ window # "none"
  /\ backend' = "starting"
  /\ UNCHANGED <<lock, identity, worker, window, parent>>

BackendReady ==
  /\ backend = "starting"
  /\ backend' = "ready"
  /\ worker' = "running"
  /\ window' = "main"
  /\ UNCHANGED <<lock, identity, parent>>

BackendCrash ==
  /\ backend \in {"starting", "ready"}
  /\ parent = "alive"
  /\ backend' = "backoff"
  /\ worker' = "down"
  /\ UNCHANGED <<lock, identity, window, parent>>

BackendRetry ==
  /\ backend = "backoff"
  /\ backend' = "starting"
  /\ UNCHANGED <<lock, identity, worker, window, parent>>

BackendGiveUp ==
  /\ backend = "backoff"
  /\ backend' = "failed"
  /\ window' = "start"
  /\ UNCHANGED <<lock, identity, worker, parent>>

UserRetry ==
  /\ backend = "failed"
  /\ backend' = "starting"
  /\ window' = "start"
  /\ UNCHANGED <<lock, identity, worker, parent>>

WorkerCrash ==
  /\ worker = "running"
  /\ backend = "ready"
  /\ worker' = "down"
  /\ UNCHANGED <<lock, identity, backend, window, parent>>

WorkerRelaunch ==
  /\ worker = "down"
  /\ backend = "ready"
  /\ parent = "alive"
  /\ worker' = "running"
  /\ UNCHANGED <<lock, identity, backend, window, parent>>

RevokeWorker ==
  /\ worker = "running"
  /\ worker' = "paused"
  /\ UNCHANGED <<lock, identity, backend, window, parent>>

CloseToTray ==
  /\ window = "main"
  /\ backend = "ready"
  /\ window' = "tray"
  /\ UNCHANGED <<lock, identity, backend, worker, parent>>

ParentLost ==
  /\ parent = "alive"
  /\ backend \in {"starting", "ready", "backoff"}
  /\ parent' = "lost"
  /\ backend' = "down"
  /\ worker' = "down"
  /\ window' = "none"
  /\ UNCHANGED <<lock, identity>>

TrayExit ==
  /\ lock = "held"
  /\ window \in {"start", "main", "tray"}
  /\ parent = "alive"
  /\ window' = "none"
  /\ backend' = "down"
  /\ worker' = "down"
  /\ UNCHANGED <<lock, identity, parent>>

Done ==
  /\ \/ lock = "refused"
     \/ parent = "lost"
     \/ /\ lock = "held"
        /\ window = "none"
        /\ backend = "down"
  /\ UNCHANGED vars

Next ==
  \/ AcquireLock
  \/ RefuseLock
  \/ LoadIdentity
  \/ IdentityFail
  \/ StartBackend
  \/ BackendReady
  \/ BackendCrash
  \/ BackendRetry
  \/ BackendGiveUp
  \/ UserRetry
  \/ WorkerCrash
  \/ WorkerRelaunch
  \/ RevokeWorker
  \/ CloseToTray
  \/ ParentLost
  \/ TrayExit
  \/ Done

Spec == Init /\ [][Next]_vars

TypeOK ==
  /\ lock \in {"none", "held", "refused"}
  /\ identity \in {"none", "loaded", "failed"}
  /\ backend \in {"down", "starting", "ready", "backoff", "failed"}
  /\ worker \in {"down", "running", "paused"}
  /\ window \in {"none", "start", "main", "tray"}
  /\ parent \in {"alive", "lost"}

RefusedNeverStarts ==
  lock = "refused" => /\ identity = "none"
                      /\ backend = "down"
                      /\ worker = "down"

TrayKeepsBackend ==
  window = "tray" => parent = "alive" /\ backend \in {"ready", "backoff", "starting", "failed"}

ParentLossStopsChildren ==
  parent = "lost" => backend = "down" /\ worker = "down"
====
