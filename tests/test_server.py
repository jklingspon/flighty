import pytest
from fastapi.testclient import TestClient

from api_client import QuietScanner, api_client
from flighty.api import server

INDEX_PAGE = "<html>flighty</html>"
SCRIPT = "console.log('flighty')"
ICON = "<svg></svg>"
SECRET = "not for the web"


@pytest.fixture
def web_dir(app):
    directory = app.env.web_dir
    (directory / "assets").mkdir(parents=True)
    (directory / "index.html").write_text(INDEX_PAGE)
    (directory / "assets" / "app.js").write_text(SCRIPT)
    (directory / "favicon.svg").write_text(ICON)
    (directory.parent / "secret.txt").write_text(SECRET)
    return directory


@pytest.fixture
def client(app, web_dir):
    return api_client(app)


def test_the_root_is_the_index_page(client):
    assert client.get("/").text == INDEX_PAGE


def test_built_assets_and_files_beside_the_index_are_served(client):
    assert client.get("/assets/app.js").text == SCRIPT
    assert client.get("/favicon.svg").text == ICON


def test_a_page_of_the_single_page_app_gets_the_index_page(client):
    assert client.get("/route/SAN/NRT").text == INDEX_PAGE
    assert client.get("/assets").text == INDEX_PAGE


def test_a_missing_asset_is_not_found(client):
    assert client.get("/assets/missing.js").status_code == 404


def test_a_path_outside_the_web_directory_gets_the_index_page(client, web_dir):
    escaping = client.get("/%2e%2e/secret.txt")
    assert (web_dir / ".." / "secret.txt").read_text() == SECRET
    assert escaping.text == INDEX_PAGE


def test_a_link_that_leaves_the_web_directory_gets_the_index_page(client, web_dir):
    (web_dir / "shortcut.txt").symlink_to(web_dir.parent / "secret.txt")
    assert client.get("/shortcut.txt").text == INDEX_PAGE


def test_the_api_is_answered_before_the_web_interface(client):
    settings = client.get("/api/settings")
    assert settings.headers["content-type"] == "application/json"
    assert settings.json()["trip.max_stops"] == 2


def test_without_a_built_web_interface_only_the_api_answers(app):
    client = api_client(app)
    assert client.get("/").status_code == 404
    assert client.get("/api/settings").status_code == 200


def test_the_server_listens_where_the_environment_says(app, monkeypatch):
    served = {}

    def serve(api, **options):
        served.update(options, api=api)

    monkeypatch.setattr(server.uvicorn, "run", serve)
    server.run_server(app)
    assert (served["host"], served["port"]) == (app.env.host, app.env.port)
    assert served["api"].state.flighty is app


def test_the_scanner_stops_when_the_server_fails_while_running(app):
    class CountingScanner(QuietScanner):
        running = 0

        def start(self) -> None:
            self.running += 1

        def stop(self) -> None:
            self.running -= 1

    scanner = CountingScanner()

    def fail_while_serving() -> None:
        with TestClient(server.create_api(app, scanner)):
            assert scanner.running == 1
            raise RuntimeError("the server broke")

    with pytest.raises(RuntimeError, match="the server broke"):
        fail_while_serving()
    assert scanner.running == 0
