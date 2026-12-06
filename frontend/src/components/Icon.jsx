/**
 * The app's interface icons: one hand-drawn set on a 24px grid, one stroke width (1.75, round caps and
 * joins), drawn inside the same 3–21 box so they share an optical size. Rendered at 20px by default
 * (CSS .icon). No icon library: this keeps the bundle and the dependency list unchanged.
 */
const PATHS = {
  search: (
    <>
      <circle cx="11" cy="11" r="7" />
      <path d="M20.5 20.5 16 16" />
    </>
  ),
  ask: <path d="M4 5.5A1.5 1.5 0 0 1 5.5 4h13A1.5 1.5 0 0 1 20 5.5v9a1.5 1.5 0 0 1-1.5 1.5H10l-4.5 4v-4A1.5 1.5 0 0 1 4 14.5z" />,
  mapping: <path d="M4 8h13m-3-3 3 3-3 3M20 16H7m3-3-3 3 3 3" />,
  upload: <path d="M12 15V4M7.5 8.5 12 4l4.5 4.5M4 15v3.5A1.5 1.5 0 0 0 5.5 20h13a1.5 1.5 0 0 0 1.5-1.5V15" />,
  download: <path d="M12 4v11M7.5 10.5 12 15l4.5-4.5M4 15v3.5A1.5 1.5 0 0 0 5.5 20h13a1.5 1.5 0 0 0 1.5-1.5V15" />,
  info: (
    <>
      <circle cx="12" cy="12" r="8.5" />
      <path d="M12 11v5.5M12 7.75v.01" />
    </>
  ),
  book: <path d="M4 5.5A1.5 1.5 0 0 1 5.5 4H10a2 2 0 0 1 2 2v14a2 2 0 0 0-2-2H4zM20 5.5A1.5 1.5 0 0 0 18.5 4H14a2 2 0 0 0-2 2v14a2 2 0 0 1 2-2h6z" />,
  logout: <path d="M10 4H5.5A1.5 1.5 0 0 0 4 5.5v13A1.5 1.5 0 0 0 5.5 20H10m5-12 4 4-4 4m4-4H9" />,
  menu: <path d="M4 7h16M4 12h16M4 17h16" />,
  close: <path d="M6 6l12 12M18 6 6 18" />,
  collapse: (
    <>
      <rect x="4" y="4" width="16" height="16" rx="2" />
      <path d="M9 4v16M15.5 9.5 13 12l2.5 2.5" />
    </>
  ),
  expand: (
    <>
      <rect x="4" y="4" width="16" height="16" rx="2" />
      <path d="M9 4v16M13 9.5l2.5 2.5-2.5 2.5" />
    </>
  ),
  back: <path d="M15 5l-7 7 7 7" />,
  forward: <path d="M9 5l7 7-7 7" />,
  arrow: <path d="M4 12h15m-5-5 5 5-5 5" />,
  grip: <path d="M9 7l-5 5 5 5M15 7l5 5-5 5" />,
  check: <path d="M5 12.5 10 17.5 19 7" />,
  eye: (
    <>
      <path d="M3 12s3.5-6.5 9-6.5S21 12 21 12s-3.5 6.5-9 6.5S3 12 3 12z" />
      <circle cx="12" cy="12" r="2.75" />
    </>
  ),
  "eye-off": <path d="M4 4l16 16M10.6 6.1A9 9 0 0 1 12 5.5c5.5 0 9 6.5 9 6.5a15 15 0 0 1-2.7 3.4M6.5 7.6C4.3 9.2 3 12 3 12s3.5 6.5 9 6.5a8.6 8.6 0 0 0 4.1-1M10 10.1a2.75 2.75 0 0 0 3.9 3.9" />,
  pause: <path d="M9 5.5v13M15 5.5v13" />,
  play: <path d="M7.5 5.5v13l11-6.5z" />,
  mic: (
    <>
      <rect x="9" y="3.5" width="6" height="11" rx="3" />
      <path d="M5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v2.5" />
    </>
  ),
  speaker: <path d="M4 9.5h3.5L12 5.5v13l-4.5-4H4zM15.5 9a4 4 0 0 1 0 6M18 6.5a7.5 7.5 0 0 1 0 11" />,
  stop: <rect x="6.5" y="6.5" width="11" height="11" rx="1.5" />,
  image: (
    <>
      <rect x="3.5" y="4.5" width="17" height="15" rx="1.5" />
      <circle cx="9" cy="10" r="1.75" />
      <path d="m20.5 15.5-4.5-4.5-8.5 8.5" />
    </>
  ),
  outside: (
    <>
      <circle cx="12" cy="12" r="8.5" />
      <path d="M6 18 18 6" />
    </>
  ),
  folder: <path d="M3.5 7A1.5 1.5 0 0 1 5 5.5h4l2 2.5h8A1.5 1.5 0 0 1 20.5 9.5v8A1.5 1.5 0 0 1 19 19H5a1.5 1.5 0 0 1-1.5-1.5z" />,
  bookmark: <path d="M7 4.5h10A1 1 0 0 1 18 5.5v14l-6-4-6 4v-14A1 1 0 0 1 7 4.5z" />,
  saved: <path d="M7 4.5h10A1 1 0 0 1 18 5.5v14l-6-4-6 4v-14A1 1 0 0 1 7 4.5zM9 10l2.2 2.2L15.5 8" />,
};

export default function Icon({ name, className = "" }) {
  return (
    <svg
      className={`icon${className ? ` ${className}` : ""}`}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.75"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      {PATHS[name]}
    </svg>
  );
}
