# PoGo News Tracker

One page collecting Pokémon GO news, each item carrying one label (Official,
Official tease, Datamine, Leak, Rumor / analysis) and one topic (Pokémon,
Events, Raids, Features, Items, Shop).

Needs Python 3.12 and nothing else (Node is only used to run the page's tests).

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
node --test tests/filters.test.mjs
```

## How it works

`run` fetches each enabled source, tags the items, merges them into
`data/items.json` (nothing is ever removed) and rebuilds the page into `dist/`.
A source that fails is shown as failed on the page and never stops the others.

| Path | What it holds |
| --- | --- |
| `config.json` | which sources are on |
| `tracker/sources/` | one file per source |
| `tracker/tagging.py` | the keyword rules for labels and topics |
| `tracker/chains.py` | which items get linked together |
| `tracker/gmdiff.py` | Game Master changes turned into sentences |
| `site/` | the page |
| `data/` | the saved list and source status |

## Sources (checked 2026-11-29)

| Source | State | Notes |
| --- | --- | --- |
| pokemongo.com/news | on, works | No RSS feed. The list page is read; a redesign would break it (reported as failed). |
| Leek Duck calendar (ScrapedDuck) | on, works | Updated the same day. Unofficial; credit shown on the page. |
| Pokémon GO Hub main feed | on, works | Other games' posts are filtered out. |
| Pokémon GO Hub datamine tag feed | on, works | Nearly dormant: newest post 6 May 2026. Posts over a year old are skipped. |
| r/TheSilphRoad | **off** | `reddit.com/robots.txt` disallows all automated access. The feed was not fetched; the reader is tested on sample data only. |
| Game Master changes | on | Source: `alexelgt/game_masters`. See below. |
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
- A datamine entry joins a chain only when a later headline, or failing that a
  later excerpt, names it (rules in `tracker/mentions.py`). Entries that group
  many changes name nothing and are never linked; nor are new forms, stat or
  move pool changes, one-word item names, or news that only shows a name beyond
  its excerpt.
- GO Hub articles are labelled "Rumor / analysis" even when they repeat an
  official announcement; the linked chain shows the official post.
- Official social accounts and in-game news are not read.
- Calendar entries have no publication date: they are filed under the day they
  were first seen, or under their start date if they had already begun.
- Not built: comparing app versions ourselves (phase 3), and Claude-written
  summaries (needs an API key).
- Only titles, excerpts of at most 280 characters and links are republished from
  news sources.
