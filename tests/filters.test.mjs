import assert from "node:assert/strict";
import { test } from "node:test";

import {
  chainSteps, chainSummary, chooseBaseline, emptyState, eventStatus, fromHash, groupByDay,
  isActive, isNew, matches, safeUrl, toHash,
} from "../site/filters.js";

const LABELS = ["Official", "Datamine", "Rumor / analysis"];
const TOPICS = ["Raids", "Events", "Pokémon"];

const item = (over) => ({
  id: "a", title: "Lugia raids", summary: "Bosses for Pokémon GO", label: "Official",
  topic: "Raids", date: "2026-11-20T10:00:00Z", first_seen: "2026-11-20T10:00:00Z", ...over,
});

test("label and topic filters combine", () => {
  const state = emptyState();
  state.labels.add("Datamine");
  state.topics.add("Raids");
  assert.equal(matches(item({ label: "Datamine" }), state), true);
  assert.equal(matches(item({}), state), false);
  assert.equal(matches(item({ label: "Datamine", topic: "Events" }), state), false);
  state.labels.add("Official");
  assert.equal(matches(item({}), state), true);
});

test("search covers title and summary, ignoring case and accents", () => {
  const state = emptyState();
  state.query = "POKEMON lugia";
  assert.equal(matches(item({}), state), true);
  state.query = "lugia kyogre";
  assert.equal(matches(item({}), state), false);
});

test("filter state survives the address bar and rejects unknown values", () => {
  const state = emptyState();
  state.labels.add("Rumor / analysis");
  state.topics.add("Pokémon");
  state.query = "a&b #c";
  state.onlyNew = true;
  assert.deepEqual(fromHash(toHash(state), LABELS, TOPICS), state);
  assert.equal(toHash(emptyState()), "");
  const odd = fromHash("#label=<img>&topic=Raids", LABELS, TOPICS);
  assert.equal(odd.labels.size, 0);
  assert.deepEqual([...odd.topics], ["Raids"]);
  assert.equal(isActive(emptyState()), false);
});

test("new since last visit", () => {
  assert.equal(isNew(item({}), ""), false, "a first visit marks nothing");
  assert.equal(isNew(item({}), "2026-11-19T00:00:00Z"), true);
  assert.equal(isNew(item({}), "2026-11-20T10:00:00Z"), false);
  assert.equal(chooseBaseline("2026-11-01T00:00:00Z", null), "2026-11-01T00:00:00Z");
  assert.equal(chooseBaseline("2026-11-29T00:00:00Z", "2026-11-01T00:00:00Z"),
    "2026-11-01T00:00:00Z", "a reload keeps the markers");
  assert.equal(chooseBaseline(null, null), "");
  const state = { ...emptyState(), onlyNew: true };
  assert.equal(matches(item({}), state, "2026-11-25T00:00:00Z"), false);
});

test("timeline is newest first and grouped by day", () => {
  const days = groupByDay([
    item({ id: "old", date: "2026-11-01T12:00:00Z" }),
    item({ id: "late", date: "2026-11-20T13:00:00Z" }),
    item({ id: "early", date: "2026-11-20T11:00:00Z" }),
  ]);
  assert.deepEqual(days.map((d) => d.items.map((i) => i.id)), [["late", "early"], ["old"]]);
});

test("event status", () => {
  const now = new Date("2026-11-29T12:00:00Z");
  const status = (start, end) => eventStatus({ start, end }, now);
  assert.equal(status("2026-12-01T10:00:00.000Z", null), "Upcoming");
  assert.equal(status("2026-11-24T10:00:00.000Z", "2026-11-30T20:00:00.000Z"), "Live now");
  assert.equal(status("2026-11-01T10:00:00.000Z", "2026-11-02T10:00:00.000Z"), "Ended");
  assert.equal(status(null, null), "");
});

test("a chain reads datamined, announced, live", () => {
  const items = [
    item({ id: "d", label: "Datamine", date: "2026-10-03T10:00:00Z" }),
    item({ id: "o", date: "2026-11-20T10:00:00Z" }),
    item({ id: "c", date: "2026-11-21T10:00:00Z", event: { start: "2026-11-24T10:00:00.000Z" } }),
  ];
  const steps = chainSteps({ items: ["d", "o", "c", "missing"] },
    new Map(items.map((i) => [i.id, i])),
    { Datamine: "Datamined", Official: "Announced" }, new Date("2026-11-29T00:00:00Z"));
  assert.deepEqual(chainSummary(steps).map((s) => s.stage),
    ["Datamined", "Announced", "Listed", "Live"]);
});

test("only plain https links are clickable", () => {
  assert.equal(safeUrl("https://example.test/a?b=1#c"), true);
  for (const bad of [
    "javascript:alert(1)", "JavaScript:alert(1)", " https://a.test/", "\tjavascript:alert(1)",
    "data:text/html,<script>", "vbscript:x", "http://example.test/", "//example.test/",
    "https://a.test@evil.test/", 'https://a.test/"x', "https://a.test/<x>",
    "https://a.test/a b", "https://a.test\\@evil.test/", undefined, null, 7, {},
  ]) assert.equal(safeUrl(bad), false, String(bad));
});
