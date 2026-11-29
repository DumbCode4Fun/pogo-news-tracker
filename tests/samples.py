"""Hand-written sample data in the same shape as the real sources."""

import json
from datetime import datetime, timezone

NOW = datetime(2026, 11, 29, 19, 0, tzinfo=timezone.utc)


def ms(year, month, day):
    return int(datetime(year, month, day, 12, tzinfo=timezone.utc).timestamp() * 1000)


def card(slug, title, stamp):
    return (
        f'<a href="/news/{slug}" class="_newsCard_x1_2"><div class="_newsCardImage_x1_4">'
        '<picture><source srcset="a.jpg"/><img src="a.jpg" alt></picture></div>'
        '<div class="_newsCardContent_x1_9"><div class="_size:body_1">'
        f'<pg-date-format timestamp="{stamp}" class="_newsCardDate_x1_1"></pg-date-format></div>'
        f'<div class="_newsCardTitle_x1_3 _size:heading_1">{title}</div></div></a>'
    )


OFFICIAL_PAGE = (
    '<!doctype html><html><head><link rel="alternate" href="https://pokemongolive.com/news">'
    '</head><body><a href="/events">Events</a>'
    + card("tropical-paradise-2026",
           "Make a splash during the Tropical Paradise event in Pok&eacute;mon GO!", ms(2026, 11, 25))
    + card("save-the-date-s30", "Save the date for something new", ms(2026, 11, 9))
    + card("clefable-super-mega-raid-day-2026",
           "Dance under the moonlight during <em>Clefable</em> Super Mega Raid Day!", ms(2026, 11, 5))
    + "</body></html>"
)

EVENTS = [
    {"eventID": "tropical-paradise-2026", "name": "Tropical Paradise", "eventType": "event",
     "heading": "Event", "link": "https://leekduck.com/events/tropical-paradise-2026/",
     "start": "2026-12-01T10:00:00.000", "end": "2026-12-07T20:00:00.000", "extraData": None},
    {"eventID": "lugia-raids", "name": "Lugia in 5-star Raid Battles", "eventType": "raid-battles",
     "heading": "Raid Battles", "link": "https://leekduck.com/events/lugia-raids/",
     "start": "2026-11-24T10:00:00.000", "end": "2026-12-01T10:00:00.000",
     "extraData": {"raidbattles": {"bosses": [{"name": "Lugia"}], "shinies": []}}},
    {"eventID": "clefable-day", "name": "Clefable Super Mega Raid Day", "eventType": "raid-day",
     "heading": "Raid Day", "link": "https://leekduck.com/events/clefable-day/",
     "start": None, "end": None},
]
EVENTS_JSON = json.dumps(EVENTS)


def rss(*entries):
    items = "".join(
        "<item><title>{title}</title><link>{link}</link><pubDate>{date}</pubDate>{tags}"
        "<description><![CDATA[{summary}]]></description></item>".format(
            title=e["title"], link=e["link"], date=e["date"],
            tags="".join(f"<category><![CDATA[{t}]]></category>" for t in e.get("tags", [])),
            summary=e.get("summary", ""))
        for e in entries
    )
    return f'<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel>{items}</channel></rss>'.encode()


GOHUB_MAIN = rss(
    {"title": "Tropical Paradise Brings Pyukumuku to Pokémon GO",
     "link": "https://pokemongohub.net/post/event/tropical-paradise-2026/",
     "date": "Wed, 25 Nov 2026 17:54:53 +0000", "tags": ["Events", "alola"],
     "summary": '<p>Pyukumuku makes its debut [&#8230;]</p>\n<p>The post <a href="x">T</a> '
                'appeared first on <a href="y">Pokémon GO Hub</a>.</p>'},
    {"title": "Pokémon Sleep: Eevee Day Gift",
     "link": "https://pokemongohub.net/post/sleep/eevee-day/",
     "date": "Wed, 25 Nov 2026 10:00:00 +0000"},
    {"title": "Pokémon News This Week: Free Ornament",
     "link": "https://pokemongohub.net/post/news/pokemon-news-this-week/",
     "date": "Fri, 27 Nov 2026 09:49:44 +0000"},
)
GOHUB_DATAMINE = rss(
    {"title": "Dataminers Discover New Texts For a New Raid Type: Unity Raids",
     "link": "https://pokemongohub.net/post/news/unity-raids/",
     "date": "Wed, 06 May 2026 13:01:55 +0000", "tags": ["datamine"]},
    {"title": "A very old datamine",
     "link": "https://pokemongohub.net/post/news/old-datamine/",
     "date": "Tue, 06 Aug 2024 07:17:00 +0000", "tags": ["datamine"]},
)

REDDIT = b"""<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <entry><title>Leaked: next Community Day</title>
    <link href="https://www.reddit.com/r/TheSilphRoad/comments/abc/x/"/>
    <updated>2026-11-28T10:00:00+00:00</updated>
    <content type="html">&lt;p&gt;Details here&lt;/p&gt; submitted by /u/someone</content>
  </entry>
</feed>"""


def pokemon(number, species, form=None, **settings):
    template = f"V{number:04d}_POKEMON_{species}" + (f"_{form}" if form else "")
    body = {"pokemonId": species, "type": "POKEMON_TYPE_WATER",
            "stats": {"baseStamina": 100, "baseAttack": 100, "baseDefense": 100},
            "quickMoves": ["WATER_GUN_FAST"], "cinematicMoves": ["SURF"]}
    if form:
        body["form"] = f"{species}_{form}"
    body.update(settings)
    return {"templateId": template, "data": {"templateId": template, "pokemonSettings": body}}


def move(number, name, pvp=False, **settings):
    template = ("COMBAT_" if pvp else "") + f"V{number:04d}_MOVE_{name}"
    key = "combatMove" if pvp else "moveSettings"
    body = ({"uniqueId": name, "type": "POKEMON_TYPE_WATER", "power": 60, "energyDelta": -40}
            if pvp else
            {"movementId": name, "pokemonType": "POKEMON_TYPE_WATER", "power": 65,
             "energyDelta": -33, "durationMs": 2000})
    body.update(settings)
    return {"templateId": template, "data": {"templateId": template, key: body}}


def other(template, **body):
    return {"templateId": template, "data": {"templateId": template, "thing": body}}


class FakeFetcher:
    """Serves canned responses and records what was asked for."""

    def __init__(self, pages):
        self.pages = pages
        self.asked = []

    def get(self, url, max_bytes=None, headers=None):
        self.asked.append(url)
        if url not in self.pages:
            raise OSError(f"unreachable: {url}")
        page = self.pages[url]
        body = page.encode("utf-8") if isinstance(page, str) else page
        if max_bytes is not None and len(body) > max_bytes:
            raise ValueError(f"response larger than {max_bytes} bytes: {url}")
        return body

    def get_text(self, url, max_bytes=None):
        return self.get(url, max_bytes).decode("utf-8")
