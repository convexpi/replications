import pandas as pd
import pytest

pytest.importorskip("nbformat")
from tools.export_studies import summarize


def test_study_keeps_observation_counts_and_partial_year():
    s = pd.Series([0.02, -0.1, 0.1, 0.04], index=pd.to_datetime(
        ["2019-12-31", "2020-01-01", "2020-12-01", "2021-01-01"]))
    card = dict(name="sample", pub_year=2020, start="2019-12-31", end="2021-01-01", frequency="monthly")
    later, years = summarize(s, card)
    assert list(later) == [-0.1, 0.1, 0.04]
    assert [y["count"] for y in years] == [2, 1]
    assert years[0]["compounded"] == pytest.approx(-0.01)
    assert years[0]["total"] == pytest.approx(0.0)
    assert years[0]["squares"] == pytest.approx(0.02)
    for bad in [s.iloc[:-1], s.iloc[[0, 3]], s.iloc[[0, 1, 1, 3]], s.iloc[::-1],
                s.where(s != 0.1), s.replace(0.1, float("inf"))]:
        with pytest.raises(ValueError):
            summarize(bad, card)
