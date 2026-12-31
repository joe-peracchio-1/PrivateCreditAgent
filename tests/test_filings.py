import unittest

from private_credit.ingest.filings import document_url


class DocumentUrlTest(unittest.TestCase):
    def test_takes_the_page_out_of_the_viewer_link(self):
        self.assertEqual(
            document_url("https://www.sec.gov/ix?doc=/Archives/edgar/data/1/a.htm"),
            "https://www.sec.gov/Archives/edgar/data/1/a.htm",
        )

    def test_refuses_any_other_host(self):
        for url in (
            "https://example.com/ix?doc=/Archives/a.htm",
            "http://www.sec.gov/Archives/a.htm",
        ):
            with self.assertRaises(ValueError):
                document_url(url)


if __name__ == "__main__":
    unittest.main()
