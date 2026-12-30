import httpx
import pytest

from flighty.geo import AirportIndex, importer
from flighty.geo.importer import SOURCE_BASE, import_reference_data
from reference_files import COMMERCIAL_AIRPORTS, FILES, write_reference_files


class Download:
    """Stands in for httpx.get and answers each address with a file or a status."""

    def __init__(self, status_code: int = 200) -> None:
        self.status_code = status_code
        self.addresses = []

    def __call__(self, address: str, **options) -> httpx.Response:
        self.addresses.append(address)
        filename = address.rsplit("/", 1)[-1]
        request = httpx.Request("GET", address)
        return httpx.Response(self.status_code, text=FILES[filename], request=request)


@pytest.fixture
def download(monkeypatch):
    fake = Download()
    monkeypatch.setattr(importer.httpx, "get", fake)
    return fake


@pytest.fixture
def cache_dir(tmp_path):
    return tmp_path / "ref"


def imported_airports(app, cache_dir) -> AirportIndex:
    import_reference_data(app.db, cache_dir)
    return AirportIndex.load(app.db)


def test_reference_files_are_downloaded_once_and_kept(app, cache_dir, download):
    assert import_reference_data(app.db, cache_dir) == len(COMMERCIAL_AIRPORTS)
    assert import_reference_data(app.db, cache_dir) == len(COMMERCIAL_AIRPORTS)
    names = ("countries.csv", "regions.csv", "airports.csv")
    assert download.addresses == [f"{SOURCE_BASE}/{name}" for name in names]
    assert (cache_dir / "airports.csv").read_text() == FILES["airports.csv"]


def test_files_already_in_the_cache_are_read_without_a_download(app, cache_dir, download):
    write_reference_files(cache_dir)
    airports = imported_airports(app, cache_dir)
    assert download.addresses == []
    assert "NRT" in airports


def test_only_airports_with_a_code_a_schedule_and_a_known_continent_are_kept(
    app, cache_dir, download
):
    airports = imported_airports(app, cache_dir)
    assert {airport.iata for airport in airports.all()} == COMMERCIAL_AIRPORTS


def test_an_import_replaces_the_airports_stored_before(app, cache_dir, download):
    assert "LAX" in app.index
    assert "LAX" not in imported_airports(app, cache_dir)


def test_an_airport_is_stored_with_its_place_and_size(app, cache_dir, download):
    san_diego = imported_airports(app, cache_dir).get("SAN")
    assert (san_diego.name, san_diego.city) == ("San Diego Intl", "San Diego")
    assert (san_diego.country_code, san_diego.country) == ("US", "United States")
    assert (san_diego.continent, san_diego.region) == ("NA", "California")
    assert san_diego.size == "large"
    assert (san_diego.lat, san_diego.lon) == (32.73, -117.19)


def test_the_city_is_the_metro_name_then_the_town_then_the_airport_name(app, cache_dir, download):
    airports = imported_airports(app, cache_dir)
    assert airports.get("NRT").city == "Tokyo"
    assert airports.get("AVX").city == "Avalon"
    assert airports.get("OKD").city == "Okadama"


def test_a_country_missing_from_the_country_file_keeps_its_code(app, cache_dir, download):
    assert imported_airports(app, cache_dir).get("PRN").country == "XK"


def test_an_airport_in_an_unlisted_region_is_kept_without_one(app, cache_dir, download):
    assert imported_airports(app, cache_dir).get("OKD").region == ""


def test_medium_and_small_airports_keep_their_size(app, cache_dir, download):
    airports = imported_airports(app, cache_dir)
    assert (airports.get("OKD").size, airports.get("AVX").size) == ("medium", "small")


def test_a_failed_download_keeps_the_stored_airports_and_caches_nothing(
    app, cache_dir, monkeypatch
):
    monkeypatch.setattr(importer.httpx, "get", Download(status_code=503))
    with pytest.raises(httpx.HTTPStatusError):
        import_reference_data(app.db, cache_dir)
    assert len(AirportIndex.load(app.db).all()) == len(app.index.all())
    assert list(cache_dir.iterdir()) == []


def test_a_broken_airport_row_stores_nothing(app, cache_dir, download):
    write_reference_files(cache_dir)
    with (cache_dir / "airports.csv").open("a") as airports_file:
        airports_file.write("large_airport,No Position,north,west,EU,FR,FR-IDF,Paris,yes,XPO\n")
    with pytest.raises(ValueError, match="north"):
        import_reference_data(app.db, cache_dir)
    assert "LAX" in AirportIndex.load(app.db)
