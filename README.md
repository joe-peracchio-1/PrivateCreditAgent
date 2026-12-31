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
uv sync
uv run python -m private_credit.ingest.holdings data/raw/2026_11_bdc.zip
```

## Layout

| Folder under `src/private_credit/` | What it does |
|---|---|
| `ingest/` | Downloads filings and loads the holdings in them |
| `matching/` | Names borrowers, matches loans across lenders and quarters, flags warning signs |
| `store/` | Builds the database and answers lookups from it |
| `agent/` | Asks Claude about the holdings |
| `evaluation/` | Measures how often the rules and the agent are right |

The marimo screens are in `apps/`, and hand-checked samples and results in `evaluation/`.

## Development

```bash
uv run python -m unittest discover -s tests
```

```bash
uv run ruff check
```

```bash
uv run ruff format
```

```bash
uv run ty check
```

## Borrower names

`matching/borrowers.py` pulls a name out of each free-text label using rules. Category
phrases found in the data are listed in `matching/learned_categories.txt`; rebuild it with
`uv run python -m private_credit.matching.categories data/raw/*.zip`.
To measure
it, check `evaluation/borrower_sample.csv` (100 random holdings) in the labeling
app, which saves each answer to the `correct` column. Then score it:

```bash
uv run marimo run apps/label_borrowers.py
# opens sample 3; another one: add  -- --file evaluation/borrower_sample_2.csv
uv run python -m private_credit.evaluation.score evaluation/borrower_sample.csv
```

The sample was drawn with `private_credit.evaluation.sample`. Once the rules have been
changed to fix its mistakes, measure again on a fresh sample.

## Totals and repeats

Filings tag totals the same way they tag loans. The loader removes joint venture
holdings, industry slices, headings, repeated positions and totals. To compare
what is left with each filing's own reported portfolio value:

```bash
uv run python -m private_credit.ingest.reconcile data/raw/2026_11_bdc.zip
```

About two thirds of filings match within 1% (August: 108 of 164, November: 112 of
161). The loader drops two kinds of repeat: affiliate schedule lines that state a
value with no cost or principal, and stray lines that name only an issuer.

## Details from the filings

The data set leaves out much of what a filing's tables print, such as maturity and
whether a line is a revolver. These two steps read it from the filing pages:

```bash
uv run --env-file .env python -m private_credit.ingest.filings data/raw/2026_11_bdc.zip
uv run python -m private_credit.ingest.extract data/raw/2026_11_bdc.zip
```

The first saves each page, compressed, under `data/filings/`. SEC asks automated
clients to give a contact, so set `EDGAR_CONTACT_EMAIL` in `.env`; it is sent only
to www.sec.gov. The second writes `data/extracted/`. Once extraction is settled the
pages can be deleted and fetched again if needed. Lookups and the review use these
details when they are present: a missing maturity is filled in, and revolvers and
delayed draws are not screened for price, since their principal can include money
never drawn. Slices of collateralized loan obligations are not screened either: they
are shares in a pool of loans, not a loan.

## Database

The tools read one local database, built from the data sets and the filing
details, and holds the last eight quarters. It is not committed. Rebuild it after
changing a loading or matching rule. Non-accrual footnotes come from the data
set and from the filing pages, because data sets before mid-2026 carry very few. Give it every data set: quarterly ones for
2025 and earlier, monthly ones since, all from SEC's BDC data sets page.

```bash
uv run python -m private_credit.store.database data/raw/*.zip
```

The tables are described in `docs/database_design.md`.

## Review app

A screen for one fund: its warning signs, each loan's mark over eight quarters
beside other lenders', and a box for asking the agent. Build the database first.
Only the questions call Claude.

```bash
uv run marimo run apps/review_fund.py
```

Questions, here and in the command-line tools, run on your own claude.ai plan
through Claude Code: sign in once with `claude auth login`. They count against
the plan's usage limits, and are meant for personal use on your own machine. To
bill an API key instead (as anything built for other people should), put it in
`.env` and run with `PRIVATE_CREDIT_BILLING=api uv run --env-file .env ...`.

## Agent

`agent/chat.py` answers questions with Claude, using the lookups in `store/portfolio.py`.
Each result says whether its filing reconciles. It uses Claude Sonnet 5.6, on your
claude.ai plan unless set to use an API key (see "Review app").

```bash
uv run python -m private_credit.agent.chat
```

It is tested on made-up holdings with known right answers; see
`evaluation/scenarios.md`.

## Fund review

`matching/review.py` lists one fund's loans that are on non-accrual, whose mark fell more
than 3 points since the prior quarter, that are marked under 80, or that sit more
than 3 points above or 5 below other managers' median. Each manager counts once, however many of its funds hold the
loan. `evaluation/backtest.md` tests these flags against later quarters. Loans are matched on company, repayment rank (second lien, subordinated and
first, last or third out are kept apart; unstated is taken as first lien), spread and
maturity month, allowing one month between filers, who print the same date
differently. A lender reporting no maturity is matched only when the dated
positions agree that closely, and is labeled as such. Lots whose interest rate is
more than 0.75 points from that of the fund's largest lot are left out as likely
another currency. Some funds record only the cash spread and others cash plus
PIK (interest added to the debt), so spreads that differ by exactly the PIK rate
match, and rates are compared with and without it. Build the database first, then give the fund's CIK:

```bash
uv run python -m private_credit.matching.review 1920145
```

Prices are compared only where cost is within 10% of principal, which leaves out
undrawn commitments, foreign-currency principal and loans bought at a deep
discount. A loan whose cost is far above what is owed, as after a write-down, is
priced if its value is not above what is owed. On a non-accrual loan no mark is
given when it would rest on under half of the amount owed. Non-accrual loans are
listed regardless. `ingest/footnotes.py` reads that
status from the filing's footnotes in the data set.

Checked by hand on two funds (Goldman Sachs Private Credit and BlackRock Private
Credit, June to September 2026).

Equity, earnouts and undrawn commitments are not counted as loans. Each flag
lists every line the fund holds in that company.

## Explaining flags

Claude can take a fund's most serious flags and explain each: what the filings show,
possible reasons (marked as guesses), whether other lenders agree, and what to check.

```bash
uv run python -m private_credit.agent.explain 1920145 3
```

The last number is how many flags to explain. With an API key each costs about five
cents.

## Checking flags by hand

`evaluation/flag_sample.py` draws flags of each kind from funds whose filings reconcile in
both quarters, at most two per fund:

```bash
uv run python -m private_credit.evaluation.flag_sample \
    evaluation/flag_sample_2.csv \
    evaluation/flag_sample.csv
```

Loans in any sample named after the new file are left out, so that fixes are not
measured on the rows they were made from.

Label the sample in the app, which saves each answer back to the CSV:

```bash
uv run marimo run apps/label_flags.py
# opens flag_sample_2.csv; another one: add  -- --file evaluation/flag_sample.csv
```

For each row, fill in `numbers_right` (do the filings show these figures for one
loan?), `comparison_right` (are the other lenders' marks on the same loan? blank if
there are none) and `worth_a_look` (would you ask about it?) with yes, no or unsure.

## Known limits

- Subtotal and heading rows in filings before mid-2025 are often loaded as
  holdings, so about two thirds of the December 2024 and March 2025 filings do
  not add up. These rows have no principal, so they get no mark.
- Lookups and the review compare the latest quarter with the one before. The
  older quarters are in the database but no tool reads them yet.
- One company can be split under two names (for example "Hilb Group" and
  "Hilb Group THG Acquisition").
- Do not trust a filing's sum unless `reconcile` shows that it matches.

- The first sample scored 89 of 100 before the rules were changed to fix its
  mistakes. `borrower_sample_2.csv` measures the changed rules.
- `borrower_sample_3.csv` measures the rules with learned categories added.
- False merges between companies are not checked.
- One borrower can appear several times in a filing (different loans).
- Non-accrual status is read from free-text footnotes, so wording can be missed.
- Funds with one manager are grouped by a short hand-made list in `matching/loans.py`.
- A loan whose spread or maturity changed is not matched to the prior quarter.
