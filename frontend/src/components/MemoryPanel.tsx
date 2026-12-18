import { FormEvent, useEffect, useState } from "react";
import {
  createMemory,
  deleteMemory,
  listMemories,
  settleMemory,
  updateMemory,
  type MemoryItem,
  type MemoryKind,
} from "../api/client";
import { useStore } from "../store/useStore";
import { requestConfirm } from "./confirm";
import { CloseIcon, MemoryIcon, PencilIcon, TrashIcon } from "./icons";

const KIND_OPTIONS: { value: MemoryKind; label: string }[] = [
  { value: "identity", label: "身份" },
  { value: "preference", label: "偏好" },
  { value: "entity", label: "实体" },
];

function kindLabel(kind: string) {
  return KIND_OPTIONS.find((k) => k.value === kind)?.label ?? kind;
}

export function MemoryPanel() {
  const { memoryPanelOpen, setMemoryPanelOpen } = useStore();
  const [items, setItems] = useState<MemoryItem[]>([]);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [kind, setKind] = useState<MemoryKind>("preference");
  const [key, setKey] = useState("");
  const [content, setContent] = useState("");
  const [editingId, setEditingId] = useState<number | null>(null);
  const [editDraft, setEditDraft] = useState("");
  const [formOpen, setFormOpen] = useState(false);

  async function refresh() {
    setItems(await listMemories());
  }

  useEffect(() => {
    if (!memoryPanelOpen) return;
    refresh().catch(() => setErr("加载记忆失败"));
  }, [memoryPanelOpen]);

  if (!memoryPanelOpen) return null;

  async function onAdd(e: FormEvent) {
    e.preventDefault();
    if (!key.trim() || !content.trim()) {
      setErr("请填写键名和内容");
      return;
    }
    setBusy(true);
    setErr("");
    try {
      await createMemory({ kind, key: key.trim(), content: content.trim() });
      setKey("");
      setContent("");
      setFormOpen(false);
      await refresh();
    } catch (ex) {
      setErr(ex instanceof Error ? ex.message : "添加失败");
    } finally {
      setBusy(false);
    }
  }

  async function onSaveEdit(id: number) {
    const next = editDraft.trim();
    if (!next) {
      setErr("内容不能为空");
      return;
    }
    setBusy(true);
    setErr("");
    try {
      await updateMemory(id, { content: next });
      setEditingId(null);
      await refresh();
    } catch (ex) {
      setErr(ex instanceof Error ? ex.message : "更新失败");
    } finally {
      setBusy(false);
    }
  }

  async function onSettle(id: number, decision: "restored" | "discarded") {
    setBusy(true);
    setErr("");
    try {
      await settleMemory(id, decision);
      await refresh();
    } catch (ex) {
      setErr(ex instanceof Error ? ex.message : "处理记忆变更失败");
    } finally {
      setBusy(false);
    }
  }

  async function onDelete(id: number) {
    if (!(await requestConfirm("确定删除这条记忆？删除后新会话将不再使用它。"))) return;
    setErr("");
    try {
      await deleteMemory(id);
      if (editingId === id) setEditingId(null);
      await refresh();
    } catch (ex) {
      setErr(ex instanceof Error ? ex.message : "删除失败");
    }
  }

  return (
    <aside className="kb-panel memory-panel" aria-label="记忆">
      <div className="panel-head">
        <MemoryIcon />
        <span className="kb-title">记忆</span>
        <button
          type="button"
          className="btn-icon"
          aria-label="关闭"
          onClick={() => setMemoryPanelOpen(false)}
        >
          <CloseIcon />
        </button>
      </div>
      <p className="kb-hint">只记跨会话仍然成立的身份、习惯和实体。</p>
      {formOpen ? (
        <form className="memory-form" onSubmit={onAdd}>
          <select
            className="memory-select"
            value={kind}
            onChange={(e) => setKind(e.target.value as MemoryKind)}
            aria-label="记忆类型"
          >
            {KIND_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
          <input
            className="memory-input"
            placeholder="键名"
            value={key}
            maxLength={64}
            onChange={(e) => setKey(e.target.value)}
          />
          <textarea
            className="memory-textarea"
            placeholder="一句事实"
            value={content}
            maxLength={240}
            onChange={(e) => setContent(e.target.value)}
          />
          <div className="memory-edit-actions">
            <button type="button" className="btn-secondary" onClick={() => setFormOpen(false)}>
              取消
            </button>
            <button type="submit" className="btn-primary" disabled={busy}>
              {busy ? "保存中…" : "添加记忆"}
            </button>
          </div>
        </form>
      ) : (
        <div className="memory-add">
          <button type="button" className="btn-primary" onClick={() => setFormOpen(true)}>
            添加记忆
          </button>
        </div>
      )}
      {err ? <div className="kb-error">{err}</div> : null}
      <ul className="kb-list memory-list">
        {items.length === 0 ? <li className="kb-empty">暂无记忆条目</li> : null}
        {items.map((item) => (
          <li key={item.id ?? `${item.kind}/${item.key}`} className="memory-item">
            <div className="memory-item-head">
              <span className="memory-kind">{kindLabel(item.kind)}</span>
              <span className="memory-key">{item.key}</span>
              {item.id == null || editingId === item.id ? null : (
                <div className="kb-item-actions">
                  <button
                    type="button"
                    className="btn-icon"
                    aria-label="编辑"
                    onClick={() => {
                      setEditingId(item.id);
                      setEditDraft(item.content);
                      setErr("");
                    }}
                  >
                    <PencilIcon />
                  </button>
                  <button
                    type="button"
                    className="btn-icon"
                    aria-label="删除"
                    onClick={() => void onDelete(item.id as number)}
                  >
                    <TrashIcon />
                  </button>
                </div>
              )}
            </div>
            {item.id != null && editingId === item.id ? (
              <>
                <textarea
                  className="memory-textarea"
                  value={editDraft}
                  maxLength={240}
                  onChange={(e) => setEditDraft(e.target.value)}
                />
                <div className="memory-edit-actions">
                  <button
                    type="button"
                    className="btn-primary"
                    disabled={busy}
                    onClick={() => void onSaveEdit(item.id as number)}
                  >
                    保存
                  </button>
                  <button type="button" className="btn-secondary" onClick={() => setEditingId(null)}>
                    取消
                  </button>
                </div>
              </>
            ) : (
              <span className="memory-content">{item.content}</span>
            )}
            {(item.changes ?? []).map((change) => (
              <div key={change.id} className="memory-content">
                <div>变更前：{change.before || "（空）"}</div>
                <div>变更后：{change.after || "（空）"}</div>
                {change.pending ? (
                  <div className="memory-edit-actions">
                    <span>待确认</span>
                    <button
                      type="button"
                      className="btn-secondary"
                      disabled={busy}
                      onClick={() => void onSettle(change.id, "restored")}
                    >
                      恢复
                    </button>
                    <button
                      type="button"
                      className="btn-secondary"
                      disabled={busy}
                      onClick={() => void onSettle(change.id, "discarded")}
                    >
                      放弃
                    </button>
                  </div>
                ) : null}
              </div>
            ))}
          </li>
        ))}
      </ul>
    </aside>
  );
}
