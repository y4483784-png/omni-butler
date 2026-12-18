type Props = {
  decorative?: boolean;
  size?: number;
};

export function BrandMark({ decorative = false, size = 28 }: Props) {
  return (
    <svg
      className="brand-mark"
      width={size}
      height={size}
      viewBox="0 0 32 32"
      aria-hidden={decorative ? true : undefined}
      role={decorative ? undefined : "img"}
      aria-label={decorative ? undefined : "Omni-Butler"}
    >
      <rect x="1.5" y="1.5" width="29" height="29" rx="8.5" fill="var(--ob-accent)" />
      <path
        fill="#FFFFFF"
        d="M16 6.4c-.83 0-1.5.67-1.5 1.5v.55c-2.72.78-4.7 3.28-4.7 6.25v2.85L8.15 20.7h15.7L22.2 17.55v-2.85c0-2.97-1.98-5.47-4.7-6.25V7.9c0-.83-.67-1.5-1.5-1.5z"
      />
      <path fill="#FFFFFF" d="M13.15 22.35c.48 1.42 1.55 2.35 2.85 2.35s2.37-.93 2.85-2.35h-5.7z" />
    </svg>
  );
}
