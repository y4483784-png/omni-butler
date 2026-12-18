import { useEffect, useState } from "react";
import { getLocalDeviceStatus, listDevices, revokeDevice, type DesktopDevice } from "../api/client";
import { isDesktopShell, recreateLocalDevice, type LocalDeviceStatus } from "../desktop/bridge";
import { formatLocalDateTime } from "../utils/localTime";
import { useAdminDialog } from "./useAdminDialog";

type Props = {
  onClose: () => void;
};

export function DevicesPanel({ onClose }: Props) {
  const dialog = useAdminDialog(onClose);
  const [rows, setRows] = useState<DesktopDevice[]>([]);
  const [status, setStatus] = useState<LocalDeviceStatus | null>(null);
  const [error, setError] = useState("");
  const [busyId, setBusyId] = useState<number | null>(null);
  const [recreating, setRecreating] = useState(false);
  const desktop = isDesktopShell();

  useEffect(() => {
    let cancelled = false;
    listDevices()
      .then((items) => {
        if (!cancelled) setRows(items);
      })
      .catch((err) => {
        if (!cancelled) setError(err instanceof Error ? err.message : "加载失败");
      });
    if (isDesktopShell()) {
      getLocalDeviceStatus()
        .then((next) => {
          if (!cancelled) setStatus(next);
        })
        .catch((err) => {
          if (!cancelled) setError(err instanceof Error ? err.message : "加载失败");
        });
    }
    return () => {
      cancelled = true;
    };
  }, []);

  async function onRevoke(id: number) {
    setError("");
    setBusyId(id);
    try {
      await revokeDevice(id);
      setRows(await listDevices());
      if (isDesktopShell()) setStatus(await getLocalDeviceStatus());
    } catch (err) {
      setError(err instanceof Error ? err.message : "撤销失败");
    } finally {
      setBusyId(null);
    }
  }

  async function recreate() {
    setError("");
    setRecreating(true);
    try {
      await recreateLocalDevice();
      const [items, next] = await Promise.all([listDevices(), getLocalDeviceStatus()]);
      setRows(items);
      setStatus(next);
    } catch (err) {
      setError(err instanceof Error ? err.message : "无法重新建立本机设备");
    } finally {
      setRecreating(false);
    }
  }

  return (
    <dialog className="admin-card" ref={dialog.ref} onClick={dialog.onClick} onCancel={dialog.onCancel}>
      <h2>设备</h2>
      {error ? <p className="auth-error">{error}</p> : null}
      {desktop ? (
        <section className="device-status" aria-label="本机设备状态">
          <h3>本机设备状态</h3>
          {status?.state === "active" ? (
            <>
              {status.label ? <p>{status.label}</p> : null}
              <p>本机工具已就绪</p>
            </>
          ) : null}
          {status?.state === "revoked" ? <p>本机设备已撤销，本地工具已停用</p> : null}
          {status?.state === "not_enrolled" ? <p>本机设备尚未建立</p> : null}
          {status && status.state !== "active" ? (
            <button type="button" className="btn-primary" disabled={recreating} onClick={() => void recreate()}>
              重新建立本机设备
            </button>
          ) : null}
        </section>
      ) : null}
      <div className="audit-table-wrap">
        <table className="audit-table">
          <tbody>
            {rows.map((row) => (
              <tr key={row.id}>
                <td>{row.label}</td>
                <td>{formatLocalDateTime(row.created_at)}</td>
                <td>
                  <button
                    type="button"
                    className="sidebar-link"
                    disabled={busyId === row.id}
                    onClick={() => void onRevoke(row.id)}
                  >
                    撤销
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {rows.length === 0 && !error ? <p className="auth-sub">还没有设备</p> : null}
      </div>
      <div className="admin-actions">
        <button type="button" className="admin-cancel" onClick={onClose}>
          关闭
        </button>
      </div>
    </dialog>
  );
}
