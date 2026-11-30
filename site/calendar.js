// Pure date logic for the calendar and "now & next". No DOM access, so it can be
// tested with `node --test`. Days are counted in the viewer's own time zone.

import { eventTime } from "./filters.js";

const DAY = 86400000;

export function dayNumber(date) {
  return Math.floor(Date.UTC(date.getFullYear(), date.getMonth(), date.getDate()) / DAY);
}

export function dateOf(number) {
  const utc = new Date(number * DAY);
  return new Date(utc.getUTCFullYear(), utc.getUTCMonth(), utc.getUTCDate(), 12);
}

// The first and last day an event touches, or null when it has no date yet.
export function eventSpan(event) {
  const start = eventTime(event.start);
  if (!start) return null;
  const end = eventTime(event.end);
  const first = dayNumber(start);
  return { first, last: end ? Math.max(first, dayNumber(end)) : first };
}

// Events too long for day bars (seasons, passes) are listed above the grid.
export function isLong(event, days = 13) {
  const span = eventSpan(event);
  return Boolean(span) && span.last - span.first + 1 > days;
}

// Weeks of a month, Monday first, including the neighbouring days that fill them.
export function monthWeeks(year, month) {
  const first = dayNumber(new Date(year, month, 1));
  const last = dayNumber(new Date(year, month + 1, 0));
  const offset = (dateOf(first).getDay() + 6) % 7;
  const weeks = [];
  for (let start = first - offset; start <= last; start += 7) {
    weeks.push(Array.from({ length: 7 }, (_, i) => ({
      number: start + i, date: dateOf(start + i), inMonth: start + i >= first && start + i <= last,
    })));
  }
  return weeks;
}

export function overlapsMonth(event, year, month) {
  const span = eventSpan(event);
  return Boolean(span)
    && span.first <= dayNumber(new Date(year, month + 1, 0))
    && span.last >= dayNumber(new Date(year, month, 1));
}

// Place the bars of one week into rows so that none overlap.
export function layoutWeek(events, week) {
  const from = week[0].number;
  const to = week[6].number;
  const found = events
    .map((event) => ({ event, span: eventSpan(event) }))
    .filter((e) => e.span && e.span.first <= to && e.span.last >= from)
    .sort((a, b) => a.span.first - b.span.first
      || (b.span.last - b.span.first) - (a.span.last - a.span.first)
      || a.event.title.localeCompare(b.event.title));
  const lanes = [];
  const bars = found.map(({ event, span }) => {
    const first = Math.max(span.first, from);
    const last = Math.min(span.last, to);
    let lane = lanes.findIndex((end) => end < first);
    if (lane === -1) lane = lanes.push(last) - 1;
    else lanes[lane] = last;
    return {
      event, lane, column: first - from, length: last - first + 1,
      before: span.first < from, after: span.last > to,
    };
  });
  return { bars, lanes: lanes.length };
}

// The list form for narrow screens: each day of the month that something starts.
// Events already running when the list begins are gathered under its first day.
export function agenda(events, year, month, today) {
  const first = dayNumber(new Date(year, month, 1));
  const last = dayNumber(new Date(year, month + 1, 0));
  const begin = today >= first && today <= last ? today : first;
  const days = new Map();
  for (const event of events) {
    const span = eventSpan(event);
    if (!span || span.last < begin || span.first > last) continue;
    const key = Math.max(span.first, begin);
    if (!days.has(key)) days.set(key, []);
    days.get(key).push({ event, running: span.first < begin });
  }
  return [...days].sort((a, b) => a[0] - b[0]).map(([number, entries]) => ({
    number, date: dateOf(number),
    entries: entries.sort((a, b) => a.running - b.running
      || String(a.event.start).localeCompare(String(b.event.start))),
  }));
}

export function nowAndNext(events, now = new Date(), days = 14) {
  const live = [];
  const soon = [];
  const horizon = new Date(now.getTime() + days * DAY);
  for (const event of events) {
    const start = eventTime(event.start);
    if (!start) continue;
    const end = eventTime(event.end) ?? start;
    if (start <= now && end > now) live.push(event);
    else if (start > now && start <= horizon) soon.push(event);
  }
  live.sort((a, b) => eventTime(a.end) - eventTime(b.end));
  soon.sort((a, b) => eventTime(a.start) - eventTime(b.start) || a.title.localeCompare(b.title));
  return { live, soon };
}

// Sources disagree about this entry, or its time was corrected by hand.
export function isFlagged(event) {
  return (event.notes ?? []).some((n) => n.kind === "conflict" || n.kind === "reported");
}

// Events of the current month that are already over: the phone list starts today,
// so they are listed apart. Empty for any other month.
export function earlier(events, year, month, today) {
  const first = dayNumber(new Date(year, month, 1));
  if (today < first || today > dayNumber(new Date(year, month + 1, 0))) return [];
  return events.filter((event) => {
    const span = eventSpan(event);
    return span && span.last >= first && span.last < today;
  });
}

export function monthKey(year, month) {
  const date = new Date(year, month, 1);
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}`;
}

export function parseMonth(text, now = new Date()) {
  const found = /^(\d{4})-(\d{2})$/.exec(text ?? "");
  const year = found ? Number(found[1]) : 0;
  const month = found ? Number(found[2]) - 1 : -1;
  return year >= 2016 && year <= 2100 && month >= 0 && month <= 11
    ? { year, month } : { year: now.getFullYear(), month: now.getMonth() };
}
