export const title = "One tool table";

export const colors = {
  Choosing: "blue",
  Listed: "teal",
  Saved: "yellow",
  Error: "orange",
  Confirm: "purple",
  Ran: "tan",
};

export function state(v) {
  if (v.phase === "start") return "Choosing tools";
  if (v.phase === "listed" && v.bridges === 0) return "Nine tools listed";
  if (v.phase === "listed") return "Bridge names added";
  if (v.phase === "saved") return "Call saved";
  if (v.phase === "result") return "Error returned";
  if (v.phase === "held") return "Call left pending";
  if (v.phase === "claimed") return "Confirm card open";
  if (v.phase === "invoked") return "Tool ran";
  return "Other";
}

export function group(v) {
  if (v.phase === "start") return "Choosing";
  if (v.phase === "listed") return "Listed";
  if (v.phase === "saved") return "Saved";
  if (v.phase === "result") return "Error";
  if (v.phase === "held" || v.phase === "claimed") return "Confirm";
  if (v.phase === "invoked") return "Ran";
  return "Choosing";
}

export function step(action, from, to) {
  const name = String(action).split("(")[0];
  if (name === "Done") return null;
  if (name === "Assemble" && to.bridges === 0) return "list the nine tools";
  if (name === "Assemble" && from.deferred === 0) return "show bridge names with nothing deferred";
  if (name === "Assemble") return "add the three bridge names";
  if (name === "Save") return "save the call as pending";
  if (name === "Refuse") return "return the error and skip the card";
  if (name === "BadClaim") return "open a card for a refusal";
  if (name === "Hold") return "leave the confirm call pending";
  if (name === "BadRun") return "run a confirm tool";
  if (name === "Open") return "open the confirm card";
  if (name === "Run") return "run the read tool";
  if (name === "BadDrop") return "drop a read without running it";
  return null;
}
