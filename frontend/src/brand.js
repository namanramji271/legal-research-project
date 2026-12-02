// The product name lives in ONE constant (provisional; shape-plan D8). Used for the sidebar
// wordmark, document.title, and index.html's <title> at build time (vite.config.js).
export const APP_NAME = "LexBridge";

/** Browser tab title for a page: "LexBridge · Search", or just the name. */
export function pageTitle(page) {
  return page ? `${APP_NAME} · ${page}` : APP_NAME;
}
