import json
import tempfile
import unittest

from private_credit.review import review
from private_credit.scenarios import SCENARIOS, portfolio, stored


class DatabaseTest(unittest.TestCase):
    def test_reviews_read_from_the_database_match_the_ones_worked_in_memory(self):
        for s in json.loads(SCENARIOS.read_text()):
            now, before = portfolio(s, "now"), portfolio(s, "prior")
            with tempfile.TemporaryDirectory() as folder:
                saved = stored(s, folder)
                for cik in {h.cik for h in now.holdings}:
                    self.assertEqual(review(*saved, cik), review(now, before, cik), s["name"])


if __name__ == "__main__":
    unittest.main()
