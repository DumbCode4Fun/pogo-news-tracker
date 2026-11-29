import {
  chainSteps, chainSummary, chooseBaseline, dayKey, emptyState, eventStatus, eventTime,
  fromHash, groupByDay, isActive, isNew, matches, safeUrl, toHash,
} from "./filters.js";

const PAGE_SIZE = 80;
const CALENDAR_COLLAPSE = 5;
const SEEN_KEY = "pogo-news:last-visit";
const SESSION_KEY = "pogo-news:baseline";
const LABEL_CLASS = {
  "Official": "official", "Official tease": "tease", "Datamine": "datamine",
  "Leak": "leak", "Rumor / analysis": "rumor",
};

const $ = (id) => document.getElementById(id);
const dayFormat = new Intl.DateTimeFormat("en-GB", { weekday: "long", day: "numeric", month: "long", year: "numeric" });
const shortDate = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short" });
const eventFormat = new Intl.DateTimeFormat("en-GB", { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
const stampFormat = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

let data;
let state;
let baseline = "";
let limit = PAGE_SIZE;
let byId = new Map();
let chainsById = new Map();

// Storage can be blocked (private windows); the page works without it.
function read(store, key) {
  try { return window[store].getItem(key); } catch { return null; }
}
function write(store, key, value) {
  try { window[store].setItem(key, value); } catch { /* ignored */ }
}

function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value === undefined || value === null || value === false) continue;
    if (key === "class") node.className = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value === true ? "" : value);
  }
  node.append(...children.filter((c) => c !== null && c !== undefined && c !== false));
  return node;
}

function link(url, text) {
  return safeUrl(url)
    ? el("a", { href: url, target: "_blank", rel: "noopener noreferrer" }, text)
    : el("span", {}, text);
}

function sourceName(id) {
  return data.sources[id]?.name ?? id;
}

function eventLine(event) {
  const start = eventTime(event.start);
  const end = eventTime(event.end);
  if (!start && !end) return null;
  const status = eventStatus(event);
  const range = start && end && dayKey(start) === dayKey(end)
    ? `${eventFormat.format(start)} – ${end.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" })}`
    : [start && eventFormat.format(start), end && eventFormat.format(end)].filter(Boolean).join(" → ");
  return el("p", { class: "when" },
    status ? el("span", { class: `status ${status.split(" ")[0].toLowerCase()}` }, status) : null,
    ` ${range}`);
}

// Claude's text is shown as an addition, never in place of the source's own.
function aiLine(item) {
  return el("p", { class: "ai" },
    el("strong", {}, "Claude: "), item.ai.summary,
    item.ai.label !== item.label ? el("span", { class: "muted" }, ` (suggests the label “${item.ai.label}”)`) : null);
}

function card(item) {
  const chain = item.chain ? chainsById.get(item.chain) : null;
  return el("article", { class: `card ${LABEL_CLASS[item.label] ?? ""}` },
    el("div", { class: "meta" },
      el("span", { class: "badge" }, item.label),
      el("span", { class: "topic" }, item.topic),
      el("span", { class: "muted" }, sourceName(item.source)),
      isNew(item, baseline) ? el("span", { class: "new" }, "New") : null),
    el("h3", {}, link(item.url, item.title)),
    item.event ? eventLine(item.event) : null,
    item.summary ? el("p", { class: "summary" }, item.summary) : null,
    item.ai ? aiLine(item) : null,
    item.also?.length ? el("p", { class: "also" }, ...item.also.flatMap((extra, i) => [
      i ? " · " : "", link(extra.url, item.also.length > 1 ? `Other upload ${i + 1} ↗` : "Other upload ↗")])) : null,
    chain ? el("button", { type: "button", class: "link", onclick: () => openChain(chain) },
      `Linked chain (${chain.items.length})`) : null);
}

function daySection(day) {
  const today = dayKey(new Date());
  const yesterday = dayKey(new Date(Date.now() - 86400000));
  const date = new Date(`${day.key}T12:00:00`);
  const name = day.key === today ? "Today" : day.key === yesterday ? "Yesterday" : dayFormat.format(date);
  const calendar = day.items.filter((i) => i.source === "scrapedduck");
  const collapse = calendar.length > CALENDAR_COLLAPSE && !state.query.trim();
  const rest = collapse ? day.items.filter((i) => i.source !== "scrapedduck") : day.items;
  const section = el("section", { class: "day" }, el("h2", {}, name), ...rest.map(card));
  if (collapse) {
    const fresh = calendar.filter((i) => isNew(i, baseline)).length;
    const body = el("div", {});
    const details = el("details", { class: "group" },
      el("summary", {}, `${calendar.length} calendar entries`,
        fresh ? el("span", { class: "new" }, `${fresh} new`) : null),
      body);
    const fill = () => {
      if (!body.childElementCount) {
        const ordered = [...calendar].sort((a, b) => String(a.event?.start).localeCompare(String(b.event?.start)));
        body.append(...ordered.map(card));
      }
    };
    details.addEventListener("toggle", () => details.open && fill());
    if (!rest.length || state.topics.size || state.onlyNew) { fill(); details.open = true; }
    section.append(details);
  }
  return section;
}

function chip(group, value, count) {
  const pressed = state[group].has(value);
  return el("button", {
    type: "button",
    class: `chip ${group === "labels" ? LABEL_CLASS[value] : ""}`,
    "aria-pressed": String(pressed),
    onclick: () => {
      state[group].has(value) ? state[group].delete(value) : state[group].add(value);
      changed();
    },
  }, value, el("span", { class: "n" }, String(count)));
}

function renderChips() {
  // Each count reflects the other filters, so it tells what a click would give.
  for (const [group, field, values] of [["labels", "label", data.labels], ["topics", "topic", data.topics]]) {
    const others = { ...state, [group]: new Set() };
    const pool = data.items.filter((i) => matches(i, others, baseline));
    const focused = document.activeElement?.closest(`#${group}`) ? document.activeElement.firstChild.textContent : null;
    $(group).replaceChildren(...values.map((v) => chip(group, v, pool.filter((i) => i[field] === v).length)));
    if (focused) [...$(group).children].find((c) => c.firstChild.textContent === focused)?.focus();
  }
}

function render() {
  renderChips();
  const found = data.items.filter((i) => matches(i, state, baseline));
  const days = groupByDay(found);
  const shown = [];
  let used = 0;
  for (const day of days) {
    if (used >= limit) break;
    shown.push(day);
    // A folded calendar group takes one line, however many entries it holds.
    const calendar = day.items.filter((item) => item.source === "scrapedduck").length;
    used += day.items.length - (calendar > CALENDAR_COLLAPSE ? calendar - 1 : 0);
  }
  $("timeline").replaceChildren(...shown.map(daySection));
  if (!found.length) {
    $("timeline").replaceChildren(el("p", { class: "empty" },
      data.items.length ? "Nothing matches these filters." : "No news saved yet. Run the tracker first."));
  }
  $("more").hidden = shown.length === days.length;
  $("count").textContent = isActive(state)
    ? `${found.length} of ${data.items.length} items` : `${data.items.length} items`;
  $("clear").hidden = !isActive(state);
  const fresh = data.items.filter((i) => isNew(i, baseline)).length;
  $("only-new").hidden = !fresh && !state.onlyNew;
  $("only-new").textContent = `New since last visit: ${fresh}`;
  $("only-new").setAttribute("aria-pressed", String(state.onlyNew));
  $("mark-seen").hidden = !fresh;
}

function changed() {
  limit = PAGE_SIZE;
  history.replaceState(null, "", toHash(state) || location.pathname + location.search);
  render();
}

function openChain(chain) {
  const steps = chainSteps(chain, byId, data.stages);
  $("chain-title").textContent = chain.title;
  $("chain-summary").replaceChildren(...chainSummary(steps).flatMap((s, i) => [
    i ? " → " : "", el("strong", {}, s.stage), ` ${shortDate.format(s.at)}`,
  ]));
  $("chain-steps").replaceChildren(...steps.map((s) => el("li", {},
    el("div", { class: "meta" },
      el("strong", {}, s.stage),
      el("span", {}, shortDate.format(s.at)),
      el("span", { class: "muted" }, sourceName(s.item.source))),
    link(s.item.url, s.item.title))));
  $("chain").showModal();
}

function renderStatus() {
  $("updated").textContent = data.updated
    ? `Last updated ${stampFormat.format(new Date(data.updated))}` : "Never updated";
  const stale = data.updated && Date.now() - new Date(data.updated) > 36 * 3600 * 1000;
  if (stale) $("updated").append(el("span", { class: "warn" }, " — updates seem to have stopped"));
  $("sources").replaceChildren(...Object.values(data.sources).map((source) => {
    let text = "switched off";
    let kind = "off";
    if (source.ok === false) {
      kind = "bad";
      text = `failed at the last check (${source.error})`
        + (source.success ? `, last worked ${stampFormat.format(new Date(source.success))}` : "");
    } else if (source.enabled && source.ok) {
      kind = "good";
      text = `working, checked ${stampFormat.format(new Date(source.checked))}`;
    } else if (source.enabled) {
      kind = "off";
      text = "not checked yet";
    }
    return el("li", { class: kind }, el("strong", {}, source.name), `: ${text}`);
  }));
  const record = data.record ?? [];
  $("record-block").hidden = !record.length;
  $("record").replaceChildren(...record.map((r) => el("li", {},
    el("strong", {}, `${sourceName(r.source)}, ${r.label}`),
    `: ${r.announced} of ${r.claims} announced later`)));
  if (data.repoUrl && safeUrl(data.repoUrl)) {
    $("run-now").href = `${data.repoUrl}/actions/workflows/update.yml`;
    $("run-now").hidden = false;
  }
}

async function start() {
  const response = await fetch("data.json", { cache: "no-cache" });
  if (!response.ok) throw new Error(`data.json: HTTP ${response.status}`);
  data = await response.json();
  byId = new Map(data.items.map((i) => [i.id, i]));
  chainsById = new Map(data.chains.map((c) => [c.id, c]));
  baseline = chooseBaseline(read("localStorage", SEEN_KEY), read("sessionStorage", SESSION_KEY));
  write("sessionStorage", SESSION_KEY, baseline);
  write("localStorage", SEEN_KEY, data.updated ?? "");
  state = fromHash(location.hash, data.labels, data.topics);
  $("search").value = state.query;

  $("search").addEventListener("input", (event) => { state.query = event.target.value; changed(); });
  $("only-new").addEventListener("click", () => { state.onlyNew = !state.onlyNew; changed(); });
  $("clear").addEventListener("click", () => { state = emptyState(); $("search").value = ""; changed(); });
  $("mark-seen").addEventListener("click", () => {
    baseline = data.updated;
    write("sessionStorage", SESSION_KEY, baseline);
    state.onlyNew = false;
    changed();
  });
  $("more").addEventListener("click", () => { limit += PAGE_SIZE; render(); });
  $("chain-close").addEventListener("click", () => $("chain").close());
  $("chain").addEventListener("click", (event) => event.target === $("chain") && $("chain").close());
  window.addEventListener("hashchange", () => {
    state = fromHash(location.hash, data.labels, data.topics);
    $("search").value = state.query;
    render();
  });
  renderStatus();
  render();
}

start().catch((error) => {
  $("updated").textContent = "Could not load the news list.";
  console.error(error);
});
