const electron = require("electron");

const ipcRenderer = electron.ipcRenderer;
const contextBridge = electron.contextBridge;

const desktopApi = {
  recreateLocalDevice() {
    return ipcRenderer.invoke("desktop-recreate");
  },
  getSettings() {
    return ipcRenderer.invoke("desktop-settings-get");
  },
  setLoginItem(openAtLogin) {
    return ipcRenderer.invoke("desktop-settings-login", openAtLogin === true);
  },
  setNotifications(enabled) {
    return ipcRenderer.invoke("desktop-settings-notifications", enabled === true);
  },
  setLlm(input) {
    const body = input && typeof input === "object" ? input : {};
    return ipcRenderer.invoke("desktop-settings-llm", {
      baseUrl: typeof body.baseUrl === "string" ? body.baseUrl : "",
      apiKey: typeof body.apiKey === "string" ? body.apiKey : "",
    });
  },
  checkUpdate() {
    return ipcRenderer.invoke("desktop-check-update");
  },
  restartAndUpdate() {
    return ipcRenderer.invoke("desktop-restart-and-update");
  },
  openLogs() {
    return ipcRenderer.invoke("desktop-open-logs");
  },
  reportSessionEvent(event) {
    return ipcRenderer.invoke("desktop-session-event", event);
  },
  onFocusSession(callback) {
    const listener = (_event, sessionId) => callback(sessionId);
    ipcRenderer.on("desktop-focus-session", listener);
    return () => ipcRenderer.removeListener("desktop-focus-session", listener);
  },
};

if (contextBridge && typeof contextBridge.exposeInMainWorld === "function") {
  contextBridge.exposeInMainWorld("omniDesktop", desktopApi);
}

const LEGACY = [];
const WORKER_ACTIONS = ["write_file", "patch", "terminal", "process_manage"];

function cardAwaitsConfirm(block) {
  const status = String(block.getAttribute("data-status") || "draft").trim().toLowerCase();
  return status === "" || status === "draft" || status === "pending";
}

window.addEventListener("DOMContentLoaded", () => {
  const armDesktopCards = () => {
    for (const block of document.querySelectorAll("[data-mode='desktop']")) {
      const existing = block.querySelector("button[data-desktop-confirm]");
      if (!cardAwaitsConfirm(block)) {
        if (existing) existing.remove();
        continue;
      }
      if (existing) continue;
      const action = block.getAttribute("data-action") || "";
      const worker = WORKER_ACTIONS.includes(action);
      const deviceText = block.getAttribute("data-device-id") || "";
      const legacy = LEGACY.some(([name]) => name === action) && /^\d+$/.test(deviceText);
      if (!worker && !legacy) continue;
      let args = [];
      try {
        const parsed = JSON.parse(block.getAttribute("data-local-args") || "[]");
        args = Array.isArray(parsed) ? parsed : [];
      } catch {
        args = [];
      }
      const button = document.createElement("button");
      button.type = "button";
      button.dataset.desktopConfirm = "1";
      button.textContent = "确认";
      button.addEventListener("click", async () => {
        button.disabled = true;
        const reply = await ipcRenderer.invoke(
          "desktop-confirm",
          worker
            ? {
                confirm_token: block.getAttribute("data-confirm-token") || "",
                action,
                fingerprint: block.getAttribute("data-fingerprint") || "",
              }
            : {
                confirm_token: block.getAttribute("data-confirm-token") || "",
                action,
                local_target: block.getAttribute("data-local-target") || "",
                local_args: args,
                device_id: Number(deviceText),
              },
        );
        if (worker && (!reply || reply.ok === false)) button.disabled = false;
      });
      block.appendChild(button);
    }
  };
  armDesktopCards();
  new MutationObserver(armDesktopCards).observe(document.body, {
    childList: true,
    subtree: true,
    attributes: true,
    attributeFilter: ["data-status", "data-mode", "data-action"],
  });
});
