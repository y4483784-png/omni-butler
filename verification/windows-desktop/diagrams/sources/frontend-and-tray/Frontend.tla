---- MODULE Frontend ----
EXTENDS Integers

VARIABLES screen, drawer, width, poll, notice, login

vars == <<screen, drawer, width, poll, notice, login>>

Init ==
  /\ screen = "login"
  /\ drawer = "closed"
  /\ width = "wide"
  /\ poll = "off"
  /\ notice = "idle"
  /\ login = "off"

EnterShell ==
  /\ screen = "login"
  /\ screen' = "shell"
  /\ poll' = "on"
  /\ UNCHANGED <<drawer, width, notice, login>>

OpenDrawer ==
  /\ screen = "shell"
  /\ drawer = "closed"
  /\ width = "wide"
  /\ drawer' = "open"
  /\ UNCHANGED <<screen, width, poll, notice, login>>

NarrowHide ==
  /\ screen = "shell"
  /\ drawer = "open"
  /\ width = "wide"
  /\ width' = "narrow"
  /\ drawer' = "hidden"
  /\ UNCHANGED <<screen, poll, notice, login>>

WidenShow ==
  /\ screen = "shell"
  /\ drawer = "hidden"
  /\ width = "narrow"
  /\ width' = "wide"
  /\ drawer' = "open"
  /\ UNCHANGED <<screen, poll, notice, login>>

ShowNotice ==
  /\ screen = "shell"
  /\ poll = "on"
  /\ notice = "idle"
  /\ notice' = "shown"
  /\ UNCHANGED <<screen, drawer, width, poll, login>>

SuppressNotice ==
  /\ screen = "shell"
  /\ notice = "idle"
  /\ notice' = "suppressed"
  /\ UNCHANGED <<screen, drawer, width, poll, login>>

EnableLogin ==
  /\ screen = "shell"
  /\ login = "off"
  /\ login' = "on"
  /\ UNCHANGED <<screen, drawer, width, poll, notice>>

Done ==
  /\ screen = "shell"
  /\ \/ notice \in {"shown", "suppressed"}
     \/ login = "on"
     \/ drawer \in {"open", "hidden"}
  /\ UNCHANGED vars

Next ==
  \/ EnterShell
  \/ OpenDrawer
  \/ NarrowHide
  \/ WidenShow
  \/ ShowNotice
  \/ SuppressNotice
  \/ EnableLogin
  \/ Done

Spec == Init /\ [][Next]_vars

TypeOK ==
  /\ screen \in {"login", "shell"}
  /\ drawer \in {"closed", "open", "hidden"}
  /\ width \in {"wide", "narrow"}
  /\ poll \in {"off", "on"}
  /\ notice \in {"idle", "shown", "suppressed"}
  /\ login \in {"off", "on"}

ShellStartsPoll ==
  screen = "shell" => poll = "on"

NarrowHidesDrawer ==
  width = "narrow" /\ drawer = "hidden" => TRUE

LoginDefaultOff ==
  screen = "login" => login = "off"
====
