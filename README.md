# BDC Loan Watch

**Which of a fund's loans deserve a second look, and do other lenders agree?**

Business development companies (BDCs) are funds that lend to private companies.
Each quarter they report every loan and what they think it is worth. A loan's
*mark* is that value per 100 owed. These loans have no public price, but several
funds often hold the same one, so their marks can be compared.

This project reads those reports from the SEC, matches loans across lenders and
quarters, flags warning signs, and lets you ask Claude about them. It holds
quarterly filings from 202 funds, late 2022 to September 2026. The output is a list of things to check, not
a verdict on a loan and not investment advice.

![The review app: one flagged loan, with this fund's mark over eight quarters beside other lenders'](docs/review_app.jpg)

## What gets flagged

- The loan is on **non-accrual**: the lender has stopped counting interest as income.
- Its mark **fell** more than 3 points in a quarter.
- It is marked **under 80**.
- It is marked **more than 3 points above, or 5 below, other managers**.

## Do the flags work?

I [backtested them](evaluation/backtest.md): each quarter was screened using only
what was known then, and every loan was followed forward.

The flags picked 7.6% of borrowers. Those included **56% of the borrowers that
went on non-accrual within two quarters**. Of the borrowers picked, 11% did.

A low mark predicts trouble by itself, so the other signals are compared with
loans at the same starting mark. The cutoffs were chosen on 2025 and 2026, so I
then ran the same rules, unchanged, on 2023 and 2024:

| Signal: went on non-accrual, against others at the same mark | 2023 to 2024 | 2025 to 2026 |
|---|---|---|
| Any flag other than a low mark | 2.5x | 1.4x |
| Mark fell | 2.7x | 1.4x |
| Marked above other managers | 1.8x | 3.0x |

**The flags held up on years they were not built on.** On those years they picked
6.9% of borrowers, including 55% of the ones that went on non-accrual.

- **Treat the lift as modest.** In filings that add up to their own totals, any
  flag is 1.4x in 2023 to 2024, not 2.5x.
- **A fund marking below the others tends to be early**, in both periods.
- **A fund marking above the others was a weaker signal the second time.** The
  1.8x could be chance, though those marks were still about twice as likely to be
  cut.

Most flagged loans do not go bad, and non-accrual status has not been checked by
hand.

## One loan, five lenders

LogRhythm's first lien loan, due July 2029. I picked it to show the pattern; the
backtest is the evidence. Bold marks the first quarter each lender's mark was
flagged.

| Lender | Sep 2025 | Dec 2025 | Mar 2026 | Jun 2026 | Sep 2026 |
|---|---|---|---|---|---|
| Palmer Square Capital BDC | 96.7 | **86.0** | 78.8 | 78.3 | 77.5 |
| Blue Owl Technology Finance | 96.3 | 95.8 | **85.0** | 77.5 | 73.0 |
| New Mountain Finance | 96.5 | 95.2 | **87.5** | 84.5 | 81.6, non-accrual |
| Bain Capital Specialty Finance | 97.0 | 96.0 | **93.0** | 91.0 | 86.0 |
| Morgan Stanley Direct Lending | 97.3 | 96.0 | **94.0** | 86.8 | 78.8, non-accrual |

Palmer Square moved first, and was flagged in December 2025 while the others
still held the loan near 96. In March 2026 Bain and Morgan Stanley were flagged
for marking well above the others, and both marked it down over the next two
quarters.

## How accurate is the rest?

| What | Result | Checked how |
|---|---|---|
| Borrower names read from free text | 93 of 100 | [Random sample](evaluation/borrower_sample_3.csv), by hand |
| Figures in a flag match the filings | 27 of 30 | [Sample of flags](evaluation/flag_sample_2.csv) from filings that add up, by hand |
| Flag worth asking about | 23 of 30 | Same sample: my judgment, not a credit professional's |
| Agent answers | 74 of 75 | [Made-up holdings](evaluation/scenarios.md) with known answers |

The flag sample was checked before the two newest rules (under 80, and 3 points
above). The agent has not yet been graded on real funds.

## How far back can the data go?

The SEC's data sets start in late 2022. I loaded all but the first to see whether
2023 and 2024 are good enough to test the flags on:

| Quarters | Jan 2023 to Mar 2024 | Apr 2024 to Mar 2025 | Apr 2025 to Sep 2026 |
|---|---|---|---|
| Filings in a quarter | 98 to 135 | 140 to 150 | 162 to 173 |
| Filings that add up to their own total | 44% to 52% | 35% to 39% | 61% to 67% |
| Loans followed into the next quarter | 85% to 89% | 79% to 85% | 80% to 88% |
| Loans with another manager's mark | 24% to 30% | 32% to 36% | 35% to 42% |
| Loans on non-accrual | 1.2% to 1.5% | 1.6% to 1.8% | 2.0% to 2.6% |

They were usable, and served as the fresh test reported above. Read it with these
in mind:

- **Totals that don't add up are mostly extra subtotal lines.** From mid-2023 to
  March 2025, in the typical filing over by more than 10%, the lines with an
  amount owed still matched the fund's total. A few filings are far off for other
  reasons.
- **Fewer loans can be compared.** The signals that set one lender against others
  have less to work with in 2023.
- **Non-accrual may be undercounted in 2023.** The lower share could be real or
  status footnotes the code misses. I have not checked it by hand.
- **Late 2022 is thin.** It has only 31 filings, so it serves only as the starting
  point for early 2023.

The app and the agent show the latest eight quarters. The backtest uses all of
them.

## How it works

```mermaid
flowchart LR
    A[SEC BDC data sets] --> C[Load and clean]
    B[Filing pages] --> C
    C --> D[Match borrowers and loans]
    D --> E[(DuckDB, every quarter)]
    E --> F[Flags, by rules]
    E --> G[Claude agent with lookup tools]
    F --> H[Review app]
    G --> H
```

The flags are plain rules, with no model involved. Claude only answers questions
and explains flags, from figures it looks up in the database.
[How it works](docs/how_it_works.md) describes each rule and its limits.

## Setup

You need Python 3.13+ and [uv](https://docs.astral.sh/uv/). The data is not in
the repository, and takes about 1.8 GB once built.

1. Install:

   ```bash
   uv sync
   ```

2. From the SEC's
   [BDC data sets](https://www.sec.gov/data-research/sec-markets-data/bdc-data-sets)
   page, put the ZIPs into `data/raw/`: the quarterly files from 2023 to 2025 and
   the monthly files since. For the app alone, 2025 onward is enough.

3. Copy `.env.example` to `.env` and set `EDGAR_CONTACT_EMAIL`. The SEC asks
   automated clients for a contact, and it is sent only to www.sec.gov.

4. Download the filing pages, read them, and build the database:

   ```bash
   uv run --env-file .env python -m private_credit.ingest.filings data/raw/*.zip
   ```

   ```bash
   uv run python -m private_credit.ingest.extract data/raw/*.zip
   ```

   ```bash
   uv run python -m private_credit.store.database data/raw/*.zip
   ```

## Use it

The review app shows a fund's flagged loans, each loan's mark beside other
lenders', and a box for questions:

```bash
uv run marimo run apps/review_fund.py
```

Or use the command line, with a fund's CIK (its SEC number):

```bash
uv run python -m private_credit.matching.review 1920145
```

```bash
uv run python -m private_credit.agent.explain 1920145 3
```

```bash
uv run python -m private_credit.agent.chat
```

Only the questions and explanations call Claude. By default they use your own
claude.ai plan through Claude Code (`claude auth login`), for personal use on
your own machine. To bill an API key instead, as anything built for other people
should, put it in `.env` and run with
`PRIVATE_CREDIT_BILLING=api uv run --env-file .env ...`.

## Layout

| Folder under `src/private_credit/` | What it does |
|---|---|
| `ingest/` | Downloads filings and loads the holdings in them |
| `matching/` | Names borrowers, matches loans, flags warning signs |
| `store/` | Builds the database and answers lookups from it |
| `agent/` | Asks Claude about the holdings |
| `evaluation/` | Measures how often the rules and the agent are right |

The marimo screens are in `apps/`, and hand-checked samples and results in
`evaluation/`.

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

## License

[MIT](LICENSE)
