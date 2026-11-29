"""Optional alerts after a run, to a Discord channel and/or a phone (ntfy).

Both stay off unless their setting is present in the environment:
  DISCORD_WEBHOOK_URL  a channel webhook address
  NTFY_TOPIC           a long, hard-to-guess ntfy.sh topic name
Those values are secrets: they are never printed or written to disk.
"""

import json
import re
import urllib.error
import urllib.request

from .fetch import USER_AGENT

MAX_LINES = 10
DISCORD_LIMIT = 1900
RECENT_DAYS = 14

SETTINGS = ("DISCORD_WEBHOOK_URL", "NTFY_TOPIC")
WEBHOOK = re.compile(
    r"https://(discord\.com|discordapp\.com)/api/webhooks/[0-9]+/[A-Za-z0-9_-]+")
TOPIC = re.compile(r"[A-Za-z0-9_-]{1,64}")
NTFY_URL = "https://ntfy.sh"


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    """A secret address must never be passed on to somewhere else."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_opener = urllib.request.build_opener(_NoRedirects)


def _post(url, body, headers):
    request = urllib.request.Request(
        url, data=body, headers={"User-Agent": USER_AGENT, **headers}, method="POST")
    with _opener.open(request, timeout=30) as response:
        response.read(64 * 1024)


def _headline(count):
    return f"{count} new Pokémon GO news item" + ("" if count == 1 else "s")


def discord_message(items, site_url=""):
    lines = [f"**{_headline(len(items))}**"]
    for item in items[:MAX_LINES]:
        # Keep titles from turning into mentions or formatting.
        title = re.sub(r"([*_`~|\[\]<>@])", r"\\\1", item["title"])
        line = f"• [{item['label']}] {title} <{item['url']}>"
        if len("\n".join(lines + [line])) > DISCORD_LIMIT - 200:
            break
        lines.append(line)
    rest = len(items) - (len(lines) - 1)
    if rest:
        lines.append(f"…and {rest} more")
    if site_url:
        lines.append(f"<{site_url}>")
    return {"content": "\n".join(lines), "allowed_mentions": {"parse": []}}


def phone_message(items):
    lines = [f"[{item['label']}] {item['title']}" for item in items[:MAX_LINES]]
    if len(items) > MAX_LINES:
        lines.append(f"…and {len(items) - MAX_LINES} more")
    return "\n".join(lines)


def configured(env) -> list:
    names = {"DISCORD_WEBHOOK_URL": "discord", "NTFY_TOPIC": "ntfy"}
    return [names[key] for key in SETTINGS if env.get(key, "").strip()]


def _deliver(channel, rule, value, url, body, post, failed):
    try:
        if not rule.fullmatch(value):
            raise ValueError("setting has the wrong form")
        post(url, json.dumps(body).encode("utf-8"), {"Content-Type": "application/json"})
    except (OSError, ValueError) as exc:
        # The exception text can contain the secret address, so print only its type.
        code = f" {exc.code}" if isinstance(exc, urllib.error.HTTPError) else ""
        print(f"warning: {channel} alert failed ({type(exc).__name__}{code}); "
              "check the setting")
        failed.append(channel)


def send(items, env, post=_post) -> list:
    """Send what is configured. Returns the channels that failed."""
    if not items:
        return []
    failed = []
    site = env.get("SITE_URL", "")
    webhook = env.get("DISCORD_WEBHOOK_URL", "").strip()
    if webhook:
        _deliver("discord", WEBHOOK, webhook, webhook, discord_message(items, site), post, failed)
    topic = env.get("NTFY_TOPIC", "").strip()
    if topic:
        body = {"topic": topic, "title": _headline(len(items)), "message": phone_message(items)}
        if site:
            body["click"] = site
        _deliver("ntfy", TOPIC, topic, NTFY_URL, body, post, failed)
    return failed


def send_test(env, post=_post) -> int:
    """Send one clearly marked sample message. Exit code 0 only if all arrived."""
    channels = configured(env)
    if not channels:
        print("Alerts are off: set " + " or ".join(SETTINGS) + " first (see README).")
        return 1
    sample = [{"label": "Official", "title": "Test message from your news tracker",
               "url": "https://pokemongo.com/news"}]
    failed = send(sample, env, post)
    for channel in channels:
        print(f"{channel}: {'failed' if channel in failed else 'test message sent'}")
    return 1 if failed else 0
