const { ipcRenderer } = require("electron");

function show(node, visible) {
  if (!node) return;
  node.hidden = !visible;
}

window.addEventListener("DOMContentLoaded", () => {
  const phase = document.getElementById("phase");
  const hint = document.getElementById("hint");
  const password = document.getElementById("password");
  const username = document.getElementById("username");
  const secret = document.getElementById("secret");
  const failure = document.getElementById("failure");
  const tail = document.getElementById("tail");
  const actions = document.getElementById("actions");
  const wait = document.getElementById("wait");
  const retry = document.getElementById("retry");
  const logs = document.getElementById("logs");
  const quit = document.getElementById("quit");
  const copy = document.getElementById("copy");

  const paint = () => ipcRenderer.send("start-painted");
  if (typeof requestAnimationFrame === "function") requestAnimationFrame(paint);
  else paint();

  copy.addEventListener("click", () => ipcRenderer.send("start-copy"));
  wait.addEventListener("click", () => ipcRenderer.send("start-keep-waiting"));
  retry.addEventListener("click", () => ipcRenderer.send("start-retry"));
  logs.addEventListener("click", () => ipcRenderer.send("start-open-logs"));
  quit.addEventListener("click", () => ipcRenderer.send("start-quit"));

  ipcRenderer.on("start-state", (_event, state) => {
    const view = state || {};
    phase.textContent = view.phase || "正在准备本地数据";
    hint.textContent = view.hint || "";
    show(hint, Boolean(view.hint));
    show(password, Boolean(view.password));
    username.textContent = view.username || "admin";
    secret.textContent = view.password || "";
    failure.textContent = view.message || "";
    show(failure, Boolean(view.message));
    const lines = Array.isArray(view.tail) ? view.tail : [];
    tail.textContent = lines.join("\n");
    show(tail, view.mode === "failed" && lines.length > 0);
    const names = Array.isArray(view.actions) ? view.actions : [];
    show(actions, names.length > 0);
    show(wait, names.includes("wait"));
    show(retry, names.includes("retry"));
    show(logs, names.includes("logs"));
    show(quit, names.includes("quit"));
  });
});
