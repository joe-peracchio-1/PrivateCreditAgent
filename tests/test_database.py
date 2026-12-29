import json
import tempfile
import unittest
from datetime import date

from private_credit.database import by_quarter
from private_credit.holdings import Holding
from private_credit.portfolio import Portfolio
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

    def test_a_fund_has_its_latest_full_filing_in_each_quarter(self):
        def filing(accession, period, filed, lines):
            return [Holding("1", "Fund", accession, "10-Q", period, filed, f"Co {n}", 1.0,
                            None, None, None, None, None, None, "url") for n in range(lines)]

        first = filing("a", date(2026, 8, 31), date(2026, 10, 1), 4)
        amended = filing("b", date(2026, 9, 30), date(2026, 11, 1), 3)
        cover = filing("c", date(2026, 9, 30), date(2026, 12, 1), 1)
        older = filing("d", date(2026, 6, 30), date(2026, 8, 1), 2)
        found = by_quarter([Portfolio(first + older, {}), Portfolio(amended + cover, {})])
        self.assertEqual([(q, {h.accession for h in p.holdings}) for q, p in found],
                         [("2026Q2", {"d"}), ("2026Q3", {"b"})])


if __name__ == "__main__":
    unittest.main()
