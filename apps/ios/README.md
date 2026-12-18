# iOS Simulator

Use a prepared Mac with Xcode (the release workflow uses Xcode 26 on macOS) and an available iOS Simulator runtime. From the repository root run:

```sh
python3 -B scripts/ci.py ios
```

This builds for Simulator and does not provision physical devices. The shared scheme is `KidFirewallLab`. The app includes an `AppIcon.appiconset` asset catalog and supports manual sync, opt-in foreground auto-sync, temporary requests and disconnect over loopback `127.0.0.1:18744`.

The optional UI test overlay in `qa/apple-overlay` is for a disposable project copy, not the app target. Signed IPA artifacts are produced by the manual release workflow and attached to [GitHub Releases](https://github.com/mutex-solutions/kid-firewalls/releases/latest); see [Testing](../../TESTING.md) for build, test and release details.
