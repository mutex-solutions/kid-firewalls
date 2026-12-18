# Usage guide

This guide walks through running the Kid Firewalls lab, using each part of the web console, and connecting the Android and iOS simulators on loopback.

> **Simulation only.** The lab uses synthetic devices and policies. It does not monitor activity, inspect traffic, block apps or manage real devices. Keep the console on your own machine; it has no login and binds only to `127.0.0.1`.

## 1. Start the console

Requirements: Python 3.11 or newer with the system time-zone database (`Asia/Ho_Chi_Minh` is the default).

### Option A: Docker Compose

With Docker and Compose v2 installed:

```sh
docker compose up --build
```

Open [http://127.0.0.1:18745/](http://127.0.0.1:18745/). The web service serves the console and proxies `/api/` to the private backend service. Only host loopback is published:

- web console: `127.0.0.1:18745`
- device API for simulators: `127.0.0.1:18744`

The SQLite database lives in the `kid-firewalls-data` volume and survives `docker compose restart`; use `docker compose down -v` to reset. For a published image, set `KIDFW_IMAGE_TAG=v11.0.1` and run `docker compose pull` before `docker compose up`. To stop the stack: `docker compose down`.

### Option B: Python from source

```sh
git clone https://github.com/mutex-solutions/kid-firewalls.git
cd kid-firewalls
python3 -B backend/console.py
```

Open [http://127.0.0.1:18745/](http://127.0.0.1:18745/). The process starts two loopback listeners:

| Listener | Default | Used by |
| --- | --- | --- |
| Admin server | `127.0.0.1:18745` | Browser console and admin API |
| Device server | `127.0.0.1:18744` | Android and iOS simulators |

Without `--db`, all changes live in memory and disappear when you stop the server (Ctrl+C).

### Persist a private session

```sh
umask 077
mkdir -p "$HOME/.local/state/kid-firewalls"
python3 -B backend/console.py --db "$HOME/.local/state/kid-firewalls/console.sqlite"
```

The database file must be owned by you and mode `0600`. Keep it outside the checkout and never share it — it contains pairing digests and policy history.

### Change ports

```sh
python3 -B backend/console.py --admin-port 18755 --device-port 18754
```

Environment variables `KIDFW_ADMIN_PORT`, `KIDFW_DEVICE_PORT`, `KIDFW_DB` and `KIDFW_BIND_HOST` are also supported; CLI flags win. `KIDFW_BIND_HOST` defaults to `127.0.0.1`; `0.0.0.0` is intended only for the private Docker network behind the web proxy, never for direct public exposure. Ports must differ, and the native clients expect the device server on `18744` unless you rebuild them. `--admin-port 0` or `--device-port 0` asks the OS for a temporary port; see `python3 -B backend/console.py --help` for details.

## 2. Change the language

Use the **EN / VI** switch in the header. Both the web console and the native clients include English and Vietnamese copy.

## 3. Explore the console

### Overview

The landing page shows server health, paired devices, pending requests, active exceptions, profiles and the current global version. The setup checklist walks through the first four steps:

1. Pair a lab device.
2. Wait for the first check-in (sync/ack).
3. Edit and publish a policy.
4. Add a schedule window.

Once a device is paired, the **Simulator** panel lets you choose a device, local date/time, service, content kind and signal state to see the resolved outcome, winning window and explanation.

### Profiles

Profiles are reusable policy bundles. Built-in profiles are **Home**, **Study** and **Weekend**; you can create up to 12 profiles total by copying an existing profile.

1. Open **Profiles**.
2. Choose a profile tab and change the base rules or downtime hours.
3. Publish the change. A new revision is created and assigned devices become `pending`.
4. Use **Compare policy versions** to inspect differences between revisions and preview a restore.
5. Restoring a previous revision creates a *new* revision with action `restore`; history is never rewritten.

The **Configuration export & restore** area exports portable JSON containing profiles, policies and schedules only. Restore validates the file first and shows a preview before applying changes.

### Schedules

Schedules add time windows on top of a profile’s base policy.

1. Open **Schedules** and choose a profile.
2. Start from **School week**, **Weekend** or **Summer break**, or add a window manually.
3. Edit the weekly grid; click a bar to change it, or an empty slot/day to add one.
4. Watch the **Overlap check** panel for conflicting windows and which rule wins.
5. Save the schedule. Holiday windows apply only on the holiday dates you list.

Precedence, lowest to highest:

```text
weekend < study < bedtime < holiday < unexpired exception
```

At equal precedence, later windows in the list win. A matched window or active exception disables the generic base downtime for that device while keeping the base hours on the policy.

### Devices

The **Devices** screen creates pairing invites and shows the paired-device roster with last acknowledged revision and sync status.

1. Generate an invite for an allowlisted synthetic label and platform (`android` or `ios`).
2. Copy the six-digit code; it expires after 300 seconds.
3. In the native simulator, open the Family Console pairing section and submit the code.
4. The client receives a one-time token and starts on profile **Home** with status `pending`.
5. From the client, run **Sync now** to fetch the policy and acknowledge the revision.
6. Use **Revoke** in the console or **Disconnect** in the client to invalidate the token and clear its exceptions/requests.

The token stays in client memory only. The server stores only its SHA-256 digest.

### Exceptions and Requests

- **Exceptions** — grant a temporary `allow` for one service on one synthetic device (1–120 minutes), or cancel an active exception. Expired exceptions are removed lazily and audited.
- **Requests** — devices can ask for 1–120 minutes of access. Approve to create an exception with source `request`, or deny to close the request. At most one pending request per device/service is allowed.

### Audit

The **Audit** tab shows recent actions such as pairing, publishing, schedule changes, exception grants/expiry, approvals and config restores (newest first, capped at 200 entries). Use the search box to filter.

## 4. Connect the Android simulator

The Android app is a local preview client that talks only to `http://127.0.0.1:18744` on loopback.

1. Build the debug APK with prepared Gradle/JDK/Android SDK toolchains:

   ```sh
   python3 -B scripts/ci.py android
   ```

2. Start an emulator and install the debug APK, or use a signed release APK from GitHub Releases.
3. Make the emulator’s loopback port reach the host server:

   ```sh
   adb reverse tcp:18744 tcp:18744
   ```

4. Create an invite for a synthetic Android label in **Devices**, open the app, opt in to the local preview and pair with the code. When using Docker Compose, the device API is published on host loopback `127.0.0.1:18744`, so the same `adb reverse` command works.
5. Sync, request extra time, approve/deny in **Requests**, and sync again.

The app is an isolated lab client. Do not install test APKs on personal devices; see [Building and testing](../TESTING.md) and the [device readiness checklist](device-review-template.md).

## 5. Connect the iOS Simulator

1. On macOS with Xcode, build the Simulator app:

   ```sh
   python3 -B scripts/ci.py ios
   ```

2. Boot an iOS Simulator and install/launch the built app.
3. The Simulator shares the Mac’s loopback network, so it can reach `http://127.0.0.1:18744` directly when the backend (or Docker Compose device port) is running on the same Mac.
4. Create an invite for a synthetic iOS label in **Devices**, then pair, sync and request time from the app.

The iOS app supports the same manual sync, opt-in foreground auto-sync, request and disconnect flow as Android. Pairing credentials stay in memory.

## 6. Configuration and database operations

Use JSON export/restore to move profiles and schedules between fresh sessions; devices and history are intentionally excluded. For private SQLite maintenance — verify, backup, upgrade and restore — see [Configuration and data](operations.md).

## 7. Troubleshooting

| Symptom | Check |
| --- | --- |
| Console will not start | Is another process using ports `18745` or `18744`? Pass `--admin-port`/`--device-port` to choose free ports, or stop the other process. |
| Native app cannot pair | Is `python3 -B backend/console.py` running? Is the code still within 300 seconds? On Android, did you run `adb reverse tcp:18744 tcp:18744`? Is the device server on port `18744`? |
| `409 stale version` / `409 stale revision` | Re-read the latest state/version; another action changed it. Retry with the fresh value. |
| Database permission error | Database must be owned by the current user, mode `0600`, absolute path, and not open in another process. |
| Schedule decision differs from expectation | Check timezone (`Asia/Ho_Chi_Minh`), overnight window start day and precedence order; use **Overlap check** and the simulator explanation. |
| Config restore is unchanged | `409 config unchanged` means the imported profiles/policies/schedules match the current state; no write was needed. |

## 8. Safety reminders

- Everything in this project is synthetic; do not enter real names, accounts or traffic.
- Never expose the console to a network interface or place it behind a public proxy.
- Do not commit databases, state files, captured data or signing material.
- The simulator is a learning and design-review tool, not parental-control enforcement.
