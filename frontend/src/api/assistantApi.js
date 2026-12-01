import { fastapiClient } from "./client";

/* Limits mirrored from backend/fastapi_service/app/api/v1/assistant.py */
export const MAX_MESSAGES = 12;
export const MAX_MESSAGE_CHARS = 2000;
export const MAX_TOTAL_CHARS = 12000;
export const MAX_STATE_CHARS = 3800; // backend accepts 4000

/* The frontend uses "kz" for Kazakh; the API uses ISO "kk". */
export const apiLanguage = (lang) => (lang === "kz" ? "kk" : lang || "en");

/* Keep the page state under the size limit by dropping keys from the end. */
export function compactState(state) {
  if (!state || typeof state !== "object") return undefined;
  const out = { ...state };
  const keys = Object.keys(out);
  while (keys.length && JSON.stringify(out).length > MAX_STATE_CHARS) {
    delete out[keys.pop()];
    out.truncated = true;
  }
  return JSON.stringify(out).length > MAX_STATE_CHARS ? { truncated: true } : out;
}

/* Number rounded to `digits` significant digits (null when not a finite number). */
export const sig = (v, digits = 4) =>
  typeof v === "number" && Number.isFinite(v) ? Number(v.toPrecision(digits)) : null;

/* Compact summary of a [{year, value}] series for the page state. */
export function seriesSummary(rows) {
  const pts = (rows || []).filter((r) => typeof r?.value === "number" && Number.isFinite(r.value));
  if (!pts.length) return { n: 0 };
  const first = pts[0];
  const last = pts[pts.length - 1];
  const min = pts.reduce((a, b) => (b.value < a.value ? b : a));
  const max = pts.reduce((a, b) => (b.value > a.value ? b : a));
  return {
    n: pts.length,
    first: [first.year, sig(first.value)],
    last: [last.year, sig(last.value)],
    min: [min.year, sig(min.value)],
    max: [max.year, sig(max.value)],
  };
}

/* Last turns that fit the limits, starting with a user turn. */
export function boundHistory(messages) {
  let list = messages
    .filter((m) => !m.error && (m.role === "user" || m.role === "assistant") && m.content)
    .map((m) => ({ role: m.role, content: String(m.content).slice(0, MAX_MESSAGE_CHARS) }))
    .slice(-MAX_MESSAGES);
  const total = () => list.reduce((n, m) => n + m.content.length, 0);
  while (list.length > 1 && total() > MAX_TOTAL_CHARS) list = list.slice(1);
  while (list.length && list[0].role !== "user") list = list.slice(1);
  return list;
}

// The model is a reasoning model behind a proxy and may retry once: allow a long wait.
export const askAssistant = async ({ messages, page }, signal) => {
  const res = await fastapiClient.post("/assistant/chat", { messages, page }, { signal, timeout: 150000 });
  return res.data;
};
