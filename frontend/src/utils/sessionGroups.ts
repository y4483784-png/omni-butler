export function parseSessionTime(raw: string): Date {
  const s = (raw || "").trim();
  if (!s) return new Date(NaN);
  if (/Z$|[+-]\d{2}:\d{2}$/.test(s)) return new Date(s);
  return new Date(`${s}Z`);
}

export function latestSessionId(
  sessions: readonly { id: number; updated_at: string }[],
): number | null {
  let latestId: number | null = null;
  let latestTime = Number.NEGATIVE_INFINITY;
  for (const session of sessions) {
    const time = parseSessionTime(session.updated_at).getTime();
    const stamp = Number.isNaN(time) ? Number.NEGATIVE_INFINITY : time;
    if (latestId == null || stamp > latestTime) {
      latestId = session.id;
      latestTime = stamp;
    }
  }
  return latestId;
}
