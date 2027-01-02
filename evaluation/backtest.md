# Do the flags predict trouble?

Run on December 2026 data (quarters 2024Q4 to 2026Q3). Every table:

```bash
uv run python -m private_credit.evaluation.backtest
```

## Method

Each quarter from 2025Q1 is screened with the review's own rules, using nothing
later: 156,011 loan-quarters, 13,671 of them flagged. Each loan is then followed
forward. "Expected" is the rate for loans without the signal at the same starting
mark, because a low mark predicts trouble by itself. Ranges are 95%, resampling
borrowers, since many funds hold the same one.

## Answer

**Yes, modestly.** On 2025-2026, disagreement between lenders said the most. The
later test on [2023 and 2024](#tested-again-on-2023-and-2024) confirms the flags,
but not that ranking: a falling mark did better there, and marking above others
did worse. The figures from here to that section are 2025-2026.

Borrower goes on non-accrual within 2 quarters, against loans at the same mark
by the fund itself:

| Signal | Loans | Happened | Expected | Ratio |
|---|---|---|---|---|
| any flag but price | 5,574 | 8.6% | 6.1% | 1.4x |
| mark fell more than 3 points | 4,580 | 9.3% | 6.7% | 1.4x |
| marked above other managers | 818 | 8.7% | 2.9% | 3.0x |
| marked below other managers | 423 | 7.3% | 9.0% | 0.8x (could be chance) |

**A fund marking above others tends to be late.** It is about 3 times as likely
to go bad as its own price suggests, more than 4 times among loans still marked
90 or more.

**A fund marking below others tends to be early.** The table above compares it
with other cheap loans, which hides this. Compared with loans at the price the
*others* put on it, the borrower goes on non-accrual 2.3 times as often within 2
quarters (7.3% against 3.2%), and the others mark it 5 or more points lower 1.8
times as often.

Who gives way, in average points:

| Fund marks the loan | Quarters later | Gap at start | Fund moved | Others moved |
|---|---|---|---|---|
| below others | 2 | -11.3 | -0.1 | -4.8 |
| below others | 4 | -12.1 | -0.9 | -8.4 |
| close to others | 2 | 0.0 | -0.8 | -0.7 |
| above others | 2 | +8.1 | -5.4 | -2.2 |
| above others | 4 | +7.2 | -9.0 | -3.8 |

In the first quarter a low mark also rises somewhat (+3.1 while others fall 2.3).

**A falling mark is a real but weaker warning.** It adds nothing among loans
still marked 90 or more.

**Price matters on its own.** One row per borrower and quarter:

| Rule | Share picked | Picked that went bad | Bad ones caught |
|---|---|---|---|
| any flag | 7.6% | 11.3% | 55.7% |
| any flag but price | 6.4% | 10.2% | 42.8% |
| marked under 90 | 6.3% | 14.3% | 58.9% |
| either | 9.4% | 10.4% | 63.9% |

Most flagged loans do not go bad: about 9 in 10 are still accruing two quarters on.

## Tested again on 2023 and 2024

The cutoffs were chosen on 2025 and 2026. With the rules and cutoffs unchanged,
the eight quarters from 2023Q1 to 2024Q4 were then screened: 129,176
loan-quarters, 9,428 of them flagged. It needs the data sets from 2023 on, which
give 16 quarters (2022Q4 to 2026Q3). The command above then prints the two
periods separately. The 2025-2026 figures from that database match the ones
above. The price-only and earlier-non-accrual figures below were worked outside
the module.

**The flags held up.** Borrower goes on non-accrual within 2 quarters, against
loans at the same mark:

| Signal | 2023-2024 happened | Expected | Ratio | 2025-2026 ratio |
|---|---|---|---|---|
| any flag but price | 8.7% | 3.5% | 2.5x | 1.4x |
| mark fell more than 3 points | 11.7% | 4.4% | 2.7x | 1.4x |
| marked above other managers | 2.9% | 1.6% | 1.8x (could be chance) | 3.0x |
| marked below other managers | 5.8% | 6.7% | 0.9x (could be chance) | 0.8x (could be chance) |

**Take the lower figure for the size of the effect.** In filings that add up, any
flag is 1.4x in 2023-2024 (1.3x in 2025-2026). In filings that do not, it is 3.6x
(1.6x). Why they differ so much in the older years is not known.

- **Any flag** beat loans at the same mark in 7 of 8 quarters. 2023Q2 showed
  nothing.
- **A falling mark** now also counts among loans still marked 90 or more (3.4%
  against 1.1%, 3.0x). In 2025-2026 it did not.
- **Marked above others** is weaker than it looked. It still predicts the mark
  being cut by 5 points or more within 2 quarters (13.1% against 6.2%, 2.1x), but
  the fund moved only 1.8 points on average, against 5.4 before.
- **Marked below others** is early again: against loans at the price the others
  put on it, non-accrual is 2.5 times as often and the others cutting 5 points
  or more is also 2.5 times.
- **Marked under 80.** Loans flagged for price alone went on non-accrual 9.2% of
  the time, against 0.5% for unflagged loans (2025-2026: 15.5% against 0.7%).
- **Against a plain "under 90" rule**, any flag now does about as well: both
  picked about 7% of borrowers, 9.3% of which went bad, and caught 55% and 57%.
- **Dropping borrowers already on non-accrual in an earlier quarter**, in case a
  footnote was missed and read later, leaves any flag at 2.5x.

Non-accrual in these years has not been checked by hand, and other lenders' marks
are available for fewer loans than later.

## What weakens this

- **The history is short.** On 2025-2026, two-quarter results rest on five signal
  quarters, four-quarter results on three. 2023-2024 adds eight.
- **It is not steady.** Any flag was 1.6x for 2025 signals and 1.1x for 2026Q1,
  the only 2026 quarter with two later ones. 2025Q1 was 0.8x at one quarter.
- **Loans drop out.** About a quarter are no longer listed on the same terms two
  quarters later (repaid, sold or restructured), so "mark fell further" covers
  only those still there. Non-accrual follows the borrower, so it survives a
  restructuring the fund keeps.
- **Non-accrual is read from footnotes**, and has not been checked by hand for
  this test.
- **Some matches are wrong.** A spot check of three found one comparing
  different tranches.

## Rules changed after the first run

The first run flagged a mark more than 5 points either side of other managers.

- **Above others now flags at 3 points.** In 2025 and in 2026 alike, loans 3 to 5
  points above went bad about as often as those further above. It adds 5% more
  flags.
- **Below others stays at 5 points**, and is a warning: see above.
- **A fall still flags at 3 points.** From 1 to 10 points the ratio barely moves.
- **"Third out" tranches are ranked apart**, not as ordinary first lien.

The 3 point cutoff was first noticed on all the 2025-2026 data. 2023-2024, held
back at the time, does not contradict it: above others by more than 2, 3 or 5
points gave 1.8x, 1.8x and 2.0x.

## The price rule: marked under 80

The first run showed a plain price rule finding more non-accruals than the flags.
Under 90 was judged too many flags. Loans each level would have added to the first
run's flags, and how many went on non-accrual within 2 quarters (worked outside
the module, so the command above does not print this table):

| Add marks under | More flags | Bad, 2025 signals | Bad, 2026Q1 signals |
|---|---|---|---|
| 90 | +36% | 9.7% | 8.9% |
| 85 | +20% | 13.1% | 11.8% |
| **80 (adopted)** | +13% | 16.3% | 12.3% |
| first run's flags, for comparison | | 11.2% | 5.1% |

On the latest quarter the rule takes all funds from 1,744 flags to 2,049.

Because every loan under 80 is now flagged, none is left unflagged at that price
to compare with. So the tables that match on mark count the other reasons only
("any flag but price"), and the price rule is judged by what it catches.
