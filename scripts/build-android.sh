#!/usr/bin/env bash
# Offline Android build verifier for the kidfw source repository.
# Lives in scripts/; the Android project is at apps/android/.
# Default --check is read-only.
# --build explicitly opts into offline Gradle debug + androidTest APK assembly.
# Never downloads, installs, makes a wrapper, or contacts devices/network tools.
set -eu
MODE="--check"
if [ "$#" -gt 1 ]; then printf 'Usage: %s [--check|--build]\n' "$0" >&2; exit 2; fi
if [ "$#" -eq 1 ]; then
  case "$1" in
    --check) MODE="--check" ;;
    --build) MODE="--build" ;;
    -h|--help) printf 'Usage: %s [--check|--build]\n  --check read-only prerequisites (default)\n  --build offline assembleDebug + assembleDebugAndroidTest, verify APKs\n' "$0"; exit 0 ;;
    *) printf 'Usage: %s [--check|--build]\n' "$0" >&2; exit 2 ;;
  esac
fi
errors=0
err() { printf 'PREREQUISITE FAIL: %s\n' "$*" >&2; errors=$((errors + 1)); }
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
REPO_ROOT="$(dirname -- "$SCRIPT_DIR")"
BUILD_DIR="$REPO_ROOT/apps/android"
if [ ! -d "$BUILD_DIR" ]; then
  printf 'PREREQUISITE FAIL: apps/android/ not found in the repository (%s)\n' "$REPO_ROOT" >&2
  exit 1
fi
resolve_path() {
  local p="$1" link
  case "$p" in /*) ;; *) p="$PWD/$p" ;; esac
  while [ -L "$p" ]; do
    link="$(readlink "$p")"
    case "$link" in /*) p="$link" ;; *) p="$(dirname -- "$p")/$link" ;; esac
  done
  printf '%s\n' "$p"
}
check_android_tree() {
  local f
  for f in build.gradle settings.gradle gradle.properties app/build.gradle app/src/main/AndroidManifest.xml; do
    [ -f "$BUILD_DIR/$f" ] || err "android project missing apps/android/$f"
  done
}
check_java() {
  local jbin="" jhome="" jver=""
  if [ -n "${JAVA_HOME:-}" ] && [ -x "$JAVA_HOME/bin/java" ]; then jbin="$JAVA_HOME/bin/java"
  else jbin="$(command -v java 2>/dev/null || true)"; fi
  if [ -z "$jbin" ]; then err "JDK 17 not found (set JAVA_HOME or put java 17 on PATH; nothing is installed automatically)"; return 0; fi
  jbin="$(resolve_path "$jbin")"
  jhome="$(cd -- "$(dirname -- "$jbin")/.." && pwd -P)"
  [ -x "$jhome/bin/javac" ] || err "JDK 17 requires javac at $jhome/bin/javac (found JRE or incomplete JDK)"
  if [ -f "$jhome/release" ]; then jver="$(awk -F'"' '$1=="JAVA_VERSION=" {print $2; exit}' "$jhome/release" 2>/dev/null || true)"; fi
  if [ -z "$jver" ]; then err "cannot determine JDK version read-only from $jhome/release; need JDK 17"; return 0; fi
  case "$jver" in 17|17.*) ;; *) err "JDK $jver found at $jhome, required 17" ;; esac
}
check_gradle() {
  local gbin="" ghome="" gver="" jar
  gbin="$(command -v gradle 2>/dev/null || true)"
  if [ -z "$gbin" ]; then err "Gradle 8.9 not found on PATH (prepared offline installation required; no wrapper/download)"; return 0; fi
  gbin="$(resolve_path "$gbin")"
  ghome="$(cd -- "$(dirname -- "$gbin")/.." && pwd -P)"
  for jar in "$ghome"/lib/gradle-launcher-*.jar; do
    [ -f "$jar" ] || continue
    gver="${jar##*/gradle-launcher-}"; gver="${gver%.jar}"; break
  done
  if [ -z "$gver" ]; then err "cannot determine Gradle version read-only from $ghome/lib/gradle-launcher-*.jar; need prepared Gradle 8.9"; return 0; fi
  [ "$gver" = "8.9" ] || err "Gradle $gver found at $ghome, required 8.9"
}
check_sdk() {
  local sdk="${ANDROID_HOME:-}"
  [ -n "$sdk" ] || sdk="${ANDROID_SDK_ROOT:-}"
  if [ -z "$sdk" ] && [ -f "$BUILD_DIR/local.properties" ]; then sdk="$(sed -n 's/^sdk\.dir=//p' "$BUILD_DIR/local.properties" | head -n 1)"; fi
  if [ -z "$sdk" ]; then err "Android SDK not configured (export ANDROID_HOME or ANDROID_SDK_ROOT, or set sdk.dir in apps/android/local.properties)"; return 0; fi
  [ -f "$sdk/platforms/android-35/android.jar" ] || err "Android SDK platform android-35 missing/incomplete at $sdk/platforms/android-35"
  [ -x "$sdk/build-tools/35.0.0/aapt2" ] || err "Android SDK build-tools 35.0.0 missing/incomplete at $sdk/build-tools/35.0.0"
}
check_android_tree
check_java
check_gradle
check_sdk
if [ "$errors" -ne 0 ]; then
  printf 'CHECK FAILED: %d prerequisite problem(s); no build attempted.\n' "$errors" >&2
  exit 1
fi
printf 'CHECK OK: JDK 17, Gradle 8.9, SDK android-35 + build-tools 35.0.0, Android project present.\n'
[ "$MODE" = "--build" ] || exit 0
printf 'Building offline debug and androidTest APKs (no install, no device).\n'
cd "$BUILD_DIR"
gradle --offline --no-daemon --console=plain :app:assembleDebug :app:assembleDebugAndroidTest
main_apk="$BUILD_DIR/app/build/outputs/apk/debug/app-debug.apk"
test_apk="$BUILD_DIR/app/build/outputs/apk/androidTest/debug/app-debug-androidTest.apk"
[ -s "$main_apk" ] || { printf 'BUILD FAIL: expected main debug APK missing or empty: %s\n' "$main_apk" >&2; exit 1; }
[ -s "$test_apk" ] || { printf 'BUILD FAIL: expected test debug APK missing or empty: %s\n' "$test_apk" >&2; exit 1; }
printf 'BUILD OK: main APK present: %s\n' "$main_apk"
printf 'BUILD OK: test APK present: %s\n' "$test_apk"
printf 'Artifacts only checked on disk; nothing was installed or run on a device.\n'
