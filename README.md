# Private Credit Agent

A research agent for private credit holdings reported by business development
companies (BDCs).

## Data

Download monthly ZIP files from the SEC's
[BDC data sets](https://www.sec.gov/data-research/sec-markets-data/bdc-data-sets)
page into `data/raw/`. The data is not committed.

## Run

Uses Python 3.13+ and [uv](https://docs.astral.sh/uv/).

```bash
PYTHONPATH=src uv run python -m unittest discover -s tests
PYTHONPATH=src uv run python -m private_credit.holdings data/raw/2026_11_bdc.zip
```

## Borrower names

`borrowers.py` pulls a name out of each free-text label using rules. Category
phrases found in the data are listed in `learned_categories.txt`; rebuild it with
`PYTHONPATH=src uv run python -m private_credit.categories data/raw/*.zip`.
To measure
it, check `evaluation/borrower_sample.csv` (100 random holdings) in the labeling
app, which saves each answer to the `correct` column. Then score it:

```bash
uv run marimo run apps/label_borrowers.py
# another sample: add  -- --file evaluation/borrower_sample_2.csv
PYTHONPATH=src uv run python -m private_credit.score evaluation/borrower_sample.csv
```

The sample was drawn with `private_credit.sample`. Once the rules have been
changed to fix its mistakes, measure again on a fresh sample.

## Totals and repeats

Filings tag totals the same way they tag loans. The loader removes joint venture
holdings, industry slices, headings, repeated positions and totals. To compare
what is left with each filing's own reported portfolio value:

```bash
PYTHONPATH=src uv run python -m private_credit.reconcile data/raw/2026_11_bdc.zip
```

About 55% of filings match within 1% (August: 91 of 164, November: 89 of 161).

## Agent

`agent.py` answers questions with Claude, using the lookups in `portfolio.py`.
Each result says whether its filing reconciles. It needs the `anthropic` package
and credentials (`ant auth login   # or set ANTHROPIC_API_KEY`, ant CLI:
https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart).

```bash
uv add anthropic
PYTHONPATH=src uv run python -m private_credit.agent data/raw/2026_11_bdc.zip
```

It has not been run against the API yet, and its answers are not evaluated.

## Known limits

- One company can be split under two names (for example "Hilb Group" and
  "Hilb Group THG Acquisition").
- Do not trust a filing's sum unless `reconcile` shows that it matches.

- The first sample scored 89 of 100 before the rules were changed to fix its
  mistakes. `borrower_sample_2.csv` measures the changed rules.
- `borrower_sample_3.csv` measures the rules with learned categories added.
- False merges between companies are not checked.
- One borrower can appear several times in a filing (different loans).
- Non-accrual status is not tagged in the data set.
