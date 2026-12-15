export const title = "Read a file on this desktop";

export const colors = {
  Ask: "blue",
  Pickup: "teal",
  Read: "yellow",
  Result: "tan",
  Aside: "orange",
};

export function state(v) {
  if (v.phase === "offered") return "The model asks for a file";
  if (v.phase === "unavailable") return "No desktop is registered";
  if (v.phase === "queued") return "Waiting for this desktop";
  if (v.phase === "claimed") return "This desktop claimed the read";
  if ((v.phase === "reading" || v.phase === "ran") && v.retried) return "This desktop reads the file once more";
  if (v.phase === "reading" || v.phase === "ran") return "This desktop reads the file";
  if (v.phase === "down" && v.retried) return "The desktop crashed again";
  if (v.phase === "down") return "The desktop crashed during the read";
  if (v.phase === "refused") return "The path is outside the allowlist";
  if (v.phase === "lost") return "The output was lost";
  if (v.phase === "stored" || (v.phase === "done" && v.result === "real")) return "The model sees the file";
  if (v.phase === "done" && v.result === "outside") return "The model sees the refusal";
  if (v.phase === "done" && v.result === "lost") return "The model sees the lost output";
  return "Other";
}

export function group(v) {
  if (v.phase === "offered") return "Ask";
  if (v.phase === "queued" || v.phase === "claimed") return "Pickup";
  if (v.phase === "reading" || v.phase === "ran") return "Read";
  if (v.phase === "stored" || v.phase === "done") return "Result";
  return "Aside";
}

export function step(action, from, to) {
  const name = String(action).split("(")[0];
  if (name === "Done" || name === "Reconcile" || name === "Read") return null;
  if (name === "Finish" && to.result === "real") return null;
  if (name === "NoDesktop") return "no desktop is registered";
  if (name === "Park") return "leave the read for this desktop";
  if (name === "Claim") return "this desktop picks up the read";
  if (name === "Begin") return "this desktop starts the read";
  if (name === "Store") return "this desktop stores the file text";
  if (name === "Refuse") return "the path is outside the allowlist";
  if (name === "Crash" && from.retried) return "the desktop crashes again";
  if (name === "Crash") return "the desktop crashes during the read";
  if (name === "Recover" && to.phase === "reading") return "read the file once more";
  if (name === "Recover") return "report the output lost";
  if (name === "Finish" && to.result === "outside") return "the model keeps the refusal";
  if (name === "Finish" && to.result === "lost") return "the model keeps the lost output";
  return null;
}
