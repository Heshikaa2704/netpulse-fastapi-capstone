# NetPulse

A small FastAPI network-monitoring exercise. Devices and alerts are stored in a local SQLite database. It does not probe real devices.

`netpulse.db` is created at startup and excluded from Git. Devices and alerts persist across server restarts.

## Run

Install dependencies from the project root. Before starting the updated backend or running the user seeder against an existing database, create a private SQLite backup. The following uses SQLite's backup API and does not replace the original:

```bash
python -m pip install -r requirements.txt
mkdir -p "$HOME/netpulse-backups"
umask 077
python -c "import sqlite3, pathlib, datetime; source=sqlite3.connect('netpulse.db'); path=pathlib.Path.home()/'netpulse-backups'/('netpulse-'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S')+'.db'); backup=sqlite3.connect(path); source.backup(backup); backup.close(); source.close(); print('Backup:', path)"
```

On backend startup or when running the seeder, initialization adds `is_active` and `created_at` to an existing `users` table without replacing it. Existing accounts become active, and their creation time is recorded as the migration time because the original schema had no timestamp. Existing invalid roles stop initialization with an error so they can be reviewed and corrected; no user or device rows are discarded. The migration is repeatable.

Copy `.env.example` to `.env` if desired, and configure `NETPULSE_JWT_SECRET` as a persistent, randomly generated secret of at least 32 bytes. `.env` is ignored by Git and loaded without overriding existing environment variables. Do not commit credentials; changing the signing key invalidates issued tokens. For local development, this creates a key for the current shell without printing it:

```bash
export NETPULSE_JWT_SECRET="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
```

Create the demo accounts yourself with the command below. It prompts for separate passwords without echoing them, requires 12 to 1024 characters, and never overwrites existing accounts or passwords. No user is created automatically at startup.

```bash
python -m scripts.seed_demo_users
```

For noninteractive local setup, supply `NETPULSE_DEMO_ADMIN_PASSWORD` and `NETPULSE_DEMO_VIEWER_PASSWORD` through a protected environment or secret manager before running the same command; clear those variables afterward. Avoid command-line arguments and shell history for real passwords. Existing users are reported and skipped.

Start the backend and frontend in separate terminals:

```bash
python -m uvicorn app.main:app --reload --port 8001
```

```bash
cd frontend
npm install
npm run dev
```

Open http://127.0.0.1:5173/ to sign in as `admin` or `viewer` with the passwords entered during setup. Admins can register devices and change status in the dashboard; viewers have read-only access. The API rechecks the user's active status and current role on every authenticated request. The browser loads the profile from `/auth/me` and keeps the access token only in memory, so a page reload or sign-out requires signing in again. Tokens expire after 30 minutes; sign-out clears the local token but does not revoke a copied token before expiry.

`NETPULSE_CORS_ORIGINS` is a comma-separated list of explicit HTTP(S) origins, defaulting to `http://127.0.0.1:5173,http://localhost:5173`. Paths and wildcard origins are rejected. CORS permits only GET, POST, PATCH and OPTIONS with the Authorization, Content-Type and X-Request-ID headers; cookie credentials are not enabled. Restart the backend after changing origins. Missing or short JWT secrets produce an authentication configuration error rather than a fallback key.

Keep the service local for this lab. Production use requires HTTPS, a protected persistent signing key, rate limiting, a password-change/revocation mechanism, and an appropriate secret-management and account-administration process. See [SECURITY_ASSESSMENT.md](SECURITY_ASSESSMENT.md) for implemented controls and remaining risks.

Open http://127.0.0.1:8001/docs for the interactive API documentation. Call `POST /auth/login` with JSON containing `username` and `password`, then use Swagger's **Authorize** control with the returned access token. `/health` and login remain public; inventory, analytics, alerts, and probe routes require a token.
FastAPI generates `/openapi.json` from the registered routes, their response metadata, and the Pydantic model schemas; Swagger UI uses that document to display the API contract.

Register devices with `POST /devices`, providing a unique string `device_id`, `name`, `device_type` (router, switch, or server), and an IPv4 `ip_address`. Status defaults to online. View devices with `GET /devices` or `GET /devices/{device_id}`, get fleet counts and sorted unique device types with `GET /devices/summary`, and update status with `PATCH /devices/{device_id}/status`. `GET /alerts` lists alerts for online-to-offline transitions.

`GET /devices` accepts optional `status`, `device_type`, `search`, `limit` (1-100), and `offset` (0 or greater). Search matches device IDs, names, and IP addresses case-insensitively. Results are sorted by device ID before pagination. With no `limit` or `offset`, all matches are returned; an `offset` without a `limit` uses a page size of 20.

To add the 15 demo devices without overwriting existing names or IP addresses, run from the project root:

```bash
python -m scripts.seed_devices
```

Alternatively, run `python scripts/seed_devices.py` from the project root.

The script reports inserted and skipped counts and is safe to repeat. It creates UUID-style IDs for new demo records and does not change existing IDs or create offline-transition alerts for initial offline devices.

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

## Request Tracing

Each response includes an `X-Request-ID`, which connects the JSON events for one HTTP request. A `device_id` identifies a device across requests; it is not the same as a request ID. Client-provided request IDs must contain 1-64 letters, numbers, underscores, or hyphens; otherwise a new ID is generated.

For example, after registering a fresh online `RTR-401`, send:

```bash
curl -i -X PATCH http://127.0.0.1:8001/devices/RTR-401/status \
	-H 'Authorization: Bearer YOUR_ADMIN_TOKEN' -H 'Content-Type: application/json' -H 'X-Request-ID: lab-trace-401' \
	-d '{"status":"offline"}'
```

The response contains the same request ID. Search the console for `lab-trace-401` to find `device_status_changed`, `offline_alert_created`, and `request_completed`. A workflow event looks like:

```json
{"event":"device_status_changed","level":"info","timestamp":"2026-12-04T13:37:38Z","request_id":"lab-trace-401","device_id":"RTR-401","transaction_state":"staged"}
```

INFO records describe workflow and request completion; WARNING records identify handled domain errors; ERROR records describe unexpected failures. Request completion records include `method`, route `path`, `status_code`, and `duration_ms`. Database workflow events carry `transaction_state=staged` because the request transaction has not yet committed.

To avoid logging arbitrary user input, NetPulse includes only device IDs with the `RTR`, `SW`, `SWT`, or `SRV` prefix followed by a hyphen and 1-10 digits; other IDs are redacted. Request completion logs use the route template when available and omit query strings. Unexpected-error events include stack frame locations without exception messages or source lines. Uvicorn may separately print the original traceback for an unhandled exception, so do not put credentials in exception messages or URLs.

Redaction masks only exact top-level sensitive field names as a last-resort safety net. Developers must still avoid logging whole request bodies, personal data, and nested sensitive structures.

## Test

```bash
python -m pytest
```