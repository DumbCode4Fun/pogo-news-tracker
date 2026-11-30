import assert from "node:assert/strict";
import { test } from "node:test";

import {
  agenda, dayNumber, earlier, eventSpan, isFlagged, isLong, layoutWeek, monthKey, monthWeeks,
  nowAndNext, overlapsMonth, parseMonth,
} from "../site/calendar.js";
import { emptyState, fromHash, toHash } from "../site/filters.js";

const event = (title, start, end = start, group = "event") => ({ id: title, title, start, end, group });
const day = (y, m, d) => dayNumber(new Date(y, m - 1, d));

test("a month is whole weeks starting on Monday", () => {
  const weeks = monthWeeks(2026, 11); // December 2026 starts on a Tuesday
  assert.equal(weeks.length, 5);
  assert.ok(weeks.every((w) => w.length === 7 && w[0].date.getDay() === 1));
  assert.equal(weeks[0][0].date.getDate(), 30);
  assert.equal(weeks[0][0].inMonth, false);
  assert.equal(weeks[0][1].inMonth, true);
  const days = weeks.flat().filter((c) => c.inMonth).map((c) => c.date.getDate());
  assert.deepEqual(days, Array.from({ length: 31 }, (_, i) => i + 1));
});

test("days stay consecutive across the summer time change", () => {
  const numbers = [...monthWeeks(2027, 2), ...monthWeeks(2027, 9)].flat().map((c) => c.number);
  for (const week of [monthWeeks(2027, 2), monthWeeks(2027, 9)]) {
    const flat = week.flat();
    flat.slice(1).forEach((c, i) => assert.equal(c.number - flat[i].number, 1));
    assert.equal(new Set(flat.map((c) => c.date.toDateString())).size, flat.length);
  }
  assert.ok(numbers.length > 50);
});

test("event spans, long events and months", () => {
  const e = event("a", "2026-11-30T10:00:00.000", "2026-12-07T20:00:00.000");
  assert.deepEqual(eventSpan(e), { first: day(2026, 11, 30), last: day(2026, 12, 7) });
  assert.equal(eventSpan(event("b", null)), null);
  assert.deepEqual(eventSpan(event("c", "2026-12-01T10:00:00.000", null)),
    { first: day(2026, 12, 1), last: day(2026, 12, 1) });
  assert.equal(isLong(e), false);
  assert.equal(isLong(event("s", "2026-12-01T10:00:00.000", "2027-03-01T10:00:00.000")), true);
  assert.equal(overlapsMonth(e, 2026, 10), true);
  assert.equal(overlapsMonth(e, 2026, 11), true);
  assert.equal(overlapsMonth(e, 2027, 0), false);
});

test("bars of one week never overlap and show where they continue", () => {
  const week = monthWeeks(2026, 11)[1]; // 7 to 13 December
  const { bars, lanes } = layoutWeek([
    event("long", "2026-12-01T10:00:00.000", "2026-12-09T20:00:00.000"),
    event("mid", "2026-12-08T10:00:00.000", "2026-12-14T20:00:00.000"),
    event("one", "2026-12-12T10:00:00.000"),
    event("other week", "2026-12-20T10:00:00.000"),
  ], week);
  assert.deepEqual(bars.map((b) => [b.event.title, b.column, b.length, b.lane, b.before, b.after]), [
    ["long", 0, 3, 0, true, false],
    ["mid", 1, 6, 1, false, true],
    ["one", 5, 1, 0, false, false],
  ]);
  assert.equal(lanes, 2);
});

test("the phone list starts today and keeps running events", () => {
  const events = [
    event("running", "2026-12-01T10:00:00.000", "2026-12-20T20:00:00.000"),
    event("over", "2026-12-02T10:00:00.000"),
    event("soon", "2026-12-12T14:00:00.000"),
  ];
  const days = agenda(events, 2026, 11, day(2026, 12, 10));
  assert.deepEqual(days.map((d) => [d.date.getDate(), d.entries.map((e) => [e.event.title, e.running])]),
    [[10, [["running", true]]], [12, [["soon", false]]]]);
  assert.equal(agenda(events, 2026, 11, day(2027, 5, 1))[0].date.getDate(), 1);
});

test("happening now and coming up", () => {
  const now = new Date(2026, 11, 5, 15, 0);
  const { live, soon } = nowAndNext([
    event("live", "2026-12-05T14:00:00.000", "2026-12-05T17:00:00.000"),
    event("week", "2026-12-01T10:00:00.000", "2026-12-07T20:00:00.000"),
    event("tomorrow", "2026-12-06T10:00:00.000"),
    event("far", "2027-02-01T10:00:00.000"),
    event("over", "2026-12-01T10:00:00.000", "2026-12-02T10:00:00.000"),
    event("undated", null),
  ], now);
  assert.deepEqual(live.map((e) => e.title), ["live", "week"]);
  assert.deepEqual(soon.map((e) => e.title), ["tomorrow"]);
});

test("month and section travel in the address", () => {
  const state = emptyState("calendar", "2027-02");
  assert.deepEqual(fromHash(toHash(state), [], []), state);
  assert.equal(toHash(emptyState()), "");
  assert.equal(fromHash("#view=evil&month=x", [], []).view, "now");
  assert.equal(toHash(emptyState("guides", "2027-02")), "#view=guides");
  assert.equal(monthKey(2026, 12), "2027-01");
  assert.equal(monthKey(2027, -1), "2026-12");
  assert.deepEqual(parseMonth("2027-02"), { year: 2027, month: 1 });
  assert.deepEqual(parseMonth("2027-13", new Date(2026, 10, 3)), { year: 2026, month: 10 });
});

test("the datamine status filter travels in the address", () => {
  const state = emptyState("leaks", "", "unannounced");
  assert.deepEqual(fromHash(toHash(state), [], []), state);
  assert.equal(fromHash("#view=leaks&status=evil", [], []).status, "");
  assert.equal(toHash(emptyState("news", "", "live")), "#view=news");
});

test("earlier events of the current month are listed apart", () => {
  const events = [
    event("over", "2026-12-02T10:00:00.000", "2026-12-04T20:00:00.000"),
    event("running", "2026-12-01T10:00:00.000", "2026-12-20T20:00:00.000"),
    event("soon", "2026-12-12T14:00:00.000"),
  ];
  assert.deepEqual(earlier(events, 2026, 11, day(2026, 12, 10)).map((e) => e.title), ["over"]);
  assert.deepEqual(earlier(events, 2026, 11, day(2027, 1, 10)), []);
});

test("entries are flagged when sources differ or a time was corrected", () => {
  assert.equal(isFlagged({}), false);
  assert.equal(isFlagged({ notes: [{ kind: "official" }, { kind: "dates" }] }), false);
  assert.equal(isFlagged({ notes: [{ kind: "conflict" }] }), true);
  assert.equal(isFlagged({ notes: [{ kind: "reported" }] }), true);
});
