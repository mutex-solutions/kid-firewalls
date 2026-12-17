#!/usr/bin/env python3
"""Offline private SQLite maintenance for the Family Console lab.

Source databases are opened read-only through the SQLite backup API, staged in
a private temporary directory, validated with Coordinator and Store, and never
mutated. New output files are created exclusively with mode 0600. Only
nonsecret structural summaries are printed.
"""
from __future__ import annotations

import argparse
import errno
import fcntl
import json
import os
import shutil
import sqlite3
import stat
import sys
import tempfile
from pathlib import Path
from urllib.parse import quote

_BACKEND = Path(__file__).resolve().parent
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))
from coordinator import Coordinator, CoordinatorError, reference  # noqa: E402
from store import SCHEMA_VERSION, StorageError  # noqa: E402

_POLICY_PATH = _BACKEND.parent / "shared" / "contract" / "family-policy.json"
_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)


class DatabaseError(Exception):
    """Short, secret-free maintenance failure."""


def _check_symlinks(path):
    absolute = os.path.abspath(path)
    current = Path(absolute).anchor
    for part in Path(absolute).parts[1:]:
        current = os.path.join(current, part)
        try:
            st = os.lstat(current)
        except FileNotFoundError:
            return
        except OSError as exc:
            raise DatabaseError("cannot inspect path") from exc
        if stat.S_ISLNK(st.st_mode):
            raise DatabaseError("symlink path refused")


def _validate_source(raw):
    if not raw:
        raise DatabaseError("source path required")
    _check_symlinks(raw)
    path = os.path.abspath(raw)
    try:
        st = os.lstat(path)
    except OSError as exc:
        raise DatabaseError("source database not found") from exc
    if not stat.S_ISREG(st.st_mode):
        raise DatabaseError("source must be a regular file")
    if st.st_uid != os.geteuid():
        raise DatabaseError("source database is not owned by this user")
    if st.st_mode & 0o077:
        raise DatabaseError("source database is not private")
    return path


def _validate_output(source, raw):
    if not raw:
        raise DatabaseError("fresh output path required")
    _check_symlinks(raw)
    path = os.path.abspath(raw)
    if path == source:
        raise DatabaseError("output must differ from source")
    parent = os.path.dirname(path)
    try:
        pst = os.lstat(parent)
    except OSError as exc:
        raise DatabaseError("output directory not found") from exc
    if not stat.S_ISDIR(pst.st_mode):
        raise DatabaseError("output directory invalid")
    try:
        os.lstat(path)
    except FileNotFoundError:
        pass
    except OSError as exc:
        raise DatabaseError("cannot inspect output path") from exc
    else:
        raise DatabaseError("output must be fresh")
    return path


def _create_private(path):
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | _NOFOLLOW
    try:
        fd = os.open(path, flags, 0o600)
    except FileExistsError as exc:
        raise DatabaseError("output must be fresh") from exc
    except OSError as exc:
        raise DatabaseError("cannot create private output") from exc
    try:
        os.fchmod(fd, 0o600)
    finally:
        os.close(fd)


def _discard(path):
    try:
        os.unlink(path)
    except OSError:
        pass


def _check_writer_lock(source):
    lock_path = source + ".lock"
    try:
        st = os.lstat(lock_path)
    except FileNotFoundError:
        return
    except OSError as exc:
        raise DatabaseError("cannot inspect database lock") from exc
    if not stat.S_ISREG(st.st_mode) or stat.S_ISLNK(st.st_mode):
        raise DatabaseError("unsafe database lock path")
    try:
        fd = os.open(lock_path, os.O_RDONLY | _NOFOLLOW)
    except OSError as exc:
        raise DatabaseError("unsafe database lock path") from exc
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            if exc.errno in (errno.EAGAIN, errno.EACCES):
                raise DatabaseError("active writer lock") from exc
            raise DatabaseError("cannot check database lock") from exc
        fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)


def _backup_api(source, dest):
    uri = "file:" + quote(source, safe="/") + "?mode=ro"
    try:
        src = sqlite3.connect(uri, uri=True, timeout=0.0)
    except sqlite3.Error as exc:
        raise DatabaseError("cannot open source database") from exc
    dst = None
    try:
        dst = sqlite3.connect(dest, timeout=0.0)
        src.backup(dst)
        dst.commit()
    except sqlite3.Error as exc:
        raise DatabaseError("cannot copy database safely") from exc
    finally:
        if dst is not None:
            try:
                dst.close()
            except Exception:
                pass
        try:
            src.close()
        except Exception:
            pass


def _policy():
    try:
        return reference.load_policy(_POLICY_PATH)
    except Exception as exc:
        raise DatabaseError("cannot load contract policy") from exc


def _open_coordinator(path, policy):
    try:
        return Coordinator(policy, db_path=str(path))
    except (CoordinatorError, StorageError) as exc:
        raise DatabaseError("invalid database state") from exc


def _summary(mode, coord):
    with coord._lock:
        payload = coord._family_payload_locked()
    return {
        "ok": True,
        "mode": mode,
        "schemaVersion": SCHEMA_VERSION,
        "version": payload["version"],
        "profiles": len(payload["profiles"]),
        "devices": len(payload["devices"]),
        "history": sum(len(profile["history"]) for profile in payload["profiles"]),
    }


def run(mode, source_arg, output_arg=None):
    if mode not in ("verify", "backup", "restore", "upgrade"):
        raise DatabaseError("unknown mode")
    if mode == "verify" and output_arg is not None:
        raise DatabaseError("verify accepts no output path")
    if mode != "verify" and output_arg is None:
        raise DatabaseError("fresh output path required")
    source = _validate_source(source_arg)
    output = _validate_output(source, output_arg) if output_arg is not None else None
    policy = _policy()
    with tempfile.TemporaryDirectory(prefix="kidfw-db-") as tmp:
        try:
            os.chmod(tmp, 0o700)
        except OSError as exc:
            raise DatabaseError("cannot secure temporary directory") from exc
        staged = os.path.join(tmp, "source.sqlite")
        _check_writer_lock(source)
        _create_private(staged)
        _backup_api(source, staged)
        _check_writer_lock(source)
        coord = _open_coordinator(staged, policy)
        try:
            if mode == "upgrade":
                with coord._lock:
                    active = {
                        device["label"]
                        for device in coord._devices
                        if device["status"] != "revoked"
                    }
                    if set(coord._management["pairings"]) != active:
                        legacy = {
                            key: value
                            for key, value in coord._management.items()
                            if key != "pairings"
                        }
                        coord._management = coord._validate_management(
                            legacy, coord._profiles, coord._devices
                        )
                    coord._persist_payload_locked(
                        coord._version,
                        coord._profiles,
                        coord._devices,
                        coord._management,
                    )
                coord.close()
                coord = _open_coordinator(staged, policy)
            summary = _summary(mode, coord)
        finally:
            coord.close()
        if mode == "verify":
            return summary
        _create_private(output)
        try:
            _backup_api(staged, output)
            check_path = os.path.join(tmp, "output.sqlite")
            _create_private(check_path)
            try:
                _backup_api(output, check_path)
                final = _open_coordinator(check_path, policy)
                try:
                    summary = _summary(mode, final)
                finally:
                    final.close()
            except Exception:
                _discard(check_path)
                raise
        except Exception:
            _discard(output)
            raise
        return summary


def _emit(payload, stream=None):
    print(json.dumps(payload, sort_keys=True), file=stream or sys.stdout)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="database.py",
        description="Offline private SQLite maintenance wrapper.",
    )
    parser.add_argument("mode", choices=("verify", "backup", "restore", "upgrade"))
    parser.add_argument("source")
    parser.add_argument("output", nargs="?")
    args = parser.parse_args(argv)
    try:
        summary = run(args.mode, args.source, args.output)
    except DatabaseError as exc:
        _emit({"ok": False, "mode": args.mode, "error": str(exc)}, sys.stderr)
        return 1
    except Exception:
        _emit({"ok": False, "mode": args.mode, "error": "operation failed"}, sys.stderr)
        return 1
    _emit(summary)
    return 0


if __name__ == "__main__":
    sys.exit(main())
