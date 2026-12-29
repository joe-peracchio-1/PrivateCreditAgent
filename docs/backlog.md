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

- [ ] Show a loan's mark and non-accrual status over all eight quarters.
- [ ] Follow a loan whose terms changed, and record the change (`stake_changes`
      in `database_design.md`).
- [ ] Scenarios 14 to 16, which need history.

## Data quality

- [ ] Subtotal and heading rows before mid-2025 make many filings not add up.
- [ ] Purchase dates (`acquired`) are not checked against filings or used.
- [ ] Loans bought far below the amount owed get no mark.
- [ ] Joint venture schedules are not understood.
- [ ] The list of sister funds under one manager is made by hand.

## Further out

- [ ] Industry, read from filing table headings, to separate a company's
      trouble from its industry's.
- [ ] Which managers mark a falling loan down first.
- [ ] Wider economic data alongside industry trends.
- [ ] Let others use the database.
