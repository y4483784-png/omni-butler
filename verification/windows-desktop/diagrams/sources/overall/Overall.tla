---- MODULE Overall ----
EXTENDS Integers

VARIABLES lock, shell, window, children, update

vars == <<lock, shell, window, children, update>>

Init ==
  /\ lock = "none"
  /\ shell = "idle"
  /\ window = "none"
  /\ children = "down"
  /\ update = "idle"

AcquireLock ==
  /\ lock = "none"
  /\ lock' = "held"
  /\ UNCHANGED <<shell, window, children, update>>

RefuseLock ==
  /\ lock = "none"
  /\ lock' = "refused"
  /\ shell' = "quit"
  /\ UNCHANGED <<window, children, update>>

StartBoot ==
  /\ lock = "held"
  /\ shell = "idle"
  /\ shell' = "booting"
  /\ window' = "start"
  /\ UNCHANGED <<lock, children, update>>

BootFail ==
  /\ shell = "booting"
  /\ shell' = "failed"
  /\ UNCHANGED <<lock, window, children, update>>

RetryBoot ==
  /\ shell = "failed"
  /\ shell' = "booting"
  /\ window' = "start"
  /\ children' = "down"
  /\ UNCHANGED <<lock, update>>

BackendReady ==
  /\ shell = "booting"
  /\ shell' = "ready"
  /\ window' = "main"
  /\ children' = "up"
  /\ UNCHANGED <<lock, update>>

CloseToTray ==
  /\ shell = "ready"
  /\ window = "main"
  /\ window' = "tray"
  /\ UNCHANGED <<lock, shell, children, update>>

ReopenMain ==
  /\ shell = "ready"
  /\ window = "tray"
  /\ window' = "main"
  /\ UNCHANGED <<lock, shell, children, update>>

ChildCrash ==
  /\ shell = "ready"
  /\ children = "up"
  /\ children' = "down"
  /\ shell' = "booting"
  /\ UNCHANGED <<lock, window, update>>

ParentLost ==
  /\ children = "up"
  /\ shell \in {"ready", "booting"}
  /\ children' = "down"
  /\ shell' = "failed"
  /\ UNCHANGED <<lock, window, update>>

QuietInstall ==
  /\ shell = "ready"
  /\ update = "idle"
  /\ children = "up"
  /\ update' = "installing"
  /\ shell' = "quitting"
  /\ children' = "down"
  /\ UNCHANGED <<lock, window>>

InstallDone ==
  /\ update = "installing"
  /\ update' = "done"
  /\ shell' = "ready"
  /\ children' = "up"
  /\ UNCHANGED <<lock, window>>

TrayExit ==
  /\ shell \in {"ready", "failed", "booting"}
  /\ lock = "held"
  /\ shell' = "quitting"
  /\ UNCHANGED <<lock, window, children, update>>

QuitDone ==
  /\ shell = "quitting"
  /\ shell' = "quit"
  /\ children' = "down"
  /\ window' = "none"
  /\ UNCHANGED <<lock, update>>

Done ==
  /\ shell = "quit"
  /\ UNCHANGED vars

Next ==
  \/ AcquireLock
  \/ RefuseLock
  \/ StartBoot
  \/ BootFail
  \/ RetryBoot
  \/ BackendReady
  \/ CloseToTray
  \/ ReopenMain
  \/ ChildCrash
  \/ ParentLost
  \/ QuietInstall
  \/ InstallDone
  \/ TrayExit
  \/ QuitDone
  \/ Done

Spec == Init /\ [][Next]_vars

TypeOK ==
  /\ lock \in {"none", "held", "refused"}
  /\ shell \in {"idle", "booting", "ready", "failed", "quitting", "quit"}
  /\ window \in {"none", "start", "main", "tray"}
  /\ children \in {"down", "up"}
  /\ update \in {"idle", "installing", "done"}

RefusedNeverBoots ==
  lock = "refused" => /\ shell = "quit"
                      /\ children = "down"
                      /\ window = "none"

TrayKeepsChildren ==
  window = "tray" => lock = "held" /\ shell \in {"ready", "booting", "failed", "quitting"}

QuitStopsChildren ==
  shell = "quit" => children = "down"
====
