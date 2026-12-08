/** AION mark: a lime tile with a friendly speech bubble and a small spark. */
export default function Logo({ size = 36 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 64 64" aria-hidden="true">
      <defs>
        <linearGradient id="aion-logo" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#bef264" />
          <stop offset="1" stopColor="#84cc16" />
        </linearGradient>
      </defs>
      <rect x="2" y="2" width="60" height="60" rx="18" fill="url(#aion-logo)" />
      <path d="M18 22a8 8 0 0 1 8-8h14a8 8 0 0 1 8 8v10a8 8 0 0 1-8 8h-9l-8 7v-7.4A8 8 0 0 1 18 32z" fill="#0b0f19" />
      <circle cx="27" cy="27" r="2.6" fill="#a3e635" />
      <circle cx="37" cy="27" r="2.6" fill="#a3e635" />
      <path d="M48 42l1.6 3.4L53 47l-3.4 1.6L48 52l-1.6-3.4L43 47l3.4-1.6z" fill="#0b0f19" />
    </svg>
  );
}
