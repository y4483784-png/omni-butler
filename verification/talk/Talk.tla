---- MODULE Talk ----

CONSTANT breakFollowupMidStep, breakStopKeepsSteer

VARIABLES loop, steer, followup, midStep, stopped, sawSteer, sawFollowup, sawStop, followupDuringStep
vars == <<loop, steer, followup, midStep, stopped, sawSteer, sawFollowup, sawStop, followupDuringStep>>

Init ==
    /\ loop = "idle"
    /\ steer = "none"
    /\ followup = "none"
    /\ midStep = FALSE
    /\ stopped = FALSE
    /\ sawSteer = FALSE
    /\ sawFollowup = FALSE
    /\ sawStop = FALSE
    /\ followupDuringStep = FALSE

SendSteer ==
    /\ ~stopped
    /\ steer # "pending"
    /\ steer' = "pending"
    /\ loop' = IF loop = "idle" THEN "running" ELSE loop
    /\ UNCHANGED <<followup, midStep, stopped, sawSteer, sawFollowup, sawStop, followupDuringStep>>

SendFollowup ==
    /\ ~stopped
    /\ followup # "pending"
    /\ followup' = "pending"
    /\ loop' = IF loop = "idle" THEN "running" ELSE loop
    /\ UNCHANGED <<steer, midStep, stopped, sawSteer, sawFollowup, sawStop, followupDuringStep>>

EnterStep ==
    /\ loop = "running"
    /\ ~midStep
    /\ ~stopped
    /\ midStep' = TRUE
    /\ UNCHANGED <<loop, steer, followup, stopped, sawSteer, sawFollowup, sawStop, followupDuringStep>>

TakeSteer ==
    /\ loop = "running"
    /\ midStep
    /\ steer = "pending"
    /\ ~stopped
    /\ steer' = "consumed"
    /\ sawSteer' = TRUE
    /\ midStep' = FALSE
    /\ UNCHANGED <<loop, followup, stopped, sawFollowup, sawStop, followupDuringStep>>

TakeFollowupMidStep ==
    /\ breakFollowupMidStep
    /\ loop = "running"
    /\ midStep
    /\ followup = "pending"
    /\ steer # "pending"
    /\ followup' = "consumed"
    /\ sawFollowup' = TRUE
    /\ followupDuringStep' = TRUE
    /\ UNCHANGED <<loop, steer, midStep, stopped, sawSteer, sawStop>>

FinishStep ==
    /\ loop = "running"
    /\ midStep
    /\ steer # "pending"
    /\ midStep' = FALSE
    /\ UNCHANGED <<loop, steer, followup, stopped, sawSteer, sawFollowup, sawStop, followupDuringStep>>

TakeFollowupAtEnd ==
    /\ loop = "running"
    /\ ~midStep
    /\ steer # "pending"
    /\ followup = "pending"
    /\ ~stopped
    /\ followup' = "consumed"
    /\ sawFollowup' = TRUE
    /\ UNCHANGED <<loop, steer, midStep, stopped, sawSteer, sawStop, followupDuringStep>>

Complete ==
    /\ loop = "running"
    /\ ~midStep
    /\ steer # "pending"
    /\ followup # "pending"
    /\ ~stopped
    /\ loop' = "idle"
    /\ UNCHANGED <<steer, followup, midStep, stopped, sawSteer, sawFollowup, sawStop, followupDuringStep>>

HardStop ==
    /\ loop = "running"
    /\ ~stopped
    /\ stopped' = TRUE
    /\ loop' = "stopped"
    /\ sawStop' = TRUE
    /\ steer' = IF steer = "pending" /\ ~breakStopKeepsSteer THEN "cancelled" ELSE steer
    /\ UNCHANGED <<followup, midStep, sawSteer, sawFollowup, followupDuringStep>>

Halt ==
    /\ stopped
    /\ UNCHANGED vars

Next ==
    \/ SendSteer
    \/ SendFollowup
    \/ EnterStep
    \/ TakeSteer
    \/ TakeFollowupMidStep
    \/ FinishStep
    \/ TakeFollowupAtEnd
    \/ Complete
    \/ HardStop
    \/ Halt

Spec == Init /\ [][Next]_vars

TypeOK ==
    /\ loop \in {"idle", "running", "stopped"}
    /\ steer \in {"none", "pending", "consumed", "cancelled"}
    /\ followup \in {"none", "pending", "consumed"}
    /\ midStep \in BOOLEAN
    /\ stopped \in BOOLEAN
    /\ sawSteer \in BOOLEAN
    /\ sawFollowup \in BOOLEAN
    /\ sawStop \in BOOLEAN
    /\ followupDuringStep \in BOOLEAN

SteerTakenAtStepBoundary == steer = "consumed" => sawSteer

FollowupOnlyWhenLoopWouldStop == ~followupDuringStep

HardStopWithdrawsUnconsumedSteer == sawStop /\ steer # "consumed" => steer \in {"none", "cancelled"}

====
