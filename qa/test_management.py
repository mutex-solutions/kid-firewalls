#!/usr/bin/env python3
"""Black-box integration tests: each test boots a fresh backend/console.py
subprocess on dynamic loopback ports with a fresh temporary SQLite DB, always
stopped in cleanup. Stdlib only, loopback only, bounded timeouts, no retries.
Codes/tokens are secrets: never printed, never echoed in failure messages,
only shape checked. Run: python3 -B -m unittest qa/test_management.py"""
import json, re, socket, subprocess, sys, tempfile, time, unittest
import urllib.error, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONSOLE = ROOT / "backend" / "console.py"
LAB_HEADER = {"X-Kidfw-Lab": "1"}
CODE_RE = re.compile(r"[0-9]{6}")
TIMEOUT, STARTUP = 8.0, 20.0


def _free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _json(raw):
    try: return json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError, AttributeError): return None


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


class LabServer:
    """One console.py subprocess on dynamic loopback ports and a temp DB."""
    def __init__(self, db_path):
        self.db_path = str(db_path)
        self.proc = self.admin = self.device = None
        self._opener = urllib.request.build_opener(_NoRedirect())

    def start(self):
        a, d = _free_port(), _free_port()
        self.admin, self.device = "http://127.0.0.1:%d" % a, "http://127.0.0.1:%d" % d
        cmd = [sys.executable, "-B", str(CONSOLE), "--admin-port", str(a), "--device-port", str(d), "--db", self.db_path]
        # Server output is discarded: codes/tokens must never be printed.
        self.proc = subprocess.Popen(cmd, cwd=str(ROOT), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        deadline = time.monotonic() + STARTUP
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                raise AssertionError("lab server exited early (%s)" % self.proc.returncode)
            try:
                if self.request("GET", self.admin + "/api/family")[0] == 200: return
            except RuntimeError: pass
            time.sleep(0.15)
        self.stop()
        raise AssertionError("lab server not ready within %ss" % STARTUP)

    def stop(self):
        p, self.proc = self.proc, None
        if p is None or p.poll() is not None: return
        p.terminate()
        try: p.wait(timeout=5)
        except subprocess.TimeoutExpired: p.kill(); p.wait(timeout=5)

    def request(self, method, url, body=None, headers=None):
        """(status, raw bytes); bounded, no retries, never echoes secrets."""
        data, hdrs = None, dict(headers or {})
        if body is not None:
            data = json.dumps(body).encode() if not isinstance(body, (bytes, bytearray)) else bytes(body)
            hdrs.setdefault("Content-Type", "application/json")
        req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
        try:
            with self._opener.open(req, timeout=TIMEOUT) as r:
                return getattr(r, "status", r.code), r.read()
        except urllib.error.HTTPError as e:
            try: return e.code, e.read()
            except Exception: return e.code, b""
        except OSError as e:
            raise RuntimeError("lab transport error: %s" % type(e).__name__) from None


class R8FlowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.server = LabServer(Path(self.tmp.name) / "family.db"); self.server.start()
        self.addCleanup(lambda: self.server.stop())
        self.secrets = []  # invite codes/tokens; never printed

    def get(self, path):
        st, raw = self.server.request("GET", self.server.admin + path); return st, _json(raw), raw

    def manage(self): return self.get("/api/manage")

    def family(self): return self.get("/api/family")

    def version(self):
        st, body, _ = self.family(); self.assertEqual(st, 200)
        return body["version"]

    def admin(self, path, body):
        st, raw = self.server.request("POST", self.server.admin + path, body=body, headers=dict(LAB_HEADER))
        return st, _json(raw), raw

    def device(self, path, body, token=None):
        hdrs = {} if token is None else {"Authorization": "Bearer " + token}
        st, raw = self.server.request("POST", self.server.device + path, body=body, headers=hdrs)
        return st, _json(raw), raw

    def pair_label(self, label, platform):
        st, body, _ = self.admin("/api/invite", {"label": label, "platform": platform}); self.assertEqual(st, 200, "invite must succeed")
        code = (body or {}).get("code")
        # bool coercion: a failed check must never echo the code itself.
        self.assertTrue(isinstance(code, str) and CODE_RE.fullmatch(code) is not None, "invite must return a six-digit code"); self.secrets.append(code)
        st, body, _ = self.device("/v1/pair", {"code": code, "platform": platform}); self.assertEqual(st, 200, "pair must succeed")
        token = (body or {}).get("token")
        self.assertTrue(isinstance(token, str) and bool(token), "pair must return a token"); self.secrets.append(token)
        return token

    def policy_at(self, revision, **services):
        out = json.loads(json.dumps(self.prof(self.family()[1], "study")["policy"]))
        out["services"].update(services); out["revision"] = revision
        return out

    @staticmethod
    def prof(fam, pid):
        return next(p for p in fam["profiles"] if p["id"] == pid)

    @staticmethod
    def dev(fam, label):
        return next(d for d in fam["devices"] if d["label"] == label)

    @staticmethod
    def eff_services(entry):
        """POLICY snapshot tolerates a nested policy object."""
        if not isinstance(entry, dict):
            return {}
        return (entry.get("services") or (entry.get("policy") or {}).get("services")) or {}

    def test_custom_profile_create_rename_and_malformed(self):
        v = self.version()
        st, body, _ = self.admin("/api/profile/create", {"name": "Study Room_2", "copyFrom": "study", "expectedVersion": v})
        self.assertEqual(st, 200, "create must succeed"); self.assertTrue(isinstance(body, dict), "create must return the rich state")
        p = self.prof(self.family()[1], "custom-1")
        self.assertEqual((p["name"], p["policy"]["revision"]), ("Study Room_2", 1), "copy must start at revision 1")
        self.assertEqual(p["policy"]["services"], self.prof(self.family()[1], "study")["policy"]["services"], "copy must carry settings")
        self.assertIn(self.manage()[1]["schedules"].get("custom-1"), (None, {"windows": [], "holidays": []}), "schedule must start empty")
        st, _, _ = self.admin("/api/profile/rename", {"profileId": "custom-1", "name": "Quiet Hours", "expectedVersion": self.version()})
        self.assertEqual(st, 200, "rename must succeed")
        self.assertEqual(self.prof(self.family()[1], "custom-1")["name"], "Quiet Hours")
        before, v = self.family()[1], self.version()
        for name, path, payload in (
            ("create-empty", "/api/profile/create", {"name": "", "copyFrom": "study"}), ("create-chars", "/api/profile/create", {"name": "bad!name", "copyFrom": "study"}),
            ("create-dup-ci", "/api/profile/create", {"name": "quiet hours", "copyFrom": "study"}), ("create-copyFrom-unknown", "/api/profile/create", {"name": "Fresh", "copyFrom": "nope"}),
            ("rename-builtin", "/api/profile/rename", {"profileId": "study", "name": "X1"}), ("rename-unknown-id", "/api/profile/rename", {"profileId": "custom-99", "name": "X1"})):
            with self.subTest(name):
                st, _, _ = self.admin(path, dict(payload, expectedVersion=v))
                self.assertTrue(400 <= st < 500, "invalid edit %r" % name)
        st, _, _ = self.admin("/api/profile/rename", {"profileId": "custom-1", "name": "Stale", "expectedVersion": v - 1}); self.assertEqual(st, 409, "stale rename must conflict")
        self.assertEqual(self.family()[1], before, "rejected edits must not mutate state")

    def test_assign_isolated_publish_and_restore(self):
        st, _, _ = self.admin("/api/profile/create", {"name": "Kid Room", "copyFrom": "study", "expectedVersion": self.version()})
        self.assertEqual(st, 200, "create must succeed")
        t1 = self.pair_label("Pixel 3", "android"); t2 = self.pair_label("Pixel 6", "android")
        st, _, _ = self.admin("/api/assign", {"label": "Pixel 3", "profileId": "custom-1", "expectedVersion": self.version()})
        self.assertEqual(st, 200, "assign must succeed")
        fam = self.family()[1]
        self.assertEqual(self.dev(fam, "Pixel 3")["profileId"], "custom-1")
        untouched = self.dev(fam, "Pixel 6")["targetRevision"]
        cur = self.prof(fam, "custom-1")["policy"]["revision"]
        v = self.version()
        st, _, _ = self.admin("/api/profile/publish", {"profileId": "custom-1", "expectedVersion": v, "policy": self.policy_at(cur, facebook="allow")})
        self.assertEqual(st, 200, "profile publish must succeed")
        fam = self.family()[1]
        self.assertEqual(self.prof(fam, "custom-1")["policy"]["revision"], cur + 1, "profile-local revision must increment independently")
        self.assertEqual((self.dev(fam, "Pixel 3")["targetRevision"], self.dev(fam, "Pixel 6")["targetRevision"]),
                         (fam["version"], untouched), "publish must advance only the assigned target")
        self.assertEqual((self.device("/v1/sync", {}, t1)[1]["policy"]["services"]["facebook"],
                          self.device("/v1/sync", {}, t2)[1]["policy"]["services"]["facebook"]),
                         ("allow", "limit"), "publishes must stay isolated per profile")
        v = self.version()
        st, _, _ = self.admin("/api/profile/restore", {"profileId": "custom-1", "expectedVersion": v, "revision": 1})
        self.assertEqual(st, 200, "restore must succeed")
        fam = self.family()[1]
        self.assertEqual(self.prof(fam, "custom-1")["policy"]["services"], self.prof(fam, "study")["policy"]["services"], "restore must bring back revision 1 settings")
        self.assertEqual(self.prof(fam, "custom-1")["policy"]["revision"], cur + 2, "restore must be a new higher profile-local revision")
        self.assertEqual((fam["version"], self.dev(fam, "Pixel 3")["targetRevision"]), (v + 1, v + 1), "restore must bump global version and assigned target")

    def test_schedule_validation_and_noop(self):
        window = {"kind": "study", "days": [1, 2, 3, 4, 5], "start": "08:00", "end": "17:00", "service": "facebook", "rule": "limit"}
        st, _, _ = self.admin("/api/schedule", {"profileId": "study", "windows": [window], "holidays": ["2027-01-01"], "expectedVersion": self.version()})
        self.assertEqual(st, 200, "valid schedule must be accepted")
        got = self.manage()[1]["schedules"]["study"]
        self.assertEqual((got["windows"], got["holidays"]), ([window], ["2027-01-01"]))
        st, _, _ = self.admin("/api/schedule", {"profileId": "study", "windows": [window], "holidays": ["2027-01-01"], "expectedVersion": self.version()})
        self.assertEqual(st, 409, "identical schedule must be a 409 no-op")
        for name, win in (("equal-endpoints", dict(window, end="08:00")), ("kind", dict(window, kind="nap")), ("empty-days", dict(window, days=[])), ("day-range", dict(window, days=[0, 8])), ("dup-days", dict(window, days=[1, 1])), ("service", dict(window, service="snapchat")), ("rule", dict(window, rule="deny")), ("time", dict(window, start="8:00", end="25:00"))):
            with self.subTest(name):
                st, _, _ = self.admin("/api/schedule", {"profileId": "study", "windows": [win], "holidays": [], "expectedVersion": self.version()})
                self.assertTrue(400 <= st < 500, "invalid window %r" % name)
        before = self.manage()[1]["schedules"]["study"]; v = self.version()
        many = ["2027-%02d-%02d" % (m, d) for m in (1, 2, 3) for d in range(1, 29)]
        for name, payload in (("many-windows", {"windows": [dict(window) for _ in range(33)], "holidays": []}), ("many-holidays", {"windows": [], "holidays": many}), ("bad-holiday", {"windows": [], "holidays": ["2027-1-1"]}), ("dup-holiday", {"windows": [], "holidays": ["2027-01-01", "2027-01-01"]})):
            with self.subTest(name):
                st, _, _ = self.admin("/api/schedule", dict(payload, profileId="study", expectedVersion=self.version()))
                self.assertTrue(400 <= st < 500, "invalid schedule %r" % name)
        self.assertEqual(self.version(), v, "rejections must not advance version")
        self.assertEqual(self.manage()[1]["schedules"]["study"], before)

    def test_schedule_persists_across_service_restart(self):
        windows = [{"kind": "bedtime", "days": [6, 7], "start": "22:00", "end": "06:00", "service": "all", "rule": "block"}]
        st, _, _ = self.admin("/api/schedule", {"profileId": "weekend", "windows": windows, "holidays": ["2027-12-25"], "expectedVersion": self.version()})
        self.assertEqual(st, 200)
        token = self.pair_label("iPad Air", "ios")
        self.server.stop()
        self.server = LabServer(Path(self.tmp.name) / "family.db"); self.server.start()
        m = self.manage()[1]
        self.assertEqual(m["schedules"]["weekend"]["windows"], windows, "windows must survive a restart")
        self.assertEqual(m["schedules"]["weekend"]["holidays"], ["2027-12-25"])
        fam = self.family()[1]
        self.assertTrue(fam["persistent"]); self.assertEqual([d["label"] for d in fam["devices"]], ["iPad Air"])
        self.assertEqual(self.device("/v1/sync", {}, token)[0], 200)

    def test_exception_add_replace_cancel_and_validation(self):
        self.pair_label("Pixel 3", "android")
        st, _, _ = self.admin("/api/exception", {"label": "Pixel 3", "service": "facebook", "minutes": 30, "expectedVersion": self.version()})
        self.assertEqual(st, 200, "exception must succeed")
        m = self.manage()[1]; self.assertEqual(len(m["exceptions"]), 1)
        e = m["exceptions"][0]
        self.assertEqual((e["label"], e["service"], e["source"]), ("Pixel 3", "facebook", "admin"))
        self.assertTrue(isinstance(e["id"], str), "exception id must be a string"); self.assertTrue(str(e["expiresAt"]).endswith("Z"))
        self.assertEqual(self.eff_services(m["effective"].get("Pixel 3")).get("facebook"), "allow", "active exception must allow the service")
        st, _, _ = self.admin("/api/exception", {"label": "Pixel 3", "service": "facebook", "minutes": 45, "expectedVersion": self.version()})
        self.assertEqual(st, 200, "same-service exception must succeed")
        self.assertEqual(len(self.manage()[1]["exceptions"]), 1, "same label/service must replace, not stack")
        st, _, _ = self.admin("/api/exception/cancel", {"id": self.manage()[1]["exceptions"][0]["id"], "expectedVersion": self.version()})
        self.assertEqual(st, 200, "cancel must succeed"); self.assertEqual(len(self.manage()[1]["exceptions"]), 0)
        st, _, _ = self.admin("/api/exception/cancel", {"id": "no-such", "expectedVersion": self.version()}); self.assertEqual(st, 404, "cancel unknown id must 404")
        st, _, _ = self.admin("/api/exception", {"label": "Pixel 3", "service": "tiktok", "minutes": 5, "expectedVersion": self.version() - 1})
        self.assertEqual(st, 409, "stale exception must conflict")
        for name, payload in (("zero", {"minutes": 0}), ("over", {"minutes": 121}), ("all", {"service": "all"}), ("unknown-label", {"label": "No Such"})):
            with self.subTest(name):
                body = {"label": "Pixel 3", "service": "tiktok"}; body.update(payload)
                st, _, _ = self.admin("/api/exception", dict(body, expectedVersion=self.version()))
                self.assertTrue(400 <= st < 500, "invalid exception %r" % name)

    def test_request_decide_stale_and_unpair_cleanup(self):
        token = self.pair_label("iPhone SE", "ios")
        st, body, _ = self.device("/v1/request", {"service": "youtube", "minutes": 15}, token)
        self.assertEqual((st, body.get("ok"), body.get("status")), (200, True, "pending"))
        pend = [r for r in self.manage()[1]["requests"] if r["status"] == "pending"]; self.assertEqual(len(pend), 1)
        rid = pend[0]["id"]
        self.assertEqual((pend[0]["label"], pend[0]["service"], pend[0]["minutes"], pend[0]["decidedAt"]), ("iPhone SE", "youtube", 15, None))
        self.assertTrue(str(pend[0]["createdAt"]).endswith("Z"))
        st, _, _ = self.device("/v1/request", {"service": "youtube", "minutes": 15}, token); self.assertEqual(st, 409, "duplicate pending request must conflict")
        st, _, _ = self.device("/v1/request", {"service": "zalo", "minutes": 15, "label": "Pixel 3"}, token); self.assertTrue(400 <= st < 500, "device-supplied label must be rejected")
        v = self.version()
        st, _, _ = self.admin("/api/request/decide", {"id": rid, "decision": "approve", "expectedVersion": v - 1}); self.assertEqual(st, 409, "stale decide must conflict")
        st, _, _ = self.admin("/api/request/decide", {"id": "no-such", "decision": "approve", "expectedVersion": v}); self.assertEqual(st, 404, "unknown request must 404")
        st, _, _ = self.admin("/api/request/decide", {"id": rid, "decision": "approve", "expectedVersion": v}); self.assertEqual(st, 200, "approve must succeed")
        m = self.manage()[1]; rec = next(r for r in m["requests"] if r["id"] == rid)
        self.assertEqual((rec["status"], str(rec["decidedAt"]).endswith("Z")), ("approved", True))
        self.assertEqual(self.eff_services(m["effective"].get("iPhone SE")).get("youtube"), "allow", "approved request must allow the service")
        st, _, _ = self.admin("/api/request/decide", {"id": rid, "decision": "deny", "expectedVersion": self.version()}); self.assertTrue(400 <= st < 500, "only pending requests are decidable")
        st, _, _ = self.device("/v1/request", {"service": "facebook", "minutes": 15}, token); self.assertEqual(st, 200)
        rid2 = [r for r in self.manage()[1]["requests"] if r["status"] == "pending"][0]["id"]
        st, _, _ = self.admin("/api/request/decide", {"id": rid2, "decision": "deny", "expectedVersion": self.version()}); self.assertEqual(st, 200, "deny must succeed")
        m = self.manage()[1]
        self.assertEqual(next(r for r in m["requests"] if r["id"] == rid2)["status"], "denied")
        self.assertEqual(self.eff_services(m["effective"].get("iPhone SE")).get("facebook"), "limit", "deny must not alter policy")
        self.assertEqual([e["service"] for e in m["exceptions"]], ["youtube"], "deny must not create an exception")
        st, _, _ = self.device("/v1/request", {"service": "tiktok", "minutes": 15}, token); self.assertEqual(st, 200)
        st, _, _ = self.admin("/api/exception", {"label": "iPhone SE", "service": "zalo", "minutes": 30, "expectedVersion": self.version()}); self.assertEqual(st, 200)
        st, _, _ = self.device("/v1/unpair", {}, token); self.assertEqual(st, 200, "unpair must succeed")
        m = self.manage()[1]
        self.assertFalse([r for r in m["requests"] if r["label"] == "iPhone SE" and r["status"] == "pending"], "unpair must cancel pending requests")
        self.assertTrue([r for r in m["requests"] if r["label"] == "iPhone SE" and r["status"] == "cancelled"], "cancellations must be recorded")
        self.assertEqual([e for e in m["exceptions"] if e["label"] == "iPhone SE"], [], "unpair must close exceptions")
        token2 = self.pair_label("iPhone SE", "ios")
        self.assertEqual([e for e in self.manage()[1]["exceptions"] if e["label"] == "iPhone SE"], [], "no inheritance on re-pair")
        self.assertEqual((self.device("/v1/sync", {}, token2)[0], self.device("/v1/sync", {}, token)[0]), (200, 401))

    def test_audit_and_no_credentials_in_state(self):
        st, fam, raw = self.family(); self.assertEqual(st, 200)
        self.assertEqual((fam["version"], fam["devices"], fam["persistent"], [p["id"] for p in fam["profiles"]]), (1, [], True, ["home", "study", "weekend"]))
        self.assertFalse(b'"code"' in raw, "state must not expose invite codes")
        st, m, raw = self.manage(); self.assertEqual(st, 200)
        for key in ("version", "profiles", "devices", "timezone", "now", "schedules", "effective", "exceptions", "requests", "audit"):
            self.assertTrue(key in m, "manage must be a family superset")
        self.assertEqual(m["timezone"], "Asia/Ho_Chi_Minh"); self.assertTrue(str(m["now"]).endswith("Z"))
        self.assertEqual((m["effective"], m["exceptions"], m["requests"]), ({}, [], []))
        self.pair_label("iPad Pro", "ios")
        self.assertEqual(self.admin("/api/profile/create", {"name": "Audit Check", "copyFrom": "home", "expectedVersion": self.version()})[0], 200)
        self.assertEqual(self.admin("/api/assign", {"label": "iPad Pro", "profileId": "custom-1", "expectedVersion": self.version()})[0], 200)
        cur = self.prof(self.family()[1], "custom-1")["policy"]["revision"]
        self.assertEqual(self.admin("/api/profile/publish", {"profileId": "custom-1", "expectedVersion": self.version(), "policy": self.policy_at(cur, instagram="block")})[0], 200)
        self.assertEqual(self.admin("/api/exception", {"label": "iPad Pro", "service": "tiktok", "minutes": 15, "expectedVersion": self.version()})[0], 200)
        st, m, raw = self.manage(); self.assertEqual(st, 200)
        audit = m["audit"]; self.assertTrue(isinstance(audit, list), "audit must be a list")
        self.assertGreaterEqual(len(audit), 4, "mutations must be recorded"); self.assertLessEqual(len(audit), 200, "audit must stay bounded")
        stamps = []
        for e in audit:
            self.assertEqual(set(e), {"id", "at", "action", "label", "profileId", "detail"})
            for k in ("id", "at", "action", "detail"):
                self.assertTrue(isinstance(e[k], str), "audit fields must be strings")
            for k in ("label", "profileId"):
                self.assertTrue(e[k] is None or isinstance(e[k], str))
            stamps.append(e["at"])
        self.assertEqual(stamps, sorted(stamps, reverse=True), "audit must be newest-first")
        db = Path(self.server.db_path).read_bytes()
        for secret in self.secrets:
            self.assertFalse(secret.encode() in db, "DB must store digests only")
            for path in ("/api/family", "/api/manage"):
                st, _, raw = self.get(path); self.assertEqual(st, 200)
                self.assertFalse(secret.encode() in raw, "state must not carry credentials")
                self.assertFalse(b'"code"' in raw)


if __name__ == "__main__":
    unittest.main(verbosity=2)
