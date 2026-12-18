import { FormEvent, useState } from "react";
import { changePassword } from "../api/client";

export function ChangePasswordPanel() {
  const [password, setPassword] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setError("");
    setMessage("");
    if (next !== confirm) {
      setError("两次输入的新密码不一致");
      return;
    }
    setBusy(true);
    try {
      await changePassword(password, next);
      setMessage("密码已更新");
      setPassword("");
      setNext("");
      setConfirm("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "修改失败");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="settings-pane" onSubmit={onSubmit}>
      <label className="auth-label">
        当前密码
        <input
          className="auth-input"
          type="password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          autoComplete="current-password"
          required
        />
      </label>
      <label className="auth-label">
        新密码（至少 6 位）
        <input
          className="auth-input"
          type="password"
          value={next}
          onChange={(e) => setNext(e.target.value)}
          autoComplete="new-password"
          required
          minLength={6}
        />
      </label>
      <label className="auth-label">
        确认新密码
        <input
          className="auth-input"
          type="password"
          value={confirm}
          onChange={(e) => setConfirm(e.target.value)}
          autoComplete="new-password"
          required
          minLength={6}
        />
      </label>
      {error ? <p className="auth-error">{error}</p> : null}
      {message ? <p className="admin-ok">{message}</p> : null}
      <div className="admin-actions">
        <button type="submit" className="btn-primary" disabled={busy}>
          {busy ? "保存中…" : "保存"}
        </button>
      </div>
    </form>
  );
}
