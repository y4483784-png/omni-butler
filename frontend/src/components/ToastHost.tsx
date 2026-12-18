import { useSyncExternalStore } from "react";
import { dismissToast, getToasts, subscribeToasts } from "./toast";

export function ToastHost() {
  const toasts = useSyncExternalStore(subscribeToasts, getToasts, () => []);
  if (toasts.length === 0) return null;
  return (
    <div className="toast-host" aria-live="polite">
      {toasts.map((toast) => (
        <div key={toast.id} className="toast" role="status">
          <span>{toast.message}</span>
          <button type="button" className="toast-dismiss" aria-label="关闭" onClick={() => dismissToast(toast.id)}>
            关闭
          </button>
        </div>
      ))}
    </div>
  );
}
