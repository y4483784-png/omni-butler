import { FormEvent, useState } from "react";
import { createUser } from "../api/client";

export function UserAdminPanel() {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [name, setName] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setError("");
    setMessage("");
    setBusy(true);
    try {
      await createUser(username.trim(), password, name.trim() || undefined);
      setMessage(`已创建用户「${username.trim()}」`);
      setUsername("");
      setPassword("");
      setName("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "创建失败");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="settings-pane" onSubmit={onSubmit}>
      <p className="auth-sub">这里只能创建用户。目前没有用户列表接口。</p>
      <label className="auth-label">
        用户名
        <input
          className="auth-input"
          value={username}
          onChange={(e) => setUsername(e.target.value)}
          required
          minLength={2}
        />
      </label>
      <label className="auth-label">
        初始密码
        <input
          className="auth-input"
          type="password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          required
          minLength={6}
        />
      </label>
      <label className="auth-label">
        显示名称
        <input className="auth-input" value={name} onChange={(e) => setName(e.target.value)} />
      </label>
      {error ? <p className="auth-error">{error}</p> : null}
      {message ? <p className="admin-ok">{message}</p> : null}
      <div className="admin-actions">
        <button type="submit" className="btn-primary" disabled={busy}>
          {busy ? "创建中…" : "创建"}
        </button>
      </div>
    </form>
  );
}
