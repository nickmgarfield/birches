"""Studies that fit the models of the `birches` package to published measurements and test their accuracy.

Each one prints its results when run, for example with `python -m studies.validate_boiler`.
"""

import pathlib

import pandas as pd

DATA_DIR = pathlib.Path(__file__).parents[1] / "data"
EXAMPLE_DIR = pathlib.Path(__file__).parents[1] / "example"


def load_table(name: str, **options) -> pd.DataFrame:
    """Loads a table of measurements from data/.

    Args:
        name (str): Name of the file.
        **options (object): Options of pandas.read_csv.

    Returns:
        pd.DataFrame: The table.
    """
    return pd.read_csv(DATA_DIR / name, comment="#", **options)
