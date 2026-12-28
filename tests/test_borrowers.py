import unittest

from private_credit.borrowers import borrower_key, extract_borrower

CASES = {
    "TickPick Intermediate Holdings, LLC | First-lien loan":
        "TickPick Intermediate Holdings, LLC",
    "London Buyer, LLC | Advertising | First Lien Revolver": "London Buyer, LLC",
    "First Lien Debt | Healthcare, Education and Childcare | Next Holdco, LLC 1":
        "Next Holdco, LLC",
    "Investments - non-controlled/non-affiliated Secured Debt Insurance THG Acquisition, LLC "
    "Asset Type First Lien Term Loan Interest Rate 8.67%": "THG Acquisition, LLC",
    "NCNA Debt Inv. | FLSS | Advertising | Vortex Companies, LLC Amendment No.2 "
    "Incremental Term Loan | RR & S/F": "Vortex Companies, LLC",
    "Debt Investments United States 1st Lien/Senior Secured Debt Recorded Books Inc. "
    "(dba RBMedia) Industry Media Interest Rate 9.07%": "Recorded Books Inc.",
    "Safe-Way Garage Doors LLC - Delayed Draw Term Loan": "Safe-Way Garage Doors LLC",
    "Said Intermediate, LLC [Member]": "Said Intermediate, LLC",
    "Xylem Kendall | Commercial & Professional Services 1": "Xylem Kendall",
    "Investments-non-controlled/non-affiliated Debt Investments Financial Services "
    "BCTO Bluebill Buyer, Inc. Investment First Lien Debt": "BCTO Bluebill Buyer, Inc.",
    "World Insurance Associates, LLC (Revolver) [Member]": "World Insurance Associates, LLC",
    "Aerospace & Defense MRO Holdings MRO Holdings, Inc. Investment Type First Lien":
        "MRO Holdings, Inc.",
    "Secured Debt Healthcare Providers and Services SpecialtyCare, Inc. Asset Type":
        "SpecialtyCare, Inc.",
    "Warrants & Other Contractual RightsApplication Software CarNow, Inc. Investment Type":
        "CarNow, Inc.",
    "Portfolio Company Warrant Investments- United States Consumer Products & Services "
    "Ogee, Inc. One Type of Investment Warrant": "Ogee, Inc.",
    "APCF LLC ComEqtyPreShares Diversified Consumer Services Super-Sod Investment Type": "Super-Sod",
    "Next Flight Ventures Interactive Media & Services Interest Rate 13.90%":
        "Next Flight Ventures",
    "Debt Investments Insurance Services Amerilife Holdings, LLC Investment First Lien":
        "Amerilife Holdings, LLC",
}


class ExtractBorrowerTest(unittest.TestCase):
    def test_reads_common_label_styles(self):
        for label, name in CASES.items():
            with self.subTest(label=label):
                self.assertEqual(extract_borrower(label), name)

    def test_returns_none_for_an_industry_total(self):
        self.assertIsNone(extract_borrower("Textiles, Apparel and Luxury Goods [Member]"))

    def test_strips_learned_categories(self):
        self.assertEqual(
            extract_borrower("Medical Devices Acme Labs, LLC", categories=["medical devices"]),
            "Acme Labs, LLC")

    def test_keeps_a_category_word_that_is_the_whole_name(self):
        self.assertEqual(extract_borrower("Materials, Inc.", categories=["materials"]),
                         "Materials, Inc.")

    def test_prefers_the_named_part_of_a_dashed_label(self):
        self.assertEqual(
            extract_borrower("Debt Investments - Biotechnology - Alcami Corporation - Loan"),
            "Alcami Corporation")

    def test_key_ignores_suffix_and_punctuation(self):
        self.assertEqual(borrower_key("Apex Service Partners, L.L.C."),
                         borrower_key("Apex Service Partners LLC"))


class SuffixTest(unittest.TestCase):
    def test_sarl_ends_a_name(self):
        self.assertEqual(extract_borrower("A.T. Holdings II SARL, Biotechnology, Term Loan", ()),
                         "A.T. Holdings II SARL")


if __name__ == "__main__":
    unittest.main()
