// Pure logic behind the page: filtering, grouping, "new" markers and chains.
// No DOM access here, so it can be tested with `node --test`.

export function fold(text) {
  return String(text ?? "").normalize("NFD").replace(/\p{Diacritic}/gu, "").toLowerCase();
}

export const VIEWS = ["now", "calendar", "news", "leaks", "guides"];

export const STATUSES = ["unannounced", "teased", "announced", "live"];

export function emptyState(view = "now", month = "", status = "") {
  return { view, month, status, labels: new Set(), topics: new Set(), query: "", onlyNew: false };
}

export function isActive(state) {
  return state.labels.size > 0 || state.topics.size > 0 || state.query.trim() !== "" || state.onlyNew;
}

// Several choices inside one group widen the result; groups narrow each other.
export function matches(item, state, baseline = null) {
  if (state.labels.size && !state.labels.has(item.label)) return false;
  if (state.topics.size && !state.topics.has(item.topic)) return false;
  if (state.onlyNew && !isNew(item, baseline)) return false;
  const words = fold(state.query).split(/\s+/).filter(Boolean);
  if (words.length) {
    const found = item.finding ? `${item.finding.feature} ${item.finding.note} ${item.finding.app}` : "";
    const text = fold(`${item.title} ${item.summary} ${item.ai?.summary ?? ""} ${found}`);
    if (!words.every((word) => text.includes(word))) return false;
  }
  return true;
}

export function toHash(state) {
  const params = new URLSearchParams();
  if (state.view && state.view !== "now") params.set("view", state.view);
  if (state.view === "calendar" && state.month) params.set("month", state.month);
  if (state.view === "leaks" && state.status) params.set("status", state.status);
  for (const label of state.labels) params.append("label", label);
  for (const topic of state.topics) params.append("topic", topic);
  if (state.query.trim()) params.set("q", state.query.trim());
  if (state.onlyNew) params.set("new", "1");
  const text = params.toString();
  return text ? `#${text}` : "";
}

export function fromHash(hash, labels, topics) {
  const params = new URLSearchParams(String(hash || "").replace(/^#/, ""));
  const view = params.get("view");
  const month = params.get("month") ?? "";
  return {
    view: VIEWS.includes(view) ? view : "now",
    month: /^\d{4}-\d{2}$/.test(month) ? month : "",
    status: STATUSES.includes(params.get("status")) ? params.get("status") : "",
    labels: new Set(params.getAll("label").filter((v) => labels.includes(v))),
    topics: new Set(params.getAll("topic").filter((v) => topics.includes(v))),
    query: params.get("q") ?? "",
    onlyNew: params.get("new") === "1",
  };
}

export function isNew(item, baseline) {
  return Boolean(baseline) && item.first_seen > baseline;
}

// The baseline is the data timestamp of the previous visit. It is held for the
// whole browser session so that reloading does not wipe the markers.
export function chooseBaseline(previousVisit, sessionBaseline) {
  if (sessionBaseline !== null && sessionBaseline !== undefined) return sessionBaseline;
  return previousVisit || "";
}

export function dayKey(date) {
  const d = new Date(date);
  const two = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}`;
}

// Newest day first, newest item first inside a day, in the viewer's time zone.
export function groupByDay(items) {
  const sorted = [...items].sort((a, b) => (a.date < b.date ? 1 : a.date > b.date ? -1 : 0));
  const days = [];
  for (const item of sorted) {
    const key = dayKey(item.date);
    if (!days.length || days[days.length - 1].key !== key) days.push({ key, items: [] });
    days[days.length - 1].items.push(item);
  }
  return days;
}

// Calendar times without a trailing Z are the player's local time, which is also
// how the Date constructor reads them.
export function eventTime(text) {
  if (!text) return null;
  const time = new Date(text);
  return Number.isNaN(time.getTime()) ? null : time;
}

export function eventStatus(event, now = new Date()) {
  if (!event) return "";
  const start = eventTime(event.start);
  const end = eventTime(event.end);
  if (end && end <= now) return "Ended";
  if (start && start > now) return "Upcoming";
  if (start) return "Live now";
  return "";
}

// "Datamined → Teased → Announced → Live", in the order things happened.
export function chainSteps(chain, itemsById, stages, now = new Date()) {
  const steps = [];
  let live = null;
  for (const id of chain.items) {
    const item = itemsById.get(id);
    if (!item) continue;
    // A calendar entry is dated when we first saw it, which is not an announcement.
    const stage = item.event ? "Listed" : stages[item.label] ?? item.label;
    steps.push({ stage, at: new Date(item.date), item });
    const start = eventTime(item.event?.start);
    if (start && (!live || start < live.at)) {
      live = { stage: start <= now ? "Live" : "Goes live", at: start, item };
    }
  }
  if (live) steps.push(live);
  return steps.sort((a, b) => a.at - b.at);
}

// The one-line version: each stage once, at its first date.
export function chainSummary(steps) {
  const seen = new Map();
  for (const step of steps) if (!seen.has(step.stage)) seen.set(step.stage, step.at);
  return [...seen].map(([stage, at]) => ({ stage, at }));
}

export function safeUrl(url) {
  return typeof url === "string" && /^https:\/\/[^\s"'<>\\@]+$/.test(url);
}
