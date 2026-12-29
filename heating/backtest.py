"""Measures how good the 24-hour forecast is on days of the heating season that it has not seen.

    python -m heating.backtest

The forecast is retrained every month. The weather is what actually happened, so live results will be somewhat worse.
"""

import pandas as pd

from birches.common.units import BTU_PER_KWH
from heating.data import features, load
from heating.forecast import fit_predict

_TEST_MONTHS = (11, 12, 1, 2, 3)


def r2(y, p):
    """Computes the share of the variance that predictions explain.

    Args:
        y (pd.Series): Measured values.
        p (pd.Series): Predicted values.

    Returns:
        float: R squared, which is 1 for perfect predictions and 0 for predicting the average.
    """
    return 1 - ((y - p) ** 2).sum() / ((y - y.mean()) ** 2).sum()


def run(x):
    """Predicts every hour of each winter month after the first year with a model trained only on earlier months.

    Args:
        x (pd.DataFrame): Rows of data.features.

    Returns:
        pd.DataFrame: One row per hour, with the measured use, four forecasts and the 10% and 90% quantiles.
    """
    out = []
    first_test = x["date"].iloc[0] + pd.DateOffset(years=1)
    for start in pd.date_range(first_test, x["date"].iloc[-1], freq="MS"):
        if start.month not in _TEST_MONTHS:
            continue
        tr = x[x["date"] < start]
        te = x[(x["date"] >= start) & (x["date"] < start + pd.offsets.MonthBegin(1)) & x["kwh"].notna()]
        out.append(
            pd.DataFrame(
                {
                    "date": te["date"],
                    "hour": te["hour"],
                    "y": te["kwh"],
                    "Same hour, last known day": te["kwh_hour"],
                    "Same hour, 7-day average": te["kwh_hour_week"],
                    "Weather only": fit_predict(tr, te, use_history=False),
                    "Weather + recent usage": fit_predict(tr, te),
                    "lo": fit_predict(tr, te, quantile=0.1),
                    "hi": fit_predict(tr, te, quantile=0.9),
                }
            )
        )
    return pd.concat(out).dropna()


def main():
    """Prints the accuracy of the forecast and of simpler ones."""
    x = features(load())
    res = run(x)
    print(
        f"{'':28s}{'hourly R2':>10}{'daily R2':>10}{'daily miss':>12}{'bias':>7}"
        "   (miss and bias in thousands of Btu/day)"
    )
    for c in res.columns[3:7]:
        g = res.groupby("date").agg(y=("y", "sum"), p=(c, "sum"), n=("y", "size")).query("n >= 23") * BTU_PER_KWH / 1000
        print(
            f"{c:28s}{r2(res.y, res[c]):10.2f}{r2(g.y, g.p):10.2f}"
            f"{(g.y - g.p).abs().mean():12.1f}{(g.p - g.y).mean():7.1f}"
        )
    print(
        f"Average day: {g.y.mean():.0f} thousand Btu. "
        f"10-90% hourly band holds {((res.y >= res.lo) & (res.y <= res.hi)).mean():.0%} of hours."
    )


if __name__ == "__main__":
    main()
