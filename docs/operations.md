# Configuration and data

The backend reads `config/defaults.json`. Both listeners always bind to `127.0.0.1`. Use `KIDFW_ADMIN_PORT` and `KIDFW_DEVICE_PORT` to override the defaults, or pass `--admin-port` and `--device-port`. Explicit flags win. Use distinct ports; `0` requests a temporary port for testing. The native clients use port 18744 and the setup must map emulator loopback accordingly. `KIDFW_DB` must be an absolute path and is overridden by `--db`. Leave it unset for an in-memory session. Do not use environment files in the repository.

`python3 -B backend/console.py --version` shows the current version. `python3 -B scripts/ci.py check` checks the app metadata, web badge, default policy format, source manifests and fixture equivalence. Keep the shared schema stable unless all parsers and fixtures are updated together.

## Private database maintenance

Stop the owning server before any operation. The database must be owned by the current user and private (mode 0600). Work outside the checkout. Backups contain sensitive state, including pairing digests. Keep the original safe and never upload these files to CI.

```sh
python3 -B backend/database.py verify "$DB"
python3 -B backend/database.py backup "$DB" "$BACKUP"
python3 -B backend/database.py upgrade "$DB" "$UPGRADED"
python3 -B backend/database.py verify "$UPGRADED"
python3 -B backend/console.py --db "$UPGRADED"
```

Set each shell variable to an explicit private path. Each output must be new. Upgrade validates a copy using the current data model. Verify assignments and policy history before switching. To recover, stop the server, run `python3 -B backend/database.py restore "$BACKUP" "$RECOVERED"`, verify the new file, then start the matching server version with that path. Do not downgrade a live database, remove its lock or share it across running servers.

To exchange settings only, use the JSON configuration export instead. It excludes devices, authorizations, decisions and history. The restore preview merges profiles by stable ID; schedules and base settings for matching IDs may change.
