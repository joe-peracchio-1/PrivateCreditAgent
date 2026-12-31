import unittest

from private_credit.matching.categories import learn_categories

NAMES = ["Alpha Labs, LLC", "Bravo Foods, Inc.", "Charlie Systems, LLC"]


class LearnCategoriesTest(unittest.TestCase):
    def test_learns_a_phrase_seen_before_several_known_names(self):
        labels = [f"{n} | First lien" for n in NAMES]
        labels += [f"Orbital Tooling {n}" for n in NAMES]
        labels += ["Pacific Alpha Labs, LLC"]
        self.assertEqual(learn_categories(labels), ["orbital tooling"])


if __name__ == "__main__":
    unittest.main()
