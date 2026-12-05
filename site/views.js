// The sections of the page. Each takes the context and returns elements.

import {
  agenda, dateOf, dayNumber, earlier, eventSpan, isFlagged, isLong, layoutWeek, monthKey,
  monthWeeks, nowAndNext, overlapsMonth, parseMonth,
} from "./calendar.js";
import { dayKey, eventStatus, eventTime, groupByDay, isNew } from "./filters.js";
import {
  badge, card, dayTitle, el, eventTile, findingEntry, groupChip, linkList, newMark, shortDate,
  STATUS_NAMES, statusPill, weekdayDate, whenText,
} from "./ui.js";

export const PAGE_SIZE = 40;
const NEWS_SOURCES = new Set(["official", "eventsites", "youtube"]);
const CLAIMS = new Set(["Datamine", "Leak", "Rumor"]);
const MAX_LANES = 6;
const monthFormat = new Intl.DateTimeFormat("en-GB", { month: "long", year: "numeric" });
const sinceFormat = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "long", year: "numeric" });

// News as it was collected: past events and calendar entries are left out.
const isNews = (item) => NEWS_SOURCES.has(item.source) && !item.past && !item.event;

// Which section each item belongs to, for the "new" counts on the tabs.
export function sectionOf(item) {
  if (item.event) return "calendar";
  if (CLAIMS.has(item.label)) return "leaks";
  if (item.label === "Guide") return "guides";
  return "news";
}

function heading(title, hint) {
  return el("div", { class: "section-head" }, el("h2", {}, title), hint ? el("p", { class: "muted" }, hint) : null);
}

function empty(text) {
  return el("p", { class: "empty" }, text);
}

function moreButton(ctx, shown, total) {
  return shown < total ? el("button", { type: "button", class: "button more", onclick: ctx.showMore }, "Show older") : null;
}

// Cards under day headings, newest first, a page at a time.
function dayList(ctx, items) {
  const days = groupByDay(items);
  const out = [];
  let used = 0;
  for (const day of days) {
    if (used >= ctx.limit) break;
    out.push(el("section", { class: "day" }, el("h3", { class: "day-title" }, dayTitle(day.key)),
      day.items.map((item) => card(ctx, item))));
    used += day.items.length;
  }
  return [out, moreButton(ctx, used, items.length)];
}

export function renderNow(ctx) {
  const { live, soon } = nowAndNext(ctx.data.events);
  const long = (e) => isLong(e, 20);
  const running = live.filter((e) => !long(e));
  const background = live.filter(long);
  const fresh = ctx.data.items.filter((i) => isNew(i, ctx.baseline))
    .sort((a, b) => (a.date < b.date ? 1 : -1));
  const latest = ctx.data.items.filter(isNews)
    .sort((a, b) => (a.date < b.date ? 1 : -1)).slice(0, 5);
  const soonDays = new Map();
  for (const event of soon) {
    const key = dayKey(eventTime(event.start));
    if (!soonDays.has(key)) soonDays.set(key, []);
    soonDays.get(key).push(event);
  }
  return [
    fresh.length ? el("section", { class: "panel highlight" },
      heading(`New since your last visit (${fresh.length})`),
      linkList(ctx, fresh.slice(0, 6).map((i) => i.id)),
      fresh.length > 6 ? el("button", { type: "button", class: "link", onclick: ctx.showNew }, `See all ${fresh.length}`) : null) : null,
    el("section", {}, heading("Happening now"),
      running.length ? el("div", { class: "tiles" }, running.map((e) => eventTile(ctx, e)))
        : empty("Nothing short-term is running right now."),
      background.length ? el("p", { class: "running" }, el("span", { class: "muted" }, "All season: "),
        background.map((e) => el("button", { type: "button", class: `tag g-${e.group}`, onclick: () => ctx.openEvent(e.id) },
          `${e.title} · until ${shortDate.format(eventTime(e.end))}`))) : null),
    el("section", {}, heading("Coming up", "The next 14 days"),
      soonDays.size ? [...soonDays].map(([key, events]) => el("div", { class: "day" },
        el("h3", { class: "day-title" }, weekdayDate.format(new Date(`${key}T12:00:00`))),
        el("div", { class: "tiles" }, events.map((e) => eventTile(ctx, e)))))
        : empty("Nothing announced for the next two weeks.")),
    el("section", {}, heading("Latest official news"),
      latest.map((item) => card(ctx, item)),
      el("a", { class: "button", href: "#view=news" }, "All news")),
  ];
}

const marked = (event) => `${isFlagged(event) ? "⚠ " : ""}${event.title}`;
const over = (event) => (eventStatus(event) === "Ended" ? "ended" : "");

function barLabel(bar) {
  return `${bar.before ? "‹ " : ""}${marked(bar.event)}${bar.after ? " ›" : ""}`;
}

function eventBar(ctx, event, props, text) {
  return el("button", {
    type: "button",
    title: `${event.title}\n${whenText(event)}${isFlagged(event) ? "\nSources differ: open for details" : ""}`,
    ...props, class: `bar g-${event.group} ${over(event)} ${props.class ?? ""}`,
    onclick: () => ctx.openEvent(event.id),
  }, text);
}

function monthGrid(ctx, events, year, month) {
  const today = dayNumber(new Date());
  const names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
  return el("div", { class: "grid", role: "grid", "aria-label": monthFormat.format(new Date(year, month, 1)) },
    el("div", { class: "week names" }, names.map((n) => el("span", {}, n))),
    monthWeeks(year, month).map((week) => {
      const { bars } = layoutWeek(events, week);
      const hidden = new Array(7).fill(0);
      for (const bar of bars.filter((b) => b.lane >= MAX_LANES)) {
        for (let i = bar.column; i < bar.column + bar.length; i += 1) hidden[i] += 1;
      }
      const row = el("div", { class: "week" },
        week.map((day, i) => el("div", {
          class: `cell${day.inMonth ? "" : " outside"}${day.number === today ? " today" : ""}`,
          "data-col": String(i + 1),
        }, el("span", { class: "date" }, String(day.date.getDate())))),
        bars.filter((b) => b.lane < MAX_LANES).map((bar) => eventBar(ctx, bar.event, {
          "data-col": String(bar.column + 1), "data-span": String(bar.length), "data-lane": String(bar.lane + 1),
          class: `${bar.before ? "before" : ""} ${bar.after ? "after" : ""}`,
        }, barLabel(bar))),
        hidden.map((count, i) => (count ? el("button", {
          type: "button", class: "overflow", "data-col": String(i + 1),
          onclick: () => ctx.openDay(week[i].number),
        }, `+${count} more`) : null)));
      return row;
    }));
}

function agendaDays(ctx, days) {
  return days.map((day) => el("section", { class: "day" },
    el("h3", { class: "day-title" }, day.number === dayNumber(new Date()) ? "Today" : weekdayDate.format(day.date)),
    day.entries.map(({ event, running }) => el("button", {
      type: "button", class: `row-event g-${event.group} ${over(event)}`, onclick: () => ctx.openEvent(event.id),
    }, el("span", { class: "tile-title" }, marked(event)),
      el("span", { class: "tile-when" }, running ? `Running until ${shortDate.format(eventTime(event.end))}` : whenText(event))))));
}

function agendaList(ctx, events, year, month) {
  const today = dayNumber(new Date());
  const days = agenda(events, year, month, today);
  const past = earlier(events, year, month, today);
  const box = past.length ? el("details", { class: "earlier", open: ctx.earlierOpen },
    el("summary", {}, `Earlier this month (${past.length})`),
    // No day counts as today, so the list starts on the first of the month.
    agendaDays(ctx, agenda(past, year, month, 0))) : null;
  box?.addEventListener("toggle", () => { ctx.earlierOpen = box.open; });
  return el("div", { class: "agenda" }, box,
    days.length ? agendaDays(ctx, days) : empty("Nothing from here to the end of the month."));
}

// Seasons, passes and other long entries, folded away where space is short.
function longList(ctx, long) {
  const details = el("details", {
    class: "long-box", open: ctx.longOpen ?? window.matchMedia("(min-width: 761px)").matches,
  },
  el("summary", {}, `All month (${long.length})`),
  el("div", { class: "long" }, long.map((e) => eventBar(ctx, e, { class: "inline" },
    `${e.title} · ${shortDate.format(eventTime(e.start))}–${shortDate.format(eventTime(e.end) ?? eventTime(e.start))}`))));
  details.addEventListener("toggle", () => { ctx.longOpen = details.open; });
  return details;
}

export function renderCalendar(ctx) {
  const { year, month } = parseMonth(ctx.state.month);
  const inMonth = ctx.data.events.filter((e) => overlapsMonth(e, year, month));
  const shown = inMonth.filter((e) => !ctx.hiddenGroups.has(e.group));
  const long = shown.filter((e) => isLong(e)).sort((a, b) => a.group.localeCompare(b.group) || a.title.localeCompare(b.title));
  const short = shown.filter((e) => !isLong(e));
  const undated = ctx.data.events.filter((e) => !eventTime(e.start) && !ctx.hiddenGroups.has(e.group));
  const present = Object.keys(ctx.data.eventGroups).filter((g) => ctx.data.events.some((e) => e.group === g));
  const step = (delta) => () => ctx.goToMonth(monthKey(year, month + delta));
  return [
    el("div", { class: "calendar-head" },
      el("h2", {}, monthFormat.format(new Date(year, month, 1))),
      el("div", { class: "stepper" },
        el("button", { type: "button", class: "button", onclick: step(-1), "aria-label": "Previous month" }, "‹"),
        el("button", { type: "button", class: "button", onclick: () => ctx.goToMonth("") }, "Today"),
        el("button", { type: "button", class: "button", onclick: step(1), "aria-label": "Next month" }, "›"))),
    el("div", { class: "chips types", role: "group", "aria-label": "Event types" }, present.map((group) => el("button", {
      type: "button", class: `chip g-${group}`, "aria-pressed": String(!ctx.hiddenGroups.has(group)),
      onclick: () => ctx.toggleGroup(group),
    }, ctx.data.eventGroups[group]))),
    long.length ? longList(ctx, long) : null,
    monthGrid(ctx, short, year, month),
    agendaList(ctx, shown, year, month),
    inMonth.length ? null : empty("No events are listed for this month."),
    undated.length ? el("p", { class: "running" }, el("span", { class: "muted" }, "Date to be announced: "),
      undated.map((e) => el("button", { type: "button", class: `tag g-${e.group}`, onclick: () => ctx.openEvent(e.id) }, e.title))) : null,
    el("p", { class: "muted small" }, ctx.data.calendarSince
      ? `Events that ended before the tracker started were added afterwards from event pages, back to ${sinceFormat.format(new Date(`${ctx.data.calendarSince}T12:00:00`))}. ⚠ marks entries where sources differ.`
      : "The calendar starts on the day the tracker first saw an event; earlier events are not listed."),
  ];
}

// Official posts and videos about one event appear once, together.
function newsEntries(ctx) {
  const entries = [];
  const grouped = new Map();
  for (const item of ctx.data.items.filter(isNews)) {
    const anchor = item.about ? ctx.anchors.get(item.about) : null;
    if (!anchor) {
      entries.push({ date: item.date, item });
      continue;
    }
    if (!grouped.has(anchor.id)) grouped.set(anchor.id, { date: item.date, anchor, members: [] });
    const entry = grouped.get(anchor.id);
    entry.members.push(item);
    if (item.date > entry.date) entry.date = item.date;
  }
  return [...entries, ...grouped.values()].sort((a, b) => (a.date < b.date ? 1 : -1));
}

function storyCard(ctx, { anchor, members }) {
  const lead = members.find((i) => i.source === "official" || i.source === "eventsites") ?? members[0];
  const tease = members.every((i) => i.label === "Official tease");
  return el("article", { class: `card ${tease ? "tease" : "official"} story` },
    el("div", { class: "meta" }, badge(tease ? "Official tease" : "Official"),
      anchor.group ? groupChip(ctx, anchor.group) : null, anchor.group ? statusPill(anchor) : null,
      newMark(ctx, ...members)),
    el("h3", {}, el("button", { type: "button", class: "title", onclick: () => ctx.openEvent(anchor.id) },
      anchor.group ? anchor.title : lead.title)),
    anchor.group ? el("p", { class: "when" }, whenText(anchor)) : null,
    linkList(ctx, members.map((i) => i.id)),
    el("div", { class: "actions" },
      el("button", { type: "button", class: "link", onclick: () => ctx.openEvent(anchor.id) },
        anchor.guides.length ? `Event details and ${anchor.guides.length} guide${anchor.guides.length === 1 ? "" : "s"}` : "Event details")));
}

export function renderNews(ctx) {
  const entries = newsEntries(ctx);
  const out = [];
  let used = 0;
  let current = "";
  let section = null;
  for (const entry of entries) {
    const key = dayKey(entry.date);
    if (used >= ctx.limit && key !== current) break;
    if (key !== current) {
      current = key;
      section = el("section", { class: "day" }, el("h3", { class: "day-title" }, dayTitle(key)));
      out.push(section);
    }
    section.append(entry.item ? card(ctx, entry.item) : storyCard(ctx, entry));
    used += 1;
  }
  return [
    heading("Official news", "Posts and videos from the developer. Everything about one event is grouped."),
    out.length ? out : empty("No official news saved yet."),
    moreButton(ctx, used, entries.length),
  ];
}

function featureGroup(ctx, feature, items) {
  return el("article", { class: "panel feature" },
    el("div", { class: "meta" }, statusCounts(items).map(([status, n]) =>
      el("span", { class: `status s-${status}` }, `${STATUS_NAMES[status]}${items.length > 1 ? ` ${n}` : ""}`))),
    el("h3", {}, feature),
    items.map((item) => findingEntry(ctx, item)));
}

function statusCounts(items) {
  return Object.keys(STATUS_NAMES)
    .map((status) => [status, items.filter((i) => i.finding.status === status).length])
    .filter(([, n]) => n);
}

export function renderLeaks(ctx) {
  const claims = ctx.data.items.filter((i) => CLAIMS.has(i.label));
  const researched = claims.filter((i) => i.finding);
  // A report already summed up as a finding is not listed a second time.
  const cited = new Set(researched.flatMap((i) => i.finding.sources.map((s) => s.url)));
  const collected = claims.filter((i) => !i.finding && !cited.has(i.url));
  const wanted = ctx.state.status;
  const features = new Map();
  for (const item of researched.filter((i) => !wanted || i.finding.status === wanted)) {
    if (!features.has(item.finding.feature)) features.set(item.finding.feature, []);
    features.get(item.finding.feature).push(item);
  }
  // Features with something still unreleased come first, newest finding first.
  const open = (items) => (items.some((i) => i.finding.status !== "live") ? 1 : 0);
  const newest = (items) => items.reduce((top, i) => (i.date > top ? i.date : top), "");
  const ordered = [...features].sort((a, b) => open(b[1]) - open(a[1]) || (newest(a[1]) < newest(b[1]) ? 1 : -1));
  for (const [, items] of ordered) items.sort((a, b) => (a.date < b.date ? 1 : -1));
  return [
    heading("Datamines & leaks", "Not confirmed when reported. Datamine: found in the game's files. Leak: from outside the files. Rumor: a claim or speculation."),
    researched.length ? [
      el("div", { class: "chips", role: "group", "aria-label": "Status" },
        [["", "All"], ...Object.entries(STATUS_NAMES)]
          .filter(([status]) => !status || researched.some((i) => i.finding.status === status))
          .map(([status, name]) => el("button", {
            type: "button", class: `chip s-${status || "all"}`, "aria-pressed": String(wanted === status),
            onclick: () => ctx.showStatus(status),
          }, name, el("span", { class: "n" }, String(status ? researched.filter((i) => i.finding.status === status).length : researched.length))))),
      ordered.length ? el("div", { class: "columns" }, ordered.map(([name, items]) => featureGroup(ctx, name, items)))
        : empty("No finding has that status."),
      el("p", { class: "muted small" }, `Findings researched by hand; status checked ${shortDate.format(new Date(`${ctx.data.findingsChecked}T12:00:00`))} ${ctx.data.findingsChecked.slice(0, 4)} and not updated by itself.`),
    ] : null,
    heading("Newly collected", "Datamines, leaks and rumors picked up by the tracker's own checks."),
    collected.length ? dayList(ctx, collected) : empty("Nothing new since the findings above."),
  ];
}

function guideGroup(ctx, anchor, ids) {
  return el("article", { class: "panel" },
    el("div", { class: "meta" }, el("span", { class: "confirmed" }, "✓ Confirmed"),
      anchor.group ? groupChip(ctx, anchor.group) : null, anchor.group ? statusPill(anchor) : null),
    el("h3", {}, el("button", { type: "button", class: "title", onclick: () => ctx.openEvent(anchor.id) }, anchor.title)),
    anchor.group ? el("p", { class: "when" }, whenText(anchor)) : null,
    linkList(ctx, ids));
}

export function renderGuides(ctx) {
  const guides = ctx.data.items.filter((i) => i.label === "Guide");
  const anchors = [...ctx.anchors.values()].filter((a) => a.guides.length);
  // What is on now first, then what is coming, then what is over (latest first).
  const rank = (a) => {
    const end = eventTime(a.end);
    const start = eventTime(a.start);
    if (start && start <= new Date() && (!end || end > new Date())) return [0, end ? +end : 0];
    if (start && start > new Date()) return [1, +start];
    return [2, -(end ? +end : start ? +start : 0)];
  };
  anchors.sort((a, b) => rank(a)[0] - rank(b)[0] || rank(a)[1] - rank(b)[1] || a.title.localeCompare(b.title));
  const overviews = guides.filter((i) => !i.about && i.covers.length);
  const others = guides.filter((i) => !i.about && !i.covers.length).sort((a, b) => (a.date < b.date ? 1 : -1));
  return [
    heading("Guides", "Advice, analysis and write-ups. ✓ marks guides to something officially announced."),
    anchors.length ? el("div", { class: "columns" }, anchors.map((a) => guideGroup(ctx, a, a.guides))) : null,
    overviews.length ? [heading("Weekly and monthly overviews"), overviews.map((i) => card(ctx, i))] : null,
    others.length ? [heading("Other guides and analysis", "Not matched to an announced event in this list."),
      others.slice(0, ctx.limit).map((i) => card(ctx, i)), moreButton(ctx, Math.min(ctx.limit, others.length), others.length)] : null,
    guides.length ? null : empty("No guides saved yet."),
  ];
}

export function renderResults(ctx, items) {
  return [
    heading(`Results (${items.length})`),
    items.length ? dayList(ctx, items) : empty("Nothing matches these filters."),
  ];
}

export function eventsOnDay(ctx, number) {
  return ctx.data.events.filter((e) => {
    const span = eventSpan(e);
    return span && !ctx.hiddenGroups.has(e.group) && span.first <= number && span.last >= number;
  });
}

export function fillDayDialog(ctx, dialog, number) {
  dialog.querySelector(".dialog-title").textContent = weekdayDate.format(dateOf(number));
  dialog.querySelector(".dialog-body").replaceChildren(
    el("div", { class: "tiles" }, eventsOnDay(ctx, number).map((e) => eventTile(ctx, e))));
}
