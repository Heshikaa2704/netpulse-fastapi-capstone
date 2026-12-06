from typing import Annotated, Literal

import structlog
from fastapi import APIRouter, Depends, Query, status

from app.db.database import SessionDependency
from app.logging_config import safe_device_id
from app.models import AlertResponse, DeviceAnalyticsResponse, DeviceCreate, DeviceResponse, DeviceStatus, DeviceSummary, DeviceType, ProbeResponse, StatusUpdate
from app.repositories.analytics_repository import AnalyticsRepository
from app.repositories.sqlalchemy_device_repository import SQLAlchemyDeviceRepository
from app.security import get_current_user, require_admin
from app.services.device_service import DeviceService
from app.services.probe import simulate_device_probe


router = APIRouter()
logger = structlog.get_logger("netpulse.routes.devices")


def get_device_service(session: SessionDependency) -> DeviceService:
    return DeviceService(SQLAlchemyDeviceRepository(session))


Service = Annotated[DeviceService, Depends(get_device_service)]


@router.get("/health", response_model=dict[str, Literal["ok"]])
def health() -> dict[str, Literal["ok"]]:
    return {"status": "ok"}


@router.post(
    "/devices",
    dependencies=[Depends(require_admin)],
    response_model=DeviceResponse,
    status_code=status.HTTP_201_CREATED,
    responses={409: {"description": "Device ID already exists"}},
)
def create_device(data: DeviceCreate, service: Service) -> DeviceResponse:
    logger.info("device_registration_requested", device_id=safe_device_id(data.device_id))
    return service.register(data)


@router.get("/devices", response_model=list[DeviceResponse], dependencies=[Depends(get_current_user)])
def list_devices(
    service: Service,
    status: DeviceStatus | None = None,
    device_type: DeviceType | None = None,
    search: str | None = None,
    limit: Annotated[int | None, Query(ge=1, le=100)] = None,
    offset: Annotated[int | None, Query(ge=0)] = None,
) -> list[DeviceResponse]:
    return service.list(status=status, device_type=device_type, search=search, limit=limit, offset=offset)


@router.get("/devices/summary", response_model=DeviceSummary, dependencies=[Depends(get_current_user)])
def get_device_summary(service: Service) -> DeviceSummary:
    return service.get_device_summary()


@router.get("/analytics/devices", response_model=DeviceAnalyticsResponse, dependencies=[Depends(get_current_user)])
def get_device_analytics(session: SessionDependency) -> DeviceAnalyticsResponse:
    return AnalyticsRepository(session).get_device_analytics()


@router.get(
    "/devices/{device_id}",
    dependencies=[Depends(get_current_user)],
    response_model=DeviceResponse,
    responses={404: {"description": "Device not found"}},
)
def get_device(device_id: str, service: Service) -> DeviceResponse:
    return service.get(device_id)


@router.patch(
    "/devices/{device_id}/status",
    dependencies=[Depends(require_admin)],
    response_model=DeviceResponse,
    responses={404: {"description": "Device not found"}},
)
def update_status(device_id: str, data: StatusUpdate, service: Service) -> DeviceResponse:
    return service.update_status(device_id, data.status)


@router.get(
    "/devices/{device_id}/probe",
    dependencies=[Depends(get_current_user)],
    response_model=ProbeResponse,
    responses={404: {"description": "Device not found"}},
)
async def probe_device(device_id: str, service: Service) -> dict[str, str | bool]:
    service.get(device_id)
    return await simulate_device_probe(device_id)


@router.get("/alerts", response_model=list[AlertResponse], dependencies=[Depends(get_current_user)])
def list_alerts(service: Service) -> list[AlertResponse]:
    return service.list_alerts()