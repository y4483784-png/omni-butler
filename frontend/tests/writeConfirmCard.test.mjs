import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";
import { Window } from "happy-dom";

const repo = new URL("../../", import.meta.url);

test("a write card with no device id clicks through to the resident worker", async () => {
  const invoked = [];
  const window = new Window();
  const context = vm.createContext({
    window,
    document: window.document,
    MutationObserver: window.MutationObserver,
    require(name) {
      if (name !== "electron") throw new Error(name);
      return {
        ipcRenderer: {
          invoke: async (channel, payload) => {
            invoked.push([channel, payload]);
            return { ok: false };
          },
        },
      };
    },
  });
  vm.runInContext(readFileSync(new URL("desktop/preload.js", repo), "utf8"), context);
  const block = window.document.createElement("p");
  block.setAttribute("data-mode", "desktop");
  block.setAttribute("data-action", "write_file");
  block.setAttribute("data-confirm-token", "tok-1");
  block.setAttribute("data-fingerprint", "fp-1");
  block.setAttribute("data-summary", "notes.txt 4 bytes");
  window.document.body.appendChild(block);
  window.dispatchEvent(new window.Event("DOMContentLoaded"));
  const button = block.querySelector("button[data-desktop-confirm]");
  assert.ok(button);
  button.click();
  await new Promise((resolve) => setTimeout(resolve, 0));
  const [channel, payload] = invoked.at(-1);
  assert.equal(channel, "desktop-confirm");
  assert.deepEqual(JSON.parse(JSON.stringify(payload)), {
    confirm_token: "tok-1",
    action: "write_file",
    fingerprint: "fp-1",
  });
  assert.equal(button.disabled, false);

  const main = readFileSync(new URL("desktop/main.js", repo), "utf8");
  const handler = main.indexOf('ipcMain.handle("desktop-confirm"');
  const worker = main.indexOf("confirmViaWorker(parsed)", handler);
  const legacy = main.indexOf('runPackage(["confirm"]', handler);
  assert.ok(handler >= 0 && worker > handler && legacy > worker);
  assert.match(main, /desktop\.tool_worker/);
  assert.match(main, /stdin\.write/);
  assert.match(main, /desktop\.confirm_local/);
  assert.equal(main.includes("os.kill"), false);
});
