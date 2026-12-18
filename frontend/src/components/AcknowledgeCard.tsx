import { useState } from "react";
import { acknowledgeUnknown } from "../api/client";

export function AcknowledgeCard({
  card,
}: {
  card: { call_id?: string; generation?: number; sentence?: string };
}) {
  const [accepted, setAccepted] = useState(false);
  const [error, setError] = useState("");
  const callId = String(card.call_id ?? "");
  const generation = Number(card.generation ?? 0);
  const sentence = String(card.sentence ?? "");

  async function submit() {
    setError("");
    try {
      const result = await acknowledgeUnknown(generation, callId);
      setAccepted(Boolean(result.accepted));
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "暂时无法确认这次未完成的调用");
    }
  }

  return (
    <div className="schedule-card confirm-card" data-mode="acknowledge" data-call-id={callId}>
      <p>{sentence}</p>
      <button type="button" onClick={() => void submit()} disabled={accepted || !callId}>
        {accepted ? "已确认" : "确认并允许再试一次"}
      </button>
      {error ? <p>{error}</p> : null}
    </div>
  );
}
