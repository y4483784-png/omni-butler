const { ipcRenderer } = require("electron");

const LEGACY = [["desktop.run", "运行测试程序"]];
const WORKER_ACTIONS = ["write_file", "patch"];

window.addEventListener("DOMContentLoaded", () => {
  const bar = document.createElement("div");
  for (const [action, label] of LEGACY) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = label;
    button.addEventListener("click", async () => {
      const offer = await ipcRenderer.invoke("desktop-propose", action);
      if (!offer || !offer.confirm_token) return;
      const confirm = document.createElement("button");
      confirm.type = "button";
      confirm.textContent = "确认";
      confirm.addEventListener("click", async () => {
        confirm.disabled = true;
        await ipcRenderer.invoke("desktop-confirm", offer);
      });
      bar.appendChild(confirm);
    });
    bar.appendChild(button);
  }
  document.body.prepend(bar);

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
