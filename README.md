# Kid Firewalls

**A local-first family screen-time policy simulator for web, Android and iOS.**

[![CI](https://github.com/mutex-solutions/kid-firewalls/actions/workflows/ci.yml/badge.svg)](https://github.com/mutex-solutions/kid-firewalls/actions/workflows/ci.yml)
[![Android CI](https://github.com/mutex-solutions/kid-firewalls/actions/workflows/android.yml/badge.svg)](https://github.com/mutex-solutions/kid-firewalls/actions/workflows/android.yml)
[![iOS CI](https://github.com/mutex-solutions/kid-firewalls/actions/workflows/ios.yml/badge.svg)](https://github.com/mutex-solutions/kid-firewalls/actions/workflows/ios.yml)
[![Latest release](https://img.shields.io/github/v/release/mutex-solutions/kid-firewalls?color=0D625E)](https://github.com/mutex-solutions/kid-firewalls/releases/latest)
[![License](https://img.shields.io/badge/license-Apache--2.0-0D625E.svg)](LICENSE)

![Kid Firewalls web console showing the weekly schedule planner](docs/images/console-schedule.png)

Kid Firewalls is a hands-on lab for exploring how family content-filter policies behave. Design weekly routines, test decisions minute by minute, simulate device sync, and review temporary requests — **without monitoring a child, inspecting network traffic, or controlling real apps**.

> **Simulation only.** Every device label, policy and decision is synthetic. The management console has no login and binds to loopback (`127.0.0.1`). Use it on an isolated development machine, not as a public server.

## Why you might ⭐ this repo

- **See policy decisions, not just rules.** The simulator explains which window, exception, downtime or base rule won — and why.
- **A real visual weekly planner.** Edit schedule windows on a calendar grid and get overlap warnings before saving.
- **Versioned profiles with rollback.** Copy Home, Study or Weekend, publish changes, compare revisions and restore a previous policy.
- **An end-to-end device story.** Pair a simulated Android or iOS client, sync policy revisions, acknowledge delivery, grant exceptions and approve or deny requests.
- **One contract, three platforms.** Python, Android and iOS share a deterministic policy schema and 960 reference cases.
- **A small, dependency-light codebase.** The web console has no frontend build step, and the reference backend uses only the Python standard library.
- **English and Vietnamese UI.** Built for bilingual families from the start.

## Quick start with Docker Compose

Have Docker with Compose v2. From a clone of the repository:

```sh
docker compose up --build
```

Open [http://127.0.0.1:18745/](http://127.0.0.1:18745/). The stack starts two services:

| Service | Host publication | Purpose |
| --- | --- | --- |
| `web` | `127.0.0.1:18745` | nginx serving the web console and proxying `/api/` to the backend |
| `backend` | `127.0.0.1:18744` | Python API and the loopback device endpoint for the Android/iOS simulators |

The admin listener is not published directly; it is reached only through the web reverse proxy. State persists in the `kid-firewalls-data` volume, and Compose runs web and backend as separate images. Reset with `docker compose down -v`.

To run a published release image instead of building locally:

```sh
KIDFW_IMAGE_TAG=v11.0.0 docker compose pull
KIDFW_IMAGE_TAG=v11.0.0 docker compose up
```

GitHub Container Registry images are published from release tags as `ghcr.io/mutex-solutions/kid-firewalls-backend` and `ghcr.io/mutex-solutions/kid-firewalls-web`.

## Quick start from source

Requirements: Python 3.11 or newer with the system time-zone database installed.

```sh
git clone https://github.com/mutex-solutions/kid-firewalls.git
cd kid-firewalls
python3 -B backend/console.py
```

Open [http://127.0.0.1:18745/](http://127.0.0.1:18745/) on the same machine. The admin server listens on `127.0.0.1:18745` and the device listener on `127.0.0.1:18744`. Stop with Ctrl+C. Without a database the session is ephemeral and resets on exit.

### A five-minute tour

1. **Schedules** — choose a profile and a template such as **School week**, or click an empty grid slot to add a window. Check the overlap analysis, then save.
2. **Profiles** — copy a built-in profile, change one service rule and publish. Compare revisions to see exactly what changed.
3. **Devices** — create a pairing invite for a synthetic device. In an isolated emulator or simulator, pair the client and sync the policy.
4. **Requests** — ask for extra time from the client, then approve or deny it in the console and sync again.
5. **Try the simulator** — check how the same service behaves across time windows, content kinds and signal states.

For a deeper walkthrough, see the [usage guide](docs/usage.md). To persist a private test session:

```sh
umask 077
mkdir -p "$HOME/.local/state/kid-firewalls"
python3 -B backend/console.py --db "$HOME/.local/state/kid-firewalls/console.sqlite"
```

## Architecture at a glance

```mermaid
flowchart LR
    subgraph Clients["Clients"]
        Web["Web console<br/>apps/web"]
        Android["Android client<br/>apps/android"]
        IOS["iOS client<br/>apps/ios"]
    end

    subgraph Server["Local Python server — loopback only"]
        Admin["Admin server :18745<br/>UI + /api/*"]
        Device["Device server :18744<br/>/v1/*"]
        Coordinator["Coordinator<br/>profiles, schedules, requests, exceptions"]
        Store["Store<br/>in-memory or private SQLite"]
    end

    Contract["Shared policy contract<br/>5 services × 4 kinds × 2 signals × 24 hours"]

    Web --> Admin
    Android --> Device
    IOS --> Device
    Admin --> Coordinator
    Device --> Coordinator
    Coordinator --> Store
    Contract -. "same schema + reference cases" .-> Coordinator
    Contract -.-> Android
    Contract -.-> IOS
```

The Python backend owns the state and runs the two loopback servers. The web console talks to the admin API; the native clients use the device API. The shared contract keeps all three platforms aligned. Read [docs/architecture.md](docs/architecture.md) for components, data flows, invariants and design trade-offs.

## What you can explore

| Area | What it demonstrates |
| --- | --- |
| **Profiles** | Built-in Home, Study and Weekend profiles, up to 12 profiles, publish history and rollback |
| **Schedules** | Visual weekly planner, templates, holidays, overnight windows, conflict detection and precedence |
| **Simulator** | Deterministic outcomes across services, content kinds, signal states and local hours |
| **Devices** | Invite codes, loopback pairing, bearer tokens stored as SHA-256 digests, sync/ack status |
| **Requests** | Temporary access requests, approve/deny flow, expiring exceptions and audit trail |
| **Config exchange** | Portable JSON export/restore with profile merge preview |
| **Persistence** | Ephemeral memory mode or a private SQLite database with backup, verify and upgrade tools |

## Repository map

| Path | Purpose |
| --- | --- |
| `backend/` | Loopback HTTP server, coordinator, scheduling, insights, SQLite and migration tools |
| `apps/web/` | Browser console — plain HTML, CSS and JavaScript with no build step |
| `apps/android/` | Android application and instrumentation tests |
| `apps/ios/` | Swift application, Xcode project, AppIcon and hosted tests |
| `shared/contract/` | Reference evaluator, policy schema and shared fixtures |
| `config/defaults.json` | Version, build, default ports, timezone and policy schema |
| `scripts/` | Local and CI entry points |
| `qa/` | Tests, isolated scenario drivers and release verification |
| `docs/` | Architecture, usage, API, operations and device-readiness docs |

## Documentation

- [Usage guide](docs/usage.md) — start the console, explore each screen and run the mobile clients locally.
- [Architecture](docs/architecture.md) — components, policy resolution, pairing/sync flow and design decisions.
- [HTTP API reference](docs/api.md) — admin and device endpoints, schemas, status codes and examples.
- [Configuration and data](docs/operations.md) — ports, environment variables, SQLite maintenance and config export/restore.
- [Building and testing](TESTING.md) — local checks, native builds, CI workflows and source archives.
- [Device readiness checklist](docs/device-review-template.md) — preflight checklist for isolated physical-device tests.

## Releases and mobile builds

- **Web/backend images:** release tags build and push both images to GitHub Container Registry (`ghcr.io/mutex-solutions/kid-firewalls-web` and `ghcr.io/mutex-solutions/kid-firewalls-backend`). GitHub Releases are created with release notes only; no Android/iOS binaries are attached.
- **Android:** signed release APK is distributed to testers through Firebase App Distribution.
- **iOS:** signed IPA is uploaded to TestFlight.

Local native builds require prepared toolchains (Gradle/JDK/Android SDK or Xcode on macOS). See [Building and testing](TESTING.md) for the exact commands.

## Security

- **Trivy security scanning** (`security-scan.yml`) scans the repository filesystem (vulnerabilities, secrets and Dockerfile misconfigurations) and both container images for fixable HIGH/CRITICAL vulnerabilities on pull requests, `main`, release tags, daily and manual runs.
- **Dependabot** is configured for GitHub Actions, Android Gradle and Docker base images, and Dependabot alerts are enabled for the repository.
- Report security-sensitive issues privately to the maintainers; do not open a public issue with exploit details or secrets.

## Quality and verification

The repository is intentionally testable without devices, network access or credentials:

```sh
python3 -B scripts/ci.py check
python3 -B scripts/ci.py test
python3 -B scripts/ci.py smoke
```

- `check` validates version metadata, source manifests, fixture equivalence, Android/iOS project structure and the shared contract.
- `test` runs the Python test suite (149 tests) using temporary files and local-only ports.
- `smoke` exercises parallel simulated clients and server recovery.
- The shared contract covers **960** deterministic cases (5 services × 4 content kinds × 2 signal states × 24 hours).

## What this project is not

Kid Firewalls does **not** install on a child’s device, inspect traffic, block apps, bypass any platform control, or act as parental-control software. It is a **policy and synchronization simulator** for learning, design review and testing. Pairing credentials stay in client memory, policies are snapshots rather than remotely enforced controls, and a stale timestamp does not prove a device is offline.

## Contributing and feedback

Issues and focused pull requests are welcome. Branch from `main`, use a Conventional Commit subject, and fill in the [pull request template](.github/pull_request_template.md). See [CONTRIBUTING.md](CONTRIBUTING.md) for the full PR, commit and release rules. If this simulator is useful for exploring policy design, a ⭐ helps others find it. Please do not commit private data, captured traffic, account details, state files or signing material.

## License

Copyright 2026 Mutex Solutions. Licensed under the [Apache License, Version 2.0](LICENSE).
