import { useEffect, useRef, useSyncExternalStore } from "react";
import { getConfirmRequest, settleConfirm, subscribeConfirm } from "./confirm";

export function ConfirmDialog() {
  const request = useSyncExternalStore(subscribeConfirm, getConfirmRequest, () => null);
  const ref = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const dialog = ref.current;
    if (!request || !dialog) return;
    if (typeof dialog.showModal === "function" && !dialog.open) dialog.showModal();
    return () => {
      if (dialog.open) dialog.close();
    };
  }, [request]);

  if (!request) return null;

  return (
    <dialog
      className="admin-card confirm-dialog"
      ref={ref}
      onClick={(event) => {
        if (event.target === event.currentTarget) settleConfirm(false);
      }}
      onCancel={(event) => {
        event.preventDefault();
        settleConfirm(false);
      }}
    >
      <p className="confirm-dialog-message">{request.message}</p>
      <div className="admin-actions">
        <button type="button" className="admin-cancel" onClick={() => settleConfirm(false)}>
          取消
        </button>
        <button type="button" className="btn-primary" onClick={() => settleConfirm(true)}>
          确定
        </button>
      </div>
    </dialog>
  );
}
