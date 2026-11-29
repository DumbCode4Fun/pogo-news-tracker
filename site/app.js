// Loads the data, keeps the state in the address bar and draws the current section.

import {
  chooseBaseline, emptyState, fromHash, isActive, isNew, matches, safeUrl, toHash,
} from "./filters.js";
import { el, fillChainDialog, fillEventDialog, LABEL_CLASS, stampFormat } from "./ui.js";
import {
  fillDayDialog, PAGE_SIZE, renderCalendar, renderGuides, renderLeaks, renderNews, renderNow,
  renderResults, sectionOf,
} from "./views.js";

const SEEN_KEY = "pogo-news:last-visit";
const SESSION_KEY = "pogo-news:baseline";
const GROUPS_KEY = "pogo-news:hidden-groups";
const VIEW_NAMES = {
  now: "Now & next", calendar: "Calendar", news: "News", leaks: "Datamines & leaks",
  guides: "Guides",
};
const SECTIONS = {
  now: renderNow, calendar: renderCalendar, news: renderNews, leaks: renderLeaks,
  guides: renderGuides,
};

const $ = (id) => document.getElementById(id);
const ctx = { limit: PAGE_SIZE, baseline: "", hiddenGroups: new Set() };
let filtersOpen = false;

// Storage can be blocked (private windows); the page works without it.
function read(store, key) {
  try { return window[store].getItem(key); } catch { return null; }
}
function write(store, key, value) {
  try { window[store].setItem(key, value); } catch { /* ignored */ }
}

function address(state) {
  return toHash(state) || location.pathname + location.search;
}

// Changes within a section replace the history entry; switching sections adds one,
// so the back button returns to the previous section.
function changed({ push = false } = {}) {
  ctx.limit = PAGE_SIZE;
  history[push ? "pushState" : "replaceState"](null, "", address(ctx.state));
  render();
}

function closeDialogs() {
  for (const dialog of document.querySelectorAll("dialog[open]")) dialog.close();
}

function show(dialog) {
  closeDialogs();
  dialog.showModal();
  dialog.querySelector(".dialog-body").scrollTop = 0;
}

ctx.openEvent = (id) => {
  const anchor = ctx.anchors.get(id);
  if (!anchor) return;
  fillEventDialog(ctx, $("event"), anchor);
  show($("event"));
};
ctx.openChain = (chain) => { fillChainDialog(ctx, $("chain"), chain); show($("chain")); };
ctx.openDay = (number) => { fillDayDialog(ctx, $("event"), number); show($("event")); };
ctx.showMore = () => { ctx.limit += PAGE_SIZE; render(); };
ctx.showNew = () => { ctx.state.onlyNew = true; changed({ push: true }); window.scrollTo(0, 0); };
ctx.goToMonth = (month) => { ctx.state.month = month; changed(); };
ctx.showStatus = (status) => { ctx.state.status = status; changed(); };
ctx.toggleGroup = (group) => {
  ctx.hiddenGroups.has(group) ? ctx.hiddenGroups.delete(group) : ctx.hiddenGroups.add(group);
  write("localStorage", GROUPS_KEY, JSON.stringify([...ctx.hiddenGroups]));
  render();
};

function chip(group, value) {
  const { state } = ctx;
  const others = { ...state, [group]: new Set() };
  const field = group === "labels" ? "label" : "topic";
  const count = ctx.data.items.filter((i) => i[field] === value && matches(i, others, ctx.baseline)).length;
  return el("button", {
    type: "button", class: `chip ${group === "labels" ? LABEL_CLASS[value] : ""}`,
    "aria-pressed": String(state[group].has(value)), "data-value": value,
    onclick: () => {
      state[group].has(value) ? state[group].delete(value) : state[group].add(value);
      changed();
    },
  }, value, el("span", { class: "n" }, String(count)));
}

function renderControls() {
  const { state, data } = ctx;
  const focused = document.activeElement?.dataset?.value;
  $("labels").replaceChildren(...data.labels.map((v) => chip("labels", v)));
  $("topics").replaceChildren(...data.topics.map((v) => chip("topics", v)));
  if (focused) document.querySelector(`.chip[data-value="${CSS.escape(focused)}"]`)?.focus();
  const chosen = state.labels.size + state.topics.size;
  $("filters").hidden = !(filtersOpen || chosen);
  $("filter-toggle").setAttribute("aria-expanded", String(!$("filters").hidden));
  $("filter-toggle").textContent = chosen ? `Filters (${chosen})` : "Filters";

  const fresh = data.items.filter((i) => isNew(i, ctx.baseline));
  $("only-new").hidden = !fresh.length && !state.onlyNew;
  $("only-new").textContent = `New since last visit: ${fresh.length}`;
  $("only-new").setAttribute("aria-pressed", String(state.onlyNew));
  $("mark-seen").hidden = !fresh.length;
  $("clear").hidden = !isActive(state);

  $("tabs").replaceChildren(...Object.entries(VIEW_NAMES).map(([view, name]) => {
    const count = view === "now" ? 0 : fresh.filter((i) => sectionOf(i) === view).length;
    return el("a", {
      href: toHash(emptyState(view)) || "#", class: "tab",
      "aria-current": !isActive(state) && state.view === view ? "page" : undefined,
      onclick: (event) => {
        event.preventDefault();
        $("search").value = "";
        filtersOpen = false;
        ctx.state = emptyState(view, view === "calendar" ? state.month : "");
        changed({ push: true });
        window.scrollTo(0, 0);
      },
    }, name, count ? el("span", { class: "count", title: "New since your last visit" }, String(count)) : null);
  }));
  // On narrow screens, bring the current tab into view without moving the page.
  const strip = $("tabs");
  const current = strip.querySelector("[aria-current]");
  if (current) {
    const left = current.offsetLeft - strip.firstElementChild.offsetLeft;
    const right = left + current.offsetWidth;
    if (right > strip.scrollLeft + strip.clientWidth) strip.scrollLeft = right - strip.clientWidth;
    else if (left < strip.scrollLeft) strip.scrollLeft = left;
  }
}

function render() {
  renderControls();
  const { state } = ctx;
  const filtering = isActive(state);
  const content = filtering
    ? renderResults(ctx, ctx.data.items.filter((i) => matches(i, state, ctx.baseline)))
    : SECTIONS[state.view](ctx);
  document.body.dataset.view = filtering ? "results" : state.view;
  $("view").replaceChildren(...content.flat(3).filter(Boolean));
}

function renderFooter() {
  const { data } = ctx;
  $("updated").textContent = data.updated ? `Updated ${stampFormat.format(new Date(data.updated))}` : "Never updated";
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
      text = "not checked yet";
    }
    return el("li", { class: kind }, el("strong", {}, source.name), `: ${text}`);
  }));
  const record = data.record ?? [];
  $("record-block").hidden = !record.length;
  $("record").replaceChildren(...record.map((r) => el("li", {},
    el("strong", {}, `${data.sources[r.source]?.name ?? r.source}, ${r.label}`),
    `: ${r.announced} of ${r.claims} announced later`)));
  if (data.repoUrl && safeUrl(data.repoUrl)) {
    $("run-now").href = `${data.repoUrl}/actions/workflows/update.yml`;
    $("run-now").hidden = false;
  }
}

async function start() {
  const response = await fetch("data.json", { cache: "no-cache" });
  if (!response.ok) throw new Error(`data.json: HTTP ${response.status}`);
  const data = await response.json();
  ctx.data = data;
  ctx.items = new Map(data.items.map((i) => [i.id, i]));
  ctx.chains = new Map(data.chains.map((c) => [c.id, c]));
  ctx.anchors = new Map([...data.events, ...data.stories].map((a) => [a.id, a]));
  ctx.baseline = chooseBaseline(read("localStorage", SEEN_KEY), read("sessionStorage", SESSION_KEY));
  write("sessionStorage", SESSION_KEY, ctx.baseline);
  write("localStorage", SEEN_KEY, data.updated ?? "");
  try {
    const hidden = JSON.parse(read("localStorage", GROUPS_KEY) ?? "[]");
    ctx.hiddenGroups = new Set(hidden.filter((g) => g in data.eventGroups));
  } catch { /* a damaged setting is ignored */ }
  const parse = () => fromHash(location.hash, data.labels, data.topics);
  ctx.state = parse();
  $("search").value = ctx.state.query;

  $("search").addEventListener("input", (event) => { ctx.state.query = event.target.value; changed(); });
  $("filter-toggle").addEventListener("click", () => {
    filtersOpen = $("filters").hidden;
    if (!filtersOpen) { ctx.state.labels.clear(); ctx.state.topics.clear(); }
    changed();
  });
  $("only-new").addEventListener("click", () => { ctx.state.onlyNew = !ctx.state.onlyNew; changed(); });
  $("clear").addEventListener("click", () => {
    filtersOpen = false;
    $("search").value = "";
    ctx.state = emptyState(ctx.state.view, ctx.state.month);
    changed();
  });
  $("mark-seen").addEventListener("click", () => {
    ctx.baseline = data.updated;
    write("sessionStorage", SESSION_KEY, ctx.baseline);
    ctx.state.onlyNew = false;
    changed();
  });
  for (const dialog of document.querySelectorAll("dialog")) {
    dialog.querySelector(".close").addEventListener("click", () => dialog.close());
    dialog.addEventListener("click", (event) => event.target === dialog && dialog.close());
  }
  const navigate = () => {
    closeDialogs();
    ctx.state = parse();
    ctx.limit = PAGE_SIZE;
    $("search").value = ctx.state.query;
    render();
  };
  window.addEventListener("popstate", navigate);
  window.addEventListener("hashchange", navigate);
  renderFooter();
  render();
}

start().catch((error) => {
  $("updated").textContent = "Could not load the news list.";
  console.error(error);
});
