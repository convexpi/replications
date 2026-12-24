"""
Data shim — declared, cached, free data sources.

Replications *declare* the data they need (by key) and call these loaders in ``build()``. We only
ship code and retrieve market data on demand. French files are cached under
``~/.convexpi/replications-cache``.

Keys (use these in a replication's ``data_sources``):
  kenfrench:F-F_Research_Data_Factors_daily   market, SMB, HML, RF
  kenfrench:F-F_Momentum_Factor_daily         the Mom (WML) factor
  kenfrench:6_Portfolios_2x3_daily            6 size x book-to-market building blocks
  kenfrench:6_Portfolios_ME_Prior_12_2_daily  6 size x prior-return building blocks
  kenfrench:12_Industry_Portfolios_daily      12 industry portfolios
  yfinance:<TICKERS>                          individual stock prices (Colab/online only)
"""
from __future__ import annotations
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from hashlib import sha256
from io import BytesIO, StringIO
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from urllib.request import urlopen
from zipfile import ZipFile

import numpy as np
import pandas as pd

CACHE = Path(os.environ.get("CONVEXPI_REPLICATIONS_CACHE", "~/.convexpi/replications-cache")).expanduser()
_FRENCH = "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/"
_run = ContextVar("replication_inputs", default=None)


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def capture_inputs():
    """Reuse identical requests across calculations and record the frames actually consumed."""
    records = {}
    token = _run.set((records, {}))
    try:
        yield records
    finally:
        _run.reset(token)


def _record(key, frame, frequency, digest, downloaded_at):
    idx = frame.index
    if (frame.empty or not isinstance(idx, pd.DatetimeIndex) or idx.hasnans
            or not idx.is_monotonic_increasing or not idx.is_unique
            or idx[-1].date() > datetime.now(timezone.utc).date()):
        raise ValueError(f"{key} has invalid dates")
    if frequency == "daily" and len(idx) > 1 and (idx[1:] - idx[:-1]).median().days > 4:
        raise ValueError(f"{key} expected daily dates")
    if frequency == "monthly" and (not idx.is_month_start.all()
                                   or not (np.diff(idx.to_period("M").asi8) == 1).all()):
        raise ValueError(f"{key} has missing or invalid months")
    info = dict(source=key, frequency=frequency, first=str(idx[0].date()), last=str(idx[-1].date()),
                observations=len(frame), sha256=digest, downloaded_at=downloaded_at)
    if _run.get() is not None:
        records, _ = _run.get()
        if records.setdefault(key, info) != info:
            raise ValueError(f"{key} changed during calculation")
    return info


def _download(dataset):
    # Read only the first return table. Later tables include alternative weights and counts.
    with urlopen(f"{_FRENCH}{dataset}_CSV.zip", timeout=40) as response:
        with ZipFile(BytesIO(response.read())) as archive:
            name, = [p for p in archive.namelist() if p.lower().endswith(".csv")]
            lines = archive.read(name).decode("latin1").splitlines()
    header = next(i for i, line in enumerate(lines) if line.lstrip().startswith(","))
    end = next((i for i in range(header + 1, len(lines)) if not lines[i].strip()), len(lines))
    frame = pd.read_csv(StringIO("\n".join(lines[header:end])), index_col=0)
    fmt = "%Y%m%d" if dataset.lower().endswith("_daily") else "%Y%m"
    frame.index = pd.to_datetime(frame.index.astype(str), format=fmt).rename("Date")
    frame.columns = frame.columns.str.strip()
    return (frame / 100).to_csv().encode()


def atomic_write(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(payload)
    os.replace(f.name, path)


def french_input(dataset, *, offline=False):
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", dataset):
        raise ValueError("Invalid data library key")
    path = CACHE / f"kf_{dataset}.csv"
    meta = path.with_suffix(".json")
    new = not path.exists() and not offline
    raw = _download(dataset) if new else path.read_bytes()
    digest = sha256(raw).hexdigest()
    downloaded = utc_now() if new else None
    if not new and meta.exists():
        saved = json.loads(meta.read_text())
        if saved["sha256"] != digest:
            raise ValueError(f"{dataset} cache hash mismatch")
        downloaded = saved["downloaded_at"]
    frame = pd.read_csv(BytesIO(raw), index_col=0, parse_dates=True)
    frequency = "daily" if dataset.lower().endswith("_daily") else "monthly"
    if not np.isfinite(frame.to_numpy()).all() or frame.isin([-0.9999, -9.99]).any().any():
        raise ValueError(f"{dataset} contains missing or invalid returns")
    info = _record(f"kenfrench:{dataset}", frame, frequency, digest, downloaded)
    if new:
        atomic_write(path, raw)
        atomic_write(meta, json.dumps(info, indent=2).encode())
    return frame, info


def kenfrench(dataset: str, start: str = "1926-01-01") -> pd.DataFrame:
    """First portfolio table in decimal units. Cache the entire history regardless of start."""
    return french_input(dataset)[0].loc[start:]


def _quotes(tickers, start):
    import yfinance as yf
    symbols = tickers.split() if isinstance(tickers, str) else list(tickers)
    key = "yfinance:" + " ".join(symbols)
    cache = {} if _run.get() is None else _run.get()[1]
    if (key, start) not in cache:
        raw = yf.download(symbols, start=start, auto_adjust=True, progress=False)
        close = raw["Close"].reindex(columns=symbols)
        if close.empty or close.isna().all().any() or np.isinf(close.to_numpy()).any():
            raise ValueError(f"Incomplete price download for {key}")
        if _run.get() is not None:
            if close.tail(5).isna().all().any():
                raise ValueError(f"Missing recent prices for {key}")
            digest = sha256(raw.sort_index(axis=1).to_csv().encode()).hexdigest()
            _record(key, close.dropna(how="all"), "daily", digest, utc_now())
        cache[key, start] = raw
    return cache[key, start]


def yfinance_prices(tickers: list[str] | str, start: str = "2005-01-01") -> pd.DataFrame:
    return _quotes(tickers, start)["Close"].copy()


def yfinance_dollar_volume(tickers: list[str] | str, start: str = "2005-01-01") -> pd.DataFrame:
    raw = _quotes(tickers, start)
    volume = raw["Volume"].reindex_like(raw["Close"])
    if volume.isna().all().any():
        raise ValueError("Incomplete volume download")
    return raw["Close"] * volume
