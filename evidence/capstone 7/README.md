# Capstone Hands-on 7 Evidence

All terminal evidence was captured from the VS Code integrated terminal.

- `01-dashboard-analytics.png`: Final dashboard with inventory totals, grouped device bars, repeated-alert count, latest alerts, and device table.
- `02-pytest-vscode-terminal.png`: Full backend suite, 77 passed.
- `03-swagger-analytics.png`: Executed Swagger `GET /analytics/devices` response, HTTP 200.
- `04-build-vscode-terminal.png`: Successful `npm run build`.
- `05-seed-repeat-vscode-terminal.png`: Two consecutive seed runs; both report zero new rows and the same four alert IDs.
- `06-database-backup-vscode-terminal.png`: Verified pre-seed backup file.
- `07-git-archive-vscode-terminal.png`: Commit, tag, and source archive verification.

The requested source archive is [NetPulse_HandsOn07_Source.zip](../../NetPulse_HandsOn07_Source.zip). It is generated from the `capstone-hands-on-7` tag and excludes evidence, local databases, secrets, dependencies, and build outputs. The checkpoint commit is `0f7153a`.

Four `[DEMO H7]` alerts are attached to the existing `RTR-106` device. The seed command is idempotent; use `--cleanup` to remove only these four exact demo rows. Both commands below run from the project root in the VS Code terminal:

```bash
.venv/bin/python -m scripts.seed_capstone7_alerts
.venv/bin/python -m scripts.seed_capstone7_alerts --cleanup
```

Pre-seed database backup: `/tmp/netpulse-before-h7-demo-nUaknJ.db`. To create a fresh backup before seeding, run this from the project root:

```bash
.venv/bin/python -c "import sqlite3; source=sqlite3.connect('netpulse.db'); backup=sqlite3.connect('/tmp/netpulse-before-h7-demo.db'); source.backup(backup); backup.close()"
```

The live database retains all 19 device rows and its two pre-existing alerts, plus the four marked H7 demo alerts.

## SQL Concepts Shown

- `COUNT` and conditional aggregation produce device totals and online/offline counts.
- `GROUP BY device_type` supplies the three chart bars; per-device grouping counts associated alerts.
- The left outer join retains devices with no alerts, while the inner join on latest alerts associates each event with an existing device name.
- `HAVING COUNT(alerts.id) > 1` identifies `RTR-106` with four alerts; the other two existing alerts remain single events.
- `ORDER BY` puts repeated devices by count and latest alerts by timestamp and ID.
- A window-function subquery selects the latest event per device. The SQLite plan uses `ix_alerts_device_id`; sorting the latest-event results still uses a temporary B-tree.
- The grouped type query combines an `AND` of supported device types with an `OR` of valid statuses.