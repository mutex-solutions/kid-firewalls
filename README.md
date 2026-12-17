# Kid Firewalls

A local family-policy simulator for the web, Android and iOS. Compare weekly schedules, test sample decisions, review temporary requests and see which policy revision a simulated device last acknowledged. The interface supports English and Vietnamese.

**This project does not monitor children, inspect network traffic, or block real apps.** All device labels and inputs are synthetic. The management console has no login and binds to loopback. Use it on an isolated development machine, not a public server.

## Quick start

Use Python 3.11 or 3.12 on Linux or macOS with the system time-zone database installed. The backend uses the Python standard library.

```sh
python3 -B backend/console.py
```

Open [the dashboard](http://127.0.0.1:18745/) on the same machine. The device listener is separate, on `127.0.0.1:18744`. Stop the process with Ctrl+C. Without a database the server forgets its state on exit.

To persist a private test session:

```sh
umask 077
mkdir -p "$HOME/.local/state/kid-firewalls"
python3 -B backend/console.py --db "$HOME/.local/state/kid-firewalls/console.sqlite"
```

1. Open **Profiles**, make a copy of Home, change one rule and publish. Use the version comparison to see what changed.
2. In **Schedules**, choose a weekly template, edit the draft and save. Conflicting rules show which window takes precedence.
3. For an end-to-end sample, use an isolated emulator or simulator. Pair it through **Devices**. In the simulator choose a service and time. Request extra time from the client, approve or deny in **Requests**, and sync to retrieve the decision.

Clients keep pairing credentials in memory. Foreground refresh is opt-in; a stale timestamp does not prove a device is offline. Policies are snapshots, not remotely enforced controls.

## Repository map

| Path | Purpose |
| --- | --- |
| `backend/` | Loopback HTTP server, scheduling, SQLite and migration tools |
| `apps/web/` | Browser console without a frontend build step |
| `apps/android/` | Android application and instrumentation tests |
| `apps/ios/` | Swift application, Xcode project and hosted tests |
| `shared/contract/` | Reference evaluator, policy schema and shared fixtures |
| `config/defaults.json` | Version, build, default ports, timezone and policy schema |
| `scripts/` | Local and CI entry points |
| `qa/` | API tests, isolated scenario drivers and release verification |

## License

Copyright 2026 Mutex Solutions. Licensed under the [Apache License, Version 2.0](LICENSE).

## Development

```sh
python3 -B scripts/ci.py check
python3 -B scripts/ci.py test
python3 -B scripts/ci.py smoke
```

Read the [API reference](docs/api.md), [configuration and data guide](docs/operations.md), [test and build guide](TESTING.md), and [device readiness checklist](docs/device-review-template.md). Do not commit private data, captured traffic, account details, state files or signing material.
