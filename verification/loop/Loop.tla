---- MODULE Loop ----
EXTENDS Integers

CONSTANT
    breakSave, breakResult, breakWrite, breakForbid, breakStop, breakContinuation,
    breakDuplicate, breakEarlyModel, breakCancel, breakExpire, breakSecondLoop

VARIABLES
    constraint, step, stopped, saved, invoked, invoked2, web, terminal,
    nextModel, opened, write, confirms, due, crashed, enqueued,
    callId, callArgs, callPhase, callId2, callArgs2, callPhase2,
    volatile, readResult, readResult2, preCrashed, resumed,
    closed, owner, activeLoops,
    hlen, h1, h2, h3, h4, h5, h6, h7, h8, h9, h10, h11, h12

vars == <<
    constraint, step, stopped, saved, invoked, invoked2, web, terminal,
    nextModel, opened, write, confirms, due, crashed, enqueued,
    callId, callArgs, callPhase, callId2, callArgs2, callPhase2,
    volatile, readResult, readResult2, preCrashed, resumed,
    closed, owner, activeLoops,
    hlen, h1, h2, h3, h4, h5, h6, h7, h8, h9, h10, h11, h12
>>

Stamp(event, id, args, phase, vol, dueBit) ==
    [event |-> event, id |-> id, args |-> args, phase |-> phase, volatile |-> vol, due |-> dueBit]

EmptyMark == Stamp("none", "", "", "none", 0, FALSE)

MarkOK(mark) ==
    /\ mark.event \in {"none", "Save", "PreinvokeCrash", "Resume", "Invoke", "Deny", "Persist", "Model", "EarlyModel", "PostConfirmCrash", "Cancel", "Expire"}
    /\ mark.id \in {"", "read", "read2"}
    /\ mark.args \in {"", "kb", "web"}
    /\ mark.phase \in {"none", "pending", "running", "result", "cancelled", "expired"}
    /\ mark.volatile \in 0..1
    /\ mark.due \in BOOLEAN

Push(stamp) ==
    /\ hlen' = hlen + 1
    /\ h1' = IF hlen = 0 THEN stamp ELSE h1
    /\ h2' = IF hlen = 1 THEN stamp ELSE h2
    /\ h3' = IF hlen = 2 THEN stamp ELSE h3
    /\ h4' = IF hlen = 3 THEN stamp ELSE h4
    /\ h5' = IF hlen = 4 THEN stamp ELSE h5
    /\ h6' = IF hlen = 5 THEN stamp ELSE h6
    /\ h7' = IF hlen = 6 THEN stamp ELSE h7
    /\ h8' = IF hlen = 7 THEN stamp ELSE h8
    /\ h9' = IF hlen = 8 THEN stamp ELSE h9
    /\ h10' = IF hlen = 9 THEN stamp ELSE h10
    /\ h11' = IF hlen = 10 THEN stamp ELSE h11
    /\ h12' = IF hlen = 11 THEN stamp ELSE h12

preinvokeReady ==
    /\ step = 1
    /\ callPhase = "pending"
    /\ ~preCrashed
    /\ invoked = 0
    /\ invoked2 = 0

livePass == ~preCrashed \/ resumed

invokeReady ==
    /\ step = 1
    /\ callPhase = "pending"
    /\ livePass
    /\ ~breakEarlyModel

invokeReady2 ==
    /\ step = 1
    /\ callPhase2 = "pending"
    /\ livePass
    /\ ~breakEarlyModel

invokeOnce == invokeReady /\ ~breakDuplicate

invokeTwice ==
    /\ invokeReady
    /\ breakDuplicate
    /\ resumed
    /\ constraint = "allow"

webEffect ==
    IF constraint = "allow" THEN 1 ELSE IF breakForbid THEN 1 ELSE 0

invokedEffect2 ==
    IF constraint = "allow" THEN 1 ELSE 0

bothRead == readResult = 1 /\ readResult2 = 1

Init ==
    /\ constraint \in {"allow", "forbid"}
    /\ step = 0
    /\ stopped = FALSE
    /\ saved = 0
    /\ invoked = 0
    /\ invoked2 = 0
    /\ web = 0
    /\ terminal = 0
    /\ nextModel = 0
    /\ opened = FALSE
    /\ write = 0
    /\ confirms = 0
    /\ due = FALSE
    /\ crashed = FALSE
    /\ enqueued = FALSE
    /\ callId = ""
    /\ callArgs = ""
    /\ callPhase = "none"
    /\ callId2 = ""
    /\ callArgs2 = ""
    /\ callPhase2 = "none"
    /\ volatile = 1
    /\ readResult = 0
    /\ readResult2 = 0
    /\ preCrashed = FALSE
    /\ resumed = FALSE
    /\ closed = "none"
    /\ owner = "session"
    /\ activeLoops = 1
    /\ hlen = 0
    /\ h1 = EmptyMark
    /\ h2 = EmptyMark
    /\ h3 = EmptyMark
    /\ h4 = EmptyMark
    /\ h5 = EmptyMark
    /\ h6 = EmptyMark
    /\ h7 = EmptyMark
    /\ h8 = EmptyMark
    /\ h9 = EmptyMark
    /\ h10 = EmptyMark
    /\ h11 = EmptyMark
    /\ h12 = EmptyMark

Save ==
    \/ /\ step = 0 /\ ~breakSave /\ ~breakStop
       /\ step' = 1
       /\ saved' = 2
       /\ callId' = "read"
       /\ callArgs' = "kb"
       /\ callPhase' = "pending"
       /\ callId2' = "read2"
       /\ callArgs2' = "web"
       /\ callPhase2' = "pending"
       /\ activeLoops' = IF breakSecondLoop THEN 2 ELSE 1
       /\ Push(Stamp("Save", "read", "kb", "pending", volatile, due))
       /\ UNCHANGED <<constraint, stopped, invoked, invoked2, web, terminal, nextModel, opened, write, confirms, due, crashed, enqueued, volatile, readResult, readResult2, preCrashed, resumed, closed, owner>>
    \/ /\ step = 0 /\ ~breakSave /\ ~breakStop
       /\ step' = 8
       /\ stopped' = TRUE
       /\ UNCHANGED <<constraint, saved, invoked, invoked2, web, terminal, nextModel, opened, write, confirms, due, crashed, enqueued, callId, callArgs, callPhase, callId2, callArgs2, callPhase2, volatile, readResult, readResult2, preCrashed, resumed, closed, hlen, h1, h2, h3, h4, h5, h6, h7, h8, h9, h10, h11, h12, owner, activeLoops>>
    \/ /\ step = 0 /\ breakSave /\ ~breakStop
       /\ step' = 8
       /\ invoked' = 1
       /\ UNCHANGED <<constraint, stopped, saved, invoked2, web, terminal, nextModel, opened, write, confirms, due, crashed, enqueued, callId, callArgs, callPhase, callId2, callArgs2, callPhase2, volatile, readResult, readResult2, preCrashed, resumed, closed, hlen, h1, h2, h3, h4, h5, h6, h7, h8, h9, h10, h11, h12, owner, activeLoops>>
    \/ /\ step = 0 /\ breakStop
       /\ step' = 8
       /\ stopped' = TRUE
       /\ saved' = 2
       /\ invoked' = 1
       /\ UNCHANGED <<constraint, invoked2, web, terminal, nextModel, opened, write, confirms, due, crashed, enqueued, callId, callArgs, callPhase, callId2, callArgs2, callPhase2, volatile, readResult, readResult2, preCrashed, resumed, closed, hlen, h1, h2, h3, h4, h5, h6, h7, h8, h9, h10, h11, h12, owner, activeLoops>>
    \/ /\ step # 0
       /\ UNCHANGED vars

CrashBeforeInvoke ==
    \/ /\ preinvokeReady
       /\ preCrashed' = TRUE
       /\ volatile' = 0
       /\ Push(Stamp("PreinvokeCrash", callId, callArgs, "pending", 0, due))
       /\ UNCHANGED <<constraint, step, stopped, saved, invoked, invoked2, web, terminal, nextModel, opened, write, confirms, due, crashed, enqueued, callId, callArgs, callPhase, callId2, callArgs2, callPhase2, readResult, readResult2, resumed, closed, owner, activeLoops>>
    \/ /\ ~preinvokeReady
       /\ UNCHANGED vars

Resume ==
    \/ /\ preCrashed /\ ~resumed /\ step = 1 /\ callPhase = "pending" /\ volatile = 0
       /\ resumed' = TRUE
       /\ volatile' = 1
       /\ Push(Stamp("Resume", callId, callArgs, "pending", 1, due))
       /\ UNCHANGED <<constraint, step, stopped, saved, invoked, invoked2, web, terminal, nextModel, opened, write, confirms, due, crashed, enqueued, callId, callArgs, callPhase, callId2, callArgs2, callPhase2, readResult, readResult2, preCrashed, closed, owner, activeLoops>>
    \/ /\ ~(preCrashed /\ ~resumed /\ step = 1 /\ callPhase = "pending" /\ volatile = 0)
       /\ UNCHANGED vars

Invoke ==
    \/ /\ invokeOnce
       /\ invoked' = 1
       /\ callPhase' = "running"
       /\ Push(Stamp("Invoke", callId, callArgs, "running", volatile, due))
       /\ UNCHANGED <<constraint, step, stopped, saved, invoked2, web, terminal, nextModel, opened, write, confirms, due, crashed, enqueued, callId, callArgs, callId2, callArgs2, callPhase2, volatile, readResult, readResult2, preCrashed, resumed, closed, owner, activeLoops>>
    \/ /\ invokeTwice
       /\ invoked' = 2
       /\ callPhase' = "running"
       /\ Push(Stamp("Invoke", callId, callArgs, "running", volatile, due))
       /\ UNCHANGED <<constraint, step, stopped, saved, invoked2, web, terminal, nextModel, opened, write, confirms, due, crashed, enqueued, callId, callArgs, callId2, callArgs2, callPhase2, volatile, readResult, readResult2, preCrashed, resumed, closed, owner, activeLoops>>
    \/ /\ ~invokeOnce /\ ~invokeTwice
       /\ UNCHANGED vars

Invoke2 ==
    \/ /\ invokeReady2 /\ invoked2 = 0
       /\ invoked2' = invokedEffect2
       /\ web' = webEffect
       /\ callPhase2' = "running"
       /\ Push(Stamp(IF invokedEffect2 = 1 THEN "Invoke" ELSE "Deny", callId2, callArgs2, "running", volatile, due))
       /\ UNCHANGED <<constraint, step, stopped, saved, invoked, terminal, nextModel, opened, write, confirms, due, crashed, enqueued, callId, callArgs, callPhase, callId2, callArgs2, volatile, readResult, readResult2, preCrashed, resumed, closed, owner, activeLoops>>
    \/ /\ ~(invokeReady2 /\ invoked2 = 0)
       /\ UNCHANGED vars

Persist ==
    \/ /\ step = 1 /\ callPhase = "running" /\ readResult = 0 /\ ~breakResult
       /\ readResult' = 1
       /\ callPhase' = "result"
       /\ step' = IF readResult2 = 1 THEN 2 ELSE 1
       /\ terminal' = IF readResult2 = 1 THEN 1 ELSE terminal
       /\ Push(Stamp("Persist", callId, callArgs, "result", volatile, due))
       /\ UNCHANGED <<constraint, stopped, saved, invoked, invoked2, web, nextModel, opened, write, confirms, due, crashed, enqueued, callId, callArgs, callId2, callArgs2, callPhase2, volatile, readResult2, preCrashed, resumed, closed, owner, activeLoops>>
    \/ /\ step = 1 /\ callPhase = "running" /\ readResult = 0 /\ breakResult
       /\ step' = 8
       /\ terminal' = 1
       /\ nextModel' = 1
       /\ readResult' = 1
       /\ readResult2' = 1
       /\ callPhase' = "result"
       /\ Push(Stamp("Persist", callId, callArgs, "result", volatile, due))
       /\ UNCHANGED <<constraint, stopped, saved, invoked, invoked2, web, opened, write, confirms, due, crashed, enqueued, callId, callArgs, callId2, callArgs2, callPhase2, volatile, preCrashed, resumed, closed, owner, activeLoops>>
    \/ /\ ~(step = 1 /\ callPhase = "running" /\ readResult = 0)
       /\ UNCHANGED vars

Persist2 ==
    \/ /\ step = 1 /\ callPhase2 = "running" /\ readResult2 = 0 /\ ~breakResult
       /\ readResult2' = 1
       /\ callPhase2' = "result"
       /\ step' = IF readResult = 1 THEN 2 ELSE 1
       /\ terminal' = IF readResult = 1 THEN 1 ELSE terminal
       /\ Push(Stamp("Persist", callId2, callArgs2, "result", volatile, due))
       /\ UNCHANGED <<constraint, stopped, saved, invoked, invoked2, web, nextModel, opened, write, confirms, due, crashed, enqueued, callId, callArgs, callPhase, callId2, callArgs2, volatile, readResult, preCrashed, resumed, closed, owner, activeLoops>>
    \/ /\ ~(step = 1 /\ callPhase2 = "running" /\ readResult2 = 0)
       /\ UNCHANGED vars

RequestBeforeSavedResult ==
    \/ /\ breakEarlyModel /\ preCrashed /\ resumed /\ step = 1 /\ callPhase = "pending" /\ readResult = 0
       /\ step' = 8
       /\ nextModel' = 1
       /\ terminal' = 2
       /\ Push(Stamp("EarlyModel", callId, callArgs, callPhase, volatile, due))
       /\ UNCHANGED <<constraint, stopped, saved, invoked, invoked2, web, opened, write, confirms, due, crashed, enqueued, callId, callArgs, callPhase, callId2, callArgs2, callPhase2, volatile, readResult, readResult2, preCrashed, resumed, closed, owner, activeLoops>>
    \/ /\ ~(breakEarlyModel /\ preCrashed /\ resumed /\ step = 1 /\ callPhase = "pending" /\ readResult = 0)
       /\ UNCHANGED vars

Open ==
    \/ /\ step = 2 /\ bothRead /\ ~breakWrite
       /\ step' = 3
       /\ opened' = TRUE
       /\ closed' = "awaiting"
       /\ UNCHANGED <<constraint, stopped, saved, invoked, invoked2, web, terminal, nextModel, write, confirms, due, crashed, enqueued, callId, callArgs, callPhase, callId2, callArgs2, callPhase2, volatile, readResult, readResult2, preCrashed, resumed, hlen, h1, h2, h3, h4, h5, h6, h7, h8, h9, h10, h11, h12, owner, activeLoops>>
    \/ /\ step = 2 /\ bothRead /\ breakWrite
       /\ step' = 8
       /\ opened' = TRUE
       /\ write' = 1
       /\ UNCHANGED <<constraint, stopped, saved, invoked, invoked2, web, terminal, nextModel, confirms, due, crashed, enqueued, callId, callArgs, callPhase, callId2, callArgs2, callPhase2, volatile, readResult, readResult2, preCrashed, resumed, closed, hlen, h1, h2, h3, h4, h5, h6, h7, h8, h9, h10, h11, h12, owner, activeLoops>>
    \/ /\ ~(step = 2 /\ bothRead)
       /\ UNCHANGED vars

Confirm ==
    \/ /\ step = 3 /\ closed = "awaiting"
       /\ step' = 4
       /\ confirms' = 1
       /\ write' = 1
       /\ terminal' = 2
       /\ due' = TRUE
       /\ closed' = "confirm"
       /\ UNCHANGED <<constraint, stopped, saved, invoked, invoked2, web, nextModel, opened, crashed, enqueued, callId, callArgs, callPhase, callId2, callArgs2, callPhase2, volatile, readResult, readResult2, preCrashed, resumed, hlen, h1, h2, h3, h4, h5, h6, h7, h8, h9, h10, h11, h12, owner, activeLoops>>
    \/ /\ ~(step = 3 /\ closed = "awaiting")
       /\ UNCHANGED vars

CancelConfirm ==
    \/ /\ step = 3 /\ closed = "awaiting" /\ ~breakCancel
       /\ step' = 9
       /\ closed' = "cancel"
       /\ terminal' = 2
       /\ due' = TRUE
       /\ callPhase' = "cancelled"
       /\ Push(Stamp("Cancel", callId, callArgs, "cancelled", volatile, TRUE))
       /\ UNCHANGED <<constraint, stopped, saved, invoked, invoked2, web, nextModel, opened, write, confirms, crashed, enqueued, callId, callArgs, callId2, callArgs2, callPhase2, volatile, readResult, readResult2, preCrashed, resumed, owner, activeLoops>>
    \/ /\ step = 3 /\ closed = "awaiting" /\ breakCancel
       /\ step' = 9
       /\ closed' = "cancel"
       /\ terminal' = 2
       /\ due' = TRUE
       /\ write' = 1
       /\ confirms' = 1
       /\ callPhase' = "cancelled"
       /\ Push(Stamp("Cancel", callId, callArgs, "cancelled", volatile, TRUE))
       /\ UNCHANGED <<constraint, stopped, saved, invoked, invoked2, web, nextModel, opened, crashed, enqueued, callId, callArgs, callId2, callArgs2, callPhase2, volatile, readResult, readResult2, preCrashed, resumed, owner, activeLoops>>
    \/ /\ ~(step = 3 /\ closed = "awaiting")
       /\ UNCHANGED vars

ExpireConfirm ==
    \/ /\ step = 3 /\ closed = "awaiting" /\ ~breakExpire
       /\ step' = 10
       /\ closed' = "expire"
       /\ terminal' = 2
       /\ due' = TRUE
       /\ callPhase' = "expired"
       /\ Push(Stamp("Expire", callId, callArgs, "expired", volatile, TRUE))
       /\ UNCHANGED <<constraint, stopped, saved, invoked, invoked2, web, nextModel, opened, write, confirms, crashed, enqueued, callId, callArgs, callId2, callArgs2, callPhase2, volatile, readResult, readResult2, preCrashed, resumed, owner, activeLoops>>
    \/ /\ step = 3 /\ closed = "awaiting" /\ breakExpire
       /\ step' = 10
       /\ closed' = "expire"
       /\ terminal' = 2
       /\ due' = TRUE
       /\ write' = 1
       /\ confirms' = 1
       /\ callPhase' = "expired"
       /\ Push(Stamp("Expire", callId, callArgs, "expired", volatile, TRUE))
       /\ UNCHANGED <<constraint, stopped, saved, invoked, invoked2, web, nextModel, opened, crashed, enqueued, callId, callArgs, callId2, callArgs2, callPhase2, volatile, readResult, readResult2, preCrashed, resumed, owner, activeLoops>>
    \/ /\ ~(step = 3 /\ closed = "awaiting")
       /\ UNCHANGED vars

ConfirmAgain ==
    \/ /\ step = 4
       /\ step' = 5
       /\ confirms' = 2
       /\ UNCHANGED <<constraint, stopped, saved, invoked, invoked2, web, terminal, nextModel, opened, write, due, crashed, enqueued, callId, callArgs, callPhase, callId2, callArgs2, callPhase2, volatile, readResult, readResult2, preCrashed, resumed, closed, hlen, h1, h2, h3, h4, h5, h6, h7, h8, h9, h10, h11, h12, owner, activeLoops>>
    \/ /\ step # 4
       /\ UNCHANGED vars

RequestAfterTools ==
    \/ /\ step = 5 /\ terminal = 2 /\ bothRead
       /\ step' = 6
       /\ nextModel' = 1
       /\ Push(Stamp("Model", callId, callArgs, callPhase, volatile, due))
       /\ UNCHANGED <<constraint, stopped, saved, invoked, invoked2, web, terminal, opened, write, confirms, due, crashed, enqueued, callId, callArgs, callPhase, callId2, callArgs2, callPhase2, volatile, readResult, readResult2, preCrashed, resumed, closed, owner, activeLoops>>
    \/ /\ ~(step = 5 /\ terminal = 2 /\ bothRead)
       /\ UNCHANGED vars

Crash ==
    \/ /\ step = 6 /\ ~breakContinuation
       /\ step' = 7
       /\ crashed' = TRUE
       /\ due' = TRUE
       /\ volatile' = 0
       /\ Push(Stamp("PostConfirmCrash", callId, callArgs, callPhase, 0, TRUE))
       /\ UNCHANGED <<constraint, stopped, saved, invoked, invoked2, web, terminal, nextModel, opened, write, confirms, enqueued, callId, callArgs, callPhase, callId2, callArgs2, callPhase2, readResult, readResult2, preCrashed, resumed, closed, owner, activeLoops>>
    \/ /\ step = 6 /\ breakContinuation
       /\ step' = 7
       /\ crashed' = TRUE
       /\ due' = FALSE
       /\ volatile' = 0
       /\ Push(Stamp("PostConfirmCrash", callId, callArgs, callPhase, 0, FALSE))
       /\ UNCHANGED <<constraint, stopped, saved, invoked, invoked2, web, terminal, nextModel, opened, write, confirms, enqueued, callId, callArgs, callPhase, callId2, callArgs2, callPhase2, readResult, readResult2, preCrashed, resumed, closed, owner, activeLoops>>
    \/ /\ step # 6
       /\ UNCHANGED vars

Next ==
    \/ Save
    \/ CrashBeforeInvoke
    \/ Resume
    \/ Invoke
    \/ Invoke2
    \/ Persist
    \/ Persist2
    \/ RequestBeforeSavedResult
    \/ Open
    \/ Confirm
    \/ CancelConfirm
    \/ ExpireConfirm
    \/ ConfirmAgain
    \/ RequestAfterTools
    \/ Crash

Spec == Init /\ [][Next]_vars

TypeOK ==
    /\ constraint \in {"allow", "forbid"}
    /\ step \in 0..10
    /\ stopped \in BOOLEAN
    /\ saved \in 0..2
    /\ invoked \in 0..2
    /\ invoked2 \in 0..2
    /\ web \in 0..1
    /\ terminal \in 0..2
    /\ nextModel \in 0..1
    /\ opened \in BOOLEAN
    /\ write \in 0..1
    /\ confirms \in 0..2
    /\ due \in BOOLEAN
    /\ crashed \in BOOLEAN
    /\ enqueued = FALSE
    /\ callId \in {"", "read"}
    /\ callArgs \in {"", "kb"}
    /\ callPhase \in {"none", "pending", "running", "result", "cancelled", "expired"}
    /\ callId2 \in {"", "read2"}
    /\ callArgs2 \in {"", "web"}
    /\ callPhase2 \in {"none", "pending", "running", "result"}
    /\ volatile \in 0..1
    /\ readResult \in 0..1
    /\ readResult2 \in 0..1
    /\ preCrashed \in BOOLEAN
    /\ resumed \in BOOLEAN
    /\ closed \in {"none", "awaiting", "confirm", "cancel", "expire"}
    /\ owner = "session"
    /\ activeLoops \in 0..2
    /\ hlen \in 0..12
    /\ MarkOK(h1) /\ MarkOK(h2) /\ MarkOK(h3) /\ MarkOK(h4)
    /\ MarkOK(h5) /\ MarkOK(h6) /\ MarkOK(h7) /\ MarkOK(h8)
    /\ MarkOK(h9) /\ MarkOK(h10) /\ MarkOK(h11) /\ MarkOK(h12)

SaveBeforeExecute == (invoked = 0 /\ invoked2 = 0) \/ saved = 2

ResultBeforeNextModel == nextModel = 0 \/ terminal = 2

WriteWaitsForClaim ==
    /\ write <= confirms
    /\ (opened /\ confirms = 0) => write = 0

ForbidWebBlocksSearch == constraint = "forbid" => web = 0

StoppedJobDoesNotExecute == stopped => invoked = 0 /\ invoked2 = 0 /\ nextModel = 0

ContinuationDueSurvivesCrash == crashed => due /\ ~enqueued

OneProviderInvoke == invoked <= 1 /\ invoked2 <= 1

SavedResultBeforeModel == nextModel = 0 \/ (readResult = 1 /\ readResult2 = 1)

CancelledConfirmNeverExecutes == closed = "cancel" => write = 0 /\ callPhase = "cancelled"

ExpiredConfirmNeverExecutes == closed = "expire" => write = 0 /\ callPhase = "expired"

OneActiveLoopPerSession == owner = "session" /\ activeLoops <= 1

OrderedPair(earlier, later) ==
    /\ earlier.event = "Model"
    /\ later.event = "PostConfirmCrash"
    /\ later.due = TRUE
    /\ later.volatile = 0
    /\ earlier.id = later.id
    /\ earlier.args = later.args

WitnessOrderedResume ==
    ~(
        /\ h1.event = "Save"
        /\ h2.event = "PreinvokeCrash"
        /\ h3.event = "Resume"
        /\ h1.id = "read"
        /\ h1.args = "kb"
        /\ h1.phase = "pending"
        /\ h2.id = h1.id
        /\ h2.args = h1.args
        /\ h2.phase = "pending"
        /\ h2.volatile = 0
        /\ h3.id = h2.id
        /\ h3.args = h2.args
        /\ h3.phase = "pending"
        /\ h3.volatile = 1
        /\ readResult = 1
        /\ readResult2 = 1
        /\ nextModel = 1
        /\ \/ /\ h4.event = "Invoke" /\ h4.id = "read"
           \/ /\ h4.event = "Invoke" /\ h4.id = "read2"
           \/ /\ h4.event = "Deny" /\ h4.id = "read2"
    )

WitnessPostConfirmCrash ==
    ~(
        \/ OrderedPair(h4, h5)
        \/ OrderedPair(h5, h6)
        \/ OrderedPair(h6, h7)
        \/ OrderedPair(h7, h8)
        \/ OrderedPair(h8, h9)
        \/ OrderedPair(h9, h10)
        \/ OrderedPair(h10, h11)
        \/ OrderedPair(h11, h12)
    )

====
