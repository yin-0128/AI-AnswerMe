const PATHS = {
  sidebar: "M4 5h16v14H4zM9 5v14",
  compose: "M12 5H5v14h14v-7M10 14l1-3 8-8 2 2-8 8z",
  edit: "M4 20h4L19 9l-4-4L4 16zM13 7l4 4",
  search: "M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM16 16l4 4",
  more: "M5 12h.01M12 12h.01M19 12h.01",
  trash: "M5 7h14M10 7V4h4v3M7 7l1 13h8l1-13",
  settings: "M4 7h9M17 7h3M4 17h3M11 17h9M15 5v4M9 15v4",
  send: "M12 19V5M6 11l6-6 6 6",
  plus: "M12 5v14M5 12h14",
  book: "M12 6.500c-2-1.500-5-2-8-1.500v13c3-.5 6 0 8 1.500 2-1.500 5-2 8-1.500V5c-3-.5-6 0-8 1.500zM12 6.500v13",
  up: "M8 11v9H4v-9zM8 11l4-7c2 0 2.500 1.500 2 3l-.7 3H19c1.500 0 2 1 1.700 2.300l-1.300 6c-.3 1-1 1.700-2 1.700H8",
  down: "M16 13V4h4v9zM16 13l-4 7c-2 0-2.500-1.500-2-3l.7-3H5c-1.500 0-2-1-1.700-2.300l1.300-6C4.900 4.700 5.600 4 6.600 4H16",
  close: "M6 6l12 12M18 6L6 18",
  check: "M5 12l5 5 9-10",
  chevron: "M7 10l5 5 5-5",
  sun: "M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM12 3v1M12 20v1M3 12h1M20 12h1M5.600 5.600l.7.7M17.700 17.700l.7.7M5.600 18.400l.7-.7M17.700 6.300l.7-.7",
  moon: "M20 14A8 8 0 0 1 10 4a8 8 0 1 0 10 10z",
  monitor: "M4 5h16v11H4zM9 20h6M12 16v4",
  power: "M12 4v8M7 7a7 7 0 1 0 10 0",
  retry: "M19 12a7 7 0 1 1-2-5M19 4v4h-4",
  alert: "M12 4l9 16H3zM12 10v4M12 17h.01",
  arrowDown: "M12 5v14M6 13l6 6 6-6",
} as const;

export type IconName = keyof typeof PATHS;

export function Icon({ name }: { name: IconName }) {
  return (
    <svg className="icon" viewBox="0 0 24 24" aria-hidden="true">
      <path d={PATHS[name]} />
    </svg>
  );
}

export function Logo() {
  return <img className="logo" src="/favicon.svg" alt="" width={26} height={26} />;
}
