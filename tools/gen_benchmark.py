"""Build the leaderboard: BENCHMARK.md + results.json from live report cards (latest data)."""
import json, os
import argparse
from datetime import date
from pathlib import Path
from replications import all_replications, data
from replications.coverage import audit_french, release_floors, verified_cards

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = "https://github.com/convexpi/replications"

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audit", action="store_true", help="Check only cached French files, offline")
    parser.add_argument("--through", type=date.fromisoformat, help="Minimum French session or month")
    parser.add_argument("--scheduled", action="store_true", help="Enforce release windows")
    parser.add_argument("--output", type=Path, default=Path(ROOT), help="Stage reports here")
    args = parser.parse_args()
    previous = {r["name"]: r for r in json.loads((Path(ROOT) / "results.json").read_text())}
    reps = all_replications()
    french, market = release_floors(date.fromisoformat(data.utc_now()[:10])) if args.scheduled else ("", "")
    checks = audit_french(reps, previous, max(str(args.through or ""), french), download=not args.audit)
    failures = [c for c in checks if c["status"] != "ok"]
    if args.audit:
        print(json.dumps(dict(checked_at=data.utc_now(), inputs=checks), indent=2))
        raise SystemExit(int(bool(failures)))
    if failures:
        raise SystemExit("Input validation failed before scoring\n" + json.dumps(failures, indent=2))
    rows = verified_cards(reps, previous, market)


    # Merge the OSAP cross-validation (refreshed separately by tools/validate_against_osap.py and
    # committed) so the leaderboard/site can show agreement with the gold-standard returns offline.
    osap_path = os.path.join(ROOT, "osap_validation.json")
    osap = json.load(open(osap_path)) if os.path.exists(osap_path) else {}
    for r in rows:
        v = osap.get(r["name"], {})
        r["osap_acronym"] = v.get("osap_acronym")
        r["osap_correlation"] = v.get("correlation")
        r["replication_quality"] = v.get("quality", "unverified")

    payload = json.dumps(rows, indent=2, allow_nan=False).encode()
    L = ["# Replication leaderboard — out-of-sample",
         "",
         "Canonical strategies, each **recomputed from underlying building blocks** and scored out of",
         "sample by splitting at the paper's publication year (the McLean & Pontiff test). The *OSAP*",
         "column reports the correlation of our reconstruction with the Open Source Asset Pricing",
         "single-name long-short returns (a different construction, so 0.4-0.8 is a genuine match).",
         f"Calculated {rows[0]['calculated_at'][:10]} UTC. See [results.json](results.json) for input dates,",
         "hashes and cost assumptions. OSAP comparisons have a separate refresh cycle.",
         "See [refresh instructions](README.md#refresh-the-leaderboard) before regenerating.",
         "",
         "| Strategy | Paper | Pub. | IS Sharpe | OOS Sharpe | Decay | Verdict | OSAP |",
         "|---|---|---:|---:|---:|---:|---|---|"]
    caveats = []
    for r in sorted(rows, key=lambda x: x["name"]):
        is_s = "—" if r["in_sample_sharpe"] is None else f"{r['in_sample_sharpe']:.2f}"
        d = r["sharpe_decay"]
        dec = "—" if d is None else ("improved" if d < 0 else f"{d:.0%}")
        corr, qual = r.get("osap_correlation"), r.get("replication_quality")
        # Display the *magnitude* of agreement: OSAP signs some predictors by their raw signal
        # (e.g. BetaFP is an ascending-beta sort), opposite to our economic-return orientation, so a
        # negative correlation is a sign convention, not a worse match. Tier is already abs-based.
        osap = "—" if corr is None else f"{qual} ({abs(corr):.2f})"
        mark = ""
        if r.get("caveat"):
            mark = f" [^{len(caveats) + 1}]"
            caveats.append((len(caveats) + 1, r["title"], r["caveat"]))
        L.append(f"| {r['title']}{mark} | {r['paper_title'].split(':')[0]} | {r['pub_year']} | {is_s} | "
                 f"{r['oos_sharpe']:.2f} | {dec} | {r['verdict']} | {osap} |")
    L.append("")
    for n, title, text in caveats:
        L.append(f"[^{n}]: **{title}** — {text}")
    L += ["", f"*Open replications maintained at [{SITE}]({SITE}) — fork, improve, and PR.*", ""]
    data.atomic_write(args.output / "BENCHMARK.md", "\n".join(L).encode())
    data.atomic_write(args.output / "results.json", payload)
    print(f"wrote BENCHMARK.md and results.json ({len(rows)} strategies)")

if __name__ == "__main__":
    main()
