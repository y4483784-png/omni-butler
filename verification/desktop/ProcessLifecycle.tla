---- MODULE ProcessLifecycle ----
\* A persistent non-PTY child is started with windows_detach_flags (CREATE_BREAKAWAY_FROM_JOB).
\* stopForRestart does not pass taskkill /t.
\* The next worker adopts it through adopt_processes, then recover_from_checkpoint.
EXTENDS Integers

CONSTANTS BreakLog, BreakStdin, BreakReuse

VARIABLES worker, nonpty, logStarted, pty, stdin, pidReused, signaled, kill

vars == <<worker, nonpty, logStarted, pty, stdin, pidReused, signaled, kill>>

Init ==
  /\ worker = "up"
  /\ nonpty = "none"
  /\ logStarted = FALSE
  /\ pty = "none"
  /\ stdin = "idle"
  /\ pidReused = FALSE
  /\ signaled = FALSE
  /\ kill = "none"

StartNonPty ==
  /\ worker = "up"
  /\ nonpty = "none"
  /\ nonpty' = "running"
  /\ logStarted' = ~BreakLog
  /\ UNCHANGED <<worker, pty, stdin, pidReused, signaled, kill>>

Crash ==
  /\ worker = "up"
  /\ worker' = "down"
  /\ pty' = IF pty = "live" THEN "dead" ELSE pty
  /\ stdin' = IF pty = "live" THEN "idle" ELSE stdin
  /\ UNCHANGED <<nonpty, logStarted, pidReused, signaled, kill>>

Restart ==
  /\ worker = "down"
  /\ worker' = "up"
  /\ UNCHANGED <<nonpty, logStarted, pty, stdin, pidReused, signaled, kill>>

KillNonPty ==
  /\ worker = "up"
  /\ nonpty = "running"
  /\ ~pidReused
  /\ nonpty' = "exited"
  /\ signaled' = TRUE
  /\ kill' = "matched"
  /\ UNCHANGED <<worker, logStarted, pty, stdin, pidReused>>

StartPty ==
  /\ worker = "up"
  /\ pty = "none"
  /\ pty' = "live"
  /\ UNCHANGED <<worker, nonpty, logStarted, stdin, pidReused, signaled, kill>>

Submit ==
  /\ worker = "up"
  /\ \/ pty = "live"
     \/ BreakStdin
  /\ stdin' = "accepted"
  /\ UNCHANGED <<worker, nonpty, logStarted, pty, pidReused, signaled, kill>>

SubmitRefused ==
  /\ pty # "live" \/ worker # "up"
  /\ stdin' = "refused"
  /\ UNCHANGED <<worker, nonpty, logStarted, pty, pidReused, signaled, kill>>

Reuse ==
  /\ ~pidReused
  /\ ~signaled
  /\ pidReused' = TRUE
  /\ UNCHANGED <<worker, nonpty, logStarted, pty, stdin, signaled, kill>>

KillReused ==
  /\ pidReused
  /\ ~signaled
  /\ kill' = "refused"
  /\ signaled' = BreakReuse
  /\ UNCHANGED <<worker, nonpty, logStarted, pty, stdin, pidReused>>

Done ==
  /\ nonpty = "exited" \/ kill = "refused"
  /\ UNCHANGED vars

Next ==
  \/ StartNonPty
  \/ Crash
  \/ Restart
  \/ KillNonPty
  \/ StartPty
  \/ Submit
  \/ SubmitRefused
  \/ Reuse
  \/ KillReused
  \/ Done

Spec == Init /\ [][Next]_vars

TypeOK ==
  /\ worker \in {"up", "down"}
  /\ nonpty \in {"none", "running", "exited"}
  /\ logStarted \in BOOLEAN
  /\ pty \in {"none", "live", "dead"}
  /\ stdin \in {"idle", "accepted", "refused"}
  /\ pidReused \in BOOLEAN
  /\ signaled \in BOOLEAN
  /\ kill \in {"none", "matched", "refused"}

NonPtySurvivesWorkerCrash ==
  worker = "down" /\ nonpty = "running" => logStarted

NonPtyOutputPersistedFromStart ==
  nonpty # "none" => logStarted

StdinRequiresLivePty ==
  stdin = "accepted" => pty = "live" /\ worker = "up"

NoPidReuseKill ==
  ~(pidReused /\ signaled)

====
