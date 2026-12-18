import { useState } from "react";
import { acknowledgeUnknown } from "../api/client";
import { InfoIcon } from "./icons";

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
      <div className="schedule-head">
        <InfoIcon />
        <strong className="schedule-head-title">{sentence}</strong>
        {accepted ? <span className="schedule-status is-success">已确认</span> : null}
      </div>
      <div className="schedule-actions">
        <button
          type="button"
          className="btn-primary"
          onClick={() => void submit()}
          disabled={accepted || !callId}
        >
          {accepted ? "已确认" : "确认并允许再试一次"}
        </button>
      </div>
      {error ? <div className="schedule-note">{error}</div> : null}
    </div>
  );
}
