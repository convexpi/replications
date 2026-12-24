"""Build dated study pages and downloadable offline notebooks for the sibling website."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

import nbformat
import numpy as np
import pandas as pd

from replications import all_replications, data
from replications.base import sharpe
from replications.coverage import code_digest


def summarize(series, card):
    dates = series.index
    if (series.empty or not dates.is_unique or not dates.is_monotonic_increasing
            or not np.isfinite(series).all() or dates.hasnans
            or str(dates[0].date()) != card["start"] or str(dates[-1].date()) != card["end"]):
        raise ValueError(f"Invalid return history for {card['name']}")
    daily = card["frequency"] == "daily"
    if not daily and card["frequency"] != "monthly":
        raise ValueError("Unexpected frequency")
    later = series[dates.year >= card["pub_year"]]
    years = []
    for year, values in later.groupby(later.index.year):
        if not daily and values.index.to_period("M").has_duplicates:
            raise ValueError("Duplicated month")
        years.append(dict(year=int(year), count=len(values), total=float(values.sum()),
                          squares=float((values ** 2).sum()), compounded=float((1 + values).prod() - 1)))
    if [y["year"] for y in years] != list(range(card["pub_year"], dates[-1].year + 1)):
        raise ValueError("Missing year")
    return later, years


def notebook(card, article, series, rerun):
    v4 = nbformat.v4
    name = card["name"]
    url = article.get("url") or "https://doi.org/" + article.get("doi", card["paper_doi"])
    raw = "\n".join(f"{dt.date()},{x!r}" for dt, x in zip(series.index, series.to_list()))
    factor = 252 if card["frequency"] == "daily" else 12
    cells = [
        v4.new_markdown_cell(
            f"# {article['question']}\n\n[{card['paper_title']}]({url}) · {article['authors']} ({card['pub_year']})\n\n"
            f"{article['paper']}\n\n## ConvexPi reconstruction\n\n" +
            "\n".join(f"{i}. {step}" for i, step in enumerate(article["steps"], 1)) +
            f"\n\n{article['scope']}\n\nRun all cells with Python 3.10 or later. The embedded observations "
            f"are derived {card['frequency']} gross strategy returns in decimal units. Dates label return periods. "
            "January of the publication year may precede publication. The last year is partial. "
            "The notebook starts from the strategy returns and uses no network or third-party packages."),
        v4.new_markdown_cell(
            f"Saved catalog Sharpe **{card['oos_sharpe']:.3f}**. Rerun **{rerun['sharpe']:.3f}**. "
            + ("Input hashes match." if rerun["matched"] else
               "Live input hashes changed. This run uses the same end date as the saved result.")
            + "\n\nThe following cell holds the full series used below. Expand it to inspect individual observations."),
        v4.new_code_cell('returns_csv = """' + raw + '"""', metadata={"jupyter": {"source_hidden": True}}),
        v4.new_code_cell(f"""from datetime import date
from math import sqrt, prod
from statistics import mean, stdev

periods = {factor}
rows = [(date.fromisoformat(d), float(x)) for d, x in
        (line.split(',') for line in returns_csv.splitlines())]
assert len(rows) == {len(series)} and all(a[0] < b[0] for a, b in zip(rows, rows[1:]))

def score(sample):
    values = [v for d, v in sample]
    return sqrt(periods) * mean(values) / stdev(values) if len(values) > 1 and stdev(values) else None

print(rows[0][0], rows[-1][0], len(rows), 'observations')
print('Gross Sharpe', score(rows))
assert abs(score(rows) - {rerun['sharpe']!r}) < 1e-10"""),
        v4.new_markdown_cell("## Does one year drive the result?\n\nMove the start to the next January. Then remove one calendar year at a time from the original window. Keep all other observations. This tests sensitivity to the sample, and does not estimate a confidence interval."),
        v4.new_code_cell("""years = sorted({d.year for d, v in rows})
def omit(year):
    return score([(d, v) for d, v in rows if d.year != year])

print('Next January', omit(years[0]))
print('Year | count | compounded spread | Sharpe without year')
for year in years:
    vs = [v for d, v in rows if d.year == year]
    print(year, len(vs), f'{prod(1 + v for v in vs) - 1:.2%}', f'{omit(year):.3f}')"""),
        v4.new_markdown_cell("## Did the result persist?\n\nDrop the publication year and partial final year. Split the remaining calendar years into two disjoint windows. An extra year goes to the later window."),
        v4.new_code_cell("""complete = years[1:-1]
half = len(complete) // 2
for window in (complete[:half], complete[half:]):
    sample = [(d, v) for d, v in rows if d.year in window]
    print(window[0], window[-1], len(sample), f'{score(sample):.3f}')"""),
        v4.new_markdown_cell(f"## What could go wrong?\n\n{article['failure']}\n\n**Design a follow-up.** {article['test']}\n\n"
            "Which additional data would you need? Set a decision rule before looking at results.\n\n"
            f"[Portfolio code on main](https://github.com/convexpi/replications/blob/main/replications/catalog/{card['module']}.py) "
            "may change. To rebuild from inputs with a local Replications checkout, run the following separately. "
            "This step can fetch data. Verify the input hashes against the page before comparing.\n\n"
            "```python\nfrom replications import all_replications, data\nwith data.capture_inputs() as inputs:\n"
            f"    strategy = all_replications()[{name!r}]\n    returns = strategy.build().loc['{card['pub_year']}-01-01':'{card['end']}']\n"
            "print(inputs)\nprint(score(list(returns.items())))\n```"),
    ]
    for i, cell in enumerate(cells):
        cell.id = f"study-{i}"
    nb = v4.new_notebook(cells=cells, metadata=dict(
        kernelspec=dict(name="python3", language="python", display_name="Python 3"),
        convexpi=dict(strategy=name, through=card["end"], inputs=rerun["inputs"],
                      code_sha256=card["code_sha256"], checked_at=rerun["checked_at"])))
    nbformat.validate(nb)
    return nbformat.writes(nb).encode()


def generate(web, out):
    cards = json.loads((web / "public/research/replications.json").read_text())
    articles = json.loads((web / "lib/replication-papers.json").read_text())
    reps = all_replications()
    if len(cards) != len(reps) or {r["name"] for r in cards} != set(reps) or set(articles) != set(reps):
        raise ValueError("Strategy, benchmark and editorial coverage must match")
    digest = code_digest()
    studies, files = {}, {}
    with data.capture_inputs() as inputs:
        for card in cards:
            name = card["name"]
            rep = reps[name]
            if digest != card["code_sha256"] or rep.pub_year != card["pub_year"]:
                raise ValueError(f"Unexpected source revision for {name}")
            s = rep.build().loc[:card["end"]]
            sampled, years = summarize(s, card)
            recorded = [inputs[k] for k in rep.data_sources]
            expected = {i["source"]: i["sha256"] for i in card["inputs"]}
            if set(rep.data_sources) != set(expected):
                raise ValueError("Input list changed")
            matched = all(expected[i["source"]] == i["sha256"] for i in recorded)
            value = sharpe(sampled)
            if ((not matched and not rep.online) or (matched and round(value, 3) != card["oos_sharpe"])
                    or not np.isfinite(value)):
                raise ValueError(f"Check the benchmark and input vintage for {name}")
            study = dict(checked_at=data.utc_now(), matched=matched, inputs=recorded,
                         first=str(sampled.index[0].date()), last=card["end"], sharpe=value, years=years)
            payload = notebook(card, articles[name], sampled, study)
            study["notebook_sha256"] = sha256(payload).hexdigest()
            studies[name] = study
            files[f"notebooks/{name}.ipynb"] = payload
            print(name, f"{value:.3f}", "matched" if matched else "changed input", flush=True)
    report = dict(code_sha256=digest, benchmark=cards[0]["calculated_at"], studies=studies)
    files["study-results.json"] = (json.dumps(report, allow_nan=False, indent=2) + "\n").encode()
    for file, payload in files.items():
        data.atomic_write(out / file, payload)
        (out / file).chmod(0o644)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("web", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    generate(args.web, args.output)
