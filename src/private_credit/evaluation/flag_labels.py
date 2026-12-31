"""Read and save hand-checked answers in a flag sample CSV."""

from pathlib import Path

import polars as pl

QUESTIONS = ("numbers_right", "comparison_right", "worth_a_look")


def read_flags(path: str | Path) -> pl.DataFrame:
    return pl.read_csv(path, infer_schema=False).with_columns(pl.all().fill_null(""))


def asked(row: dict) -> tuple[str, ...]:
    """The questions a row needs: there is no comparison to judge without other lenders."""
    return tuple(q for q in QUESTIONS if q != "comparison_right" or row.get("lenders"))


def is_done(row: dict) -> bool:
    return all(row[q] for q in asked(row))


def set_answers(sample: pl.DataFrame, position: int, answers: dict) -> pl.DataFrame:
    for column, answer in answers.items():
        values = sample[column].to_list()
        values[position] = (answer or "").strip()
        sample = sample.with_columns(pl.Series(column, values, dtype=pl.String))
    return sample


def next_open(sample: pl.DataFrame, after: int = -1) -> int | None:
    """Return the next row with a question left, wrapping to the start."""
    rows = sample.to_dicts()
    for step in range(1, len(rows) + 1):
        position = (after + step) % len(rows)
        if not is_done(rows[position]):
            return position
    return None
