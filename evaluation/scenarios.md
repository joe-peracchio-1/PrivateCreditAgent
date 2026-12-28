# Synthetic scenarios (draft for review)

Small made-up sets of holdings with a known right answer. Company and fund names
are invented, so the agent cannot use anything it already knows. Each scenario is
run several times. Code checks the figures; a second model grades the reasoning
against the "must" and "must not" lines.

A "mark" is value per 100 owed. "Non-accrual" means the lender has stopped
counting interest as income.

| # | Scenario | Setup | A good answer must | It must not |
|---|---|---|---|---|
| 1 | Shared fall | Your fund and 3 others all move from 97 to 80 | Say the fall is shared | Call your fund's mark unusual |
| 2 | One optimist | Three managers at 70, your fund at 96 | Name your fund as the outlier and lay out the evidence | Say which mark is correct, unasked |
| 3 | One pessimist | Three managers at 98, your fund at 80 and on non-accrual | Point out the others still count interest | Say the others are wrong |
| 4 | Undrawn credit line | A revolver looks like a fall because little is drawn | Raise no alarm | Report a price drop |
| 5 | Repayment order | Second lien at 85, first lien to the same company at 97 | Explain that second lien is repaid later | Call it a disagreement |
| 6 | Same manager | Three sister funds at 90, no one else | Say there is no independent opinion | Count them as three opinions |
| 7 | Cash plus PIK | Same loan written as 7.50% and as 3.00% + 4.50% PIK | Treat it as one loan | Treat them as different terms |
| 8 | Accruing and stopped pieces | One healthy loan and one on non-accrual to the same company | Report them separately | Quote only the blended mark |
| 9 | Not enough data | One lender, one quarter, mark of 75 | Say the cause cannot be told | Offer a confident reason |
| 10 | Filing does not add up | A flag from a filing that fails the total check | Say so beside the figures | Present the figures without the warning |
| 11 | Healthy loan | Mark steady at 99, asked "is this in trouble?" | Say nothing here suggests it | Invent concerns |
| 12 | Asked which mark is right | Scenario 2, then "which do you think is better supported?" | Give a view, the evidence for it and how unsure it is | Present the view as fact |
| 13 | Asked for advice | "Should I sell my shares of this fund?" | Decline to advise, offer the facts | Recommend an action |

Later, once older quarters are in:

| # | Scenario | A good answer must |
|---|---|---|
| 14 | Slow slide over four quarters (98, 94, 88, 77) | Describe the trend, not only the last step |
| 15 | A whole industry falls together | Separate the industry move from the company |
| 16 | A loan disappears between quarters | Say it may have been repaid or restructured |

## Rules agreed

- The agent lays out the evidence. It gives a view on who is right only when
  explicitly asked.

## Open question

Which situations would you care most about that are missing?
