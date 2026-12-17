# Building and testing

From the repository root, run the same entry points used by GitHub Actions:

```sh
python3 -B scripts/ci.py check
python3 -B scripts/ci.py test
python3 -B scripts/ci.py smoke
```

The checks validate version consistency and native inputs before running the reference policy cases. The test suite uses temporary files and local-only ports. Smoke tests exercise parallel clients and server recovery. The longer optional run is `python3 -B qa/reliability.py --rounds 1200 --interval 6.05 --restart-every 40`. It runs seven simulated HTTP clients, not seven physical devices. Test time depends on the host.

## Build clients

Use an isolated working copy with prepared toolchains. Android requires Gradle 8.9, JDK 17, Android SDK 35 and a populated offline cache. For iOS use Xcode on macOS with a Simulator runtime. The build commands do not deploy to hardware.

```sh
python3 -B scripts/ci.py android
python3 -B scripts/ci.py ios
```

For iOS UI tests, copy `apps/ios` to a disposable workspace. Place `qa/apple-overlay/LabUITests.swift` beside the application sources, its `project.pbxproj` under `KidFirewallLab.xcodeproj`, and `LabUISmoke.xcscheme` in the shared schemes folder. Select a dedicated test simulator explicitly. Run hosted tests with the `KidFirewallLab` scheme and UI tests with `LabUISmoke`. The standalone `preview.py --check` command takes `--simulator` and `--app`; `--start` opts into launching the selected simulator and console. The launcher does not discover or choose a physical device.

For a synthetic integration test, map each guest’s loopback device port 18744 to the isolated server. The test driver uses a separate listener per client on guest port 18746. For example, start `python3 -B qa/extension_driver.py --participant 'Pixel 3:18746' --db "$FRESH_DB"` with a new private database, then run `testR8Extension` on the selected emulator. For `testR7AutoSync` use `qa/sync_driver.py` with a participant in the form `Pixel 3:18746:study`. These are opt-in test scenarios; do not use an existing session database or real user information.

## GitHub Actions

The `ci.yml` workflow runs the server-side checks, tests, smoke run and source packaging. `android.yml` builds the debug and instrumentation APKs and runs the Android static project checks. Instrumented Android tests require a prepared local emulator. `ios.yml` builds the Simulator app and runs the hosted XCTest suite on the newest available iOS runtime. These workflows run for pull requests, pushes to `main` and version tags, and manual dispatches; they use read-only permissions and no signing credentials.

`mobile-release.yml` is manual-only on `main` and uses the protected `mobile-release` environment. Signing and distribution run only when the corresponding secrets are configured:

| Platform | Secrets |
| --- | --- |
| Android APK signing | `ANDROID_UPLOAD_KEYSTORE_BASE64`, `ANDROID_UPLOAD_KEYSTORE_PASSWORD`, `ANDROID_UPLOAD_KEY_ALIAS`, `ANDROID_UPLOAD_KEY_PASSWORD` |
| Firebase App Distribution (optional) | `FIREBASE_APP_ID`, `GCP_WORKLOAD_IDENTITY_PROVIDER`, `GCP_SERVICE_ACCOUNT` |
| iOS signing | `APPLE_TEAM_ID`, `IOS_DIST_P12_BASE64`, `IOS_DIST_P12_PASSWORD`, `IOS_PROFILE_BASE64`, `IOS_PROFILE_NAME` |
| TestFlight upload (optional) | `ASC_KEY_ID`, `ASC_ISSUER_ID`, `ASC_APP_APPLE_ID`, `ASC_KEY_P8_BASE64` |

All values are stored in 1Password under `infra-repo-secrets/kid-firewalls-mobile-release` and referenced in `pulumi/github-repos/repos/kid-firewalls.yaml` in the private infrastructure repository. Do not put signing files, provider API keys or passwords in this repository. Until those values are synchronized, the release job skips signed artifacts with a notice; the ordinary Android and iOS CI jobs still build and test the project.

## Source archive

GitHub Actions runs validation on pull requests and pushes to `main` or `v*` tags. Pushes and manual runs also produce a verified source-only ZIP and its SHA-256 checksum. Native builds are local and require the prepared toolchains above. No job publishes a signed application or needs deployment credentials.

```sh
python3 -B scripts/ci.py package --output dist
python3 -B qa/release.py verify dist/kid-firewalls-11.0.0.zip --commit "$(git rev-parse HEAD)" --repo .
```

Use an empty output folder. `config/sources.txt` lists reviewed relative paths. Refresh `shared/*.sha256` when an application or contract input changes. Do not add private configuration, build outputs, local session data or credentials to the list. Keep a trusted copy of the expected archive digest separately.
