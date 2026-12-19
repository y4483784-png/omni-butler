---- MODULE Update ----
EXTENDS Integers

VARIABLES channel, download, busy, away, hold, tries, install

vars == <<channel, download, busy, away, hold, tries, install>>

Init ==
  /\ channel = "missing"
  /\ download = "idle"
  /\ busy = "idle"
  /\ away = "here"
  /\ hold = "none"
  /\ tries = 0
  /\ install = "none"

SkipNoChannel ==
  /\ channel = "missing"
  /\ download = "idle"
  /\ download' = "skipped"
  /\ UNCHANGED <<channel, busy, away, hold, tries, install>>

FindChannel ==
  /\ channel = "missing"
  /\ download = "idle"
  /\ channel' = "present"
  /\ UNCHANGED <<download, busy, away, hold, tries, install>>

DownloadReady ==
  /\ channel = "present"
  /\ download = "idle"
  /\ download' = "ready"
  /\ UNCHANGED <<channel, busy, away, hold, tries, install>>

ChecksumFail ==
  /\ channel = "present"
  /\ download = "idle"
  /\ download' = "failed"
  /\ UNCHANGED <<channel, busy, away, hold, tries, install>>

SeeBusy ==
  /\ download = "ready"
  /\ busy = "idle"
  /\ hold = "none"
  /\ busy' = "hard"
  /\ UNCHANGED <<channel, download, away, hold, tries, install>>

SeeWaiting ==
  /\ download = "ready"
  /\ busy = "idle"
  /\ hold = "none"
  /\ busy' = "waiting"
  /\ UNCHANGED <<channel, download, away, hold, tries, install>>

WaitExpires ==
  /\ busy = "waiting"
  /\ busy' = "idle"
  /\ UNCHANGED <<channel, download, away, hold, tries, install>>

BusyClears ==
  /\ busy = "hard"
  /\ busy' = "idle"
  /\ UNCHANGED <<channel, download, away, hold, tries, install>>

GoAway ==
  /\ download = "ready"
  /\ away = "here"
  /\ away' = "away"
  /\ UNCHANGED <<channel, download, busy, hold, tries, install>>

TakeHold ==
  /\ download = "ready"
  /\ busy = "idle"
  /\ away = "away"
  /\ hold = "none"
  /\ tries < 3
  /\ hold' = "held"
  /\ UNCHANGED <<channel, download, busy, away, tries, install>>

HoldExpire ==
  /\ hold = "held"
  /\ hold' = "none"
  /\ UNCHANGED <<channel, download, busy, away, tries, install>>

QuietInstall ==
  /\ hold = "held"
  /\ install = "none"
  /\ install' = "quiet"
  /\ tries' = tries + 1
  /\ UNCHANGED <<channel, download, busy, away, hold>>

QuietFail ==
  /\ install = "quiet"
  /\ install' = "fallback"
  /\ UNCHANGED <<channel, download, busy, away, hold, tries>>

TriesExhausted ==
  /\ download = "ready"
  /\ tries = 3
  /\ install = "none"
  /\ install' = "stopped"
  /\ UNCHANGED <<channel, download, busy, away, hold, tries>>

HiddenReopen ==
  /\ install = "quiet"
  /\ install' = "reopened"
  /\ UNCHANGED <<channel, download, busy, away, hold, tries>>

Done ==
  /\ \/ download \in {"skipped", "failed"}
     \/ install \in {"fallback", "stopped", "reopened"}
  /\ UNCHANGED vars

Next ==
  \/ SkipNoChannel
  \/ FindChannel
  \/ DownloadReady
  \/ ChecksumFail
  \/ SeeBusy
  \/ SeeWaiting
  \/ WaitExpires
  \/ BusyClears
  \/ GoAway
  \/ TakeHold
  \/ HoldExpire
  \/ QuietInstall
  \/ QuietFail
  \/ TriesExhausted
  \/ HiddenReopen
  \/ Done

Spec == Init /\ [][Next]_vars

TypeOK ==
  /\ channel \in {"missing", "present"}
  /\ download \in {"idle", "ready", "skipped", "failed"}
  /\ busy \in {"idle", "hard", "waiting"}
  /\ away \in {"here", "away"}
  /\ hold \in {"none", "held", "expired"}
  /\ tries \in 0..3
  /\ install \in {"none", "quiet", "fallback", "stopped", "reopened"}

NoInstallWithoutChannel ==
  download = "skipped" => channel = "missing" /\ install = "none"

HoldNeedsQuiet ==
  hold = "held" => download = "ready" /\ busy = "idle" /\ away = "away"
====
