#!/usr/bin/env python3
"""Offline contract reference for the kidfw.lab/1 synthetic fixture.

Parser, evaluator and case generator for family-policy.json. Uses only the
Python 3 standard library. This is a pure local data check: it performs no
monitoring, network access, device access, tracking or telemetry.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent

SCHEMA = "kidfw.lab/1"
MAX_REVISION = 2147483647
POLICY_KEYS = {"schema", "revision", "startHour", "endHour", "downtimeEnabled", "services"}
SERVICE_IDS = ("facebook", "instagram", "youtube", "zalo", "tiktok")
RULES = ("allow", "limit", "block")
KINDS = ("short", "ordinary", "chat", "call")
OUTCOMES = ("allowed", "limited", "unavailable", "blocked", "paused")
CASE_KEYS = {"service", "kind", "signal", "hour", "expected"}


class ContractError(ValueError):
    """Raised when policy, input or case data violates the offline contract."""


def _no_duplicates(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ContractError(f"duplicate JSON key: {key!r}")
        obj[key] = value
    return obj


def _reject_constant(value):
    raise ContractError(f"invalid JSON constant: {value!r}")


def _loads(text):
    try:
        return json.loads(
            text,
            object_pairs_hook=_no_duplicates,
            parse_constant=_reject_constant,
        )
    except ContractError:
        raise
    except (json.JSONDecodeError, RecursionError) as exc:
        raise ContractError(f"invalid JSON: {exc}") from exc


def validate_policy(data):
    """Validate a parsed policy object strictly and return a clean copy."""
    if type(data) is not dict:
        raise ContractError("policy must be a JSON object")
    keys = set(data.keys())
    if keys != POLICY_KEYS:
        missing = sorted(POLICY_KEYS - keys)
        extra = sorted(keys - POLICY_KEYS)
        raise ContractError(f"policy keys mismatch: missing={missing}, extra={extra}")
    if type(data["schema"]) is not str or data["schema"] != SCHEMA:
        raise ContractError(f"schema must be exactly {SCHEMA!r}")
    revision = data["revision"]
    if type(revision) is not int or not 1 <= revision <= MAX_REVISION:
        raise ContractError("revision must be an integer in 1..2147483647")
    for name in ("startHour", "endHour"):
        value = data[name]
        if type(value) is not int or not 0 <= value <= 23:
            raise ContractError(f"{name} must be an integer in 0..23")
    if data["startHour"] == data["endHour"]:
        raise ContractError("startHour and endHour must be distinct")
    if type(data["downtimeEnabled"]) is not bool:
        raise ContractError("downtimeEnabled must be a boolean")
    services = data["services"]
    if type(services) is not dict:
        raise ContractError("services must be an object")
    service_keys = set(services.keys())
    if service_keys != set(SERVICE_IDS):
        missing = sorted(set(SERVICE_IDS) - service_keys)
        extra = sorted(service_keys - set(SERVICE_IDS))
        raise ContractError(f"services keys mismatch: missing={missing}, extra={extra}")
    for service_id in SERVICE_IDS:
        rule = services[service_id]
        if type(rule) is not str or rule not in RULES:
            raise ContractError(
                f"service {service_id!r} rule must be one of allow|limit|block"
            )
    return {
        "schema": data["schema"],
        "revision": data["revision"],
        "startHour": data["startHour"],
        "endHour": data["endHour"],
        "downtimeEnabled": data["downtimeEnabled"],
        "services": {service_id: services[service_id] for service_id in SERVICE_IDS},
    }


def parse_policy(raw):
    """Parse UTF-8 JSON text/bytes and validate the policy strictly."""
    if isinstance(raw, bytes):
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ContractError("policy is not valid UTF-8") from exc
    elif isinstance(raw, str):
        text = raw
    else:
        raise ContractError("policy input must be UTF-8 text or bytes")
    return validate_policy(_loads(text))


def load_policy(path):
    try:
        raw = Path(path).read_bytes()
    except OSError as exc:
        raise ContractError(f"cannot read policy {path}: {exc}") from exc
    return parse_policy(raw)


def _check_inputs(service, kind, signal, hour):
    if type(service) is not str or service not in SERVICE_IDS:
        raise ContractError(f"service must be one of {list(SERVICE_IDS)}")
    if type(kind) is not str or kind not in KINDS:
        raise ContractError(f"kind must be one of {list(KINDS)}")
    if type(signal) is not bool:
        raise ContractError("signal must be an explicit boolean")
    if type(hour) is not int or not 0 <= hour <= 23:
        raise ContractError("hour must be an integer in 0..23")


def _downtime_active(policy, hour):
    start, end = policy["startHour"], policy["endHour"]
    if start < end:
        return start <= hour < end
    return hour >= start or hour < end


def is_downtime_active(policy, hour):
    clean = validate_policy(policy)
    _check_inputs("facebook", "ordinary", False, hour)
    return _downtime_active(clean, hour)


def _evaluate(policy, service, kind, signal, hour):
    if policy["downtimeEnabled"] and _downtime_active(policy, hour):
        return "paused"
    rule = policy["services"][service]
    if rule == "block":
        return "blocked"
    if rule == "limit" and kind == "short":
        return "limited" if signal else "unavailable"
    return "allowed"


def evaluate(policy, service, kind, signal, hour):
    """Return the single exact outcome string for one explicit synthetic sample."""
    clean = validate_policy(policy)
    _check_inputs(service, kind, signal, hour)
    return _evaluate(clean, service, kind, signal, hour)


def validate_case(case):
    if type(case) is not dict or set(case.keys()) != CASE_KEYS:
        raise ContractError("case must be an object with exactly service, kind, signal, hour, expected")
    _check_inputs(case["service"], case["kind"], case["signal"], case["hour"])
    if type(case["expected"]) is not str or case["expected"] not in OUTCOMES:
        raise ContractError(f"expected must be one of {list(OUTCOMES)}")
    return {
        "service": case["service"],
        "kind": case["kind"],
        "signal": case["signal"],
        "hour": case["hour"],
        "expected": case["expected"],
    }


def generate_cases(policy):
    """Generate the full 5 x 4 x 2 x 24 Cartesian product from one policy."""
    clean = validate_policy(policy)
    cases = []
    for service in SERVICE_IDS:
        for kind in KINDS:
            for signal in (False, True):
                for hour in range(24):
                    cases.append(
                        {
                            "service": service,
                            "kind": kind,
                            "signal": signal,
                            "hour": hour,
                            "expected": _evaluate(clean, service, kind, signal, hour),
                        }
                    )
    return cases


def serialize_cases(cases):
    lines = []
    for case in cases:
        clean = validate_case(case)
        lines.append("  " + json.dumps(clean, ensure_ascii=False, separators=(",", ":")))
    return "[\n" + ",\n".join(lines) + "\n]\n"


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Offline kidfw.lab/1 contract reference (synthetic fixture; no monitoring)."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    gen = sub.add_parser("generate", help="generate cases.json from family-policy.json")
    gen.add_argument("--policy", default=str(BASE / "family-policy.json"))
    gen.add_argument("--out", default=str(BASE / "cases.json"))

    ev = sub.add_parser("evaluate", help="evaluate one explicit synthetic sample")
    ev.add_argument("--policy", default=str(BASE / "family-policy.json"))
    ev.add_argument("--service", required=True)
    ev.add_argument("--kind", required=True)
    ev.add_argument("--signal", required=True, choices=("true", "false"))
    ev.add_argument("--hour", required=True, type=int)

    args = parser.parse_args(argv)
    try:
        if args.command == "generate":
            policy = load_policy(args.policy)
            cases = generate_cases(policy)
            text = serialize_cases(cases)
            Path(args.out).write_bytes(text.encode("utf-8"))
            return 0
        policy = load_policy(args.policy)
        outcome = evaluate(policy, args.service, args.kind, args.signal == "true", args.hour)
        print(outcome)
        return 0
    except ContractError as exc:
        print(f"contract error: {exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"io error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
