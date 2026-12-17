# iOS Simulator

Use a prepared Mac with Xcode and an available iOS Simulator runtime. From the repository root run `python3 -B scripts/ci.py ios`. This builds for Simulator and does not provision physical devices. The shared scheme is `KidFirewallLab`. The optional UI test overlay in `qa/apple-overlay` is for a disposable project copy, not the app target.
