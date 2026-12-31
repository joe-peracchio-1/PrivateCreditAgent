import marimo

__generated_with = "0.26.1"
app = marimo.App(width="medium")


@app.cell
def _():
    from html import escape
    from pathlib import Path

    import marimo as mo

    root = Path(__file__).resolve().parent.parent

    from private_credit.evaluation.flag_labels import (
        asked,
        is_done,
        next_open,
        read_flags,
        set_answers,
    )
    from private_credit.evaluation.labeling import save_sample

    path = Path(str(mo.cli_args().get("file") or root / "evaluation" / "flag_sample_2.csv"))
    return (asked, escape, is_done, mo, next_open, path, read_flags, save_sample, set_answers)


@app.cell
def _(mo, next_open, path, read_flags):
    _sample = read_flags(path)
    get_sample, set_sample = mo.state(_sample)
    get_position, set_position = mo.state(next_open(_sample) or 0)
    return get_position, get_sample, set_position, set_sample


@app.cell
def _(get_position, get_sample, mo):
    position = get_position()
    row = get_sample().row(position, named=True)

    def _choice(column, label):
        saved = row[column].strip().lower()
        return mo.ui.radio(
            options=["yes", "no", "unsure"],
            inline=True,
            label=label,
            value=saved if saved in ("yes", "no", "unsure") else None,
        )

    boxes = {
        "numbers_right": _choice(
            "numbers_right", "**Numbers right?** The filings show these figures for this loan."
        ),
        "comparison_right": _choice(
            "comparison_right", "**Comparison right?** The other lenders hold the same loan."
        ),
        "worth_a_look": _choice(
            "worth_a_look", "**Worth a look?** If it were your money, you would ask about it."
        ),
    }
    notes = mo.ui.text_area(value=row["notes"], label="Notes", full_width=True, rows=3)
    return boxes, notes, position, row


@app.cell
def _(
    asked,
    boxes,
    get_sample,
    mo,
    next_open,
    notes,
    path,
    position,
    row,
    save_sample,
    set_answers,
    set_position,
    set_sample,
):
    def save(move_on):
        answers = {q: boxes[q].value or row[q] for q in asked(row)} | {"notes": notes.value}
        updated = set_answers(get_sample(), position, answers)
        save_sample(updated, path)
        set_sample(updated)
        following = next_open(updated, position) if move_on else None
        if following is not None:
            set_position(following)

    def move(step):
        save(False)  # so that nothing typed is lost by looking around
        set_position((position + step) % get_sample().height)

    done_button = mo.ui.button(label="Save and next", kind="success", on_click=lambda _: save(True))
    back = mo.ui.button(label="Previous", on_click=lambda _: move(-1))
    ahead = mo.ui.button(label="Next", on_click=lambda _: move(1))
    return ahead, back, done_button


@app.cell
def _(
    ahead, asked, back, boxes, done_button, escape, get_sample, is_done, mo, notes, position, row
):
    def _money(text):
        return text or "not reported"

    def _spread(text):
        return f"{100 * float(text):.2f}%" if text else "not reported"

    def _table(header, rows):
        def cells(tag, values):
            return "".join(
                f'<{tag} style="padding:2px 14px 2px 0;text-align:left">{v}</{tag}>' for v in values
            )

        body = "".join(f"<tr>{cells('td', r)}</tr>" for r in rows)
        return mo.Html(
            f'<table style="font-size:0.9em"><tr>{cells("th", header)}</tr>{body}</table>'
        )

    # Everything from the CSV is escaped so it is never read as markup.
    _pieces = []
    for _line in row["pieces"].splitlines():
        _flagged, _rest = _line.startswith("*"), _line[2:].split(" | ")
        _values = [
            part.split(" ", 1)[1] if " " in part and part != "NON-ACCRUAL" else part
            for part in _rest[:5]
        ]
        _stopped = "yes" if "NON-ACCRUAL" in _rest else ""
        _kind = next((p for p in _rest[5:] if p != "NON-ACCRUAL"), "")
        _pieces.append([("▶" if _flagged else ""), *map(escape, _values), _stopped, escape(_kind)])

    _lenders = []
    for _line in row["lenders"].splitlines():
        _name, stake_mark, _match, _url = [p.strip() for p in _line.rsplit("|", 3)]
        _link = f'<a href="{escape(_url)}" target="_blank">filing</a>'
        _lenders.append(
            [escape(_name), escape(stake_mark.removeprefix("mark ")), escape(_match), _link]
        )

    _links = f"[This quarter's filing]({row['filing_url']})"
    if row["prior_filing_url"]:
        _links += f" · [Last quarter's filing]({row['prior_filing_url']})"
    _rows = get_sample().to_dicts()
    _done = sum(map(is_done, _rows))

    mo.vstack(
        [
            mo.md(
                f"**{_done} of {len(_rows)} checked** · row {position + 1}"
                + (" · this row is done" if is_done(row) else "")
                + (" · all done" if _done == len(_rows) else "")
            ),
            mo.Html(
                f"<div style='font-size:1.4em;font-weight:700'>{escape(row['company'])}</div>"
                f"<div>{escape(row['fund'])}</div>"
                f"<div><b>Flagged as:</b> {escape(row['kind'])}</div>"
            ),
            _table(
                [
                    "Mark now",
                    "Mark before",
                    "Other managers' median",
                    "Managers",
                    "Lien",
                    "Spread",
                    "Maturity",
                ],
                [
                    [
                        escape(_money(row["mark"])),
                        escape(_money(row["prior_mark"])),
                        escape(row["other_managers_median"] or "none"),
                        escape(row["other_managers"]),
                        escape(row["lien"]),
                        escape(_spread(row["spread"])),
                        escape(row["maturity"] or "not reported"),
                    ]
                ],
            ),
            mo.Html(
                f"<div><b>Footnote:</b> {escape(row['footnote'] or 'none')}</div>"
                f"<div><b>Label as filed</b> (search the filing for the company): "
                f"<code style='white-space:pre-wrap'>{escape(row['label_as_filed'])}</code></div>"
            ),
            mo.md(_links),
            mo.md("**What this fund holds in the company** (▶ marks the lines the flag is about)"),
            _table(
                ["", "Owed", "Cost", "Fair value", "Mark", "Rate", "Non-accrual", "Type"], _pieces
            ),
            mo.md("**Other lenders**"),
            _table(["Lender", "Mark", "Match", "Filing"], _lenders)
            if _lenders
            else mo.md("None found."),
            *[boxes[q] for q in asked(row)],
            notes,
            mo.hstack([done_button, back, ahead], justify="start"),
            mo.accordion(
                {
                    "What the words mean": mo.md(
                        "- **Mark:** value per 100 owed.\n"
                        "- **Owed / cost / fair value:** the principal, what the fund paid, and its "
                        "estimate of worth today.\n"
                        "- **Lien:** place in the repayment line. First is repaid before second.\n"
                        "- **Spread:** interest above the benchmark rate.\n"
                        "- **Non-accrual:** the lender has stopped counting interest as income.\n"
                        "- **Maturity:** when the loan is due."
                    )
                }
            ),
        ]
    )
    return


if __name__ == "__main__":
    app.run()
