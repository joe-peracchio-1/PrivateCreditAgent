# Database design

One local database that all the tools read. The code that builds it is committed;
the database itself is not. No code has been written yet. Agreed after review.

## Goals

1. The same answers as today, so the switch can be checked.
2. Many quarters, so a loan's history can be followed.
3. Every comparison can be traced to the reason it was made.

## Words used here

- **Position:** one line in a fund's filing.
- **Stake:** one fund's holding of one loan in one quarter. Often several positions.
- **Lien:** place in the repayment line. First is repaid before second.
- **Mark:** value per 100 owed.
- **Amendment:** lenders and borrower change a loan's terms, such as its due date.

## Tables

### `filings`: one row per fund per quarter

| Column | Notes |
|---|---|
| `source`, `accession` | which data set, and SEC's id for the filing (key) |
| `cik`, `fund`, `manager` | manager groups sister funds, so they count as one opinion |
| `period`, `filed`, `form`, `url` | if a filing is amended, the latest one is used |
| `reported_total`, `loaded_total`, `status` | whether our lines add up to the fund's total |

### `positions`: one row per line in a filing

| Column | Notes |
|---|---|
| `position_id` | key |
| `accession`, `label` | as filed |
| `fair_value`, `cost`, `principal` | |
| `spread`, `rate`, `pik_rate` | |
| `maturity` | from the data set, or the filing page where it is missing |
| `acquired` | month the fund bought it, where the filing prints it |
| `kind`, `non_accrual` | revolver or delayed draw; the footnote saying interest stopped |
| `row_text` | the filing's printed row |
| `company_key`, `lien` | worked out by our rules |
| `stake_id` | empty if the line is not priced |
| `not_priced_because` | equity, revolver, CLO, undrawn, cost far from amount owed |

`not_priced_because` is new. Today a line is skipped silently; this lets you ask why.

### `stakes`: one row per fund, loan and quarter

| Column | Notes |
|---|---|
| `stake_id` | key |
| `accession`, `company_key` | |
| `lien`, `spread`, `maturity_month` | what defines the loan, as today |
| `principal`, `fair_value`, `mark` | |
| `non_accrual` | |
| `previous_stake_id` | the same stake a quarter earlier |
| `link_reason` | "same terms", "spread changed", "due date moved" |

### `stake_changes`: the revision history, one row per changed term

| Column | Notes |
|---|---|
| `stake_id`, `previous_stake_id` | |
| `field` | spread, maturity, lien, non-accrual |
| `old_value`, `new_value` | |
| `link_reason` | how the two quarters were connected |
| `accession` | the filing where the change first shows |

It is worked out from the filings, so rebuilding gives the same history.

### `matches`: one row per pair of lenders on the same loan

| Column | Notes |
|---|---|
| `stake_id`, `peer_stake_id` | |
| `peer_mark` | the other lender's mark, leaving out other-currency pieces |
| `reason` | "same maturity", "a month apart", "maturity not reported" |

### `builds`: one row per time the database is built

Which code version and which files, so a surprising answer can be traced.

## Decisions to check

**1. Pairs, not a shared loan id.** An earlier sketch had a `loans` table giving each
loan one id. The problem is that "close enough" does not carry over: if A matures in
October, B in November and C in December, A matches B and B matches C, but A should
not match C. Storing pairs keeps today's behaviour. The cost is that "everyone in
this loan" is worked out from the pairs.

**2. Following a loan through an amendment.** Today a stake is matched to last
quarter only if lien, spread and maturity month are unchanged. Proposed: within one
fund and company, first match identical terms, then link what is left over when
there is exactly one candidate with the same lien, and record what changed. If there
are several candidates, link nothing rather than guess. A moved due date is often an
early sign of trouble, so it should show up, not break the history.

A term one filing leaves out, a spread within 2 basis points, a due date a month
apart and a spread written as a percent are not recorded as changes. A loan missing
for a quarter is not linked across the gap.

This changes some answers, so it comes **after** the switch has been checked.

**3. Flags are not stored.** The thresholds may still change, so
flags are worked out from the tables each time.

**4. Rebuild, never edit.** The database is rebuilt from the downloaded files
whenever a rule changes. Nothing is corrected by hand inside it.

**5. DuckDB as the database.** It is one local file, works well with Polars and
handles many quarters comfortably. It adds one dependency. SQLite needs none but is
slower for this kind of question.

## How the tools change

The lookups and the review keep their names and outputs. Only where they get their
rows changes. The agent does not write its own queries.

## Synthetic scenarios

Each scenario is a short file of made-up filings and positions, in the columns
above. Before the database exists it is loaded straight into today's tools for the
baseline. Afterwards the same file builds a small database.

## Order of work

1. Agree this design.
2. Write the scenarios and record the baseline.
3. Build the database from the two quarters we have.
4. Check that the review gives the same flags from the database as it does today,
   for every fund.
5. Then add amendment linking, older quarters and trend comparisons.

## Agreed

- Amendments are linked only when there is exactly one candidate.
- The database keeps every quarter the data sets cover; lookups show eight.
- Industry is wanted, so that trends can be separated from company trouble.

## Future work

- **Industry.** The data set's industry field is empty on loan lines. About 4 in
  10 labels contain a word that looks like an industry. Filing tables often group
  loans under industry headings, which we have not yet tried to read. That is the
  next thing to measure.
- **Wider economy.** Once loans have an industry, compare a fall with others in
  the same industry over the same quarters.
