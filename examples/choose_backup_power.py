"""Shows what a generator is worth to an old Maine house, with the power outages that Maine has had.

Usage: python examples/choose_backup_power.py

The house and its three sets of heaters are those of examples/replace_old_heaters.py. The outages are those of Central
Maine Power, as it reports them to the US Energy Information Administration every year: the minutes that an average
customer was without power, and how often. From 2026 on, every year is an average year.

Three ways to be ready for an outage are compared: no generator, a portable one that somebody wheels out and starts,
wired to the panel by an electrician, and a standby one that starts by itself. The program prints how warm each set of
heaters keeps the house in an outage with each, and what each has cost by 2035.

What the numbers leave out: the minutes are those of the average customer, and a house at the end of a long line sees
more. All outages count, also those of summer. The temperature a heater holds is a steady one, which a house takes a
day or more to fall to. Nobody has to be home for a standby generator, and somebody does for a portable one and for a
wood stove.
"""

import numpy as np

import birches
from birches import HeatPumpSystemType, StoveType

# Power outages of Central Maine Power Co, with major events, from the reliability file of form EIA-861
# (https://www.eia.gov/electricity/data/eia861/): minutes without power for the average customer in each year (SAIDI),
# and the number of outages (SAIFI).
OUTAGE_YEARS = np.arange(2013, 2026)
OUTAGE_MINUTES = np.array(
    [715.8, 745.8, 171.6, 404.4, 2693.3, 633.3, 856.0, 1774.8, 327.0, 856.4, 1656.5, 1893.5, 318.3]
)
OUTAGE_COUNTS = np.array([2.47, 5.31, 1.57, 2.20, 2.73, 2.64, 2.37, 3.74, 2.48, 2.77, 3.01, 3.37, 2.11])
# The generator is bought in 2020, with the new heaters.
FIRST_YEAR, LAST_YEAR = 2020, 2035

# Heat loss of the house at the outdoor temperature beside it, as examples/renovate_old_house.py prints it.
DESIGN_LOAD_BTU_PER_H, DESIGN_TEMP_F = 49_800, 5
ROOM_TEMP_F = 68
HEAT_LOSS_BTU_PER_H_PER_F = DESIGN_LOAD_BTU_PER_H / (ROOM_TEMP_F - DESIGN_TEMP_F)
# ASSUMED: outdoor temperature in an outage. The long outages of Maine follow storms from October to April.
OUTAGE_TEMP_F = 25.0

# The heaters of examples/replace_old_heaters.py. The wood stove needs no electricity.
STOVE_HEAT_BTU_PER_H = float(
    birches.InstalledWoodStove.from_type(StoveType.NONCATALYTIC).run_at_burn_rate(3).heat_btu_per_h
)
HEATERS = {
    "Heat pumps and wood stove": (
        birches.HeaterGroup(
            birches.InstalledHeatPump.from_system_type(
                birches.HeatPump(22_000), HeatPumpSystemType.DUCTLESS_SINGLE_ZONE
            ),
            3,
        ),
        STOVE_HEAT_BTU_PER_H,
    ),
    "Kerosene heaters": (birches.HeaterGroup(birches.Furnace(30_000, 0.87, fuel=birches.KEROSENE), 2), 0.0),
    "Propane boiler": (birches.CondensingBoiler(85_000, fuel=birches.PROPANE), 0.0),
}

# ASSUMED: the refrigerator, the well pump, lights and the like take this much of a generator's power.
OTHER_POWER_KW = 1.0
# ASSUMED: for each way to be ready, the power it gives in kW, dollars to buy and install it, dollars a year to maintain
# it, and dollars of fuel for an hour of running. The portable generator burns 0.6 gallons of gasoline an hour and
# comes with an inlet and an interlock at the panel. The standby generator burns 1.5 gallons of propane an hour.
BACKUPS = {
    "No generator": (0.0, 0, 0, 0.0),
    "Portable generator": (5.0, 1_000 + 1_200, 50, 0.6 * 3.20),
    "Standby generator": (14.0, 12_000, 300, 1.5 * 3.29),
}


def compute_held_temps() -> dict[str, dict[str, float]]:
    """Computes how warm each set of heaters keeps the house in an outage, with each way to be ready.

    Returns:
        dict[str, dict[str, float]]: Room temperature in F that the house settles at, by the name of the heaters and
        then by the name of the backup.
    """
    held = {}
    for name, (heater, stove_btu_per_h) in HEATERS.items():
        held[name] = {}
        for backup, (power_kw, *_) in BACKUPS.items():
            limited = birches.HeaterOnBackup(heater, power_kw - OTHER_POWER_KW) if power_kw > OTHER_POWER_KW else None
            held[name][backup] = float(
                birches.compute_holding_temp(
                    limited,
                    heat_loss_btu_per_h_per_f=HEAT_LOSS_BTU_PER_H_PER_F,
                    outdoor_temp_f=OUTAGE_TEMP_F,
                    setting_f=ROOM_TEMP_F,
                    gains_btu_per_h=stove_btu_per_h,
                )
            )
    return held


def list_outage_hours() -> np.ndarray:
    """Lists the hours without power in each year from FIRST_YEAR to LAST_YEAR.

    Returns:
        np.ndarray: Hours for the average customer. Years after the last reported one get the average of all reported
        years.
    """
    years = np.arange(FIRST_YEAR, LAST_YEAR + 1)
    reported = dict(zip(OUTAGE_YEARS, OUTAGE_MINUTES / 60, strict=True))
    return np.array([reported.get(year, OUTAGE_MINUTES.mean() / 60) for year in years])


def choose_backup_power() -> dict[str, np.ndarray]:
    """Adds up what each way to be ready has cost by the end of each year.

    Returns:
        dict[str, np.ndarray]: Dollars spent by the end of each year from FIRST_YEAR to LAST_YEAR, by the name of the
        backup: the installation, the maintenance and the fuel for the hours without power.
    """
    hours = list_outage_hours()
    return {
        name: install + np.cumsum(yearly + fuel_per_h * hours)
        for name, (_, install, yearly, fuel_per_h) in BACKUPS.items()
    }


def main() -> None:
    """Prints the outages, the temperature each set of heaters holds with each backup, and what the backups cost."""
    hours = OUTAGE_MINUTES / 60
    worst = int(np.argmax(hours))
    print(f"The average customer of Central Maine Power lost power for {hours.mean():.0f} hours a year from")
    print(f"{OUTAGE_YEARS[0]} to {OUTAGE_YEARS[-1]}, in {OUTAGE_COUNTS.mean():.1f} outages.", end=" ")
    print(f"The worst year was {OUTAGE_YEARS[worst]}, with {hours[worst]:.0f} hours.")
    print()
    print(f"Room temperature that the heaters hold in an outage at {OUTAGE_TEMP_F:.0f} F outdoors:")
    print(f"{'':<27}" + "".join(f"{backup:>20}" for backup in BACKUPS))
    for name, by_backup in compute_held_temps().items():
        print(f"{name:<27}" + "".join(f"{f'{temp_f:.0f} F':>20}" for temp_f in by_backup.values()))
    print()
    all_hours = list_outage_hours().sum()
    print(
        f"What being ready costs from {FIRST_YEAR} to {LAST_YEAR}, in which the power is out for {all_hours:.0f} hours:"
    )
    for name, spent in choose_backup_power().items():
        each = f", ${spent[-1] / all_hours:.0f} for each hour without power" if spent[-1] else ""
        print(f"{name:<27}{f'${round(spent[-1], -2):,.0f}':>9}{each}")


if __name__ == "__main__":
    main()
