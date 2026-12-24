import pandas as pd
import pytest

from tools.export_comparison import monthly
from tools.validate_against_osap import matched_stats

MONTHS = pd.period_range("2020-01", "2020-02", freq="M")
DAYS = pd.to_datetime(["2020-01-30", "2020-01-31", "2020-02-03"])


def test_compounds_spreads_once_and_keeps_monthly_labels():
    daily = pd.Series([0.1, -0.1, -0.02], index=DAYS)
    expected = [-0.01, -0.02]
    assert monthly(daily, "daily", MONTHS, DAYS) == expected
    for end in ["start", "end"]:
        original = pd.Series(expected, index=MONTHS.to_timestamp(how=end))
        assert monthly(original, "monthly", MONTHS, DAYS) == expected


@pytest.mark.parametrize("changes", [
    pd.Series([0.1, -0.02], index=DAYS[1:]),
    pd.Series([0.1, 0.2, float("inf")], index=DAYS),
    pd.Series([0.1, 0.2, 0.3], index=DAYS[::-1]),
    pd.Series([0.1, 0.2, 0.3], index=DAYS[[0, 0, 2]]),
])
def test_rejects_invalid_sessions(changes):
    with pytest.raises(ValueError):
        monthly(changes, "daily", MONTHS, DAYS)


def test_rejects_missing_or_duplicate_months():
    for index in [DAYS[:1], DAYS]:
        with pytest.raises(ValueError, match="monthly"):
            monthly(pd.Series(0.02, index=index), "monthly", MONTHS, DAYS)


def test_external_check_preserves_sign_and_omits_missing_months():
    months = pd.period_range("2019-01", periods=38, freq="M")
    ours = pd.Series([0.01, -0.02] * 19, index=months.to_timestamp())
    external = pd.Series([-1, 2] * 19, index=months)
    external.iloc[7] = None
    result = matched_stats(ours.drop(ours.index[1]), external)
    assert result == dict(correlation=-1, quality="clear", first="2019-01", last="2022-02", n_months=36)
    with pytest.raises(ValueError, match="36"):
        matched_stats(ours.iloc[2:], external)
    with pytest.raises(ValueError, match="calendar"):
        matched_stats(ours, pd.concat([external, external]))
