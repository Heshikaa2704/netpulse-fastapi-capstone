# NetPulse

A small FastAPI network-monitoring exercise. Devices and alerts are stored in memory and are lost when the process restarts. It does not probe devices or use a database.

Restarting Uvicorn clears all devices and alerts; each new server process starts with empty in-memory storage.

## Run

```bash
python -m pip install -r requirements.txt
uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000/docs for the interactive API documentation.
FastAPI generates `/openapi.json` from the registered routes, their response metadata, and the Pydantic model schemas; Swagger UI uses that document to display the API contract.

Register devices with `POST /devices`, providing a unique string `device_id`, `name`, `device_type` (router, switch, or server), and an IPv4 `ip_address`. Status defaults to online. View devices with `GET /devices` or `GET /devices/{device_id}`, get fleet counts and sorted unique device types with `GET /devices/summary`, and update status with `PATCH /devices/{device_id}/status`. `GET /alerts` lists alerts for online-to-offline transitions.

`GET /devices/{device_id}/probe` simulates an asynchronous check for a registered device. It does not contact the device, modify its status, or create an alert.

Compare sequential and concurrent simulated waits from the project root:

```bash
python -m examples.async_probe_demo
```

## Verify an alert in Swagger

In `/docs`, use **Try it out** to call `POST /devices` with a unique ID:

```json
{"device_id": "RTR-101", "name": "Branch Router", "device_type": "router", "ip_address": "192.168.10.1", "status": "online"}
```

Call `PATCH /devices/{device_id}/status` twice with `device_id` set to `RTR-101` and this body:

```json
{"status": "offline"}
```

Call `GET /alerts`: one alert for device `RTR-101` is recorded, with a UTC timestamp. Use a fresh ID or restart the application if device `RTR-101` already exists; restarting clears in-memory data.

## Architecture

NetPulse is a modular monolith: one FastAPI application is started and deployed as a single process, with route, service, repository, and event responsibilities separated into modules rather than independently deployed services. Routes translate HTTP requests and errors, the service applies device rules, the repository owns storage, and the event hook records offline alerts through the repository. A future database repository can implement the same Protocol and be supplied through the application wiring without changing the service's business rules.

## Test

```bash
python -m pytest
```