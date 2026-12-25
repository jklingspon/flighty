"""The HTTP API over the test app, with a scanner that only counts what it is asked."""

from fastapi.testclient import TestClient

from flighty.api.server import create_api
from flighty.app import App

ARMS_BUILT = 3


class QuietScanner:
    def __init__(self) -> None:
        self.arm_rebuilds = 0

    def invalidate_arms(self) -> None:
        self.arm_rebuilds += 1

    def arm_count(self) -> int:
        return ARMS_BUILT


def api_client(app: App, scanner: QuietScanner | None = None) -> TestClient:
    return TestClient(create_api(app, scanner or QuietScanner()))
