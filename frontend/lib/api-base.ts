// Where the backend API lives.
//
// On the computer running the app this is NEXT_PUBLIC_API_URL (default
// http://localhost:8000). When the app is opened from another device (an ASHA
// worker's phone on the same Wi-Fi), "localhost" would mean the phone itself,
// and an https page may not call an http API, so in either case calls go to the
// same address the page came from and next.config.ts forwards /api/* to the backend.
const CONFIGURED = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
const LOCAL = /^(localhost|127\.0\.0\.1|\[::1\])$/;

export function apiBase(): string {
  if (typeof window === "undefined") return CONFIGURED;
  const pointsAtThisMachine = /\/\/(localhost|127\.0\.0\.1)(:|\/|$)/.test(CONFIGURED);
  const viaThisSite = !LOCAL.test(window.location.hostname) || window.location.protocol === "https:";
  return pointsAtThisMachine && viaThisSite ? "" : CONFIGURED;
}
