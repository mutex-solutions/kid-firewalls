# Kid Firewalls — HTTP API reference

Kid Firewalls is a synthetic, loopback-only lab for exploring family content-filter
policies. This reference documents the local HTTP API used by the web console and
the Android/iOS simulators. See the [usage guide](usage.md) and
[architecture](architecture.md) for the surrounding flows and concepts.

The process runs two independent HTTP/1.1 servers backed by one thread-safe
coordinator:

| Server  | Default port | Purpose                                        |
| ------- | ------------ | ---------------------------------------------- |
| Admin   | `18745`      | Management UI plus admin JSON API               |
| Device  | `18744`      | JSON API for paired devices ("mobile" API)      |

By default both servers bind to `127.0.0.1` only; other addresses are rejected at
startup except the explicit `KIDFW_BIND_HOST=0.0.0.0` container mode used behind the
Docker Compose web proxy (never publish the admin port directly). Ports are
configurable at startup, must differ from each other, and `0` selects an ephemeral
port. State is held in memory unless a private database file is supplied at startup;
family responses carry a `persistent` flag reflecting this.
The lab makes no outbound connections, sends no CORS headers, never redirects,
and does not log requests.

All request and response bodies are strict JSON objects. All timestamps are UTC
ISO 8601 with millisecond precision and a `Z` suffix (`YYYY-MM-DDTHH:MM:SS.mmmZ`).
All data in the lab is synthetic.

## 1. Conventions

### 1.1 Host, origin, methods

- `Host` must be `127.0.0.1:<port>` or `localhost:<port>` for the port the request
  arrived on, otherwise `403 invalid host`.
- If `Origin` is present it must equal `http://127.0.0.1:<port>` or
  `http://localhost:<port>`, otherwise `403 invalid origin`.
- Only `GET` and `POST` are accepted. `OPTIONS`, `HEAD`, `PUT`, `PATCH` and
  `DELETE` return `405 method not allowed`.
- Unknown routes return `404 not found`. The device server answers `404` to every
  `GET` and never serves admin routes or static files; the admin server never
  serves `/v1/*` routes.
- Requests time out after 8 seconds.

### 1.2 Request body rules (all POST)

- `Content-Type: application/json` is required; anything else returns
  `415 content type must be application/json`.
- `Content-Length` is required and must be a non-negative integer; a missing
  header returns `411 content length required`, a malformed one `400 invalid
  content length`.
- `Transfer-Encoding` is rejected with `400 transfer encoding not supported`.
- The body limit is 16384 bytes, except `/api/config/restore` which allows
  262144 bytes; exceeding it returns `413 payload too large`.
- The body must be one UTF-8 JSON object. Malformed JSON or duplicate keys return
  `400 invalid JSON`; a non-object body returns `400 JSON body must be an object`.
- Every route accepts exactly the keys documented below. Missing, extra or
  differently named keys return `400 invalid request body`.

### 1.3 Header names

| Header                                        | Side               | Meaning                                                                 |
| --------------------------------------------- | ------------------ | ----------------------------------------------------------------------- |
| `X-Kidfw-Lab: 1`                              | request (admin POST) | Required lab marker; missing value returns `403 missing lab header`  |
| `Authorization: Bearer <TOKEN>`               | request (device POST, except `/v1/pair`) | Device token issued at pairing; invalid or revoked returns `401` |
| `Content-Type`, `Content-Length`, `Transfer-Encoding` | request    | See section 1.2                                                          |
| `Host`, `Origin`                              | request            | See section 1.1                                                          |
| `Cache-Control: no-store`                     | response           | Sent on every response                                                   |
| `X-Content-Type-Options: nosniff`             | response           | Sent on every response                                                   |
| `Connection: close`                           | response (errors)  | Errors close the connection so unread request bytes cannot desynchronize keep-alive |

### 1.4 Errors and staleness

- Every failure is a JSON body of the form `{"error": "<short reason>"}` with the
  HTTP status listed in section 6. Internal details are never leaked; unexpected
  failures become `400 request failed`.
- Every state change increments a global integer `version`. Mutating admin routes
  require `expectedVersion` to equal the current `version`; a mismatch returns
  `409 stale version`. Re-read state and retry after any `409`.
- The home-policy routes (`/api/publish`, `/api/rollback`) instead take
  `expectedRevision`, matched against the home profile's policy revision; a
  mismatch returns `409 stale revision`.
- Device `/v1/ack` requires `revision` to equal the device's current
  `targetRevision`; otherwise `409 stale revision`.
- Before every operation the coordinator reconciles state: expired exceptions are
  dropped (audited as `exception.expire`), and whenever the effective settings of
  a paired device change — a window starts or ends, an exception expires — the
  `version` is incremented and affected devices move to `pending` with a new
  `targetRevision`, without any admin action.
- The revision ceiling is `2147483647`. At the ceiling, further writes return
  `409 revision limit reached`.

### 1.5 Identifiers

- Policy `revision`, global `version`, window indices and device revisions are
  integers. Exception, request and audit ids are opaque hex strings.
- Device labels are fixed synthetic identifiers validated against a server-side
  allowlist; each label maps to exactly one platform, `android` or `ios`.
- Profile ids are `home`, `study`, `weekend` for built-ins and `custom-1`,
  `custom-2`, … for created profiles.
- Request ids are scoped to the pairing that created them; a device only ever
  sees requests made under its current pairing.

## 2. Data model

### 2.1 Policy

A policy object has exactly the keys `schema`, `revision`, `startHour`,
`endHour`, `downtimeEnabled`, `services`:

```json
{
  "schema": "kidfw.lab/1",
  "revision": 1,
  "startHour": 22,
  "endHour": 5,
  "downtimeEnabled": true,
  "services": {
    "facebook": "allow",
    "instagram": "allow",
    "youtube": "allow",
    "zalo": "allow",
    "tiktok": "allow"
  }
}
```

- `schema` must be exactly `kidfw.lab/1`.
- `revision` is an integer in `1..2147483647`.
- `startHour` and `endHour` are integers in `0..23` and must differ. The downtime
  interval is `[startHour, endHour)`, wrapping past midnight when
  `startHour > endHour`.
- `downtimeEnabled` is a boolean.
- `services` must contain exactly `facebook`, `instagram`, `youtube`, `zalo`,
  `tiktok`, each mapped to `allow`, `limit` or `block`.

Evaluation of one synthetic sample (service, kind, signal, hour) against a policy:

- Downtime active and `downtimeEnabled` → `paused`.
- Rule `block` → `blocked`.
- Rule `limit` and kind `short` → `limited` when `signal` is true, otherwise
  `unavailable`.
- Otherwise → `allowed`.

Kinds are `short`, `ordinary`, `chat`, `call`; outcomes are `allowed`, `limited`,
`unavailable`, `blocked`, `paused`.

### 2.2 Schedule

A schedule object is exactly `{"windows": [...], "holidays": [...]}`:

- At most 32 windows and 60 holiday dates; holiday dates are unique strict
  `YYYY-MM-DD` strings.
- A window has exactly the keys `kind`, `days`, `start`, `end`, `service`,
  `rule`:
  - `kind`: `study`, `bedtime`, `weekend` or `holiday`.
  - `days`: non-empty array of unique integers `1..7` (ISO weekdays, `6`/`7` =
    Sat/Sun). `weekend` windows may only start on `6` or `7`.
  - `start`, `end`: strict `HH:MM` (24-hour), and must differ. When `end` is not
    after `start` the window is overnight: the after-midnight portion belongs to
    the local start day.
  - `holiday` windows are active only on dates listed in `holidays`.
  - `service`: one of the five service ids, or `all`.
  - `rule`: `allow`, `limit` or `block`.
- Array order is significant: within one precedence level, later windows win.

### 2.3 Effective resolution

Given a profile policy, its schedule, and the device's exceptions:

- Precedence, lowest to highest: `weekend` < `study` < `bedtime` < `holiday`.
  Within a kind, later array items win per service. A window with `service: "all"`
  sets the rule for every service.
- Unexpired exceptions override everything with `allow` for their service.
- If any window is active or any exception is active, the effective policy has
  `downtimeEnabled: false` (the base hours are retained).

### 2.4 Exceptions and expiry

An exception is `{id, label, service, expiresAt, source}` where `source` is
`admin` or `request`:

- Created by an admin (`minutes` 1..120 from now) or by approving a device
  request (`minutes` taken from the request). `expiresAt` is creation time plus
  those minutes, in UTC.
- There is at most one active exception per label and service; creating a new one
  replaces the existing one.
- Expired exceptions are removed lazily during reconciliation and audited as
  `exception.expire`. Expiry can change effective state and bump the version,
  which marks affected devices `pending`.
- Cancelling removes an exception immediately.

### 2.5 Requests

A request is `{id, label, service, minutes, status, createdAt, decidedAt}`:

- `minutes` is an integer in `1..120`; `status` is `pending`, `approved`,
  `denied` or `cancelled`; `decidedAt` is null while pending.
- A device creates a request; at most one request may be pending per label and
  service.
- Approving creates an exception with `source: "request"`; denying creates none.
  Revoking or unpairing a device cancels its pending requests.
- At most 200 resolved (non-pending) requests are kept; the oldest are trimmed.
- The audit log keeps at most 200 entries, newest first. Audit actions include
  `pair`, `unpair`, `revoke`, `assign`, `publish`, `restore`, `create`, `rename`,
  `schedule`, `exception.add`, `exception.cancel`, `approve`, `deny`, `request`,
  `config.restore`, `exception.expire`.

### 2.6 Profiles

- Built-in profiles are `home` (Home), `study` (Study), `weekend` (Weekend) and
  always exist. Up to 12 profiles in total.
- Custom profiles are created by copying an existing profile (`copyFrom`) and get
  ids `custom-1`, `custom-2`, … in creation order.
- Names are 1..32 characters of `A-Z`, `a-z`, `0-9`, space, `_`, `-`, may not
  start or end with a space, and must be unique across profiles ignoring case.
  Built-in profiles cannot be renamed.
- Each profile holds a policy and a revision history, newest first. Each history
  entry is `{revision, action, restoredFrom, createdAt, policy}` with `action`
  one of `initial`, `publish`, `restore`.
- Devices are assigned to exactly one profile. Pairing always starts a device on
  `home`.

### 2.7 Devices

A device entry is
`{label, platform, profileId, targetRevision, lastRevision, status, lastSyncAt}`:

- `status` is `pending` (waiting for an ack), `synced` or `revoked`.
- `targetRevision` is the version the device should converge to; `lastRevision`
  is the last acknowledged one; `lastSyncAt` is the UTC timestamp of the last ack
  (null before the first sync).
- Revoked devices have their token removed and are excluded from effective
  computation. Only the SHA-256 digest of a device token is persisted.

## 3. Admin API

The admin server serves the management UI and the admin JSON API. GET routes need
no credentials; the loopback bind plus Host/Origin checks are the guard.

### 3.1 GET routes

| Route                 | Response                                                                 |
| --------------------- | ------------------------------------------------------------------------ |
| `/api/state`          | Home view: `{policy, canRollback, devices: [{label, platform, lastRevision, status}]}` |
| `/api/family`         | `{version, profiles: [{id, name, policy, history}], devices, persistent}` |
| `/api/manage`         | Everything in `/api/family` plus `timezone`, `now`, `schedules`, `effective`, `exceptions`, `requests`, `audit` |
| `/api/config/export`  | Portable config: `{schema: "kidfw.config/1", profiles: [{id, name, policy, schedule}]}` |

Notes:

- `canRollback` is true when the home profile has a previous revision that
  `/api/rollback` can restore.
- `schedules` maps every profile id to `{windows, holidays}`.
- `effective` maps each active device label to its full effective policy object
  (section 2.1 shape, with `revision` equal to the device's `targetRevision`).
- Static UI assets are served only by the admin server: `/`, `/index.html`,
  `/app.js`, `/console.css`, `/planner.js`, `/tools.js`, `/locale.js`, `/hub.js`,
  `/compare.js`, `/planner.css`, `/tools.css`, `/hub.css`, `/compare.css`. A
  missing asset returns `404 not found`.

### 3.2 POST routes

Every admin POST requires `X-Kidfw-Lab: 1`. The request key sets below are exact.

| Route                   | Keys (exact)                                      | Response shape        |
| ----------------------- | ------------------------------------------------- | --------------------- |
| `/api/invite`           | `label`, `platform`                               | `{code, expiresIn}`   |
| `/api/revoke`           | `label`                                           | home view             |
| `/api/publish`          | `expectedRevision`, `policy`                      | home view             |
| `/api/rollback`         | `expectedRevision`                                | home view             |
| `/api/assign`           | `label`, `profileId`, `expectedVersion`           | family state          |
| `/api/assign/bulk`      | `labels`, `profileId`, `expectedVersion`          | manage state          |
| `/api/profile/publish`  | `profileId`, `expectedVersion`, `policy`          | family state          |
| `/api/profile/restore`  | `profileId`, `expectedVersion`, `revision`        | family state          |
| `/api/profile/create`   | `name`, `copyFrom`, `expectedVersion`             | manage state          |
| `/api/profile/rename`   | `profileId`, `name`, `expectedVersion`            | manage state          |
| `/api/schedule`         | `profileId`, `windows`, `holidays`, `expectedVersion` | manage state     |
| `/api/exception`        | `label`, `service`, `minutes`, `expectedVersion`  | manage state          |
| `/api/exception/cancel` | `id`, `expectedVersion`                           | manage state          |
| `/api/request/decide`   | `id`, `decision`, `expectedVersion`               | manage state          |
| `/api/config/restore`   | `config`, `expectedVersion`                       | manage state          |
| `/api/simulate`         | `label`, `date`, `time`, `service`, `kind`, `signal` | simulation result (section 5) |
| `/api/conflicts`        | `windows`, `holidays`                             | `{conflicts}` (section 5) |

Per-route behavior:

- `/api/invite` — creates a single-use six-digit numeric invite code for a label
  whose allowlisted platform matches `platform` (`android` or `ios`). Responds
  `{"code": "<CODE>", "expiresIn": 300}`. An already-paired label returns
  `409 device already paired`; a label/platform mismatch returns
  `400 invalid label or platform`.
- `/api/revoke` — revokes a device: its token stops working, its exceptions are
  removed, its pending requests are cancelled and its invites are invalidated.
  Unknown label returns `404 unknown device`; revoking an already-revoked device
  is a no-op that returns the current home view.
- `/api/publish` — replaces the home policy. The submitted policy's `revision`
  must equal `expectedRevision` (`400 policy revision mismatch`), the changed
  settings must differ from the current ones (`409 policy unchanged`), and
  `expectedRevision` must be current (`409 stale revision`). On success the home
  profile gains a new revision and its devices become `pending`.
- `/api/rollback` — restores the previous home revision as a new revision
  (history action `restore`). With nothing to restore: `409 nothing to roll back`.
- `/api/assign`, `/api/assign/bulk` — move one device or a list of devices to a
  profile. Unknown devices return `404 unknown device`; revoked devices,
  unchanged assignments and stale versions return `409 device revoked`,
  `409 assignment unchanged`, `409 stale version`. Bulk labels must be unique and
  known; the whole call is atomic.
- `/api/profile/publish` — publishes a new policy revision for any profile
  (same revision/unchanged rules as `/api/publish`).
- `/api/profile/restore` — restores a past revision of a profile
  (`404 unknown revision` when it is not in that profile's history).
- `/api/profile/create` — copies the policy of `copyFrom` into a new custom
  profile (`404 unknown profile` for an unknown source, `409 profile name already
  exists`, `409 profile limit reached`).
- `/api/profile/rename` — renames a custom profile only (`400 built-in profile
  cannot be renamed`, `409 name unchanged`, `409 profile name already exists`).
- `/api/schedule` — replaces the whole schedule of a profile; devices on that
  profile become `pending` when the effective state changes
  (`409 schedule unchanged` when identical).
- `/api/exception` — grants `minutes` (1..120) of `allow` for one service on one
  device (`404 unknown device`, `409 device revoked`). Replaces any existing
  exception for the same label and service.
- `/api/exception/cancel` — removes an exception by id (`404 unknown exception`).
- `/api/request/decide` — decides a pending device request; `decision` must be
  `approve` or `deny`. Approval grants an exception for the requested minutes;
  `404 unknown request`, `409 request already resolved`, `409 device revoked`
  (approve on a revoked device).
- `/api/config/restore` — imports a portable config. The object must have exactly
  the keys `schema` (`"kidfw.config/1"`) and `profiles`; 3..12 profile entries in
  order, built-in ids and names fixed, custom ids `custom-N` in order, each entry
  `{id, name, policy, schedule}` with a valid policy at `revision: 1` and a valid
  schedule. Changed profiles get new policy revisions, new profiles are inserted,
  affected devices become `pending`. An import that changes nothing returns
  `409 config unchanged`; name or profile-limit conflicts return `409`.

## 4. Device (mobile) API

The device server serves only the routes below, all POST. Every route except
`/v1/pair` requires `Authorization: Bearer <TOKEN>` with the token issued at
pairing; an invalid or revoked token returns `401 invalid or revoked token`.
Token checks happen before the request body is read.

| Route        | Auth   | Keys (exact)          | Response                                   |
| ------------ | ------ | --------------------- | ------------------------------------------ |
| `/v1/pair`   | none   | `code`, `platform`    | `{token, label, policy}`                   |
| `/v1/sync`   | bearer | none (body must be `{}`) | `{policy}`                              |
| `/v1/ack`    | bearer | `revision`            | `{ok: true}`                               |
| `/v1/unpair` | bearer | none (body must be `{}`) | `{ok: true}`                            |
| `/v1/request`| bearer | `service`, `minutes`  | `{ok: true, status: "pending"}`            |
| `/v1/status` | bearer | none (body must be `{}`) | `{now, requests, exceptions}`           |

Pairing flow:

1. An admin calls `/api/invite` and obtains a six-digit code valid for 300
   seconds.
2. The device calls `/v1/pair` with the code and its platform. The response
   contains the device token **once**; only its SHA-256 digest is stored. The
   device starts on profile `home` with status `pending`.
3. The device calls `/v1/sync` to fetch its effective policy (section 2.1 shape,
   `revision` equal to its `targetRevision`), applies it, then calls `/v1/ack`
   with that revision. The ack sets status `synced`, updates `lastRevision` and
   `lastSyncAt`; a revision that is not the current `targetRevision` returns
   `409 stale revision`.
4. `/v1/request` asks for `minutes` (1..120) of one service; a duplicate pending
   request for the same service returns `409 request already pending`.
   `/v1/status` returns `{now, requests, exceptions}` where `requests` holds at
   most 5 entries — the newest per service, newest first — and `exceptions`
   lists the device's unexpired exceptions (`{service, expiresAt, source}`).
5. `/v1/unpair` revokes the device from the device side: the token stops working,
   exceptions are removed and pending requests are cancelled.

Pairing rate limiting: malformed codes, unknown or expired codes and wrong
platforms count as failures. At 20 failures within any 60-second window,
`/v1/pair` returns `429 too many attempts` until the window passes. A successful
pair clears the counter. Failure messages are `400 invalid pairing request`
(malformed), `400 invalid or expired code` (unknown or expired) and
`400 wrong platform`.

## 5. Simulator and conflict analysis

Both endpoints are read-only: they evaluate the current management state without
mutating it, and invalid input returns `400 request failed` without leaking
details.

### 5.1 POST /api/simulate

Evaluates one explicit local minute for one paired device.

Request keys (exact): `label`, `date` (strict `YYYY-MM-DD`), `time` (strict
`HH:MM` in `Asia/Ho_Chi_Minh`), `service` (one of the five services), `kind`
(`short`, `ordinary`, `chat`, `call`), `signal` (explicit boolean).

The label must identify an active paired device; its profile policy, schedule and
exceptions are taken from the current state. Unexpired exceptions affect the
result only when the selected minute is the current or a future minute — grants
are never projected backwards into past minutes.

Response:

```json
{
  "outcome": "allowed",
  "rule": "allow",
  "source": "base",
  "windowIndex": null,
  "explanation": "No schedule window or active exception applies at …",
  "profileId": "home",
  "timezone": "Asia/Ho_Chi_Minh"
}
```

- `outcome`: `allowed`, `limited`, `unavailable`, `blocked` or `paused`.
- `rule`: the resolved rule for the service (`allow`, `limit`, `block`).
- `source`: `exception`, `downtime`, `base`, or the kind of the winning window
  (`weekend`, `study`, `bedtime`, `holiday`).
- `windowIndex`: 0-based index of the winning window, or null.
- `explanation`: one English sentence describing the decision.

### 5.2 POST /api/conflicts

Analyzes a schedule for overlapping windows that assign different rules.

Request keys (exact): `windows`, `holidays` (validated exactly like section 2.2).

Response: `{"conflicts": [{"first": 0, "second": 1, "winner": 1, "days": [1, 7], "reason": "…"}]}`

- Only pairs that can be simultaneously active, share service scope (same
  service, or either is `all`), and assign different rules are reported.
- `first`, `second`, `winner` are 0-based window indices; `days` lists the ISO
  weekday numbers (`1..7`) on which an overlap can occur; `reason` is a human
  readable explanation. Overnight windows are attributed to the local day on
  which the overlap actually occurs, and holiday windows count only on their
  listed start dates.
- Winner: higher kind precedence wins (`holiday` > `bedtime` > `study` >
  `weekend`); within the same kind, the later array item wins.

## 6. Error reference

Every error body is `{"error": "<reason>"}` with `Connection: close`.

| Status | Reasons |
| ------ | ------- |
| 400    | `invalid content length`, `incomplete body`, `invalid JSON`, `JSON body must be an object`, `invalid request body`, `invalid path`, `transfer encoding not supported`, `invalid label or platform`, `invalid label`, `invalid policy`, `policy revision mismatch`, `invalid expectedRevision`, `invalid expectedVersion`, `invalid profile`, `invalid profile name`, `invalid profile entry`, `invalid profile id`, `invalid source profile`, `invalid revision`, `invalid minutes`, `invalid service`, `invalid exception id`, `invalid request id`, `invalid decision`, `invalid labels`, `invalid config`, `invalid schedule`, `invalid pairing request`, `built-in profile cannot be renamed`, `request failed` |
| 401    | `invalid or revoked token` |
| 403    | `invalid host`, `invalid origin`, `missing lab header` |
| 404    | `not found`, `unknown device`, `unknown profile`, `unknown revision`, `unknown exception`, `unknown request` |
| 405    | `method not allowed` |
| 409    | `stale version`, `stale revision`, `device already paired`, `device revoked`, `assignment unchanged`, `policy unchanged`, `schedule unchanged`, `config unchanged`, `nothing to roll back`, `revision limit reached`, `profile limit reached`, `profile name already exists`, `name unchanged`, `request already pending`, `request already resolved` |
| 411    | `content length required` |
| 413    | `payload too large` |
| 415    | `content type must be application/json` |
| 429    | `too many attempts` |
| 500    | `storage write failed`, `corrupted database`, `schedule evaluation failed` |

A typical client loop is: read `/api/manage` (or `/api/family`), take `version`
as `expectedVersion` for the next mutation, and on any `409` re-read and retry.
