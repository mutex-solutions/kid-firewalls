# Android build and simulator client

Use JDK 17, Gradle 8.9 and Android SDK 35 with build tools 35.0.0 and a prepared offline dependency cache. From the repository root run:

```sh
python3 -B scripts/ci.py android
```

The debug APK uses the standard Android debug key and is not a release signature. Signed release APKs are produced by the manual release workflow and attached to [GitHub Releases](https://github.com/mutex-solutions/kid-firewalls/releases/latest). `scripts/ci.py android` does not install or deploy anything.

The application uses synthetic examples only. The optional pairing flow needs the `INTERNET` permission solely for local loopback (`127.0.0.1:18744`). The test APK is separate. Do not install it on a personal device; use an isolated emulator with loopback mapping for device requests. See [Testing](../../TESTING.md) for separate driver/test ports and the [usage guide](../../docs/usage.md#4-connect-the-android-simulator) for pairing steps.
