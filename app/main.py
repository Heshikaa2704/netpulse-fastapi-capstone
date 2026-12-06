from contextlib import asynccontextmanager
import re
from time import perf_counter
from uuid import uuid4

import structlog
from fastapi import FastAPI, Request, Response, status
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse
from structlog.contextvars import bind_contextvars, clear_contextvars

from app.config import get_settings
from app.db.database import engine
from app.db.migrations import initialize_database
from app.logging_config import configure_logging, safe_device_id
from app.routes.auth import router as auth_router
from app.routes.devices import router
from app.services.device_service import DeviceAlreadyExistsError, DeviceNotFoundError


@asynccontextmanager
async def lifespan(app: FastAPI):
	configure_logging()
	initialize_database(engine)
	yield


app = FastAPI(title="NetPulse", lifespan=lifespan)
app.add_middleware(
	CORSMiddleware,
	allow_origins=list(get_settings().cors_origins),
	allow_credentials=False,
	allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
	allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
)
logger = structlog.get_logger("netpulse.main")


_SAFE_REQUEST_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")


def apply_security_headers(response: Response, request: Request) -> None:
	response.headers["X-Content-Type-Options"] = "nosniff"
	response.headers["X-Frame-Options"] = "DENY"
	response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
	response.headers["Cache-Control"] = "no-store"
	if request.url.scheme == "https":
		response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, error: RequestValidationError):
	if request.url.path == "/auth/login":
		return JSONResponse(status_code=422, content={"detail": "Invalid login request"})
	return await request_validation_exception_handler(request, error)


@app.middleware("http")
async def request_id_middleware(request: Request, call_next):
	clear_contextvars()
	started = perf_counter()
	provided_id = request.headers.get("X-Request-ID", "")
	request_id = provided_id if _SAFE_REQUEST_ID.fullmatch(provided_id) else uuid4().hex
	request.state.request_id = request_id
	bind_contextvars(request_id=request_id)
	status_code = 500
	try:
		response = await call_next(request)
		status_code = response.status_code
		response.headers["X-Request-ID"] = request_id
		apply_security_headers(response, request)
		return response
	except Exception as error:
		logger.exception("request_failed", error_type=type(error).__name__)
		raise
	finally:
		try:
			route = request.scope.get("route")
			path = getattr(route, "path", None) or request.url.path
			logger.info("request_completed", method=request.method, path=path, status_code=status_code, duration_ms=round((perf_counter() - started) * 1000, 3))
		finally:
			clear_contextvars()


@app.exception_handler(DeviceAlreadyExistsError)
async def device_already_exists_handler(request: Request, error: DeviceAlreadyExistsError) -> JSONResponse:
	logger.warning("device_already_exists", error_type=type(error).__name__, device_id=safe_device_id(error.device_id))
	return JSONResponse(status_code=status.HTTP_409_CONFLICT, content={"detail": str(error)})


@app.exception_handler(DeviceNotFoundError)
async def device_not_found_handler(request: Request, error: DeviceNotFoundError) -> JSONResponse:
	logger.warning("device_not_found", error_type=type(error).__name__, device_id=safe_device_id(error.device_id))
	return JSONResponse(status_code=status.HTTP_404_NOT_FOUND, content={"detail": str(error)})


@app.exception_handler(Exception)
async def unexpected_error_handler(request: Request, error: Exception) -> PlainTextResponse:
	request_id = getattr(request.state, "request_id", None)
	headers = {"X-Request-ID": request_id} if request_id else None
	response = PlainTextResponse("Internal Server Error", status_code=500, headers=headers)
	apply_security_headers(response, request)
	return response


app.include_router(auth_router)
app.include_router(router)