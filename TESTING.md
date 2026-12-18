# Building and testing

From the repository root, run the same entry points used by GitHub Actions:

```sh
python3 -B scripts/ci.py check
python3 -B scripts/ci.py test
python3 -B scripts/ci.py smoke
```

`check` validates version consistency, source manifests, strict policy fixtures, Android/iOS project structure and the shared contract. `test` runs the Python unit suite (149 tests) with temporary files and local-only ports. `smoke` exercises parallel simulated clients and server recovery. The longer optional run is `python3 -B qa/reliability.py --rounds 1200 --interval 6.05 --restart-every 40`; it runs seven simulated HTTP clients, not seven physical devices, and its duration depends on the host.

## Build clients

Use an isolated working copy with prepared toolchains. Android requires Gradle 8.9, JDK 17, Android SDK 35 and a prepared offline dependency cache. For iOS use Xcode on macOS with a Simulator runtime. Build commands do not deploy to hardware.

```sh
python3 -B scripts/ci.py android
python3 -B scripts/ci.py ios
```

The Android debug APK uses the standard Android debug key; signed release APKs are produced by the manual release workflow. Do not install test APKs on personal devices.

For iOS UI tests, copy `apps/ios` to a disposable workspace. Place `qa/apple-overlay/LabUITests.swift` beside the application sources, its `project.pbxproj` under `KidFirewallLab.xcodeproj`, and `LabUISmoke.xcscheme` in the shared schemes folder. Select a dedicated test simulator explicitly. Run hosted tests with the `KidFirewallLab` scheme and UI tests with `LabUISmoke`. The standalone `preview.py --check` command takes `--simulator` and `--app`; `--start` opts into launching the selected simulator and console. The launcher does not discover or choose a physical device.

For a synthetic integration test, map each guest’s loopback device port 18744 to the isolated server. The test driver uses a separate listener per client on guest port 18746. For example, start `python3 -B qa/extension_driver.py --participant 'Pixel 3:18746' --db "$FRESH_DB"` with a new private database, then run `testR8Extension` on the selected emulator. For `testR7AutoSync` use `qa/sync_driver.py` with a participant in the form `Pixel 3:18746:study`. These are opt-in test scenarios; do not use an existing session database or real user information.

## GitHub Actions

- `ci.yml` — server preflight, 149 Python tests, smoke simulation, deterministic source packaging and checksum verification.
- `android.yml` — builds the debug and instrumentation APKs and runs Android static project checks. Instrumented tests that need hardware virtualization remain local/emulator-lab work.
- `ios.yml` — builds the Simulator app and runs the hosted XCTest suite using Xcode 26 on a macOS runner.
- `docker.yml` — builds the `backend` and `web` images, runs a Docker Compose smoke test, pushes both images to GitHub Container Registry on `v*` tags (and dev/manual tags), and creates a notes-only GitHub Release. No mobile binaries are attached to releases.
- `security-scan.yml` — runs Trivy filesystem (vuln/secret/misconfig) and image scans for backend/web with a pinned Trivy release, daily and on PR/main/tag; `security-gate` requires both to pass.
- `mobile-release.yml` — manual-only on `main`; uses the protected `mobile-release` environment to sign an Android APK, distribute it through Firebase App Distribution, archive/export a signed iOS IPA and upload it to TestFlight.

All pull-request workflows use read-only permissions and no signing credentials. The release workflow expects these protected environment secrets (never commit them to the repository):

| Purpose | Secret names |
| --- | --- |
| Android signing | `ANDROID_UPLOAD_KEYSTORE_BASE64`, `ANDROID_UPLOAD_KEYSTORE_PASSWORD`, `ANDROID_UPLOAD_KEY_ALIAS`, `ANDROID_UPLOAD_KEY_PASSWORD` |
| Firebase App Distribution | `FIREBASE_APP_ID`, `GCP_WORKLOAD_IDENTITY_PROVIDER`, `GCP_SERVICE_ACCOUNT` |
| iOS signing | `APPLE_TEAM_ID`, `IOS_DIST_P12_BASE64`, `IOS_DIST_P12_PASSWORD`, `IOS_PROFILE_BASE64`, `IOS_PROFILE_NAME` |
| TestFlight upload | `ASC_KEY_ID`, `ASC_ISSUER_ID`, `ASC_APP_APPLE_ID`, `ASC_KEY_P8_BASE64` |

The release jobs check whether their secrets are configured and skip signing with a notice when they are not. Never place keystores, `.p12`/`.p8` files, mobileprovision profiles or passwords in the repository.

Dependabot configuration lives in `.github/dependabot.yml` (GitHub Actions, Android Gradle and Docker base images). Dependabot alerts/vulnerability alerts are managed from the private infrastructure repository (`vulnerability_alerts: true`).

## Source archive

GitHub Actions runs validation on pull requests and pushes to `main` or `v*` tags. Pushes and manual runs also produce a verified source-only ZIP and its SHA-256 checksum. Signed Android/iOS artifacts come from the manual mobile release workflow and are distributed to Firebase/TestFlight, not attached to GitHub Releases.

```sh
python3 -B scripts/ci.py package --output dist
python3 -B qa/release.py verify dist/kid-firewalls-11.0.0.zip --commit "$(git rev-parse HEAD)" --repo .
```

Use an empty output folder. `config/sources.txt` lists reviewed relative paths. Refresh `shared/*.sha256` when an application or contract input changes. Do not add private configuration, build outputs, local session data or credentials to the list. Keep a trusted copy of the expected archive digest separately.
