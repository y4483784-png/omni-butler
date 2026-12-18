import { useRef, useState } from "react";
import { connectGoogle, createCalendarEvent, proposeMailSend, type FollowAction, type ScheduleCard } from "../api/client";
import { reloadSessionMessages } from "../services/chatStream";
import { isExpired } from "../utils/scheduleExpiry";
import { claimFollowRows, formatFollowUtterance, mailtoHref } from "../utils/followMail";
import { PeopleIcon } from "./icons";

const NEEDS_PASTE = "把纪要或转写贴在这条消息里。这次没有整理待办，也没有编造纪要。";
const OFFICIAL_PASTE = "这场会还没有官方纪要。把会议记录或转写贴过来。不会编造不存在的纪要。";
const ATTACHMENT_CONSENT = "日历上有纪要附件。要打开它，需要授权读取云端硬盘。不会把它当成没有纪要。";
const MEET_CONSENT = "这场会有 Meet 智能纪要。要打开它，需要授权读取云端硬盘。不会把它当成没有纪要。";
const UNAVAILABLE = "暂时读不到这场会的官方纪要。可以把记录贴过来。不会编造官方纪要。";
const NOT_FOUND = "没有找到这场会。这次没有读官方纪要，也没有编造纪要。";

function copyFollowMail(mail: { subject: string; body: string }): void {
  const text = [mail.subject, mail.body].filter((part) => part.length > 0).join("\n");
  void navigator.clipboard.writeText(text);
}

function ownerLabel(owner: string): string {
  return owner || "未指定";
}

function followTitle(card: ScheduleCard): string {
  return card.title || card.source?.title || "（无标题）";
}

function FollowHead({ card, expired }: { card: ScheduleCard; expired?: boolean }) {
  return (
    <div className="schedule-head">
      <PeopleIcon />
      <strong className="schedule-head-title">{followTitle(card)}</strong>
      {expired ? <span className="schedule-status is-warn">已过期</span> : null}
    </div>
  );
}

export function confirmActionIsDraft(action: FollowAction): boolean {
  return Boolean(action.confirm_token) && action.phase === "draft";
}

export function FollowupCard({
  card,
  onAsk,
  sessionId,
}: {
  card: ScheduleCard;
  onAsk?: (text: string) => void;
  sessionId: number;
}) {
  const expired = isExpired(card);
  const actions = card.actions ?? [];
  const points = card.points ?? [];
  const mail = card.mail;
  const [ticked, setTicked] = useState<ReadonlySet<string>>(() => new Set());
  const [posting, setPosting] = useState(false);
  const [error, setError] = useState("");
  const [connectNotice, setConnectNotice] = useState("");
  const inflight = useRef(false);
  const done = useRef(new Set<string>());

  if (card.status === "needs_paste") {
    const text = Array.isArray(card.checked) ? OFFICIAL_PASTE : NEEDS_PASTE;
    return (
      <div className="schedule-card confirm-card">
        <FollowHead card={card} expired={expired} />
        <p>{text}</p>
      </div>
    );
  }

  if (card.status === "needs_consent") {
    const text = card.consent === "meet" ? MEET_CONSENT : ATTACHMENT_CONSENT;
    return (
      <div className="schedule-card confirm-card">
        <FollowHead card={card} expired={expired} />
        <p>{text}</p>
        <div className="schedule-actions">
          <button
            type="button"
            className="btn-primary"
            onClick={() => {
              void connectGoogle().then((notice) => setConnectNotice(notice));
            }}
          >
            授权读取 Drive
          </button>
        </div>
        {connectNotice ? <p className="schedule-note">{connectNotice}</p> : null}
      </div>
    );
  }

  if (card.status === "unavailable") {
    return (
      <div className="schedule-card confirm-card">
        <FollowHead card={card} expired={expired} />
        <p>{UNAVAILABLE}</p>
      </div>
    );
  }

  if (card.status === "not_found") {
    return (
      <div className="schedule-card confirm-card">
        <FollowHead card={card} expired={expired} />
        <p>{NOT_FOUND}</p>
      </div>
    );
  }

  if (card.status === "choose") {
    const candidates = card.candidates ?? [];
    return (
      <div className="schedule-card confirm-card">
        <FollowHead card={card} expired={expired} />
        <div className="schedule-slots">
          {candidates.map((item) => (
            <button
              key={`${item.title}-${item.start_at}`}
              type="button"
              className="btn-secondary"
              onClick={() => onAsk?.(formatFollowUtterance(item))}
            >
              {item.title}
            </button>
          ))}
        </div>
      </div>
    );
  }

  function toggle(id: string) {
    setTicked((current) => {
      const next = new Set(current);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  async function proposeSend() {
    if (!mail) return;
    const to = mail.to.map((person) => person.email.trim()).filter((email) => email.includes("@"));
    try {
      await proposeMailSend({ sessionId, to, subject: mail.subject, body: mail.body });
      await reloadSessionMessages(sessionId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "无法准备发送");
    }
  }

  async function confirm() {
    if (expired) return;
    const phases: Record<string, string | undefined> = {};
    for (const action of actions) phases[action.id] = action.phase;
    const picked = actions
      .filter((action) => ticked.has(action.id) && action.start_at && confirmActionIsDraft(action))
      .map((action) => action.id);
    const ids = claimFollowRows(picked, done.current, inflight, phases);
    if (!ids.length) return;
    setPosting(true);
    let failed = false;
    try {
      for (const id of ids) {
        const action = actions.find((item) => item.id === id);
        if (!action) continue;
        try {
          await postFollowAction(action);
          done.current.add(id);
        } catch {
          failed = true;
        }
      }
    } finally {
      inflight.current = false;
      setPosting(false);
    }
    setError(failed ? "有待办没有加进日历。" : "");
  }

  return (
    <div className="schedule-card confirm-card">
      <FollowHead card={card} expired={expired} />
      {sourceLine(card.source)}
      {points.length ? (
        <ul className="schedule-list">
          {points.map((point) => (
            <li key={point}>{point}</li>
          ))}
        </ul>
      ) : null}
      {actions.length ? (
        <ul className="schedule-list">
          {actions.map((action) => (
            <li key={action.id}>
              {action.start_at ? (
                <input
                  type="checkbox"
                  checked={ticked.has(action.id)}
                  disabled={posting || !confirmActionIsDraft(action)}
                  onChange={() => toggle(action.id)}
                />
              ) : null}
              <span>{action.text}</span>
              <span>{ownerLabel(action.owner)}</span>
            </li>
          ))}
        </ul>
      ) : null}
      {mail ? (
        <div>
          <div className="schedule-head">
            <strong className="schedule-head-title">{mail.subject}</strong>
          </div>
          {mail.body ? <pre className="schedule-meta">{mail.body}</pre> : null}
          <div className="schedule-actions">
            <button type="button" className="btn-secondary" onClick={() => copyFollowMail(mail)}>
              复制邮件
            </button>
            <a className="btn-secondary" href={mailtoHref(mail)}>
              用邮件应用打开
            </a>
            <button type="button" className="btn-primary" onClick={() => void proposeSend()}>
              发送
            </button>
          </div>
        </div>
      ) : null}
      {actions.some(confirmActionIsDraft) ? (
        <div className="schedule-actions">
          <button type="button" className="btn-primary" disabled={posting || expired} onClick={() => void confirm()}>
            确认加到日历
          </button>
        </div>
      ) : null}
      {error ? <div className="schedule-note">{error}</div> : null}
    </div>
  );
}

function sourceLine(source: ScheduleCard["source"]) {
  const label =
    source?.kind === "meet_smart_notes" ? "来自 Meet" : source?.kind === "attachment_notes" ? "来自日程附件" : "";
  if (!label) return null;
  const title = source?.title || "";
  return (
    <p className="schedule-meta">
      {label}{" "}
      {source?.url ? (
        <a href={source.url} target="_blank" rel="noreferrer">
          {title}
        </a>
      ) : (
        <span>{title}</span>
      )}
    </p>
  );
}

async function postFollowAction(action: FollowAction): Promise<void> {
  await createCalendarEvent({
    title: `跟进：${action.text}`,
    start_at: action.start_at,
    end_at: action.end_at,
    participants: [],
    meet: false,
    description: `follow_action: ${action.id}\n${action.evidence ?? ""}`,
    confirm_token: action.confirm_token,
  });
}
