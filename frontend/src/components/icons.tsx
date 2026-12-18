/**
 * Modified derivative of https://github.com/Fei2411/DS-Bot
 * ds-bot/src/client/icons.js at commit 71d344bf193f3f18185f25de3d8e5c483046910a.
 * Copyright 2026 Fei2411 and the DS Bot contributors
 * Licensed under the Apache License, Version 2.0.
 */

import type { ReactNode, SVGProps } from "react";

type IconProps = SVGProps<SVGSVGElement>;

function Svg({
  size,
  children,
  ...rest
}: IconProps & { size: number; children: ReactNode }) {
  return (
    <svg width={size} height={size} viewBox="0 0 20 20" aria-hidden="true" {...rest}>
      {children}
    </svg>
  );
}

function LineIcon({ paths, size = 15 }: { paths: string[]; size?: number }) {
  return (
    <Svg
      size={size}
      fill="none"
      stroke="currentColor"
      strokeWidth={1.5}
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      {paths.map((d) => (
        <path key={d} d={d} />
      ))}
    </Svg>
  );
}

export function PlusIcon() {
  return (
    <Svg size={18}>
      <path d="M10 3.5v13M3.5 10h13" stroke="currentColor" strokeWidth={1.6} strokeLinecap="round" />
    </Svg>
  );
}

export function SearchIcon() {
  return (
    <Svg size={16}>
      <circle cx={8.5} cy={8.5} r={5.5} stroke="currentColor" strokeWidth={1.6} fill="none" />
      <path d="M13 13l4 4" stroke="currentColor" strokeWidth={1.6} strokeLinecap="round" />
    </Svg>
  );
}

export function SidebarIcon() {
  return (
    <Svg size={16} fill="none" stroke="currentColor" strokeWidth={1.6}>
      <rect x={3} y={4} width={14} height={12} rx={2.5} />
      <path d="M8 4v12" />
    </Svg>
  );
}

export function ArrowUpIcon() {
  return (
    <Svg size={16}>
      <path
        d="M10 16V4M5 9l5-5 5 5"
        stroke="currentColor"
        strokeWidth={1.8}
        fill="none"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </Svg>
  );
}

export function StopIcon() {
  return (
    <Svg size={14} fill="currentColor">
      <rect x={5} y={5} width={10} height={10} rx={2} />
    </Svg>
  );
}

export function CloseIcon() {
  return (
    <Svg size={16}>
      <path d="M5 5l10 10M15 5L5 15" stroke="currentColor" strokeWidth={1.6} strokeLinecap="round" />
    </Svg>
  );
}

export function PencilIcon() {
  return (
    <LineIcon
      paths={[
        "M9 4H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h8a2 2 0 0 0 2-2v-3",
        "M14.3 3.7a1.6 1.6 0 0 1 2.3 2.3L10.5 12l-3 .8.8-3z",
      ]}
    />
  );
}

export function TrashIcon() {
  return (
    <LineIcon
      paths={[
        "M3.5 5.5h13",
        "M8 5.5V4a1 1 0 0 1 1-1h2a1 1 0 0 1 1 1v1.5",
        "M5 5.5l.7 10A1.5 1.5 0 0 0 7.2 17h5.6a1.5 1.5 0 0 0 1.5-1.5l.7-10",
        "M8.5 9v4.5M11.5 9v4.5",
      ]}
    />
  );
}

export function CopyIcon() {
  return (
    <LineIcon
      paths={[
        "M4 12.5V5.5A1.5 1.5 0 0 1 5.5 4H13",
        "M8.5 7h6A1.5 1.5 0 0 1 16 8.5v6a1.5 1.5 0 0 1-1.5 1.5h-6A1.5 1.5 0 0 1 7 14.5v-6A1.5 1.5 0 0 1 8.5 7z",
      ]}
    />
  );
}

export function RefreshIcon() {
  return (
    <LineIcon
      paths={[
        "M15.5 8.5A5.75 5.75 0 0 0 5 6.6",
        "M4.5 3.75v3.5H8",
        "M4.5 11.5A5.75 5.75 0 0 0 15 13.4",
        "M15.5 16.25v-3.5H12",
      ]}
    />
  );
}

export function ThumbUpIcon() {
  return (
    <LineIcon
      paths={[
        "M6.5 9.25v7.25H4a1 1 0 0 1-1-1v-5.25a1 1 0 0 1 1-1z",
        "M6.5 9.25l2.8-5.5a1.5 1.5 0 0 1 2.7 1.1l-.65 3.15h4.1a1.5 1.5 0 0 1 1.46 1.84l-1.12 4.75a1.5 1.5 0 0 1-1.46 1.16H6.5",
      ]}
    />
  );
}

export function ThumbDownIcon() {
  return (
    <LineIcon
      paths={[
        "M6.5 10.75V3.5H4a1 1 0 0 0-1 1v5.25a1 1 0 0 0 1 1z",
        "M6.5 10.75l2.8 5.5a1.5 1.5 0 0 0 2.7-1.1l-.65-3.15h4.1a1.5 1.5 0 0 0 1.46-1.84l-1.12-4.75a1.5 1.5 0 0 0-1.46-1.16H6.5",
      ]}
    />
  );
}

export function GearIcon() {
  return (
    <LineIcon
      paths={[
        "M10 7.4a2.6 2.6 0 1 1 0 5.2 2.6 2.6 0 0 1 0-5.2z",
        "M7.85 4.4l.29-1.87a7.7 7.7 0 0 1 3.72 0l.29 1.87a6 6 0 0 1 1.63.94l1.76-.69a7.7 7.7 0 0 1 1.86 3.23l-1.47 1.18a6 6 0 0 1 0 1.88l1.47 1.18a7.7 7.7 0 0 1-1.86 3.23l-1.76-.69a6 6 0 0 1-1.63.94l-.29 1.87a7.7 7.7 0 0 1-3.72 0l-.29-1.87a6 6 0 0 1-1.63-.94l-1.76.69a7.7 7.7 0 0 1-1.86-3.23l1.47-1.18a6 6 0 0 1 0-1.88L2.6 7.88a7.7 7.7 0 0 1 1.86-3.23l1.76.69a6 6 0 0 1 1.63-.94z",
      ]}
    />
  );
}

export function InfoIcon() {
  return <LineIcon paths={["M10 3.5a6.5 6.5 0 1 1 0 13 6.5 6.5 0 0 1 0-13z", "M10 9.25v4", "M10 6.6h.01"]} />;
}

export function MemoryIcon() {
  return (
    <LineIcon
      paths={[
        "M5.5 3.5h8A1.5 1.5 0 0 1 15 5v10a1.5 1.5 0 0 1-1.5 1.5h-8z",
        "M5.5 3.5v13",
        "M8.5 7.5h3.5M8.5 10.5h2.5",
        "M12 3.5v4l1-.8 1 .8",
      ]}
    />
  );
}

export function FileIcon() {
  return <LineIcon paths={["M5.5 3.5h5.5l3.5 3.5v9.5h-9z", "M11 3.5V7h3.5"]} />;
}

export function CodeIcon() {
  return <LineIcon paths={["M7 6.5L3.5 10 7 13.5", "M13 6.5L16.5 10 13 13.5", "M11.2 4.5l-2.4 11"]} />;
}

export function PlugIcon() {
  return <LineIcon paths={["M7 3v4M13 3v4", "M5 7h10v2.5a5 5 0 0 1-10 0z", "M10 14.5V17"]} />;
}

export function CalendarIcon() {
  return (
    <LineIcon
      paths={[
        "M5.5 5h9A1.5 1.5 0 0 1 16 6.5v8a1.5 1.5 0 0 1-1.5 1.5h-9A1.5 1.5 0 0 1 4 14.5v-8A1.5 1.5 0 0 1 5.5 5z",
        "M4 8.75h12",
        "M7.25 3.5v3M12.75 3.5v3",
      ]}
    />
  );
}

export function PersonIcon() {
  return (
    <LineIcon
      paths={["M10 3.5a3 3 0 1 1 0 6 3 3 0 0 1 0-6z", "M4 16.5c.7-3 3.1-4.8 6-4.8s5.3 1.8 6 4.8"]}
    />
  );
}

export function SignOutIcon() {
  return (
    <LineIcon
      paths={[
        "M8.5 17H6a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h2.5",
        "M10 10h6.5",
        "M13.5 7l3 3-3 3",
      ]}
    />
  );
}

export function MonitorIcon() {
  return (
    <LineIcon
      paths={[
        "M3.5 4.5h13A1.5 1.5 0 0 1 18 6v7a1.5 1.5 0 0 1-1.5 1.5h-13A1.5 1.5 0 0 1 2 13V6a1.5 1.5 0 0 1 1.5-1.5z",
        "M8 17.5h4",
        "M10 14.5v3",
      ]}
    />
  );
}

export function LockIcon() {
  return (
    <LineIcon
      paths={[
        "M6.5 9V7a3.5 3.5 0 0 1 7 0v2",
        "M4.5 9h11a2 2 0 0 1 2 2v4a2 2 0 0 1-2 2h-11a2 2 0 0 1-2-2v-4a2 2 0 0 1 2-2z",
      ]}
    />
  );
}

export function CheckIcon() {
  return <LineIcon paths={["M4.5 10.5l3.5 3.5 7.5-8"]} />;
}

export function PeopleIcon() {
  return (
    <Svg size={15} fill="none" stroke="currentColor" strokeWidth={1.5} strokeLinecap="round">
      <circle cx={7.5} cy={7} r={3} />
      <path d="M2 16.5c.6-2.8 2.8-4.5 5.5-4.5s4.9 1.7 5.5 4.5" />
      <path d="M13 4.3a3 3 0 0 1 0 5.4M15 12.4c1.6.6 2.6 2 3 4.1" />
    </Svg>
  );
}

export function SlidersIcon() {
  return (
    <LineIcon
      paths={["M4 6.5h5M12.5 6.5H16M4 13.5h4M11.5 13.5H16", "M10.5 4.5v4M9.5 11.5v4"]}
    />
  );
}

export function GaugeIcon() {
  return <LineIcon paths={["M3.5 13.5a6.5 6.5 0 1 1 13 0", "M10 13.5l3-4", "M10 13.5h.01"]} />;
}

export function CloudDownloadIcon() {
  return (
    <LineIcon
      paths={[
        "M6.5 15.25H5.75a3.25 3.25 0 0 1-.55-6.45 4.75 4.75 0 0 1 9.2-1.1 3.75 3.75 0 0 1 .1 7.55H13.5",
        "M10 9.75v7",
        "M7.75 14.5L10 16.75l2.25-2.25",
      ]}
    />
  );
}
