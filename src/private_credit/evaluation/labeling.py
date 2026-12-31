"""Read and save hand-checked answers in a sample CSV."""

import os
from pathlib import Path

import polars as pl


def read_sample(path: str | Path) -> pl.DataFrame:
    return pl.read_csv(path, infer_schema=False).with_columns(pl.col("correct").fill_null(""))


def set_answer(sample: pl.DataFrame, position: int, answer: str) -> pl.DataFrame:
    answers = sample["correct"].to_list()
    answers[position] = answer.strip()
    return sample.with_columns(pl.Series("correct", answers, dtype=pl.String))


def next_blank(sample: pl.DataFrame, after: int = -1) -> int | None:
    """Return the next unanswered row after a position, wrapping to the start."""
    answers = sample["correct"].to_list()
    for step in range(1, len(answers) + 1):
        position = (after + step) % len(answers)
        if not answers[position]:
            return position
    return None


def save_sample(sample: pl.DataFrame, path: str | Path) -> None:
    """Write through a temporary file so a crash cannot lose earlier answers."""
    temporary = Path(f"{path}.tmp")
    sample.write_csv(temporary, include_bom=True)
    os.replace(temporary, path)
