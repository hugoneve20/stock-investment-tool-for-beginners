import unittest

from scout.matching import (
    is_noise, is_restricted, normalise, same_product, to_query,
)


class NormaliseTests(unittest.TestCase):
    def test_strips_hash_and_lowercases(self):
        self.assertEqual(normalise("#LEDLights"), "led lights")

    def test_splits_camel_case(self):
        self.assertEqual(normalise("#miniWaffleMaker"), "mini waffle maker")

    def test_splits_glued_product_nouns(self):
        self.assertEqual(normalise("#wafflemaker"), "waffle maker")
        self.assertEqual(normalise("#phoneholder"), "phone holder")

    def test_does_not_split_short_words(self):
        # "maker" is a known suffix but "maker" alone must survive intact.
        self.assertEqual(normalise("maker"), "maker")

    def test_removes_punctuation_and_collapses_space(self):
        self.assertEqual(normalise("#led-strip  lights!!"), "led strip lights")

    def test_empty_input_is_safe(self):
        self.assertEqual(normalise("#"), "")


class NoiseTests(unittest.TestCase):
    def test_format_hashtags_are_noise(self):
        for tag in ("#fyp", "#viral", "#foryoupage", "#tiktokmademebuyit"):
            self.assertTrue(is_noise(tag), tag)

    def test_products_are_not_noise(self):
        for tag in ("#miniWaffleMaker", "#ledStripLights", "#cloudslippers"):
            self.assertFalse(is_noise(tag), tag)

    def test_empty_is_noise(self):
        self.assertTrue(is_noise("#"))


class RestrictedTests(unittest.TestCase):
    def test_branded_terms_are_blocked(self):
        for tag in ("#nike", "#nikedunks", "#airpodscase", "#legohaul"):
            self.assertTrue(is_restricted(tag), tag)

    def test_regulated_categories_are_blocked(self):
        for tag in ("#vapejuice", "#cbdgummies", "#weightloss"):
            self.assertTrue(is_restricted(tag), tag)

    def test_ordinary_products_are_allowed(self):
        for tag in ("#miniWaffleMaker", "#ledStripLights", "#pineapple"):
            self.assertFalse(is_restricted(tag), tag)

    def test_custom_blocklist_is_honoured(self):
        self.assertTrue(is_restricted("#crystalhealing", ["crystal"]))
        self.assertFalse(is_restricted("#crystalhealing", []))


class QueryTests(unittest.TestCase):
    def test_drops_noise_words_from_query(self):
        self.assertEqual(to_query("#wafflemaker viral"), "waffle maker")

    def test_alias_overrides_normalisation(self):
        aliases = {"cloud slippers": "pillow slides"}
        self.assertEqual(to_query("#cloudSlippers", aliases), "pillow slides")

    def test_compact_alias_key_also_matches(self):
        self.assertEqual(to_query("#ledstriplights", {"ledstriplights": "rgb tape"}),
                         "rgb tape")

    def test_all_noise_falls_back_to_base(self):
        self.assertEqual(to_query("#fyp"), "fyp")


class SameProductTests(unittest.TestCase):
    def test_matches_keyword_soup_supplier_title(self):
        self.assertTrue(same_product(
            "mini waffle maker",
            "2024 New Mini Waffle Maker Machine Non-Stick Kitchen Gadget"))

    def test_rejects_unrelated_title(self):
        self.assertFalse(same_product("mini waffle maker",
                                      "Bluetooth Wireless Earbuds Case"))

    def test_partial_overlap_below_threshold_is_rejected(self):
        # Only "phone" of three words matches; that is an accessory, not the item.
        self.assertFalse(same_product("magnetic phone mount",
                                      "Phone Screen Protector Film"))

    def test_empty_query_is_not_a_match(self):
        self.assertFalse(same_product("", "anything"))


if __name__ == "__main__":
    unittest.main()
