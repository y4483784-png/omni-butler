import { streamChat, loadMessages, isChatRejected, stopChatJobs } from "../api/client";
import { mergeHydratedPreviews, releasePreviewUrls } from "../composerImages";
import type { ChatMsg, Citation, ScheduleCard, ArtifactPayload } from "../api/client";
import type { ChatImagePayload, LocalImagePreview } from "../chatImage";
import { useStore, type SessionChatState } from "../store/useStore";
import { artifactFromPayload } from "../utils/artifact";
import { foldThinking, type ThinkingFold } from "../thinkingFold";
import { mergeStreamScheduleCard, overlaySettledScheduleCards } from "../utils/scheduleExpiry";
import { overlayUnsavedError } from "../unsavedError";

const abortControllers = new Map<number, AbortController>();

export type StartChatOptions = {
  useKb: boolean;
  kbFocusIds: number[];
  onTitle?: (sessionId: number, title: string) => void;
  images?: ChatImagePayload[];
  localImages?: LocalImagePreview[];
};

function isAbortError(e: unknown): boolean {
  return (
    (typeof DOMException !== "undefined" && e instanceof DOMException && e.name === "AbortError") ||
    (e instanceof Error && e.name === "AbortError")
  );
}

export function stopChatStream(sessionId: number): void {
  abortControllers.get(sessionId)?.abort();
}

export function abortAllChatStreams(): void {
  for (const ac of abortControllers.values()) {
    ac.abort();
  }
  abortControllers.clear();
}

function withHydratedFold(before: ChatMsg[], synced: ChatMsg[]): ChatMsg[] {
  return synced.map((row, i) => {
    const local =
      (row.id != null ? before.find((message) => message.id === row.id) : undefined) ?? before[i];
    const fold = foldThinking(local?.fold ?? "hidden", {
      type: "hydrate",
      reasoning: row.reasoning || "",
      content: row.content || "",
    });
    return { ...row, fold };
  });
}

function emptyChatState(): SessionChatState {
  return {
    messages: [],
    busy: false,
    thinking: false,
    thinkingSteps: [],
    routeHint: "",
    phaseHint: "",
    jobs: [],
    hydrated: false,
  };
}

function patchSession(sessionId: number, patch: Partial<SessionChatState>) {
  useStore.getState().patchSessionChat(sessionId, patch);
}

function confirmTokens(card: NonNullable<ChatMsg["scheduleCard"]>): string[] {
  const tokens: string[] = [];
  if (card.confirm_token) tokens.push(String(card.confirm_token));
  for (const item of card.actions ?? []) {
    if (item?.confirm_token) tokens.push(String(item.confirm_token));
  }
  return tokens;
}

function draftHeld(
  card: NonNullable<ChatMsg["scheduleCard"]>,
  jobs: SessionChatState["jobs"],
  keepTaskRunId: number | null,
): boolean {
  const kept = new Set<number>();
  for (const job of jobs) {
    if (job.kind === "job" && job.status === "waiting_person") kept.add(job.id);
  }
  if (keepTaskRunId != null) kept.add(keepTaskRunId);
  if (kept.size === 0) return false;
  const tokens = new Set(confirmTokens(card));
  if (tokens.size === 0) return false;
  return jobs.some(
    (job) => kept.has(job.id) && (job.confirm_tokens ?? []).some((token) => tokens.has(token)),
  );
}

function voidOpenDrafts(
  messages: SessionChatState["messages"],
  jobs: SessionChatState["jobs"],
  keepTaskRunId: number | null,
) {
  return messages.map((message) => {
    const card = message.scheduleCard;
    if (!card || card.phase !== "draft" || card.mode === "suggest") return message;
    if (draftHeld(card, jobs, keepTaskRunId)) return message;
    return { ...message, scheduleCard: { ...card, phase: "cancelled" } };
  });
}

function appendAssistantPlaceholder(
  sessionId: number,
  userText: string,
  localImages?: LocalImagePreview[]
) {
  const prev = useStore.getState().sessionChats[sessionId]?.messages ?? [];
  patchSession(sessionId, {
    messages: [
      ...prev,
      { role: "user", content: userText, localImages },
      {
        role: "assistant",
        content: "",
        reasoning: null,
        fold: "hidden",
        citations: [],
        scheduleCard: null,
        artifact: null,
      },
    ],
    busy: true,
    thinking: true,
    thinkingSteps: [],
    routeHint: "",
    phaseHint: "正在连接模型…",
    hydrated: true,
  });
}

function prepareRegeneratePlaceholder(sessionId: number, assistantMessageId: number): boolean {
  const prev = useStore.getState().sessionChats[sessionId]?.messages ?? [];
  const idx = prev.findIndex((m) => m.id === assistantMessageId);
  if (idx < 0 || prev[idx]?.role !== "assistant") return false;
  patchSession(sessionId, {
    messages: [
      ...prev.slice(0, idx),
      {
        ...prev[idx],
        content: "",
        reasoning: null,
        fold: "hidden",
        citations: [],
        scheduleCard: null,
        artifact: null,
        feedback: null,
      },
    ],
    busy: true,
    thinking: true,
    thinkingSteps: [],
    routeHint: "",
    phaseHint: "正在连接模型…",
    hydrated: true,
  });
  return true;
}

function updateLastAssistant(
  sessionId: number,
  content: string,
  extras: {
    citations?: Citation[];
    scheduleCard?: ScheduleCard | null;
    artifact?: ArtifactPayload | null;
    reasoning?: string | null;
    fold?: ThinkingFold;
  }
) {
  const prev = useStore.getState().sessionChats[sessionId]?.messages ?? [];
  if (!prev.length) return;
  const copy = [...prev];
  const last = copy[copy.length - 1];
  copy[copy.length - 1] = {
    ...last,
    content,
    reasoning: extras.reasoning !== undefined ? extras.reasoning : last.reasoning,
    fold: extras.fold !== undefined ? extras.fold : last.fold,
    citations: extras.citations ?? last.citations,
    scheduleCard:
      extras.scheduleCard !== undefined
        ? mergeStreamScheduleCard(last.scheduleCard, extras.scheduleCard)
        : last.scheduleCard,
    artifact: extras.artifact !== undefined ? extras.artifact : last.artifact,
  };
  patchSession(sessionId, { messages: copy });
}

async function runStreamLoop(
  sessionId: number,
  message: string,
  options: StartChatOptions & { regenerateMessageId?: number }
): Promise<ChatStreamResult> {
  let acc = "";
  let cites: Citation[] = [];
  let scheduleCard: ScheduleCard | null = null;
  let msgArtifact: ArtifactPayload | null = null;
  const ac = new AbortController();
  abortControllers.set(sessionId, ac);
  let aborted = false;

  try {
    for await (const delta of streamChat(sessionId, message, {
      signal: ac.signal,
      useKb: options.useKb,
      documentIds: options.kbFocusIds.length ? options.kbFocusIds : undefined,
      regenerateMessageId: options.regenerateMessageId,
      images: options.images,
      onTitle: (title) => options.onTitle?.(sessionId, title),
      onAck: (path, keepTaskRunId) => {
        const state = useStore.getState().sessionChats[sessionId];
        const patch: Partial<SessionChatState> = {
          phaseHint: path === "fast" ? "正在连接模型…" : "正在规划…",
        };
        if (options.regenerateMessageId == null) {
          patch.messages = voidOpenDrafts(state?.messages ?? [], state?.jobs ?? [], keepTaskRunId);
        }
        patchSession(sessionId, patch);
      },
      onStatus: (phase) => {
        if (phase === "planning") {
          patchSession(sessionId, { phaseHint: "正在规划…" });
        }
      },
      onTtft: (ms, path) => {
        if (import.meta.env.DEV) {
          console.info(`[ttft] session=${sessionId} path=${path} ms=${ms}`);
        }
        patchSession(sessionId, { phaseHint: "" });
      },
      onIntent: (intent, forced) => {
        let routeHint = "";
        if (forced) routeHint = "强制知识库";
        else if (intent === "rag") routeHint = "已自动启用知识库";
        else if (intent === "web_search") routeHint = "联网搜索";
        else if (intent === "calendar") routeHint = "日程安排";
        else if (intent === "data_analysis") routeHint = "数据分析";
        else routeHint = "普通对话";
        patchSession(sessionId, { routeHint });
      },
      onThinking: (steps) => patchSession(sessionId, { thinkingSteps: steps }),
      onReasoning: (chunk) => {
        patchSession(sessionId, { thinking: false, phaseHint: "" });
        const prev = useStore.getState().sessionChats[sessionId]?.messages ?? [];
        const last = prev.at(-1);
        if (!last || last.role !== "assistant") return;
        const reasoning = `${last.reasoning || ""}${chunk}`;
        const fold = foldThinking(last.fold ?? "hidden", { type: "reasoning" });
        const copy = [...prev];
        copy[copy.length - 1] = { ...last, reasoning, fold };
        patchSession(sessionId, { messages: copy });
      },
      onCitations: (c) => {
        cites = c;
        updateLastAssistant(sessionId, acc, { citations: c });
      },
      onScheduleCard: (card) => {
        scheduleCard = card;
        updateLastAssistant(sessionId, acc, { scheduleCard: card });
      },
      onArtifact: (a) => {
        msgArtifact = a;
        const activeId = useStore.getState().activeId;
        if (activeId === sessionId) {
          useStore.getState().openArtifact(artifactFromPayload(a));
        }
        updateLastAssistant(sessionId, acc, { artifact: a });
      },
    })) {
      if (ac.signal.aborted) {
        aborted = true;
        break;
      }
      patchSession(sessionId, { thinking: false, phaseHint: "" });
      acc += delta;
      const prev = useStore.getState().sessionChats[sessionId]?.messages ?? [];
      const fold = foldThinking(prev.at(-1)?.fold ?? "hidden", { type: "answer" });
      updateLastAssistant(sessionId, acc, {
        citations: cites,
        scheduleCard,
        artifact: msgArtifact,
        fold,
      });
    }
  } catch (e) {
    const rejectedDetail = draftRejectionDetail(e);
    if (rejectedDetail !== null) {
      const prev = useStore.getState().sessionChats[sessionId]?.messages ?? [];
      const last = prev.at(-1);
      const prior = prev.at(-2);
      if (last?.role === "assistant" && last.id == null && prior?.role === "user" && prior.id == null) {
        patchSession(sessionId, { messages: prev.slice(0, -2) });
      }
      return { accepted: false, detail: rejectedDetail };
    }
    if (isAbortError(e)) {
      aborted = true;
      if (!acc) {
        const prev = useStore.getState().sessionChats[sessionId]?.messages ?? [];
        if (prev.at(-1)?.role === "assistant" && !String(prev.at(-1)?.content || "").trim()) {
          patchSession(sessionId, { messages: prev.slice(0, -1) });
        }
      }
    } else {
      const msg = e instanceof Error ? e.message : "生成失败";
      updateLastAssistant(sessionId, `⚠️ ${msg}`, {});
    }
  } finally {
    abortControllers.delete(sessionId);
    patchSession(sessionId, { busy: false, thinking: false, phaseHint: "" });
    try {
      const loaded = await loadMessages(sessionId);
      applySessionMessages(sessionId, loaded, { aborted });
    } catch {
    }
  }
  return { accepted: true };
}

function draftRejectionDetail(error: unknown): string | null {
  if (isChatRejected(error)) return error.message;
  if (error instanceof Error && error.message === "body_limit") return error.message;
  return null;
}

export type ChatStreamResult = { accepted: true } | { accepted: false; detail: string };

export function messagesAfterHydrate(
  before: ChatMsg[],
  synced: ChatMsg[],
  aborted = false,
): { messages: ChatMsg[]; releaseUrls: string[] } {
  const merged = aborted ? synced : overlayUnsavedError(before, synced);
  return mergeHydratedPreviews(before, merged);
}

function revokePreviewUrls(urls: readonly string[]) {
  releasePreviewUrls(urls, (url) => URL.revokeObjectURL(url));
}

export async function readSessionMessages(sessionId: number): Promise<ChatMsg[]> {
  return loadMessages(sessionId);
}

export function applySessionMessages(
  sessionId: number,
  loaded: ChatMsg[],
  options?: { aborted?: boolean },
): void {
  const before = useStore.getState().sessionChats[sessionId]?.messages ?? [];
  const folded = withHydratedFold(before, loaded);
  const scheduled = overlaySettledScheduleCards(before, folded);
  const { messages, releaseUrls } = messagesAfterHydrate(before, scheduled, options?.aborted ?? false);
  revokePreviewUrls(releaseUrls);
  patchSession(sessionId, { messages, hydrated: true });
}

export async function hydrateSessionMessages(sessionId: number) {
  const existing = useStore.getState().sessionChats[sessionId];
  if (existing?.hydrated || existing?.busy) return;
  const loaded = await loadMessages(sessionId);
  const current = useStore.getState().sessionChats[sessionId];
  if (current?.hydrated || current?.busy) return;
  applySessionMessages(sessionId, loaded);
}

export async function reloadSessionMessages(sessionId: number) {
  const loaded = await readSessionMessages(sessionId);
  applySessionMessages(sessionId, loaded);
}

/** Start streaming; continues in background if user switches sessions. */
export async function stopSessionJobs(sessionId: number): Promise<void> {
  await stopChatJobs(sessionId);
}

async function runSteerLoop(
  sessionId: number,
  message: string,
  options: StartChatOptions,
): Promise<ChatStreamResult> {
  const prev = useStore.getState().sessionChats[sessionId]?.messages ?? [];
  patchSession(sessionId, {
    messages: [...prev, { role: "user", content: message, localImages: options.localImages }],
    hydrated: true,
  });
  const ac = new AbortController();
  try {
    for await (const _delta of streamChat(sessionId, message, {
      signal: ac.signal,
      useKb: options.useKb,
      documentIds: options.kbFocusIds.length ? options.kbFocusIds : undefined,
      images: options.images,
      onTitle: (title) => options.onTitle?.(sessionId, title),
      onAck: (_path, keepTaskRunId) => {
        const state = useStore.getState().sessionChats[sessionId];
        patchSession(sessionId, {
          messages: voidOpenDrafts(state?.messages ?? [], state?.jobs ?? [], keepTaskRunId),
        });
      },
    })) {
      if (ac.signal.aborted) break;
    }
  } catch (e) {
    const rejectedDetail = draftRejectionDetail(e);
    if (rejectedDetail !== null) {
      const current = useStore.getState().sessionChats[sessionId]?.messages ?? [];
      const last = current.at(-1);
      if (last?.role === "user" && last.id == null && last.content === message) {
        patchSession(sessionId, { messages: current.slice(0, -1) });
      }
      return { accepted: false, detail: rejectedDetail };
    }
    if (!isAbortError(e)) {
      return { accepted: false, detail: e instanceof Error ? e.message : "生成失败" };
    }
  }
  return { accepted: true };
}

export async function startChatStream(
  sessionId: number,
  message: string,
  options: StartChatOptions
): Promise<ChatStreamResult> {
  const state = useStore.getState();
  const chat = state.sessionChats[sessionId];
  const openJobs = (chat?.jobs ?? []).some(
    (job) =>
      job.kind === "job" &&
      (job.status === "running" || job.status === "waiting_person" || job.status === "waiting_resource"),
  );
  if (chat?.busy || openJobs) {
    useStore.getState().touchSession(sessionId);
    return runSteerLoop(sessionId, message, options);
  }

  appendAssistantPlaceholder(sessionId, message, options.localImages);
  useStore.getState().touchSession(sessionId);
  return runStreamLoop(sessionId, message, options);
}

export async function startRegenerateStream(
  sessionId: number,
  assistantMessageId: number,
  options: StartChatOptions
): Promise<void> {
  const state = useStore.getState();
  if (state.sessionChats[sessionId]?.busy) return;
  if (!prepareRegeneratePlaceholder(sessionId, assistantMessageId)) return;
  useStore.getState().touchSession(sessionId);

  await runStreamLoop(sessionId, "", {
    ...options,
    regenerateMessageId: assistantMessageId,
  });
}

export function getSessionChatOrEmpty(sessionId: number): SessionChatState {
  return useStore.getState().sessionChats[sessionId] ?? emptyChatState();
}

export function isSessionBusy(sessionId: number): boolean {
  return Boolean(useStore.getState().sessionChats[sessionId]?.busy);
}
