import type { ChatImagePayload, LocalImagePreview } from "../chatImage";
import { parseLocalDeviceStatus, type LocalDeviceStatus } from "../desktop/bridge";

export interface AuthUser {
  id: number;
  username: string;
  name: string;
  is_admin: boolean;
}

export interface SessionSummary {
  id: number;
  title: string;
  updated_at: string;
}

export interface Citation {
  index: number;
  filename: string;
  snippet: string;
  title?: string;
  url?: string;
  source_type?: "kb" | "web" | string;
}

export interface ChatMsg {
  id?: number;
  role: "user" | "assistant";
  content: string;
  reasoning?: string | null;
  fold?: "hidden" | "streaming" | "collapsed" | "opened";
  citations?: Citation[];
  scheduleCard?: ScheduleCard | null;
  artifact?: ArtifactPayload | null;
  feedback?: "up" | "down" | null;
  localImages?: LocalImagePreview[];
  created_at?: string;
}

export interface ScheduleSlot {
  start_at: string;
  end_at: string;
}

export interface ScheduleCandidate {
  id: number | null;
  title: string;
  start_at: string;
  end_at: string;
  readonly?: boolean;
  all_day?: boolean;
}

export interface ScheduleListItem {
  title: string;
  start_at: string;
  end_at: string;
  all_day?: boolean;
  external_id?: string;
  rsvp?: string;
  meet_link?: string;
}

export interface FollowAction {
  id: string;
  text: string;
  owner: string;
  due_said: string;
  evidence: string;
  start_at: string;
  end_at: string;
  confirm_token?: string;
  phase?: "draft" | "confirmed" | "unknown" | "cancelled" | string;
}

export interface FollowMailDraft {
  to: WireInvitee[];
  subject: string;
  body: string;
}

export interface ErrandLine {
  sku: string;
  qty: number;
  query: string;
}

export interface ErrandShip {
  name: string;
  phone: string;
  region: string;
  address: string;
}

export interface ErrandDraft {
  merchant_key: string;
  lines: ErrandLine[];
  ship_to: ErrandShip;
  pay_method: string;
  amount_cap: number;
}

export interface WireInvitee {
  email: string;
  name: string;
}

export interface ScheduleCard {
  id?: number | null;
  title: string;
  start_at: string;
  end_at: string;
  participants: (string | WireInvitee)[];
  status?: "active" | "cancelled" | string;
  mode?: "create" | "update" | "cancel" | "choose" | "suggest" | "list" | string;
  kind?: "meeting" | "block" | "" | string;
  items?: ScheduleListItem[];
  phase?: "draft" | "confirmed" | "cancelled" | "expired" | "info" | string;
  action?: "create" | "update" | "cancel" | string;
  expires_at?: string;
  event_id?: number | null;
  location?: string;
  description?: string;
  timezone?: string;
  provider?: string;
  external_id?: string;
  conflicts?: ScheduleCandidate[];
  suggested_slots?: ScheduleSlot[];
  candidates?: ScheduleCandidate[];
  readonly?: boolean;
  all_day?: boolean;
  meet?: boolean;
  meet_link?: string;
  meet_status?: string;
  points?: string[];
  actions?: FollowAction[];
  mail?: FollowMailDraft;
  errand?: ErrandDraft;
  source?: { kind?: string; title?: string; url?: string };
  checked?: string[];
  consent?: string;
  confirm_token?: string;
  task_kind?: "job" | "turn" | string;
  device_id?: number;
  device_label?: string;
  local_target?: string;
  local_args?: string[];
  fingerprint?: string;
  summary?: string;
  call_id?: string;
  generation?: number;
  sentence?: string;
}

export interface CalendarEventList {
  events: ScheduleCard[];
  notice: string;
}

export class CalendarConflictError extends Error {
  conflicts: ScheduleCandidate[];
  suggestedSlots: ScheduleSlot[];

  constructor(conflicts: ScheduleCandidate[], suggestedSlots: ScheduleSlot[]) {
    super("该时段与已有日程冲突");
    this.conflicts = conflicts;
    this.suggestedSlots = suggestedSlots;
  }
}

export interface KbDocument {
  id: number;
  filename: string;
  status: "pending" | "processing" | "ready" | "failed" | string;
  stage?: string;
  error: string;
  chunk_count: number;
  char_count?: number;
  warning?: string;
  parser_version?: number;
  created_at: string;
}

export type StreamHandlers = {
  signal?: AbortSignal;
  onTitle?: (title: string) => void;
  onCitations?: (citations: Citation[]) => void;
  onIntent?: (
    intent: "chat" | "rag" | "web_search" | "calendar" | "data_analysis" | string,
    forced: boolean
  ) => void;
  onAck?: (path: "fast" | "agent", keepTaskRunId: number | null) => void;
  onStatus?: (phase: string) => void;
  onTtft?: (ms: number, path: string) => void;
  onThinking?: (steps: string[]) => void;
  onReasoning?: (chunk: string) => void;
  onScheduleCard?: (card: ScheduleCard) => void;
  onArtifact?: (artifact: ArtifactPayload) => void;
};

export interface ArtifactPayload {
  kind?: "code" | "image" | "document" | string;
  title?: string;
  language?: string;
  content?: string;
  image_base64?: string;
  svg?: string;
  chart_points?: { label: string; series?: string; value: number; x?: number }[];
}

let unauthorizedHandler: (() => void) | null = null;

export function setUnauthorizedHandler(fn: () => void) {
  unauthorizedHandler = fn;
}

async function parseError(r: Response, fallback: string): Promise<string> {
  try {
    const data = await r.json();
    if (typeof data?.detail === "string") return data.detail;
    if (Array.isArray(data?.detail)) return data.detail.map(String).join("; ");
    if (typeof data?.msg === "string") return data.msg;
  } catch {
    /* ignore */
  }
  const text = await r.text().catch(() => "");
  return text || fallback;
}

function newRequestId(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID().replace(/-/g, "");
  }
  return `${Date.now().toString(16)}${Math.random().toString(16).slice(2, 10)}`;
}

async function apiFetch(input: RequestInfo | URL, init?: RequestInit): Promise<Response> {
  const headers = new Headers(init?.headers);
  if (!headers.has("X-Request-ID")) {
    headers.set("X-Request-ID", newRequestId());
  }
  const r = await fetch(input, { credentials: "include", ...init, headers });
  const path = typeof input === "string" ? input : input.toString();
  if (r.status === 401 && !path.includes("/api/auth/login")) {
    unauthorizedHandler?.();
  }
  return r;
}

export interface Capabilities {
  kb_enabled: boolean;
  sandbox_enabled: boolean;
  desktop_local: boolean;
  storage_backend: string;
}

export function parseCapabilities(payload: unknown): Capabilities {
  const record =
    payload !== null && typeof payload === "object" && !Array.isArray(payload)
      ? (payload as Record<string, unknown>)
      : {};
  const kb = record.kb_enabled;
  const storage = record.storage_backend;
  return {
    kb_enabled: typeof kb === "boolean" ? kb : true,
    sandbox_enabled: record.sandbox_enabled === true,
    desktop_local: record.desktop_local === true,
    storage_backend: typeof storage === "string" ? storage : "s3",
  };
}

export async function getCapabilities(): Promise<Capabilities> {
  const r = await apiFetch("/api/capabilities");
  if (!r.ok) throw new Error(await parseError(r, "无法读取能力开关"));
  return parseCapabilities(await r.json());
}

export async function login(username: string, password: string): Promise<AuthUser> {
  const r = await fetch("/api/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Request-ID": newRequestId() },
    credentials: "include",
    body: JSON.stringify({ username, password }),
  });
  if (!r.ok) throw new Error(await parseError(r, "登录失败"));
  return r.json();
}

export async function logout(): Promise<void> {
  await fetch("/api/auth/logout", { method: "POST", credentials: "include" });
}

export async function fetchMe(): Promise<AuthUser | null> {
  const r = await apiFetch("/api/auth/me");
  if (r.status === 401) return null;
  if (!r.ok) throw new Error(await parseError(r, "无法获取用户信息"));
  return r.json();
}

export async function createUser(
  username: string,
  password: string,
  name?: string
): Promise<AuthUser> {
  const r = await apiFetch("/api/auth/users", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username, password, name: name || "" }),
  });
  if (!r.ok) throw new Error(await parseError(r, "创建用户失败"));
  return r.json();
}

export async function changePassword(password: string, newPassword: string): Promise<void> {
  const r = await apiFetch("/api/auth/password", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ password, new_password: newPassword }),
  });
  if (!r.ok) throw new Error(await parseError(r, "修改密码失败"));
}

export interface DesktopDevice {
  id: number;
  label: string;
  created_at: string;
}

export async function stopChatJobs(sessionId: number): Promise<void> {
  const response = await apiFetch("/api/chat/stop", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ session_id: sessionId }),
  });
  if (!response.ok) throw new Error(await parseError(response, "停止失败"));
}

export async function acknowledgeUnknown(generation: number, callId: string): Promise<{ accepted: boolean }> {
  const r = await apiFetch("/api/chat/acknowledge", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ generation, call_id: callId, control: "acknowledge-unknown" }),
  });
  if (!r.ok) throw new Error(await parseError(r, "暂时无法确认这次未完成的调用"));
  return r.json();
}

export async function listDevices(): Promise<DesktopDevice[]> {
  const r = await apiFetch("/api/desktop/devices");
  if (!r.ok) throw new Error(await parseError(r, "加载设备失败"));
  return r.json();
}

export async function getLocalDeviceStatus(): Promise<LocalDeviceStatus> {
  const r = await apiFetch("/api/desktop/local/status");
  if (!r.ok) throw new Error(await parseError(r, "加载本机设备状态失败"));
  return parseLocalDeviceStatus(await r.json());
}

export async function revokeDevice(id: number): Promise<{ id: number }> {
  const r = await apiFetch(`/api/desktop/devices/${id}/revoke`, { method: "POST" });
  if (!r.ok) throw new Error(await parseError(r, "撤销失败"));
  return r.json();
}

export interface ToolAuditRow {
  id: number;
  request_id: string;
  user_id: number | null;
  tool: string;
  decision: string;
  risk: string;
  reason: string;
  engine: string;
  ok: boolean | null;
  evidence_count: number;
  elapsed_ms: number;
  created_at: string;
}

export async function listToolAudits(limit = 50): Promise<ToolAuditRow[]> {
  const r = await apiFetch(`/api/audit/tools?limit=${limit}`);
  if (!r.ok) throw new Error(await parseError(r, "加载审计失败"));
  return r.json();
}

export class ChatRejected extends Error {
  constructor(detail: string) {
    super(detail);
    this.name = "ChatRejected";
  }
}

export function isChatRejected(error: unknown): error is ChatRejected {
  return error instanceof ChatRejected;
}

export async function* streamChat(
  sessionId: number,
  message: string,
  handlers?: StreamHandlers & {
    useKb?: boolean;
    documentIds?: number[];
    regenerateMessageId?: number;
    images?: ChatImagePayload[];
  }
): AsyncGenerator<string> {
  const body: Record<string, unknown> = {
    session_id: sessionId,
    message,
    use_kb: Boolean(handlers?.useKb),
    document_ids: handlers?.documentIds?.length ? handlers.documentIds : [],
  };
  if (handlers?.images && handlers.images.length > 0) {
    body.images = handlers.images;
  }
  if (handlers?.regenerateMessageId != null) {
    body.regenerate_message_id = handlers.regenerateMessageId;
  }
  const resp = await apiFetch("/api/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal: handlers?.signal,
  });
  if (!resp.ok) throw new ChatRejected(await parseError(resp, "生成失败"));
  if (!resp.body) return;
  const reader = resp.body.getReader();
  const decoder = new TextDecoder();
  let buf = "";
  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += decoder.decode(value, { stream: true });
    const parts = buf.split("\n\n");
    buf = parts.pop() || "";
    for (const part of parts) {
      const line = part.trim();
      if (!line.startsWith("data:")) continue;
      const json = line.slice(5).trim();
      if (!json) continue;
      try {
        const evt = JSON.parse(json);
        if (handlers?.signal?.aborted) return;
        if (evt.type === "token") yield evt.content as string;
        else if (evt.type === "session_title") handlers?.onTitle?.(evt.content as string);
        else if (evt.type === "citations") handlers?.onCitations?.(evt.citations || []);
        else if (evt.type === "intent")
          handlers?.onIntent?.(evt.intent || "chat", Boolean(evt.forced));
        else if (evt.type === "ack")
          handlers?.onAck?.(
            (evt.path as "fast" | "agent") || "agent",
            typeof evt.keep_task_run_id === "number" ? evt.keep_task_run_id : null,
          );
        else if (evt.type === "status")
          handlers?.onStatus?.(String(evt.phase || ""));
        else if (evt.type === "ttft")
          handlers?.onTtft?.(Number(evt.ms) || 0, String(evt.path || ""));
        else if (evt.type === "thinking")
          handlers?.onThinking?.(Array.isArray(evt.steps) ? evt.steps : []);
        else if (evt.type === "reasoning") handlers?.onReasoning?.(String(evt.content || ""));
        else if (evt.type === "schedule_card") handlers?.onScheduleCard?.(evt.card);
        else if (evt.type === "artifact") handlers?.onArtifact?.(evt.artifact);
        else if (evt.type === "error") throw new Error(evt.content || "模型调用失败");
      } catch (e) {
        if (e instanceof Error) throw e;
      }
    }
  }
}

export async function listSessions(): Promise<SessionSummary[]> {
  const r = await apiFetch("/api/sessions");
  if (!r.ok) throw new Error(await parseError(r, "加载会话失败"));
  return r.json();
}

export async function createSession(): Promise<SessionSummary> {
  const r = await apiFetch("/api/sessions", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({}),
  });
  if (!r.ok) throw new Error(await parseError(r, "创建会话失败"));
  return r.json();
}

export async function deleteSession(id: number): Promise<void> {
  const r = await apiFetch(`/api/sessions/${id}`, { method: "DELETE" });
  if (!r.ok) throw new Error("删除会话失败");
}

export async function renameSession(id: number, title: string): Promise<SessionSummary> {
  const r = await apiFetch(`/api/sessions/${id}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ title }),
  });
  if (!r.ok) throw new Error("重命名失败");
  return r.json();
}

export interface SessionJobRow {
  id: number;
  status: string;
  goal: string;
  generation: number;
  kind: string;
  unresolved_call_id?: string | null;
  unresolved_sentence?: string | null;
  confirm_tokens?: string[];
}

export interface SessionClaimRow {
  token: string;
  status: string;
  action: string;
}

export interface SessionJobSnapshot {
  cursor: number;
  jobs: SessionJobRow[];
  claims: SessionClaimRow[];
}

export async function loadSessionJobs(sessionId: number, signal?: AbortSignal): Promise<SessionJobSnapshot> {
  const r = await apiFetch(`/api/sessions/${sessionId}/jobs`, { signal });
  if (!r.ok) throw new Error("加载任务失败");
  return r.json();
}

export async function loadMessages(sessionId: number): Promise<ChatMsg[]> {
  const r = await apiFetch(`/api/sessions/${sessionId}/messages`);
  if (!r.ok) throw new Error("加载消息失败");
  return r.json();
}

export async function setMessageFeedback(
  messageId: number,
  rating: "up" | "down" | null
): Promise<void> {
  const r = await apiFetch(`/api/messages/${messageId}/feedback`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ rating }),
  });
  if (!r.ok) {
    throw new Error(await parseError(r, "反馈提交失败"));
  }
}

export async function listDocuments(): Promise<KbDocument[]> {
  const r = await apiFetch("/api/kb/documents");
  if (!r.ok) throw new Error("加载知识库失败");
  return r.json();
}

export async function uploadDocuments(files: FileList | File[]): Promise<KbDocument[]> {
  const fd = new FormData();
  Array.from(files).forEach((f) => fd.append("files", f));
  const r = await apiFetch("/api/kb/documents", { method: "POST", body: fd });
  if (!r.ok) {
    throw new Error(await parseError(r, "上传失败"));
  }
  return r.json();
}

export async function deleteDocument(id: number): Promise<void> {
  const r = await apiFetch(`/api/kb/documents/${id}`, { method: "DELETE" });
  if (!r.ok) throw new Error("删除文档失败");
}

export async function reingestDocument(id: number): Promise<KbDocument> {
  const r = await apiFetch(`/api/kb/documents/${id}/reingest`, { method: "POST" });
  if (!r.ok) {
    throw new Error(await parseError(r, "重新解析失败"));
  }
  return r.json();
}

async function readCalendarError(r: Response, fallback: string): Promise<never> {
  let detail: unknown = null;
  try {
    const body = await r.json();
    detail = body?.detail ?? body;
  } catch {
    detail = null;
  }
  if (r.status === 409 && detail && typeof detail === "object") {
    const payload = detail as { conflicts?: ScheduleCandidate[]; suggested_slots?: ScheduleSlot[] };
    throw new CalendarConflictError(payload.conflicts ?? [], payload.suggested_slots ?? []);
  }
  const message = typeof detail === "string" ? detail : fallback;
  throw new Error(message);
}

function localStamp(date: Date): string {
  const pad = (value: number) => String(value).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`;
}

export interface GoogleCalendarStatus {
  connected: boolean;
  account_email: string;
  timezone?: string;
  mail_access?: boolean;
  drive_access?: boolean;
  meet_access?: boolean;
  configured?: boolean;
  config_error?: string;
}

export interface BriefMeeting {
  title: string;
  start_at: string;
  end_at: string;
  all_day?: boolean;
  timezone?: string;
  attendees?: (string | { email: string; name: string })[];
}

export interface BriefDoc {
  file_id: string;
  title: string;
  url: string;
  via: string;
  sentences: string[];
}

export interface BriefMailSection {
  state: "found" | "empty" | "needs_consent" | "unavailable" | string;
  emails?: BriefEmail[];
  focus?: BriefFocus[];
}

export interface BriefDocsSection {
  state: "found" | "empty" | "needs_consent" | "unavailable" | string;
  docs?: BriefDoc[];
}

export interface BriefEmail {
  message_id: string;
  thread_id: string;
  sender: string;
  sent_at: string;
  subject: string;
  sentences: string[];
  url: string;
}

export interface BriefFocus {
  message_id: string;
  sentence_index: number;
}

export interface MeetingBrief {
  mode: "brief";
  phase: "info";
  status: "ready" | "empty" | "needs_consent" | "unavailable" | "choose" | "not_found" | string;
  meeting?: BriefMeeting | null;
  emails?: BriefEmail[];
  focus?: BriefFocus[];
  mail?: BriefMailSection;
  docs?: BriefDocsSection;
  candidates?: BriefMeeting[];
  connected?: boolean;
  said?: string;
}

export async function connectGoogle(): Promise<string> {
  try {
    const status = await googleCalendarStatus();
    if (status.configured === false) {
      return status.config_error || "还没有配置 Google 日历，暂时不能连接。";
    }
  } catch (err) {
    return err instanceof Error ? err.message : "无法读取日历连接状态";
  }
  window.location.assign("/api/calendar/google/connect");
  return "";
}

export function formatPointedUtterance(event: { title: string; start_at: string; all_day?: boolean }): string {
  const start = event.start_at || "";
  const day = start.slice(0, 10);
  if (event.all_day || start.length < 16) return `帮我准备这场会：${event.title}，${day} 全天`;
  return `帮我准备这场会：${event.title}，${day} ${start.slice(11, 16)} 开始`;
}

export async function googleCalendarStatus(): Promise<GoogleCalendarStatus> {
  const r = await apiFetch("/api/calendar/google/status");
  if (!r.ok) throw new Error(await parseError(r, "无法读取日历连接状态"));
  return r.json();
}

export async function disconnectGoogleCalendar(): Promise<GoogleCalendarStatus> {
  const r = await apiFetch("/api/calendar/google/connection", { method: "DELETE" });
  if (!r.ok) throw new Error(await parseError(r, "断开 Google 日历失败"));
  return r.json();
}

export async function listCalendarEvents(start: string, end: string): Promise<CalendarEventList> {
  const query = new URLSearchParams({ start, end, status: "active" });
  const r = await apiFetch(`/api/calendar?${query.toString()}`);
  if (!r.ok) throw new Error("加载日程失败");
  const body = await r.json();
  if (Array.isArray(body)) return { events: body, notice: "" };
  const events = Array.isArray(body?.events) ? body.events : [];
  const notice = typeof body?.notice === "string" ? body.notice : "";
  return { events, notice };
}

export function localStampFromDate(date: Date): string {
  return localStamp(date);
}

export async function openConfirmClaim(body: {
  sessionId: number;
  sourceMessageId?: number;
  action: string;
  title?: string;
  start_at?: string;
  end_at?: string;
  participants?: WireInvitee[];
  location?: string;
  description?: string;
  meet?: boolean;
  event_id?: number | null;
  external_id?: string;
  response?: string;
}): Promise<{ confirm_token: string; expires_at: string }> {
  const r = await apiFetch("/api/calendar/confirm-claims", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      session_id: body.sessionId,
      source_message_id: body.sourceMessageId,
      action: body.action,
      title: body.title ?? "",
      start_at: body.start_at ?? "",
      end_at: body.end_at ?? "",
      participants: body.participants ?? [],
      location: body.location ?? "",
      description: body.description ?? "",
      meet: Boolean(body.meet),
      event_id: body.event_id ?? null,
      external_id: body.external_id ?? "",
      response: body.response ?? "",
    }),
  });
  if (!r.ok) throw new Error(await parseError(r, "无法打开确认"));
  return r.json();
}

export async function releaseConfirmClaim(token: string): Promise<void> {
  const r = await apiFetch(`/api/calendar/confirm-claims/${encodeURIComponent(token)}/release`, {
    method: "POST",
  });
  if (!r.ok) await readCalendarError(r, "无法关闭确认");
}

export async function proposeMailSend(draft: {
  sessionId: number;
  to: string[];
  subject: string;
  body: string;
}): Promise<{ confirm_token: string; state: string; route: string; delivery_id: string }> {
  const r = await apiFetch("/api/mail/proposal", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      session_id: draft.sessionId,
      to: draft.to,
      subject: draft.subject,
      body: draft.body,
    }),
  });
  if (!r.ok) throw new Error(await parseError(r, "无法准备发送"));
  return r.json();
}

export async function commitErrand(draft: ErrandDraft & { confirm_token: string }): Promise<{ order_id?: string; status?: string }> {
  const r = await apiFetch("/api/errand/commit", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(draft),
  });
  if (!r.ok) throw new Error(await parseError(r, "下单失败"));
  return r.json();
}

export class MailSendError extends Error {
  readonly state: string;

  constructor(message: string, state = "") {
    super(message);
    this.name = "MailSendError";
    this.state = state;
  }
}

export async function commitMailSend(draft: {
  to: string[];
  subject: string;
  body: string;
  confirm_token: string;
}): Promise<{ state: string }> {
  const r = await apiFetch("/api/mail/send", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(draft),
  });
  if (!r.ok) {
    let detail = "发送失败";
    let state = "";
    try {
      const data = await r.json();
      if (typeof data?.detail === "string") detail = data.detail;
      if (typeof data?.state === "string") state = data.state;
    } catch {
      detail = "发送失败";
    }
    throw new MailSendError(detail, state);
  }
  return r.json();
}

export async function createCalendarEvent(payload: {
  title: string;
  start_at: string;
  end_at: string;
  participants: WireInvitee[];
  location?: string;
  description?: string;
  meet?: boolean;
  confirm_token?: string;
}): Promise<ScheduleCard> {
  const r = await apiFetch("/api/calendar", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!r.ok) await readCalendarError(r, "创建日程失败");
  return r.json();
}

export async function rsvpCalendarEvent(
  externalId: string,
  response: "accepted" | "declined" | "tentative",
  confirmToken?: string
): Promise<ScheduleCard & { rsvp?: string }> {
  const r = await apiFetch("/api/calendar/google/rsvp", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ external_id: externalId, response, confirm_token: confirmToken }),
  });
  if (!r.ok) await readCalendarError(r, "回复邀请失败");
  return r.json();
}

export async function confirmGoogleCalendarChange(payload: {
  action: "update" | "cancel";
  title: string;
  start_at: string;
  end_at: string;
  participants?: WireInvitee[];
  location?: string;
  description?: string;
  external_id?: string;
  meet?: boolean;
  confirm_token?: string;
}): Promise<ScheduleCard> {
  const r = await apiFetch("/api/calendar/google/confirm", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!r.ok) await readCalendarError(r, payload.action === "cancel" ? "撤销日程失败" : "修改日程失败");
  return r.json();
}

export async function cancelCalendarEvent(id: number, confirmToken?: string): Promise<ScheduleCard> {
  const query = confirmToken ? `?confirm_token=${encodeURIComponent(confirmToken)}` : "";
  const r = await apiFetch(`/api/calendar/${id}${query}`, { method: "DELETE" });
  if (!r.ok) await readCalendarError(r, "撤销日程失败");
  return r.json();
}

export async function updateCalendarEvent(
  id: number,
  payload: Partial<Pick<ScheduleCard, "title" | "start_at" | "end_at" | "participants" | "location" | "description">> & {
    meet?: boolean;
    confirm_token?: string;
  }
): Promise<ScheduleCard> {
  const r = await apiFetch(`/api/calendar/${id}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!r.ok) await readCalendarError(r, "修改日程失败");
  return r.json();
}

export type MemoryKind = "identity" | "preference" | "entity" | string;

export interface MemoryChange {
  id: number;
  kind: MemoryKind;
  key: string;
  source: string;
  actor: string;
  before: string;
  after: string;
  pending: boolean;
  decision: string | null;
}

export interface MemoryItem {
  id: number | null;
  kind: MemoryKind;
  key: string;
  content: string;
  created_at: string;
  updated_at: string;
  changes?: MemoryChange[];
}

export async function listMemories(): Promise<MemoryItem[]> {
  const r = await apiFetch("/api/memory");
  if (!r.ok) throw new Error(await parseError(r, "加载记忆失败"));
  return r.json();
}

export async function createMemory(payload: {
  kind: MemoryKind;
  key: string;
  content: string;
}): Promise<MemoryItem> {
  const r = await apiFetch("/api/memory", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!r.ok) throw new Error(await parseError(r, "添加记忆失败"));
  return r.json();
}

export async function updateMemory(
  id: number,
  payload: Partial<Pick<MemoryItem, "kind" | "key" | "content">>
): Promise<MemoryItem> {
  const r = await apiFetch(`/api/memory/${id}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!r.ok) throw new Error(await parseError(r, "更新记忆失败"));
  return r.json();
}

export async function deleteMemory(id: number): Promise<void> {
  const r = await apiFetch(`/api/memory/${id}`, { method: "DELETE" });
  if (!r.ok) throw new Error(await parseError(r, "删除记忆失败"));
}

export async function settleMemory(
  id: number,
  decision: "restored" | "discarded"
): Promise<MemoryChange> {
  const r = await apiFetch(`/api/memory/ledger/${id}/settle`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ decision }),
  });
  if (!r.ok) throw new Error(await parseError(r, "处理记忆变更失败"));
  return r.json();
}
