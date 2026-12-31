import unittest

from private_credit.agent.plan import as_prompt
from private_credit.app_data import history_rows, loan_view, mark_points


class FakePortfolio:
    """Two lenders; the fund holds two loans to the company."""

    def loan_history(self, cik, company_key):
        def loan(label, mark):
            return {
                "quarters": [
                    {"quarter": "2026Q2", "not_reported": "no filing"},
                    {"quarter": "2026Q3", "label_as_filed": label, "mark": mark},
                ]
            }

        return {
            "loans": [loan("Acme term loan A", 99.0), loan("Acme term loan B", 80.0)]
            if cik == "1"
            else [loan("Acme TL", 70.0)]
        }


FLAG = {
    "company_key": "acme",
    "label_as_filed": "Acme term loan B",
    "peers": [{"cik": "2", "lender": "Other Fund", "label_as_filed": "Acme TL"}],
}


class AppDataTest(unittest.TestCase):
    def test_the_flagged_loan_is_the_one_charted_and_gaps_stay_blank(self):
        points = mark_points("My Fund", loan_view(FakePortfolio(), "1", FLAG))
        self.assertEqual(
            [(p["lender"], p["mark"]) for p in points], [("My Fund", 80.0), ("Other Fund", 70.0)]
        )

    def test_the_table_says_why_a_quarter_is_blank(self):
        rows = history_rows(loan_view(FakePortfolio(), "1", FLAG)["quarters"])
        self.assertEqual(
            [(r["Quarter"], r["Mark"], r["Notes"]) for r in rows],
            [("2026Q3", 80.0, ""), ("2026Q2", None, "no filing")],
        )

    def test_a_line_breaks_where_a_quarter_has_no_mark(self):
        quarters = [
            {"quarter": "a", "mark": 90.0},
            {"quarter": "b"},
            {"quarter": "c", "mark": 80.0},
        ]
        points = mark_points("F", {"quarters": quarters, "peers": {}})
        self.assertEqual(len({p["run"] for p in points}), 2)


class PlanPromptTest(unittest.TestCase):
    def test_earlier_answers_go_with_a_follow_up(self):
        first = [{"role": "user", "content": "Why?"}]
        self.assertEqual(as_prompt(first), "Why?")
        then = [
            *first,
            {"role": "assistant", "content": "Because."},
            {"role": "user", "content": "Since when?"},
        ]
        self.assertIn("Your answer: Because.", as_prompt(then))
        self.assertTrue(as_prompt(then).endswith("Question: Since when?"))


if __name__ == "__main__":
    unittest.main()
