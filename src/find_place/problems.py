"""RFC 9457 problem details: every non-2xx response has the same shape.

    {"type": "about:blank", "title": "Not Found", "status": 404,
     "detail": "<human-readable>", "code": "<machine-readable>", ...extensions}

Clients branch on ``code``; ``detail`` is for people and may change wording.
"""

import logging
from collections.abc import Mapping
from http import HTTPStatus
from typing import Any

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from starlette.exceptions import HTTPException as StarletteHTTPException

from find_place.errors import UpstreamError

MEDIA_TYPE = "application/problem+json"
log = logging.getLogger("find_place")


class Problem(BaseModel):
    """Schema shown in Swagger for every error response."""

    model_config = ConfigDict(extra="allow")

    type: str = "about:blank"
    title: str = Field(description="HTTP status phrase.")
    status: int
    detail: str = Field(description="Human-readable explanation.")
    code: str = Field(description="Stable machine-readable error code.")


def problem_body(status: int, code: str, detail: str, **extensions: Any) -> dict[str, Any]:
    body = {
        "type": "about:blank",
        "title": HTTPStatus(status).phrase,
        "status": status,
        "detail": detail,
        "code": code,
    }
    return body | jsonable_encoder(extensions)


class ApiProblem(Exception):
    """Raise anywhere in a request to answer with a problem document."""

    def __init__(
        self,
        status: int,
        code: str,
        detail: str,
        *,
        headers: Mapping[str, str] | None = None,
        **extensions: Any,
    ) -> None:
        super().__init__(detail)
        self.status = status
        self.headers = dict(headers or {})
        self.body = problem_body(status, code, detail, **extensions)


def problem_response(
    status: int, code: str, detail: str, headers: Mapping[str, str] | None = None, **ext: Any
) -> JSONResponse:
    return JSONResponse(
        problem_body(status, code, detail, **ext),
        status_code=status,
        headers=dict(headers or {}),
        media_type=MEDIA_TYPE,
    )


def responses(*statuses: int) -> dict[int | str, dict[str, Any]]:
    """OpenAPI ``responses=`` entries documenting the given error statuses."""
    return {s: {"model": Problem, "description": HTTPStatus(s).phrase} for s in statuses}


def install(app: FastAPI) -> None:
    # The decorator form keeps each handler's own exception type; add_exception_handler is
    # typed for handlers that accept any Exception.
    app.exception_handler(ApiProblem)(_api_problem)
    app.exception_handler(RequestValidationError)(_validation)
    app.exception_handler(StarletteHTTPException)(_http)
    app.exception_handler(UpstreamError)(_upstream)
    app.exception_handler(Exception)(_unexpected)
    _document_problem_media_type(app)


def _api_problem(request: Request, error: ApiProblem) -> JSONResponse:
    return JSONResponse(
        error.body, status_code=error.status, headers=error.headers, media_type=MEDIA_TYPE
    )


def _validation(request: Request, error: RequestValidationError) -> JSONResponse:
    # Only location, message and type: echoing the rejected input back is not needed.
    errors = [{"loc": list(e["loc"]), "msg": e["msg"], "type": e["type"]} for e in error.errors()]
    return problem_response(422, "validation_error", errors[0]["msg"], errors=errors)


def _http(request: Request, error: StarletteHTTPException) -> JSONResponse:
    phrase = HTTPStatus(error.status_code).phrase
    detail = error.detail if isinstance(error.detail, str) else phrase
    code = phrase.lower().replace(" ", "_").replace("-", "_")
    return problem_response(error.status_code, code, detail, error.headers)


def _upstream(request: Request, error: UpstreamError) -> JSONResponse:
    log.warning("upstream failure: %s", error)
    return problem_response(
        502,
        "upstream_error",
        f"{error.service} did not answer usefully; try again later.",
        service=error.service,
    )


def _unexpected(request: Request, error: Exception) -> JSONResponse:
    # No logging here: Starlette re-raises after sending this, so the server logs the traceback.
    return problem_response(500, "internal_error", "Something went wrong on our side.")


def _document_problem_media_type(app: FastAPI) -> None:
    """FastAPI documents every response as application/json; error bodies are problem+json."""
    build = app.openapi

    def openapi() -> dict[str, Any]:
        if app.openapi_schema is None:
            schema = build()
            for operations in schema.get("paths", {}).values():
                for operation in operations.values():
                    for status, response in operation.get("responses", {}).items():
                        content = response.get("content", {})
                        if status[0] in "45" and "application/json" in content:
                            content[MEDIA_TYPE] = content.pop("application/json")
            app.openapi_schema = schema
        return app.openapi_schema

    app.openapi = openapi
