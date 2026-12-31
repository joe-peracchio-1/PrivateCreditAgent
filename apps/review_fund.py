import marimo

__generated_with = "0.26.1"
app = marimo.App(width="medium", app_title="Private credit fund review")


@app.cell
def _():
    from html import escape
    from pathlib import Path

    import altair as alt
    import marimo as mo

    root = Path(__file__).resolve().parent.parent

    from private_credit.agent.chat import ask, build_tools, connect
    from private_credit.agent.explain import request
    from private_credit.app_data import (
        fund_choices,
        history_rows,
        loan_view,
        mark_points,
        question_about,
    )
    from private_credit.matching.review import review
    from private_credit.store.database import open_quarters

    current, prior = open_quarters(root / "data" / "private_credit.duckdb")
    return (
        alt,
        ask,
        build_tools,
        connect,
        current,
        escape,
        fund_choices,
        history_rows,
        loan_view,
        mark_points,
        mo,
        prior,
        question_about,
        request,
        review,
    )


@app.cell
def _(current, fund_choices, mo):
    choices = fund_choices(current)
    fund_picker = mo.ui.dropdown(options=choices, label="Fund", searchable=True, full_width=True)
    mo.vstack(
        [
            mo.md(
                "# Fund review\nWarning signs in one lender's loans. These are leads "
                "to check, not conclusions, and not investment advice."
            ),
            fund_picker,
        ]
    )
    return (fund_picker,)


@app.cell
def _(current, fund_picker, mo, prior, review):
    mo.stop(fund_picker.value is None, mo.md("Pick a fund to start."))
    cik = fund_picker.value
    result = review(current, prior, cik)

    def _number(value):
        return "" if value is None else f"{value:g}"

    flags_table = mo.ui.table(
        [
            {
                "#": i,
                "Company": f["company"],
                "Why flagged": ", ".join(f["reasons"]),
                "Mark now": _number(f["mark"]),
                "Before": _number(f["prior_mark"]),
                "Others": _number(f["peer_median"]),
                "Fair value ($m)": round(f["fair_value"] / 1e6, 1),
            }
            for i, f in enumerate(result["flags"], 1)
        ],
        selection="single",
        pagination=True,
        page_size=10,
        show_column_summaries=False,
        show_data_types=False,
        show_download=False,
    )

    _check = result["filing_check"]
    mo.vstack(
        [
            mo.md(
                f"**{len(result['flags'])} flags** from {result['loans_screened']} loans, "
                f"quarter ended {result['period']}. Filing check: **{_check}**."
            ),
            mo.callout(
                mo.md(
                    "The positions loaded from this filing do not add up to the fund's "
                    "own total, or it reports none. Treat sums with care."
                ),
                kind="warn",
            )
            if _check != "reconciles"
            else mo.md(""),
            mo.md(
                "A **mark** is what the lender says the loan is worth per 100 owed. "
                "Click a row for its history."
            ),
            flags_table,
        ]
    )
    return cik, flags_table, result


@app.cell
def _(cik, current, flags_table, loan_view, mo, result):
    mo.stop(not result["flags"], mo.md("Nothing flagged for this fund."))
    mo.stop(not len(flags_table.value), mo.md("Select a loan above."))
    flag = result["flags"][flags_table.value[0]["#"] - 1]
    view = loan_view(current, cik, flag)
    return flag, view


@app.cell
def _(alt, escape, flag, history_rows, mark_points, mo, result, view):
    _fund = result["name"]
    _points = alt.Data(values=mark_points(_fund, view))
    # Every quarter gets a place, including any with no mark at all.
    _all = [q["quarter"] for q in view["quarters"]]
    _x = alt.X("quarter:O", title=None, scale=alt.Scale(domain=_all), axis=alt.Axis(labelAngle=0))
    _y = alt.Y("mark:Q", title="Mark (value per 100 owed)", scale=alt.Scale(zero=False))
    _color = alt.Color(
        "who:N",
        title=None,
        legend=alt.Legend(orient="top"),
        scale=alt.Scale(domain=["This fund", "Other lenders"], range=["#2a78d6", "#a3a29a"]),
    )
    _base = (
        alt.Chart(_points)
        .transform_calculate(who="datum.this_fund ? 'This fund' : 'Other lenders'")
        .encode(
            x=_x,
            y=_y,
            color=_color,
            detail="run:N",
            tooltip=[
                alt.Tooltip("lender:N", title="Lender"),
                alt.Tooltip("quarter:O", title="Quarter"),
                alt.Tooltip("mark:Q", title="Mark", format=".2f"),
            ],
        )
    )
    # Drawn in this order so the fund's own line sits on top.
    _layers = []
    for _mine, _width in (("false", 1.5), ("true", 2.5)):
        _part = _base.transform_filter(f"datum.this_fund == {_mine}")
        _layers += [
            _part.mark_line(strokeWidth=_width),
            _part.mark_point(filled=True, size=64, opacity=1),
        ]
    _chart = alt.layer(*_layers).properties(width="container", height=260)

    def _link(url, text="filing"):
        return f'<a href="{escape(url)}" target="_blank">{text}</a>' if url else ""

    _rows = [
        {
            **r,
            "Filing": mo.Html(_link(r["Filing"])),
            **{k: "" if r[k] is None else f"{r[k]:,.0f}" for k in ("Owed", "Fair value")},
            "Mark": "" if r["Mark"] is None else f"{r['Mark']:g}",
        }
        for r in history_rows(view["quarters"])
    ]
    _links = " · ".join(
        filter(
            None,
            [
                _link(flag["filing_url"], "This quarter's filing"),
                _link(flag["prior_filing_url"], "Last quarter's filing"),
            ],
        )
    )
    find_peers = [
        {
            "Lender": p["lender"],
            "Mark": f"{p['mark']:g}",
            "Quarter before": "" if p["prior_mark"] is None else f"{p['prior_mark']:g}",
            "Non-accrual": "yes" if p["non_accrual"] else "",
            "Match": p["match"],
            "Filing": mo.Html(_link(p["filing_url"])),
        }
        for p in flag["peers"]
    ]

    def _plain_table(rows):
        return mo.ui.table(
            rows,
            selection=None,
            pagination=False,
            show_column_summaries=False,
            show_data_types=False,
            show_download=False,
        )

    mo.vstack(
        [
            mo.Html(
                f"<div style='font-size:1.6em;font-weight:700'>{escape(flag['company'])}</div>"
                f"<div><b>Flagged:</b> {escape(', '.join(flag['reasons']))} · "
                f"<b>Repayment rank:</b> {escape(flag['lien'])}</div>"
                f"<div><b>Footnote:</b> {escape(flag['non_accrual_footnote'] or 'none')}</div>"
                f"<div><b>As filed:</b> <code style='white-space:pre-wrap'>"
                f"{escape(flag['label_as_filed'])}</code></div><div>{_links}</div>"
            ),
            mo.md(
                "### Mark over time\nA break in a line means no mark that quarter: no matching "
                "loan, or figures we cannot price. The table says which."
            ),
            mo.ui.altair_chart(_chart, chart_selection=False, legend_selection=False)
            if view["quarters"]
            else mo.md("No history found for this loan."),
            _plain_table(_rows) if _rows else mo.md(""),
            mo.md("### Other lenders on the same loan"),
            _plain_table(find_peers)
            if find_peers
            else mo.md("None found, so there is no second opinion."),
        ]
    )
    return


@app.cell
def _(mo):
    # Kept by loan, so an answer is never shown beside a different one.
    get_talks, set_talks = mo.state({})
    return get_talks, set_talks


@app.cell
def _(mo):
    explain_button = mo.ui.run_button(label="Explain this flag")
    question_box = mo.ui.text_area(placeholder="Ask about this loan", full_width=True, rows=2)
    ask_button = mo.ui.run_button(label="Ask")
    return ask_button, explain_button, question_box


@app.cell
def _(
    ask,
    ask_button,
    build_tools,
    cik,
    connect,
    current,
    explain_button,
    flag,
    get_talks,
    mo,
    prior,
    question_about,
    question_box,
    request,
    result,
    set_talks,
):
    import anthropic

    _key = (cik, flag["company_key"], flag["label_as_filed"])
    _typed = question_box.value.strip() if ask_button.value else ""
    if explain_button.value or _typed:
        _talk = get_talks().get(_key, {"messages": [], "shown": []})
        if explain_button.value:
            _asked, _content = "Explain this flag", request(result, flag)
        else:
            _asked = _typed
            _content = _typed if _talk["messages"] else question_about(result, flag, _typed)
        _messages = [*_talk["messages"], {"role": "user", "content": _content}]
        _used = {}
        try:
            with mo.status.spinner("Looking things up..."):
                _answer = ask(connect(), build_tools(current, prior), _messages, used=_used)
        except (anthropic.AnthropicError, TypeError, RuntimeError) as error:
            # TypeError is what the API client raises when it finds no credentials.
            _answer, _messages = f"No answer: {error}", _talk["messages"]
        set_talks(
            lambda talks: {
                **talks,
                _key: {"messages": _messages, "shown": [*_talk["shown"], (_asked, _answer, _used)]},
            }
        )
    return


@app.cell
def _(ask_button, cik, explain_button, flag, get_talks, mo, question_box):
    def _safe(text):
        # Answers quote filing text, so no markup; "$" would otherwise start maths.
        return text.replace("<", "&lt;").replace("$", "\\$")

    _shown = (
        get_talks().get((cik, flag["company_key"], flag["label_as_filed"]), {}).get("shown", [])
    )
    _answers = []
    for _asked, _answer, _used in _shown:
        _answers += [mo.md(f"**You:** {_safe(_asked)}"), mo.md(_safe(_answer))]
        if _used:
            _price = "on your plan" if _used.get("on_plan") else f"about \\${_used['cost']:.3f}"
            _answers.append(
                mo.accordion(
                    {
                        f"{len(_used['lookups'])} lookups, {_price}": mo.plain_text(
                            "\n".join(_used["lookups"]) or "None."
                        )
                    }
                )
            )
    mo.vstack(
        [
            mo.md(
                "### Ask\nEach question is sent to Claude, on your plan's usage unless "
                "set to use an API key. It lays out the evidence, and gives its own view only if you ask for one."
            ),
            explain_button,
            *_answers,
            question_box,
            ask_button,
        ]
    )
    return


if __name__ == "__main__":
    app.run()
