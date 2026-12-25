"""Asks the running server whether its scanner lanes still make progress, for Docker."""

import sys
import urllib.error
import urllib.request

from flighty.config import load_env

TIMEOUT_S = 5.0


def is_healthy(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=TIMEOUT_S):
            return True
    except (urllib.error.URLError, TimeoutError):
        return False


def main() -> None:
    sys.exit(0 if is_healthy(load_env().port) else 1)


if __name__ == "__main__":
    main()
