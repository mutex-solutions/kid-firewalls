#!/usr/bin/env python3
"""Black-box integration tests: each test boots a fresh backend/console.py
subprocess on dynamic loopback ports with a fresh temporary SQLite DB, always
stopped in cleanup. Reuses the setup helpers (LabServer and the request
helpers) as plain methods WITHOUT inheriting any test case; the helper module
is imported under a private alias so unittest only collects the cases in this
module. Stdlib only, loopback only, bounded timeouts, no retries. Invite codes
and device tokens are secrets: never printed, never echoed in failure
messages, only shape checked.

Coverage: bulk assign atomicity/staleness, config export exact shape and
privacy, config restore merge rules/roundtrip/no-op/stale, corrupted config
rejection without mutation, /v1/status scope and re-pair isolation, simulator
outcomes/sources/precedence/grants, schedule conflict analysis.

Run from the repository root: python3 -B -m unittest qa/test_planning.py"""
import copy
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

_HERE = Path(__file__).resolve().parent
_ROOT = _HERE.parent
for _p in (str(_ROOT), str(_HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)
try:
    import test_management as _r8
except ImportError:
    import qa.test_management as _r8

# Bind only non-TestCase helpers here: unittest collects every TestCase
# subclass in this module namespace, so the helper test class stays behind
# the private module alias and its test cases are never inherited or re-run.
CODE_RE = _r8.CODE_RE
LAB_HEADER = _r8.LAB_HEADER
LabServer = _r8.LabServer
_json = _r8._json

TZ = ZoneInfo("Asia/Ho_Chi_Minh")
SERVICES = ("facebook", "youtube", "instagram", "zalo", "tiktok")
CONFIG_SCHEMA = "kidfw.config/1"
POLICY_SCHEMA = "kidfw.lab/1"
MANAGE_KEYS = {"version", "profiles", "devices", "timezone", "now", "schedules",
               "effective", "exceptions", "requests", "audit"}
CONFIG_ALLOWED_KEYS = {
    "schema", "profiles", "id", "name", "policy", "schedule", "revision",
    "startHour", "endHour", "downtimeEnabled", "services", "windows",
    "holidays", "kind", "days", "start", "end", "service", "rule",
} | set(SERVICES)
MAX_CONFIG_BYTES = 262144
_DROP = object()


def _parse_z(value):
    """Parse an ISO-8601 UTC '...Z' timestamp, tolerating any fraction length."""
    text = value[:-1] if isinstance(value, str) and value.endswith("Z") else str(value)
    if "." in text:
        whole, frac = text.split(".", 1)
        frac = (frac + "000000")[:6]
        text = whole + "." + frac
    return datetime.fromisoformat(text + "+00:00")


def _keys_in(tree):
    """Collect every JSON key used anywhere in a decoded payload."""
    keys = set()
    stack = [tree]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            keys.update(node.keys())
            stack.extend(node.values())
        elif isinstance(node, list):
            stack.extend(node)
    return keys


def _window(kind, days, start, end, service, rule):
    return {"kind": kind, "days": list(days), "start": start, "end": end,
            "service": service, "rule": rule}


def _initial_policy():
    return {"schema": POLICY_SCHEMA, "revision": 1, "startHour": 21, "endHour": 7,
            "downtimeEnabled": True,
            "services": {"facebook": "limit", "youtube": "limit", "instagram": "allow",
                         "zalo": "allow", "tiktok": "allow"}}


class R9LabCase(unittest.TestCase):
    """Fresh lab server per test; setup helpers reused without extra tests."""

    # Reused setup helpers (plain methods, NOT inherited test cases).
    get = _r8.R8FlowTests.get
    manage = _r8.R8FlowTests.manage
    family = _r8.R8FlowTests.family
    version = _r8.R8FlowTests.version
    admin = _r8.R8FlowTests.admin
    device = _r8.R8FlowTests.device
    pair_label = _r8.R8FlowTests.pair_label
    prof = staticmethod(_r8.R8FlowTests.prof)
    dev = staticmethod(_r8.R8FlowTests.dev)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.server = LabServer(Path(self.tmp.name) / "family.db")
        self.server.start()
        self.addCleanup(lambda: self.server.stop())
        self.secrets = []

    # -- request helpers ---------------------------------------------------
    @staticmethod
    def _json_on(server, method, path, body=None, headers=None):
        base = server.admin if path.startswith("/api/") else server.device
        st, raw = server.request(method, base + path, body=body, headers=headers)
        return st, _json(raw), raw

    def second_server(self):
        srv = LabServer(Path(self.tmp.name) / "family-second.db")
        srv.start()
        self.addCleanup(srv.stop)
        return srv

    def manage_stable(self):
        """manage payload minus volatile clock field, for no-mutation checks."""
        st, body, _ = self.manage()
        self.assertEqual(st, 200)
        return {k: v for k, v in body.items() if k != "now"}

    def policy_from(self, profile_id, revision, **services):
        out = json.loads(json.dumps(self.prof(self.family()[1], profile_id)["policy"]))
        out["services"].update(services)
        out["revision"] = revision
        return out

    def pair_on(self, server, label, platform):
        st, body, _ = self._json_on(server, "POST", "/api/invite",
                                    {"label": label, "platform": platform},
                                    headers=dict(LAB_HEADER))
        self.assertEqual(st, 200, "invite must succeed")
        code = (body or {}).get("code")
        self.assertTrue(isinstance(code, str) and CODE_RE.fullmatch(code) is not None,
                        "invite must return a six-digit code")
        self.secrets.append(code)
        st, body, _ = self._json_on(server, "POST", "/v1/pair",
                                    {"code": code, "platform": platform})
        self.assertEqual(st, 200, "pair must succeed")
        token = (body or {}).get("token")
        self.assertTrue(isinstance(token, str) and bool(token), "pair must return a token")
        self.secrets.append(token)
        return token

    def no_secret_leak(self, raw):
        for secret in self.secrets:
            self.assertNotIn(secret.encode(), bytes(raw))

    def local_instant(self, utc_now, minutes):
        local = (utc_now + timedelta(minutes=minutes)).astimezone(TZ)
        return ("%04d-%02d-%02d" % (local.year, local.month, local.day),
                "%02d:%02d" % (local.hour, local.minute))

    def assert_manage_shape(self, body):
        self.assertIsInstance(body, dict)
        for key in MANAGE_KEYS:
            self.assertIn(key, body, "response must be the updated manage shape")


class BulkAssignTests(R9LabCase):
    def bulk(self, labels, profile_id, expected_version, headers=None):
        hdrs = dict(LAB_HEADER)
        if headers is not None:
            hdrs.update(headers)
        st, raw = self.server.request(
            "POST", self.server.admin + "/api/assign/bulk",
            body={"labels": labels, "profileId": profile_id,
                  "expectedVersion": expected_version},
            headers=hdrs)
        return st, _json(raw), raw

    @staticmethod
    def _audit_count(entries, label):
        return sum(1 for e in entries if e["label"] == label)

    def test_bulk_assign_bumps_once_and_audits_each_changed_label(self):
        self.pair_label("Pixel 3", "android")
        self.pair_label("Pixel 6", "android")
        self.pair_label("iPad Air", "ios")
        st, _, _ = self.admin("/api/profile/create",
                              {"name": "Bulk Lab", "copyFrom": "study",
                               "expectedVersion": self.version()})
        self.assertEqual(st, 200, "profile create must succeed")
        fam = self.family()[1]
        audit_before = self.manage_stable()["audit"]
        st, body, raw = self.bulk(["Pixel 3", "Pixel 6", "iPad Air"], "custom-1",
                                  fam["version"])
        self.assertEqual(st, 200, "bulk assign must succeed")
        self.assert_manage_shape(body)
        self.no_secret_leak(raw)
        fam2 = self.family()[1]
        self.assertEqual(fam2["version"], fam["version"] + 1, "exactly one global bump")
        for label in ("Pixel 3", "Pixel 6", "iPad Air"):
            self.assertEqual(self.dev(fam2, label)["profileId"], "custom-1")
        audit_after = self.manage_stable()["audit"]
        self.assertEqual(len(audit_after), len(audit_before) + 3,
                         "audit once per changed label")
        for label in ("Pixel 3", "Pixel 6", "iPad Air"):
            self.assertEqual(self._audit_count(audit_after, label)
                             - self._audit_count(audit_before, label), 1)

    def test_bulk_assign_leaves_already_assigned_labels_untouched(self):
        self.pair_label("Pixel 3", "android")
        self.pair_label("Pixel 6", "android")
        st, _, _ = self.admin("/api/profile/create",
                              {"name": "Bulk Lab", "copyFrom": "study",
                               "expectedVersion": self.version()})
        self.assertEqual(st, 200)
        st, _, _ = self.admin("/api/assign", {"label": "Pixel 3",
                                              "profileId": "custom-1",
                                              "expectedVersion": self.version()})
        self.assertEqual(st, 200, "single assign must succeed")
        fam = self.family()[1]
        pixel3_before = self.dev(fam, "Pixel 3")
        audit_before = self.manage_stable()["audit"]
        st, _, raw = self.bulk(["Pixel 3", "Pixel 6"], "custom-1", fam["version"])
        self.assertEqual(st, 200, "mixed bulk assign must succeed")
        self.no_secret_leak(raw)
        fam2 = self.family()[1]
        self.assertEqual(self.dev(fam2, "Pixel 3"), pixel3_before,
                         "already-assigned label must keep its device state")
        self.assertEqual(self.dev(fam2, "Pixel 6")["profileId"], "custom-1")
        self.assertEqual(fam2["version"], fam["version"] + 1, "exactly one global bump")
        audit_after = self.manage_stable()["audit"]
        self.assertEqual(self._audit_count(audit_after, "Pixel 3")
                         - self._audit_count(audit_before, "Pixel 3"), 0,
                         "no audit for unchanged label")
        self.assertEqual(self._audit_count(audit_after, "Pixel 6")
                         - self._audit_count(audit_before, "Pixel 6"), 1,
                         "audit once for changed label")

    def test_bulk_assign_all_noop_and_stale_conflict(self):
        self.pair_label("Pixel 3", "android")
        st, _, _ = self.admin("/api/profile/create",
                              {"name": "Bulk Lab", "copyFrom": "study",
                               "expectedVersion": self.version()})
        self.assertEqual(st, 200)
        st, _, _ = self.admin("/api/assign", {"label": "Pixel 3",
                                              "profileId": "custom-1",
                                              "expectedVersion": self.version()})
        self.assertEqual(st, 200)
        fam = self.family()[1]
        stable = self.manage_stable()
        st, _, _ = self.bulk(["Pixel 3"], "custom-1", fam["version"])
        self.assertEqual(st, 409, "all-noop bulk must conflict")
        self.assertEqual(self.manage_stable(), stable, "no-op must not mutate")
        st, _, _ = self.bulk(["Pixel 3"], "study", fam["version"] - 1)
        self.assertEqual(st, 409, "stale bulk must conflict")
        self.assertEqual(self.family()[1], fam, "stale must not mutate")

    def test_bulk_assign_rejects_bad_labels_atomically(self):
        self.pair_label("Pixel 3", "android")
        revoked_token = self.pair_label("iPad Air", "ios")
        st, _, _ = self.device("/v1/unpair", {}, revoked_token)
        self.assertEqual(st, 200, "unpair must succeed")
        st, _, _ = self.admin("/api/profile/create",
                              {"name": "Bulk Lab", "copyFrom": "study",
                               "expectedVersion": self.version()})
        self.assertEqual(st, 200)
        fam0 = self.family()[1]
        stable0 = self.manage_stable()
        for name, labels in (
                ("empty", []),
                ("duplicate", ["Pixel 3", "Pixel 3"]),
                ("unknown-label", ["Pixel 3", "No Such Device"]),
                ("never-paired", ["Pixel 3", "iPhone 16"]),
                ("revoked", ["Pixel 3", "iPad Air"]),
                ("empty-string", ["Pixel 3", ""]),
                ("null-label", ["Pixel 3", None]),
                ("non-list", "Pixel 3"),
        ):
            with self.subTest(name):
                st, _, raw = self.bulk(labels, "custom-1", self.version())
                self.assertTrue(400 <= st < 500,
                                "invalid bulk labels %r must be rejected" % name)
                self.no_secret_leak(raw)
                self.assertEqual(self.manage_stable(), stable0,
                                 "failed bulk must not mutate")
                self.assertEqual(self.version(), fam0["version"])

    def test_bulk_assign_unknown_profile_and_strict_keys(self):
        self.pair_label("Pixel 3", "android")
        fam0 = self.family()[1]
        stable0 = self.manage_stable()
        for name, profile_id in (("unknown", "nope"), ("non-string", 7)):
            with self.subTest(name):
                st, _, raw = self.bulk(["Pixel 3"], profile_id, self.version())
                self.assertTrue(400 <= st < 500,
                                "invalid profileId %r must be rejected" % name)
                self.no_secret_leak(raw)
        for name, body in (
                ("extra-key", {"labels": ["Pixel 3"], "profileId": "study",
                               "expectedVersion": self.version(), "extra": 1}),
                ("missing-profile", {"labels": ["Pixel 3"],
                                     "expectedVersion": self.version()}),
        ):
            with self.subTest(name):
                st, raw = self.server.request(
                    "POST", self.server.admin + "/api/assign/bulk",
                    body=body, headers=dict(LAB_HEADER))
                self.assertTrue(400 <= st < 500,
                                "bulk keys must be strict: %r" % name)
                self.no_secret_leak(raw)
        self.assertEqual(self.manage_stable(), stable0,
                         "rejected bulk must not mutate")
        self.assertEqual(self.version(), fam0["version"])

    def test_bulk_assign_requires_lab_header(self):
        self.pair_label("Pixel 3", "android")
        fam = self.family()[1]
        stable = self.manage_stable()
        st, raw = self.server.request(
            "POST", self.server.admin + "/api/assign/bulk",
            body={"labels": ["Pixel 3"], "profileId": "study",
                  "expectedVersion": fam["version"]},
            headers={})
        self.assertEqual(st, 403, "bulk must require the lab header")
        self.no_secret_leak(raw)
        self.assertEqual(self.manage_stable(), stable)


class ConfigExportTests(R9LabCase):
    def test_export_exact_shape_order_and_private_data_excluded(self):
        token = self.pair_label("Pixel 3", "android")
        st, _, _ = self.admin("/api/profile/create",
                              {"name": "Nap Time", "copyFrom": "study",
                               "expectedVersion": self.version()})
        self.assertEqual(st, 200, "first custom create must succeed")
        st, _, _ = self.admin("/api/profile/create",
                              {"name": "Second Lab", "copyFrom": "home",
                               "expectedVersion": self.version()})
        self.assertEqual(st, 200, "second custom create must succeed")
        cur = self.prof(self.family()[1], "custom-1")["policy"]["revision"]
        st, _, _ = self.admin("/api/profile/publish",
                              {"profileId": "custom-1",
                               "expectedVersion": self.version(),
                               "policy": self.policy_from("custom-1", cur, facebook="allow")})
        self.assertEqual(st, 200, "first publish must succeed")
        cur = self.prof(self.family()[1], "custom-1")["policy"]["revision"]
        st, _, _ = self.admin("/api/profile/publish",
                              {"profileId": "custom-1",
                               "expectedVersion": self.version(),
                               "policy": self.policy_from("custom-1", cur,
                                                          facebook="block", youtube="allow")})
        self.assertEqual(st, 200, "second publish must succeed")
        window = _window("study", [1, 2, 3, 4, 5], "08:00", "17:00", "facebook", "limit")
        st, _, _ = self.admin("/api/schedule",
                              {"profileId": "custom-1", "windows": [window],
                               "holidays": ["2027-01-01"],
                               "expectedVersion": self.version()})
        self.assertEqual(st, 200, "schedule must be accepted")
        st, _, _ = self.admin("/api/profile/rename",
                              {"profileId": "custom-2", "name": "Quiet Hours",
                               "expectedVersion": self.version()})
        self.assertEqual(st, 200, "rename must succeed")
        st, _, _ = self.admin("/api/assign", {"label": "Pixel 3",
                                              "profileId": "custom-1",
                                              "expectedVersion": self.version()})
        self.assertEqual(st, 200, "assign must succeed")
        st, _, _ = self.admin("/api/exception",
                              {"label": "Pixel 3", "service": "zalo", "minutes": 30,
                               "expectedVersion": self.version()})
        self.assertEqual(st, 200, "exception must succeed")
        st, _, _ = self.device("/v1/request", {"service": "youtube", "minutes": 15},
                               token)
        self.assertEqual(st, 200, "request must succeed")
        rid = [r for r in self.manage()[1]["requests"] if r["service"] == "youtube"][0]["id"]
        st, _, _ = self.admin("/api/request/decide",
                              {"id": rid, "decision": "approve",
                               "expectedVersion": self.version()})
        self.assertEqual(st, 200, "approve must succeed")

        st, body, raw = self.get("/api/config/export")
        self.assertEqual(st, 200, "export must succeed")
        self.no_secret_leak(raw)
        self.assertFalse(b'"code"' in raw, "export must not carry invite codes")
        self.assertIsInstance(body, dict)
        self.assertEqual(set(body.keys()), {"schema", "profiles"})
        self.assertEqual(body["schema"], CONFIG_SCHEMA)
        profiles = body["profiles"]
        self.assertIsInstance(profiles, list)
        self.assertTrue(3 <= len(profiles) <= 12, "profile count must stay within 3..12")
        ids = [p["id"] for p in profiles]
        self.assertEqual(ids[:3], ["home", "study", "weekend"],
                         "builtins first in stable order")
        self.assertEqual(ids[3:], ["custom-1", "custom-2"],
                         "custom ids sequential in creation order")
        fam = self.family()[1]
        schedules = self.manage()[1]["schedules"]
        for entry in profiles:
            self.assertEqual(set(entry.keys()), {"id", "name", "policy", "schedule"})
            policy = entry["policy"]
            self.assertEqual(set(policy.keys()),
                             {"schema", "revision", "startHour", "endHour",
                              "downtimeEnabled", "services"})
            self.assertEqual(policy["schema"], POLICY_SCHEMA)
            self.assertEqual(policy["revision"], 1, "export must reset policy revision to 1")
            self.assertEqual(set(policy["services"].keys()), set(SERVICES))
            self.assertEqual(set(entry["schedule"].keys()), {"windows", "holidays"})
            source = self.prof(fam, entry["id"])
            self.assertEqual(entry["name"], source["name"], "names must mirror current state")
            for svc in SERVICES:
                self.assertEqual(policy["services"][svc],
                                 source["policy"]["services"][svc],
                                 "settings must mirror current state")
            self.assertEqual(entry["schedule"],
                             {"windows": schedules[entry["id"]]["windows"],
                              "holidays": schedules[entry["id"]]["holidays"]})
        used = _keys_in(body)
        extra = used - CONFIG_ALLOWED_KEYS
        self.assertFalse(extra,
                         "export must exclude devices/audit/history/credentials keys: %r"
                         % sorted(extra))


class ConfigRestoreTests(R9LabCase):
    def restore_on(self, server, config, expected_version, headers=None):
        hdrs = dict(LAB_HEADER)
        if headers is not None:
            hdrs.update(headers)
        st, raw = server.request("POST", server.admin + "/api/config/restore",
                                 body={"config": config,
                                       "expectedVersion": expected_version},
                                 headers=hdrs)
        return st, _json(raw), raw

    def test_restore_roundtrip_to_fresh_server(self):
        self.pair_label("Pixel 3", "android")
        st, _, _ = self.admin("/api/profile/create",
                              {"name": "Nap Time", "copyFrom": "study",
                               "expectedVersion": self.version()})
        self.assertEqual(st, 200, "custom profile create must succeed")
        cur = self.prof(self.family()[1], "study")["policy"]["revision"]
        st, _, _ = self.admin("/api/profile/publish",
                              {"profileId": "study",
                               "expectedVersion": self.version(),
                               "policy": self.policy_from("study", cur, facebook="allow")})
        self.assertEqual(st, 200, "study publish must succeed")
        cur = self.prof(self.family()[1], "custom-1")["policy"]["revision"]
        st, _, _ = self.admin("/api/profile/publish",
                              {"profileId": "custom-1",
                               "expectedVersion": self.version(),
                               "policy": self.policy_from("custom-1", cur,
                                                          facebook="block", instagram="limit")})
        self.assertEqual(st, 200, "custom publish must succeed")
        window = _window("study", [1, 2, 3, 4, 5], "08:00", "17:00", "facebook", "limit")
        st, _, _ = self.admin("/api/schedule",
                              {"profileId": "custom-1", "windows": [window],
                               "holidays": ["2027-01-01"],
                               "expectedVersion": self.version()})
        self.assertEqual(st, 200, "schedule must be accepted")
        st, config_a, raw_a = self.get("/api/config/export")
        self.assertEqual(st, 200, "export must succeed")
        self.no_secret_leak(raw_a)
        self.assertEqual([p["id"] for p in config_a["profiles"]],
                         ["home", "study", "weekend", "custom-1"])

        server_b = self.second_server()
        st, fam_b0, _ = self._json_on(server_b, "GET", "/api/family")
        self.assertEqual(st, 200)
        self.assertEqual(fam_b0["version"], 1, "fresh server must start at version 1")
        st, body, raw = self.restore_on(server_b, config_a, fam_b0["version"])
        self.assertEqual(st, 200, "restore onto a fresh server must succeed")
        self.assert_manage_shape(body)
        self.no_secret_leak(raw)
        st, fam_b, _ = self._json_on(server_b, "GET", "/api/family")
        st, manage_b, _ = self._json_on(server_b, "GET", "/api/manage")
        self.assertEqual(st, 200)
        self.assertEqual([p["id"] for p in fam_b["profiles"]],
                         ["home", "study", "weekend", "custom-1"])
        by_id_a = {p["id"]: p for p in config_a["profiles"]}
        for entry in fam_b["profiles"]:
            self.assertEqual(entry["name"], by_id_a[entry["id"]]["name"],
                             "names must be restored by stable id")
            for svc in SERVICES:
                self.assertEqual(entry["policy"]["services"][svc],
                                 by_id_a[entry["id"]]["policy"]["services"][svc],
                                 "settings must be restored by stable id")
        self.assertEqual(manage_b["schedules"]["custom-1"], by_id_a["custom-1"]["schedule"])
        self.assertEqual(manage_b["schedules"]["study"], {"windows": [], "holidays": []})
        self.assertEqual(len(self.prof(fam_b, "study")["history"]), 2,
                         "changed settings must append a history entry")
        self.assertEqual(len(self.prof(fam_b, "home")["history"]), 1,
                         "unchanged settings must not append history")
        self.assertEqual(manage_b["devices"], [], "restore must not invent devices")
        # The restored server stays fully functional.
        token_b = self.pair_on(server_b, "Pixel 6", "android")
        st, fam_b1, _ = self._json_on(server_b, "GET", "/api/family")
        st, _, _ = self._json_on(server_b, "POST", "/api/assign",
                                 {"label": "Pixel 6", "profileId": "custom-1",
                                  "expectedVersion": fam_b1["version"]},
                                 headers=dict(LAB_HEADER))
        self.assertEqual(st, 200, "assign on a restored profile must work")
        st, _, _ = self._json_on(server_b, "POST", "/v1/sync", {},
                                 headers={"Authorization": "Bearer " + token_b})
        self.assertEqual(st, 200, "sync on the restored server must work")
        # Identical restore is a no-op; stale restore conflicts.
        st, fam_b2, _ = self._json_on(server_b, "GET", "/api/family")
        st, _, _ = self.restore_on(server_b, config_a, fam_b2["version"])
        self.assertEqual(st, 409, "identical restore must be a 409 no-op")
        st, _, _ = self.restore_on(server_b, config_a, fam_b2["version"] - 1)
        self.assertEqual(st, 409, "stale restore must conflict")
        st, config_b, raw_b = self._json_on(server_b, "GET", "/api/config/export")
        self.assertEqual(st, 200, "re-export must succeed")
        self.no_secret_leak(raw_b)
        self.assertEqual(config_b, config_a, "export->restore->export must round-trip exactly")

    def test_restore_keeps_extra_profiles_and_bindings(self):
        token = self.pair_label("Pixel 3", "android")
        st, _, _ = self.admin("/api/profile/create",
                              {"name": "Nap Time", "copyFrom": "study",
                               "expectedVersion": self.version()})
        self.assertEqual(st, 200)
        st, _, _ = self.admin("/api/assign", {"label": "Pixel 3",
                                              "profileId": "custom-1",
                                              "expectedVersion": self.version()})
        self.assertEqual(st, 200)
        window = _window("study", [1, 2, 3, 4, 5], "08:00", "17:00", "facebook", "limit")
        st, _, _ = self.admin("/api/schedule",
                              {"profileId": "custom-1", "windows": [window],
                               "holidays": [], "expectedVersion": self.version()})
        self.assertEqual(st, 200)
        st, config_a, _ = self.get("/api/config/export")
        self.assertEqual(st, 200)
        trimmed = {"schema": CONFIG_SCHEMA,
                   "profiles": [p for p in config_a["profiles"] if p["id"] != "custom-1"]}
        study_entry = next(p for p in trimmed["profiles"] if p["id"] == "study")
        study_entry["policy"]["services"]["facebook"] = "block"
        audit_before = self.manage_stable()["audit"]
        st, _, raw = self.admin("/api/config/restore",
                                {"config": trimmed, "expectedVersion": self.version()})
        self.assertEqual(st, 200, "trim-merge restore must succeed")
        self.no_secret_leak(raw)
        audit_after = self.manage_stable()["audit"]
        self.assertEqual(len(audit_after), len(audit_before) + 1,
                         "restore must audit once")
        self.assertEqual(audit_after[0]["action"], "config.restore")
        fam = self.family()[1]
        self.assertEqual([p["id"] for p in fam["profiles"]],
                         ["home", "study", "weekend", "custom-1"],
                         "extra profiles must be kept")
        self.assertEqual(self.prof(fam, "custom-1")["name"], "Nap Time")
        self.assertEqual(self.manage()[1]["schedules"]["custom-1"],
                         {"windows": [window], "holidays": []},
                         "extra profile schedules must be kept")
        self.assertEqual(self.dev(fam, "Pixel 3")["profileId"], "custom-1",
                         "device bindings must survive")
        self.assertEqual(self.prof(fam, "study")["policy"]["services"]["facebook"],
                         "block", "merge must apply")
        st, _, _ = self.device("/v1/sync", {}, token)
        self.assertEqual(st, 200, "pairing must survive a restore")
        stable_now = self.manage_stable()
        dup_config = {"schema": CONFIG_SCHEMA,
                      "profiles": trimmed["profiles"] + [
                          {"id": "custom-1", "name": "Home",
                           "policy": _initial_policy(),
                           "schedule": {"windows": [], "holidays": []}}]}
        st, _, _ = self.admin("/api/config/restore",
                              {"config": dup_config, "expectedVersion": self.version()})
        self.assertEqual(st, 409, "duplicate final names must conflict")
        self.assertEqual(self.manage_stable(), stable_now,
                         "rejected restore must not mutate")
        twin = {"schema": CONFIG_SCHEMA,
                "profiles": trimmed["profiles"] + [
                    {"id": "custom-1", "name": "Twin", "policy": _initial_policy(),
                     "schedule": {"windows": [], "holidays": []}},
                    {"id": "custom-2", "name": "Twin", "policy": _initial_policy(),
                     "schedule": {"windows": [], "holidays": []}},
                ]}
        st, _, _ = self.admin("/api/config/restore",
                              {"config": twin, "expectedVersion": self.version()})
        self.assertEqual(st, 409, "duplicate names inside one config must conflict")
        self.assertEqual(self.manage_stable(), stable_now)

    def test_restore_corrupted_or_malformed_configs_change_nothing(self):
        self.pair_label("Pixel 3", "android")
        fam0 = self.family()[1]
        stable0 = self.manage_stable()

        def base_config():
            return {"schema": CONFIG_SCHEMA, "profiles": [
                {"id": "home", "name": "Home", "policy": _initial_policy(),
                 "schedule": {"windows": [], "holidays": []}},
                {"id": "study", "name": "Study", "policy": _initial_policy(),
                 "schedule": {"windows": [], "holidays": []}},
                {"id": "weekend", "name": "Weekend", "policy": _initial_policy(),
                 "schedule": {"windows": [], "holidays": []}},
            ]}

        def custom(index, name, **over):
            item = {"id": "custom-%d" % index, "name": name,
                    "policy": _initial_policy(),
                    "schedule": {"windows": [], "holidays": []}}
            item.update(over)
            return item

        def with_study(schedule=None, policy=None):
            config = base_config()
            if schedule is not None:
                config["profiles"][1]["schedule"] = schedule
            if policy is not None:
                config["profiles"][1]["policy"] = policy
            return config

        good_window = _window("study", [1, 2, 3, 4, 5], "08:00", "17:00",
                              "facebook", "limit")
        deep = {"x": 1}
        for _ in range(60):
            deep = {"nested": deep}
        many_holidays = ["2027-%02d-%02d" % (m, d)
                         for m in (1, 2, 3) for d in range(1, 29)] + ["2027-04-01"]

        variants = []
        config = base_config(); config["schema"] = "kidfw.config/2"
        variants.append(("wrong-schema", config))
        config = base_config(); del config["schema"]
        variants.append(("missing-schema", config))
        config = base_config(); config["extra"] = 1
        variants.append(("extra-top-key", config))
        config = base_config(); config["profiles"] = {}
        variants.append(("profiles-not-list", config))
        config = base_config(); config["profiles"] = config["profiles"][:1]
        variants.append(("too-few-profiles", config))
        config = base_config(); config["profiles"][0] = 5
        variants.append(("profile-not-object", config))
        config = base_config(); config["profiles"][0] = {"id": "home"}
        variants.append(("profile-missing-keys", config))
        config = base_config(); config["profiles"][0]["extra"] = 1
        variants.append(("profile-extra-field", config))
        config = base_config(); config["profiles"][0]["id"] = "study"
        variants.append(("wrong-position-id", config))
        config = base_config(); config["profiles"][0]["name"] = "House"
        variants.append(("builtin-name-mismatch", config))
        config = base_config(); config["profiles"].append(custom(2, "Gap"))
        variants.append(("custom-id-not-sequential", config))
        config = with_study(policy=dict(_initial_policy(), note="x"))
        variants.append(("policy-extra-field", config))
        short_services = dict(_initial_policy()["services"]); del short_services["zalo"]
        config = with_study(policy=dict(_initial_policy(), services=short_services))
        variants.append(("policy-missing-service", config))
        bad_rule_services = dict(_initial_policy()["services"], youtube="deny")
        config = with_study(policy=dict(_initial_policy(), services=bad_rule_services))
        variants.append(("policy-bad-rule", config))
        config = with_study(policy=dict(_initial_policy(), revision=2))
        variants.append(("policy-revision-not-one", config))
        config = with_study(policy=dict(_initial_policy(), schema="kidfw.lab/2"))
        variants.append(("policy-bad-schema", config))
        config = with_study(schedule={"windows": []})
        variants.append(("schedule-missing-holidays", config))
        config = with_study(schedule={"windows": [], "holidays": [], "x": 1})
        variants.append(("schedule-extra-key", config))
        config = with_study(schedule={"windows": [_window("nap", [1], "08:00", "17:00",
                                                          "facebook", "limit")],
                                      "holidays": []})
        variants.append(("window-bad-kind", config))
        config = with_study(schedule={"windows": [dict(good_window, extra=1)],
                                      "holidays": []})
        variants.append(("window-extra-key", config))
        config = with_study(schedule={"windows": [_window("study", [0, 8], "08:00",
                                                          "17:00", "facebook", "limit")],
                                      "holidays": []})
        variants.append(("window-bad-days", config))
        config = with_study(schedule={"windows": [_window("study", [1], "8:00", "17:00",
                                                          "facebook", "limit")],
                                      "holidays": []})
        variants.append(("window-bad-time", config))
        config = with_study(schedule={"windows": [_window("study", [1], "08:00", "08:00",
                                                          "facebook", "limit")],
                                      "holidays": []})
        variants.append(("window-equal-endpoints", config))
        config = with_study(schedule={"windows": [], "holidays": ["2027-1-1"]})
        variants.append(("bad-holiday", config))
        config = with_study(schedule={"windows": [],
                                      "holidays": ["2027-01-01", "2027-01-01"]})
        variants.append(("dup-holidays", config))
        config = with_study(schedule={"windows": [], "holidays": many_holidays})
        variants.append(("too-many-holidays", config))
        config = base_config(); config["profiles"][1]["name"] = "Bad!Name"
        variants.append(("name-invalid-chars", config))
        config = base_config(); config["profiles"][1]["name"] = "A" * 33
        variants.append(("name-too-long", config))
        config = base_config(); config["profiles"].append(dict(custom(1, "Odd"), id=5))
        variants.append(("custom-id-not-string", config))
        config = base_config()
        config["profiles"][1]["policy"]["services"]["facebook"] = deep
        variants.append(("deep-nesting", config))
        for name, config in variants:
            with self.subTest(name):
                st, _, raw = self.admin("/api/config/restore",
                                        {"config": config,
                                         "expectedVersion": self.version()})
                self.assertEqual(st, 400, "malformed config %r must be rejected" % name)
                self.no_secret_leak(raw)
                self.assertEqual(self.manage_stable(), stable0,
                                 "rejected config must not mutate")
                self.assertEqual(self.version(), fam0["version"])

        raw_variants = [
            ("invalid-json", b'{"expectedVersion": 1, "config": {"schema": "kidfw.config/1",,}}'),
            ("duplicate-config-key", b'{"expectedVersion": 1, "config": {"schema": "kidfw.config/1", "schema": "kidfw.config/1", "profiles": []}}'),
            ("duplicate-top-key", b'{"expectedVersion": 1, "expectedVersion": 1, "config": {"schema": "kidfw.config/1", "profiles": []}}'),
            ("body-not-object", b'[1, 2, 3]'),
            ("config-not-object", b'{"expectedVersion": 1, "config": []}'),
        ]
        for name, payload in raw_variants:
            with self.subTest(name):
                st, raw = self.server.request(
                    "POST", self.server.admin + "/api/config/restore",
                    body=payload, headers=dict(LAB_HEADER))
                self.assertEqual(st, 400, "corrupt body %r must be rejected" % name)
                self.assertEqual(self.manage_stable(), stable0,
                                 "corrupt body must not mutate")
                self.assertEqual(self.version(), fam0["version"])
        with self.subTest("oversize"):
            payload = (b'{"expectedVersion": 1, "config": {"schema": "kidfw.config/1",'
                       b' "profiles": []}, "padding": "' + b"x" * MAX_CONFIG_BYTES + b'"}')
            self.assertGreater(len(payload), MAX_CONFIG_BYTES)
            st, raw = self.server.request(
                "POST", self.server.admin + "/api/config/restore",
                body=payload, headers=dict(LAB_HEADER))
            self.assertEqual(st, 413, "oversize restore body must be 413")
            self.assertEqual(self.manage_stable(), stable0,
                             "oversize body must not mutate")
            self.assertEqual(self.version(), fam0["version"])

        for name, body in (
                ("missing-expected-version", {"config": base_config()}),
                ("string-expected-version", {"config": base_config(),
                                             "expectedVersion": "1"}),
        ):
            with self.subTest(name):
                st, _, _ = self.admin("/api/config/restore", body)
                self.assertEqual(st, 400, "invalid expectedVersion %r must be rejected" % name)
        self.assertEqual(self.manage_stable(), stable0)
        with self.subTest("negative-expected-version"):
            st, _, _ = self.admin("/api/config/restore",
                                  {"config": base_config(), "expectedVersion": -5})
            self.assertEqual(st, 409, "negative expectedVersion is stale")
        with self.subTest("stale"):
            st, _, _ = self.admin("/api/config/restore",
                                  {"config": base_config(),
                                   "expectedVersion": fam0["version"] - 1})
            self.assertEqual(st, 409, "stale restore must conflict")
        self.assertEqual(self.manage_stable(), stable0)
        with self.subTest("identical-config-noop"):
            st, _, _ = self.admin("/api/config/restore",
                                  {"config": base_config(),
                                   "expectedVersion": self.version()})
            self.assertEqual(st, 409, "identical restore must be a 409 no-op")
        self.assertEqual(self.manage_stable(), stable0)

    def test_restore_requires_lab_header_and_strict_keys(self):
        fam = self.family()[1]
        stable = self.manage_stable()
        config = {"schema": CONFIG_SCHEMA, "profiles": []}
        st, raw = self.server.request(
            "POST", self.server.admin + "/api/config/restore",
            body={"config": config, "expectedVersion": fam["version"]},
            headers={})
        self.assertEqual(st, 403, "restore must require the lab header")
        self.no_secret_leak(raw)
        st, _, raw = self.admin("/api/config/restore",
                                {"config": config,
                                 "expectedVersion": fam["version"], "extra": 1})
        self.assertTrue(400 <= st < 500, "restore keys must be strict")
        st, _, raw = self.admin("/api/config/restore",
                                {"expectedVersion": fam["version"]})
        self.assertTrue(400 <= st < 500, "config key is required")
        self.assertEqual(self.manage_stable(), stable)


class StatusTests(R9LabCase):
    def test_status_requires_current_device_auth(self):
        token = self.pair_label("Pixel 3", "android")
        st, body, raw = self.device("/v1/status", {}, None)
        self.assertEqual(st, 401, "status must require a device token")
        self.no_secret_leak(raw)
        st, _, _ = self.device("/v1/status", {}, "not-a-real-token")
        self.assertEqual(st, 401, "unknown token must be rejected")
        st, raw = self.server.request(
            "POST", self.server.admin + "/v1/status", body={},
            headers={"Authorization": "Bearer " + token})
        self.assertEqual(st, 404, "device routes must not exist on the admin port")
        self.no_secret_leak(raw)
        st, _, _ = self.device("/v1/status", {"extra": 1}, token)
        self.assertTrue(400 <= st < 500, "status body must be empty")

    def test_status_exact_shape_and_no_cross_device_data(self):
        token_a = self.pair_label("Pixel 3", "android")
        token_b = self.pair_label("Pixel 6", "android")
        st, _, _ = self.device("/v1/request", {"service": "youtube", "minutes": 15},
                               token_a)
        self.assertEqual(st, 200, "request must succeed")
        st, body, raw = self.device("/v1/status", {}, token_a)
        self.assertEqual(st, 200, "status must succeed")
        self.assertEqual(set(body.keys()), {"now", "requests", "exceptions"})
        self.assertTrue(isinstance(body["now"], str) and body["now"].endswith("Z"),
                        "now must be UTC Z time")
        self.assertEqual(len(body["requests"]), 1)
        entry = body["requests"][0]
        self.assertEqual(set(entry.keys()),
                         {"service", "minutes", "status", "createdAt", "decidedAt"})
        self.assertEqual((entry["service"], entry["minutes"], entry["status"],
                          entry["decidedAt"]), ("youtube", 15, "pending", None))
        self.assertTrue(str(entry["createdAt"]).endswith("Z"))
        self.assertEqual(body["exceptions"], [])
        self.no_secret_leak(raw)
        st, body_b, raw_b = self.device("/v1/status", {}, token_b)
        self.assertEqual(st, 200)
        self.assertEqual((body_b["requests"], body_b["exceptions"]), ([], []),
                         "other devices must not leak")
        self.no_secret_leak(raw_b)

    def test_status_latest_per_service_decisions_and_sources(self):
        token = self.pair_label("iPhone SE", "ios")
        for svc in ("facebook", "youtube", "instagram", "zalo", "tiktok"):
            st, _, _ = self.device("/v1/request", {"service": svc, "minutes": 15}, token)
            self.assertEqual(st, 200, "request %s must succeed" % svc)
        st, body, raw = self.device("/v1/status", {}, token)
        self.assertEqual(st, 200)
        reqs = body["requests"]
        self.assertEqual(len(reqs), 5, "one entry per service")
        self.assertEqual({r["service"] for r in reqs}, set(SERVICES))
        stamps = [str(r["createdAt"]) for r in reqs]
        self.assertEqual(stamps, sorted(stamps, reverse=True), "newest first")
        self.assertTrue(all(r["status"] == "pending" for r in reqs))
        self.no_secret_leak(raw)
        rid = [r for r in self.manage()[1]["requests"]
               if r["service"] == "youtube" and r["status"] == "pending"][0]["id"]
        st, _, _ = self.admin("/api/request/decide",
                              {"id": rid, "decision": "approve",
                               "expectedVersion": self.version()})
        self.assertEqual(st, 200, "approve must succeed")
        st, body, raw = self.device("/v1/status", {}, token)
        y = [r for r in body["requests"] if r["service"] == "youtube"]
        self.assertEqual(len(y), 1, "latest request per service only")
        self.assertEqual((y[0]["status"], str(y[0]["decidedAt"]).endswith("Z")),
                         ("approved", True))
        self.assertEqual(len(body["exceptions"]), 1)
        self.assertEqual(set(body["exceptions"][0].keys()),
                         {"service", "expiresAt", "source"})
        self.assertEqual((body["exceptions"][0]["service"],
                          body["exceptions"][0]["source"]), ("youtube", "request"))
        self.assertTrue(str(body["exceptions"][0]["expiresAt"]).endswith("Z"))
        self.no_secret_leak(raw)
        st, _, _ = self.device("/v1/request", {"service": "youtube", "minutes": 30},
                               token)
        self.assertEqual(st, 200, "re-request after decision must succeed")
        st, body, _ = self.device("/v1/status", {}, token)
        y = [r for r in body["requests"] if r["service"] == "youtube"]
        self.assertEqual(len(y), 1)
        self.assertEqual((y[0]["minutes"], y[0]["status"]), (30, "pending"),
                         "latest per service wins")
        st, _, _ = self.admin("/api/exception",
                              {"label": "iPhone SE", "service": "tiktok",
                               "minutes": 30, "expectedVersion": self.version()})
        self.assertEqual(st, 200, "exception must succeed")
        st, body, _ = self.device("/v1/status", {}, token)
        self.assertEqual(sorted(e["source"] for e in body["exceptions"]),
                         ["admin", "request"])
        st, body2, _ = self.device("/v1/status", {}, token)
        self.assertEqual(len(body2["requests"]), 5, "status must not create requests")
        st, sync_body, _ = self.device("/v1/sync", {}, token)
        self.assertEqual(st, 200)
        self.assertEqual(set(sync_body.keys()), {"policy"},
                         "/v1/sync shape must stay exact")

    def test_status_only_current_pairing_and_repair_reset(self):
        token1 = self.pair_label("iPhone 16", "ios")
        st, _, _ = self.device("/v1/request", {"service": "facebook", "minutes": 15},
                               token1)
        self.assertEqual(st, 200)
        rid = [r for r in self.manage()[1]["requests"]
               if r["service"] == "facebook" and r["status"] == "pending"][0]["id"]
        st, _, _ = self.admin("/api/request/decide",
                              {"id": rid, "decision": "approve",
                               "expectedVersion": self.version()})
        self.assertEqual(st, 200)
        st, body, _ = self.device("/v1/status", {}, token1)
        self.assertEqual((len(body["requests"]), len(body["exceptions"])), (1, 1))
        st, _, _ = self.device("/v1/unpair", {}, token1)
        self.assertEqual(st, 200, "unpair must succeed")
        token2 = self.pair_label("iPhone 16", "ios")
        st, body, raw = self.device("/v1/status", {}, token2)
        self.assertEqual(st, 200)
        self.assertEqual((body["requests"], body["exceptions"]), ([], []),
                         "re-pairing must not inherit prior pairing state")
        self.no_secret_leak(raw)
        st, _, _ = self.device("/v1/status", {}, token1)
        self.assertEqual(st, 401, "old pairing token must be dead")
        manage = self.manage()[1]
        self.assertTrue([r for r in manage["requests"]
                         if r["label"] == "iPhone 16" and r["status"] == "approved"],
                        "admin request history must survive")
        self.assertTrue(manage["audit"], "audit must survive")


class SimulateTests(R9LabCase):
    def simulate(self, label, date, time_, service, kind, signal):
        st, raw = self.server.request(
            "POST", self.server.admin + "/api/simulate",
            body={"label": label, "date": date, "time": time_, "service": service,
                  "kind": kind, "signal": signal},
            headers=dict(LAB_HEADER))
        return st, _json(raw), raw

    def test_simulate_base_policy_outcomes(self):
        self.pair_label("Pixel 3", "android")
        st, _, _ = self.admin("/api/profile/create",
                              {"name": "Base Lab", "copyFrom": "study",
                               "expectedVersion": self.version()})
        self.assertEqual(st, 200)
        st, _, _ = self.admin("/api/assign", {"label": "Pixel 3",
                                              "profileId": "custom-1",
                                              "expectedVersion": self.version()})
        self.assertEqual(st, 200)
        st, body, raw = self.simulate("Pixel 3", "2026-12-18", "10:00",
                                      "facebook", "ordinary", False)
        self.assertEqual(st, 200, "simulate must succeed")
        self.assertEqual(set(body.keys()),
                         {"outcome", "rule", "source", "windowIndex", "explanation",
                          "profileId", "timezone"})
        self.assertEqual((body["outcome"], body["rule"], body["source"],
                          body["windowIndex"]), ("allowed", "limit", "base", None))
        self.assertEqual(body["profileId"], "custom-1",
                         "profileId must reflect the device assignment")
        self.assertEqual(body["timezone"], "Asia/Ho_Chi_Minh")
        self.assertIsInstance(body["explanation"], str)
        self.assertTrue(body["explanation"].strip(), "explanation must be present")
        self.no_secret_leak(raw)
        for signal, expected in ((True, "limited"), (False, "unavailable")):
            st, body, _ = self.simulate("Pixel 3", "2026-12-18", "10:00",
                                        "facebook", "short", signal)
            self.assertEqual((st, body["outcome"]), (200, expected),
                             "limit rule mapping for signal %r" % signal)
        st, body, _ = self.simulate("Pixel 3", "2026-12-18", "22:00",
                                    "facebook", "ordinary", False)
        self.assertEqual((st, body["outcome"], body["source"], body["rule"],
                          body["windowIndex"]),
                         (200, "paused", "downtime", "limit", None),
                         "downtime hours pause the base rule")
        st, body, _ = self.simulate("Pixel 3", "2026-12-18", "10:00",
                                    "tiktok", "ordinary", False)
        self.assertEqual((st, body["outcome"], body["rule"]), (200, "allowed", "allow"))

    def test_simulate_schedule_sources_and_precedence(self):
        self.pair_label("Pixel 3", "android")
        windows = [
            _window("weekend", [6, 7], "08:00", "17:00", "facebook", "block"),
            _window("study", [1, 2, 3, 4, 5], "08:00", "17:00", "youtube", "limit"),
            _window("bedtime", [1, 2, 3, 4, 5, 6, 7], "22:00", "06:00", "all", "block"),
            _window("study", [6], "21:00", "23:00", "youtube", "allow"),
            _window("holiday", [1, 2, 3, 4, 5], "00:00", "23:59", "instagram", "allow"),
        ]
        st, _, _ = self.admin("/api/schedule",
                              {"profileId": "home", "windows": windows,
                               "holidays": ["2027-01-01"],
                               "expectedVersion": self.version()})
        self.assertEqual(st, 200, "schedule must be accepted")
        cases = (
            ("2026-12-19", "10:00", "facebook", "ordinary", False,
             "blocked", "block", "weekend", 0),
            ("2026-12-18", "10:00", "youtube", "short", True,
             "limited", "limit", "study", 1),
            ("2026-12-19", "10:00", "youtube", "ordinary", False,
             "allowed", "limit", "base", None),
            ("2026-12-18", "23:00", "youtube", "ordinary", False,
             "blocked", "block", "bedtime", 2),
            ("2026-12-19", "02:00", "youtube", "ordinary", False,
             "blocked", "block", "bedtime", 2),
            ("2026-12-19", "21:30", "youtube", "ordinary", False,
             "allowed", "allow", "study", 3),
            ("2026-12-19", "22:30", "youtube", "ordinary", False,
             "blocked", "block", "bedtime", 2),
            ("2027-01-01", "23:00", "instagram", "ordinary", False,
             "allowed", "allow", "holiday", 4),
            ("2026-12-18", "23:00", "instagram", "ordinary", False,
             "blocked", "block", "bedtime", 2),
        )
        for date, time_, service, kind, signal, outcome, rule, source, widx in cases:
            with self.subTest(date=date, time=time_, service=service):
                st, body, _ = self.simulate("Pixel 3", date, time_, service, kind, signal)
                self.assertEqual(st, 200, "simulate must succeed")
                self.assertEqual(
                    (body["outcome"], body["rule"], body["source"], body["windowIndex"]),
                    (outcome, rule, source, widx))
                self.assertEqual(body["profileId"], "home")

    def test_simulate_grants_now_future_past(self):
        self.pair_label("Pixel 3", "android")
        st, _, _ = self.admin("/api/exception",
                              {"label": "Pixel 3", "service": "facebook",
                               "minutes": 30, "expectedVersion": self.version()})
        self.assertEqual(st, 200, "exception must succeed")
        manage = self.manage()[1]
        now_utc = _parse_z(manage["now"])
        date_s, time_s = self.local_instant(now_utc, 5)
        st, body, raw = self.simulate("Pixel 3", date_s, time_s,
                                      "facebook", "ordinary", False)
        self.assertEqual(st, 200, "simulate must succeed")
        self.assertEqual((body["source"], body["rule"], body["outcome"],
                          body["windowIndex"]),
                         ("exception", "allow", "allowed", None),
                         "active grant must win at now+5min")
        self.no_secret_leak(raw)
        st, body, _ = self.simulate("Pixel 3", date_s, time_s,
                                    "youtube", "ordinary", False)
        self.assertEqual(st, 200)
        self.assertEqual(body["rule"], "limit",
                         "a facebook grant must not change youtube's rule")
        self.assertIn(body["outcome"], ("allowed", "paused"))
        self.assertEqual(body["source"],
                         "downtime" if body["outcome"] == "paused" else "base",
                         "a facebook grant must not leak into youtube")
        st, body, _ = self.simulate("Pixel 3", "2030-06-01", "10:00",
                                    "facebook", "ordinary", False)
        self.assertEqual((st, body["source"], body["outcome"]), (200, "base", "allowed"),
                         "expired grant must be ignored at a future instant")
        st, body, _ = self.simulate("Pixel 3", "2020-01-01", "10:00",
                                    "facebook", "ordinary", False)
        self.assertEqual((st, body["source"], body["outcome"]), (200, "base", "allowed"),
                         "past instants must not use current grants")

    def test_simulate_strict_schema_and_no_mutation(self):
        self.pair_label("Pixel 3", "android")
        fam0 = self.family()[1]
        stable0 = self.manage_stable()
        good = {"label": "Pixel 3", "date": "2026-12-18", "time": "10:00",
                "service": "facebook", "kind": "ordinary", "signal": False}

        def body_with(**over):
            body = dict(good)
            for key, value in over.items():
                if value is _DROP:
                    del body[key]
                else:
                    body[key] = value
            return body

        st, raw = self.server.request("POST", self.server.admin + "/api/simulate",
                                      body=good, headers=dict(LAB_HEADER))
        self.assertEqual(st, 200, "valid simulate must succeed")
        variants = (
            ("no-label", body_with(label=_DROP)),
            ("no-date", body_with(date=_DROP)),
            ("no-time", body_with(time=_DROP)),
            ("no-service", body_with(service=_DROP)),
            ("no-kind", body_with(kind=_DROP)),
            ("no-signal", body_with(signal=_DROP)),
            ("extra-key", body_with(extra=1)),
            ("bad-date-format", body_with(date="2026-12-7")),
            ("bad-date-value", body_with(date="2026-02-30")),
            ("bad-time-format", body_with(time="8:00")),
            ("bad-time-value", body_with(time="24:00")),
            ("bad-service", body_with(service="snapchat")),
            ("bad-kind", body_with(kind="nap")),
            ("signal-not-bool", body_with(signal="true")),
            ("signal-int", body_with(signal=1)),
            ("unknown-label", body_with(label="No Such Device")),
            ("unpaired-label", body_with(label="Pixel 6")),
            ("empty-label", body_with(label="")),
        )
        for name, body in variants:
            with self.subTest(name):
                st, raw = self.server.request("POST", self.server.admin + "/api/simulate",
                                              body=body, headers=dict(LAB_HEADER))
                self.assertTrue(400 <= st < 500,
                                "invalid simulate %r must be rejected" % name)
                self.no_secret_leak(raw)
        self.assertEqual(self.family()[1], fam0, "simulate must never mutate state")
        self.assertEqual(self.manage_stable(), stable0,
                         "simulate must never mutate management state")


class ConflictsTests(R9LabCase):
    def post_conflicts(self, body, headers=None):
        hdrs = dict(LAB_HEADER)
        if headers is not None:
            hdrs.update(headers)
        st, raw = self.server.request("POST", self.server.admin + "/api/conflicts",
                                      body=body, headers=hdrs)
        return st, _json(raw), raw

    def check_conflict(self, case, windows):
        self.assertIsInstance(case, dict)
        self.assertEqual(set(case.keys()), {"first", "second", "winner", "days", "reason"})
        for key in ("first", "second"):
            self.assertIsInstance(case[key], int)
            self.assertTrue(0 <= case[key] < len(windows),
                            "%s must index the request windows" % key)
        self.assertLess(case["first"], case["second"], "first must precede second")
        self.assertIsInstance(case["winner"], int)
        self.assertTrue(0 <= case["winner"] < len(windows),
                        "winner must be a zero-based window index")
        self.assertIsInstance(case["days"], list)
        self.assertTrue(case["days"], "days must not be empty")
        for day in case["days"]:
            self.assertIsInstance(day, int)
            self.assertTrue(1 <= day <= 7)
        self.assertIsInstance(case["reason"], str)
        self.assertTrue(case["reason"].strip(), "reason must be an English explanation")

    def test_conflicts_same_kind_later_wins(self):
        windows = [
            _window("weekend", [6], "08:00", "17:00", "facebook", "block"),
            _window("weekend", [6], "08:00", "17:00", "facebook", "allow"),
        ]
        st, body, raw = self.post_conflicts({"windows": windows, "holidays": []})
        self.assertEqual(st, 200, "conflicts must succeed")
        self.assertEqual(set(body.keys()), {"conflicts"})
        self.assertEqual(len(body["conflicts"]), 1)
        case = body["conflicts"][0]
        self.check_conflict(case, windows)
        self.assertEqual({case["first"], case["second"]}, {0, 1},
                         "indexes must be zero-based")
        self.assertEqual(case["winner"], 1, "same priority later window wins")
        self.assertEqual(sorted(case["days"]), [6])
        self.no_secret_leak(raw)

    def test_conflicts_all_service_overlap(self):
        windows = [
            _window("study", [1, 2, 3, 4, 5], "08:00", "17:00", "all", "limit"),
            _window("study", [1, 2, 3, 4, 5], "09:00", "12:00", "facebook", "block"),
        ]
        st, body, _ = self.post_conflicts({"windows": windows, "holidays": []})
        self.assertEqual(st, 200)
        self.assertEqual(len(body["conflicts"]), 1,
                         "all-service vs specific-service overlap must be detected")
        case = body["conflicts"][0]
        self.check_conflict(case, windows)
        self.assertEqual({case["first"], case["second"]}, {0, 1})
        self.assertEqual(case["winner"], 1, "same priority later window wins")
        self.assertEqual(sorted(case["days"]), [1, 2, 3, 4, 5])

    def test_conflicts_overnight_and_cross_kind_precedence(self):
        windows = [
            _window("bedtime", [1, 2, 3, 4, 5, 6, 7], "22:00", "06:00", "all", "block"),
            _window("study", [1, 2, 3, 4, 5], "05:00", "08:00", "youtube", "limit"),
        ]
        st, body, _ = self.post_conflicts({"windows": windows, "holidays": []})
        self.assertEqual(st, 200)
        self.assertEqual(len(body["conflicts"]), 1, "overnight overlap must be detected")
        case = body["conflicts"][0]
        self.check_conflict(case, windows)
        self.assertEqual({case["first"], case["second"]}, {0, 1})
        self.assertEqual(case["winner"], 0,
                         "higher precedence bedtime must win over study")
        self.assertEqual(sorted(case["days"]), [1, 2, 3, 4, 5])

    def test_conflicts_holiday_dates(self):
        windows = [
            _window("bedtime", [1, 2, 3, 4, 5, 6, 7], "22:00", "06:00",
                    "facebook", "block"),
            _window("holiday", [1, 2, 3, 4, 5, 6, 7], "21:00", "23:30",
                    "facebook", "allow"),
        ]
        st, body, _ = self.post_conflicts({"windows": windows, "holidays": ["2027-01-01"]})
        self.assertEqual(st, 200)
        self.assertEqual(len(body["conflicts"]), 1,
                         "holiday window overlap must be detected")
        case = body["conflicts"][0]
        self.check_conflict(case, windows)
        self.assertEqual({case["first"], case["second"]}, {0, 1})
        self.assertEqual(case["winner"], 1, "holiday precedence must beat bedtime")
        self.assertEqual(sorted(case["days"]), [5], "2027-01-01 is a Friday")
        st, body, _ = self.post_conflicts({"windows": windows, "holidays": []})
        self.assertEqual(st, 200)
        self.assertEqual(body["conflicts"], [],
                         "without the holiday date there is no conflict")

    def test_conflicts_no_conflict_cases(self):
        base = _window("study", [1, 2, 3, 4, 5], "08:00", "17:00", "facebook", "block")
        for name, other in (
                ("same-rule", _window("study", [1, 2, 3, 4, 5], "08:00", "17:00",
                                      "facebook", "block")),
                ("disjoint-days", _window("study", [6, 7], "08:00", "17:00",
                                          "facebook", "allow")),
                ("disjoint-times", _window("study", [1, 2, 3, 4, 5], "17:00", "20:00",
                                           "facebook", "allow")),
                ("disjoint-services", _window("study", [1, 2, 3, 4, 5], "08:00",
                                              "17:00", "youtube", "allow")),
        ):
            with self.subTest(name):
                st, body, _ = self.post_conflicts({"windows": [base, other],
                                                   "holidays": []})
                self.assertEqual(st, 200)
                self.assertEqual(body["conflicts"], [], "no conflict for %s" % name)
        st, body, _ = self.post_conflicts({"windows": [base], "holidays": []})
        self.assertEqual((st, body["conflicts"]), (200, []))
        st, body, _ = self.post_conflicts({"windows": [], "holidays": []})
        self.assertEqual((st, body["conflicts"]), (200, []))

    def test_conflicts_invalid_bodies_and_lab_header(self):
        fam0 = self.family()[1]
        stable0 = self.manage_stable()
        good = _window("study", [1, 2, 3, 4, 5], "08:00", "17:00", "facebook", "limit")
        invalid = (
            ("windows-not-list", {"windows": {}, "holidays": []}),
            ("holidays-not-list", {"windows": [good], "holidays": "2027-01-01"}),
            ("bad-holiday", {"windows": [good], "holidays": ["2027-1-1"]}),
            ("dup-holiday", {"windows": [good],
                             "holidays": ["2027-01-01", "2027-01-01"]}),
            ("too-many-windows", {"windows": [good] * 33, "holidays": []}),
            ("extra-key", {"windows": [good], "holidays": [], "extra": 1}),
            ("missing-holidays", {"windows": [good]}),
            ("empty-body", {}),
            ("bad-window", {"windows": [dict(good, kind="nap")], "holidays": []}),
        )
        for name, body in invalid:
            with self.subTest(name):
                st, _, raw = self.post_conflicts(body)
                self.assertTrue(400 <= st < 500,
                                "invalid conflicts body %r must be rejected" % name)
                self.no_secret_leak(raw)
        st, raw = self.server.request(
            "POST", self.server.admin + "/api/conflicts",
            body={"windows": [], "holidays": []}, headers={})
        self.assertEqual(st, 403, "conflicts must require the lab header")
        self.assertEqual(self.family()[1], fam0, "conflicts must never mutate state")
        self.assertEqual(self.manage_stable(), stable0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
