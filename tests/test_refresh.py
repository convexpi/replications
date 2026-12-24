from datetime import date
from types import SimpleNamespace

import pandas as pd
import pytest

from replications import data
from replications.coverage import audit_french, release_floors, validate_card, verified_cards


def daily(last="2025-01-03"):
    return f"Date,A\n2025-01-02,0.1\n{last},0.2\n".encode()


def test_download_tracking_and_tamper_detection(tmp_path, monkeypatch):
    monkeypatch.setattr(data, "CACHE", tmp_path)
    monkeypatch.setattr(data, "_download", lambda _: daily())
    with data.capture_inputs() as inputs:
        assert len(data.kenfrench("test_daily", start="2025-01-03")) == 1
        assert len(data.kenfrench("test_daily")) == 2
    entry = inputs["kenfrench:test_daily"]
    assert entry["downloaded_at"] and len(entry["sha256"]) == 64
    assert data.french_input("test_daily", offline=True)[1] == entry
    (tmp_path / "kf_test_daily.csv").write_bytes(daily("2025-01-06"))
    with pytest.raises(ValueError, match="hash mismatch"):
        data.kenfrench("test_daily")


@pytest.mark.parametrize("bad", [daily("2025-01-02"), daily("2024-12-31"),
                                  daily().replace(b"0.1", b"-0.9999")])
def test_bad_download_never_saved(tmp_path, monkeypatch, bad):
    monkeypatch.setattr(data, "CACHE", tmp_path)
    monkeypatch.setattr(data, "_download", lambda _: bad)
    with pytest.raises(ValueError):
        data.kenfrench("test_daily")
    assert not list(tmp_path.iterdir())


def test_offline_audit(tmp_path, monkeypatch):
    monkeypatch.setattr(data, "CACHE", tmp_path)
    monkeypatch.setattr(data, "_download", lambda _: pytest.fail("network during audit"))
    (tmp_path / "kf_a_daily.csv").write_bytes(daily())
    (tmp_path / "kf_b.csv").write_text("Date,A\n2025-01-01,0.2\n")
    (tmp_path / "kf_c_daily.csv").write_bytes(daily("2025-01-06"))
    rep = SimpleNamespace(data_sources=["kenfrench:a_daily", "kenfrench:b", "kenfrench:c_daily", "kenfrench:d"])
    checks = audit_french({"x": rep, "y": rep}, {"x": {"end": "2025-01-06"}, "y": {"end": "2024-12-01"}})
    assert [c["status"] for c in checks] == ["short", "ok", "invalid", "missing"]
    assert checks[0]["downloaded_at"] is None
    assert checks[1]["required"] == "2025-01-01"
    assert release_floors(date(2026, 1, 1)) == ("2025-11-26", "2025-12-25")


def test_quotes_reused_and_missing_symbols_fail(monkeypatch):
    yf = pytest.importorskip("yfinance")
    raw = pd.DataFrame([[2., 4.], [3., 7.]], index=pd.date_range("2025-01-01", periods=2),
                       columns=pd.MultiIndex.from_product([["Close", "Volume"], ["AAA"]]))
    calls = []
    monkeypatch.setattr(yf, "download", lambda *a, **kw: calls.append(1) or raw)
    with data.capture_inputs() as inputs:
        data.yfinance_prices("AAA")
        assert data.yfinance_dollar_volume("AAA").iloc[-1, 0] == 21
        assert len(calls) == 1 and inputs["yfinance:AAA"]["last"] == "2025-01-02"
        with pytest.raises(ValueError, match="Incomplete"):
            data.yfinance_prices("AAA BBB")


def test_publication_guards():
    old = dict(name="x", start="2020-01-01", end="2025-03-31", net_oos_sharpe=0.1)
    inputs = [dict(source="yfinance:AAA", last="2025-04-10")]
    validate_card(old, old, inputs)
    for change in [dict(start="2020-02-01"), dict(end="2025-02-28"), dict(end="2025-04-30"),
                   dict(net_oos_sharpe=None)]:
        with pytest.raises(ValueError):
            validate_card({**old, **change}, old, inputs)
    with pytest.raises(ValueError, match="market inputs"):
        validate_card(old, old, inputs, "2025-04-11")
    with pytest.raises(ValueError, match="Missing published"):
        verified_cards({}, {"x": old})


def test_month_end_calendar_labels():
    card = dict(name="test", frequency="monthly", end="2025-11-30")
    validate_card(card, None, [dict(source="yfinance:AAA", last="2025-11-28")])
    with pytest.raises(ValueError, match="extends beyond"):
        validate_card(card, None, [dict(source="yfinance:AAA", last="2025-11-15")])
