"""Asks the running server whether its scanner lanes still make progress, for Docker."""

import sys
import urllib.error
import urllib.request

from flighty.config import load_env

TIMEOUT_S = 5.0
EVERY_ADDRESS = "0.0.0.0"
LOOPBACK = "127.0.0.1"


def reachable_host(bound_host: str) -> str:
    """The address to ask a server bound to the given one."""
    return LOOPBACK if bound_host == EVERY_ADDRESS else bound_host


def is_healthy(host: str, port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://{host}:{port}/api/health", timeout=TIMEOUT_S):
            return True
    except (urllib.error.URLError, TimeoutError):
        return False


def main() -> None:
    env = load_env()
    sys.exit(0 if is_healthy(reachable_host(env.host), env.port) else 1)


if __name__ == "__main__":
    main()
