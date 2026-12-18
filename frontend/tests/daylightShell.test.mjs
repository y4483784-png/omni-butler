import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { register } from "node:module";
import test from "node:test";
import { Window } from "happy-dom";

register(new URL("./resolve-ts.mjs", import.meta.url), import.meta.url);

const { parseCapabilities } = await import("../src/api/client.ts");
const { DEFAULT_BOT_ID, useStore } = await import("../src/store/useStore.ts");
const { daySeparatorLabels } = await import("../src/utils/messageDays.ts");

const read = (path) => readFileSync(new URL(path, import.meta.url), "utf8");

const chat = read("../src/components/ChatWindow.tsx");
const app = read("../src/App.tsx");
const client = read("../src/api/client.ts");
const store = read("../src/store/useStore.ts");
const tokens = read("../src/styles/tokens.css");
const css = read("../src/styles.css");
const kb = read("../src/components/KnowledgeBasePanel.tsx");
const sidebar = read("../src/components/SessionSidebar.tsx");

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

test("the session column is 248px and the bot rail is gone", () => {
  const window = new Window({ width: 1280, height: 820 });
  const style = window.document.createElement("style");
  style.textContent = `${tokens}\n${css}`;
  window.document.head.appendChild(style);
  const sideEl = window.document.createElement("aside");
  sideEl.className = "sidebar session-sidebar";
  window.document.body.append(sideEl);
  assert.equal(window.getComputedStyle(sideEl).width, "248px");
  assert.equal(window.getComputedStyle(sideEl).backgroundColor, "#F7F7F7");
  assert.equal(existsSync(new URL("../src/components/BotRail.tsx", import.meta.url)), false);
  assert.doesNotMatch(css, /\.bot-rail/);
  assert.doesNotMatch(app, /BotRail/);
  assert.doesNotMatch(tokens, /--ob-bg-rail/);
});

test("the app shell loads capabilities without a second theme", () => {
  assert.doesNotMatch(app, /<BotRail/);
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
  assert.match(gated[1], /aria-label="知识库"/);
  assert.match(kb, /强制知识库/);
  assert.match(chat, /给 Omni-Butler 发消息/);
  assert.match(chat, /基于已上传文档提问/);
  assert.match(chat, /title="Enter 发送 \/ Shift\+Enter 换行"/);
  assert.match(chat, /pendingSend/);
  assert.match(sidebar, /aria-label="搜索会话"/);
  assert.match(sidebar, /没有匹配的会话/);
  assert.match(sidebar, /aria-label="重命名"/);
  assert.match(sidebar, /aria-label="删除"/);
});

test("the web client does not enroll a device", () => {
  assert.equal(client.includes("enrollDevice"), false);
});

test("daylight tokens and shell rules replace the blue glass theme", () => {
  for (const color of ["#FCFCFC", "#EEEEEE", "#070707", "#4462F6", "#5E5E5E", "#6E6E6E"]) {
    assert.ok(tokens.includes(color), color);
  }
  assert.doesNotMatch(css, /\.bot-rail\s*\{[^}]*width:\s*56px/);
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

test("opening one drawer closes the other two", () => {
  useStore.getState().resetWorkspace();
  useStore.getState().setMemoryPanelOpen(true);
  assert.equal(useStore.getState().memoryPanelOpen, true);
  useStore.getState().setKbPanelOpen(true);
  assert.equal(useStore.getState().kbPanelOpen, true);
  assert.equal(useStore.getState().memoryPanelOpen, false);
  useStore.getState().openArtifact({
    id: "a1",
    title: "图",
    language: "svg",
    content: "<svg></svg>",
  });
  assert.equal(useStore.getState().artifactOpen, true);
  assert.equal(useStore.getState().kbPanelOpen, false);
  assert.equal(useStore.getState().memoryPanelOpen, false);
  useStore.getState().closeArtifact();
  assert.equal(useStore.getState().artifactOpen, false);
  assert.equal(useStore.getState().kbPanelOpen, false);
  useStore.getState().setMemoryPanelOpen(true);
  useStore.getState().setMemoryPanelOpen(false);
  assert.equal(useStore.getState().kbPanelOpen, false);
  assert.equal(useStore.getState().artifactOpen, false);
});

test("a starter prompt is stored once until ChatWindow clears it", () => {
  useStore.getState().resetWorkspace();
  useStore.getState().setPendingSend({ text: "今天有什么安排" });
  assert.deepEqual(useStore.getState().pendingSend, { text: "今天有什么安排" });
  useStore.getState().setPendingSend(null);
  assert.equal(useStore.getState().pendingSend, null);
  assert.match(chat, /setPendingSend\(null\)/);
  assert.match(app, /pendingSend/);
});

test("day separators use the next timed message and skip a trailing untimed send", () => {
  const now = new Date(2026, 11, 18, 15, 0, 0);
  const labels = daySeparatorLabels(
    [
      { created_at: "2026-12-16T04:00:00Z" },
      { created_at: "2026-12-17T04:00:00Z" },
      { created_at: "2026-12-18T04:00:00Z" },
      {},
    ],
    now,
  );
  assert.deepEqual(labels, ["2026-12-16", "昨天", "今天", null]);

  const borrowed = daySeparatorLabels(
    [{}, { created_at: "2026-12-18T04:00:00Z" }],
    now,
  );
  assert.deepEqual(borrowed, ["今天", null]);

  const none = daySeparatorLabels([{}, {}], now);
  assert.deepEqual(none, [null, null]);
});
