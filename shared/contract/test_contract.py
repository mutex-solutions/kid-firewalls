#!/usr/bin/env python3
"""Offline contract tests for the kidfw.lab/1 synthetic fixture.

These tests only read bundled synthetic files and the Python reference module.
They perform no monitoring, network access, device access, tracking or telemetry.
"""
import ast
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parent
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

import reference  # noqa: E402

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
DEFAULT_ACTIVE_HOURS = {21, 22, 23, 0, 1, 2, 3, 4, 5, 6}


def clone_policy():
    return json.loads(json.dumps(EXPECTED_POLICY))


def parse_obj(obj):
    return reference.parse_policy(json.dumps(obj))


class PolicyParsingTests(unittest.TestCase):
    def test_bundled_fixture_is_exact_and_parses(self):
        raw = (BASE / "family-policy.json").read_text(encoding="utf-8")
        self.assertEqual(json.loads(raw), EXPECTED_POLICY)
        self.assertEqual(reference.parse_policy(raw), EXPECTED_POLICY)
        self.assertEqual(reference.load_policy(BASE / "family-policy.json"), EXPECTED_POLICY)
        self.assertEqual(reference.parse_policy(raw.encode("utf-8")), EXPECTED_POLICY)

    def test_rejects_missing_extra_wrong_types_and_bad_values(self):
        mutations = [
            ("missing field", lambda p: p.pop("schema")),
            ("extra field", lambda p: p.__setitem__("extra", 1)),
            ("schema null", lambda p: p.__setitem__("schema", None)),
            ("schema number", lambda p: p.__setitem__("schema", 1)),
            ("schema wrong", lambda p: p.__setitem__("schema", "kidfw.lab/2")),
            ("revision zero", lambda p: p.__setitem__("revision", 0)),
            ("revision negative", lambda p: p.__setitem__("revision", -1)),
            ("revision bool", lambda p: p.__setitem__("revision", True)),
            ("revision string", lambda p: p.__setitem__("revision", "1")),
            ("revision float", lambda p: p.__setitem__("revision", 1.0)),
            ("revision above int32 max", lambda p: p.__setitem__("revision", 2147483648)),
            ("revision huge", lambda p: p.__setitem__("revision", 2**63)),
            ("startHour low", lambda p: p.__setitem__("startHour", -1)),
            ("startHour high", lambda p: p.__setitem__("startHour", 24)),
            ("startHour bool", lambda p: p.__setitem__("startHour", True)),
            ("startHour string", lambda p: p.__setitem__("startHour", "21")),
            ("endHour low", lambda p: p.__setitem__("endHour", -1)),
            ("endHour high", lambda p: p.__setitem__("endHour", 24)),
            ("endHour float", lambda p: p.__setitem__("endHour", 7.0)),
            ("equal hours", lambda p: p.__setitem__("endHour", 21)),
            ("downtime int", lambda p: p.__setitem__("downtimeEnabled", 1)),
            ("downtime string", lambda p: p.__setitem__("downtimeEnabled", "true")),
            ("services list", lambda p: p.__setitem__("services", [])),
            ("services missing", lambda p: p["services"].pop("tiktok")),
            ("services extra", lambda p: p["services"].__setitem__("x", "allow")),
            ("rule upper", lambda p: p["services"].__setitem__("facebook", "LIMIT")),
            ("rule unknown", lambda p: p["services"].__setitem__("facebook", "pause")),
            ("rule empty", lambda p: p["services"].__setitem__("facebook", "")),
            ("rule number", lambda p: p["services"].__setitem__("facebook", 1)),
            ("rule null", lambda p: p["services"].__setitem__("facebook", None)),
        ]
        for label, mutate in mutations:
            with self.subTest(label=label):
                policy = clone_policy()
                mutate(policy)
                with self.assertRaises(reference.ContractError):
                    parse_obj(policy)

    def test_revision_positive_int32_boundaries(self):
        for revision in (1, 2, 2147483647):
            with self.subTest(accepted=revision):
                policy = clone_policy()
                policy["revision"] = revision
                self.assertEqual(parse_obj(policy)["revision"], revision)
        for revision in (0, -1, 2147483648, 2147483649, 2**31, 2**63):
            with self.subTest(rejected=revision):
                policy = clone_policy()
                policy["revision"] = revision
                with self.assertRaises(reference.ContractError) as ctx:
                    parse_obj(policy)
                self.assertIn("1..2147483647", str(ctx.exception))

    def test_rejects_duplicate_json_keys(self):
        duplicate_cases = [
            '{"schema":"kidfw.lab/1","schema":"kidfw.lab/1"}',
            (
                '{"schema":"kidfw.lab/1","revision":1,"startHour":21,"endHour":7,'
                '"downtimeEnabled":true,"services":{"facebook":"limit","facebook":"block",'
                '"instagram":"allow","youtube":"limit","zalo":"allow","tiktok":"allow"}}'
            ),
            '{"a":1,"a":2}',
        ]
        for raw in duplicate_cases:
            with self.subTest(raw=raw[:48]):
                with self.assertRaises(reference.ContractError) as ctx:
                    reference.parse_policy(raw)
                self.assertIn("duplicate JSON key", str(ctx.exception))

    def test_malformed_json_and_input_types_fail_clearly(self):
        malformed = [
            "",
            "{",
            "[]",
            "null",
            "123",
            '"text"',
            '{"schema":"kidfw.lab/1",}',
            '{"schema": NaN}',
            b"\xff\xfe\x00",
        ]
        for raw in malformed:
            with self.subTest(raw=repr(raw)[:30]):
                with self.assertRaises(reference.ContractError):
                    reference.parse_policy(raw)
        for raw in (None, 1, 1.5, {}, []):
            with self.subTest(type=type(raw).__name__):
                with self.assertRaises(reference.ContractError):
                    reference.parse_policy(raw)

    def test_load_policy_missing_file_raises_contract_error(self):
        with self.assertRaises(reference.ContractError):
            reference.load_policy(BASE / "does-not-exist.json")

    def test_cli_generate_is_non_destructive_on_bad_policy(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmpdir = Path(tmp)
            bad_policy = tmpdir / "bad.json"
            bad_policy.write_text('{"schema":"kidfw.lab/1","schema":"kidfw.lab/1"}', encoding="utf-8")
            out = tmpdir / "cases.json"
            out.write_text("KEEP-EXISTING\n", encoding="utf-8")
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                code = reference.main(["generate", "--policy", str(bad_policy), "--out", str(out)])
            self.assertEqual(code, 2)
            self.assertIn("duplicate JSON key", stderr.getvalue())
            self.assertEqual(out.read_text(encoding="utf-8"), "KEEP-EXISTING\n")

    def test_parsed_policy_is_a_clean_copy(self):
        source = clone_policy()
        parsed = reference.parse_policy(json.dumps(source))
        parsed["services"]["facebook"] = "block"
        parsed["startHour"] = 0
        self.assertEqual(source["services"]["facebook"], "limit")
        self.assertEqual(source["startHour"], 21)


class EvaluatorSemanticsTests(unittest.TestCase):
    def custom(self, **changes):
        policy = clone_policy()
        for key, value in changes.items():
            if key == "services":
                policy["services"].update(value)
            else:
                policy[key] = value
        return parse_obj(policy)

    def test_default_midnight_downtime_boundaries(self):
        policy = reference.load_policy(BASE / "family-policy.json")
        active = {h for h in range(24) if reference.is_downtime_active(policy, h)}
        self.assertEqual(active, DEFAULT_ACTIVE_HOURS)
        # 20 is before start, 21 is inclusive start, 6 is inclusive active, 7 is exclusive end.
        self.assertFalse(reference.is_downtime_active(policy, 20))
        self.assertTrue(reference.is_downtime_active(policy, 21))
        self.assertTrue(reference.is_downtime_active(policy, 6))
        self.assertFalse(reference.is_downtime_active(policy, 7))
        for hour in range(24):
            with self.subTest(hour=hour):
                expected = (
                    "paused"
                    if hour in DEFAULT_ACTIVE_HOURS
                    else "unavailable"
                )
                self.assertEqual(
                    reference.evaluate(policy, "facebook", "short", False, hour), expected
                )
                if hour in DEFAULT_ACTIVE_HOURS:
                    for service in reference.SERVICE_IDS:
                        for kind in reference.KINDS:
                            for signal in (False, True):
                                self.assertEqual(
                                    reference.evaluate(policy, service, kind, signal, hour),
                                    "paused",
                                )

    def test_additional_custom_block_and_rules(self):
        policy = self.custom(
            downtimeEnabled=False,
            services={
                "facebook": "block",
                "instagram": "limit",
                "youtube": "allow",
                "zalo": "block",
                "tiktok": "limit",
            },
        )
        for hour in (0, 12, 23):
            with self.subTest(hour=hour):
                self.assertEqual(reference.evaluate(policy, "facebook", "short", True, hour), "blocked")
                self.assertEqual(reference.evaluate(policy, "facebook", "chat", False, hour), "blocked")
                self.assertEqual(reference.evaluate(policy, "zalo", "call", True, hour), "blocked")
                self.assertEqual(reference.evaluate(policy, "instagram", "short", True, hour), "limited")
                self.assertEqual(reference.evaluate(policy, "instagram", "short", False, hour), "unavailable")
                self.assertEqual(reference.evaluate(policy, "instagram", "ordinary", True, hour), "allowed")
                self.assertEqual(reference.evaluate(policy, "tiktok", "call", False, hour), "allowed")
                self.assertEqual(reference.evaluate(policy, "youtube", "short", False, hour), "allowed")
                self.assertEqual(reference.evaluate(policy, "youtube", "short", True, hour), "allowed")

    def test_paused_precedes_custom_block_and_limits(self):
        policy = self.custom(
            startHour=23,
            endHour=2,
            services={"facebook": "block", "zalo": "block", "instagram": "limit"},
        )
        active = {23, 0, 1}
        for hour in range(24):
            with self.subTest(hour=hour):
                if hour in active:
                    self.assertEqual(reference.evaluate(policy, "facebook", "short", True, hour), "paused")
                    self.assertEqual(reference.evaluate(policy, "instagram", "ordinary", False, hour), "paused")
                if hour == 2:
                    self.assertEqual(reference.evaluate(policy, "facebook", "short", True, hour), "blocked")
                    self.assertEqual(reference.evaluate(policy, "instagram", "short", True, hour), "limited")
                if hour == 12:
                    self.assertEqual(reference.evaluate(policy, "facebook", "chat", False, hour), "blocked")
                    self.assertEqual(reference.evaluate(policy, "instagram", "short", False, hour), "unavailable")
                    self.assertEqual(reference.evaluate(policy, "zalo", "call", False, hour), "blocked")

    def test_non_midnight_and_disabled_windows(self):
        policy = self.custom(startHour=9, endHour=12)
        active = {h for h in range(24) if reference.is_downtime_active(policy, h)}
        self.assertEqual(active, {9, 10, 11})
        self.assertEqual(reference.evaluate(policy, "instagram", "ordinary", False, 8), "allowed")
        self.assertEqual(reference.evaluate(policy, "instagram", "ordinary", False, 9), "paused")
        self.assertEqual(reference.evaluate(policy, "instagram", "ordinary", False, 12), "allowed")

        disabled = self.custom(downtimeEnabled=False)
        self.assertEqual(
            {h for h in range(24) if reference.is_downtime_active(disabled, h)},
            DEFAULT_ACTIVE_HOURS,
        )
        for hour in range(24):
            with self.subTest(disabled_hour=hour):
                self.assertNotEqual(
                    reference.evaluate(disabled, "facebook", "short", False, hour), "paused"
                )

        for start, end, expected_active in ((0, 1, {0}), (22, 23, {22}), (23, 0, {23}), (0, 23, set(range(23)))):
            with self.subTest(start=start, end=end):
                p = self.custom(startHour=start, endHour=end)
                self.assertEqual(
                    {h for h in range(24) if reference.is_downtime_active(p, h)},
                    expected_active,
                )

    def test_limit_rule_only_affects_short_with_explicit_signal(self):
        policy = reference.load_policy(BASE / "family-policy.json")
        self.assertEqual(reference.evaluate(policy, "facebook", "short", True, 12), "limited")
        self.assertEqual(reference.evaluate(policy, "facebook", "short", False, 12), "unavailable")
        self.assertEqual(reference.evaluate(policy, "youtube", "short", True, 12), "limited")
        self.assertEqual(reference.evaluate(policy, "youtube", "short", False, 12), "unavailable")
        for kind in ("ordinary", "chat", "call"):
            for signal in (False, True):
                with self.subTest(kind=kind, signal=signal):
                    self.assertEqual(reference.evaluate(policy, "facebook", kind, signal, 12), "allowed")
                    self.assertEqual(reference.evaluate(policy, "youtube", kind, signal, 12), "allowed")
        for service in ("instagram", "zalo", "tiktok"):
            for kind in reference.KINDS:
                for signal in (False, True):
                    with self.subTest(service=service, kind=kind, signal=signal):
                        self.assertEqual(reference.evaluate(policy, service, kind, signal, 12), "allowed")

    def test_evaluate_input_validation_is_strict(self):
        policy = reference.load_policy(BASE / "family-policy.json")
        bad_inputs = [
            ("unknown service", ("twitter", "short", True, 12)),
            ("service empty", ("", "short", True, 12)),
            ("service wrong type", (None, "short", True, 12)),
            ("unknown kind", ("facebook", "video", True, 12)),
            ("kind empty", ("facebook", "", True, 12)),
            ("kind wrong type", ("facebook", 1, True, 12)),
            ("signal int 0", ("facebook", "short", 0, 12)),
            ("signal int 1", ("facebook", "short", 1, 12)),
            ("signal string", ("facebook", "short", "true", 12)),
            ("signal none", ("facebook", "short", None, 12)),
            ("signal float", ("facebook", "short", 1.0, 12)),
            ("hour negative", ("facebook", "short", True, -1)),
            ("hour 24", ("facebook", "short", True, 24)),
            ("hour bool", ("facebook", "short", True, True)),
            ("hour string", ("facebook", "short", True, "7")),
            ("hour float", ("facebook", "short", True, 7.0)),
        ]
        for label, args in bad_inputs:
            with self.subTest(label=label):
                with self.assertRaises(reference.ContractError):
                    reference.evaluate(policy, *args)
        before = json.dumps(policy, sort_keys=True)
        reference.evaluate(policy, "facebook", "short", True, 12)
        self.assertEqual(json.dumps(policy, sort_keys=True), before)

    def test_cli_evaluate_returns_exact_string_and_errors(self):
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = reference.main(
                ["evaluate", "--service", "facebook", "--kind", "short",
                 "--signal", "true", "--hour", "12"]
            )
        self.assertEqual(code, 0)
        self.assertEqual(stdout.getvalue().strip(), "limited")

        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = reference.main(
                ["evaluate", "--service", "zalo", "--kind", "call",
                 "--signal", "false", "--hour", "0"]
            )
        self.assertEqual(code, 0)
        self.assertEqual(stdout.getvalue().strip(), "paused")

        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            code = reference.main(
                ["evaluate", "--service", "facebook", "--kind", "short",
                 "--signal", "false", "--hour", "24"]
            )
        self.assertEqual(code, 2)
        self.assertIn("contract error", stderr.getvalue())


class CasesContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.policy = reference.load_policy(BASE / "family-policy.json")
        cls.raw_cases = (BASE / "cases.json").read_text(encoding="utf-8")
        cls.cases = json.loads(cls.raw_cases)

    def test_cases_plain_array_960_unique_strict_schema(self):
        self.assertIs(type(self.cases), list)
        self.assertEqual(len(self.cases), 960)
        seen = set()
        for index, case in enumerate(self.cases):
            with self.subTest(index=index):
                self.assertIs(type(case), dict)
                self.assertEqual(set(case.keys()), {"service", "kind", "signal", "hour", "expected"})
                self.assertIs(type(case["service"]), str)
                self.assertIs(type(case["kind"]), str)
                self.assertIs(type(case["signal"]), bool)
                self.assertIs(type(case["hour"]), int)
                self.assertIs(type(case["expected"]), str)
                self.assertIn(case["service"], reference.SERVICE_IDS)
                self.assertIn(case["kind"], reference.KINDS)
                self.assertTrue(0 <= case["hour"] <= 23)
                self.assertIn(case["expected"], reference.OUTCOMES)
                tuple_key = (case["service"], case["kind"], case["signal"], case["hour"])
                self.assertNotIn(tuple_key, seen)
                seen.add(tuple_key)
        self.assertEqual(len(seen), 960)

    def test_cases_cover_full_cartesian_product(self):
        tuples = {(c["service"], c["kind"], c["signal"], c["hour"]) for c in self.cases}
        expected = {
            (service, kind, signal, hour)
            for service in reference.SERVICE_IDS
            for kind in reference.KINDS
            for signal in (False, True)
            for hour in range(24)
        }
        self.assertEqual(tuples, expected)

    def test_cases_expected_matches_reference_evaluator(self):
        for index, case in enumerate(self.cases):
            with self.subTest(index=index):
                checked = reference.validate_case(case)
                self.assertEqual(
                    checked["expected"],
                    reference.evaluate(
                        self.policy,
                        checked["service"],
                        checked["kind"],
                        checked["signal"],
                        checked["hour"],
                    ),
                )

    def test_cases_json_has_no_duplicate_keys(self):
        parsed = reference._loads(self.raw_cases)
        self.assertEqual(parsed, self.cases)

    def test_cases_file_reproducible_from_generator_and_cli(self):
        regenerated = reference.serialize_cases(reference.generate_cases(self.policy))
        self.assertEqual(regenerated, self.raw_cases)
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "cases.json"
            code = reference.main(
                ["generate", "--policy", str(BASE / "family-policy.json"), "--out", str(out)]
            )
            self.assertEqual(code, 0)
            self.assertEqual(out.read_text(encoding="utf-8"), self.raw_cases)


class NoMonitoringTests(unittest.TestCase):
    def test_reference_uses_only_allowed_stdlib_and_no_device_or_network_calls(self):
        tree = ast.parse((BASE / "reference.py").read_text(encoding="utf-8"))
        allowed_imports = {"__future__", "argparse", "json", "sys", "pathlib"}
        imported = set()
        attributes = set()
        names = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imported.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    imported.add(node.module.split(".")[0])
            elif isinstance(node, ast.Attribute):
                attributes.add(node.attr)
            elif isinstance(node, ast.Name):
                names.add(node.id)
        self.assertEqual(imported, allowed_imports)
        forbidden_tokens = {
            "socket", "urllib", "http", "requests", "subprocess", "ctypes",
            "connect", "urlopen", "system", "popen", "exec", "eval",
            "DevicePolicyManager", "AccessibilityService", "UsageStatsManager",
            "NetworkStatsManager", "VPNService", "telemetry", "track",
        }
        self.assertEqual((imported | attributes | names) & forbidden_tokens, set())

    def test_cases_and_policy_contain_only_synthetic_contract_fields(self):
        policy = json.loads((BASE / "family-policy.json").read_text(encoding="utf-8"))
        self.assertEqual(set(policy.keys()), reference.POLICY_KEYS)
        self.assertEqual(set(policy["services"].keys()), set(reference.SERVICE_IDS))
        cases = json.loads((BASE / "cases.json").read_text(encoding="utf-8"))
        for case in cases:
            self.assertEqual(set(case.keys()), reference.CASE_KEYS)

    def test_no_monitoring_notice_is_present(self):
        source = (BASE / "reference.py").read_text(encoding="utf-8")
        self.assertIn("no monitoring", source.lower())
        self.assertIn("synthetic fixture", source.lower())


if __name__ == "__main__":
    unittest.main()
