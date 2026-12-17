// Show-after-paint follows DS-Bot start-window.mjs @ 9f5c1ee38f2e6da145afeed8e3559384089d22b6 (Apache-2.0).
// The waiting page and the failure actions follow FullDots desktop/index.html @ a98c7a927cc0ff41d33692e92ebd1c1f9a2dbae7 (MIT).
// A slow start never kills a live backend. That behavior is independent of nanoMuse (GPL-3.0), whose source is not included.
// See desktop/THIRD_PARTY_NOTICES.md.

const path = require("path");

const SLOW_HINT = "首次启动耗时较长，正在继续初始化...";

function startPresentation({ elapsedMs, failed, dismissedSlow }) {
  if (failed) {
    return { mode: "failed", hint: "", actions: ["retry", "logs", "quit"], killBackend: false };
  }
  if (elapsedMs >= 45000 && !dismissedSlow) {
    return { mode: "slow", hint: SLOW_HINT, actions: ["wait", "logs", "quit"], killBackend: false };
  }
  if (elapsedMs >= 8000) {
    return { mode: "hint", hint: SLOW_HINT, actions: [], killBackend: false };
  }
  return { mode: "starting", hint: "", actions: [], killBackend: false };
}

function renderStartState({ phase, elapsedMs, failed, message, tail, handoff, dismissedSlow }) {
  const view = startPresentation({ elapsedMs, failed, dismissedSlow });
  return {
    phase,
    hint: view.hint,
    mode: view.mode,
    actions: view.actions,
    killBackend: view.killBackend,
    message: message || "",
    tail: tail || [],
    username: handoff ? handoff.username : "",
    password: handoff ? handoff.password : "",
  };
}

function createStartWindow() {
  const { BrowserWindow } = require("electron");
  const win = new BrowserWindow({
    width: 560,
    height: 380,
    show: false,
    resizable: false,
    maximizable: false,
    backgroundColor: "#FCFCFC",
    autoHideMenuBar: true,
    webPreferences: {
      nodeIntegration: false,
      contextIsolation: true,
      preload: path.join(__dirname, "../start/preload.js"),
    },
  });
  return win;
}

function startPage() {
  return path.join(__dirname, "../start/start.html");
}

module.exports = { startPresentation, renderStartState, createStartWindow, startPage, SLOW_HINT };
