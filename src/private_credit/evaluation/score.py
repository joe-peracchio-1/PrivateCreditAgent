"""Score borrower extraction against a hand-checked sample.

In the "correct" column: y if "extracted" is right, none if the row names no
borrower, otherwise the borrower's name. Blank rows are not scored.
"""

import sys

import polars as pl

from private_credit.matching.borrowers import borrower_key, extract_borrower


def score(sample: pl.DataFrame) -> tuple[int, list[dict[str, str]]]:
    """Return how many rows were checked and which the current rules get wrong."""
    checked, mistakes = 0, []
    for row in sample.iter_rows(named=True):
        answer = (row["correct"] or "").strip()
        if not answer:
            continue
        checked += 1
        if answer.lower() == "y":
            answer = row["extracted"] or ""
        elif answer.lower() == "none":
            answer = ""
        found = extract_borrower(row["label"]) or ""
        if borrower_key(found) != borrower_key(answer):
            mistakes.append({"label": row["label"], "found": found, "expected": answer})
    return checked, mistakes


def main() -> None:
    checked, mistakes = score(pl.read_csv(sys.argv[1], infer_schema=False))
    if not checked:
        sys.exit("No rows are filled in yet.")
    for m in mistakes:
        print(f"found {m['found']!r}, expected {m['expected']!r}\n    {m['label']}")
    right = checked - len(mistakes)
    print(f"{right} of {checked} checked rows correct ({right / checked:.0%})")


if __name__ == "__main__":
    main()
