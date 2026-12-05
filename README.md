# PoGo News Tracker

A site collecting Pokémon GO news, each item carrying one label and one topic
(Pokémon, Events, Raids, Features, Items, Shop).

| Label | Means |
| --- | --- |
| Official | announced by the developer, including calendar entries |
| Official tease | a hint from the developer with no details yet |
| Datamine | found in the game's files, not announced |
| Leak | from outside the files, such as insiders or early listings |
| Rumor | an unconfirmed claim or speculation; needs wording that says so |
| Guide | advice, analysis or a write-up; the default for community articles |

A Guide shows "Confirmed event" when it is about a calendar event or official
post. Datamines, leaks and rumors never get that mark, even when they mention an
announced Pokémon.

## Past datamines

`data/datamines.json` holds findings researched by hand, shown under Datamines &
leaks by feature, each with its status (still unannounced, teased, announced,
live). Rules, enforced by `tracker/findings.py`: at least one source that was
actually opened; the date it was first reported; a summary in our own words; a
follow-up link for any status other than "still unannounced"; links only to the
listed sites. They are added when the page is built, so they never count as new
or set off alerts. Statuses do not update by themselves: edit the file and the
`checked` date.

## Calendar checks and past events

The calendar feed (Leek Duck through ScrapedDuck) is checked when the page is
built (`tracker/schedule.py`); the saved news list is not changed.

- Official event pages are read for their dates and raid bosses. Mega, 5-star and
  Shadow bosses listed for an event of two days or more get their own calendar
  entry unless the feed already has them.
- A feed raid entry of the same kind that names none of those bosses, and overlaps
  the event by a day or more, is marked ⚠ "Sources differ" with both versions.
- An official page with the same event name wins over the feed's dates, and the
  entry says what the feed had.
- An entry the feed gives without a date takes it from its Leek Duck page.
- Bosses under a footnote, their own subheading or dates of their own are left
  out, as are all bosses on a page that opens with another event's dates.
- Multi-day events held on separate days become one entry per run of days.
- `data/corrections.json` holds corrections made by hand. Each names the sources
  that were read, is shown as "Reported, not official" when it rests on reports,
  and stops applying once the feed changes that start time.

Past events are in `data/past_events.json`, collected once with:

```powershell
python -m tracker backfill --since 2026-06-01
```

It reads every candidate event page in Leek Duck's sitemap and the official posts
of that period, 2.5 seconds apart (about 20 minutes), and keeps names, times,
bosses and links only. Past events and entries made from official pages never
count as new, never set off alerts and are not listed under News. Events that end
from now on stay in the calendar because the saved list keeps them.

## The page

- **Now & next**: what is running, the next 14 days, latest official news and
  what is new since your last visit.
- **Calendar**: a month grid (a list on phones), filtered by event type. An event
  opens with its dates, official posts, videos, guides and linked chain.
- **News**: official posts and videos, with everything about one event grouped.
- **Datamines & leaks**: everything unconfirmed.
- **Guides**: grouped by the event they are about.

Search and the label and topic filters look across everything.

Needs Python 3.12 and nothing else (Node is only used to run the page's tests;
Claude summaries, if switched on, need the packages in `requirements-claude.txt`).

## Use it on this PC

Run these from this folder.

```powershell
python -m tracker run
```

```powershell
python -m tracker serve
```

Then open http://127.0.0.1:8765. `python -m tracker build` rebuilds the page
from the saved list without fetching anything.

Tests:

```powershell
python -m unittest discover -s tests -t .
```

```powershell
node --test tests/filters.test.mjs tests/calendar.test.mjs
```

## How it works

`run` fetches each enabled source, tags the items, merges them into
`data/items.json` (nothing is ever removed) and rebuilds the page into `dist/`.
A source that fails is shown as failed on the page and never stops the others.

| Path | What it holds |
| --- | --- |
| `config.json` | which sources are on |
| `tracker/sources/` | one file per source (`eventsites.py`: announcements on event pages) |
| `tracker/tagging.py` | the keyword rules for labels and topics |
| `tracker/chains.py` | which items get linked together |
| `tracker/events.py` | which news is about which announced event |
| `tracker/schedule.py` | checks the calendar against event pages, adds past events |
| `tracker/officialpage.py`, `tracker/leekpage.py` | read one event page |
| `tracker/backfill.py` | collects events that are already over |
| `tracker/findings.py` | checks and loads the researched past datamines |
| `tracker/gmdiff.py` | Game Master changes turned into sentences |
| `tracker/appcompare.py` | our own comparison of app versions |
| `tracker/summarize.py` | optional Claude summaries |
| `tracker/record.py` | the track record |
| `site/` | the page |
| `data/` | the saved list and source status |

## Sources (checked 2026-11-29)

| Source | State | Notes |
| --- | --- | --- |
| pokemongo.com/news | on, works | No RSS feed. The list page is read; a redesign would break it (reported as failed). |
| Leek Duck calendar (ScrapedDuck) | on, works | Updated the same day. Unofficial; credit shown on the page. Can lag behind a change: see the calendar checks above. |
| Official event pages | on | The "What's New" block of the featured event's page (for example pokemongo.com/gotour/global), found through the link in the news header. Each headline is listed once as an official item, the first time it appears; the first run listed everything already there. A page without that block lists nothing. |
| Event pages | on | New or running official event posts (at most 30 pages a run) and the Leek Duck page of undated entries. |
| Pokémon GO Hub main feed | on, works | Other games' posts are filtered out. |
| Pokémon GO Hub datamine tag feed | on, works | Nearly dormant: newest post 6 May 2026. Posts over a year old are skipped. |
| r/TheSilphRoad | **off** | `reddit.com/robots.txt` disallows all automated access. The feed was not fetched; the reader is tested on sample data only. |
| Game Master changes | on | Source: `alexelgt/game_masters`. See below. |
| PokeMiners game images | on | Names of newly added images, read from GitHub's commit list. No image is downloaded or shown. |
| Our app comparison | on | Shows what `python -m tracker app` found. See below. |
| Official YouTube channel | on | Videos from `@pokemongo`, read through the YouTube Data API with a free key. Same title on the same day becomes one entry with both links. See below. |
| PokeMiners | not used | Behind: its file lacks the changes of the season that began 8 September 2026. |
| The Pokemod Group (X) | not used | Automated access to X is paid. No reader written. |

### The Game Master tracker

When the community file changes (about every few days), a run downloads about
19 MB, compares it with `data/gm_snapshot.json` and lists the differences. The
first snapshot was taken from commit `e3965298c9` of that repository. Turn it off
with `"gamemaster": { "enabled": false }` in `config.json`.

That commit was checked on 29 November 2026:

- 730 commits since September 2024, 726 by one bot account and 4 by the owner;
  only data files, no scripts, workflows or releases; 18 stars; no issues.
- Downloaded files matched GitHub's recorded size and hash. Kaspersky found
  nothing (Windows Defender was switched off on that PC, so it was not used).
- Plain ASCII JSON; every web address in it was https on Niantic, Google Cloud
  Storage or official Pokémon GO hosts; no script, markup or embedded program.
- All 21 trainer-battle power changes and 41 new attacks announced by the
  developer for the 8 September season were present.

**What this does not guarantee.** Later files arrive automatically and nobody
checks them. Each one must pass `tracker/gmschema.py` (size, shape, plain
identifiers and sensible numbers) or it is ignored, and it is only ever read as
data. Those rules do not detect false or invented values, and the maintainer's
commits are unsigned. Treat datamine entries as unconfirmed.

### What cannot be read

| Wanted | Why not |
| --- | --- |
| Official posts on X | Automated access is paid. |
| Facebook, Instagram, TikTok | No free feed of another account's posts. |
| Bluesky | No official account found (29 November 2026): only a dormant one with a single test post. |
| YouTube's RSS feed | `youtube.com/robots.txt` disallows it; the API above is the permitted route. |
| In-game news | Sent to signed-in players only; the tracker never signs in. |

Teases are therefore found only in official news headlines and YouTube titles.

## Our app comparison

Finds new in-game text and new asset names in the installed game, without an
emulator, a game account or any connection to the game. It runs on your
computer, because GitHub cannot reach a phone.

1. Let the Play Store update the game on a phone that has USB debugging on, and
   plug the phone in. `adb devices -l` shows its model.
2. Run, with that model:

```powershell
python -m tracker app --from-phone YOURMODEL
```

3. The first time it records a baseline. After a newer version it writes the
   findings to `data/app_items.json`. Publish them with:

```powershell
git pull --rebase; git add data/app_items.json; git commit -m "App comparison"; git push
```

   They appear at the next scheduled run, or press *Run workflow*.

It only reads the phone (model, game version, app file paths, copies of those
files) and removes the copies afterwards; nothing is started, installed or
changed. It uses the Android SDK's `adb` (set `ADB` to use another).

With app files from elsewhere you trust:

```powershell
python -m tracker app --apk base.apk --version-name 0.439.0 --version-code 2026111602
```

**What gets published** is kept small, because the text belongs to the game's
rights holders: counts, up to 10 new move, item or Pokémon names, up to four
quotes of at most 80 characters per entry (280 characters per entry in all), and
asset file names. The full text is never stored; the baseline
(`local/app_baseline.json`, fingerprints and asset names) stays on your computer
and is not committed. Deleting it starts over.

**Limits.** English only. Images are compared by file name, so a redrawn picture
with the same name is missed. Code is not compared. A version you never compare
is merged into the next one. If the app's layout changes, the command stops and
says so.

## Claude summaries (off)

Claude can add a short summary, and suggest a label, to new datamine entries and
community articles. Official posts and calendar entries are left alone. The
keyword label stays; Claude's text is shown beside it, marked "Claude".

**It costs money.** Estimates, not measurements, assuming about 600 tokens in and
300 out per item:

| Model (`claude.model`) | 150 items a month | 450 items a month | Worst case: every run at the 20-item limit, long answers |
| --- | --- | --- | --- |
| `claude-opus-5-5` (default) | about $1.30 | about $3.80 | about $22 |
| `claude-sonnet-5-5` | about $0.65 | about $1.90 | about $11 |
| `claude-haiku-5-5` | under $0.05 | about $0.10 | about $0.55 |

To switch it on:

1. Create an API key in the Anthropic Console and set a monthly spend limit
   there.
2. On GitHub: **Settings** → **Secrets and variables** → **Actions** → **New
   repository secret**, name `ANTHROPIC_API_KEY`. Never put the key in a file.
3. In `config.json` set `"claude": { "enabled": true, ... }`, choose the model,
   commit and push.
4. After a run, the log shows how many items were summarised and the tokens used.

Only items first seen in the last two days are sent, each once, at most
`max_items_per_run` (never above 50). Any problem (bad key, limit reached,
declined or malformed answer) is logged and changes nothing else. On the default
model a declined request may be retried by the API on another Claude model.
To switch off, set `enabled` to `false`.

## Official YouTube channel

1. In the Google Cloud console create a project, enable **YouTube Data API v3**
   and create an API key restricted to that API. The default quota is free and
   far above two runs a day.
2. Add it as the repository secret `YOUTUBE_API_KEY`.
3. In `config.json` set `"youtube": { "enabled": true }`, commit and push.

If the page shows this source as failed, check that the key is current, that the
API is enabled and that the key is restricted to YouTube Data API v3 only (not
to websites or addresses). Replace the secret to change the key.

## Track record

The foot of the page counts, per source, datamines, leaks and teases that nothing
official had covered yet, and how many were later announced. It relies on linked
chains, so it undercounts, and it stays hidden until there is something to count.

## On GitHub

The workflow (`.github/workflows/update.yml`) runs at 07:47 and 19:47
Europe/Paris time, summer and winter, then publishes the page with GitHub Pages
(Settings → Pages → Source: **GitHub Actions**). Change the `cron` and
`timezone` lines to move it. GitHub may start scheduled runs late, and switches
schedules off after 60 days without repository activity.

Each run commits the updated `data/` folder, so run `git pull` before editing.

**Run now:** the page's button only opens the workflow on GitHub, where you
press *Run workflow* while signed in. The page holds no token.

## Alerts (off)

Alerts are built in and stay off until you add a secret. After each run they
list the new items. The first run never alerts, and neither do entries more than
14 days old. Never put either value in a file in this repository.

### Discord

1. In Discord, open the channel's settings → **Integrations** → **Webhooks** →
   **New Webhook** → **Copy Webhook URL**.
2. On GitHub, open the repository → **Settings** → **Secrets and variables** →
   **Actions** → **New repository secret**.
3. Name: `DISCORD_WEBHOOK_URL`. Value: the address you copied. Save.

### Phone (ntfy)

1. Install the free **ntfy** app on the phone.
2. Make up a long random topic name using letters, digits, `-` and `_` (up to 64
   characters). Anyone who knows it can read and send messages on it.
3. In the app, add a subscription to that topic.
4. Add a repository secret as above, named `NTFY_TOPIC`, with that name.

### Check that it works

**Actions** → **Update news** → **Run workflow** → tick **Also send a test
alert** → **Run workflow**. A message starting "1 new Pokémon GO news item" and
titled "Test message from your news tracker" should arrive. If not, open the run
and read the **Send a test alert** step; it says which channel failed without
printing your secret.

To turn alerts off again, delete the secret.

## Safety

Everything downloaded is treated as untrusted:

- Only fixed https addresses are fetched, redirects may not leave the host, and
  every download has a size limit.
- Each source may only link to its own site. Text is stripped of markup and
  invisible characters, and the page only ever inserts it as text.
- The workflow job that reads downloaded content cannot write to the repository.
  A separate job saves the data files and runs no project code. All actions are
  pinned to exact commits.

## Limits

- Labels, topics and linked chains come from keyword rules and can be wrong.
- Videos never link to each other, only to news from other sources. A post that
  is only 👀 and hashtags is labelled a tease.
- A datamine entry joins a chain only when a later headline, or failing that a
  later excerpt, names it (rules in `tracker/mentions.py`). Entries that group
  many changes name nothing and are never linked; nor are new forms, stat or
  move pool changes, one-word item names, or news that only shows a name beyond
  its excerpt.
- An article is matched to an event only when its title names it. Guides about
  events that ended before 1 June 2026 have nothing to match and show no
  "Confirmed event" mark.
- Past events come from the pages Leek Duck still lists, so some may be missing.
- No official page gives the weekly raid rotation. Rotation entries rest on Leek
  Duck unless an official event page contradicts them, and a change announced
  only by support or on social media is not noticed without a hand correction.
- A date once known is kept when the feed later gives none, even if the event was
  in fact postponed without a new date.
- Official social accounts and in-game news are not read. Announcements on event
  pages are read only from their "What's New" block, so a reveal made elsewhere
  on a page (a raid list, the research section) is not noticed.
- Datamine statuses in `data/datamines.json` are updated by hand. A push that
  changes only `data/` does not start a run; use "Run now" afterwards.
- Calendar entries have no publication date: they are filed under the day they
  were first seen, or under their start date if they had already begun.
- Only titles, excerpts of at most 280 characters and links are republished from
  news sources.
