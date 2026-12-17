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

## Source archive

GitHub Actions runs validation on pull requests and pushes to `main` or `v*` tags. Pushes and manual runs also produce a verified source-only ZIP and its SHA-256 checksum. Native builds are local and require the prepared toolchains above. No job publishes a signed application or needs deployment credentials.

```sh
python3 -B scripts/ci.py package --output dist
python3 -B qa/release.py verify dist/kid-firewalls-11.0.0.zip --commit "$(git rev-parse HEAD)" --repo .
```

Use an empty output folder. `config/sources.txt` lists reviewed relative paths. Refresh `shared/*.sha256` when an application or contract input changes. Do not add private configuration, build outputs, local session data or credentials to the list. Keep a trusted copy of the expected archive digest separately.
