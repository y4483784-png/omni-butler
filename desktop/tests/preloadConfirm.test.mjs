import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";
import { Window } from "happy-dom";

const preload = readFileSync(new URL("../preload.js", import.meta.url), "utf8");

function arm(blockAttrs) {
  const window = new Window();
  const context = vm.createContext({
    window,
    document: window.document,
    MutationObserver: window.MutationObserver,
    require(name) {
      if (name !== "electron") throw new Error(name);
      return {
        ipcRenderer: { invoke: async () => ({ ok: true }) },
        contextBridge: { exposeInMainWorld() {} },
      };
    },
  });
  vm.runInContext(preload, context);
  const block = window.document.createElement("div");
  block.setAttribute("data-mode", "desktop");
  block.setAttribute("data-action", "write_file");
  block.setAttribute("data-confirm-token", "tok");
  block.setAttribute("data-fingerprint", "fp");
  for (const [key, value] of Object.entries(blockAttrs)) {
    block.setAttribute(key, value);
  }
  window.document.body.appendChild(block);
  window.dispatchEvent(new window.Event("DOMContentLoaded"));
  return { window, block };
}

function confirmButton(block) {
  return block.querySelector("button[data-desktop-confirm]");
}

async function close(window) {
  await window.happyDOM.close();
}

test("a draft desktop card still gets a clickable confirm button", async () => {
  const { window, block } = arm({ "data-status": "draft" });
  try {
    const button = confirmButton(block);
    assert.equal(Boolean(button), true);
    assert.equal(button.textContent, "确认");
    assert.equal(button.disabled, false);
  } finally {
    await close(window);
  }
});

test("an already confirmed desktop card does not get a clickable confirm button", async () => {
  const { window, block } = arm({ "data-status": "confirmed" });
  try {
    assert.equal(Boolean(confirmButton(block)), false);
  } finally {
    await close(window);
  }
});

test("a cancelled or finished desktop card does not get a clickable confirm button", async () => {
  for (const status of ["cancelled", "expired", "unknown", "finished"]) {
    const { window, block } = arm({ "data-status": status });
    try {
      assert.equal(Boolean(confirmButton(block)), false, status);
    } finally {
      await close(window);
    }
  }
});

test("a confirm button is removed when the card leaves the pending state", async () => {
  const { window, block } = arm({ "data-status": "draft" });
  try {
    assert.equal(Boolean(confirmButton(block)), true);
    block.setAttribute("data-status", "confirmed");
    await new Promise((resolve) => setTimeout(resolve, 0));
    assert.equal(Boolean(confirmButton(block)), false);
  } finally {
    await close(window);
  }
});
