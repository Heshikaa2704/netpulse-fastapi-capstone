# Capstone Hands-on 4 Evidence

- `01-swagger-endpoints.png`: Existing Swagger API endpoints.
- `02-response-request-id.png`: PATCH response showing `X-Request-ID: lab-trace-401`.
- `03-correlated-json-events.png`: VS Code terminal showing the three JSON events for the same PATCH and request ID.
- `04-one-alert-no-duplicate.png`: One alert after repeating the offline update.
- `04b-alert-after-restart.png`: The same single alert after restarting the API with the same SQLite file.
- `05-fake-token-redaction-test.png`: VS Code terminal showing the fake `DEMO-DO-NOT-USE` token masked as `***` and the redaction test passing.
- `06-pytest-vscode-terminal.png`: VS Code terminal showing 58 passing tests and one non-failing warning.
- `07-git-commit-vscode-terminal.png`: VS Code terminal showing commit `520c88c` for Hands-on 4.
- `trace.txt`: Previously collected trace evidence from the Hands-on 4 walkthrough.

The screenshots use the existing application on port 18764 with a temporary SQLite database and documentation-only sample data. The SQLite file is not included. Terminal screenshots show the actual VS Code terminal output with a neutral prompt to avoid personal identifiers.