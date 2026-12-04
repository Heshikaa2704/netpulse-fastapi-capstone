# Capstone Hands-on 3 Evidence

- `01-swagger-endpoints.png`: Swagger documentation showing the original endpoints and the summary and probe endpoints.
- `02-persisted-devices.png`: Two SQLite-backed devices returned by `GET /devices`.
- `03-device-summary.png`: Summary of two devices, one online and one offline.
- `04-repeat-offline-update.png`: Successful repeated offline update for RTR-101.
- `05-single-offline-alert.png`: Exactly one alert after the repeated offline update.
- `06-devices-after-restart.png` and `07-alert-after-restart.png`: The same devices and alert after Uvicorn was stopped and restarted without deleting the database.
- `08-pytest-vscode-terminal.png`: VS Code terminal showing `python -m pytest -q` and 36 passing tests.
- `09-git-commit-vscode-terminal.png`: VS Code terminal showing commit `f987048` (`Capstone Hands-on 3: SQLite persistence and runtime`).

Swagger captures use the existing application on port 18763 so the server already using port 8000 remains untouched. The database file is not included in this evidence folder.

## README ASGI Note

Uvicorn is the ASGI server and FastAPI is the ASGI application. ASGI supports async endpoints such as the simulated probe, unlike the older synchronous WSGI interface. In this small lab, the async probe performs a synchronous SQLAlchemy lookup on the event loop before its simulated wait; a slow database could block other async work. A production design should offload that lookup or use an async database driver.

The original note is in the project [README](../../README.md#architecture).