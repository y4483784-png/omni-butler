export const title = "Desktop tool result";

export const colors = {
  Asked: "blue",
  Confirm: "purple",
  Pickup: "teal",
  Running: "yellow",
  Result: "tan",
  Stopped: "orange",
};

export function state(v) {
  if (v.phase === "asked") return "The model asks";
  if (v.phase === "unavailable") return "No desktop registered";
  if (v.phase === "card") return "Confirm card";
  if (v.phase === "armed") return "Armed on this desktop";
  if (v.phase === "queued") return "Waiting for the desktop";
  if (v.phase === "claimed") return "This desktop claimed it";
  if (v.phase === "inflight" && v.retried === 0) return "The desktop is running it";
  if (v.phase === "inflight") return "The read runs once more";
  if (v.phase === "pending") return "The result is stored";
  if (v.phase === "done") return "The model sees the result";
  if (v.phase === "lost") return "The output was lost";
  if (v.phase === "cancelled") return "The work was cancelled";
  return "Other";
}

export function group(v) {
  if (v.phase === "asked") return "Asked";
  if (v.phase === "card" || v.phase === "armed") return "Confirm";
  if (v.phase === "queued" || v.phase === "claimed") return "Pickup";
  if (v.phase === "inflight") return "Running";
  if (v.phase === "pending" || v.phase === "done") return "Result";
  return "Stopped";
}

export function step(action, from, to) {
  const name = String(action).split("(")[0];
  if (name === "Done" || name === "Switch" || name === "FinishOther" || name === "Replay") return null;
  if (name === "NoDesktop") return "no desktop is registered";
  if (name === "Offer" && to.phase === "card") return "ask the person to confirm";
  if (name === "Offer") return "leave the read for the desktop";
  if (name === "Bind") return "this desktop confirms";
  if (name === "Execute") return "the desktop starts the write";
  if (name === "Claim") return "this desktop picks up the read";
  if (name === "Reconcile") return "the claim is lost before it starts";
  if (name === "Begin") return "the desktop starts the read";
  if (name === "Return") return "the desktop returns the output";
  if (name === "Recover" && to.phase === "inflight") return "run the read once more";
  if (name === "Recover") return "report the output lost";
  if (name === "FinishBound" && from.phase === "pending") return "the job keeps the stored output";
  if (name === "FinishBound") return "the desktop reports the write";
  if (name === "Cancel") return "a new message cancels the read";
  return null;
}
