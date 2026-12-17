#!/usr/bin/env python3
"""Offline database maintenance tests using synthetic temporary state only."""
import copy
import fcntl
import hashlib
import itertools
import json
import os
import sqlite3
import stat
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))
from coordinator import Coordinator, reference  # noqa: E402
from store import SCHEMA_VERSION  # noqa: E402

DATABASE = BACKEND / "database.py"
NOW = datetime(2026, 12, 18, 15, 30, tzinfo=timezone.utc)


def dump_db(path):
    conn = sqlite3.connect("file:" + str(path) + "?mode=ro", uri=True)
    try:
        result = {}
        for table in ("meta", "profiles", "history", "devices"):
            rows = conn.execute("SELECT * FROM " + table).fetchall()
            result[table] = sorted(rows, key=repr)
        return result
    finally:
        conn.close()


class DatabaseCliTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        # Resolve the OS-provided temp root before creating fixtures. On macOS
        # it can include a system symlink; user-supplied links remain rejected.
        self.dir = Path(temp.name).resolve(strict=True)
        os.chmod(self.dir, 0o700)
        self.db = self.dir / "family.sqlite"
        self.policy = reference.load_policy(
            ROOT / "shared" / "contract" / "family-policy.json"
        )
        tokens = itertools.count(1)
        codes = itertools.count(100001)
        coord = Coordinator(
            self.policy,
            wall_clock=lambda: NOW,
            code_factory=lambda: f"{next(codes):06d}",
            token_factory=lambda: f"synthetic-token-secret-{next(tokens):04d}-abcdefghij",
            db_path=self.db,
        )
        try:
            code = coord.invite("Pixel 3", "android")["code"]
            self.token = coord.pair(code, "android")["token"]
            home = next(
                item for item in coord.family()["profiles"] if item["id"] == "home"
            )["policy"]
            edited = copy.deepcopy(home)
            edited["services"]["facebook"] = "allow"
            coord.publish_profile("home", 1, edited)
            coord.ack(self.token, 2)
            coord.assign("Pixel 3", "study", 2)
            second_code = coord.invite("iPhone 16", "ios")["code"]
            second_token = coord.pair(second_code, "ios")["token"]
            coord.request(second_token, "facebook", 15)
        finally:
            coord.close()
        self.source_bytes = self.db.read_bytes()
        self.source_hash = hashlib.sha256(self.source_bytes).hexdigest()
        self.source_dump = dump_db(self.db)

    def cli(self, *args):
        return subprocess.run(
            [sys.executable, "-B", str(DATABASE), *[str(item) for item in args]],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            timeout=30,
        )

    def assert_source_unchanged(self):
        self.assertEqual(self.db.read_bytes(), self.source_bytes)
        self.assertEqual(hashlib.sha256(self.db.read_bytes()).hexdigest(), self.source_hash)

    def copy_source(self, name):
        target = self.dir / name
        target.write_bytes(self.source_bytes)
        os.chmod(target, 0o600)
        return target

    def test_verify_reports_nonsecret_summary_without_mutation(self):
        before_entries = sorted(item.name for item in self.dir.iterdir())
        result = self.cli("verify", self.db)
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["ok"], True)
        self.assertEqual(payload["mode"], "verify")
        self.assertEqual(payload["schemaVersion"], SCHEMA_VERSION)
        self.assertEqual(payload["profiles"], 3)
        self.assertEqual(payload["devices"], 2)
        self.assertGreaterEqual(payload["history"], 4)
        for secret in (
            self.token,
            hashlib.sha256(self.token.encode()).hexdigest(),
            "synthetic-token-secret",
            str(self.dir),
        ):
            self.assertNotIn(secret, result.stdout + result.stderr)
        self.assert_source_unchanged()
        self.assertEqual(sorted(item.name for item in self.dir.iterdir()), before_entries)

    def test_backup_and_restore_make_fresh_private_consistent_copies(self):
        for mode, name in (("backup", "backup.sqlite"), ("restore", "restore.sqlite")):
            with self.subTest(mode=mode):
                before = sorted(item.name for item in self.dir.iterdir())
                output = self.dir / name
                result = self.cli(mode, self.db, output)
                self.assertEqual(result.returncode, 0, result.stderr)
                payload = json.loads(result.stdout)
                self.assertEqual((payload["ok"], payload["mode"]), (True, mode))
                self.assertTrue(output.is_file())
                self.assertEqual(stat.S_IMODE(output.stat().st_mode), 0o600)
                self.assertFalse(Path(str(output) + ".lock").exists())
                self.assertEqual(dump_db(output), self.source_dump)
                self.assert_source_unchanged()
                self.assertEqual(
                    sorted(item.name for item in self.dir.iterdir()),
                    sorted(before + [name]),
                )
                check = self.cli("verify", output)
                self.assertEqual(check.returncode, 0, check.stderr)

    def test_requires_explicit_fresh_distinct_output(self):
        output = self.dir / "extra.sqlite"
        self.assertNotEqual(self.cli("verify", self.db, output).returncode, 0)
        self.assertFalse(output.exists())
        for mode in ("backup", "restore", "upgrade"):
            self.assertNotEqual(self.cli(mode, self.db).returncode, 0)
            self.assertFalse(output.exists())
        self.assertNotEqual(self.cli("backup", self.db, self.db).returncode, 0)
        self.assert_source_unchanged()
        existing = self.dir / "existing.sqlite"
        existing.write_bytes(b"keep-me")
        os.chmod(existing, 0o600)
        result = self.cli("backup", self.db, existing)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(existing.read_bytes(), b"keep-me")

    def test_refuses_symlinks_and_nonprivate_source(self):
        link_source = self.dir / "link.sqlite"
        os.symlink(self.db, link_source)
        self.assertNotEqual(self.cli("verify", link_source).returncode, 0)
        self.assertNotEqual(self.cli("backup", link_source, self.dir / "a.sqlite").returncode, 0)
        self.assertFalse((self.dir / "a.sqlite").exists())

        target = self.dir / "target.sqlite"
        link_output = self.dir / "out-link.sqlite"
        os.symlink(target, link_output)
        self.assertNotEqual(self.cli("backup", self.db, link_output).returncode, 0)
        self.assertFalse(target.exists())

        alias = self.dir / "alias"
        os.symlink(self.dir, alias)
        self.assertNotEqual(self.cli("backup", self.db, alias / "b.sqlite").returncode, 0)
        self.assertFalse((self.dir / "b.sqlite").exists())

        os.chmod(self.db, 0o644)
        try:
            result = self.cli("backup", self.db, self.dir / "c.sqlite")
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse((self.dir / "c.sqlite").exists())
        finally:
            os.chmod(self.db, 0o600)
        self.assert_source_unchanged()

    def test_fails_closed_when_writer_lock_is_active(self):
        lock_path = Path(str(self.db) + ".lock")
        self.assertTrue(lock_path.exists())
        fd = os.open(lock_path, os.O_RDWR)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            for mode in ("verify", "backup", "restore", "upgrade"):
                output = self.dir / (mode + ".sqlite")
                args = (mode, self.db) if mode == "verify" else (mode, self.db, output)
                result = self.cli(*args)
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn(self.token, result.stdout + result.stderr)
                self.assertFalse(output.exists())
                self.assertIn("active writer lock", result.stderr)
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
            os.close(fd)
        result = self.cli("backup", self.db, self.dir / "unlocked.sqlite")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_corrupt_and_semantically_invalid_sources_fail_without_output(self):
        garbage = self.dir / "garbage.sqlite"
        garbage.write_bytes(b"not a sqlite database")
        os.chmod(garbage, 0o600)
        output = self.dir / "garbage-out.sqlite"
        self.assertNotEqual(self.cli("verify", garbage).returncode, 0)
        self.assertNotEqual(self.cli("backup", garbage, output).returncode, 0)
        self.assertFalse(output.exists())
        self.assertEqual(garbage.read_bytes(), b"not a sqlite database")

        broken = self.copy_source("broken.sqlite")
        conn = sqlite3.connect(broken)
        try:
            conn.execute("UPDATE meta SET value=? WHERE key=?", ("0", "version"))
            conn.commit()
        finally:
            conn.close()
        before = broken.read_bytes()
        output = self.dir / "broken-out.sqlite"
        result = self.cli("upgrade", broken, output)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(output.exists())
        self.assertEqual(broken.read_bytes(), before)

    def test_upgrade_materializes_prior_supported_defaults(self):
        old = self.copy_source("old-no-management.sqlite")
        conn = sqlite3.connect(old)
        try:
            conn.execute("DELETE FROM meta WHERE key=?", ("management",))
            conn.commit()
        finally:
            conn.close()
        os.chmod(old, 0o600)
        before = old.read_bytes()
        output = self.dir / "upgraded.sqlite"
        result = self.cli("upgrade", old, output)
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual((payload["ok"], payload["mode"]), (True, "upgrade"))
        self.assertEqual(old.read_bytes(), before)
        self.assertEqual(dump_db(old)["profiles"], dump_db(output)["profiles"])
        self.assertEqual(dump_db(old)["history"], dump_db(output)["history"])
        self.assertEqual(dump_db(old)["devices"], dump_db(output)["devices"])
        conn = sqlite3.connect("file:" + str(output) + "?mode=ro", uri=True)
        try:
            meta = dict(conn.execute("SELECT key, value FROM meta").fetchall())
            devices = conn.execute(
                "SELECT label FROM devices WHERE status != 'revoked'"
            ).fetchall()
        finally:
            conn.close()
        self.assertEqual(meta["schema_version"], SCHEMA_VERSION)
        management = json.loads(meta["management"])
        self.assertEqual(
            set(management),
            {"schedules", "exceptions", "requests", "audit", "effective", "pairings"},
        )
        profiles = {row[0] for row in dump_db(output)["profiles"]}
        self.assertEqual(set(management["schedules"]), profiles)
        self.assertEqual(set(management["pairings"]), {row[0] for row in devices})
        self.assertEqual(self.cli("verify", output).returncode, 0)

    def test_upgrade_persists_pairing_scopes_for_old_management(self):
        old = self.copy_source("old-no-pairings.sqlite")
        conn = sqlite3.connect(old)
        try:
            raw = conn.execute(
                "SELECT value FROM meta WHERE key=?", ("management",)
            ).fetchone()[0]
            management = json.loads(raw)
            del management["pairings"]
            conn.execute(
                "UPDATE meta SET value=? WHERE key=?",
                (json.dumps(management), "management"),
            )
            conn.commit()
            active = {
                row[0]
                for row in conn.execute(
                    "SELECT label FROM devices WHERE status != 'revoked'"
                ).fetchall()
            }
        finally:
            conn.close()
        os.chmod(old, 0o600)
        before = old.read_bytes()
        output = self.dir / "upgraded-pairings.sqlite"
        result = self.cli("upgrade", old, output)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(old.read_bytes(), before)
        conn = sqlite3.connect("file:" + str(output) + "?mode=ro", uri=True)
        try:
            raw = conn.execute(
                "SELECT value FROM meta WHERE key=?", ("management",)
            ).fetchone()[0]
        finally:
            conn.close()
        upgraded = json.loads(raw)
        original = json.loads(
            dict(dump_db(self.db)["meta"])["management"]
        )
        for key in ("schedules", "exceptions", "requests", "audit", "effective"):
            self.assertEqual(upgraded[key], original[key])
        self.assertEqual(set(upgraded["pairings"]), active)
        self.assertTrue(all(upgraded["pairings"][label] for label in active))
        self.assertEqual(len(set(upgraded["pairings"].values())), len(active))
        self.assertNotIn(self.token, result.stdout + result.stderr)
        self.assertEqual(self.cli("verify", output).returncode, 0)


if __name__ == "__main__":
    unittest.main()
