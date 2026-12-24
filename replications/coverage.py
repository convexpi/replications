"""Validate data coverage separately from the econometric reference tests."""
from datetime import date, timedelta
from pathlib import Path
from hashlib import sha256
import subprocess

from . import data


def release_floors(today):
    # Allow a full calendar month for the French release and a week for market holidays.
    last_month = today.replace(day=1) - timedelta(days=1)
    prior = last_month.replace(day=1) - timedelta(days=1)
    return str(prior - timedelta(days=4)), str(today - timedelta(days=7))


def audit_french(reps, previous, through="", download=False):
    """Report every short, missing or corrupt input in one pass, including shared inputs."""
    floors = {}
    for name, rep in reps.items():
        for key in rep.data_sources:
            if key.startswith("kenfrench:"):
                floors[key] = max(floors.get(key, ""), through, previous.get(name, {}).get("end", ""))
    checks = []
    calendars = {}
    for key, floor in sorted(floors.items()):
        check = dict(source=key, required=floor, status="invalid")
        checks.append(check)
        try:
            frame, info = data.french_input(key.split(":")[1], offline=not download)
            check.update(info)
            if info["frequency"] == "monthly" and floor:
                check["required"] = floor[:7] + "-01"
            check["status"] = "short" if info["last"] < check["required"] else "ok"
            if info["frequency"] == "daily":
                calendars[key] = frame.index
        except FileNotFoundError:
            check["status"] = "missing"
        except Exception as exc:
            check["error"] = str(exc)
    if calendars:
        sessions = next(iter(calendars.values()))
        for dates in calendars.values():
            sessions = sessions.union(dates)
        for check in checks:
            dates = calendars.get(check["source"])
            if dates is not None and not dates.equals(sessions[(sessions >= dates[0]) & (sessions <= dates[-1])]):
                check.update(status="invalid", error="Missing sessions inside daily history")
    return checks


def code_digest():
    root = Path(__file__).resolve().parents[1]
    digest = sha256()
    for file in sorted((root / "replications").rglob("*.py")) + [root / "tools/gen_benchmark.py"]:
        digest.update(file.relative_to(root).as_posix().encode() + b"\0" + file.read_bytes() + b"\0")
    return digest.hexdigest()


def code_revision():
    root = Path(__file__).resolve().parents[1]
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=root, text=True).strip()
    try:
        revision = git("rev-parse", "HEAD")
        return revision + ("-dirty" if git("status", "--porcelain", "--", "replications", "tools") else "")
    except (OSError, subprocess.CalledProcessError):
        return None


def validate_card(card, previous, inputs, market_floor=""):
    name = card["name"]
    if not inputs:
        raise ValueError(f"{name} has no recorded inputs")
    if previous:
        if card["start"] > previous["start"] or card["end"] < previous["end"]:
            raise ValueError(f"{name} would shorten the published sample")
        if previous["net_oos_sharpe"] is not None and card["net_oos_sharpe"] is None:
            raise ValueError(f"{name} lost its cost estimate")
    if previous and {i["source"] for i in previous.get("inputs", [])} - {i["source"] for i in inputs}:
        raise ValueError(f"{name} lost a published input")
    for source in inputs:
        # Month-end labels may fall on weekends or holidays after the last trading day.
        gap = date.fromisoformat(card["end"]) - date.fromisoformat(source["last"])
        closed_month = (card.get("frequency") == "monthly" and gap.days <= 4
                        and card["end"][:7] == source["last"][:7])
        if gap.days > 0 and not closed_month:
            raise ValueError(f"{name} extends beyond {source['source']}")
        if source["source"].startswith("yfinance:") and source["last"] < market_floor:
            raise ValueError(f"{name} market inputs fall short of {market_floor}")
        old = next((x for x in (previous or {}).get("inputs", []) if x["source"] == source["source"]), None)
        if old and (source["first"] > old["first"] or source["last"] < old["last"]
                    or source["observations"] < old["observations"]):
            raise ValueError(f"{name} lost input history")


def verified_cards(reps, previous, market_floor=""):
    missing = set(previous) - reps.keys()
    if missing:
        raise ValueError(f"Missing published strategies {sorted(missing)}")
    revision = code_revision()
    digest = code_digest()
    rows = []
    with data.capture_inputs() as records:
        for name, rep in reps.items():
            # Exclude partial sessions and future month-end labels produced by resampling.
            cutoff = str(date.fromisoformat(data.utc_now()[:10]) - timedelta(days=1)) if rep.online else None
            card = rep.report_card(as_of=cutoff)
            inputs = [records[key] for key in rep.data_sources]
            if name != card["name"]:
                raise ValueError(f"Unexpected card name for {name}")
            validate_card(card, previous.get(name), inputs, market_floor)
            card.update(inputs=inputs, revision=revision, code_sha256=digest,
                        module=type(rep).__module__.split(".")[-1])
            rows.append(card)
    completed = data.utc_now()
    for card in rows:
        card["calculated_at"] = completed
    return rows
