"""Export the site comparison from the exact cached inputs of a benchmark run."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from replications import all_replications, data
from replications.base import sharpe
from replications.coverage import code_digest


def monthly(returns, frequency, months, sessions):
    if (not returns.index.is_unique or not returns.index.is_monotonic_increasing
            or not np.isfinite(returns).all()):
        raise ValueError("Duplicated, unordered or invalid strategy returns")
    labels = returns.index.to_period("M")
    selected = returns[labels.isin(months)]
    if frequency == "daily":
        if not selected.index.equals(sessions):
            raise ValueError("Incomplete daily calendar")
        result = (1 + selected).groupby(selected.index.to_period("M")).prod() - 1
    elif frequency == "monthly":
        result = selected.copy()
        result.index = selected.index.to_period("M")
    else:
        raise ValueError("Expected daily or monthly returns")
    if not result.index.equals(months):
        raise ValueError("Incomplete monthly calendar")
    return result.round(12).tolist()


def export(cards):
    reps = {n: r for n, r in all_replications().items() if not r.online}
    fixed = [c for c in cards if not c["online"]]
    if len(fixed) != len(reps) or {c["name"] for c in fixed} != set(reps):
        raise ValueError("Catalog mismatch")
    digest = code_digest()
    run = fixed[0]["calculated_at"]
    last = min(c["end"][:7] for c in fixed)
    months = pd.period_range("1967-01", last, freq="M")
    sessions = None
    for card in fixed:
        if card["code_sha256"] != digest or card["calculated_at"] != run:
            raise ValueError("Mismatched code or calculation date")
        for source in card["inputs"]:
            family, key = source["source"].split(":")
            if family != "kenfrench":
                raise ValueError("Expected French portfolio files")
            frame, info = data.french_input(key, offline=True)
            if info["sha256"] != source["sha256"]:
                raise ValueError(f"Wrong vintage for {key}")
            if info["frequency"] == "daily":
                dates = frame.index[frame.index.to_period("M").isin(months)]
                if sessions is None:
                    sessions = dates
                elif not dates.equals(sessions):
                    raise ValueError(f"Daily session mismatch for {key}")
    panel = {}
    with data.capture_inputs() as records:
        for card in fixed:
            name = card["name"]
            rep = reps[name]
            expected = {i["source"]: i["sha256"] for i in card["inputs"]}
            if set(rep.data_sources) != set(expected) or rep.pub_year != card["pub_year"]:
                raise ValueError(f"Changed specification for {name}")
            r = rep.build()
            if any(records[key]["sha256"] != value for key, value in expected.items()):
                raise ValueError(f"Input changed during calculation for {name}")
            if (str(r.index[0].date()) != card["start"] or str(r.index[-1].date()) != card["end"]
                    or round(sharpe(r[r.index.year >= rep.pub_year]), 3) != card["oos_sharpe"]):
                raise ValueError(f"Could not reproduce {name}")
            panel[name] = monthly(r, card["frequency"], months, sessions)
    return dict(calculated_at=run, code_sha256=digest, months=months.astype(str).tolist(), returns=panel)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    result = export(json.loads(args.results.read_text()))
    data.atomic_write(args.output, (json.dumps(result, allow_nan=False, separators=(",", ":")) + "\n").encode())
    print(len(result["returns"]), "strategies,", len(result["months"]), "months through", result["months"][-1])
