import { Fragment, useEffect, useRef, useState } from "react";
import { useStore, type PendingSend } from "../store/useStore";
import { hydrateSessionMessages, startChatStream, stopChatStream, stopSessionJobs } from "../services/chatStream";
import { watchSession } from "../services/sessionWatch";
import { createSession, listSessions, type ChatMsg, type MeetingBrief } from "../api/client";
import { imageFromFile } from "../chatImage";
import {
  IMAGE_READ_ERROR,
  beginSend,
  completeComposerRead,
  createComposer,
  rejectSend,
  releasePreviewUrls,
  removeComposerImage,
  setComposerText,
  switchComposerSession,
  type ComposerImage,
} from "../composerImages";
import { Markdown } from "./Markdown";
import { FollowupCard } from "./FollowupCard";
import { ErrandCard } from "./ErrandCard";
import { MailSendCard } from "./MailSendCard";
import { MeetingBriefCard } from "./MeetingBriefCard";
import { AcknowledgeCard } from "./AcknowledgeCard";
import { ScheduleCard } from "./ScheduleCard";
import { UpcomingEvents } from "./UpcomingEvents";
import { MessageActions } from "./MessageActions";
import { BrandMark } from "./BrandMark";
import { showToast } from "./toast";
import { EmptyState } from "./EmptyState";
import { artifactButtonLabel, artifactFromPayload } from "../utils/artifact";
import { foldThinking } from "../thinkingFold";
import { jobGoalLabel, jobStatusLabel } from "../utils/jobStatus";
import { daySeparatorLabels } from "../utils/messageDays";
import {
  ArrowUpIcon,
  CodeIcon,
  FileIcon,
  MemoryIcon,
  MonitorIcon,
  PlusIcon,
  SidebarIcon,
  StopIcon,
} from "./icons";

const MAX_CHARS = 10000;
const COMPOSER_MAX_HEIGHT = 180;

function fitComposer(el: HTMLTextAreaElement | null) {
  if (!el) return;
  el.style.height = "auto";
  const next = Math.min(el.scrollHeight, COMPOSER_MAX_HEIGHT);
  el.style.height = `${next}px`;
  el.style.overflowY = el.scrollHeight > COMPOSER_MAX_HEIGHT ? "auto" : "hidden";
}

export function ChatWindow({ sessionId }: { sessionId: number | null }) {
  const composerRef = useRef(createComposer());
  const [input, setInput] = useState("");
  const [pending, setPending] = useState<ComposerImage[]>([]);
  const [imageError, setImageError] = useState("");
  const [creating, setCreating] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);
  const areaRef = useRef<HTMLTextAreaElement>(null);
  const endRef = useRef<HTMLDivElement>(null);
  const readersRef = useRef<FileReader[]>([]);
  const creatingRef = useRef(false);

  function publish(next: ReturnType<typeof createComposer>) {
    composerRef.current = next;
    setInput(next.text);
    setPending(next.pending);
  }

  const chat = useStore((s) => (sessionId == null ? undefined : s.sessionChats[sessionId]));
  const messages = chat?.messages ?? [];
  const busy = chat?.busy ?? false;
  const hydrated = chat?.hydrated ?? false;
  const thinking = chat?.thinking ?? false;
  const thinkingSteps = chat?.thinkingSteps ?? [];
  const routeHint = chat?.routeHint ?? "";
  const phaseHint = chat?.phaseHint ?? "";
  const jobs = chat?.jobs ?? [];
  const openJobs = jobs.some(
    (job) =>
      job.kind === "job" &&
      (job.status === "running" || job.status === "waiting_person" || job.status === "waiting_resource"),
  );
  const showStop = busy || openJobs;

  const updateSessionTitle = useStore((s) => s.updateSessionTitle);
  const openArtifact = useStore((s) => s.openArtifact);
  const patchSessionChat = useStore((s) => s.patchSessionChat);
  const useKb = useStore((s) => s.useKb);
  const kbEnabled = useStore((s) => s.kbEnabled);
  const setKbPanelOpen = useStore((s) => s.setKbPanelOpen);
  const setMemoryPanelOpen = useStore((s) => s.setMemoryPanelOpen);
  const toggleSidebar = useStore((s) => s.toggleSidebar);
  const kbFocusIds = useStore((s) => s.kbFocusIds);
  const pendingSend = useStore((s) => s.pendingSend);
  const artifact = useStore((s) => s.artifact);
  const artifactOpen = useStore((s) => s.artifactOpen);
  const dayLabels = daySeparatorLabels(messages);
  const canOpenArtifact = artifactOpen || messages.some((message) => Boolean(message.artifact));

  useEffect(() => {
    if (sessionId == null) return;
    hydrateSessionMessages(sessionId);
    return watchSession(sessionId);
  }, [sessionId]);

  useEffect(() => {
    const switched = switchComposerSession(composerRef.current);
    publish(switched.composer);
    releasePreviewUrls(switched.releaseUrls, releaseUrl);
    setImageError("");
    return () => {
      for (const reader of readersRef.current) reader.abort();
      readersRef.current = [];
      const closed = switchComposerSession(composerRef.current);
      publish(closed.composer);
      releasePreviewUrls(closed.releaseUrls, releaseUrl);
      setImageError("");
    };
  }, [sessionId]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, thinkingSteps, sessionId]);

  useEffect(() => {
    fitComposer(areaRef.current);
  }, [input, pending.length]);

  useEffect(() => {
    if (sessionId == null || !pendingSend) return;
    const text = pendingSend.text;
    const images = pendingSend.images;
    const localImages = pendingSend.localImages;
    useStore.getState().setPendingSend(null);
    if (!text.trim() && !(images && images.length > 0)) return;
    void startChatStream(sessionId, text, {
      useKb,
      kbFocusIds,
      onTitle: updateSessionTitle,
      images,
      localImages,
    });
  }, [pendingSend, sessionId, useKb, kbFocusIds, updateSessionTitle]);

  function releaseUrl(url: string) {
    URL.revokeObjectURL(url);
  }

  async function openFirstSession(draft: PendingSend) {
    if (creatingRef.current || useStore.getState().pendingSend) return false;
    creatingRef.current = true;
    setCreating(true);
    try {
      useStore.getState().setPendingSend(draft);
      const session = await createSession();
      useStore.getState().setSessions(await listSessions());
      useStore.getState().setActive(session.id);
      return true;
    } catch (err) {
      useStore.getState().setPendingSend(null);
      showToast(err instanceof Error ? err.message : "新建会话失败");
      return false;
    } finally {
      creatingRef.current = false;
      setCreating(false);
    }
  }

  async function send() {
    if (creatingRef.current) return;
    const started = beginSend(composerRef.current, creating);
    if (!started) return;
    for (const reader of readersRef.current) reader.abort();
    readersRef.current = [];
    publish(started.composer);
    releasePreviewUrls(started.releaseUrls, releaseUrl);
    setImageError("");
    if (sessionId == null) {
      const opened = await openFirstSession({
        text: started.claim.text,
        images: started.claim.images,
        localImages: started.claim.localImages,
      });
      if (opened) return;
      const rejected = rejectSend(composerRef.current, started.claim, "");
      publish(rejected.composer);
      releasePreviewUrls(rejected.releaseUrls, releaseUrl);
      if (rejected.error) setImageError(rejected.error);
      return;
    }
    const result = await startChatStream(sessionId, started.claim.text, {
      useKb,
      kbFocusIds,
      onTitle: updateSessionTitle,
      images: started.claim.images,
      localImages: started.claim.localImages,
    });
    if (result.accepted) return;
    const rejected = rejectSend(composerRef.current, started.claim, result.detail);
    publish(rejected.composer);
    releasePreviewUrls(rejected.releaseUrls, releaseUrl);
    if (rejected.error) setImageError(rejected.error);
  }

  function removePending(id: string) {
    const decision = removeComposerImage(composerRef.current, id);
    publish(decision.composer);
    if (decision.releaseUrl) releaseUrl(decision.releaseUrl);
  }

  function addFiles(files: FileList | null) {
    if (!files) return;
    const ticket = composerRef.current.ticket;
    const chosen = Array.from(files);
    const slots: Array<ComposerImage | undefined> = [];
    let rejected = false;
    const readers = chosen.map(
      (file, index) =>
        new Promise<void>((resolve) => {
          const reader = new FileReader();
          readersRef.current.push(reader);
          reader.onabort = () => resolve();
          reader.onload = () => {
            const buffer = reader.result;
            if (!(buffer instanceof ArrayBuffer)) {
              rejected = true;
              resolve();
              return;
            }
            const image = imageFromFile(file, new Uint8Array(buffer));
            if (image === null) {
              rejected = true;
              resolve();
              return;
            }
            const url = URL.createObjectURL(file);
            if (ticket !== composerRef.current.ticket) {
              releaseUrl(url);
              resolve();
              return;
            }
            slots[index] = {
              id: crypto.randomUUID(),
              mediaType: image.media_type,
              dataBase64: image.data_base64,
              url,
            };
            resolve();
          };
          reader.onerror = () => {
            rejected = true;
            resolve();
          };
          reader.readAsArrayBuffer(file);
        })
    );
    void Promise.all(readers).then(() => {
      const accepted = slots.filter((item): item is ComposerImage => item !== undefined);
      const decision = completeComposerRead(composerRef.current, ticket, accepted, rejected);
      releasePreviewUrls(decision.releaseUrls, releaseUrl);
      if (!decision.applied) return;
      publish(decision.composer);
      setImageError(decision.showError ? IMAGE_READ_ERROR : "");
    });
  }

  const multi = input.includes("\n") || pending.length > 0;

  function openCurrentArtifact() {
    if (artifact) {
      openArtifact(artifact);
      return;
    }
    for (let i = messages.length - 1; i >= 0; i -= 1) {
      const payload = messages[i]?.artifact;
      if (payload) {
        openArtifact(artifactFromPayload(payload, `msg-${i}`));
        return;
      }
    }
  }

  return (
    <div className="chat">
      <div className="chat-toolbar">
        <div className="chat-toolbar-start">
          <button
            type="button"
            className="btn-icon sidebar-toggle"
            aria-label="侧栏"
            onClick={toggleSidebar}
          >
            <SidebarIcon />
          </button>
        </div>
        <div className="chat-toolbar-center">
          <h1 className="chat-title">
            <BrandMark decorative size={24} />
            <span>Omni-Butler</span>
          </h1>
          {routeHint ? <span className="route-hint">{routeHint}</span> : null}
          {phaseHint ? <span className="route-hint phase-hint">{phaseHint}</span> : null}
        </div>
        <div className="chat-toolbar-end">
          <button
            type="button"
            className="btn-icon"
            aria-label="记忆"
            onClick={() => setMemoryPanelOpen(true)}
          >
            <MemoryIcon />
          </button>
          {kbEnabled ? (
            <button
              type="button"
              className="btn-icon"
              aria-label="知识库"
              onClick={() => setKbPanelOpen(true)}
            >
              <FileIcon />
            </button>
          ) : null}
          <button
            type="button"
            className="btn-icon"
            aria-label="产物"
            disabled={!canOpenArtifact}
            title={canOpenArtifact ? "产物" : "还没有产物"}
            onClick={openCurrentArtifact}
          >
            <CodeIcon />
          </button>
        </div>
      </div>
      <UpcomingEvents />
      <div className="messages">
        {jobs
          .filter((job) => job.status === "running" || job.status === "waiting_person")
          .map((job) => (
            <p key={job.id} className="schedule-meta">
              {jobStatusLabel(job.status)} {jobGoalLabel(job.goal)}
              {job.unresolved_call_id ? ` ${job.unresolved_call_id}` : ""}
              {job.unresolved_sentence ? ` ${job.unresolved_sentence}` : ""}
            </p>
          ))}
        <div className="msg-stream msg-list">
        {(sessionId == null || (hydrated && messages.length === 0)) && !pendingSend ? (
          <EmptyState
            disabled={busy || creating}
            onPick={(text) => {
              if (busy || creating || useStore.getState().pendingSend) return;
              if (sessionId == null) {
                void openFirstSession({ text });
                return;
              }
              useStore.getState().setPendingSend({ text });
            }}
          />
        ) : null}
        {sessionId == null
          ? null
          : messages.map((m, i) => (
          <Fragment key={m.id ?? `local-${i}`}>
            {dayLabels[i] ? <div className="msg-day">{dayLabels[i]}</div> : null}
            <MessageRow
            sessionId={sessionId}
            m={m}
            isLast={i === messages.length - 1}
            busy={busy}
            thinking={thinking}
            thinkingSteps={thinkingSteps}
            useKb={useKb}
            kbFocusIds={kbFocusIds}
            onScheduleChange={(next) => {
              const copy = [...messages];
              copy[i] = { ...copy[i], scheduleCard: next };
              patchSessionChat(sessionId, { messages: copy });
            }}
            onToggleReasoning={() => {
              const copy = [...messages];
              const current = copy[i]?.fold ?? "hidden";
              copy[i] = { ...copy[i], fold: foldThinking(current, { type: "toggle" }) };
              patchSessionChat(sessionId, { messages: copy });
            }}
            onFeedbackChange={(rating) => {
              const copy = [...messages];
              copy[i] = { ...copy[i], feedback: rating };
              patchSessionChat(sessionId, { messages: copy });
            }}
            onTitle={updateSessionTitle}
            onOpenArtifact={(a) => openArtifact(artifactFromPayload(a, `msg-${i}`))}
            onAsk={(text) => {
              if (!text || busy) return;
              void startChatStream(sessionId, text, {
                useKb,
                kbFocusIds,
                onTitle: updateSessionTitle,
              });
            }}
          />
          </Fragment>
        ))}
        </div>
        <div ref={endRef} />
      </div>
      <div className="composer-wrap">
        {pending.length > 0 ? (
          <div className="composer-images">
            {pending.map((item) => (
              <div className="composer-image" key={item.id}>
                <img src={item.url} alt="" />
                <button type="button" aria-label="移除图片" onClick={() => removePending(item.id)}>
                  ×
                </button>
              </div>
            ))}
          </div>
        ) : null}
        {imageError ? <p className="composer-image-error">{imageError}</p> : null}
        <div className="composer composer-bar" data-composer={multi ? "multi" : "single"}>
          <input
            ref={fileRef}
            type="file"
            accept="image/jpeg,image/png,image/gif,image/webp"
            multiple
            hidden
            onChange={(event) => {
              addFiles(event.target.files);
              event.target.value = "";
            }}
          />
          <button type="button" className="attach-btn" aria-label="添加图片" onClick={() => fileRef.current?.click()}>
            <PlusIcon />
          </button>
          <textarea
            ref={areaRef}
            value={input}
            maxLength={MAX_CHARS}
            title="Enter 发送 / Shift+Enter 换行"
            placeholder={useKb ? "基于已上传文档提问" : "给 Omni-Butler 发消息"}
            onChange={(e) => publish(setComposerText(composerRef.current, e.target.value))}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                send();
              }
            }}
          />
          <button
            type="button"
            className="send-btn"
            aria-label="发送"
            onClick={send}
            disabled={creating || (!input.trim() && pending.length === 0)}
          >
            <ArrowUpIcon />
          </button>
          {showStop ? (
            <button
              type="button"
              className="send-btn is-stop"
              aria-label="停止"
              onClick={() => {
                if (sessionId == null) return;
                stopChatStream(sessionId);
                void stopSessionJobs(sessionId);
              }}
            >
              停止
            </button>
          ) : null}
        </div>
      </div>
    </div>
  );
}

function desktopActionTitle(action: string): string {
  if (action === "write_file") return "写文件";
  if (action === "patch") return "修改文件";
  if (action === "terminal") return "终端命令";
  if (action === "process_manage") return "进程管理";
  return action || "本机操作";
}

function assistantHasBubble(m: ChatMsg, isLast: boolean, thinking: boolean, thinkingSteps: string[]): boolean {
  if (m.localImages && m.localImages.length > 0) return true;
  if (isLast && thinkingSteps.length > 0) return true;
  if (m.fold && m.fold !== "hidden") return true;
  if (m.content) return true;
  if (thinking && isLast) return true;
  if (m.artifact) return true;
  if (m.scheduleCard) return false;
  return true;
}

function MessageRow({
  sessionId,
  m,
  isLast,
  busy,
  thinking,
  thinkingSteps,
  useKb,
  kbFocusIds,
  onScheduleChange,
  onToggleReasoning,
  onFeedbackChange,
  onOpenArtifact,
  onTitle,
  onAsk,
}: {
  sessionId: number;
  m: ChatMsg;
  isLast: boolean;
  busy: boolean;
  thinking: boolean;
  thinkingSteps: string[];
  useKb: boolean;
  kbFocusIds: number[];
  onScheduleChange: (next: ChatMsg["scheduleCard"]) => void;
  onToggleReasoning: () => void;
  onFeedbackChange: (rating: "up" | "down" | null) => void;
  onOpenArtifact: (a: NonNullable<ChatMsg["artifact"]>) => void;
  onTitle: (sessionId: number, title: string) => void;
  onAsk: (text: string) => void;
}) {
  const isStreaming = m.role === "assistant" && isLast && thinking && !m.content;
  const showBubble = m.role !== "assistant" || assistantHasBubble(m, isLast, thinking, thinkingSteps);

  return (
    <div className={`row ${m.role} msg-${m.role}`}>
      {m.role === "assistant" && m.scheduleCard?.mode === "list" ? (
        <ScheduleCard card={m.scheduleCard} onChange={onScheduleChange} onAsk={onAsk} sessionId={sessionId} messageId={m.id} />
      ) : m.role === "assistant" && m.scheduleCard?.mode === "brief" ? (
        <MeetingBriefCard card={m.scheduleCard as MeetingBrief} onAsk={onAsk} />
      ) : null}
      {showBubble ? (
        <div className="bubble">
          {m.localImages && m.localImages.length > 0 ? (
            <div className="bubble-images">
              {m.localImages.map((item, index) => (
                <img key={`${item.url}-${index}`} src={item.url} alt="" />
              ))}
            </div>
          ) : null}
          {m.role === "assistant" ? (
            <>
              {isLast && thinkingSteps.length > 0 ? (
                <ul className="thinking-steps">
                  {thinkingSteps.map((s, si) => (
                    <li key={si}>{s}</li>
                  ))}
                </ul>
              ) : null}
              {m.fold && m.fold !== "hidden" ? (
                <div className="reasoning-block">
                  <button type="button" onClick={onToggleReasoning}>
                    思考
                  </button>
                  {m.fold === "streaming" || m.fold === "opened" ? (
                    <pre className="reasoning-text">{m.reasoning || ""}</pre>
                  ) : null}
                </div>
              ) : null}
              {m.content ? (
                <Markdown content={m.content} citations={m.citations} />
              ) : thinking && isLast ? (
                <span className="thinking">
                  思考中<span className="dot" /><span className="dot" /><span className="dot" />
                </span>
              ) : m.fold === "streaming" || m.scheduleCard ? null : (
                <span className="placeholder">…</span>
              )}
              {m.artifact ? (
                <button
                  type="button"
                  className="artifact-reopen-btn"
                  onClick={() => onOpenArtifact(m.artifact!)}
                >
                  {artifactButtonLabel(m.artifact)}
                </button>
              ) : null}
              <MessageActions
                sessionId={sessionId}
                messageId={m.id}
                content={m.content}
                feedback={m.feedback}
                busy={busy}
                isStreaming={isStreaming}
                useKb={useKb}
                kbFocusIds={kbFocusIds}
                onFeedbackChange={onFeedbackChange}
                onTitle={onTitle}
              />
            </>
          ) : (
            <span>{m.content}</span>
          )}
        </div>
      ) : null}
      {m.role === "assistant" && m.scheduleCard?.mode === "acknowledge" ? (
        <AcknowledgeCard card={m.scheduleCard} />
      ) : m.role === "assistant" && m.scheduleCard?.mode === "followup" ? (
        <FollowupCard card={m.scheduleCard} onAsk={onAsk} sessionId={sessionId} />
      ) : m.role === "assistant" && m.scheduleCard?.mode === "send" ? (
        <MailSendCard card={m.scheduleCard} onChange={onScheduleChange} />
      ) : m.role === "assistant" && m.scheduleCard?.mode === "errand" ? (
        <ErrandCard card={m.scheduleCard} onChange={onScheduleChange} />
      ) : m.role === "assistant" && m.scheduleCard?.mode === "desktop" ? (
        <div
          className="schedule-card confirm-card"
          data-mode="desktop"
          data-confirm-token={m.scheduleCard.confirm_token ?? ""}
          data-action={m.scheduleCard.action ?? ""}
          data-fingerprint={m.scheduleCard.fingerprint ?? ""}
          data-summary={m.scheduleCard.summary ?? ""}
          data-local-target={m.scheduleCard.local_target ?? ""}
          data-local-args={JSON.stringify(m.scheduleCard.local_args ?? [])}
          data-device-id={typeof m.scheduleCard.device_id === "number" ? String(m.scheduleCard.device_id) : undefined}
          data-status={m.scheduleCard.phase ?? "draft"}
        >
          <div className="schedule-head">
            <MonitorIcon />
            <strong className="schedule-head-title">{desktopActionTitle(m.scheduleCard.action ?? "")}</strong>
            {m.scheduleCard.device_label ? <span className="schedule-status">{m.scheduleCard.device_label}</span> : null}
          </div>
          {m.scheduleCard.summary && m.scheduleCard.local_target ? (
            <code className="desktop-command">{m.scheduleCard.local_target}</code>
          ) : null}
          <p className="schedule-meta">
            {m.scheduleCard.summary
              ? m.scheduleCard.summary
              : `${m.scheduleCard.device_label ?? ""} ${m.scheduleCard.local_target ?? ""} ${m.scheduleCard.action ?? ""}`}
          </p>
        </div>
      ) : null}
      {m.role === "assistant" && m.scheduleCard && m.scheduleCard.mode !== "list" && m.scheduleCard.mode !== "followup" && m.scheduleCard.mode !== "send" && m.scheduleCard.mode !== "desktop" && m.scheduleCard.mode !== "errand" && m.scheduleCard.mode !== "acknowledge" && m.scheduleCard.mode !== "brief" ? (
        <ScheduleCard card={m.scheduleCard} onChange={onScheduleChange} sessionId={sessionId} messageId={m.id} />
      ) : null}
    </div>
  );
}
