export const title = "A background command on this desktop";

export const colors = {
  Main: "blue",
  Aside: "orange",
};

export function state(v) {
  if (v.stdin === "accepted") return "Input accepted on the live terminal";
  if (v.stdin === "refused") return "Input refused";
  if (v.pidReused && v.kill === "refused") return "A reused process id was not signaled";
  if (v.worker === "down" && v.nonpty === "running") return "Worker crashed, the command keeps writing";
  if (v.nonpty === "running") return "Background command, log open from the start";
  if (v.nonpty === "exited") return "Command stopped";
  if (v.pty === "live" || v.pty === "dead") return "Live terminal";
  return "This desktop is ready";
}

export function group(v) {
  if (v.stdin === "accepted" || v.stdin === "refused") return "Aside";
  if (v.pidReused && v.kill === "refused") return "Aside";
  if (v.pty !== "none" && v.nonpty === "none") return "Aside";
  return "Main";
}

function ready(v) {
  return v.worker === "up" && v.nonpty === "none" && v.pty === "none" && v.stdin === "idle" && !(v.pidReused && v.kill === "refused");
}

export function step(action, from, to) {
  const name = String(action).split("(")[0];
  if (name === "StartNonPty" && ready(from) && to.nonpty === "running" && to.logStarted) {
    return "a background command starts and opens its log";
  }
  if (name === "Crash" && from.nonpty === "running" && from.worker === "up" && from.pty === "none" && from.stdin === "idle" && to.worker === "down") {
    return "the worker crashes and the command keeps writing";
  }
  if (name === "Restart" && from.worker === "down" && from.nonpty === "running" && from.pty === "none" && to.worker === "up") {
    return "the worker starts again and the command is still there";
  }
  if (name === "KillNonPty" && from.nonpty === "running" && from.worker === "up" && from.pty === "none" && to.nonpty === "exited") {
    return "the command is stopped";
  }
  if (name === "StartPty" && ready(from) && to.pty === "live") return "a live terminal opens";
  if (name === "Submit" && from.pty === "live" && from.nonpty === "none" && from.stdin === "idle" && !from.pidReused && to.stdin === "accepted") {
    return "input is sent to the live terminal";
  }
  if (name === "SubmitRefused" && ready(from) && to.stdin === "refused") return "input is refused";
  if (name === "KillReused" && ready(from) && to.kill === "refused") return "a reused process id is left alone";
  return null;
}
