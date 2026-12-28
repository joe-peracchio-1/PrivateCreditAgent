import unittest

from private_credit.explain import request


class RequestTest(unittest.TestCase):
    def test_carries_the_fund_and_the_flag(self):
        text = request({"name": "Acme Credit", "period": "2026-09-30",
                        "filing_check": "does not reconcile"},
                       {"company": "Borrower", "mark": 55.0})
        self.assertIn("Acme Credit, quarter ended 2026-09-30", text)
        self.assertIn("does not reconcile", text)
        self.assertIn('"mark": 55.0', text)


if __name__ == "__main__":
    unittest.main()
