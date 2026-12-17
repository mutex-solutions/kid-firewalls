#!/usr/bin/env python3
"""Black-box functional flow tests for the family console lab server.

Everything here is synthetic and offline-lab only:

* each test launches a fresh ``backend/console.py`` subprocess on free
  loopback ports (``--admin-port`` / ``--device-port``) and always
  terminates it in ``tearDown``;
* every request stays on ``127.0.0.1`` with bounded 8 s timeouts and no
  automatic retries;
* invite codes and device tokens are secrets: they are never printed, never
  compared against literal values, and never embedded in failure messages —
  only presence, type and shape are checked;
* only the Python 3 standard library is used.

Run from the repository root:

    python3 -B qa/test_flows.py
"""
from __future__ import annotations

import json
import re
import socket
import subprocess
import sys
import threading
import time
import unittest
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, wait
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONSOLE = ROOT / "backend" / "console.py"

HTTP_TIMEOUT = 8.0      # contract: 8 s timeout, no automatic retries
STARTUP_TIMEOUT = 20.0  # bounded wait for the subprocess to start listening
SHUTDOWN_TIMEOUT = 5.0
CONCURRENT_TIMEOUT = 45.0  # hard bound for the concurrency test's futures

LAB_HEADER = {"X-Kidfw-Lab": "1"}

# Synthetic labels fixed by the contract, with the enforced platform mapping.
LABELS = {
    "Pixel 3": "android",
    "Pixel 6": "android",
    "iPhone SE": "ios",
    "iPhone 16": "ios",
    "iPhone 17 Pro Max": "ios",
    "iPad Air": "ios",
    "iPad Pro": "ios",
}

CODE_RE = re.compile(r"[0-9]{6}")  # one-use six ASCII digits


def _free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _parse_json(raw):
    try:
        return json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError, AttributeError):
        return None


def _load_bundled_policy():
    """Load the unchanged kidfw.lab/1 bundled fixture."""
    path = ROOT / "shared/contract/family-policy.json"
    if path.is_file():
        return json.loads(path.read_text(encoding="utf-8"))
    raise AssertionError("bundled family-policy.json fixture not found")


def _copy_policy(policy):
    return json.loads(json.dumps(policy))


def _set_service(policy, service, rule):
    out = _copy_policy(policy)
    out["services"][service] = rule
    return out


def _with_hours(policy, start, end):
    out = _copy_policy(policy)
    out["startHour"] = start
    out["endHour"] = end
    return out


def _with_revision(policy, revision):
    """Publish payloads must carry revision == expectedRevision."""
    out = _copy_policy(policy)
    out["revision"] = revision
    return out


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """The contract forbids redirects; surface 3xx as an HTTP error instead."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class LabServer:
    """Manages one fresh console.py subprocess on isolated loopback ports."""

    def __init__(self):
        self.proc = None
        self.admin = None
        self.device = None
        self._opener = urllib.request.build_opener(_NoRedirect())

    def start(self):
        admin_port = _free_port()
        device_port = _free_port()
        self.admin = "http://127.0.0.1:%d" % admin_port
        self.device = "http://127.0.0.1:%d" % device_port
        cmd = [
            sys.executable,
            "-B",
            str(CONSOLE),
            "--admin-port",
            str(admin_port),
            "--device-port",
            str(device_port),
        ]
        # Server output is discarded on purpose: the contract forbids any
        # token/code from being printed or logged, including on failure.
        self.proc = subprocess.Popen(
            cmd,
            cwd=str(ROOT),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            self._wait_ready()
        except BaseException:
            self.stop()
            raise

    def _wait_ready(self):
        deadline = time.monotonic() + STARTUP_TIMEOUT
        last = None
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                raise AssertionError(
                    "lab server exited early (code %s) before becoming ready"
                    % self.proc.returncode
                )
            try:
                status, _raw = self.request("GET", self.admin + "/api/state")
                if status == 200:
                    return
                last = status
            except RuntimeError:
                pass
            time.sleep(0.15)
        raise AssertionError(
            "lab server did not become ready within %.0f s (last status %s)"
            % (STARTUP_TIMEOUT, last)
        )

    def stop(self):
        proc = self.proc
        if proc is None or proc.poll() is not None:
            self.proc = None
            return
        proc.terminate()
        try:
            proc.wait(timeout=SHUTDOWN_TIMEOUT)
        except subprocess.TimeoutExpired:
            proc.kill()
            try:
                proc.wait(timeout=SHUTDOWN_TIMEOUT)
            except subprocess.TimeoutExpired:
                pass
        self.proc = None

    def request(self, method, url, body=None, headers=None):
        """Return (status, raw bytes). Never retries; bounded by HTTP_TIMEOUT.

        Transport-level problems raise RuntimeError with a generic message
        that can never carry server-issued secrets.
        """
        data = None
        hdrs = dict(headers or {})
        if body is not None:
            if isinstance(body, (bytes, bytearray)):
                data = bytes(body)
            elif isinstance(body, str):
                data = body.encode("utf-8")
            else:
                data = json.dumps(body).encode("utf-8")
                hdrs.setdefault("Content-Type", "application/json")
        req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
        try:
            with self._opener.open(req, timeout=HTTP_TIMEOUT) as resp:
                raw = resp.read()
                status = getattr(resp, "status", None)
                if status is None:
                    status = resp.code
                return status, raw
        except urllib.error.HTTPError as exc:
            try:
                raw = exc.read()
            except Exception:
                raw = b""
            return exc.code, raw
        except OSError as exc:  # URLError, socket timeouts, resets
            raise RuntimeError("lab transport error: %s" % type(exc).__name__) from None


class FamilyConsoleFlowTests(unittest.TestCase):
    """Documented normal and error paths against a fresh lab server."""

    def setUp(self):
        self.policy = _load_bundled_policy()
        self.server = LabServer()
        self.server.start()

    def tearDown(self):
        self.server.stop()

    # ------------------------------------------------------------------
    # helpers
    # ------------------------------------------------------------------

    def get_state(self):
        status, raw = self.server.request("GET", self.server.admin + "/api/state")
        return status, _parse_json(raw), raw

    def _admin(self, method, path, body=None, extra_headers=None):
        hdrs = dict(extra_headers) if extra_headers else {}
        if method != "GET":
            hdrs.update(LAB_HEADER)
        status, raw = self.server.request(
            method, self.server.admin + path, body=body, headers=hdrs)
        return status, _parse_json(raw), raw

    def _admin_raw_post(self, path, raw_body):
        hdrs = {"Content-Type": "application/json"}
        hdrs.update(LAB_HEADER)
        status, raw = self.server.request(
            "POST", self.server.admin + path, body=raw_body, headers=hdrs)
        return status, _parse_json(raw), raw

    def invite(self, label, platform, extra_headers=None):
        return self._admin("POST", "/api/invite", {"label": label, "platform": platform},
                           extra_headers=extra_headers)

    def publish(self, policy, expected_revision, extra_headers=None):
        return self._admin(
            "POST", "/api/publish",
            {"expectedRevision": expected_revision, "policy": policy},
            extra_headers=extra_headers,
        )

    def rollback(self, expected_revision, extra_headers=None):
        return self._admin("POST", "/api/rollback", {"expectedRevision": expected_revision},
                           extra_headers=extra_headers)

    def revoke(self, label, extra_headers=None):
        return self._admin("POST", "/api/revoke", {"label": label}, extra_headers=extra_headers)

    def _device(self, path, body=None, token=None):
        hdrs = {}
        if token is not None:
            hdrs["Authorization"] = "Bearer " + token
        status, raw = self.server.request(
            "POST", self.server.device + path,
            body={} if body is None else body, headers=hdrs)
        return status, _parse_json(raw), raw

    def _device_raw(self, path, raw_body):
        status, raw = self.server.request(
            "POST", self.server.device + path, body=raw_body,
            headers={"Content-Type": "application/json"})
        return status, _parse_json(raw), raw

    def pair(self, code, platform):
        return self._device("/v1/pair", {"code": code, "platform": platform})

    def sync(self, token=None):
        return self._device("/v1/sync", {}, token)

    def ack(self, token=None, revision=None):
        body = {} if revision is None else {"revision": revision}
        return self._device("/v1/ack", body, token)

    def unpair(self, token=None):
        return self._device("/v1/unpair", {}, token)

    def pair_and_ack(self, label, revision=1):
        """Invite + pair + sync + ack one synthetic device; returns its token."""
        status, body, _raw = self.invite(label, LABELS[label])
        self.assertEqual(status, 200, "invite for %s must succeed" % label)
        code = body["code"]
        status, body, _raw = self.pair(code, LABELS[label])
        self.assertEqual(status, 200, "pair for %s must succeed" % label)
        self.assertIsInstance(body.get("token"), str, "pair must return a token")
        token = body["token"]
        status, _body, _raw = self.sync(token)
        self.assertEqual(status, 200, "sync for %s must succeed" % label)
        status, _body, _raw = self.ack(token, revision)
        self.assertEqual(status, 200, "ack for %s must succeed" % label)
        return token

    @staticmethod
    def device_row(state, label):
        for row in state.get("devices") or []:
            if row.get("label") == label:
                return row
        raise AssertionError("device %r missing from state" % label)

    # ------------------------------------------------------------------
    # 1. fresh state and console page
    # ------------------------------------------------------------------

    def test_fresh_server_state_and_console_page(self):
        status, state, _raw = self.get_state()
        self.assertEqual(status, 200)
        self.assertIsInstance(state, dict)
        self.assertEqual(state.get("policy"), self.policy,
                         "fresh state must carry the bundled policy unchanged")
        self.assertIs(state.get("canRollback"), False,
                      "fresh state must not offer rollback")
        self.assertEqual(state.get("devices"), [],
                         "fresh state must have no devices")
        status, _raw = self.server.request("GET", self.server.admin + "/")
        self.assertEqual(status, 200, "console UI must be served at /")

    # ------------------------------------------------------------------
    # 2. all seven labels: invite, pair, pending
    # ------------------------------------------------------------------

    def test_all_seven_labels_invite_pair_and_pending(self):
        codes = {}
        for label, platform in LABELS.items():
            status, body, _raw = self.invite(label, platform)
            self.assertEqual(status, 200, "invite for %s must succeed" % label)
            self.assertIsInstance(body.get("code"), str, "invite must return a code string")
            self.assertTrue(bool(CODE_RE.fullmatch(body["code"])),
                            "invite code must be exactly six ASCII digits")
            self.assertIs(type(body.get("expiresIn")), int,
                          "expiresIn must be a real integer")
            self.assertEqual(body["expiresIn"], 300, "invite must expire in 300 s")
            codes[label] = body["code"]

        # Invite codes must never leak into admin state.
        status, state, raw = self.get_state()
        self.assertEqual(status, 200)
        self.assertFalse(b'"code"' in raw, "state must not expose invite codes")
        self.assertEqual(state.get("devices"), [],
                         "inviting must not create device rows before pairing")

        for label, platform in LABELS.items():
            status, body, _raw = self.pair(codes[label], platform)
            self.assertEqual(status, 200, "pair for %s must succeed" % label)
            self.assertIsInstance(body.get("token"), str, "pair must return a token")
            self.assertTrue(len(body["token"]) > 0, "token must not be empty")
            self.assertEqual(body.get("label"), label, "pair must echo its label")
            self.assertEqual(body.get("policy"), self.policy,
                             "pair must return the current policy")

        status, state, _raw = self.get_state()
        self.assertEqual(status, 200)
        devices = state.get("devices")
        self.assertIsInstance(devices, list)
        self.assertEqual(len(devices), 7, "all seven labels must be paired")
        for row in devices:
            self.assertEqual(
                set(row.keys()), {"label", "platform", "lastRevision", "status"},
                "device rows must follow the documented schema")
            self.assertEqual(row["status"], "pending",
                             "paired devices must be pending until acknowledged")
            self.assertEqual(row["lastRevision"], 0,
                             "new pairing must start at lastRevision 0")
            self.assertEqual(row["platform"], LABELS[row["label"]],
                             "platform mapping must be enforced")

    # ------------------------------------------------------------------
    # 3. pair -> pending -> sync -> ack lifecycle, stale ack
    # ------------------------------------------------------------------

    def test_pair_sync_ack_pending_and_stale_ack(self):
        status, body, _raw = self.invite("Pixel 3", "android")
        self.assertEqual(status, 200, "valid invite must succeed")
        code = body["code"]

        status, body, _raw = self.pair(code, "android")
        self.assertEqual(status, 200, "pair must succeed")
        token = body["token"]
        self.assertIsInstance(token, str, "pair must return a token")
        self.assertEqual(body.get("label"), "Pixel 3")
        self.assertEqual(body.get("policy"), self.policy,
                         "pair must return the current policy")

        status, state, _raw = self.get_state()
        row = self.device_row(state, "Pixel 3")
        self.assertEqual(row["status"], "pending", "new pairing must be pending")
        self.assertEqual(row["lastRevision"], 0, "new pairing must start at lastRevision 0")

        status, body, _raw = self.sync(token)
        self.assertEqual(status, 200, "sync must succeed")
        self.assertEqual(body.get("policy"), self.policy, "sync must deliver the current policy")

        status, body, _raw = self.ack(token, 1)
        self.assertEqual(status, 200, "ack of the current revision must succeed")
        self.assertIs(body.get("ok"), True, "ack must return ok true")
        status, state, _raw = self.get_state()
        row = self.device_row(state, "Pixel 3")
        self.assertEqual(row["status"], "synced", "acknowledged device must be synced")
        self.assertEqual(row["lastRevision"], 1)

        # A publication pends every client again.
        p2 = _set_service(self.policy, "facebook", "allow")
        status, state, _raw = self.publish(p2, 1)
        self.assertEqual(status, 200, "publish must succeed")
        self.assertEqual(state["policy"]["revision"], 2)
        row = self.device_row(state, "Pixel 3")
        self.assertEqual(row["status"], "pending", "publication must pend clients")

        # A stale ack is rejected with 409 and never fakes a synced status.
        status, _parsed, _raw = self.ack(token, 1)
        self.assertEqual(status, 409, "stale ack must return 409")
        status, state, _raw = self.get_state()
        row = self.device_row(state, "Pixel 3")
        self.assertEqual(row["status"], "pending",
                         "stale ack must not fake a synced status")
        self.assertEqual(row["lastRevision"], 1)

        # Sync now delivers revision 2; acking revision 2 syncs the device.
        status, body, _raw = self.sync(token)
        self.assertEqual(status, 200)
        policy = body.get("policy")
        self.assertIsInstance(policy, dict)
        self.assertEqual(policy.get("revision"), 2)
        self.assertEqual(policy.get("services", {}).get("facebook"), "allow")
        status, _body, _raw = self.ack(token, 2)
        self.assertEqual(status, 200, "ack of revision 2 must succeed")
        status, state, _raw = self.get_state()
        row = self.device_row(state, "Pixel 3")
        self.assertEqual(row["status"], "synced")
        self.assertEqual(row["lastRevision"], 2)

    # ------------------------------------------------------------------
    # 4. publish increments the global revision and returns updated state
    # ------------------------------------------------------------------

    def test_publish_increments_revision_and_returns_state(self):
        p2 = _set_service(self.policy, "facebook", "allow")
        status, state, _raw = self.publish(p2, 1)
        self.assertEqual(status, 200, "publish must succeed")
        expected = _set_service(self.policy, "facebook", "allow")
        expected["revision"] = 2
        self.assertEqual(state.get("policy"), expected,
                         "server must store the published policy with the incremented revision")
        self.assertIs(state.get("canRollback"), True,
                      "canRollback must be true after a successful publication")

        # A publish replaces the whole policy: build the revision 3 payload on
        # top of the current revision 2 state so the earlier facebook change
        # carries forward.
        p3 = _set_service(_copy_policy(state["policy"]), "zalo", "block")
        status, state, _raw = self.publish(_with_revision(p3, 2), 2)
        self.assertEqual(status, 200, "second publish must succeed")
        self.assertEqual(state["policy"]["revision"], 3)
        self.assertEqual(state["policy"]["services"]["zalo"], "block")
        self.assertEqual(state["policy"]["services"]["facebook"], "allow",
                         "one global desired revision must carry forward")

    # ------------------------------------------------------------------
    # 5. stale edits and no-ops are rejected
    # ------------------------------------------------------------------

    def test_stale_revision_edit_and_noop_rejected(self):
        p2 = _set_service(self.policy, "facebook", "allow")
        status, state, _raw = self.publish(p2, 1)
        self.assertEqual(status, 200)
        self.assertEqual(state["policy"]["revision"], 2)

        # A stale editor still holding revision 1 cannot publish over revision 2.
        p3 = _set_service(self.policy, "zalo", "block")
        status, _parsed, _raw = self.publish(p3, 1)
        self.assertTrue(400 <= status < 500, "stale expectedRevision must be rejected")
        status, state, _raw = self.get_state()
        self.assertEqual(state["policy"]["revision"], 2,
                         "rejected stale edit must not change state")
        self.assertEqual(state["policy"]["services"]["facebook"], "allow")
        self.assertEqual(state["policy"]["services"]["zalo"], "allow")

        # Republishing the unchanged current policy is a no-op and rejected.
        current = _copy_policy(state["policy"])
        status, _parsed, _raw = self.publish(current, 2)
        self.assertTrue(400 <= status < 500, "no-op publication must be rejected")
        status, state, _raw = self.get_state()
        self.assertEqual(state["policy"]["revision"], 2)

        # The correct expectedRevision still works afterwards.
        p3 = _set_service(self.policy, "zalo", "block")
        status, state, _raw = self.publish(_with_revision(p3, 2), 2)
        self.assertEqual(status, 200, "publish with the current expectedRevision must succeed")
        self.assertEqual(state["policy"]["revision"], 3)

    # ------------------------------------------------------------------
    # 6. invalid publish input (strict contract validation)
    # ------------------------------------------------------------------

    def test_invalid_publish_input_rejected(self):
        base = self.policy

        def top(edit):
            out = _copy_policy(base)
            edit(out)
            return out

        def svc(edit):
            out = _copy_policy(base)
            edit(out["services"])
            return out

        cases = [
            ("missing-services", top(lambda o: o.pop("services"))),
            ("missing-revision", top(lambda o: o.pop("revision"))),
            ("missing-start-hour", top(lambda o: o.pop("startHour"))),
            ("extra-top-level-key", top(lambda o: o.update({"syntheticExtra": True}))),
            ("wrong-schema", top(lambda o: o.update({"schema": "kidfw.lab/2"}))),
            ("revision-as-string", top(lambda o: o.update({"revision": "1"}))),
            ("revision-as-bool", top(lambda o: o.update({"revision": True}))),
            ("revision-zero", top(lambda o: o.update({"revision": 0}))),
            ("downtime-as-int", top(lambda o: o.update({"downtimeEnabled": 1}))),
            ("start-hour-out-of-range", top(lambda o: o.update({"startHour": 24}))),
            ("end-hour-negative", top(lambda o: o.update({"endHour": -1}))),
            ("equal-start-end-hour", _with_hours(base, 7, 7)),
            ("unknown-service-rule", svc(lambda s: s.update({"facebook": "deny"}))),
            ("rule-as-bool", svc(lambda s: s.update({"instagram": True}))),
            ("extra-service", svc(lambda s: s.update({"snapchat": "allow"}))),
            ("missing-service", svc(lambda s: s.pop("zalo"))),
        ]
        for name, bad in cases:
            with self.subTest(name):
                status, _parsed, _raw = self.publish(bad, 1)
                self.assertTrue(400 <= status < 500,
                                "invalid policy %r must be rejected" % name)
                status, state, _raw = self.get_state()
                self.assertEqual(state["policy"]["revision"], 1,
                                 "invalid publish must not change the revision")

        # Payload revision must equal expectedRevision.
        p = _set_service(self.policy, "facebook", "allow")
        p["revision"] = 2
        status, _parsed, _raw = self.publish(p, 1)
        self.assertTrue(400 <= status < 500,
                        "payload revision must equal expectedRevision")

        # Malformed envelopes.
        status, _parsed, _raw = self._admin_raw_post("/api/publish", b'{"expectedRevision":1,')
        self.assertTrue(400 <= status < 500, "malformed JSON must be rejected")
        status, _parsed, _raw = self._admin_raw_post("/api/publish", b"[]")
        self.assertTrue(400 <= status < 500, "non-object body must be rejected")
        status, _parsed, _raw = self._admin("POST", "/api/publish", {"policy": _copy_policy(self.policy)})
        self.assertTrue(400 <= status < 500, "missing expectedRevision must be rejected")
        status, _parsed, _raw = self._admin("POST", "/api/publish", {"expectedRevision": 1})
        self.assertTrue(400 <= status < 500, "missing policy must be rejected")

        status, state, _raw = self.get_state()
        self.assertEqual(state["policy"]["revision"], 1,
                         "none of the invalid inputs may change the state")

    # ------------------------------------------------------------------
    # 7. invalid invites and pair rejection paths
    # ------------------------------------------------------------------

    def test_invalid_invite_and_pair_rejected(self):
        bad_invites = [
            ("unknown-label", {"label": "Family Tablet", "platform": "android"}),
            ("missing-label", {"platform": "android"}),
            ("label-not-string", {"label": 3, "platform": "android"}),
            ("unknown-platform", {"label": "Pixel 3", "platform": "windows"}),
            ("missing-platform", {"label": "Pixel 3"}),
            ("platform-mapping-violation", {"label": "Pixel 3", "platform": "ios"}),
            ("ios-label-as-android", {"label": "iPad Air", "platform": "android"}),
        ]
        for name, body in bad_invites:
            with self.subTest(name):
                status, _parsed, _raw = self._admin("POST", "/api/invite", body)
                self.assertTrue(400 <= status < 500,
                                "invalid invite %r must be rejected" % name)
        status, _parsed, _raw = self._admin_raw_post("/api/invite", b"{not-json")
        self.assertTrue(400 <= status < 500, "malformed invite body must be rejected")

        status, state, raw = self.get_state()
        self.assertEqual(status, 200)
        self.assertEqual(state.get("devices"), [],
                         "rejected invites must not create devices")
        self.assertFalse(b'"code"' in raw, "state must not expose invite codes")

        # Valid invite, then wrong-platform / unknown-code / reuse rejections.
        status, body, _raw = self.invite("Pixel 3", "android")
        self.assertEqual(status, 200, "valid invite must succeed")
        self.assertTrue(bool(CODE_RE.fullmatch(body["code"])),
                        "invite code must be six ASCII digits")
        code = body["code"]

        status, _parsed, _raw = self.pair(code, "ios")
        self.assertTrue(400 <= status < 500,
                        "pairing with the wrong platform must be rejected")
        # Negligible collision chance with the single issued code; a wrong
        # attempt must not consume it and must not block later normal E2E.
        status, _parsed, _raw = self.pair("000000", "android")
        self.assertTrue(400 <= status < 500, "unknown code must be rejected")

        status, body, _raw = self.pair(code, "android")
        self.assertEqual(status, 200, "correct pair must succeed")
        self.assertIsInstance(body.get("token"), str, "pair must return a token")

        status, _parsed, _raw = self.pair(code, "android")
        self.assertTrue(400 <= status < 500,
                        "a consumed one-use code must not be reusable")

        # Malformed pair bodies.
        status, _parsed, _raw = self._device_raw("/v1/pair", b"{oops")
        self.assertTrue(400 <= status < 500, "malformed pair body must be rejected")
        status, _parsed, _raw = self._device_raw("/v1/pair", b"{}")
        self.assertTrue(400 <= status < 500, "pair without code must be rejected")

    # ------------------------------------------------------------------
    # 8. rollback: monotonic, single undo per publication
    # ------------------------------------------------------------------

    def test_rollback_is_monotonic_single_undo(self):
        status, state, _raw = self.get_state()
        self.assertIs(state.get("canRollback"), False)

        p2 = _set_service(self.policy, "facebook", "allow")
        status, state, _raw = self.publish(p2, 1)
        self.assertEqual(status, 200)
        self.assertEqual(state["policy"]["revision"], 2)
        self.assertIs(state.get("canRollback"), True)

        token = self.pair_and_ack("Pixel 6", revision=2)

        # Rollback revision 2 -> revision 3 restores the preceding settings as a NEW revision.
        status, state, _raw = self.rollback(2)
        self.assertEqual(status, 200, "rollback must succeed")
        self.assertEqual(state["policy"]["revision"], 3,
                         "rollback must never downgrade the revision")
        self.assertEqual(state["policy"]["services"], self.policy["services"],
                         "rollback must restore the preceding policy settings")
        self.assertIs(state.get("canRollback"), False,
                      "only one undo is allowed per successful publication")

        # The device pends again, sees the restored policy, and acks revision 3.
        row = self.device_row(state, "Pixel 6")
        self.assertEqual(row["status"], "pending", "rollback must pend clients")
        status, body, _raw = self.sync(token)
        self.assertEqual(status, 200)
        policy = body.get("policy")
        self.assertEqual(policy.get("revision"), 3)
        self.assertEqual(policy.get("services", {}).get("facebook"), "limit",
                         "restored policy must win on the device")
        status, _body, _raw = self.ack(token, 3)
        self.assertEqual(status, 200, "ack of revision 3 must succeed")
        status, state, _raw = self.get_state()
        row = self.device_row(state, "Pixel 6")
        self.assertEqual(row["status"], "synced")
        self.assertEqual(row["lastRevision"], 3)

        # A second undo without a new publication is rejected.
        status, _parsed, _raw = self.rollback(3)
        self.assertTrue(400 <= status < 500, "second undo must be rejected")
        status, state, _raw = self.get_state()
        self.assertEqual(state["policy"]["revision"], 3,
                         "revision must not change after a rejected rollback")

        # A stale expectedRevision is rejected.
        status, _parsed, _raw = self.rollback(1)
        self.assertTrue(400 <= status < 500, "stale rollback must be rejected")
        status, state, _raw = self.get_state()
        self.assertEqual(state["policy"]["revision"], 3)

        # A new publication re-arms rollback; monotonicity holds across it.
        p4 = _set_service(self.policy, "zalo", "block")
        status, state, _raw = self.publish(_with_revision(p4, 3), 3)
        self.assertEqual(status, 200)
        self.assertEqual(state["policy"]["revision"], 4)
        self.assertIs(state.get("canRollback"), True)
        status, state, _raw = self.rollback(4)
        self.assertEqual(status, 200, "rollback after a new publication must work")
        self.assertEqual(state["policy"]["revision"], 5,
                         "rollback must create a new, higher revision")
        self.assertEqual(state["policy"]["services"], self.policy["services"],
                         "rollback must restore the settings preceding the last publish")
        self.assertIs(state.get("canRollback"), False)

    # ------------------------------------------------------------------
    # 9. device-initiated unpair invalidates the credential
    # ------------------------------------------------------------------

    def test_unpair_invalidates_credential_and_allows_repair(self):
        status, body, _raw = self.invite("Pixel 3", "android")
        self.assertEqual(status, 200)
        status, body, _raw = self.pair(body["code"], "android")
        self.assertEqual(status, 200)
        old_token = body["token"]
        self.assertIsInstance(old_token, str)
        status, _body, _raw = self.ack(old_token, 1)
        self.assertEqual(status, 200)

        status, body, _raw = self.unpair(old_token)
        self.assertEqual(status, 200, "unpair must succeed")
        self.assertIs(body.get("ok"), True, "unpair must return ok true")

        # Every authenticated call with the old credential is 401 now.
        self.assertEqual(self.sync(old_token)[0], 401,
                         "sync after unpair must be 401")
        self.assertEqual(self.ack(old_token, 1)[0], 401,
                         "ack after unpair must be 401")
        self.assertEqual(self.unpair(old_token)[0], 401,
                         "unpair after unpair must be 401")

        # Revoked rows are retained until paired anew (never an active row).
        status, state, _raw = self.get_state()
        rows = [row for row in state["devices"] if row["label"] == "Pixel 3"]
        self.assertLessEqual(len(rows), 1, "at most one row per label")
        for row in rows:
            self.assertEqual(row["status"], "revoked",
                             "a revoked row must show revoked status")

        # The same label may be re-paired with a NEW code.
        status, body, _raw = self.invite("Pixel 3", "android")
        self.assertEqual(status, 200, "revoked label may be invited again")
        status, body, _raw = self.pair(body["code"], "android")
        self.assertEqual(status, 200, "label may be re-paired after revoke")
        new_token = body["token"]
        self.assertIsInstance(new_token, str)
        # A fresh pairing starts pending at lastRevision 0, before any ack.
        status, state, _raw = self.get_state()
        row = self.device_row(state, "Pixel 3")
        self.assertEqual(row["status"], "pending",
                         "re-pairing must start pending again")
        self.assertEqual(row["lastRevision"], 0,
                         "re-pairing must reset lastRevision to 0")
        status, _body, _raw = self.sync(new_token)
        self.assertEqual(status, 200, "new credential must work")
        status, _body, _raw = self.ack(new_token, 1)
        self.assertEqual(status, 200)
        status, state, _raw = self.get_state()
        row = self.device_row(state, "Pixel 3")
        self.assertEqual(row["status"], "synced")
        self.assertEqual(row["lastRevision"], 1)
        # Stale tokens are never reused, even after re-pairing.
        self.assertEqual(self.sync(old_token)[0], 401,
                         "stale token must never be reused")

    # ------------------------------------------------------------------
    # 10. console-side revoke: row retained, token dead, repair works
    # ------------------------------------------------------------------

    def test_console_revoke_retains_row_and_blocks_token(self):
        tokens = {}
        for label in ("Pixel 3", "iPad Air"):
            tokens[label] = self.pair_and_ack(label, revision=1)

        status, state, _raw = self.revoke("Pixel 3")
        self.assertEqual(status, 200, "revoke must succeed")
        row = self.device_row(state, "Pixel 3")
        self.assertEqual(row["status"], "revoked")
        other = self.device_row(state, "iPad Air")
        self.assertEqual(other["status"], "synced",
                         "revoking one label must not touch others")

        dead = tokens["Pixel 3"]
        self.assertEqual(self.sync(dead)[0], 401, "revoked token must be 401 on sync")
        self.assertEqual(self.ack(dead, 1)[0], 401, "revoked token must be 401 on ack")
        self.assertEqual(self.unpair(dead)[0], 401, "revoked token must be 401 on unpair")

        # The revoked row is retained until the device pairs anew.
        status, state, _raw = self.get_state()
        row = self.device_row(state, "Pixel 3")
        self.assertEqual(row["status"], "revoked", "revoked row must be retained")

        # Re-invite + re-pair with a fresh code works; the stale token stays dead.
        status, body, _raw = self.invite("Pixel 3", "android")
        self.assertEqual(status, 200, "revoked label may be invited again")
        status, body, _raw = self.pair(body["code"], "android")
        self.assertEqual(status, 200, "re-pairing after console revoke must work")
        fresh_token = body["token"]
        self.assertIsInstance(fresh_token, str)
        status, _body, _raw = self.ack(fresh_token, 1)
        self.assertEqual(status, 200)
        status, state, _raw = self.get_state()
        row = self.device_row(state, "Pixel 3")
        self.assertEqual(row["status"], "synced")
        self.assertEqual(row["lastRevision"], 1)
        self.assertEqual(self.sync(dead)[0], 401,
                         "stale token must never be reused after revoke")

    # ------------------------------------------------------------------
    # 11. missing or invalid device tokens are rejected
    # ------------------------------------------------------------------

    def test_missing_or_invalid_token_rejected(self):
        # No Authorization header at all.
        self.assertEqual(self.sync(None)[0], 401, "sync without token must be 401")
        self.assertEqual(self.ack(None, 1)[0], 401, "ack without token must be 401")
        self.assertEqual(self.unpair(None)[0], 401, "unpair without token must be 401")

        # Garbage bearer token on every authenticated endpoint.
        garbage = "not-a-valid-lab-token"
        self.assertEqual(self.sync(garbage)[0], 401, "invalid token must be 401 on sync")
        self.assertEqual(self.ack(garbage, 1)[0], 401, "invalid token must be 401 on ack")
        self.assertEqual(self.unpair(garbage)[0], 401, "invalid token must be 401 on unpair")

        # Sanity: a genuinely paired device still works (401s are not blanket).
        token = self.pair_and_ack("Pixel 3", revision=1)
        self.assertEqual(self.sync(token)[0], 200, "valid token must still work")
        self.assertEqual(self.ack(token, 1)[0], 200, "valid token must still ack")

    # ------------------------------------------------------------------
    # 12. admin writes need the lab header; arbitrary origins rejected
    # ------------------------------------------------------------------

    def test_admin_writes_require_lab_header_and_origin(self):
        p2 = _set_service(self.policy, "facebook", "allow")

        # Publish without the lab header.
        status, _raw = self.server.request(
            "POST", self.server.admin + "/api/publish",
            body={"expectedRevision": 1, "policy": p2},
            headers={"Content-Type": "application/json"})
        self.assertTrue(400 <= status < 500,
                        "admin write without X-Kidfw-Lab must be rejected")

        # Invite without the lab header.
        status, _raw = self.server.request(
            "POST", self.server.admin + "/api/invite",
            body={"label": "Pixel 3", "platform": "android"},
            headers={"Content-Type": "application/json"})
        self.assertTrue(400 <= status < 500,
                        "invite without X-Kidfw-Lab must be rejected")

        # With the header the same calls succeed: normal E2E unaffected.
        status, _parsed, _raw = self.invite("Pixel 3", "android")
        self.assertEqual(status, 200, "invites with the lab header must work")
        status, state, _raw = self.publish(p2, 1)
        self.assertEqual(status, 200, "publishes with the lab header must work")
        self.assertEqual(state["policy"]["revision"], 2)

        # Arbitrary synthetic Origin is rejected.
        status, _parsed, _raw = self.invite("Pixel 6", "android",
                                   extra_headers={"Origin": "http://synthetic-origin.invalid"})
        self.assertTrue(400 <= status < 500,
                        "invites with an arbitrary Origin must be rejected")

        # Plain loopback invites still work afterwards.
        status, _parsed, _raw = self.invite("Pixel 6", "android")
        self.assertEqual(status, 200,
                         "plain loopback invites must keep working after rejections")

    # ------------------------------------------------------------------
    # 13. simultaneous sync, publish, and one-use code consumption
    # ------------------------------------------------------------------

    def test_simultaneous_sync_publish_and_code_consumption(self):
        tokens = {}
        for label in ("Pixel 3", "Pixel 6", "iPhone SE"):
            tokens[label] = self.pair_and_ack(label, revision=1)
        status, state, _raw = self.get_state()
        self.assertEqual(state["policy"]["revision"], 1)
        for label in tokens:
            self.assertEqual(self.device_row(state, label)["status"], "synced")

        p2 = _set_service(self.policy, "facebook", "allow")
        barrier = threading.Barrier(4)

        def timed_sync(label):
            token = tokens[label]
            try:
                barrier.wait(timeout=HTTP_TIMEOUT)
            except threading.BrokenBarrierError:
                return None
            return self.sync(token)[0]

        def timed_ack():
            try:
                barrier.wait(timeout=HTTP_TIMEOUT)
            except threading.BrokenBarrierError:
                return None
            return self.ack(tokens["Pixel 6"], 2)[0]

        def timed_publish():
            try:
                barrier.wait(timeout=HTTP_TIMEOUT)
            except threading.BrokenBarrierError:
                return None
            return self.publish(p2, 1)[0]

        pool = ThreadPoolExecutor(max_workers=4)
        try:
            futures = [
                pool.submit(timed_sync, "Pixel 3"),
                pool.submit(timed_sync, "iPhone SE"),
                pool.submit(timed_ack),
                pool.submit(timed_publish),
            ]
            _done, not_done = wait(futures, timeout=CONCURRENT_TIMEOUT)
            self.assertFalse(not_done,
                             "concurrent requests must complete within the bound")
            statuses = [f.result() for f in futures]
        finally:
            pool.shutdown(wait=True)

        for st in statuses:
            self.assertIsNotNone(st, "a concurrent request failed to complete")
            self.assertLess(st, 500, "no server errors during concurrent traffic")
        self.assertEqual(statuses[3], 200, "publish during concurrent sync must succeed")
        self.assertEqual(statuses[0], 200, "sync racing publish must succeed")
        self.assertEqual(statuses[1], 200, "sync racing publish must succeed")
        self.assertIn(statuses[2], (200, 409),
                      "ack racing publish must yield 200 (landed) or 409 (stale)")

        # Converge: every device syncs revision 2 and acks it.
        status, state, _raw = self.get_state()
        self.assertEqual(state["policy"]["revision"], 2)
        for label, token in tokens.items():
            status, body, _raw = self.sync(token)
            self.assertEqual(status, 200, "post-race sync must succeed")
            self.assertEqual(body["policy"]["revision"], 2)
            status, _body, _raw = self.ack(token, 2)
            self.assertEqual(status, 200, "post-race ack must succeed")
        status, state, _raw = self.get_state()
        for label in tokens:
            row = self.device_row(state, label)
            self.assertEqual(row["status"], "synced")
            self.assertEqual(row["lastRevision"], 2)

        # One-use code consumed by two simultaneous attempts: exactly one wins.
        status, body, _raw = self.invite("iPad Air", "ios")
        self.assertEqual(status, 200)
        code = body["code"]
        pool = ThreadPoolExecutor(max_workers=2)
        try:
            first = pool.submit(self.pair, code, "ios")
            second = pool.submit(self.pair, code, "ios")
            _done, not_done = wait([first, second], timeout=2 * HTTP_TIMEOUT + 10)
            self.assertFalse(not_done,
                             "concurrent pair attempts must complete within the bound")
            results = (first.result(), second.result())
        finally:
            pool.shutdown(wait=True)
        wins = sum(1 for r in results if r[0] == 200)
        losses = sum(1 for r in results if 400 <= r[0] < 500)
        self.assertEqual(wins, 1, "a one-use code must be consumed exactly once")
        self.assertEqual(losses, 1, "the losing concurrent attempt must be rejected")

    # ------------------------------------------------------------------
    # 14. device row schema follows the contract
    # ------------------------------------------------------------------

    def test_state_device_rows_follow_contract_schema(self):
        self.pair_and_ack("Pixel 3", revision=1)
        self.pair_and_ack("iPhone SE", revision=1)
        status, state, _raw = self.get_state()
        self.assertEqual(status, 200)
        rows = state["devices"]
        self.assertIsInstance(rows, list)
        self.assertEqual(len(rows), 2)
        for row in rows:
            self.assertEqual(
                set(row.keys()), {"label", "platform", "lastRevision", "status"},
                "device rows must carry exactly the documented keys")
            self.assertIsInstance(row["label"], str)
            self.assertTrue(row["platform"] in ("android", "ios"),
                            "platform must be android or ios")
            self.assertIs(type(row["lastRevision"]), int,
                          "lastRevision must be a real integer, not a bool")
            self.assertTrue(row["status"] in ("synced", "pending", "revoked"),
                            "status must be one of synced, pending, revoked")


if __name__ == "__main__":
    unittest.main(verbosity=2)
