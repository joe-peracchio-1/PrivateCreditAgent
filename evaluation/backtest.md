# Do the flags predict trouble?

Run on December 2026 data (quarters 2024Q4 to 2026Q3). Every table:

```bash
uv run python -m private_credit.evaluation.backtest
```

## Method

Each quarter from 2025Q1 is screened with the review's own rules, using nothing
later: 156,008 loan-quarters, 11,584 of them flagged. Each loan is then followed
forward. "Expected" is the rate for loans without the signal at the same starting
mark, because a low mark predicts trouble by itself. Ranges are 95%, resampling
borrowers, since many funds hold the same one.

## Answer

**Yes, modestly. Disagreement between lenders says the most.**

Borrower goes on non-accrual within 2 quarters, against loans at the same mark
by the fund itself:

| Signal | Loans | Happened | Expected | Ratio |
|---|---|---|---|---|
| any flag | 5,233 | 8.8% | 6.5% | 1.3x |
| mark fell more than 3 points | 4,580 | 9.3% | 6.7% | 1.4x |
| marked above other managers | 442 | 10.6% | 3.7% | 2.9x |
| marked below other managers | 424 | 7.5% | 9.0% | 0.8x (could be chance) |

**A fund marking above others tends to be late.** It is about 3 times as likely
to go bad as its own price suggests, more than 4 times among loans still marked
90 or more.

**A fund marking below others tends to be early.** The table above compares it
with other cheap loans, which hides this. Compared with loans at the price the
*others* put on it, the borrower goes on non-accrual 2.3 times as often within 2
quarters (7.5% against 3.3%), and the others mark it 5 or more points lower 1.8
times as often.

Who gives way, in average points:

| Fund marks the loan | Quarters later | Gap at start | Fund moved | Others moved |
|---|---|---|---|---|
| below others | 2 | -11.4 | -0.2 | -4.9 |
| below others | 4 | -12.2 | -1.0 | -8.5 |
| close to others | 2 | 0.0 | -0.8 | -0.7 |
| above others | 2 | +12.6 | -6.3 | -0.9 |
| above others | 4 | +10.8 | -8.8 | -2.9 |

In the first quarter a low mark also rises somewhat (+3.0 while others fall 2.3).

**A falling mark is a real but weaker warning.** It adds nothing among loans
still marked 90 or more.

**A plain price rule finds more non-accruals than the flags do.**

| Rule, one row per borrower and quarter | Share picked | Picked that went bad | Bad ones caught |
|---|---|---|---|
| any flag | 6.2% | 10.6% | 42.5% |
| marked under 90 | 6.3% | 14.3% | 58.9% |
| either | 9.2% | 10.7% | 63.9% |

Most flagged loans do not go bad: about 9 in 10 are still accruing two quarters on.

## What weakens this

- **The history is short.** Two-quarter results rest on five signal quarters,
  four-quarter results on three.
- **It is not steady.** Any flag was 1.5x for 2025 signals and 1.1x for 2026Q1,
  the only 2026 quarter with two later ones. 2025Q1 was 0.8x at one quarter.
- **Loans drop out.** About a quarter are no longer listed on the same terms two
  quarters later (repaid, sold or restructured), so "mark fell further" covers
  only those still there. Non-accrual follows the borrower, so it survives a
  restructuring the fund keeps.
- **Non-accrual is read from footnotes**, and has not been checked by hand for
  this test.
- **Some matches are wrong.** An STG Distribution loan was compared with a
  "Third Out" tranche, which ranking does not yet recognise.

## Possible changes, not made

The review's rules are unchanged. The cutoffs below were looked at on all the
data, so choose on 2025 quarters and confirm on 2026 before believing a gain.

- Add a price rule. Marking under 90 picks many loans the flags miss, but
  raises the number of borrowers picked by about half.
- Try 3 points instead of 5 for "above other managers" (3.2x on 829 loans
  against 2.9x on 442).
- Keep 3 points for a fall: from 1 to 10 points the ratio barely moves.
- Rank "third out" tranches separately (9 lines at 6 borrowers in 2026Q3).
