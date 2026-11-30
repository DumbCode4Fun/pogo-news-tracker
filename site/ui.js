// Building blocks of the page. Everything from the data is inserted as text, and
// only checked https addresses become links.

import { isFlagged } from "./calendar.js";
import { chainSteps, chainSummary, dayKey, eventStatus, eventTime, isNew, safeUrl } from "./filters.js";

const dayFormat = new Intl.DateTimeFormat("en-GB", { weekday: "long", day: "numeric", month: "long" });
const dayYearFormat = new Intl.DateTimeFormat("en-GB", { weekday: "long", day: "numeric", month: "long", year: "numeric" });
export const shortDate = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short" });
export const weekdayDate = new Intl.DateTimeFormat("en-GB", { weekday: "short", day: "numeric", month: "short" });
const timeFormat = new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit" });
export const stampFormat = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

export const LABEL_CLASS = {
  "Official": "official", "Official tease": "tease", "Datamine": "datamine",
  "Leak": "leak", "Rumor": "rumor", "Guide": "guide",
};

export function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value === undefined || value === null || value === false) continue;
    if (key === "class") node.className = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value === true ? "" : value);
  }
  node.append(...children.flat().filter((c) => c !== null && c !== undefined && c !== false));
  return node;
}

export function link(url, text, props = {}) {
  return safeUrl(url)
    ? el("a", { ...props, href: url, target: "_blank", rel: "noopener noreferrer" }, text)
    : el("span", props, text);
}

export function sourceName(ctx, id) {
  return ctx.data.sources[id]?.name ?? id;
}

export function dayTitle(key) {
  const date = new Date(`${key}T12:00:00`);
  const today = dayKey(new Date());
  if (key === today) return "Today";
  if (key === dayKey(new Date(Date.now() - 86400000))) return "Yesterday";
  return date.getFullYear() === new Date().getFullYear() ? dayFormat.format(date) : dayYearFormat.format(date);
}

export function whenText(event) {
  const start = eventTime(event.start);
  const end = eventTime(event.end);
  if (!start) return "Date to be announced";
  if (end && dayKey(start) === dayKey(end)) {
    return `${weekdayDate.format(start)}, ${timeFormat.format(start)}–${timeFormat.format(end)}`;
  }
  const from = `${weekdayDate.format(start)}, ${timeFormat.format(start)}`;
  return end ? `${from} → ${weekdayDate.format(end)}, ${timeFormat.format(end)}` : from;
}

export function statusPill(event) {
  const status = eventStatus(event);
  return status ? el("span", { class: `pill ${status.split(" ")[0].toLowerCase()}` }, status) : null;
}

export function checkPill(event) {
  return isFlagged(event) ? el("span", { class: "pill check" }, "⚠ Check times") : null;
}

// Where an entry's times or bosses come from, and where sources disagree.
export function noteList(notes) {
  if (!notes?.length) return null;
  return el("ul", { class: "notes" }, notes.map((note) => el("li", { class: note.kind },
    note.kind === "reported" ? el("strong", {}, "Reported, not official: ") : null,
    note.kind === "conflict" ? el("strong", {}, "⚠ Sources differ: ") : null,
    note.text, " ",
    note.links.flatMap((s, i) => [i ? " · " : "", link(s.url, `${s.name} ↗`)]))));
}

export function newMark(ctx, ...items) {
  return items.some((i) => i && isNew(i, ctx.baseline)) ? el("span", { class: "new" }, "New") : null;
}

export function groupChip(ctx, group) {
  return el("span", { class: `group-chip g-${group}` }, ctx.data.eventGroups[group] ?? group);
}

export function badge(label) {
  return el("span", { class: `badge ${LABEL_CLASS[label] ?? ""}` }, label);
}

export function chainButton(ctx, chainId) {
  const chain = ctx.chains.get(chainId);
  return chain ? el("button", { type: "button", class: "link", onclick: () => ctx.openChain(chain) },
    `Linked chain (${chain.items.length})`) : null;
}

// What a guide is confirmed to be about, as buttons that open the event.
function aboutLine(ctx, item) {
  const anchor = item.about ? ctx.anchors.get(item.about) : null;
  const covered = (item.covers ?? []).map((id) => ctx.anchors.get(id)).filter(Boolean);
  if (!anchor && !covered.length) return null;
  const targets = anchor ? [anchor] : covered;
  const guide = item.label === "Guide";
  const lead = guide ? (anchor ? "Confirmed event:" : "Covers confirmed events:") : "Event:";
  return el("p", { class: "about" },
    el("span", { class: guide ? "confirmed" : "muted" }, `${guide ? "✓ " : ""}${lead} `),
    targets.slice(0, 6).map((a) => el("button", { type: "button", class: "tag", onclick: () => ctx.openEvent(a.id) }, a.title)),
    targets.length > 6 ? el("span", { class: "muted" }, `+${targets.length - 6} more`) : null);
}

export const STATUS_NAMES = {
  unannounced: "Still unannounced", teased: "Teased", announced: "Announced", live: "Live",
};

const longDate = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric" });
const dated = (text) => longDate.format(new Date(`${text}T12:00:00`));

// One researched finding: what was found, where it stands, and the sources.
export function findingEntry(ctx, item) {
  const found = item.finding;
  const cite = (s) => [link(s.url, s.title ? `${s.title} (${s.name})` : s.name), ` ${dated(s.date)}`];
  const list = (title, entries) => el("p", { class: "cites" }, el("strong", {}, `${title}: `),
    entries.flatMap((s, i) => [i ? " · " : "", ...cite(s)]));
  return el("section", { class: "finding" },
    el("div", { class: "meta" }, badge(item.label),
      el("span", { class: `status s-${found.status}` }, STATUS_NAMES[found.status]),
      el("span", { class: "muted" }, dated(item.published.slice(0, 10)))),
    el("h4", {}, link(item.url, item.title)),
    el("p", { class: "summary" }, item.summary),
    el("p", { class: "note" }, found.note),
    found.app ? el("p", { class: "note app" }, found.app) : null,
    list(found.sources.length > 1 ? "Sources" : "Source", found.sources),
    found.followups.length ? list(found.followups.length > 1 ? "Follow-ups" : "Follow-up", found.followups) : null);
}

export function card(ctx, item) {
  if (item.finding) {
    return el("article", { class: `card ${LABEL_CLASS[item.label] ?? ""}` },
      el("div", { class: "meta" }, el("span", { class: "topic" }, item.finding.feature)),
      findingEntry(ctx, item));
  }
  // Video descriptions are mostly the channel's own advertising, so they are left out.
  const summary = item.summary && item.source !== "youtube" ? item.summary : "";
  const anchorItself = Boolean(item.event);
  return el("article", { class: `card ${LABEL_CLASS[item.label] ?? ""}` },
    el("div", { class: "meta" }, badge(item.label), el("span", { class: "topic" }, item.topic),
      el("span", { class: "muted" }, sourceName(ctx, item.source)), newMark(ctx, item)),
    el("h3", {}, link(item.url, item.title)),
    anchorItself ? el("p", { class: "when" }, statusPill(item.event), " ", whenText(item.event)) : null,
    noteList(item.notes),
    summary ? el("p", { class: "summary" }, summary) : null,
    item.ai ? el("p", { class: "ai" }, el("strong", {}, "Claude: "), item.ai.summary,
      item.ai.label !== item.label ? el("span", { class: "muted" }, ` (suggests the label “${item.ai.label}”)`) : null) : null,
    item.also?.length ? el("p", { class: "also" }, item.also.flatMap((extra, i) => [
      i ? " · " : "", link(extra.url, item.also.length > 1 ? `Other upload ${i + 1} ↗` : "Other upload ↗")])) : null,
    anchorItself ? null : aboutLine(ctx, item),
    el("div", { class: "actions" },
      anchorItself ? el("button", { type: "button", class: "link", onclick: () => ctx.openEvent(item.id) }, "Event details") : null,
      chainButton(ctx, item.chain)));
}

// A compact event tile for "now & next" and lists.
export function eventTile(ctx, anchor) {
  const item = ctx.items.get(anchor.id);
  const counts = [
    anchor.official.length ? "official post" : null,
    anchor.guides.length ? `${anchor.guides.length} guide${anchor.guides.length === 1 ? "" : "s"}` : null,
    anchor.videos.length ? `${anchor.videos.length} video${anchor.videos.length === 1 ? "" : "s"}` : null,
  ].filter(Boolean);
  return el("button", { type: "button", class: `tile g-${anchor.group}`, onclick: () => ctx.openEvent(anchor.id) },
    el("span", { class: "tile-top" }, groupChip(ctx, anchor.group), statusPill(anchor), checkPill(anchor),
      newMark(ctx, item, ...[...anchor.official, ...anchor.guides].map((id) => ctx.items.get(id)))),
    el("span", { class: "tile-title" }, anchor.title),
    el("span", { class: "tile-when" }, whenText(anchor)),
    counts.length ? el("span", { class: "tile-more" }, counts.join(" · ")) : null);
}

function linkList(ctx, ids, withSource = true) {
  return el("ul", { class: "links" }, ids.map((id) => ctx.items.get(id)).filter(Boolean).map((item) => el("li", {},
    link(item.url, item.title), " ",
    withSource ? el("span", { class: "muted" }, `${sourceName(ctx, item.source)} · ${shortDate.format(new Date(item.date))}`) : null,
    item.also?.length ? [" ", link(item.also[0].url, "other upload ↗", { class: "muted" })] : null,
    newMark(ctx, item))));
}

export { linkList };

export function fillEventDialog(ctx, dialog, anchor) {
  const calendarEntry = ctx.items.get(anchor.id);
  const isEvent = Boolean(anchor.group);
  const members = [anchor.id, ...anchor.official, ...anchor.guides, ...anchor.videos];
  const chain = members.map((id) => ctx.items.get(id)?.chain).find(Boolean);
  const section = (title, content) => [el("h3", {}, title), content];
  dialog.querySelector(".dialog-title").textContent = anchor.title;
  dialog.querySelector(".dialog-body").replaceChildren(...[
    isEvent ? el("p", { class: "meta" }, groupChip(ctx, anchor.group), statusPill(anchor), newMark(ctx, calendarEntry)) : null,
    isEvent ? el("p", { class: "dates" }, whenText(anchor)) : null,
    isEvent && anchor.start && !anchor.start.endsWith("Z") ? el("p", { class: "muted small" }, "Times are local time wherever you play.") : null,
    noteList(anchor.notes),
    calendarEntry?.summary && isEvent ? el("p", { class: "summary" }, calendarEntry.summary) : null,
    ...section("Official", anchor.official.length
      ? linkList(ctx, anchor.official)
      : el("p", { class: "muted" }, "No official post found for this one.")),
    anchor.videos.length ? section("Official videos", linkList(ctx, anchor.videos, false)) : null,
    ...section("Guides", anchor.guides.length
      ? linkList(ctx, anchor.guides) : el("p", { class: "muted" }, "No guides yet.")),
    el("p", { class: "actions" },
      isEvent && anchor.source === "scrapedduck" ? link(anchor.url, "Calendar entry on Leek Duck ↗") : null,
      chain ? chainButton(ctx, chain) : null),
  ].flat().filter(Boolean));
}

export function fillChainDialog(ctx, dialog, chain) {
  const steps = chainSteps(chain, ctx.items, ctx.data.stages);
  dialog.querySelector(".dialog-title").textContent = chain.title;
  dialog.querySelector(".dialog-body").replaceChildren(
    el("p", { class: "chain-summary" }, chainSummary(steps).flatMap((s, i) => [
      i ? " → " : "", el("strong", {}, s.stage), ` ${shortDate.format(s.at)}`])),
    el("ol", { class: "chain-steps" }, steps.map((s) => el("li", {},
      el("div", { class: "meta" }, el("strong", {}, s.stage), el("span", {}, shortDate.format(s.at)),
        el("span", { class: "muted" }, sourceName(ctx, s.item.source))),
      link(s.item.url, s.item.title)))),
    el("p", { class: "muted small" }, "Links are guessed from names in titles and excerpts and can be wrong."));
}
