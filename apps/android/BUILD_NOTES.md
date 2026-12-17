# Android build

Use JDK 17, Gradle 8.9 and Android SDK 35 with build tools 35.0.0 and a prepared offline dependency cache. From the repository root run `python3 -B scripts/ci.py android`. The debug APK uses the standard Android debug key; this is not a release signature. No publishing or installation is performed.

The application uses synthetic examples only. The optional pairing flow needs the Internet permission for local loopback. The test APK is separate. Do not install it on a personal device. Use an isolated emulator and an explicit loopback mapping for device requests. See the test guide for the separate driver and test ports.
