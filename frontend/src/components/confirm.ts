type ConfirmRequest = {
  message: string;
  resolve: (ok: boolean) => void;
};

let pending: ConfirmRequest | null = null;
const listeners = new Set<() => void>();

function emit() {
  for (const listener of listeners) listener();
}

export function requestConfirm(message: string): Promise<boolean> {
  return new Promise((resolve) => {
    if (pending) pending.resolve(false);
    pending = { message, resolve };
    emit();
  });
}

export function settleConfirm(ok: boolean) {
  const current = pending;
  pending = null;
  current?.resolve(ok);
  emit();
}

export function getConfirmRequest(): ConfirmRequest | null {
  return pending;
}

export function subscribeConfirm(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}
