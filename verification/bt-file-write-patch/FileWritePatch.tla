---- MODULE FileWritePatch ----
EXTENDS Integers

CONSTANT breakTwice, breakCrash, breakGuard, breakProtected, breakDevice

VARIABLES phase, ran, commitDevice, allow, place

vars == <<phase, ran, commitDevice, allow, place>>

Phase == {"shown", "committing", "armed", "stored", "done", "refused", "lost", "repeated"}
Allow == {"empty", "set"}
Place == {"ordinary", "outside", "protected"}
Device == {"none", "enrolled", "card"}

Init ==
  /\ phase = "shown"
  /\ ran = 0
  /\ commitDevice = "none"
  /\ allow \in Allow
  /\ place \in Place

blocked ==
  \/ (place = "protected" /\ ~breakProtected)
  \/ (place = "outside" /\ allow = "set" /\ ~breakGuard)

Click ==
  /\ phase = "shown"
  /\ phase' = "committing"
  /\ commitDevice' = IF breakDevice THEN "card" ELSE "enrolled"
  /\ UNCHANGED <<ran, allow, place>>

Arm ==
  /\ phase = "committing"
  /\ \/ commitDevice = "enrolled"
     \/ breakDevice
  /\ phase' = "armed"
  /\ UNCHANGED <<ran, commitDevice, allow, place>>

RejectDevice ==
  /\ phase = "committing"
  /\ commitDevice # "enrolled"
  /\ ~breakDevice
  /\ phase' = "refused"
  /\ UNCHANGED <<ran, commitDevice, allow, place>>

Pass ==
  /\ phase = "armed"
  /\ ~blocked
  /\ phase' = "stored"
  /\ ran' = ran + 1
  /\ UNCHANGED <<commitDevice, allow, place>>

Refuse ==
  /\ phase = "armed"
  /\ blocked
  /\ phase' = "refused"
  /\ UNCHANGED <<ran, commitDevice, allow, place>>

Finish ==
  /\ phase = "stored"
  /\ phase' = "done"
  /\ UNCHANGED <<ran, commitDevice, allow, place>>

Crash ==
  /\ phase = "armed"
  /\ phase' = "lost"
  /\ ran' = IF breakCrash THEN ran + 1 ELSE ran
  /\ UNCHANGED <<commitDevice, allow, place>>

Again ==
  /\ phase = "done"
  /\ phase' = "repeated"
  /\ ran' = IF breakTwice THEN ran + 1 ELSE ran
  /\ UNCHANGED <<commitDevice, allow, place>>

Done ==
  /\ phase \in {"refused", "lost", "repeated"}
  /\ UNCHANGED vars

Next ==
  \/ Click
  \/ Arm
  \/ RejectDevice
  \/ Pass
  \/ Refuse
  \/ Finish
  \/ Crash
  \/ Again
  \/ Done

Spec == Init /\ [][Next]_vars

TypeOK ==
  /\ phase \in Phase
  /\ ran \in 0..2
  /\ commitDevice \in Device
  /\ allow \in Allow
  /\ place \in Place

ConfirmedWrite ==
  /\ ran <= 1
  /\ (place = "protected" => ran = 0)
  /\ (place = "outside" /\ allow = "set" => ran = 0)
  /\ (commitDevice = "card" => ran = 0)
  /\ (phase = "lost" => ran = 0)
  /\ (phase \in {"stored", "done", "repeated"} => ran = 1 /\ commitDevice = "enrolled")

====
