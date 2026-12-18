# Architecture

Kid Firewalls is a **local-first policy simulator**: it models how family screen-time rules resolve, how policy revisions travel to simulated devices, and how temporary requests and exceptions change decisions. It deliberately has no monitoring, traffic inspection or real device-control integration.

## Design goals

1. **Make policy behavior explainable.** Every simulated decision should answer *which rule won and why*.
2. **Keep the lab safe by construction.** All state is synthetic; listeners bind to `127.0.0.1`; no outbound connections.
3. **Share one contract across platforms.** Python, Android and iOS evaluate the same policy shape and the same reference fixtures.
4. **Stay easy to inspect and run.** Python standard library only; plain HTML/CSS/JS console with no frontend build step.
5. **Exercise the full sync loop without hardware.** Pairing, revision ack, exceptions, requests, chatty status polling and recovery are all modeled in software.

## High-level components

```mermaid
flowchart LR
    subgraph Clients["Clients"]
        Web["Web console<br/>apps/web"]
        Android["Android client<br/>apps/android"]
        IOS["iOS client<br/>apps/ios"]
    end

    subgraph Server["Local Python server — 127.0.0.1 only"]
        Admin["Admin server :18745<br/>static UI + /api/*"]
        Device["Device server :18744<br/>/v1/*"]
        Coordinator["Coordinator<br/>profiles · schedules · requests · exceptions"]
        Store["Store<br/>in-memory or private SQLite"]
    end

    Contract["Shared contract<br/>schema + reference evaluator + fixtures"]
    Insights["Insights / simulator<br/>/api/simulate · /api/conflicts"]

    Web --> Admin
    Android --> Device
    IOS --> Device
    Admin --> Coordinator
    Device --> Coordinator
    Coordinator --> Store
    Coordinator --> Insights
    Contract -. "same policy shape + 960 cases" .-> Insights
    Contract -.-> Android
    Contract -.-> IOS
```

### Runtime services

| Component | Responsibility |
| --- | --- |
| `backend/console.py` | Starts both HTTP servers, parses flags/env, binds loopback ports and owns the database lifecycle |
| `backend/coordinator.py` | Central thread-safe state machine: profiles, versions, schedules, devices, requests, exceptions and audit |
| `backend/store.py` / `database.py` | In-memory or private SQLite persistence, schema verification, backup/upgrade/restore tools |
| `backend/calendar_rules.py` | Schedule validation and effective-rule resolution with precedence and local-time windows |
| `backend/insights.py` | Decision explanation, simulation and schedule conflict analysis |
| `backend/settings.py` | Configuration defaults, port/env handling and version metadata |
| `apps/web/` | Console UI: dashboard, profiles, weekly planner, devices, exceptions, requests, audit, config tools |
| `apps/android/`, `apps/ios/` | Native simulator clients using the device API, with bilingual UI and local test suites |
| `shared/contract/` | Policy schema, reference evaluator and deterministic fixtures shared across platforms |

### Two loopback servers

The process runs two independent HTTP/1.1 servers:

- **Admin server** on `127.0.0.1:18745` — serves the static web console and admin JSON API.
- **Device server** on `127.0.0.1:18744` — serves the mobile-style pairing and sync API.

By default both reject non-loopback bind addresses, validate `Host` and `Origin`, accept only `GET`/`POST`, and add `Cache-Control: no-store` and `X-Content-Type-Options: nosniff` to every response. The admin server never serves device routes and the device server never serves admin routes or static files. Ports are configurable, must differ, and `0` selects an ephemeral port for tests. In the Docker Compose deployment the backend explicitly binds `0.0.0.0` on the private container network so the nginx web service can proxy `/api/`; only host loopback ports are published, and the admin port is never exposed directly.

## Data model and policy resolution

### Profiles and revisions

Built-in profiles are `Home`, `Study` and `Weekend`; users can copy them into up to 12 total profiles. Each profile owns:

- a current base policy (`startHour`, `endHour`, `downtimeEnabled`, per-service rules);
- a revision history (newest first) with actions `initial`, `publish` and `restore`;
- an optional weekly schedule with holiday dates.

Publishing creates a new revision and marks assigned devices `pending`. Restoring an older revision creates a new revision with action `restore` rather than rewriting history.

### Schedule precedence

When a device syncs, its effective policy is resolved in this order (lowest to highest):

```text
weekend < study < bedtime < holiday < unexpired exception
```

Within the same kind, later windows win per service; a window with `service: "all"` covers every service. Overnight windows belong to the start day after midnight. If any window or exception matches, the delivered policy disables the generic base downtime for that device while keeping the base hours visible. The same logic powers `/api/conflicts`, which reports windows that can be active simultaneously with different rules.

### Decisions and staleness

- State changes increment a global `version`. Mutating admin calls send `expectedVersion`; stale writes get `409 stale version`.
- Home policy publish/rollback use `expectedRevision`; device acknowledgements must match the current `targetRevision`.
- Before each operation, expired exceptions are reconciled and audited. If effective state changes, affected devices become `pending` with a new target revision.
- Policy revisions are capped at `2147483647` and further writes fail with `409 revision limit reached`.

## Key flows

### Publish and rollback

```mermaid
sequenceDiagram
    participant UI as Admin UI
    participant Admin as Admin API
    participant Coord as Coordinator
    participant Store as Store

    UI->>Admin: POST /api/profile/publish (expectedVersion, policy)
    Admin->>Coord: validate revision + policy
    Coord->>Store: append revision, bump version, mark devices pending
    Store-->>Admin: family state
    Admin-->>UI: updated profiles + history
    UI->>UI: compare revisions / offer restore
```

### Pairing, sync and acknowledgement

```mermaid
sequenceDiagram
    participant Client as Android / iOS simulator
    participant Device as Device API :18744
    participant Admin as Admin API :18745
    participant Coord as Coordinator

    Admin->>Coord: POST /api/invite (label, platform)
    Coord-->>Admin: six-digit code (300 s)
    Client->>Device: POST /v1/pair (code, platform)
    Device->>Coord: validate code, issue one-time token, store SHA-256 digest
    Coord-->>Client: token + label + initial policy
    Client->>Device: POST /v1/sync (Bearer token)
    Device-->>Client: effective policy at targetRevision
    Client->>Device: POST /v1/ack (revision)
    Device-->>Client: ok, device becomes synced
```

Revoking or unpairing invalidates the token, removes exceptions and cancels pending requests. Device tokens exist only in client memory; the server stores only their SHA-256 digest.

### Requests and exceptions

A device can request 1–120 minutes of access for one service. Approving the request creates an expiring exception with source `request`; denying closes it without an exception. Admins can also grant or cancel exceptions directly. Expiry is lazy and audited, and can trigger new pending policy revisions.

### Simulation and conflict analysis

`/api/simulate` evaluates a single explicit local minute for a paired device, including the winning window, rule, outcome and a human-readable explanation. It is read-only and does not project current exceptions backwards in time. `/api/conflicts` analyzes schedule windows without mutating state.

### Configuration export and restore

The JSON config export contains profiles, policies and schedules, but deliberately excludes devices, tokens, requests, exceptions and audit history. Restore validates the entire object first, merges by stable profile ID, previews changes and applies them atomically with version checks.

## Persistence and recovery

- Default mode is **ephemeral memory**; state resets when the process exits.
- `--db <absolute path>` or `KIDFW_DB` enables a private SQLite database. Files must be owned by the current user with mode `0600`.
- `backend/database.py` provides `verify`, `backup`, `upgrade` and `restore`. Operations work on stopped databases and refuse unsafe paths or ownership.
- Tests use temporary files and local-only ports; no test touches a live user database.

## Shared contract and cross-platform parity

`shared/contract/family-policy.json` and `shared/contract/cases.json` define the canonical policy and 960 deterministic cases (5 services × 4 content kinds × 2 signal states × 24 hours). The reference evaluator and the Android/iOS implementations must agree on every case.

`shared/{android,ios,contract}.sha256` manifests pin the reviewed files in each tree; `config/sources.txt` lists all reviewed source paths. `scripts/verify_sources.py` checks manifest integrity, cross-tree fixture identity, strict JSON and the static project checkers without requiring a device or toolchain.

## CI and release architecture

- **Server CI** (`ci.yml`) runs preflight checks, the Python suite, the smoke simulation and deterministic source packaging on pushes, pull requests and version tags.
- **Android CI** (`android.yml`) builds the debug and instrumentation APKs and runs static project checks.
- **iOS CI** (`ios.yml`) builds the Simulator app and runs hosted XCTest with Xcode 26 on a macOS runner.
- **Docker images** (`docker.yml`) builds the `backend` and `web` images, runs a Compose smoke test, and on `v*` tags pushes both to GitHub Container Registry and creates a notes-only GitHub Release. No Android/iOS binaries are attached to GitHub Releases.
- **Security scanning** (`security-scan.yml`) runs pinned Trivy filesystem and image scans on pull requests, `main`, tags, daily and manual runs; `security-gate` requires all scans to pass. Dependabot version updates are configured in `.github/dependabot.yml`.
- **Mobile release** (`mobile-release.yml`) is manual-only on `main`, uses the protected `mobile-release` environment, signs an Android APK and exports an iOS IPA; Android is distributed through Firebase App Distribution and iOS through TestFlight. Signing material is injected from protected environment secrets; no keys or profiles live in this repository.

## Security boundaries and non-goals

- **No real enforcement.** The project never inspects traffic, blocks apps or manages devices. Platform controls remain the responsibility of the platform and the family’s own choices.
- **Loopback trust model.** The admin console has no login because it only binds to `127.0.0.1`; it is not designed for public hosting.
- **Synthetic identifiers only.** Device labels come from a fixed allowlist and must not map to real people or accounts.
- **Credential handling.** Pairing tokens are kept in memory and stored server-side only as digests. Do not commit real credentials, captured data or state databases.
- **No production monitoring claims.** Simulated sync timestamps and statuses are lab data, not evidence about a real device.

## Extension points

- Add new policy fields only by updating the strict schema, reference evaluator, fixtures, both native evaluators and the API docs together.
- Add a native platform by implementing the device API contract and reusing the shared fixtures; keep platform-specific code behind the same policy model.
- Add a new schedule kind by updating precedence rules, conflict analysis, planner UI and tests in one change.
