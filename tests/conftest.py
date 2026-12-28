"""Makes the tests use the example house, even if my-house/ exists."""

import os
import pathlib

os.environ["HOUSE_DIR"] = str(pathlib.Path(__file__).parents[1] / "example")
