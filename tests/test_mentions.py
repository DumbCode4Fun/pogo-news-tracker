"""Linking datamined names to later news: what must link and what must not."""

import unittest

from tracker import chains, mentions
from tracker import model as m

DATAMINED_ON = "2026-10-03T10:00:00Z"
LATER = "2026-11-20T10:00:00Z"
HOME = {"official": "https://pokemongo.com/news/x", "scrapedduck": "https://leekduck.com/x",
        "gohub": "https://pokemongohub.net/x", "gamemaster": "https://github.com/x"}


def item(source, title, summary="", date=LATER, key=None, label=m.RUMOR):
    made = m.make_item(source, key or f"{title}|{summary}|{date}", title, HOME[source], label,
                       m.EVENTS, summary=summary)
    return dict(made, date=date, first_seen=date)


def entry(title, date=DATAMINED_ON):
    return item("gamemaster", title, date=date, label=m.DATAMINE)


def linked(datamine, *news):
    """Titles of the news items that ended up in the same chain as the entry."""
    everything = [datamine, *news]
    by_id = {i["id"]: i for i in everything}
    for chain in chains.build_chains(everything):
        if datamine["id"] in chain["items"]:
            return [by_id[i]["title"] for i in chain["items"] if i != datamine["id"]]
    return []


class Links(unittest.TestCase):
    def test_headline_without_the_name_links_through_its_excerpt(self):
        news = item("gohub", "A splash of paradise is on the way",
                    "Pyukumuku makes its debut on Tuesday when the event opens.")
        self.assertEqual([news["title"]], linked(entry("New Pokémon data: Pyukumuku"), news))

    def test_each_kind(self):
        cases = [
            ("New Mega data: Clefable", "Super Mega Clefable arrives on Saturday."),
            ("Shadow data added: Zekrom", "Shadow Zekrom comes to Shadow Raids."),
            ("New move added: Kowtow Cleave",
             "Kingambit will learn the Charged Attack Kowtow Cleave."),
            ("New move added: Soak", "The Soak attack changes how water types fight."),
            ("New item added: Shiny Bait", "A new item, the Shiny Bait, is in the shop."),
            ("New Pokémon data: Ho Oh", "Ho-Oh follows later."),
            ("New Pokémon data: Mr Mime", "Catch Mr. Mime in the wild."),
            ("New Pokémon data: Flabebe", "Flabébé blooms this spring."),
        ]
        for datamine, summary in cases:
            self.assertEqual(["Weekend plans"], linked(entry(datamine), item(
                "gohub", "Weekend plans", summary)), datamine)

    def test_calendar_featured_list_counts(self):
        news = item("scrapedduck", "December Community Day 2026",
                    "Community Day · Featured: Vulpix, Grookey, Lechonk")
        self.assertEqual([news["title"]], linked(entry("New Pokémon data: Lechonk"), news))

    def test_title_beats_excerpt_even_from_a_better_source(self):
        quoted = item("scrapedduck", "Autumn event", "Featured: Pyukumuku",
                      date="2026-11-01T10:00:00Z")
        titled = item("gohub", "Pyukumuku guide", date="2026-11-25T10:00:00Z")
        self.assertEqual([quoted["title"]],
                         linked(entry("New Pokémon data: Pyukumuku"), quoted),
                         "alone, the excerpt is enough")
        everything = [entry("New Pokémon data: Pyukumuku"), quoted, titled,
                      item("gohub", "More about Pyukumuku guide", date="2026-11-26T10:00:00Z")]
        [chain] = chains.build_chains(everything)
        self.assertIn(titled["id"], chain["items"])
        self.assertNotIn(quoted["id"], chain["items"])

    def test_official_before_community_among_excerpts(self):
        community = item("gohub", "Rumblings", "Pyukumuku is near.", date="2026-11-01T10:00:00Z")
        calendar = item("scrapedduck", "Autumn gathering", "Featured: Pyukumuku")
        subject = mentions.subject_of(entry("New Pokémon data: Pyukumuku"))
        news = [community, calendar]
        self.assertEqual(calendar, mentions.first_mention(subject, news, news))


class Refusals(unittest.TestCase):
    def refuse(self, datamine, title="Weekend plans", summary="", **extra):
        self.assertEqual([], linked(entry(datamine), item("gohub", title, summary, **extra)),
                         f"{datamine} | {title} | {summary}")

    def test_part_of_another_word_or_half_a_name(self):
        self.refuse("New Pokémon data: Mewtwo", summary="A Mew appears.")
        self.refuse("New Pokémon data: Pidge", summary="Pidgeotto is everywhere.")
        self.refuse("New Pokémon data: Iron Crown", summary="Iron and a Crown are rewards.")
        self.refuse("New Pokémon data: Iron Crown", title="Crown the Iron champion")

    def test_short_and_ordinary_words(self):
        self.refuse("New Pokémon data: Muk", summary="Muk is back in the wild.")
        self.refuse("New move added: Soak", title="Soak up the sun this weekend")
        self.refuse("New move added: Soak", summary="Soak in the festival atmosphere.")
        self.refuse("New move added: Kowtow Cleave", summary="Kowtow Cleave, they said.")
        self.refuse("New item added: Incense", title="Incense Day returns",
                    summary="Use Incense to attract more.")
        self.refuse("New item added: Shiny Bait", summary="Is that shiny bait or a trick?")

    def test_lower_case_words_in_running_text(self):
        self.refuse("New Pokémon data: Pyukumuku", summary="see pyukumuku.example for more")

    def test_mega_and_shadow_need_their_qualifier(self):
        self.refuse("Shadow data added: Wimpod", title="Wimpod Spotlight Hour")
        self.refuse("Shadow data added: Wimpod", summary="Wimpod is in the spotlight.")
        self.refuse("New Mega data: Clefable", summary="Clefable gets a costume.")
        self.refuse("New Mega data: Clefable", summary="Shadow Clefable returns.")

    def test_another_pokemons_mega_does_not_count(self):
        # Real headlines that a looser rule linked wrongly.
        roundup = "This Week in the game: Mega Clefable, Deoxys Raids, and Noibat Spotlight Hour"
        self.refuse("New Mega data: Deoxys", roundup)
        self.refuse("New Mega data: Noibat", roundup)
        self.refuse("New Mega data: Pyukumuku",
                    "Tropical Paradise Brings Pyukumuku and Super Max Mega Slowbro")

    def test_qualifier_forms_in_headlines(self):
        for datamine, title in (
            ("New Mega data: Clefable", "Clefable Super Mega Raid Day"),
            ("New Mega data: Clefable", "Is Mega Clefable any good?"),
            ("New Mega data: Slowbro", "Super Max Mega Slowbro arrives"),
            ("Shadow data added: Zekrom", "Zekrom Shadow Raid Day"),
            ("Shadow data added: Dialga", "Shadow Dialga in Shadow Raids"),
        ):
            self.assertEqual([title], linked(entry(datamine), item("gohub", title)), title)

    def test_the_pokemon_to_evolve_is_only_mentioned(self):
        self.refuse("New Pokémon data: Bisharp", summary="Catch Pawniard. Evolve Bisharp today.")
        news = item("gohub", "Weekend plans", "Evolve Pawniard to meet Kingambit.")
        self.assertEqual([news["title"]], linked(entry("New Pokémon data: Kingambit"), news))

    def test_passing_mentions(self):
        for summary in (
            "Recent debuts like Mega Chandelure were instant hits.",
            "It hits harder than Mega Chandelure ever did.",
            "The best counters include Mega Gengar, Mega Chandelure and more.",
            "Fire types such as Mega Chandelure shine here.",
        ):
            self.refuse("New Mega data: Chandelure", summary=summary)

    def test_a_real_mention_after_a_passing_one_still_counts(self):
        news = item("gohub", "Weekend plans", "Stronger than ever. Mega Chandelure debuts today.")
        self.assertEqual([news["title"]], linked(entry("New Mega data: Chandelure"), news))

    def test_roundups_only_count_by_title(self):
        for title in ("This Week in the game", "December 2026 Events, Raids & Spotlight Hours",
                      "December 2026 Content Update"):
            self.refuse("New Pokémon data: Pyukumuku", title, "Pyukumuku makes its debut.")

    def test_names_that_are_everywhere(self):
        crowd = [item("gohub", f"Story number {n}", "Pikachu waves.", key=str(n))
                 for n in range(mentions.MAX_EXCERPT_SPREAD + 1)]
        self.assertEqual([], linked(entry("New Pokémon data: Pikachu"), *crowd))

    def test_earlier_or_distant_news(self):
        self.refuse("New Pokémon data: Pyukumuku", summary="Pyukumuku is here.",
                    date="2026-09-01T10:00:00Z")
        self.refuse("New Pokémon data: Pyukumuku", summary="Pyukumuku is here.",
                    date="2027-06-01T10:00:00Z")

    def test_grouped_entries_name_nothing(self):
        for title in ("24 new Pokémon forms and costumes", "27 moves changed",
                      "Move pool changed: Aerodactyl", "Stats changed: Minior"):
            self.assertIsNone(mentions.subject_of(entry(title)), title)

    def test_two_datamine_entries_do_not_link_to_each_other(self):
        self.assertEqual([], chains.build_chains([
            entry("New Pokémon data: Pyukumuku"),
            entry("Shadow data added: Pyukumuku", date=LATER)]))


if __name__ == "__main__":
    unittest.main()
