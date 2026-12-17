#!/usr/bin/env python3
"""Small atomic SQLite store for the Family Console synthetic lab.

Only synthetic profile policies, version history, device labels/assignments,
last successful ACK metadata and nonreversible SHA-256 token digests are
persisted. Invite codes, raw tokens and activity records are never stored.
An optional opaque management JSON object supplied by the coordinator is
persisted as-is in the meta table; it must never carry raw token or code
fields.
"""
from __future__ import annotations

import errno
import fcntl
import json
import os
import re
import sqlite3
from pathlib import Path

SCHEMA_VERSION = "1"
PROFILE_ORDER = ("home", "study", "weekend")
PROFILE_NAMES = {"home": "Home", "study": "Study", "weekend": "Weekend"}
MAX_PROFILES = 12
CUSTOM_ID_RE = re.compile(r"^custom-[1-9][0-9]*$")
SECRET_FIELD_NAMES = frozenset(
    {
        "token",
        "tokens",
        "rawToken",
        "code",
        "codes",
        "inviteCode",
        "pairingCode",
        "pin",
        "secret",
        "password",
    }
)

SCHEMA_STATEMENTS = (
    "CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS profiles (id TEXT PRIMARY KEY, name TEXT NOT NULL, position INTEGER NOT NULL)",
    "CREATE TABLE IF NOT EXISTS history (profile_id TEXT NOT NULL, revision INTEGER NOT NULL, "
    "action TEXT NOT NULL, restored_from INTEGER, created_at TEXT NOT NULL, policy TEXT NOT NULL, "
    "PRIMARY KEY (profile_id, revision))",
    "CREATE TABLE IF NOT EXISTS devices (label TEXT PRIMARY KEY, position INTEGER NOT NULL, "
    "platform TEXT NOT NULL, profile_id TEXT NOT NULL, target_revision INTEGER NOT NULL, "
    "last_revision INTEGER NOT NULL, status TEXT NOT NULL, last_sync_at TEXT, token_digest TEXT)",
)

EXPECTED_TABLES = {"meta", "profiles", "history", "devices"}
EXPECTED_COLUMNS = {
    "meta": {"key", "value"},
    "profiles": {"id", "name", "position"},
    "history": {"profile_id", "revision", "action", "restored_from", "created_at", "policy"},
    "devices": {
        "label",
        "position",
        "platform",
        "profile_id",
        "target_revision",
        "last_revision",
        "status",
        "last_sync_at",
        "token_digest",
    },
}


class StorageError(Exception):
    """Short, secret-free storage failure."""


def _is_int(value):
    return type(value) is int


def _finite(value, depth=0):
    """True when a decoded JSON value contains only finite numbers."""
    if depth > 64:
        return False
    if type(value) is float:
        return value == value and value not in (float("inf"), float("-inf"))
    if type(value) is dict:
        for item in value.values():
            if not _finite(item, depth + 1):
                return False
        return True
    if type(value) is list:
        for item in value:
            if not _finite(item, depth + 1):
                return False
        return True
    return True


def _has_secret_field(value, depth=0):
    """True when a management payload contains raw token/code-like field names."""
    if depth > 64:
        return True
    if type(value) is dict:
        for key, item in value.items():
            if type(key) is not str or key in SECRET_FIELD_NAMES:
                return True
            if _has_secret_field(item, depth + 1):
                return True
        return False
    if type(value) is list:
        for item in value:
            if _has_secret_field(item, depth + 1):
                return True
    return False


def _management_pairs(pairs):
    """Reject JSON objects with duplicate keys at any depth."""
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate management key")
        result[key] = value
    return result


class Store:
    def __init__(self, path):
        if not isinstance(path, (str, Path)) or not str(path):
            raise StorageError("invalid database path")
        self.path = str(path)
        self._fresh = False
        self._conn = None
        self._lock_fd = None
        self._new_file = not os.path.exists(self.path)
        self._lock_path = self.path + ".lock"
        try:
            lock_fd = os.open(self._lock_path, os.O_RDWR | os.O_CREAT, 0o600)
            self._lock_fd = lock_fd
            os.fchmod(lock_fd, 0o600)
            try:
                fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                if exc.errno in (errno.EAGAIN, errno.EACCES):
                    raise StorageError("database is locked") from exc
                raise
            conn = sqlite3.connect(self.path, timeout=5.0, isolation_level=None, check_same_thread=False)
            self._conn = conn
            self._ensure_private()
            conn.execute("PRAGMA busy_timeout = 5000")
            row = conn.execute("PRAGMA integrity_check").fetchone()
            if row is None or row[0] != "ok":
                raise StorageError("corrupted database")
            tables = [
                r[0]
                for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
                )
            ]
            if not tables:
                self._fresh = True
            else:
                self._verify_schema(tables)
        except StorageError:
            self._close()
            raise
        except sqlite3.Error as exc:
            self._close()
            raise StorageError("cannot open database") from exc
        except OSError as exc:
            self._close()
            raise StorageError("cannot open database") from exc
        except Exception:
            self._close()
            raise

    def _verify_schema(self, tables):
        if set(tables) != EXPECTED_TABLES:
            raise StorageError("corrupted database")
        conn = self._conn
        for table, expected in EXPECTED_COLUMNS.items():
            columns = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
            if columns != expected:
                raise StorageError("corrupted database")
        meta = dict(conn.execute("SELECT key, value FROM meta").fetchall())
        if meta.get("schema_version") != SCHEMA_VERSION:
            raise StorageError("corrupted database")
        raw_version = meta.get("version")
        if type(raw_version) is not str:
            raise StorageError("corrupted database")
        try:
            version = int(raw_version)
        except ValueError as exc:
            raise StorageError("corrupted database") from exc
        if str(version) != raw_version or version < 1:
            raise StorageError("corrupted database")

    def _ensure_private(self):
        if not self._new_file:
            return
        try:
            os.chmod(self.path, 0o600)
        except FileNotFoundError:
            return
        except OSError as exc:
            raise StorageError("cannot secure database") from exc
        self._new_file = False

    def _close(self):
        if self._conn is not None:
            try:
                self._conn.close()
            except Exception:
                pass
            self._conn = None
        if self._lock_fd is not None:
            fd = self._lock_fd
            self._lock_fd = None
            try:
                fcntl.flock(fd, fcntl.LOCK_UN)
            except OSError:
                pass
            try:
                os.close(fd)
            except OSError:
                pass

    def __del__(self):
        try:
            self._close()
        except Exception:
            pass

    def close(self):
        self._close()

    def load(self):
        """Return persisted state or None for a brand-new database."""
        if self._fresh:
            return None
        conn = self._conn
        if conn is None:
            raise StorageError("database is closed")
        try:
            meta = dict(conn.execute("SELECT key, value FROM meta").fetchall())
            if meta.get("schema_version") != SCHEMA_VERSION:
                raise StorageError("corrupted database")
            version = int(meta["version"])
            if version < 1:
                raise StorageError("corrupted database")
            profile_rows = conn.execute(
                "SELECT id, name, position FROM profiles ORDER BY position"
            ).fetchall()
            if len(profile_rows) > MAX_PROFILES:
                raise StorageError("corrupted database")
            if [row[0] for row in profile_rows[: len(PROFILE_ORDER)]] != list(PROFILE_ORDER):
                raise StorageError("corrupted database")
            profiles = {}
            for index, (pid, name, position) in enumerate(profile_rows):
                if not _is_int(position):
                    raise StorageError("corrupted database")
                if index < len(PROFILE_ORDER):
                    if PROFILE_NAMES.get(pid) != name:
                        raise StorageError("corrupted database")
                elif (
                    type(pid) is not str
                    or not CUSTOM_ID_RE.match(pid)
                    or type(name) is not str
                    or not name
                ):
                    raise StorageError("corrupted database")
                profiles[pid] = {"id": pid, "name": name, "policy": None, "history": []}
            history_rows = conn.execute(
                "SELECT profile_id, revision, action, restored_from, created_at, policy "
                "FROM history ORDER BY profile_id, revision DESC"
            ).fetchall()
            for pid, revision, action, restored_from, created_at, policy_text in history_rows:
                if pid not in profiles:
                    raise StorageError("corrupted database")
                if (
                    not _is_int(revision)
                    or revision < 1
                    or action not in ("initial", "publish", "restore")
                    or not (restored_from is None or _is_int(restored_from))
                    or type(created_at) is not str
                    or not created_at
                    or type(policy_text) is not str
                ):
                    raise StorageError("corrupted database")
                try:
                    policy = json.loads(policy_text)
                except Exception as exc:
                    raise StorageError("corrupted database") from exc
                if type(policy) is not dict:
                    raise StorageError("corrupted database")
                profiles[pid]["history"].append(
                    {
                        "revision": revision,
                        "action": action,
                        "restoredFrom": restored_from,
                        "createdAt": created_at,
                        "policy": policy,
                    }
                )
            for profile in profiles.values():
                history = profile["history"]
                if not history:
                    raise StorageError("corrupted database")
                profile["policy"] = history[0]["policy"]
            device_rows = conn.execute(
                "SELECT label, platform, profile_id, target_revision, last_revision, status, "
                "last_sync_at, token_digest FROM devices ORDER BY position"
            ).fetchall()
            devices = []
            for (
                label,
                platform,
                profile_id,
                target_revision,
                last_revision,
                status,
                last_sync_at,
                token_digest,
            ) in device_rows:
                if (
                    type(label) is not str
                    or not label
                    or type(platform) is not str
                    or not platform
                    or profile_id not in profiles
                    or not _is_int(target_revision)
                    or target_revision < 1
                    or not _is_int(last_revision)
                    or last_revision < 0
                    or status not in ("pending", "synced", "revoked")
                    or not (last_sync_at is None or type(last_sync_at) is str)
                    or not (token_digest is None or type(token_digest) is str)
                ):
                    raise StorageError("corrupted database")
                devices.append(
                    {
                        "label": label,
                        "platform": platform,
                        "profileId": profile_id,
                        "targetRevision": target_revision,
                        "lastRevision": last_revision,
                        "status": status,
                        "lastSyncAt": last_sync_at,
                        "tokenDigest": token_digest,
                    }
                )
            management = None
            management_raw = meta.get("management")
            if management_raw is not None:
                if type(management_raw) is not str:
                    raise StorageError("corrupted database")
                try:
                    management = json.loads(management_raw, object_pairs_hook=_management_pairs)
                except Exception as exc:
                    raise StorageError("corrupted database") from exc
                if type(management) is not dict:
                    raise StorageError("corrupted database")
                if not _finite(management):
                    raise StorageError("corrupted database")
            return {
                "version": version,
                "profiles": profiles,
                "devices": devices,
                "management": management,
            }
        except StorageError:
            raise
        except (sqlite3.Error, KeyError, TypeError, ValueError) as exc:
            raise StorageError("corrupted database") from exc

    def update_ack(self, label, token_digest, revision, timestamp):
        """Atomically update only the last successful ACK for one device."""
        conn = self._conn
        if conn is None:
            raise StorageError("database is closed")
        try:
            conn.execute("BEGIN IMMEDIATE")
            cursor = conn.execute(
                "UPDATE devices SET last_revision = ?, status = 'synced', last_sync_at = ? "
                "WHERE label = ? AND token_digest = ? AND status != 'revoked' "
                "AND target_revision = ?",
                (revision, timestamp, label, token_digest, revision),
            )
            if cursor.rowcount != 1:
                conn.execute("ROLLBACK")
                raise StorageError("storage write failed")
            conn.execute("COMMIT")
        except StorageError:
            raise
        except sqlite3.Error as exc:
            try:
                conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise StorageError("storage write failed") from exc
        except Exception as exc:
            try:
                conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise StorageError("storage write failed") from exc

    def save(self, state):
        conn = self._conn
        if conn is None:
            raise StorageError("database is closed")
        try:
            conn.execute("BEGIN IMMEDIATE")
            for statement in SCHEMA_STATEMENTS:
                conn.execute(statement)
            conn.execute("DELETE FROM devices")
            conn.execute("DELETE FROM history")
            conn.execute("DELETE FROM profiles")
            conn.execute("DELETE FROM meta")
            conn.execute("INSERT INTO meta (key, value) VALUES ('schema_version', ?)", (SCHEMA_VERSION,))
            conn.execute("INSERT INTO meta (key, value) VALUES ('version', ?)", (str(state["version"]),))
            management = state.get("management")
            if management is not None:
                if type(management) is not dict or _has_secret_field(management):
                    raise StorageError("invalid management payload")
                if not _finite(management):
                    raise StorageError("invalid management payload")
                try:
                    management_text = json.dumps(
                        management,
                        ensure_ascii=False,
                        sort_keys=True,
                        separators=(",", ":"),
                        allow_nan=False,
                    )
                except (TypeError, ValueError, RecursionError) as exc:
                    raise StorageError("invalid management payload") from exc
                conn.execute(
                    "INSERT INTO meta (key, value) VALUES ('management', ?)", (management_text,)
                )
            profiles_state = state["profiles"]
            custom_ids = [pid for pid in profiles_state if pid not in PROFILE_ORDER]
            if len(PROFILE_ORDER) + len(custom_ids) > MAX_PROFILES:
                raise StorageError("storage write failed")
            for pid in custom_ids:
                if type(pid) is not str or not CUSTOM_ID_RE.match(pid):
                    raise StorageError("storage write failed")
            for position, pid in enumerate(PROFILE_ORDER + tuple(custom_ids)):
                profile = profiles_state[pid]
                name = profile["name"]
                if pid not in PROFILE_ORDER and (type(name) is not str or not name):
                    raise StorageError("storage write failed")
                conn.execute(
                    "INSERT INTO profiles (id, name, position) VALUES (?, ?, ?)",
                    (pid, name, position),
                )
                for entry in profile["history"]:
                    policy_text = json.dumps(
                        entry["policy"], ensure_ascii=False, sort_keys=True, separators=(",", ":")
                    )
                    conn.execute(
                        "INSERT INTO history (profile_id, revision, action, restored_from, created_at, policy) "
                        "VALUES (?, ?, ?, ?, ?, ?)",
                        (
                            pid,
                            entry["revision"],
                            entry["action"],
                            entry["restoredFrom"],
                            entry["createdAt"],
                            policy_text,
                        ),
                    )
            for position, device in enumerate(state["devices"]):
                conn.execute(
                    "INSERT INTO devices (label, position, platform, profile_id, target_revision, "
                    "last_revision, status, last_sync_at, token_digest) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        device["label"],
                        position,
                        device["platform"],
                        device["profileId"],
                        device["targetRevision"],
                        device["lastRevision"],
                        device["status"],
                        device["lastSyncAt"],
                        device.get("tokenDigest"),
                    ),
                )
            conn.execute("COMMIT")
            self._ensure_private()
            self._fresh = False
        except StorageError:
            try:
                conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise
        except sqlite3.Error as exc:
            try:
                conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise StorageError("storage write failed") from exc
        except Exception as exc:
            try:
                conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise StorageError("storage write failed") from exc
