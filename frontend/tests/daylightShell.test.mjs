import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { register } from "node:module";
import test from "node:test";
import { Window } from "happy-dom";

register(new URL("./resolve-ts.mjs", import.meta.url), import.meta.url);

const { parseCapabilities } = await import("../src/api/client.ts");
const { DEFAULT_BOT_ID } = await import("../src/store/useStore.ts");

const read = (path) => readFileSync(new URL(path, import.meta.url), "utf8");

const chat = read("../src/components/ChatWindow.tsx");
const app = read("../src/App.tsx");
const rail = read("../src/components/BotRail.tsx");
const client = read("../src/api/client.ts");
const store = read("../src/store/useStore.ts");
const tokens = read("../src/styles/tokens.css");
const css = read("../src/styles.css");

test("parseCapabilities keeps the web knowledge base unless the flag is boolean false", () => {
  assert.deepEqual(
    parseCapabilities({
      kb_enabled: false,
      sandbox_enabled: false,
      desktop_local: true,
      storage_backend: "local",
    }),
    {
      kb_enabled: false,
      sandbox_enabled: false,
      desktop_local: true,
      storage_backend: "local",
    }
  );
  assert.deepEqual(parseCapabilities({}), {
    kb_enabled: true,
    sandbox_enabled: false,
    desktop_local: false,
    storage_backend: "s3",
  });
  assert.deepEqual(
    parseCapabilities({
      kb_enabled: true,
      sandbox_enabled: "yes",
      desktop_local: 1,
      storage_backend: 3,
    }),
    {
      kb_enabled: true,
      sandbox_enabled: false,
      desktop_local: false,
      storage_backend: "s3",
    }
  );
});

test("the store reserves a single default bot id", () => {
  assert.equal(DEFAULT_BOT_ID, "default");
  assert.match(store, /export const DEFAULT_BOT_ID = "default"/);
  assert.match(store, /activeBotId:\s*DEFAULT_BOT_ID/);
});

test("the bot rail is 56px and the session column is 248px", () => {
  const window = new Window({ width: 1280, height: 820 });
  const style = window.document.createElement("style");
  style.textContent = `${tokens}\n${css}`;
  window.document.head.appendChild(style);
  const railEl = window.document.createElement("nav");
  railEl.className = "bot-rail";
  const sideEl = window.document.createElement("aside");
  sideEl.className = "sidebar session-sidebar";
  window.document.body.append(railEl, sideEl);
  assert.equal(window.getComputedStyle(railEl).width, "56px");
  assert.equal(window.getComputedStyle(railEl).backgroundColor, "#F3F3F3");
  assert.equal(window.getComputedStyle(sideEl).width, "248px");
  assert.equal(window.getComputedStyle(sideEl).backgroundColor, "#F7F7F7");
});

test("the bot rail is an empty reserved column", () => {
  assert.match(rail, /<nav className="bot-rail" aria-label="机器人" data-bot-rail="reserved" \/>/);
  assert.doesNotMatch(rail, /<button/);
  assert.doesNotMatch(rail, /<img/);
  assert.doesNotMatch(rail, /敬请期待/);
});

test("the app shell loads capabilities without a second theme", () => {
  assert.match(app, /<BotRail/);
  assert.match(app, /app-shell/);
  assert.match(app, /getCapabilities\(/);
});

test("chat keeps the composer contract and gates the knowledge base", () => {
  assert.match(chat, /beginSend\(composerRef\.current, busy\)/);
  assert.match(chat, /rejectSend\(composerRef\.current, started\.claim, result\.detail\)/);
  assert.match(chat, /setComposerText\(composerRef\.current, e\.target\.value\)/);
  assert.match(chat, /removeComposerImage\(composerRef\.current, id\)/);
  assert.match(chat, /switchComposerSession\(composerRef\.current\)/);
  assert.match(chat, /data-mode="desktop"/);
  assert.match(chat, /stopChatStream\(sessionId\)/);
  const composer = chat.slice(chat.indexOf('className="composer composer-bar"'));
  const attachAt = composer.indexOf('className="attach-btn"');
  const areaAt = composer.indexOf("<textarea");
  const sendAt = composer.indexOf('className="send-btn"');
  assert.ok(attachAt >= 0 && attachAt < areaAt && areaAt < sendAt);
  const gated = chat.match(/\{kbEnabled \? \(([\s\S]*?)\) : null\}/);
  assert.ok(gated);
  assert.match(gated[1], /管理文档/);
  assert.match(gated[1], /强制知识库/);
});

test("the web client does not enroll a device", () => {
  assert.equal(client.includes("enrollDevice"), false);
});

test("daylight tokens and shell rules replace the blue glass theme", () => {
  for (const color of ["#FCFCFC", "#F3F3F3", "#EEEEEE", "#070707", "#4462F6", "#5E5E5E", "#6E6E6E"]) {
    assert.ok(tokens.includes(color), color);
  }
  assert.match(css, /\.bot-rail\s*\{[^}]*width:\s*56px/);
  assert.match(css, /\.msg-list > :nth-last-child\(-n\+12\)/);
  assert.match(css, /content-visibility:\s*auto/);
  assert.match(css, /prefers-reduced-motion:\s*no-preference/);
  assert.doesNotMatch(css, /backdrop-filter/i);
  assert.doesNotMatch(css, /transition\s*:\s*all/i);
  assert.doesNotMatch(css, /#185fa5/i);
  assert.match(css, /\.row\.user \.bubble\s*\{[^}]*background:\s*var\(--ob-bg-user\)/);
  assert.match(css, /\.row\.assistant \.bubble\s*\{[^}]*background:\s*var\(--ob-bg-bubble\)/);
  const narrow = css.match(/@media \(max-width: 979px\) \{([\s\S]*?)\n\}/);
  assert.ok(narrow);
  assert.match(narrow[1], /display:\s*none/);
  assert.match(narrow[1], /\.artifacts/);
  assert.match(narrow[1], /\.kb-panel/);
  assert.doesNotMatch(narrow[1], /flex-direction:\s*column/);
});
