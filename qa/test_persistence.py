#!/usr/bin/env python3
"""In-process persistence/restart tests for the coordinator (stdlib only)."""
import copy, hashlib, itertools, sqlite3, sys, tempfile, unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock
SERVER = Path(__file__).resolve().parent.parent / "backend"
if str(SERVER) not in sys.path:
    sys.path.insert(0, str(SERVER))
from coordinator import Coordinator, CoordinatorError, LABEL_PLATFORMS, reference  # noqa: E402
from store import StorageError  # noqa: E402
POLICY = reference.load_policy(SERVER.parent / "shared" / "contract" / "family-policy.json")
CODES, TOKENS = itertools.count(100001), itertools.count(1)
class Clock:
    def __init__(self): self.now = 1700000000.0
    def __call__(self): return self.now
def make(db, clock=None):
    clock = clock or Clock()
    return Coordinator(POLICY, clock=clock, wall_clock=clock,
        code_factory=lambda: f"{next(CODES):06d}",
        token_factory=lambda: f"synthetic-test-token-{next(TOKENS):04d}-abcdefghij", db_path=db)
def pair(c, label="Pixel 3"):
    pf = LABEL_PLATFORMS[label]
    return c.pair(c.invite(label, pf)["code"], pf)["token"]
def prof(state, pid): return next(p for p in state["profiles"] if p["id"] == pid)
def dev(state, label): return next(d for d in state["devices"] if d["label"] == label)
def edited(policy, **services):
    out = copy.deepcopy(policy); out["services"].update(services); return out
def expect(test, status, fn):
    with test.assertRaises(CoordinatorError) as ctx: fn()
    test.assertEqual(ctx.exception.status, status)
class R7Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.db = str(Path(self.tmp.name) / "family.db")
    def test_persistence_reload_digest_only_and_last_sync(self):
        clock = Clock(); c = make(self.db, clock); token = pair(c)
        self.assertIsNone(dev(c.family(), "Pixel 3")["lastSyncAt"])
        c.publish_profile("home", 1, edited(prof(c.family(), "home")["policy"], facebook="allow"))
        c.ack(token, 2); first = dev(c.family(), "Pixel 3")["lastSyncAt"]
        self.assertTrue(first.endswith("Z")); clock.now += 5; self.assertEqual(c.ack(token, 2), {"ok": True})
        self.assertNotEqual(dev(c.family(), "Pixel 3")["lastSyncAt"], first)
        last = dev(c.family(), "Pixel 3")["lastSyncAt"]
        c.assign("Pixel 3", "study", 2); c.close()
        conn = sqlite3.connect(self.db)
        try:
            digest = conn.execute("SELECT token_digest FROM devices WHERE label=?", ("Pixel 3",)).fetchone()[0]
            dump = "\n".join(str(r) for t in ("meta", "profiles", "history", "devices")
                             for r in conn.execute(f"SELECT * FROM {t}"))
        finally: conn.close()
        self.assertEqual(digest, hashlib.sha256(token.encode()).hexdigest())
        self.assertNotIn(token, dump); self.assertNotIn(token.encode(), Path(self.db).read_bytes())
        c2 = make(self.db, clock); state = c2.family(); self.assertTrue(state["persistent"])
        self.assertEqual(state["version"], 3)
        self.assertEqual(prof(state, "home")["policy"]["services"]["facebook"], "allow")
        d = dev(state, "Pixel 3")
        self.assertEqual((d["profileId"], d["targetRevision"], d["lastRevision"], d["status"], d["lastSyncAt"]),
                         ("study", 3, 2, "pending", last))
        self.assertEqual(c2.sync(token)["policy"]["revision"], 3); c2.close()
    def test_lost_invites_revoke_after_restart_and_repair_resets_home(self):
        c = make(self.db); code = c.invite("Pixel 6", "android")["code"]; c.close()
        c2 = make(self.db); expect(self, 400, lambda: c2.pair(code, "android"))
        token = pair(c2); c2.ack(token, 1); c2.revoke("Pixel 3"); c2.close()
        c3 = make(self.db)
        self.assertEqual(dev(c3.family(), "Pixel 3")["status"], "revoked")
        for call in (lambda: c3.sync(token), lambda: c3.ack(token, 1), lambda: c3.unpair(token)):
            expect(self, 401, call)
        new_token = pair(c3); d = dev(c3.family(), "Pixel 3")
        self.assertEqual((d["profileId"], d["lastRevision"], d["status"], d["lastSyncAt"], d["targetRevision"]),
                         ("home", 0, "pending", None, 1))
        self.assertNotEqual(new_token, token); expect(self, 401, lambda: c3.sync(token)); c3.close()
    def test_assignment_isolation_and_stale_ack(self):
        c = make(self.db); t1, t2 = pair(c, "Pixel 3"), pair(c, "Pixel 6")
        hist = [(p["id"], len(p["history"])) for p in c.family()["profiles"]]
        c.assign("Pixel 3", "study", 1)
        self.assertEqual([(p["id"], len(p["history"])) for p in c.family()["profiles"]], hist)
        self.assertEqual((dev(c.family(), "Pixel 3")["profileId"], dev(c.family(), "Pixel 3")["targetRevision"]), ("study", 2))
        self.assertEqual((dev(c.family(), "Pixel 6")["profileId"], dev(c.family(), "Pixel 6")["targetRevision"]), ("home", 1))
        expect(self, 409, lambda: c.ack(t1, 1))
        study = prof(c.family(), "study")["policy"]; before_home = copy.deepcopy(prof(c.family(), "home"))
        c.publish_profile("study", 2, edited(study, facebook="allow"))
        self.assertEqual(c.family()["version"], 3)
        self.assertEqual((dev(c.family(), "Pixel 3")["targetRevision"], dev(c.family(), "Pixel 6")["targetRevision"]), (3, 1))
        self.assertEqual(prof(c.family(), "home"), before_home)
        expect(self, 409, lambda: c.ack(t1, 2)); self.assertEqual(c.ack(t1, 3), {"ok": True})
        expect(self, 409, lambda: c.ack(t2, 2)); self.assertEqual(dev(c.family(), "Pixel 6")["lastRevision"], 0)
        c.close()
    def test_profile_history_restore_and_conflicts(self):
        c = make(self.db); base = prof(c.family(), "study")["policy"]
        c.publish_profile("study", 1, edited(base, facebook="allow"))
        c.publish_profile("study", 2, edited(prof(c.family(), "study")["policy"], instagram="limit"))
        state = c.restore_profile("study", 3, 1); p = prof(state, "study"); h = p["history"]
        self.assertEqual((state["version"], p["policy"]["revision"], p["policy"]["services"]), (4, 4, base["services"]))
        self.assertEqual([e["action"] for e in h], ["restore", "publish", "publish", "initial"])
        self.assertEqual([e["restoredFrom"] for e in h], [1, None, None, None])
        self.assertEqual([e["revision"] for e in h], [4, 3, 2, 1])
        for args, status in ((("study", 4, 1), 409), (("study", 4, 4), 409), (("study", 3, 1), 409),
                             (("study", 4, 99), 404), (("other", 4, 1), 400), (("study", 4, True), 400),
                             (("study", 4, 0), 400)):
            expect(self, status, lambda a=args: c.restore_profile(*a))
        mismatch = copy.deepcopy(p["policy"]); mismatch["revision"] = 3
        expect(self, 400, lambda: c.publish_profile("study", 4, mismatch))
        expect(self, 409, lambda: c.publish_profile("study", 4, copy.deepcopy(p["policy"])))
        self.assertEqual(c.restore_profile("study", 4, 3)["version"], 5); c.close()
    def test_malformed_inputs_leave_state_untouched(self):
        c = make(self.db); snapshot = c.family()
        for value in (True, False, 1.0, "1", None):
            for call in (lambda v=value: c.assign("Pixel 3", "study", v),
                         lambda v=value: c.publish_profile("study", v, prof(snapshot, "study")["policy"]),
                         lambda v=value: c.restore_profile("study", v, 1)):
                expect(self, 400, call)
        for call in (lambda: c.assign("Unknown", "study", 1), lambda: c.assign("Pixel 3", "bogus", 1),
                     lambda: c.invite("Pixel 3", "ios"), lambda: c.publish_profile("home", 1, None),
                     lambda: c.publish_profile("home", 1, []), lambda: c.publish_profile("home", 1, {"revision": 1}),
                     lambda: c.publish_profile("home", 1, dict(prof(snapshot, "home")["policy"], startHour=99)),
                     lambda: c.pair("12345", "android"), lambda: c.pair(123456, "android"), lambda: c.pair("123456", None)):
            expect(self, 400, call)
        self.assertEqual(c.family(), snapshot); c.close()
    def test_concurrent_ack_and_publish_conflicts(self):
        c = make(self.db); token = pair(c)
        with ThreadPoolExecutor(max_workers=6) as pool:
            self.assertTrue(all(r == {"ok": True} for r in pool.map(lambda _: c.ack(token, 1), range(12))))
        d = dev(c.family(), "Pixel 3"); self.assertEqual((d["lastRevision"], d["status"]), (1, "synced"))
        base = prof(c.family(), "study")["policy"]
        policies = [edited(base, facebook="allow") for _ in range(6)]
        def publish(pol):
            try: return ("ok", c.publish_profile("study", 1, pol)["version"])
            except CoordinatorError as exc: return ("err", exc.status)
        with ThreadPoolExecutor(max_workers=6) as pool: outcomes = list(pool.map(publish, policies))
        self.assertEqual([k for k, _ in outcomes].count("ok"), 1)
        self.assertEqual([v for k, v in outcomes if k == "err"], [409] * 5)
        self.assertEqual((c.family()["version"], len(prof(c.family(), "study")["history"])), (2, 2)); c.close()
    def test_save_failure_rolls_back_operations_and_db(self):
        c = make(self.db); token = pair(c); invite = c.invite("Pixel 6", "android")["code"]
        with mock.patch.object(c._store, "save", side_effect=StorageError("storage write failed")):
            for call in (lambda: c.publish_profile("home", 1, edited(prof(c.family(), "home")["policy"], facebook="allow")),
                         lambda: c.assign("Pixel 3", "study", 1), lambda: c.pair(invite, "android")):
                expect(self, 500, call)
                self.assertEqual((c.family()["version"], len(c.family()["devices"]), dev(c.family(), "Pixel 3")["profileId"]),
                                 (1, 1, "home"))
        token2 = c.pair(invite, "android")["token"]; c.close()
        c2 = make(self.db)
        self.assertEqual((c2.family()["version"], len(c2.family()["devices"])), (1, 2))
        self.assertEqual(c2.sync(token)["policy"]["revision"], 1); self.assertEqual(c2.sync(token2)["policy"]["revision"], 1); c2.close()
    def test_ack_failure_atomicity_and_persistence(self):
        clock = Clock(); c = make(self.db, clock); token = pair(c)
        with mock.patch.object(c._store, "update_ack", side_effect=StorageError("storage write failed")):
            expect(self, 500, lambda: c.ack(token, 1))
            self.assertEqual((dev(c.family(), "Pixel 3")["lastRevision"], dev(c.family(), "Pixel 3")["status"],
                              dev(c.family(), "Pixel 3")["lastSyncAt"]), (0, "pending", None))
        c.close(); c2 = make(self.db, clock)
        self.assertEqual((dev(c2.family(), "Pixel 3")["lastRevision"], dev(c2.family(), "Pixel 3")["status"],
                          dev(c2.family(), "Pixel 3")["lastSyncAt"]), (0, "pending", None))
        self.assertEqual(c2.ack(token, 1), {"ok": True}); c2.close(); c3 = make(self.db, clock)
        d = dev(c3.family(), "Pixel 3")
        self.assertEqual((d["lastRevision"], d["status"]), (1, "synced")); self.assertTrue(d["lastSyncAt"].endswith("Z")); c3.close()
    def test_corrupt_database_fails_without_reset(self):
        garbage = Path(self.tmp.name) / "garbage.db"; garbage.write_bytes(b"not a sqlite database at all")
        expect(self, 500, lambda: make(garbage))
        self.assertEqual(garbage.read_bytes(), b"not a sqlite database at all")
        schema = Path(self.tmp.name) / "schema.db"; conn = sqlite3.connect(schema)
        conn.execute("CREATE TABLE meta (key TEXT, value TEXT)"); conn.commit(); conn.close()
        expect(self, 500, lambda: make(schema))
        c = make(self.db); pair(c); c.close()
        conn = sqlite3.connect(self.db); conn.execute("UPDATE meta SET value=? WHERE key=?", ("0", "version"))
        conn.commit(); conn.close(); size = Path(self.db).stat().st_size
        with self.assertRaises(CoordinatorError) as ctx: make(self.db)
        self.assertEqual((ctx.exception.status, ctx.exception.message), (500, "corrupted database"))
        self.assertGreaterEqual(Path(self.db).stat().st_size, size)
        check = sqlite3.connect(self.db)
        try: self.assertEqual(check.execute("SELECT value FROM meta WHERE key=?", ("version",)).fetchone()[0], "0")
        finally: check.close()
if __name__ == "__main__": unittest.main()
