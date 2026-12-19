---- MODULE Device ----
EXTENDS Integers

VARIABLES device, owner, work, recreate

vars == <<device, owner, work, recreate>>

Init ==
  /\ device = "not_enrolled"
  /\ owner = "none"
  /\ work = "closed"
  /\ recreate = "none"

FirstLogin ==
  /\ device = "not_enrolled"
  /\ device' = "active"
  /\ owner' = "a"
  /\ work' = "open"
  /\ UNCHANGED recreate

WorkRefuse ==
  /\ device \in {"not_enrolled", "revoked"}
  /\ work' = "refused"
  /\ UNCHANGED <<device, owner, recreate>>

Rebind ==
  /\ device = "active"
  /\ owner = "a"
  /\ owner' = "b"
  /\ work' = "open"
  /\ UNCHANGED <<device, recreate>>

Revoke ==
  /\ device = "active"
  /\ device' = "revoked"
  /\ work' = "closed"
  /\ UNCHANGED <<owner, recreate>>

LoginKeepsRevoked ==
  /\ device = "revoked"
  /\ UNCHANGED vars

BrowserRecreate ==
  /\ device = "revoked"
  /\ recreate' = "refused"
  /\ UNCHANGED <<device, owner, work>>

SignedRecreate ==
  /\ device \in {"revoked", "not_enrolled"}
  /\ recreate' = "signed"
  /\ device' = "active"
  /\ owner' = "b"
  /\ work' = "open"

StaleSignature ==
  /\ recreate = "none"
  /\ recreate' = "refused"
  /\ UNCHANGED <<device, owner, work>>

Done ==
  /\ \/ work = "refused"
     \/ recreate = "refused"
     \/ /\ device = "active"
        /\ owner = "b"
  /\ UNCHANGED vars

Next ==
  \/ FirstLogin
  \/ WorkRefuse
  \/ Rebind
  \/ Revoke
  \/ LoginKeepsRevoked
  \/ BrowserRecreate
  \/ SignedRecreate
  \/ StaleSignature
  \/ Done

Spec == Init /\ [][Next]_vars

TypeOK ==
  /\ device \in {"not_enrolled", "active", "revoked"}
  /\ owner \in {"none", "a", "b"}
  /\ work \in {"closed", "open", "refused"}
  /\ recreate \in {"none", "signed", "refused"}

NoWorkBeforeEnroll ==
  device = "not_enrolled" => work # "open"

RevokedClosesWork ==
  device = "revoked" => work # "open"

ActiveHasOwner ==
  device = "active" => owner \in {"a", "b"}
====
