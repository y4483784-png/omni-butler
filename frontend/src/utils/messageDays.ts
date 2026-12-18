import { parseSessionTime } from "./sessionGroups";

export type TimedMessage = {
  created_at?: string;
};

function localDayKey(date: Date): string {
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

export function messageDayLabel(dayKey: string, now: Date = new Date()): string {
  const today = localDayKey(now);
  const yesterdayDate = new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1);
  if (dayKey === today) return "今天";
  if (dayKey === localDayKey(yesterdayDate)) return "昨天";
  return dayKey;
}

function ownTime(message: TimedMessage): string | null {
  const raw = (message.created_at || "").trim();
  return raw ? raw : null;
}

export function resolvedMessageTimes(messages: TimedMessage[]): Array<string | null> {
  const resolved: Array<string | null> = new Array(messages.length).fill(null);
  let upcoming: string | null = null;
  for (let i = messages.length - 1; i >= 0; i -= 1) {
    const own = ownTime(messages[i]);
    if (own) upcoming = own;
    resolved[i] = own ?? upcoming;
  }
  return resolved;
}

export function daySeparatorLabels(
  messages: TimedMessage[],
  now: Date = new Date(),
): Array<string | null> {
  const times = resolvedMessageTimes(messages);
  const labels: Array<string | null> = new Array(messages.length).fill(null);
  let previousDay: string | null = null;
  for (let i = 0; i < messages.length; i += 1) {
    const raw = times[i];
    if (!raw) continue;
    const parsed = parseSessionTime(raw);
    if (Number.isNaN(parsed.getTime())) continue;
    const day = localDayKey(parsed);
    if (day !== previousDay) {
      labels[i] = messageDayLabel(day, now);
      previousDay = day;
    }
  }
  return labels;
}
