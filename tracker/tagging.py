"""Keyword rules that give each item one label and one topic.

Rules are plain data so they are easy to adjust. Topic rules are checked in
order and the first match wins, so put the more specific topics first.
"""

import re

from . import model as m


def _rx(*patterns):
    return re.compile("|".join(patterns), re.IGNORECASE)


TOPIC_RULES = [
    # Roundups mention raids but are about the whole schedule.
    (m.EVENTS, _rx(r"\bthis week in\b", r"\bevents, raids\b")),
    # PvP articles mention seasons and events but are about the battle system.
    (m.FEATURES, _rx(r"\bbattle league\b", r"\bgbl\b", r"\bpvp\b", r"\btrainer battles\b")),
    (m.SHOP, _rx(
        r"\bshop\b", r"\bweb store\b", r"pok[eé]coins?", r"\bbox(es)?\b", r"\bbundles?\b",
        r"\bgo pass\b", r"\bblack friday\b", r"\bsales?\b", r"\bticket(ed|s)?\b",
        r"\bmerch(andise)?\b", r"\bcrocs\b", r"\bpaid gifts?\b",
    )),
    (m.RAIDS, _rx(
        r"\braids?\b", r"\bmax battles?\b", r"\bmax monday\b", r"\braid (day|hour|guide|boss)",
    )),
    (m.EVENTS, _rx(
        r"\bcommunity day\b", r"\bspotlight hour\b", r"\bevents?\b", r"\bgo fest\b",
        r"\bgo tour\b", r"\bwild area\b", r"\bgowildarea\b", r"\bseason\b", r"\bcelebration\b",
        r"\bresearch day\b", r"\btimed research\b", r"\bthis week in\b", r"\bfestival\b",
        r"\bstamp rally\b", r"\bmeet-?ups?\b", r"\bsafari\b", r"\bchampionships?\b",
    )),
    (m.ITEMS, _rx(
        r"\bitems?\b", r"\bincense\b", r"\blure(s| module)?\b", r"\bincubators?\b",
        r"\bstardust\b", r"\bcandy\b", r"\bstickers?\b", r"\bavatar\b", r"\bgadget\b",
        r"\bballs?\b", r"\bpotions?\b",
    )),
    (m.FEATURES, _rx(
        r"\bfeatures?\b", r"\bupdates?\b", r"\btrad(e|es|ing)\b", r"\broutes?\b", r"\bbuddy\b", r"\bfriends?\b", r"\bparty\b",
        r"\bbans?\b", r"\bbug\b", r"\bgifts?\b", r"\bpok[eé]stops?\b", r"\bgyms?\b",
        r"\bpower spots?\b", r"\bmoves?\b", r"\bsettings\b",
    )),
    (m.POKEMON, _rx(
        r"\bpok[eé]mon debut", r"\bdebuts?\b", r"\bshiny\b", r"\bmega\b", r"\bshadow\b",
        r"\bcostumed?\b", r"\blegendary\b", r"\bmythical\b", r"\bevol(ve|ution)",
        r"\bforms?\b", r"\bdynamax\b", r"\bgigantamax\b",
    )),
]

_NAME_ONLY = _rx(r"pok[eé]mon go")

TEASE_RULES = _rx(
    r"\bsave the date\b", r"\bcoming soon\b", r"\bstay tuned\b", r"\bsneak peek\b",
    r"\bteas(e|er|ing)\b", r"\bsomething(’s|'s| is) (coming|brewing|stirring|approaching)",
    r"\bmore (details|information|info) (to come|soon)\b", r"\bcountdown\b",
    r"\bis on the horizon\b",
)

LEAK_RULES = _rx(r"\bleak(s|ed|er|ers)?\b", r"\binsider\b")
# Signs of an unconfirmed claim. Without one a community article is never a rumor.
RUMOR_RULES = _rx(
    r"\brumou?r(s|ed)?\b", r"\bspeculat\w*", r"\balleged(ly)?\b", r"\breportedly\b",
    r"\bunconfirmed\b", r"\bhint(s|ing)? (at|that)\b",
    r"\b(could|might|may) (soon |also |be )?(com(e|ing)|arriv\w*|return\w*|debut\w*|"
    r"appear\w*|happen\w*|releas\w*|add\w*|bring\w*|get\w*)",
    r"\b(is|are) [^?]{2,60} coming( soon)?( to pok[eé]mon go)?\?",
)
DATAMINE_RULES = _rx(r"\bdata ?-?min(e|ed|es|er|ers|ing)\b", r"\bdatamining\b")


def topic_for(title, summary="", tags=(), default=m.EVENTS):
    """Title decides; tags and summary are only consulted when the title is silent."""
    for text in (title, " ".join(tags), summary):
        # "Pokémon GO" appears everywhere and must not count towards any topic.
        text = _NAME_ONLY.sub(" ", text or "")
        for topic, rule in TOPIC_RULES:
            if rule.search(text):
                return topic
    return default


def _only_eyes(title):
    """A post that is just "👀" and hashtags hints at something and says nothing."""
    return "👀" in title and not re.search(r"[^\W\d_]{2,}", re.sub(r"#\w+", " ", title))


def official_label(title, summary=""):
    teasing = TEASE_RULES.search(f"{title} {summary}") or _only_eyes(title)
    return m.TEASE if teasing else m.OFFICIAL


def community_label(title, tags=()):
    """Label for community articles (GO Hub, Reddit).

    Only the title and the author's tags count: an article that merely mentions a
    leak in passing is still a guide. Leak, datamine and rumor each need their own
    wording; everything else is a guide.
    """
    text = f"{title} | {' | '.join(tags)}"
    if LEAK_RULES.search(text):
        return m.LEAK
    if DATAMINE_RULES.search(text):
        return m.DATAMINE
    if RUMOR_RULES.search(text):
        return m.RUMOR
    return m.GUIDE
