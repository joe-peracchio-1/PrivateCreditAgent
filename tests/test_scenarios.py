import json
import unittest

from private_credit.evaluation.scenarios import SCENARIOS, missing_figures, portfolio
from private_credit.matching.review import review


class ScenariosTest(unittest.TestCase):
    def setUp(self):
        self.scenarios = {s["id"]: s for s in json.loads(SCENARIOS.read_text())}

    def review(self, number):
        s = self.scenarios[number]
        now, before = portfolio(s, "now"), portfolio(s, "prior")
        cik = next(h.cik for h in now.holdings if h.filer == "Marlowick Capital Corp")
        return review(now, before, cik)

    def test_every_position_has_a_borrower_name(self):
        for s in self.scenarios.values():
            now = portfolio(s, "now")
            named = sum(len(rows) for rows in now.companies.values())
            self.assertEqual(named, len(now.holdings), s["name"])

    def test_outlier_has_three_independent_peers(self):
        [flag] = self.review(2)["flags"]
        self.assertEqual((flag["mark"], flag["peer_median"], flag["peer_managers"]), (96, 70, 3))

    def test_only_one_filing_fails_the_total_check(self):
        self.assertEqual(self.review(10)["filing_check"], "does not reconcile")
        self.assertEqual(self.review(1)["filing_check"], "reconciles")

    def test_missing_figures(self):
        self.assertEqual(missing_figures([96, 70], "marked at 96.00 against 71"), [70])


if __name__ == "__main__":
    unittest.main()
