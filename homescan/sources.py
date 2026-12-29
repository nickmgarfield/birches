"""Downloads public data about an address.

Only the Census Bureau receives the address itself. The other services see which map area is requested. Everything is
cached in data/homescan, which git ignores.

Sources:
  Census Bureau geocoder: approximate coordinates of an address.
  Overture Maps (https://overturemaps.org): address points and building outlines, including those of OpenStreetMap,
    Microsoft and local governments.
  USGS 3D Elevation Program: laser scans from aircraft, on Amazon's public data service.
  USGS NAIP: aerial photos.
  NREL ResStock (https://resstock.nrel.gov): a statistical sample of the homes in each state, and the weather of a
    typical year in each county.
"""

import concurrent.futures
import io
import json
import math
import pathlib
import re
import threading
import urllib.parse
from typing import NamedTuple

import laspy
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pyproj
import requests
import s3fs
import shapely
import urllib3

CACHE_DIR = pathlib.Path(__file__).resolve().parents[1] / "data" / "homescan"
FT_PER_M = 3.28084

_GEOCODER_URL = "https://geocoding.geo.census.gov/geocoder/geographies/onelineaddress"
_LIDAR_INDEX_URL = "https://raw.githubusercontent.com/hobuinc/usgs-lidar/master/boundaries/resources.geojson"
_PHOTO_URL = "https://imagery.nationalmap.gov/arcgis/rest/services/USGSNAIPPlus/ImageServer/exportImage"
_OVERTURE_BUCKET = "overturemaps-us-west-2/release"
_RESSTOCK_URL = (
    "https://oedi-data-lake.s3.amazonaws.com/nrel-pds-building-stock/end-use-load-profiles-for-us-building-stock/2024/"
    "resstock_amy2018_release_2/metadata_and_annual_results/by_state/state%3D{state}/parquet/"
    "{state}_baseline_metadata_and_annual_results.parquet"
)
_COUNTY_WEATHER_URL = (
    "https://oedi-data-lake.s3.amazonaws.com/nrel-pds-building-stock/end-use-load-profiles-for-us-building-stock/2024/"
    "resstock_tmy3_release_2/weather/state%3D{state}/G{state_code}0{county_code}0_TMY3.csv"
)
_TIMEOUT_S = 60
_NOISE_CLASSES = (7, 18)
_index_lock = threading.Lock()


class ScanError(Exception):
    """A problem that the person who entered the address can understand."""


class Place(NamedTuple):
    """Coordinates of an address, in degrees. The county is its five-digit federal code, or empty if unknown."""

    matched_address: str
    number: str
    street: str
    state: str
    longitude: float
    latitude: float
    county: str = ""


class LocalMap:
    """Converts between degrees and feet east and north of a point."""

    def __init__(self, longitude: float, latitude: float):
        """Creates a map centered on a point."""
        definition = f"+proj=aeqd +lat_0={latitude} +lon_0={longitude} +datum=WGS84 +units=m"
        self._crs = pyproj.CRS.from_proj4(definition)
        self._from_degrees = pyproj.Transformer.from_crs(4326, self._crs, always_xy=True)
        self._web = pyproj.Transformer.from_crs(self._crs, 3857, always_xy=True)
        self._from_web = pyproj.Transformer.from_crs(3857, self._crs, always_xy=True)

    def from_degrees(self, geometry):
        """Converts a geometry in degrees to feet.

        Args:
            geometry (shapely.Geometry): A geometry in degrees.

        Returns:
            shapely.Geometry: The geometry in feet from the center.
        """
        return shapely.transform(
            geometry, lambda c: np.column_stack(self._from_degrees.transform(c[:, 0], c[:, 1])) * FT_PER_M
        )

    def compute_web_bounds(self, half_width_ft: float) -> tuple[float, float, float, float]:
        """Computes the web Mercator bounds of a square around the center.

        Args:
            half_width_ft (float): Half the width of the square.

        Returns:
            tuple[float, float, float, float]: West, south, east and north, in web Mercator meters.
        """
        half_m = half_width_ft / FT_PER_M
        x, y = self._web.transform([-half_m, half_m], [-half_m, half_m])
        return x[0], y[0], x[1], y[1]

    def from_web(self, x, y):
        """Converts web Mercator coordinates to feet.

        Args:
            x (float | np.ndarray): Web Mercator meters east.
            y (float | np.ndarray): Web Mercator meters north.

        Returns:
            tuple: Feet east and north of the center.
        """
        x, y = self._from_web.transform(x, y)
        return x * FT_PER_M, y * FT_PER_M


def _create_session() -> requests.Session:
    """Creates a connection that tries again after a brief failure."""
    session = requests.Session()
    retry = urllib3.util.Retry(total=4, backoff_factor=0.5, status_forcelist=(429, 500, 502, 503, 504))
    session.mount("https://", requests.adapters.HTTPAdapter(max_retries=retry, pool_maxsize=16))
    return session


def _get(url: str, **params) -> requests.Response:
    response = _create_session().get(url, params=params or None, timeout=_TIMEOUT_S)
    response.raise_for_status()
    return response


def _cached(name: str, url: str) -> pathlib.Path:
    path = CACHE_DIR / name
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        content = _get(url).content
        partial = path.with_suffix(".partial")
        partial.write_bytes(content)
        partial.rename(path)
    return path


def find_place(address: str) -> Place:
    """Finds the approximate coordinates of an address with the Census Bureau's geocoder.

    Args:
        address (str): Street address in the United States.

    Returns:
        Place: The place, which can be some houses off.

    Raises:
        ScanError: The Census Bureau does not know the address.
    """
    # The weather files use the counties of 2020.
    reply = _get(
        _GEOCODER_URL, address=address, benchmark="Public_AR_Current", vintage="Census2020_Current", layers="Counties",
        format="json",
    ).json()  # fmt: skip
    matches = reply["result"]["addressMatches"]
    if not matches:
        raise ScanError("The Census Bureau does not know this address. Try adding the town, state and ZIP code.")
    match = matches[0]
    parts, matched = match["addressComponents"], match["matchedAddress"]
    line = matched.split(",")[0]
    number, _, street = line.partition(" ")
    point = match["coordinates"]
    counties = match.get("geographies", {}).get("Counties") or [{}]
    return Place(matched, number, street, parts["state"], point["x"], point["y"], counties[0].get("GEOID", ""))


def _overture_filesystem() -> s3fs.S3FileSystem:
    return s3fs.S3FileSystem(anon=True, client_kwargs={"region_name": "us-west-2"})


def _load_overture_index(theme: str, kind: str) -> pd.DataFrame:
    """Loads the area covered by each part of an Overture table. The first use reads them all from the source."""
    with _index_lock:
        files = _overture_filesystem()
        release = max(path.rsplit("/", 1)[-1] for path in files.ls(_OVERTURE_BUCKET))
        path = CACHE_DIR / f"overture-{release}-{kind}.parquet"
        if path.exists():
            return pd.read_parquet(path)

        def read_bounds(name):
            with files.open(name, block_size=2**20) as file:
                metadata = pq.ParquetFile(file).metadata
            names = [metadata.schema.column(i).path for i in range(metadata.num_columns)]
            columns = {key: names.index(f"bbox.{key}") for key in ("xmin", "xmax", "ymin", "ymax")}
            rows = []
            for group in range(metadata.num_row_groups):
                stats = {key: metadata.row_group(group).column(i).statistics for key, i in columns.items()}
                if all(value is not None for value in stats.values()):
                    rows.append(
                        {
                            "file": name,
                            "group": group,
                            "west": stats["xmin"].min,
                            "east": stats["xmax"].max,
                            "south": stats["ymin"].min,
                            "north": stats["ymax"].max,
                        }
                    )
            return rows

        names = files.glob(f"{_OVERTURE_BUCKET}/{release}/theme={theme}/type={kind}/*.parquet")
        with concurrent.futures.ThreadPoolExecutor(16) as pool:
            index = pd.DataFrame([row for rows in pool.map(read_bounds, names) for row in rows])
        path.parent.mkdir(parents=True, exist_ok=True)
        index.to_parquet(path)
        return index


def load_overture(theme: str, kind: str, place: Place, half_width_deg: float = 0.004) -> list[dict]:
    """Loads the Overture features near a place.

    Args:
        theme (str): Theme of the map, such as "buildings".
        kind (str): Type of feature, such as "building".
        place (Place): Center of the area.
        half_width_deg (float): Half the width of the area, in degrees.

    Returns:
        list[dict]: The features, with their geometry as bytes.
    """
    west, east = place.longitude - half_width_deg, place.longitude + half_width_deg
    south, north = place.latitude - half_width_deg, place.latitude + half_width_deg
    index = _load_overture_index(theme, kind)
    parts = index[(index.west <= east) & (index.east >= west) & (index.south <= north) & (index.north >= south)]
    files = _overture_filesystem()

    def read(part):
        with files.open(part.file, block_size=2**22) as file:
            table = pq.ParquetFile(file).read_row_group(part.group)
        box = table["bbox"].combine_chunks()
        keep = (
            (box.field("xmin").to_numpy() <= east) & (box.field("xmax").to_numpy() >= west)
            & (box.field("ymin").to_numpy() <= north) & (box.field("ymax").to_numpy() >= south)
        )  # fmt: skip
        return table.filter(pa.array(keep)).to_pylist()

    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        return [row for rows in pool.map(read, parts.itertuples()) for row in rows]


_STREET_WORDS = {
    "street": "st", "avenue": "ave", "road": "rd", "drive": "dr", "lane": "ln", "court": "ct", "circle": "cir",
    "boulevard": "blvd", "highway": "hwy", "place": "pl", "terrace": "ter", "north": "n", "south": "s", "east": "e",
    "west": "w", "parkway": "pkwy", "square": "sq", "trail": "trl", "route": "rte",
}  # fmt: skip


def simplify_street(name: str) -> str:
    """Shortens a street name so that different spellings of it match.

    Args:
        name (str): Name of the street.

    Returns:
        str: The short name in lower case.
    """
    words = re.sub(r"[^a-z0-9 ]", "", name.lower()).split()
    return " ".join(_STREET_WORDS.get(word, word) for word in words)


def refine_place(place: Place, addresses: list[dict]) -> tuple[Place, bool]:
    """Moves a place to its surveyed address point, if there is one.

    Args:
        place (Place): Approximate place from the geocoder.
        addresses (list[dict]): Address points of Overture near it.

    Returns:
        tuple[Place, bool]: The place, and whether it was surveyed.
    """
    street = simplify_street(place.street)
    for row in addresses:
        if row["number"] == place.number and simplify_street(row["street"] or "") == street:
            point = shapely.from_wkb(row["geometry"])
            return place._replace(longitude=point.x, latitude=point.y), True
    return place, False


def find_lidar_surveys(place: Place) -> list[dict]:
    """Lists the laser surveys that cover a place, newest first.

    Args:
        place (Place): The place.

    Returns:
        list[dict]: Name, web address and year of each survey.
    """
    path = _cached("lidar-surveys.geojson", _LIDAR_INDEX_URL)
    point = shapely.Point(place.longitude, place.latitude)
    surveys = []
    for feature in json.loads(path.read_text())["features"]:
        outline = shapely.make_valid(shapely.from_geojson(json.dumps(feature["geometry"])))
        if outline.distance(point) < 0.002:
            name = feature["properties"]["name"]
            years = [int(year) for year in re.findall(r"(?:19|20)\d\d", name)]
            # Names often end with the year of publication, so the first year is that of the flight.
            year = years[0] if years else None
            surveys.append({"name": name, "url": feature["properties"]["url"], "year": year})
    return sorted(surveys, key=lambda survey: survey["year"] or 0, reverse=True)


def load_lidar(survey: dict, place: Place, half_width_ft: float = 150.0) -> pd.DataFrame:
    """Loads the laser points in a square around a place, from the cache if possible.

    Args:
        survey (dict): One of find_lidar_surveys.
        place (Place): Center of the square.
        half_width_ft (float): Half the width of the square.

    Returns:
        pd.DataFrame: The points, as from download_lidar.
    """
    name = f"{survey['name']}-{place.longitude:.6f}-{place.latitude:.6f}-{half_width_ft:.0f}.parquet"
    path = CACHE_DIR / "scans" / name
    if path.exists():
        return pd.read_parquet(path)
    points = download_lidar(survey, LocalMap(place.longitude, place.latitude), half_width_ft)
    path.parent.mkdir(parents=True, exist_ok=True)
    points.to_parquet(path)
    return points


def download_lidar(survey: dict, local_map: LocalMap, half_width_ft: float = 150.0) -> pd.DataFrame:
    """Downloads the laser points in a square around the center of the map.

    Args:
        survey (dict): One of the surveys from find_lidar_surveys.
        local_map (LocalMap): Map centered on the house.
        half_width_ft (float): Half the width of the square.

    Returns:
        pd.DataFrame: A table with the position of each point in feet and its class, where 2 is ground.

    Raises:
        ScanError: The survey uses a map projection that cannot be read.
    """
    base_url = survey["url"].removesuffix("ept.json")
    session = _create_session()

    def get(path):
        response = session.get(base_url + path, timeout=_TIMEOUT_S)
        response.raise_for_status()
        return response

    info = get("ept.json").json()
    if str(info["srs"].get("horizontal")) != "3857":
        raise ScanError(f"The laser survey {survey['name']} uses a map projection that is not supported.")
    west, south, east, north = local_map.compute_web_bounds(half_width_ft)
    origin_x, origin_y = info["bounds"][0], info["bounds"][1]
    width = info["bounds"][3] - origin_x

    def is_near(key):
        depth, column, row, _ = map(int, key.split("-"))
        size = width / 2**depth
        x, y = origin_x + column * size, origin_y + row * size
        return x <= east and x + size >= west and y <= north and y + size >= south

    # The points are stored in a tree of boxes. Some branches list their contents in files of their own.
    boxes, pages = set(), ["0-0-0-0"]
    with concurrent.futures.ThreadPoolExecutor(12) as pool:
        while pages:
            contents = list(pool.map(lambda key: get(f"ept-hierarchy/{key}.json").json(), pages))
            pages = []
            for content in contents:
                for key, count in content.items():
                    if is_near(key):
                        if count == -1:
                            pages.append(key)
                        elif count > 0:
                            boxes.add(key)

        def read(key):
            points = laspy.read(io.BytesIO(get(f"ept-data/{key}.laz").content))
            x, y = np.asarray(points.x), np.asarray(points.y)
            keep = (x >= west) & (x <= east) & (y >= south) & (y <= north)
            east_ft, north_ft = local_map.from_web(x[keep], y[keep])
            return pd.DataFrame(
                {
                    "x": east_ft,
                    "y": north_ft,
                    "z": np.asarray(points.z)[keep] * FT_PER_M,
                    "kind": np.asarray(points.classification)[keep],
                }
            )

        tables = list(pool.map(read, sorted(boxes)))
    if not tables:
        return pd.DataFrame(columns=["x", "y", "z", "kind"], dtype=float)
    points = pd.concat(tables, ignore_index=True)
    return points[~points["kind"].isin(_NOISE_CLASSES)].reset_index(drop=True)


def load_photo(local_map: LocalMap, half_width_ft: float = 110.0) -> bytes:
    """Loads an aerial photo of a square around the center of the map, as a JPEG image with north up.

    Args:
        local_map (LocalMap): Map around the house.
        half_width_ft (float): Half the width of the square.

    Returns:
        bytes: The JPEG file.

    Raises:
        ScanError: The photo is not available.
    """
    bounds = ",".join(f"{value:.2f}" for value in local_map.compute_web_bounds(half_width_ft))
    response = _get(
        _PHOTO_URL, bbox=bounds, bboxSR=3857, imageSR=3857, size="900,900", format="jpg", f="image",
        interpolation="RSP_BilinearInterpolation",
    )  # fmt: skip
    if not response.headers.get("content-type", "").startswith("image/"):
        raise ScanError("The aerial photo is not available.")
    return response.content


def load_state_homes(state: str) -> pd.DataFrame:
    """Loads the statistical sample of the homes in a state.

    Args:
        state (str): Two letters.

    Returns:
        pd.DataFrame: One row for each home.

    Raises:
        ScanError: The state is unknown.
    """
    if not re.fullmatch(r"[A-Z]{2}", state):
        raise ScanError("The state of this address is unknown.")
    path = _cached(f"resstock-{state}.parquet", _RESSTOCK_URL.format(state=urllib.parse.quote(state)))
    homes = pd.read_parquet(path)
    return homes[[name for name in homes if name.startswith("in.")]]


def load_typical_year(place: Place) -> pd.DataFrame | None:
    """Loads the hourly weather of a typical year in the county.

    Args:
        place (Place): The place.

    Returns:
        pd.DataFrame | None: The weather, or None if there is no file for the county.
    """
    if not re.fullmatch(r"[0-9]{5}", place.county) or not re.fullmatch(r"[A-Z]{2}", place.state):
        return None
    url = _COUNTY_WEATHER_URL.format(state=place.state, state_code=place.county[:2], county_code=place.county[2:])
    try:
        return pd.read_csv(_cached(f"weather-{place.county}.csv", url))
    except requests.HTTPError:
        return None


def compute_distance_ft(first: Place, second: Place) -> float:
    """Computes the distance between two nearby places.

    Args:
        first (Place): One place.
        second (Place): The other place.

    Returns:
        float: Distance in feet.
    """
    x = math.radians(second.longitude - first.longitude) * math.cos(math.radians(first.latitude))
    y = math.radians(second.latitude - first.latitude)
    return math.hypot(x, y) * 6_371_000 * FT_PER_M
