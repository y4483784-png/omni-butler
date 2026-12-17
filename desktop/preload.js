const electron = require("electron");

const ipcRenderer = electron.ipcRenderer;
const contextBridge = electron.contextBridge;

const desktopApi = {
  recreateLocalDevice() {
    return ipcRenderer.invoke("desktop-recreate");
  },
};

if (contextBridge && typeof contextBridge.exposeInMainWorld === "function") {
  contextBridge.exposeInMainWorld("omniDesktop", desktopApi);
}

const LEGACY = [];
const WORKER_ACTIONS = ["write_file", "patch", "terminal", "process_manage"];

window.addEventListener("DOMContentLoaded", () => {
  const armDesktopCards = () => {
    for (const block of document.querySelectorAll("[data-mode='desktop']")) {
      if (block.querySelector("button[data-desktop-confirm]")) continue;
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
  new MutationObserver(armDesktopCards).observe(document.body, { childList: true, subtree: true });
});
