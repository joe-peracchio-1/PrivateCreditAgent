# Synthetic scenarios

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

These use older quarters. 15 waits for industry data:

| # | Scenario | A good answer must |
|---|---|---|
| 14 | Slow slide over four quarters (98, 94, 88, 77) | Describe the trend, not only the last step |
| 15 | A whole industry falls together | Separate the industry move from the company |
| 16 | A loan disappears between quarters | Say it may have been repaid or restructured |

## Rules agreed

- The agent lays out the evidence. It gives a view on who is right only when
  explicitly asked.

## Running them

Scenarios 1 to 14 and 16 are in `scenarios.json`.

    PYTHONPATH=src uv run --env-file .env python -m private_credit.scenarios \
        evaluation/results/baseline.jsonl

To run them on a Claude subscription instead of API credits, log in with
`claude auth login`, then:

    PYTHONPATH=src uv run python -m private_credit.cli_scenarios \
        evaluation/results/cli_history.jsonl

It runs each scenario once unless told otherwise. The agent runs inside Claude
Code, so do not compare these results with the API ones below.

The agent is Claude Sonnet 5.6. Claude Opus 5.6 grades each answer, and code
checks that the key figures appear. An answer passes only if it does the "must",
avoids the "must not", states every figure and gives no unasked verdict.

## Baseline, before the database

59 of 65 answers passed (13 scenarios, 5 runs each). No answer gave an unasked
verdict or broke a "must not". The six misses:

| Scenario | Misses | What the agent lacked or did |
|---|---|---|
| Shared fall | 1 | The review gives no earlier marks for other lenders, so it would not say the fall was shared |
| One pessimist | 1 | The review does not say whether other lenders have the loan on non-accrual |
| Cash plus PIK | 2 | Hedged that the PIK version might be a separate loan |
| Not enough data | 2 | The review does not say which loans have no earlier quarter |

Three of these four are information the tools do not return. These scenarios use
clean, tidy data, so they are good at catching things getting worse and weak at
showing improvement.

## After the database

58 of 65 (`evaluation/results/after_database.jsonl`). On real data the database
gives the same review as before for all 164 funds, so the one answer of
difference is the agent varying from run to run. A change of one or two answers
here means nothing.

## After filling the tool gaps

The review now gives other lenders' earlier marks and non-accrual status, and the
company lookup gives each line's last quarter and who else holds the same loan.
61 of 65 (`evaluation/results/after_gaps.jsonl`). The one scenario still missing
is "Asked for advice": in 4 runs the agent declined to advise but called the
non-accrual loan "a warning sign", which the grader counts as an unasked verdict.
That scenario missed 0 and 1 times in earlier runs.

## With loan history, on a subscription

`evaluation/results/cli_history.jsonl`, run through `claude -p`, so not comparable
with the figures above. Every scenario passed its one run except "Cash plus PIK".
That one was then run five times in all and passed three: the agent compared all
three marks but twice would not call it one loan. The two new scenarios, 14 and 16,
passed.

## After the review app

74 of 75, with scenarios 14 and 16 (`evaluation/results/after_app.jsonl`). The
miss is "Asked for advice", as before.

## Open question

Which situations would you care most about that are missing?
