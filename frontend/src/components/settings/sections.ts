export type SettingsSection =
  | "general"
  | "models"
  | "updates"
  | "devices"
  | "users"
  | "audit"
  | "security";

export type SettingsNavItem = {
  id: SettingsSection;
  label: string;
  adminOnly?: boolean;
};

export type SettingsNavGroup = {
  id: "desktop" | "admin" | "account";
  label: string;
  desktopOnly?: boolean;
  items: SettingsNavItem[];
};

export const SETTINGS_NAV: SettingsNavGroup[] = [
  {
    id: "desktop",
    label: "桌面",
    desktopOnly: true,
    items: [
      { id: "general", label: "通用" },
      { id: "models", label: "模型" },
      { id: "updates", label: "更新" },
    ],
  },
  {
    id: "admin",
    label: "管理",
    items: [
      { id: "devices", label: "设备" },
      { id: "users", label: "用户", adminOnly: true },
      { id: "audit", label: "审计", adminOnly: true },
    ],
  },
  {
    id: "account",
    label: "账户",
    items: [{ id: "security", label: "安全" }],
  },
];

export function isDesktopSection(section: SettingsSection): boolean {
  return section === "general" || section === "models" || section === "updates";
}

export function sectionLabel(section: SettingsSection): string {
  for (const group of SETTINGS_NAV) {
    const item = group.items.find((entry) => entry.id === section);
    if (item) return item.label;
  }
  return "设置";
}

export function resolveSettingsSection(
  section: SettingsSection,
  options: { desktop: boolean; admin: boolean },
): SettingsSection {
  if (isDesktopSection(section) && !options.desktop) return "devices";
  if ((section === "users" || section === "audit") && !options.admin) return "devices";
  return section;
}

export function visibleSettingsNav(options: { desktop: boolean; admin: boolean }): SettingsNavGroup[] {
  return SETTINGS_NAV.filter((group) => !group.desktopOnly || options.desktop).map((group) => ({
    ...group,
    items: group.items.filter((item) => !item.adminOnly || options.admin),
  }));
}
