"""The HTTP application: the API routes, the scanner's lifetime and the static web interface."""

from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from flighty.api import action_routes, booking_routes, group_routes, read_routes, rule_routes
from flighty.api.context import UNPROCESSABLE
from flighty.app import App
from flighty.scan.scanner import Scanner

ROUTERS = (
    read_routes.router,
    group_routes.router,
    rule_routes.router,
    booking_routes.router,
    action_routes.router,
)
Lifespan = Callable[[FastAPI], AbstractAsyncContextManager[None]]


def run_server(app: App) -> None:
    api = create_api(app, Scanner(app))
    uvicorn.run(api, host=app.env.host, port=app.env.port, log_level="warning")


def create_api(app: App, scanner: Scanner) -> FastAPI:
    api = FastAPI(
        title="flighty",
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
        lifespan=_scanning(scanner),
    )
    api.state.flighty = app
    api.state.scanner = scanner
    api.add_exception_handler(RequestValidationError, _unprocessable)
    for router in ROUTERS:
        api.include_router(router)
    _add_static_files(api, Path(app.env.web_dir))
    return api


def _unprocessable(_: Request, error: RequestValidationError) -> JSONResponse:
    """Answers 422 with one sentence per misfit, which the interface shows as it is."""
    misfits = [_misfit(problem) for problem in error.errors()]
    return JSONResponse({"detail": ". ".join(misfits)}, status_code=UNPROCESSABLE)


def _misfit(problem: dict[str, Any]) -> str:
    _, *path = problem["loc"]
    field = ".".join(str(step) for step in path)
    message = problem["msg"].removeprefix("Value error, ")
    return f"{field}: {message}" if field else message


def _scanning(scanner: Scanner) -> Lifespan:
    """The scanner runs for as long as the server does and stops with it."""

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        scanner.start()
        try:
            yield
        finally:
            scanner.stop()

    return lifespan


def _add_static_files(api: FastAPI, web_dir: Path) -> None:
    if not (web_dir / "index.html").exists():
        return
    api.mount("/assets", StaticFiles(directory=web_dir / "assets"), name="assets")

    @api.get("/{path:path}")
    def single_page_app(path: str) -> FileResponse:
        candidate = web_dir / path
        if path and candidate.is_file() and web_dir in candidate.resolve().parents:
            return FileResponse(candidate)
        return FileResponse(web_dir / "index.html")
