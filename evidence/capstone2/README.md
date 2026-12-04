# Capstone Hands-on 2 Evidence

- `01-swagger-endpoints.png`: Swagger documentation showing the summary and simulated probe endpoints alongside the original endpoints.
- `02-router-registration.png` and `03-switch-registration.png`: Successful registration of RTR-101 and SW-102.
- `04-two-devices.png`: Both registered devices returned by Swagger.
- `05-summary-online.png`: Summary with two online devices and sorted unique types.
- `06-offline-update.png`: RTR-101 updated to offline; the same PATCH was executed twice.
- `07-single-offline-alert.png`: Exactly one alert after both offline updates.
- `08-simulated-probe.png`: Successful simulated probe of RTR-101.
- `09-summary-after-offline.png`: Summary with one online and one offline device.
- `10-pytest-terminal.png`: Original VS Code terminal showing `python -m pytest -q` and 26 passing tests.
- `11-async-demo-terminal.png`: Original VS Code terminal showing the sequential and concurrent demo results and elapsed times.

## Git and Restart

Hands-on 2 commit: `552f70e7b583600c26739b83521838116bce5d27` (`Complete NetPulse backend fundamentals`).

The project README states that restarting Uvicorn clears all devices and alerts; each new server process starts with empty in-memory storage.