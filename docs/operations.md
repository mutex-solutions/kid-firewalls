# Configuration and data

The backend reads `config/defaults.json`. See the [usage guide](usage.md) for a walkthrough and [architecture](architecture.md) for how state is stored and reconciled.

## Runtime configuration

Both listeners always bind to `127.0.0.1`. Configure them with environment variables or CLI flags; explicit flags win.

| Setting | Environment variable | CLI flag | Default | Notes |
| --- | --- | --- | --- | --- |
| Admin listener | `KIDFW_ADMIN_PORT` | `--admin-port` | `18745` | `0` selects an ephemeral port for tests |
| Device listener | `KIDFW_DEVICE_PORT` | `--device-port` | `18744` | Must differ from admin; native clients expect `18744` |
| Database | `KIDFW_DB` | `--db` | unset | Must be an absolute path; unset means ephemeral in-memory state |
| Bind address | `KIDFW_BIND_HOST` | `--bind-host` | `127.0.0.1` | Default loopback; `0.0.0.0` is only for the private Docker Compose network behind the web proxy |

The native clients use port `18744`; map emulator loopback accordingly (see [Testing](../TESTING.md)). Leave `KIDFW_DB` unset for an in-memory session. Do not use environment files in the repository.

The Compose stack sets `KIDFW_BIND_HOST=0.0.0.0` inside the backend container so the web service can reach the admin API over the private network. The backend admin port is not published to the host; only `web` (`127.0.0.1:18745`) and the device port (`127.0.0.1:18744`) are loopback-published.

Useful commands:

```sh
python3 -B backend/console.py --version
python3 -B backend/console.py --help
python3 -B scripts/ci.py check
```

`check` verifies application metadata, the web badge, default policy format, source manifests and fixture equivalence. Keep the shared schema stable unless all parsers and fixtures are updated together.

## Portable configuration exchange

Use the **Configuration export & restore** section in the console (or `/api/config/export` and `/api/config/restore`) to move settings only:

1. Export a portable JSON document with `schema: "kidfw.config/1"` and profile entries `{id, name, policy, schedule}`.
2. Restore it into another fresh session. The preview shows changed, added and unchanged profiles before you apply.
3. The restore validates the entire document first and applies atomically; matching profile IDs keep their identity, while changed profiles gain new policy revisions.

The export deliberately excludes paired devices, device tokens, requests, exceptions, audit history and the database file. Never share a private SQLite database; use the portable JSON export instead when only settings are needed.

## Private database maintenance

Stop the owning server before any database operation. The database must be owned by the current user and private (mode `0600`). Work outside the checkout. Backups contain sensitive state, including pairing digests; keep the original safe and never upload these files to CI.

```sh
python3 -B backend/database.py verify "$DB"
python3 -B backend/database.py backup "$DB" "$BACKUP"
python3 -B backend/database.py upgrade "$DB" "$UPGRADED"
python3 -B backend/database.py verify "$UPGRADED"
python3 -B backend/console.py --db "$UPGRADED"
```

Set each shell variable to an explicit private path; each output path must be new. Upgrade validates a copy using the current data model. Verify assignments and policy history before switching. To recover, stop the server and run:

```sh
python3 -B backend/database.py restore "$BACKUP" "$RECOVERED"
python3 -B backend/database.py verify "$RECOVERED"
python3 -B backend/console.py --db "$RECOVERED"
```

Then start the matching server version with the recovered path. Do not downgrade a live database, remove its lock or share it across running servers.

## Resetting the lab

- **In-memory session**: stop the process; state is gone.
- **SQLite session**: stop the server and start with a new, non-existent `--db` path. Keep the old file if you need history, or remove it only after confirming it is not needed.
- **Test/dev state**: never point tests at a real session database; tests create temporary files and local-only ports.
