export const title = "Confirm a file write";

export const colors = {
  Wait: "blue",
  Commit: "teal",
  Write: "yellow",
  Result: "tan",
  Aside: "orange",
};

export function state(assignment) {
  const phase = assignment.phase;
  if (phase === "shown") return "A write is waiting for confirmation";
  if (phase === "committing") return "This desktop commits the write";
  if (phase === "armed") return "The server armed this desktop";
  if (phase === "stored") return "The file is written once";
  if (phase === "done") return "The model sees the result";
  if (phase === "refused") return "The write is refused";
  if (phase === "lost") return "The output was lost";
  if (phase === "repeated") return "A second click does not write";
  return "Other";
}

export function group(assignment) {
  const phase = assignment.phase;
  if (phase === "shown") return "Wait";
  if (phase === "committing" || phase === "armed") return "Commit";
  if (phase === "stored") return "Write";
  if (phase === "done") return "Result";
  return "Aside";
}

export function step(action) {
  const name = String(action).split("(")[0];
  if (name === "Done") return null;
  if (name === "Click") return "the person confirms";
  if (name === "Arm") return "this desktop is armed";
  if (name === "Pass") return "the path is allowed";
  if (name === "Refuse") return "the write is refused";
  if (name === "Finish") return "the model receives the result";
  if (name === "Crash") return "the desktop crashes before the write";
  if (name === "Again") return "the person confirms again";
  return null;
}
