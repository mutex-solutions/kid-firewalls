#!/usr/bin/env python3
"""Offline source preflight for the kidfw.lab native lab repository.

Run from the repository root (or pass --root). Python 3.10+ stdlib only.
The repository root holds apps/android, apps/ios, shared/contract and the
shared/{android,ios,contract}.sha256 manifests; each manifest lists paths
relative to its tree (apps/android, apps/ios, shared/contract).
It verifies the relative .sha256 manifests safely, cross-tree byte identity,
the 960-case Cartesian oracle, and strict pre-bundle policy/cases JSON;
then runs the two structural checkers and the contract unit suite with -B.
It writes nothing, uses no network/device/toolchain, and is not a build or
native proof. Returns nonzero on any error.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
from pathlib import Path

BUNDLES = (
    # (name, manifest path relative to the repository root, tree that the
    #  manifest's relative paths resolve against).
    ("android", "shared/android.sha256", "apps/android"),
    ("ios", "shared/ios.sha256", "apps/ios"),
    ("contract", "shared/contract.sha256", "shared/contract"),
)
TREE_OF = {name: tree for name, _manifest, tree in BUNDLES}
IDENTICAL = (
    ("family-policy.json", (
        ("contract", "family-policy.json"),
        ("android", "app/src/main/assets/family-policy.json"),
        ("ios", "family-policy.json"),
    )),
    ("cases.json", (
        ("contract", "cases.json"),
        ("android", "app/src/androidTest/assets/cases.json"),
        ("ios", "Tests/cases.json"),
    )),
)
SERVICE_IDS = ("facebook", "instagram", "youtube", "zalo", "tiktok")
KINDS = ("short", "ordinary", "chat", "call")
RULES = ("allow", "limit", "block")
OUTCOMES = ("allowed", "limited", "unavailable", "blocked", "paused")
POLICY_KEYS = {"schema", "revision", "startHour", "endHour", "downtimeEnabled", "services"}
CASE_KEYS = {"service", "kind", "signal", "hour", "expected"}
EXPECTED_POLICY = {
    "schema": "kidfw.lab/1",
    "revision": 1,
    "startHour": 21,
    "endHour": 7,
    "downtimeEnabled": True,
    "services": {
        "facebook": "limit",
        "instagram": "allow",
        "youtube": "limit",
        "zalo": "allow",
        "tiktok": "allow",
    },
}
MAX_REVISION = 2147483647
MANIFEST_LINE = re.compile(r"^([0-9a-f]{64})  (.+)$")


class PreflightError(Exception):
    pass


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def checked_regular_file(root: Path, rel: str) -> Path:
    """Resolve a manifest-relative POSIX path without escapes or symlinks."""
    if not isinstance(rel, str) or not rel:
        raise PreflightError("empty relative path")
    if rel.startswith("/") or "\\" in rel or "\x00" in rel or rel.endswith("/"):
        raise PreflightError(f"unsafe relative path: {rel!r}")
    parts = rel.split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise PreflightError(f"unsafe relative path: {rel!r}")
    current = root
    last_st = None
    for part in parts:
        current = current / part
        try:
            last_st = os.lstat(current)
        except OSError as exc:
            raise PreflightError(f"missing path {rel!r}: {exc.strerror or exc}")
        if stat.S_ISLNK(last_st.st_mode):
            raise PreflightError(f"symlink not allowed in source path: {rel!r}")
    if not stat.S_ISREG(last_st.st_mode):
        raise PreflightError(f"not a regular file: {rel!r}")
    return current


def checked_dir(root: Path, rel: str) -> Path:
    if not rel or rel.startswith("/") or "\\" in rel or "\x00" in rel:
        raise PreflightError(f"unsafe directory path: {rel!r}")
    parts = rel.split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise PreflightError(f"unsafe directory path: {rel!r}")
    current = root
    st = None
    for part in parts:
        current = current / part
        try:
            st = os.lstat(current)
        except OSError as exc:
            raise PreflightError(f"missing directory {rel!r}: {exc.strerror or exc}")
        if stat.S_ISLNK(st.st_mode):
            raise PreflightError(f"symlink not allowed in source directory: {rel!r}")
    if not stat.S_ISDIR(st.st_mode):
        raise PreflightError(f"not a directory: {rel!r}")
    return current


def verify_manifest(root: Path, bundle: str, manifest_name: str):
    """Return (entry_hashes, manifest_sha256, errors). bundle = tree dir; manifest_name = manifest path under root."""
    errors = []
    entries = {}
    manifest_path = root / manifest_name
    try:
        bdir = checked_dir(root, bundle)
        if not manifest_path.exists():
            raise PreflightError(f"missing manifest: {manifest_name}")
        mst = os.lstat(manifest_path)
        if stat.S_ISLNK(mst.st_mode) or not stat.S_ISREG(mst.st_mode):
            raise PreflightError(f"manifest is not a regular file: {manifest_name}")
        raw = manifest_path.read_bytes()
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise PreflightError(f"{manifest_name} is not valid UTF-8: {exc}")
        lines = text.splitlines()
        if not lines:
            raise PreflightError(f"{manifest_name} is empty")
        for lineno, line in enumerate(lines, 1):
            match = MANIFEST_LINE.fullmatch(line)
            if not match:
                raise PreflightError(f"{manifest_name}:{lineno}: malformed manifest line")
            expected_hash, rel = match.groups()
            if rel in entries:
                raise PreflightError(f"{manifest_name}:{lineno}: duplicate entry {rel!r}")
            try:
                target = checked_regular_file(bdir, rel)
                actual_hash = sha256_file(target)
            except PreflightError as exc:
                raise PreflightError(f"{manifest_name}:{lineno}: {exc}")
            if actual_hash != expected_hash:
                raise PreflightError(
                    f"{manifest_name}:{lineno}: hash mismatch for {rel!r} "
                    f"(expected {expected_hash}, got {actual_hash})"
                )
            entries[rel] = actual_hash
    except PreflightError as exc:
        errors.append(str(exc))
    manifest_hash = None
    if manifest_path.is_file() and not manifest_path.is_symlink():
        manifest_hash = sha256_file(manifest_path)
    return entries, manifest_hash, errors


def no_duplicates(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise PreflightError(f"duplicate JSON key: {key!r}")
        obj[key] = value
    return obj


def reject_constant(value):
    raise PreflightError(f"non-standard JSON constant: {value!r}")


def strict_json(raw: bytes, label: str):
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise PreflightError(f"{label}: invalid UTF-8: {exc}")
    try:
        return json.loads(
            text,
            object_pairs_hook=no_duplicates,
            parse_constant=reject_constant,
        )
    except PreflightError:
        raise
    except (json.JSONDecodeError, RecursionError) as exc:
        raise PreflightError(f"{label}: invalid JSON: {exc}")


def validate_policy_shape(policy, label: str):
    if type(policy) is not dict:
        raise PreflightError(f"{label}: policy must be a JSON object")
    if set(policy.keys()) != POLICY_KEYS:
        raise PreflightError(f"{label}: policy keys differ from contract")
    if type(policy["schema"]) is not str or policy["schema"] != "kidfw.lab/1":
        raise PreflightError(f"{label}: schema must be exactly kidfw.lab/1")
    revision = policy["revision"]
    if type(revision) is not int or not 1 <= revision <= MAX_REVISION:
        raise PreflightError(f"{label}: revision must be an integer in 1..2147483647")
    for name in ("startHour", "endHour"):
        value = policy[name]
        if type(value) is not int or not 0 <= value <= 23:
            raise PreflightError(f"{label}: {name} must be an integer in 0..23")
    if policy["startHour"] == policy["endHour"]:
        raise PreflightError(f"{label}: startHour and endHour must differ")
    if type(policy["downtimeEnabled"]) is not bool:
        raise PreflightError(f"{label}: downtimeEnabled must be a boolean")
    services = policy["services"]
    if type(services) is not dict or set(services.keys()) != set(SERVICE_IDS):
        raise PreflightError(f"{label}: services keys differ from contract")
    for service in SERVICE_IDS:
        rule = services[service]
        if type(rule) is not str or rule not in RULES:
            raise PreflightError(f"{label}: invalid rule for {service}")


def validate_cases_shape(cases, label: str):
    if type(cases) is not list:
        raise PreflightError(f"{label}: cases must be a JSON array")
    if len(cases) != 960:
        raise PreflightError(f"{label}: expected exactly 960 cases, got {len(cases)}")
    seen = set()
    clean_cases = []
    for index, case in enumerate(cases):
        if type(case) is not dict or set(case.keys()) != CASE_KEYS:
            raise PreflightError(f"{label}: case {index} has wrong keys/type")
        service = case["service"]
        kind = case["kind"]
        signal = case["signal"]
        hour = case["hour"]
        expected = case["expected"]
        if type(service) is not str or service not in SERVICE_IDS:
            raise PreflightError(f"{label}: case {index} has invalid service")
        if type(kind) is not str or kind not in KINDS:
            raise PreflightError(f"{label}: case {index} has invalid kind")
        if type(signal) is not bool:
            raise PreflightError(f"{label}: case {index} signal must be boolean")
        if type(hour) is not int or not 0 <= hour <= 23:
            raise PreflightError(f"{label}: case {index} hour must be int 0..23")
        if type(expected) is not str or expected not in OUTCOMES:
            raise PreflightError(f"{label}: case {index} has invalid expected outcome")
        key = (service, kind, signal, hour)
        if key in seen:
            raise PreflightError(f"{label}: duplicate case tuple at index {index}: {key}")
        seen.add(key)
        clean_cases.append(key)
    cartesian = {
        (service, kind, signal, hour)
        for service in SERVICE_IDS
        for kind in KINDS
        for signal in (False, True)
        for hour in range(24)
    }
    if seen != cartesian:
        raise PreflightError(
            f"{label}: cases are not the full Cartesian product "
            f"(missing={len(cartesian - seen)}, extra={len(seen - cartesian)})"
        )
    return clean_cases


def downtime_active(policy, hour: int) -> bool:
    start, end = policy["startHour"], policy["endHour"]
    if start < end:
        return start <= hour < end
    return hour >= start or hour < end


def oracle(policy, service: str, kind: str, signal: bool, hour: int) -> str:
    if policy["downtimeEnabled"] and downtime_active(policy, hour):
        return "paused"
    rule = policy["services"][service]
    if rule == "block":
        return "blocked"
    if rule == "limit" and kind == "short":
        return "limited" if signal else "unavailable"
    return "allowed"


def run_check(label: str, args, cwd: Path):
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    try:
        proc = subprocess.run(
            args,
            cwd=str(cwd),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            timeout=180,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, f"{label} could not complete: {exc}", ""
    output = proc.stdout or ""
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    if proc.returncode != 0:
        tail = lines[-12:]
        detail = " | ".join(tail) if tail else "no output"
        return False, f"{label} exited {proc.returncode}: {detail}", output
    summary = ""
    if label == "android static check":
        for line in reversed(lines):
            if line.startswith("summary:"):
                summary = line
                break
    elif label == "ios static check":
        for line in reversed(lines):
            if line.startswith("STATIC_CHECK:"):
                summary = line
                break
    else:
        ran = next((line for line in lines if line.startswith("Ran ")), "")
        ok = next((line for line in reversed(lines) if line == "OK" or line.startswith("OK (")), "")
        summary = (ran + " " + ok).strip()
    if not summary:
        summary = "exit 0"
    elif len(summary) > 180:
        summary = summary[:177] + "..."
    return True, summary, output


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Offline source preflight; no build or native proof.")
    parser.add_argument("--root", default=None, help="repository root (default: parent of the script directory)")
    args = parser.parse_args(argv)
    root = Path(args.root).resolve() if args.root else Path(__file__).resolve().parent.parent
    errors = []
    checks = 0

    def fail(message: str):
        errors.append(message)

    print(f"PREFLIGHT root={root} python={sys.version.split()[0]}")
    if not root.is_dir():
        fail(f"repository root is not a directory: {root}")
        print(f"FAIL {errors[0]}")
        print("PREFLIGHT: FAIL (1 error)")
        return 1

    # Phase 1: manifests, identity, strict pre-bundle JSON/cases/oracle.
    manifest_entries = {}
    for name, manifest_name, tree_rel in BUNDLES:
        entries, mhash, merrors = verify_manifest(root, tree_rel, manifest_name)
        manifest_entries[name] = entries
        if merrors:
            for message in merrors:
                fail(message)
            print(f"FAIL manifest {manifest_name}")
        else:
            checks += 1
            print(f"PASS manifest {manifest_name} ({len(entries)} files) sha256={mhash}")

    for label, refs in IDENTICAL:
        try:
            blobs = []
            for name, rel in refs:
                if rel not in manifest_entries.get(name, {}):
                    raise PreflightError(f"{name}:{rel} is not covered by its manifest")
                target = checked_regular_file(root / TREE_OF[name], rel)
                blobs.append((f"{name}:{rel}", target.read_bytes()))
            base_rel, base_bytes = blobs[0]
            for rel, data in blobs[1:]:
                if data != base_bytes:
                    raise PreflightError(
                        f"byte mismatch between {base_rel} and {rel} "
                        f"({len(base_bytes)} vs {len(data)} bytes)"
                    )
            checks += 1
            print(f"PASS byte identity {label} sha256={sha256_bytes(base_bytes)} paths={len(blobs)}")
        except (PreflightError, OSError) as exc:
            fail(f"byte identity {label}: {exc}")
            print(f"FAIL byte identity {label}")

    policy = None
    cases_keys = None
    try:
        policy_target = checked_regular_file(root, "shared/contract/family-policy.json")
        policy = strict_json(policy_target.read_bytes(), "shared/contract/family-policy.json")
        validate_policy_shape(policy, "shared/contract/family-policy.json")
        if policy != EXPECTED_POLICY:
            raise PreflightError("bundled policy differs from the exact scope fixture")
        checks += 1
        print(
            "PASS strict policy pre-bundle duplicate_keys=rejected "
            f"revision={policy['revision']} portable_range=1..{MAX_REVISION} fixture=exact"
        )
    except (PreflightError, OSError) as exc:
        fail(f"strict policy pre-bundle: {exc}")
        print("FAIL strict policy pre-bundle")

    try:
        cases_target = checked_regular_file(root, "shared/contract/cases.json")
        cases_doc = strict_json(cases_target.read_bytes(), "shared/contract/cases.json")
        cases_keys = validate_cases_shape(cases_doc, "shared/contract/cases.json")
        if policy is not None:
            mismatches = []
            for index, (case, key) in enumerate(zip(cases_doc, cases_keys)):
                service, kind, signal, hour = key
                computed = oracle(policy, service, kind, signal, hour)
                if case["expected"] != computed:
                    mismatches.append(f"index {index}: expected {case['expected']!r}, oracle {computed!r}")
            if mismatches:
                raise PreflightError(
                    "oracle mismatch: " + "; ".join(mismatches[:3])
                    + (f"; +{len(mismatches) - 3} more" if len(mismatches) > 3 else "")
                )
        checks += 1
        print("PASS cases pre-bundle count=960 unique=960 cartesian=full oracle=match duplicate_keys=rejected")
    except (PreflightError, OSError) as exc:
        fail(f"cases pre-bundle: {exc}")
        print("FAIL cases pre-bundle")

    # Stop before executing any bundle code if pre-bundle source checks failed.
    if errors:
        for message in errors[:10]:
            print(f"ERROR {message}")
        if len(errors) > 10:
            print(f"ERROR ... {len(errors) - 10} more")
        print(f"PREFLIGHT: FAIL ({len(errors)} error(s))")
        return 1

    # Phase 2: provided structural checks and contract unit suite, with -B.
    commands = (
        ("android static check", [sys.executable, "-B", "check_project.py"], root / "apps" / "android"),
        ("ios static check", [sys.executable, "-B", "check_project.py"], root / "apps" / "ios"),
        ("contract unit suite", [sys.executable, "-B", "-m", "unittest", "-v", "test_contract"], root / "shared" / "contract"),
    )
    for label, cmd, cwd in commands:
        ok, detail, _out = run_check(label, cmd, cwd)
        if ok:
            checks += 1
            print(f"PASS {label}: {detail}")
        else:
            fail(f"{label}: {detail}")
            print(f"FAIL {label}: {detail}")

    # Phase 3: re-hash every manifested file to confirm the checks mutated nothing.
    try:
        total_files = 0
        changed = []
        for name, manifest_name, tree_rel in BUNDLES:
            entries, _mhash, merrors = verify_manifest(root, tree_rel, manifest_name)
            if merrors or entries != manifest_entries.get(name):
                changed.append(manifest_name)
            total_files += len(entries)
        if changed:
            raise PreflightError("source files changed during checks: " + ", ".join(changed))
        checks += 1
        print(f"PASS source immutability after checks ({total_files} files re-hashed)")
    except (PreflightError, OSError) as exc:
        fail(f"source immutability: {exc}")
        print("FAIL source immutability after checks")

    if errors:
        for message in errors[:10]:
            print(f"ERROR {message}")
        if len(errors) > 10:
            print(f"ERROR ... {len(errors) - 10} more")
        print(f"PREFLIGHT: FAIL ({len(errors)} error(s))")
        return 1
    print(f"PREFLIGHT: PASS ({checks} checks) [source/static check only; not a build, native, device or gate proof]")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
