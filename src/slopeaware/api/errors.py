"""API errors and the JSON body every error response shares."""

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from ..maps.client import GeoServiceError


class ApiError(Exception):
    def __init__(self, status, code, message, details=None):
        self.status, self.code, self.message, self.details = status, code, message, details


def error_response(status, code, message, details=None):
    body = {"error": {"code": code, "message": message, "details": details}}
    return JSONResponse(body, status_code=status)


def add_handlers(app: FastAPI):
    @app.exception_handler(ApiError)
    async def api_error(_, e: ApiError):
        return error_response(e.status, e.code, e.message, e.details)

    @app.exception_handler(RequestValidationError)
    async def invalid(_, e: RequestValidationError):
        details = [{"loc": err["loc"], "msg": err["msg"]} for err in e.errors()]
        return error_response(422, "invalid_request", "The request is not valid", details)

    @app.exception_handler(HTTPException)
    async def http_error(_, e: HTTPException):
        return error_response(e.status_code, "http_error", str(e.detail))

    @app.exception_handler(GeoServiceError)
    async def provider(_, e: GeoServiceError):
        return error_response(502, "provider_error", str(e))
