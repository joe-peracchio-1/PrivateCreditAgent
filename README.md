# Private Credit Agent

A research agent for private credit holdings reported by business development
companies (BDCs). Today the repo only loads the data.

## Data

Download monthly ZIP files from the SEC's
[BDC data sets](https://www.sec.gov/data-research/sec-markets-data/bdc-data-sets)
page into `data/raw/`. The data is not committed.

## Run

No third-party packages are needed (Python 3.13+).

```bash
PYTHONPATH=src python3 -m unittest discover -s tests
PYTHONPATH=src python3 -m private_credit.holdings data/raw/2026_11_bdc.zip
```

## Known limits

- Borrower names are embedded in free-text labels and are not yet extracted.
- One borrower can appear several times in a filing (different loans).
- Non-accrual status is not tagged in the data set.
