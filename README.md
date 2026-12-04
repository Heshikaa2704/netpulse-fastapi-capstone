# NetPulse

A small FastAPI network-monitoring exercise. Devices and alerts are stored in memory and are lost when the process restarts. It does not probe devices or use a database.

## Run

```bash
python -m pip install -r requirements.txt
uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000/docs for the interactive API documentation.
FastAPI generates `/openapi.json` from the registered routes, their response metadata, and the Pydantic model schemas; Swagger UI uses that document to display the API contract.

Register devices with `POST /devices`, providing a unique string `device_id`, `name`, `device_type` (router, switch, or server), and an IPv4 `ip_address`. Status defaults to online. View devices with `GET /devices` or `GET /devices/{device_id}`, and update their status with `PATCH /devices/{device_id}/status`. `GET /alerts` lists alerts for online-to-offline transitions.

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

NetPulse is a modular monolith: one FastAPI application is started and deployed as a single process, with route, service, repository, and event responsibilities separated into modules rather than independently deployed services. Routes translate HTTP requests and errors, the service applies device rules, the repository owns storage, and the event hook records offline alerts through the repository. A future database repository can implement the same methods and be supplied to the service instead. Its wiring and repository type annotations would need updating, while the service's business rules can stay unchanged.

## Test

```bash
python -m pytest
```