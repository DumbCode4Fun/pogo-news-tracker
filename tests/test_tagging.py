import unittest

from tracker import model as m
from tracker import tagging


class Topics(unittest.TestCase):
    def test_titles(self):
        cases = {
            "Gigantamax Inteleon Max Battle Day": m.RAIDS,
            "Clefable Super Mega Raid Day": m.RAIDS,
            "November 2026 Community Day: Pawniard": m.EVENTS,
            "This Week in Pokémon GO: Mega Clefable and Deoxys Raids": m.EVENTS,
            "GO Battle League: Daydream Destinations Update": m.FEATURES,
            "December 2026 Content Update": m.FEATURES,
            "Share the joy with paid gifts coming to Pokémon GO!": m.SHOP,
            "Egg-citing rewards await in GO Pass: December!": m.SHOP,
            "The Explorer Gadget evolves!": m.ITEMS,
            "Shiny Pyukumuku debuts": m.POKEMON,
        }
        for title, topic in cases.items():
            self.assertEqual(topic, tagging.topic_for(title), title)

    def test_game_name_alone_decides_nothing(self):
        self.assertEqual(m.POKEMON, tagging.topic_for("Pokémon GO", default=m.POKEMON))

    def test_title_beats_tags(self):
        self.assertEqual(m.RAIDS, tagging.topic_for("Lugia raid guide", tags=["Shop"]))
        self.assertEqual(m.SHOP, tagging.topic_for("Something", tags=["web store"]))


class Labels(unittest.TestCase):
    def test_official_teases(self):
        self.assertEqual(m.TEASE, tagging.official_label("Something is coming…"))
        self.assertEqual(m.TEASE, tagging.official_label("Save the date!"))
        self.assertEqual(m.OFFICIAL, tagging.official_label("Community Day: Pawniard"))

    def test_community_labels(self):
        self.assertEqual(m.LEAK, tagging.community_label("Leaked: next season"))
        self.assertEqual(m.DATAMINE, tagging.community_label("New texts", ["Data mine"]))
        self.assertEqual(m.DATAMINE, tagging.community_label("Datamine report"))
        self.assertEqual(m.GUIDE, tagging.community_label("Is Mega Clefable any good?"))


if __name__ == "__main__":
    unittest.main()
