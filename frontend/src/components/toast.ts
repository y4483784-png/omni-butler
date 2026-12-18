export type ToastItem = {
  id: number;
  message: string;
};

let nextId = 1;
let toasts: ToastItem[] = [];
const listeners = new Set<() => void>();

function emit() {
  for (const listener of listeners) listener();
}

export function showToast(message: string) {
  const item = { id: nextId++, message };
  toasts = [...toasts, item];
  emit();
  window.setTimeout(() => dismissToast(item.id), 4000);
}

export function dismissToast(id: number) {
  const next = toasts.filter((item) => item.id !== id);
  if (next.length === toasts.length) return;
  toasts = next;
  emit();
}

export function getToasts(): ToastItem[] {
  return toasts;
}

export function subscribeToasts(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}
