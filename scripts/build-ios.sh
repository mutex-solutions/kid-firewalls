#!/bin/bash
# build-ios.sh - offline iOS Simulator build/test helper for KidFirewallLab.
#
# Lives in scripts/ at the repository root; the Xcode project is at
# apps/ios/ (resolved relative to this script). Stock macOS bash 3.2 compatible.
#
# Guarantees enforced here:
#   * macOS only; refuses other platforms and missing/broken Xcode or
#     simulator tools (xcodebuild, xcrun simctl, iphonesimulator SDK).
#   * Refuses incomplete Xcode first-launch setup, and requires at least one
#     available iOS 16+ simulator runtime (queried via simctl runtimes JSON).
#   * iOS Simulator ONLY: generic destination (--build) or an explicit
#     user-supplied simulator UDID (--test); no real-device path; never
#     enumerates or auto-selects simulators or physical devices.
#   * Offline: no package updates/resolves, no provisioning, no network.
#   * No signing changes: no CODE_SIGN*/DEVELOPMENT_TEAM/provisioning flags
#     passed or stored; simulator builds need no signing material.
#   * Conflicting mode flags rejected; its own output never echoes UDIDs or
#     private paths. Default (--check) verifies layout and builds NOTHING.
#
# Honesty: static checks never equal a build. Only --build/--test invoke
# xcodebuild, and their results depend on the local macOS/Xcode toolchain.
set -u

PROG=${0##*/}
SCHEME=KidFirewallLab
die() { printf '%s: error: %s\n' "$PROG" "$1" >&2; exit 1; }
info() { printf '%s: %s\n' "$PROG" "$1"; }
setmode() { [ -z "$SEEN" ] || [ "$SEEN" = "$1" ] || die "conflicting mode flags: $SEEN vs $1"; SEEN=$1; MODE=$1; }

usage() {
  printf 'Usage: %s [--check] [--build] [--test --udid <SIMULATOR-UDID>]\n' "$PROG"
  printf '  (no arguments) same as --check\n'
  printf '  --check        verify macOS, Xcode first-launch/tools/SDK, an available iOS 16+ simulator runtime and repository layout; build nothing\n'
  printf '  --build        build for the generic iOS Simulator destination (Debug)\n'
  printf '  --test --udid  run hosted tests on the explicitly supplied simulator UDID\n'
  printf 'Never enumerates simulators or physical devices; conflicting mode flags are rejected.\n'
}

MODE=check
SEEN=
UDID=
while [ $# -gt 0 ]; do
  case $1 in
    --check)   setmode check ;;
    --build)   setmode build ;;
    --test)    setmode test ;;
    --udid)    [ $# -ge 2 ] || die "--udid requires a value"
               UDID=$2; shift 2; continue ;;
    --udid=*)  UDID=${1#--udid=}; shift; continue ;;
    -h|--help) usage; exit 0 ;;
    *)         usage >&2; die "unknown argument: $1" ;;
  esac
  shift
done

# --- platform and tool gates (all modes) -------------------------------------
[ "$(uname -s)" = "Darwin" ] || die "not macOS (uname=$(uname -s)); refusing to run"

command -v xcodebuild >/dev/null 2>&1 || die "xcodebuild not found; install and select Xcode"
xcodebuild -version >/dev/null 2>&1 || die "xcodebuild failed; Xcode is missing or not selected"
xcodebuild -checkFirstLaunchStatus >/dev/null 2>&1 || die "Xcode first-launch setup is incomplete (xcodebuild -checkFirstLaunchStatus failed); complete first-launch setup in Xcode"
command -v xcrun >/dev/null 2>&1 || die "xcrun not found; Xcode command line tools are missing"
xcrun --find simctl >/dev/null 2>&1 || die "simulator tools (simctl) are not available"
xcrun --sdk iphonesimulator --show-sdk-path >/dev/null 2>&1 || die "iOS Simulator SDK unavailable (xcrun --sdk iphonesimulator --show-sdk-path failed)"

# --- simulator runtime gate: require one available iOS 16+ runtime -----------
command -v python3 >/dev/null 2>&1 || die "python3 not found; required to check simulator runtimes"
RUNTIMES_JSON=$(xcrun simctl list runtimes -j 2>/dev/null) || die "could not query simulator runtimes (xcrun simctl list runtimes -j failed)"
printf '%s' "$RUNTIMES_JSON" | python3 -c '
import json, re, sys
try:
    data = json.load(sys.stdin)
except Exception:
    sys.exit(1)
runtimes = data.get("runtimes") if isinstance(data, dict) else None
if not isinstance(runtimes, list):
    sys.exit(1)
def ok(runtime):
    if not isinstance(runtime, dict) or runtime.get("isAvailable") is not True:
        return False
    ident = runtime.get("identifier")
    if not isinstance(ident, str) or not ident.startswith("com.apple.CoreSimulator.SimRuntime.iOS-"):
        return False
    version = runtime.get("version")
    if not isinstance(version, str) or not re.match(r"^[0-9]+(\.[0-9]+)*$", version):
        return False
    return int(version.split(".")[0]) >= 16
sys.exit(0 if any(ok(r) for r in runtimes) else 1)
' || die "no available iOS 16+ simulator runtime (xcrun simctl list runtimes -j); install an iOS 16+ simulator runtime in Xcode"

# --- repository layout: this script lives in scripts/, project at apps/ios/ --
SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd) || die "cannot resolve script directory"
ROOT=$(dirname -- "$SCRIPT_DIR")
PROJECT="$ROOT/apps/ios/KidFirewallLab.xcodeproj"
PBXPROJ="$PROJECT/project.pbxproj"
SCHEMEFILE="$PROJECT/xcshareddata/xcschemes/$SCHEME.xcscheme"
[ -f "$PBXPROJ" ] || die "apps/ios/KidFirewallLab.xcodeproj not found in the repository ($ROOT)"
[ -f "$SCHEMEFILE" ] || die "shared scheme $SCHEME.xcscheme not found under the project"

if [ -n "$UDID" ] && [ "$MODE" != "test" ]; then die "--udid is only valid together with --test"; fi

# --- default mode: check only, build nothing ---------------------------------
if [ "$MODE" = "check" ]; then
  info "platform: macOS $(sw_vers -productVersion 2>/dev/null || printf 'unknown')"
  info "tool:"
  xcodebuild -version 2>/dev/null
  info "project:  apps/ios/KidFirewallLab.xcodeproj (found in the repository)"
  info "scheme:   KidFirewallLab shared scheme (found)"
  info "CHECK OK: macOS, Xcode first-launch/tools/SDK, iOS 16+ simulator runtime and repository layout present."
  info "NOTHING was built or tested here; static checks never equal a build."
  info "Next: --build, or --test with a UDID you obtained yourself."
  exit 0
fi

# --- build: generic iOS Simulator destination, Debug --------------------------
if [ "$MODE" = "build" ]; then
  info "building for the generic iOS Simulator destination (offline; no signing changes)..."
  xcodebuild -project "$PROJECT" -scheme "$SCHEME" -configuration Debug -derivedDataPath "$ROOT/DerivedData" -disableAutomaticPackageResolution -skipPackageUpdates \
    -destination 'generic/platform=iOS Simulator' build \
    || die "xcodebuild build failed (see output above)"
  info "BUILD OK: simulator build finished. No device was involved."
  exit 0
fi

# --- test: only on the explicitly supplied simulator UDID ---------------------
[ -n "$UDID" ] || die "--test requires --udid <SIMULATOR-UDID>; the script never enumerates simulators"
case $UDID in
  *[!0-9A-Fa-f-]*) die "UDID contains unexpected characters (expected hex and dashes only)" ;;
esac
info "running hosted tests on the user-specified simulator UDID (not echoed)..."
info "if that UDID is not an available iOS Simulator, xcodebuild will fail; no device fallback."
xcodebuild -project "$PROJECT" -scheme "$SCHEME" -configuration Debug -derivedDataPath "$ROOT/DerivedData" -disableAutomaticPackageResolution -skipPackageUpdates \
  -destination "platform=iOS Simulator,id=$UDID" test \
  || die "xcodebuild test failed (see output above)"
info "TEST OK: hosted tests ran on the specified simulator. No real device was used."
exit 0
