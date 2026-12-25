import runpy
import sys
import urllib.error
import urllib.request

import pytest

from api_client import QuietScanner, api_client
from flighty import healthcheck
from flighty.scan.scanner import LANE_STALLED_AFTER_S

HOST = "192.0.2.7"
PORT = 8799
VALIDATED_ROUTES = ("/api/deals", "/api/route", "/api/fare/check", "/api/rules/{rule_id}")
UNVALIDATED_ROUTES = ("/api/overview", "/api/health", "/api/system")


class Answer:
    def __enter__(self) -> "Answer":
        return self

    def __exit__(self, *_: object) -> None:
        return None


def test_health_names_each_lane_and_how_long_it_has_been_quiet(app):
    response = api_client(app).get("/api/health")
    assert response.status_code == 200
    assert response.json() == {
        "ok": True,
        "lanes": [
            {"lane": "google", "quiet_s": 2.0, "ok": True},
            {"lane": "maintenance", "quiet_s": 4.0, "ok": True},
        ],
    }


def test_health_is_unavailable_once_a_lane_has_stalled(app):
    scanner = QuietScanner()
    scanner.google_quiet_s = LANE_STALLED_AFTER_S + 1
    response = api_client(app, scanner).get("/api/health")
    lanes = {lane["lane"]: lane["ok"] for lane in response.json()["lanes"]}
    assert response.status_code == 503
    assert (response.json()["ok"], lanes) == (False, {"google": False, "maintenance": True})


def test_health_answers_without_the_database(app):
    client = api_client(app)
    app.db.conn.close()
    assert client.get("/api/health").status_code == 200


def openapi_paths(app) -> dict:
    return api_client(app).get("/api/openapi.json").json()["paths"]


def answers_to(operations: dict) -> dict:
    """The answers of every method of a path, by status."""
    answers = {}
    for operation in operations.values():
        answers |= operation["responses"]
    return answers


def test_openapi_describes_the_422_answer_as_one_detail_sentence(app):
    document = api_client(app).get("/api/openapi.json").json()
    unprocessable = document["components"]["schemas"]["Unprocessable"]
    assert unprocessable["properties"] == {"detail": {"title": "Detail", "type": "string"}}
    assert "HTTPValidationError" not in document["components"]["schemas"]
    for path in VALIDATED_ROUTES:
        described = answers_to(document["paths"][path])["422"]
        schema = described["content"]["application/json"]["schema"]
        assert schema == {"$ref": "#/components/schemas/Unprocessable"}


def test_routes_that_read_nothing_from_the_request_declare_no_422(app):
    paths = openapi_paths(app)
    for path in UNVALIDATED_ROUTES:
        assert "422" not in answers_to(paths[path])


def test_the_server_sends_a_422_in_the_described_shape(app):
    response = api_client(app).get("/api/route")
    assert response.status_code == 422
    assert set(response.json()) == {"detail"}
    assert isinstance(response.json()["detail"], str)


def test_the_docker_check_passes_while_the_server_reports_health(monkeypatch):
    asked = []

    def healthy(url: str, timeout: float) -> Answer:
        asked.append(url)
        return Answer()

    monkeypatch.setattr(urllib.request, "urlopen", healthy)
    assert healthcheck.is_healthy(HOST, PORT)
    assert asked == [f"http://{HOST}:{PORT}/api/health"]


@pytest.mark.parametrize("failure", [urllib.error.URLError("refused"), TimeoutError()])
def test_the_docker_check_fails_when_the_server_is_stalled_or_silent(monkeypatch, failure):
    def unreachable(url: str, timeout: float) -> Answer:
        raise failure

    monkeypatch.setattr(urllib.request, "urlopen", unreachable)
    assert not healthcheck.is_healthy(HOST, PORT)


@pytest.mark.parametrize(("is_healthy", "exit_code"), [(True, 0), (False, 1)])
def test_the_docker_check_exits_with_the_health_of_the_configured_port(
    monkeypatch, is_healthy, exit_code
):
    checked = []

    def checked_health(host: str, port: int) -> bool:
        checked.append((host, port))
        return is_healthy

    monkeypatch.setenv("FLIGHTY_HOST", HOST)
    monkeypatch.setenv("FLIGHTY_PORT", str(PORT))
    monkeypatch.setattr(healthcheck, "is_healthy", checked_health)
    with pytest.raises(SystemExit) as stopped:
        healthcheck.main()
    assert (stopped.value.code, checked) == (exit_code, [(HOST, PORT)])


@pytest.mark.parametrize(
    ("bound", "asked"), [("0.0.0.0", "127.0.0.1"), (HOST, HOST), ("127.0.0.1", "127.0.0.1")]
)
def test_a_server_bound_to_every_address_is_asked_on_loopback(bound, asked):
    assert healthcheck.reachable_host(bound) == asked


def test_run_as_a_module_the_docker_check_exits_non_zero_when_nothing_answers(monkeypatch):
    def unreachable(url: str, timeout: float) -> Answer:
        raise urllib.error.URLError("refused")

    monkeypatch.setattr(urllib.request, "urlopen", unreachable)
    monkeypatch.delitem(sys.modules, "flighty.healthcheck")
    with pytest.raises(SystemExit) as stopped:
        runpy.run_module("flighty.healthcheck", run_name="__main__")
    assert stopped.value.code == 1
