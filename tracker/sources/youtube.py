"""Videos from the official Pokémon GO YouTube channel (trailers and teasers).

Off by default. YouTube's robots.txt disallows its RSS feed, so this uses the
official YouTube Data API, which is free within a daily quota but needs a key:
set the YOUTUBE_API_KEY environment variable. Tested on made-up data only.
"""

import json
import re

from .. import feeds, tagging
from ..model import make_item
from . import Result, SourceError

NAME = "Pokémon GO on YouTube"
API = "https://www.googleapis.com/youtube/v3/"
# The handle that pokemongo.com itself links to.
HANDLE = "@pokemongo"
VIDEO = "https://www.youtube.com/watch?v="

_PLAYLIST = re.compile(r"[A-Za-z0-9_-]{10,60}")
_VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")


def _get(context, query, key):
    # The key travels in a header, never in the address.
    try:
        return json.loads(context.fetcher.get(
            API + query, headers={"X-goog-api-key": key}).decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SourceError("YouTube sent something other than JSON") from exc


def parse(playlist) -> list:
    items = []
    try:
        entries = [e["snippet"] for e in playlist["items"]]
    except (KeyError, TypeError) as exc:
        raise SourceError("the video list has changed shape") from exc
    for entry in entries:
        try:
            video = entry["resourceId"]["videoId"]
            if not _VIDEO_ID.fullmatch(video):
                continue
            title = entry["title"]
            description = entry.get("description", "")
            items.append(make_item(
                source="youtube", key=video, title=title, url=VIDEO + video,
                label=tagging.official_label(title),
                topic=tagging.topic_for(title),
                published=feeds.parse_date(entry["publishedAt"]),
                summary=description.split("\n\n")[0]))
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
    if entries and not items:
        raise SourceError("no readable video in the list")
    return items


def fetch(context) -> Result:
    key = context.env.get("YOUTUBE_API_KEY", "").strip()
    if not key:
        raise SourceError("YOUTUBE_API_KEY is not set")
    channel = _get(context, f"channels?part=contentDetails&forHandle={HANDLE}", key)
    try:
        uploads = channel["items"][0]["contentDetails"]["relatedPlaylists"]["uploads"]
    except (KeyError, IndexError, TypeError) as exc:
        raise SourceError("channel not found") from exc
    if not _PLAYLIST.fullmatch(str(uploads)):
        raise SourceError("unexpected playlist id")
    return Result(parse(_get(
        context, f"playlistItems?part=snippet&maxResults=20&playlistId={uploads}", key)))
