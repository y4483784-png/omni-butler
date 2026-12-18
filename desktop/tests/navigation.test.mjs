import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

const origin = "http://127.0.0.1:8765";

async function loadNavigation() {
  return import("../src/main/externalNavigation.js");
}

test("same-origin app navigations stay inside the window", async () => {
  const { decideNavigation } = await loadNavigation();
  assert.deepEqual(decideNavigation(`${origin}/chat/1`, origin), { action: "allow" });
  assert.deepEqual(decideNavigation(`${origin}/api/calendar/google/connect`, origin), { action: "allow" });
});

test("external http(s) navigations open in the system browser", async () => {
  const { decideNavigation } = await loadNavigation();
  assert.deepEqual(decideNavigation("https://example.com/docs", origin), {
    action: "external",
    url: "https://example.com/docs",
  });
  assert.deepEqual(decideNavigation("https://accounts.google.com/o/oauth2/v2/auth", origin), {
    action: "allow",
  });
});

test("non-http navigations are denied", async () => {
  const { decideNavigation } = await loadNavigation();
  assert.deepEqual(decideNavigation("file:///etc/passwd", origin), { action: "deny" });
  assert.deepEqual(decideNavigation("javascript:alert(1)", origin), { action: "deny" });
});

test("will-navigate sends external pages to the system browser and keeps the app", async () => {
  const { handleWillNavigate } = await loadNavigation();
  const opened = [];
  let prevented = false;
  handleWillNavigate(
    { preventDefault() { prevented = true; } },
    "https://example.com/help",
    origin,
    (url) => opened.push(url),
  );
  assert.equal(prevented, true);
  assert.deepEqual(opened, ["https://example.com/help"]);
});

test("will-navigate allows same-origin app pages", async () => {
  const { handleWillNavigate } = await loadNavigation();
  const opened = [];
  let prevented = false;
  handleWillNavigate(
    { preventDefault() { prevented = true; } },
    `${origin}/`,
    origin,
    (url) => opened.push(url),
  );
  assert.equal(prevented, false);
  assert.deepEqual(opened, []);
});

test("window open handler denies popups and opens http(s) outside", async () => {
  const { windowOpenHandler } = await loadNavigation();
  const opened = [];
  const result = windowOpenHandler("https://example.com/docs", (url) => opened.push(url));
  assert.deepEqual(result, { action: "deny" });
  assert.deepEqual(opened, ["https://example.com/docs"]);
  const blocked = windowOpenHandler("file:///tmp/notes.txt", (url) => opened.push(url));
  assert.deepEqual(blocked, { action: "deny" });
  assert.deepEqual(opened, ["https://example.com/docs"]);
});

test("the main window wires the navigation guards", () => {
  const main = readFileSync(new URL("../main.js", import.meta.url), "utf8");
  assert.match(main, /setWindowOpenHandler/);
  assert.match(main, /will-navigate/);
  assert.match(main, /openExternal/);
  assert.match(main, /externalNavigation/);
});

test("a raw API error page returns the window to the app", async () => {
  const { recoverApiErrorPage } = await loadNavigation();
  const loaded = [];
  assert.equal(
    recoverApiErrorPage(
      `${origin}/api/calendar/google/connect`,
      400,
      origin,
      (home) => loaded.push(home),
    ),
    true,
  );
  assert.deepEqual(loaded, [`${origin}/`]);
  assert.equal(
    recoverApiErrorPage(`${origin}/chat/1`, 200, origin, (home) => loaded.push(home)),
    false,
  );
  assert.deepEqual(loaded, [`${origin}/`]);
});
