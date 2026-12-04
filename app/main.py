from contextlib import asynccontextmanager
import re
from time import perf_counter
from uuid import uuid4

import structlog
from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse, PlainTextResponse
from structlog.contextvars import bind_contextvars, clear_contextvars

from app.db import models as db_models
from app.db.database import engine
from app.logging_config import configure_logging, safe_device_id
from app.routes.devices import router
from app.services.device_service import DeviceAlreadyExistsError, DeviceNotFoundError


@asynccontextmanager
async def lifespan(app: FastAPI):
	configure_logging()
	db_models.Base.metadata.create_all(bind=engine)
	for index in db_models.AlertRow.__table__.indexes:
		index.create(bind=engine, checkfirst=True)
	yield


app = FastAPI(title="NetPulse", lifespan=lifespan)
logger = structlog.get_logger("netpulse.main")


_SAFE_REQUEST_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")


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
	return PlainTextResponse("Internal Server Error", status_code=500, headers=headers)


app.include_router(router)