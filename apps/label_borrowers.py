import marimo

__generated_with = "0.26.1"
app = marimo.App(width="medium")


@app.cell
def _():
    from html import escape
    from pathlib import Path

    import marimo as mo

    root = Path(__file__).resolve().parent.parent

    from private_credit.evaluation.labeling import next_blank, read_sample, save_sample, set_answer

    path = Path(str(mo.cli_args().get("file") or root / "evaluation" / "borrower_sample_3.csv"))
    return escape, mo, next_blank, path, read_sample, save_sample, set_answer


@app.cell
def _(mo, next_blank, path, read_sample):
    _sample = read_sample(path)
    get_sample, set_sample = mo.state(_sample)
    get_position, set_position = mo.state(next_blank(_sample) or 0)
    return get_position, get_sample, set_position, set_sample


@app.cell
def _(get_position, get_sample, mo):
    position = get_position()
    row = get_sample().row(position, named=True)
    saved = row["correct"]
    name_box = mo.ui.text(
        value="" if saved.lower() in ("y", "none") else saved,
        placeholder="Correct borrower name",
        debounce=False,
        full_width=True,
    )
    return name_box, position, row, saved


@app.cell
def _(
    get_sample,
    mo,
    name_box,
    next_blank,
    path,
    position,
    save_sample,
    set_answer,
    set_position,
    set_sample,
):
    def answer(text):
        updated = set_answer(get_sample(), position, text)
        save_sample(updated, path)
        set_sample(updated)
        following = next_blank(updated, position)
        if following is not None:
            set_position(following)

    def move(step):
        set_position((position + step) % get_sample().height)

    right = mo.ui.button(
        label="Right",
        kind="success",
        on_click=lambda _: answer("y"),
        keyboard_shortcut="Ctrl-y",
        tooltip="Ctrl+Y",
    )
    none = mo.ui.button(
        label="No borrower",
        kind="warn",
        on_click=lambda _: answer("none"),
        keyboard_shortcut="Ctrl-e",
        tooltip="Ctrl+E",
    )
    fix = mo.ui.button(
        label="Save correct name",
        kind="danger",
        on_click=lambda _: name_box.value.strip() and answer(name_box.value),
    )
    back = mo.ui.button(label="Previous", on_click=lambda _: move(-1))
    skip = mo.ui.button(label="Skip", on_click=lambda _: move(1))
    return back, fix, none, right, skip


@app.cell
def _(back, escape, fix, get_sample, mo, name_box, none, position, right, row, saved, skip):
    _sample = get_sample()
    _done = sum(bool(a) for a in _sample["correct"])
    _extracted = row["extracted"] or "(nothing extracted)"
    _status = f"Saved answer: `{saved}`" if saved else "Not answered yet"

    def _boxed(text):
        # Escaped so label text is never read as markup; wraps long lines.
        return mo.Html(
            f'<div style="white-space: pre-wrap; font-family: monospace">{escape(text)}</div>'
        )

    mo.vstack(
        [
            mo.md(
                f"**{_done} of {_sample.height} checked** · row {position + 1}"
                + (" · all done" if _done == _sample.height else "")
            ),
            mo.md(f"Filer: {row['filer']}"),
            _boxed(row["label"]),
            mo.md("Extracted borrower:"),
            _boxed(_extracted),
            mo.hstack([right, none, back, skip], justify="start"),
            mo.hstack([name_box, fix], widths=[4, 1]),
            mo.md(f"{_status} · [Open filing]({row['filing_url']})"),
        ]
    )
    return


if __name__ == "__main__":
    app.run()
