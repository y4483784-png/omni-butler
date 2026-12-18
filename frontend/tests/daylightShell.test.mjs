import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { register } from "node:module";
import test from "node:test";
import { Window } from "happy-dom";

register(new URL("./resolve-ts.mjs", import.meta.url), import.meta.url);

const { parseCapabilities } = await import("../src/api/client.ts");
const { DEFAULT_BOT_ID, useStore } = await import("../src/store/useStore.ts");
const { daySeparatorLabels } = await import("../src/utils/messageDays.ts");
const { latestSessionId } = await import("../src/utils/sessionGroups.ts");

const read = (path) => readFileSync(new URL(path, import.meta.url), "utf8");

const chat = read("../src/components/ChatWindow.tsx");
const app = read("../src/App.tsx");
const client = read("../src/api/client.ts");
const store = read("../src/store/useStore.ts");
const tokens = read("../src/styles/tokens.css");
const css = read("../src/styles.css");
const kb = read("../src/components/KnowledgeBasePanel.tsx");
const sidebar = read("../src/components/SessionSidebar.tsx");
const empty = read("../src/components/EmptyState.tsx");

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

test("the session column is 280px and the bot rail is gone", () => {
  const window = new Window({ width: 1280, height: 820 });
  const style = window.document.createElement("style");
  style.textContent = `${tokens}\n${css}`;
  window.document.head.appendChild(style);
  const sideEl = window.document.createElement("aside");
  sideEl.className = "sidebar session-sidebar";
  window.document.body.append(sideEl);
  assert.equal(window.getComputedStyle(sideEl).width, "280px");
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
  assert.match(chat, /beginSend\(composerRef\.current, busy \|\| creating\)/);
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
});

test("the sidebar is one Omni-Butler bot tile with disabled search and add", () => {
  assert.match(sidebar, /Omni-Butler/);
  assert.match(sidebar, /BrandMark/);
  assert.match(sidebar, /sidebar-bot/);
  assert.match(sidebar, /sidebar-bot-preview/);
  assert.match(sidebar, /SearchIcon/);
  assert.match(sidebar, /PlusIcon/);
  assert.match(sidebar, /PlugIcon/);
  assert.match(sidebar, /aria-label="搜索"/);
  assert.match(sidebar, /aria-label="添加机器人"/);
  assert.match(sidebar, /暂时还不能添加更多机器人/);
  assert.match(sidebar, /连接 Google 日历/);
  assert.match(sidebar, /桌面设置/);
  assert.match(sidebar, /设备/);
  assert.match(sidebar, /用户/);
  assert.match(sidebar, /审计/);
  assert.match(sidebar, /修改密码/);
  assert.match(sidebar, /退出/);
  assert.doesNotMatch(sidebar, /搜索会话/);
  assert.doesNotMatch(sidebar, /新建对话/);
  assert.doesNotMatch(sidebar, /重命名/);
  assert.doesNotMatch(sidebar, /删除/);
  assert.doesNotMatch(sidebar, /deleteSession/);
  assert.doesNotMatch(sidebar, /renameSession/);
  assert.doesNotMatch(sidebar, /GearIcon/);
  assert.match(chat, /aria-label="侧栏"/);
  assert.doesNotMatch(chat, /aria-label="会话列表"/);
});

test("login selects the latest session and always mounts ChatWindow", () => {
  assert.match(app, /latestSessionId\(rows\)/);
  assert.match(app, /<ChatWindow sessionId=\{activeId\} \/>/);
  assert.doesNotMatch(app, /<EmptyState/);
  assert.match(chat, /sessionId: number \| null/);
  assert.match(chat, /className="chat-title"/);
  assert.match(chat, /<BrandMark decorative size=\{24\} \/>/);
  assert.match(chat, /<span>Omni-Butler<\/span>/);
  assert.doesNotMatch(chat, /sessionTitle/);
  assert.doesNotMatch(empty, /也可以从左侧打开已有会话/);
  assert.doesNotMatch(empty, /hint/);
  assert.match(chat, /createSession\(/);
  assert.match(chat, /images: started\.claim\.images/);
  assert.match(chat, /localImages: started\.claim\.localImages/);
});

test("latestSessionId returns the newest updated_at and null for an empty list", () => {
  assert.equal(latestSessionId([]), null);
  assert.equal(
    latestSessionId([
      { id: 1, updated_at: "2026-12-16T04:00:00Z" },
      { id: 3, updated_at: "2026-12-18T04:00:00Z" },
      { id: 2, updated_at: "2026-12-17T04:00:00Z" },
    ]),
    3,
  );
});

test("the web client does not enroll a device", () => {
  assert.equal(client.includes("enrollDevice"), false);
});

test("daylight tokens and shell rules replace the blue glass theme", () => {
  for (const color of ["#FCFCFC", "#EEEEEE", "#070707", "#4D6BFE", "#5E5E5E", "#6E6E6E"]) {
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
  assert.match(css, /\.row\.user \.bubble\s*\{[^}]*padding:\s*7px 12px/);
  assert.match(css, /\.chat-title\s*\{[^}]*border-radius:\s*999px/);
  assert.match(css, /\.chat-title\s*\{[^}]*width:\s*max-content/);
  assert.match(css, /\.chat-title > span\s*\{[^}]*text-overflow:\s*ellipsis/);
  assert.doesNotMatch(css, /\.chat-title\s*\{[^}]*max-width:\s*70%/);
  assert.match(css, /\.sidebar-calendar-pill\s*\{[^}]*border-radius:\s*999px/);
  assert.match(css, /\.send-btn\s*\{[^}]*border-radius:\s*50%/);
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
  useStore.getState().setPendingSend({
    text: "看这张图",
    images: [{ media_type: "image/png", data_base64: "aaa" }],
    localImages: [{ mediaType: "image/png", url: "blob:a" }],
  });
  assert.deepEqual(useStore.getState().pendingSend, {
    text: "看这张图",
    images: [{ media_type: "image/png", data_base64: "aaa" }],
    localImages: [{ mediaType: "image/png", url: "blob:a" }],
  });
  useStore.getState().setPendingSend(null);
  assert.equal(useStore.getState().pendingSend, null);
  assert.match(chat, /setPendingSend\(null\)/);
  assert.match(chat, /pendingSend\.images/);
  assert.match(chat, /pendingSend\.localImages/);
});

test("the empty send button stays visible and the composer starts without a scrollbar", () => {
  assert.doesNotMatch(css, /\.send-btn:disabled\s*\{[^}]*opacity:\s*0\.35/);
  const window = new Window({ width: 1280, height: 820 });
  const style = window.document.createElement("style");
  style.textContent = `${tokens}\n${css}`;
  window.document.head.appendChild(style);
  const send = window.document.createElement("button");
  send.className = "send-btn";
  send.disabled = true;
  const area = window.document.createElement("textarea");
  const bar = window.document.createElement("div");
  bar.className = "composer-bar";
  bar.append(area);
  window.document.body.append(send, bar);
  const sendStyle = window.getComputedStyle(send);
  assert.notEqual(sendStyle.opacity, "0.35");
  assert.ok(Number(sendStyle.opacity) >= 0.7);
  assert.equal(window.getComputedStyle(area).overflowY, "hidden");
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
