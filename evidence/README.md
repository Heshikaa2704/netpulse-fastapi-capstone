# NetPulse Submission Evidence

- `01-swagger-endpoints.png`: Swagger UI showing all six operations: `GET /health`, `POST /devices`, `GET /devices`, `GET /devices/{device_id}`, `PATCH /devices/{device_id}/status`, and `GET /alerts`.
- `02-registration-201.png`: Swagger `POST /devices` request for `RTR-101` and its successful HTTP 201 response.
- `03-single-alert-after-two-offline-updates.png`: Swagger `GET /alerts` response showing exactly one UTC-timestamped alert for `RTR-101` after two offline updates.
- `04-pytest-terminal.png`: Fresh terminal screenshot showing `python3 -m pytest -q` and 20 passing tests.

Swagger screenshots were captured against a clean isolated API instance on port 8011; the existing port-8000 server was left running.

## Architecture

- **Route:** Defines REST endpoints, validates and serializes requests and responses, and translates service errors into HTTP status codes.
- **Service:** Applies device business rules, including duplicate/missing device handling and triggering the alert hook only on an online-to-offline transition.
- **Repository:** Owns in-memory device and alert storage and returns copies so callers cannot mutate stored state accidentally.
- **Event:** Creates a UTC-timestamped offline alert and records it through the repository's `save_alert` method.
