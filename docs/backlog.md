# Open items

What is known to be missing or unproven. Remove a line when it is done.

## Proving the agent is useful

- [ ] Test the flags against history: of the loans flagged in an earlier
      quarter, how many later went on non-accrual or fell further? The 3 and 5
      point cutoffs are guesses until then.
- [ ] Grade the agent on real funds. So far it is tested on made-up, tidy data.
- [ ] Add harder scenarios: messy names, missing due dates, conflicting terms.
- [ ] Decide whether calling a non-accrual loan "a warning sign" counts as an
      unasked verdict. It is the only scenario still missing.

## New tools for the agent

- [ ] Scenario 15 (a whole industry falls), which needs industry data.
- [ ] "Cash plus PIK" still hedges about half the time on whether it is one loan.

## Data quality

- [ ] Some filing lines state a value far above the amount owed (MerchantWise,
      June 2026). They now get no mark; the cause is not diagnosed.
- [ ] Subtotal and heading rows before mid-2025 make many filings not add up.
- [ ] Purchase dates (`acquired`) are not checked against filings or used.
- [ ] Loans bought far below the amount owed get no mark.
- [ ] Some filers write a spread as a percent (5.0 for 0.05). History allows
      for it; matching against other lenders does not yet.
- [ ] A few filings put a rate in the due date field.
- [ ] Amendment links are not checked against filings. Some may join two
      different loans, such as one repaid and a new one made.
- [ ] Joint venture schedules are not understood.
- [ ] The list of sister funds under one manager is made by hand.

## Further out

- [ ] Industry, read from filing table headings, to separate a company's
      trouble from its industry's.
- [ ] Which managers mark a falling loan down first.
- [ ] Wider economic data alongside industry trends.
- [ ] Let others use the database.

## Reading filings

- [ ] Give the agent a read-only tool that searches a saved filing and returns
      passages and footnote definitions. By hand this settled a suspected
      restructuring, unfunded commitments and which subsidiaries are combined.
