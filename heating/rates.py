"""Compares the delivery rates of the electric company on your meter history: python -m heating.rates."""

import pandas as pd

from heating.data import TZ, load_meter
from heating.settings import WINTER_MONTHS, Settings


def main() -> None:
    """Prints what each delivery rate would have cost in each past year."""
    delivery = Settings.load().prices.electricity.delivery
    meter = load_meter().tz_convert(TZ).tz_localize(None)
    print("Delivery cost per year, before sales tax (supply is the same on every rate)")
    for start in pd.date_range(meter.index[0].normalize(), meter.index[-1], freq="MS")[::12]:
        end = start + pd.DateOffset(years=1)
        hours = meter[(meter.index >= start) & (meter.index < end)]
        if end > meter.index[-1] + pd.Timedelta(days=1):
            break
        months = [(period.month, kwh) for period, kwh in hours.groupby(hours.index.to_period("M")).sum().items()]
        winter_kwh = sum(kwh for month, kwh in months if month in WINTER_MONTHS)
        summer_kwh = sum(kwh for _, kwh in months) - winter_kwh
        costs = "  ".join(
            f"{name} ${sum(rate.compute_bill(kwh, month) for month, kwh in months):,.0f}"
            for name, rate in delivery.items()
        )
        print(f"  {start:%Y-%m} on: Nov-Apr {winter_kwh:,.0f} kWh, May-Oct {summer_kwh:,.0f} kWh | {costs}")


if __name__ == "__main__":
    main()
