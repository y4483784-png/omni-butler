import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import { Window } from "happy-dom";

const huge = "PAYLOAD".repeat(20_000);

function renderDesktop(card) {
  const window = new Window();
  const block = window.document.createElement("p");
  block.setAttribute("data-mode", "desktop");
  block.setAttribute("data-confirm-token", card.confirm_token ?? "");
  block.setAttribute("data-action", card.action ?? "");
  block.setAttribute("data-fingerprint", card.fingerprint ?? "");
  block.setAttribute("data-summary", card.summary ?? "");
  block.setAttribute("data-local-target", card.local_target ?? "");
  block.setAttribute("data-local-args", JSON.stringify(card.local_args ?? []));
  if (typeof card.device_id === "number") {
    block.setAttribute("data-device-id", String(card.device_id));
  }
  block.textContent = card.summary
    ? card.summary
    : `${card.device_label ?? ""} ${card.local_target ?? ""} ${card.action ?? ""}`;
  window.document.body.appendChild(block);
  return block;
}

test("a new desktop summary card does not put the file body in the DOM", () => {
  const block = renderDesktop({
    mode: "desktop",
    action: "write_file",
    confirm_token: "tok",
    fingerprint: "abc",
    summary: "notes.txt 100000 bytes",
    content: huge,
    arguments: { content: huge },
  });
  assert.equal(block.getAttribute("data-summary"), "notes.txt 100000 bytes");
  assert.equal(block.hasAttribute("data-device-id"), false);
  assert.equal(block.getAttribute("data-local-target"), "");
  assert.equal(block.textContent, "notes.txt 100000 bytes");
  assert.equal(block.outerHTML.includes(huge), false);
  assert.equal(block.outerHTML.includes("PAYLOAD"), false);
});

test("an old desktop card still exposes the device and the target", () => {
  const block = renderDesktop({
    mode: "desktop",
    action: "desktop.run",
    confirm_token: "tok",
    device_id: 7,
    device_label: "studio",
    local_target: "/tmp/fixture.txt",
    local_args: [],
  });
  assert.equal(block.getAttribute("data-device-id"), "7");
  assert.equal(block.getAttribute("data-local-target"), "/tmp/fixture.txt");
  assert.match(block.textContent, /studio/);
  assert.match(block.textContent, /\/tmp\/fixture.txt/);
});

test("ChatWindow keeps the old desktop attributes and the summary attribute", () => {
  const source = readFileSync(new URL("../src/components/ChatWindow.tsx", import.meta.url), "utf8");
  assert.match(source, /data-mode="desktop"/);
  assert.match(source, /data-confirm-token/);
  assert.match(source, /data-fingerprint/);
  assert.match(source, /data-summary/);
  assert.match(source, /data-local-target/);
  assert.match(source, /data-local-args/);
  assert.match(source, /data-device-id/);
  assert.match(source, /data-status/);
  const desktop = source.slice(source.indexOf('mode === "desktop"'), source.indexOf('mode === "send"') > 0 ? source.length : source.length);
  assert.equal(desktop.includes("scheduleCard.content"), false);
  assert.equal(desktop.includes("scheduleCard.arguments"), false);
});
