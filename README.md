# NetPulse

A small FastAPI network-monitoring exercise. Devices and alerts are stored in a local SQLite database. It does not probe real devices.

`netpulse.db` is created at startup and excluded from Git. Devices and alerts persist across server restarts.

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

Run the CRUD demonstration using a separate temporary database:

```bash
python -m examples.sqlite_crud_demo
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

Call `GET /alerts`: one alert for device `RTR-101` is recorded, with a UTC timestamp. Use a fresh ID if device `RTR-101` already exists; restarting does not clear stored data.

## Architecture

NetPulse is a modular monolith: one FastAPI application is started and deployed as a single process, with route, service, repository, and event responsibilities separated into modules rather than independently deployed services. Routes translate HTTP requests and errors, the service applies device rules, the repository owns storage, and the event hook records offline alerts through the repository. Each request receives one SQLite session; status changes and their alerts commit together, or roll back together on failure.

Uvicorn is the ASGI server and FastAPI is the ASGI application. ASGI supports async endpoints such as the simulated probe, unlike the older synchronous WSGI interface. In this small lab, the async probe performs a synchronous SQLAlchemy lookup on the event loop before its simulated wait; a slow database could block other async work. A production design should offload that lookup or use an async database driver.

## Test

```bash
python -m pytest
```