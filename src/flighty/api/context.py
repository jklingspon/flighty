"""What route handlers share: the running app, its scanner and the router they register on."""

from collections.abc import Callable
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request

from flighty.app import App
from flighty.scan.scanner import Scanner


class ModelRouter(APIRouter):
    """Answers with the model a handler's return annotation names, without its unset fields."""

    def add_api_route(self, path: str, endpoint: Callable[..., Any], **options: Any) -> None:
        options["response_model_exclude_unset"] = True
        super().add_api_route(path, endpoint, **options)


def _running_app(request: Request) -> App:
    return request.app.state.flighty


def _running_scanner(request: Request) -> Scanner:
    return request.app.state.scanner


RunningApp = Annotated[App, Depends(_running_app)]
RunningScanner = Annotated[Scanner, Depends(_running_scanner)]
