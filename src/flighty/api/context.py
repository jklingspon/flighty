"""What route handlers share: the running app, its scanner and the router they register on."""

from collections.abc import Callable
from typing import Annotated, Any, get_type_hints

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel

from flighty.app import App
from flighty.scan.scanner import Scanner

UNPROCESSABLE = 422


class Unprocessable(BaseModel):
    """The answer to a request that does not fit, as one sentence per misfit."""

    detail: str


class ModelRouter(APIRouter):
    """Answers with the model a handler's return annotation names, without its unset fields."""

    def add_api_route(self, path: str, endpoint: Callable[..., Any], **options: Any) -> None:
        options["response_model_exclude_unset"] = True
        if _reads_the_request(endpoint):
            options["responses"] = {UNPROCESSABLE: {"model": Unprocessable}}
        super().add_api_route(path, endpoint, **options)


def _running_app(request: Request) -> App:
    return request.app.state.flighty


def _running_scanner(request: Request) -> Scanner:
    return request.app.state.scanner


RunningApp = Annotated[App, Depends(_running_app)]
RunningScanner = Annotated[Scanner, Depends(_running_scanner)]
HANDED_IN = (RunningApp, RunningScanner, Response)


def _reads_the_request(endpoint: Callable[..., Any]) -> bool:
    """Whether the handler takes a path, query or body value that validation can refuse."""
    hints = get_type_hints(endpoint, include_extras=True)
    hints.pop("return", None)
    return any(hint not in HANDED_IN for hint in hints.values())
