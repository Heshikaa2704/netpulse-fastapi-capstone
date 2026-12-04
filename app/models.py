from datetime import datetime
from ipaddress import IPv4Address
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


DeviceType = Literal["router", "switch", "server"]
DeviceStatus = Literal["online", "offline"]


class DeviceCreate(BaseModel):
    model_config = ConfigDict(json_schema_extra={"examples": [{
        "device_id": "RTR-101",
        "name": "Branch Router",
        "device_type": "router",
        "ip_address": "192.168.10.1",
        "status": "online",
    }]})

    device_id: str
    name: str = Field(min_length=1)
    device_type: DeviceType
    ip_address: IPv4Address
    status: DeviceStatus = "online"


class DeviceResponse(DeviceCreate):
    pass


class StatusUpdate(BaseModel):
    model_config = ConfigDict(json_schema_extra={"examples": [{"status": "offline"}]})

    status: DeviceStatus


class AlertResponse(BaseModel):
    device_id: str
    message: str
    timestamp: datetime


class DeviceSummary(BaseModel):
    total_devices: int
    online_count: int
    offline_count: int
    device_types: list[DeviceType]


class DeviceAnalyticsTotals(BaseModel):
    total_devices: int
    online_count: int
    offline_count: int


class DeviceTypeAnalytics(BaseModel):
    device_type: DeviceType
    total: int
    online: int
    offline: int


class DeviceAlertCount(BaseModel):
    device_id: str
    device_name: str
    alert_count: int


class LatestDeviceAlert(BaseModel):
    id: int
    device_id: str
    device_name: str
    message: str
    timestamp: datetime


class AlertAnalyticsTotals(BaseModel):
    total_alerts: int
    repeated_device_count: int


class DeviceAnalyticsResponse(BaseModel):
    device_totals: DeviceAnalyticsTotals
    device_type_counts: list[DeviceTypeAnalytics]
    alert_totals: AlertAnalyticsTotals
    alert_counts_by_device: list[DeviceAlertCount]
    repeated_alert_devices: list[DeviceAlertCount]
    latest_alerts: list[LatestDeviceAlert]


class ProbeResponse(BaseModel):
    device_id: str
    reachable: bool
    simulated: bool