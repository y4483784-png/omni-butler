import { AuditPanel } from "../AuditPanel";
import { ChangePasswordPanel } from "../ChangePasswordPanel";
import { DesktopSettingsPanel } from "../DesktopSettingsPanel";
import { DevicesPanel } from "../DevicesPanel";
import { UserAdminPanel } from "../UserAdminPanel";
import { CloseIcon, CloudDownloadIcon, GaugeIcon, GearIcon, LockIcon, MonitorIcon, PeopleIcon, SlidersIcon } from "../icons";
import { useAdminDialog } from "../useAdminDialog";
import { isDesktopShell } from "../../desktop/bridge";
import {
  resolveSettingsSection,
  sectionLabel,
  visibleSettingsNav,
  type SettingsSection,
} from "./sections";

type Props = {
  section: SettingsSection;
  isAdmin: boolean;
  onSectionChange: (section: SettingsSection) => void;
  onClose: () => void;
};

const SECTION_ICONS = {
  general: GearIcon,
  models: SlidersIcon,
  updates: CloudDownloadIcon,
  devices: MonitorIcon,
  users: PeopleIcon,
  audit: GaugeIcon,
  security: LockIcon,
} as const;

export function SettingsCenter({ section, isAdmin, onSectionChange, onClose }: Props) {
  const dialog = useAdminDialog(onClose);
  const desktop = isDesktopShell();
  const shown = resolveSettingsSection(section, { desktop, admin: isAdmin });
  const groups = visibleSettingsNav({ desktop, admin: isAdmin });

  return (
    <dialog
      className="settings-window admin-card"
      ref={dialog.ref}
      onClick={dialog.onClick}
      onCancel={dialog.onCancel}
      aria-label="设置"
    >
      <nav className="settings-nav" aria-label="设置分组">
        {groups.map((group) => (
          <div key={group.id} className="settings-nav-group">
            <p className="settings-nav-label">{group.label}</p>
            {group.items.map((item) => {
              const Icon = SECTION_ICONS[item.id];
              return (
                <button
                  key={item.id}
                  type="button"
                  className="settings-nav-item"
                  aria-current={shown === item.id ? "page" : undefined}
                  onClick={() => onSectionChange(item.id)}
                >
                  <Icon />
                  {item.label}
                </button>
              );
            })}
          </div>
        ))}
      </nav>
      <div className="settings-main">
        <div className="settings-head">
          <h2>{sectionLabel(shown)}</h2>
        </div>
        <div className="settings-scroll">
          <div className="settings-content">
            {shown === "general" && isDesktopShell() ? (
              <DesktopSettingsPanel section="general" onOpenDevices={() => onSectionChange("devices")} />
            ) : null}
            {shown === "models" && isDesktopShell() ? <DesktopSettingsPanel section="models" /> : null}
            {shown === "updates" && isDesktopShell() ? <DesktopSettingsPanel section="updates" /> : null}
            {shown === "devices" ? <DevicesPanel /> : null}
            {shown === "users" && isAdmin ? <UserAdminPanel /> : null}
            {shown === "audit" && isAdmin ? <AuditPanel /> : null}
            {shown === "security" ? <ChangePasswordPanel /> : null}
          </div>
        </div>
      </div>
      <button type="button" className="settings-close" aria-label="关闭" onClick={onClose}>
        <CloseIcon />
      </button>
    </dialog>
  );
}
