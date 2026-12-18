import { useEffect, useState } from "react";
import { getLocalDeviceStatus, listDevices, revokeDevice, type DesktopDevice } from "../api/client";
import { isDesktopShell, recreateLocalDevice, type LocalDeviceStatus } from "../desktop/bridge";
import { formatLocalDateTime } from "../utils/localTime";

function deviceStatusText(status: LocalDeviceStatus | null): string {
  if (!status) return "";
  if (status.state === "active") {
    return status.label ? `${status.label} 本机工具已就绪` : "本机工具已就绪";
  }
  if (status.state === "revoked") return "本机设备已撤销，本地工具已停用";
  return "本机设备尚未建立";
}

export function DevicesPanel() {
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
    <div className="settings-pane">
      {error ? <p className="auth-error">{error}</p> : null}
      {desktop ? (
        <section className="device-status" aria-label="本机设备状态">
          <div className="device-status-head">
            <span className={`device-status-dot is-${status?.state ?? "not_enrolled"}`} aria-hidden="true" />
            <h3>本机设备状态</h3>
          </div>
          <p>{deviceStatusText(status)}</p>
          {status && status.state !== "active" ? (
            <button type="button" className="btn-primary" disabled={recreating} onClick={() => void recreate()}>
              重新建立本机设备
            </button>
          ) : null}
        </section>
      ) : null}
      <div className="audit-table-wrap">
        <table className="audit-table">
          <thead>
            <tr>
              <th>名称</th>
              <th>建立时间</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.id}>
                <td>{row.label}</td>
                <td>{formatLocalDateTime(row.created_at)}</td>
                <td>
                  <button
                    type="button"
                    className="btn-secondary danger"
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
    </div>
  );
}
