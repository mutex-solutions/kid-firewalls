# Physical-device readiness checklist

This is a preflight checklist, not permission to install software or proof of enforcement. Keep results outside source control. Use a dedicated test device, never a personal or child account.

See the [usage guide](usage.md) for the local simulator flow and [architecture](architecture.md) for the security boundaries.

- [ ] Record the exact reviewed build and intended platform. Get explicit owner approval for the test, its network scope and any signing or provisioning.
- [ ] Confirm the device can be reset and that no real accounts, messages or traffic will be used. Prepare a removal procedure.
- [ ] Verify bundle identity, permitted capabilities, loopback-only transport and an isolated test relay. Stop if a public endpoint, a new permission or an unknown device is required.
- [ ] Verify startup with consent off, explicit pairing, manual sync, opt-in foreground sync, reset and unpair. No sensitive values may appear in logs or screenshots.
- [ ] Check English/Vietnamese labels, screen-reader navigation, large text, portrait/landscape and keyboard access.
- [ ] Stop the test coordinator, verify a stale or disconnected state, restart and confirm recovery without inventing contact timestamps.
- [ ] Revoke the pairing, remove the test app and any approved temporary relay, and verify that no data or credentials remain on the test device.

Record only a redacted pass/fail summary. A simulator result is not a physical-device or store-readiness result.
