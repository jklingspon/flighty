"""The HTTP API over the test app, with a scanner that only counts what it is asked."""

from fastapi.testclient import TestClient

from flighty.api.server import create_api
from flighty.app import App
from flighty.scan.scanner import LaneHealth, lane_health

ARMS_BUILT = 3


class QuietScanner:
    def __init__(self) -> None:
        self.arm_rebuilds = 0
        self.google_quiet_s = 2.0

    def invalidate_arms(self) -> None:
        self.arm_rebuilds += 1

    def arm_count(self) -> int:
        return ARMS_BUILT

    def lane_health(self) -> list[LaneHealth]:
        return [lane_health("google", self.google_quiet_s), lane_health("maintenance", 4.0)]


def api_client(app: App, scanner: QuietScanner | None = None) -> TestClient:
    return TestClient(create_api(app, scanner or QuietScanner()))
