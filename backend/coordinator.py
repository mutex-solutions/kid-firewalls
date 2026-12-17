#!/usr/bin/env python3
"""Thread-safe coordinator for the isolated Family Console synthetic lab.

Supports the Home profile compatibility API, the multi-profile persistent API
and the management layer (dynamic profiles, schedules, exceptions, requests,
audit and reconciliation). Uses only the Python standard library and the
frozen offline contract reference in ../shared/contract/reference.py.
Invite codes and raw device tokens stay in memory; persisted device
credentials are SHA-256 digests only.
"""
from __future__ import annotations

import collections
import copy
import hashlib
import hmac
import importlib.util
import json
import secrets
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from store import Store, StorageError
import calendar_rules
from calendar_rules import TIMEZONE, effective_policy, validate_schedule

_REF_PATH = Path(__file__).resolve().parent.parent / "shared" / "contract" / "reference.py"
_spec = importlib.util.spec_from_file_location("kidfw_contract_reference", _REF_PATH)
if _spec is None or _spec.loader is None:
    raise ImportError("cannot load frozen contract reference")
reference = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(reference)

LABEL_PLATFORMS = {
    "Pixel 3": "android",
    "Pixel 6": "android",
    "iPhone SE": "ios",
    "iPhone 16": "ios",
    "iPhone 17 Pro Max": "ios",
    "iPad Air": "ios",
    "iPad Pro": "ios",
}
PLATFORMS = ("android", "ios")
PROFILE_SPECS = (("home", "Home"), ("study", "Study"), ("weekend", "Weekend"))
PROFILE_IDS = tuple(pid for pid, _name in PROFILE_SPECS)
_PROFILE_SET = frozenset(PROFILE_IDS)
MAX_PROFILES = 12
MAX_AUDIT = 200
MAX_RESOLVED_REQUESTS = 200
SERVICE_IDS = tuple(reference.SERVICE_IDS)
INVITE_TTL = 300
MAX_WRONG_PAIR_ATTEMPTS = 20
WRONG_PAIR_WINDOW = 60.0
_DIGITS = "0123456789"
_HEX = frozenset("0123456789abcdef")
_MANAGEMENT_KEYS = frozenset(
    ("schedules", "exceptions", "requests", "audit", "effective")
)
_EXCEPTION_KEYS = frozenset(("id", "label", "service", "expiresAt", "source"))
_REQUEST_KEYS = frozenset(
    ("id", "label", "service", "minutes", "status", "createdAt", "decidedAt")
)
_AUDIT_KEYS = frozenset(("id", "at", "action", "label", "profileId", "detail"))
_CONFIG_SCHEMA = "kidfw.config/1"
_MAX_CONFIG_DEPTH = 16
_MANAGEMENT_KEYS_V9 = frozenset(_MANAGEMENT_KEYS | {"pairings"})
_REQUEST_SCOPE_LEN = 32


class CoordinatorError(Exception):
    """Contract-level error carrying an HTTP status and short English reason."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def _clone_policy(policy):
    return copy.deepcopy(policy)


def _settings(policy):
    return {
        "schema": policy["schema"],
        "startHour": policy["startHour"],
        "endHour": policy["endHour"],
        "downtimeEnabled": policy["downtimeEnabled"],
        "services": dict(policy["services"]),
    }


def _is_int(value):
    return type(value) is int


def _is_digest(value):
    return type(value) is str and len(value) == 64 and all(ch in _HEX for ch in value)


def _token_digest(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _parse_utc(value):
    if type(value) is not str or not value:
        raise ValueError("invalid timestamp")
    text = value[:-1] + "+00:00" if value.endswith("Z") else value
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        raise ValueError("timestamp must include timezone")
    return dt.astimezone(timezone.utc)


def _format_utc(dt):
    return dt.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace(
        "+00:00", "Z"
    )


def _config_depth_ok(value, depth=0):
    if depth > _MAX_CONFIG_DEPTH:
        return False
    if type(value) is dict:
        for key, item in value.items():
            if type(key) is not str:
                return False
            if not _config_depth_ok(item, depth + 1):
                return False
        return True
    if type(value) is list:
        for item in value:
            if not _config_depth_ok(item, depth + 1):
                return False
        return True
    return True


def _is_scope_id(value):
    return (
        type(value) is str
        and len(value) == _REQUEST_SCOPE_LEN
        and all(ch in _HEX for ch in value)
    )


def _valid_profile_name(name):
    if type(name) is not str or not 1 <= len(name) <= 32:
        return False
    for ch in name:
        if not (
            ("A" <= ch <= "Z")
            or ("a" <= ch <= "z")
            or ("0" <= ch <= "9")
            or ch in " _-"
        ):
            return False
    return name.strip(" ") != ""


class Coordinator:
    """Thread-safe state for one admin console and its devices."""

    def __init__(
        self,
        initial_policy,
        clock=None,
        code_factory=None,
        token_factory=None,
        db_path=None,
        wall_clock=None,
    ):
        try:
            clean = reference.validate_policy(initial_policy)
        except Exception as exc:
            raise CoordinatorError(400, "invalid initial policy") from exc
        self._lock = threading.RLock()
        self._clock = clock if clock is not None else time.monotonic
        self._wall_clock = wall_clock
        self._tz = ZoneInfo(TIMEZONE)
        self._code_factory = (
            code_factory
            if code_factory is not None
            else (lambda: f"{secrets.randbelow(1000000):06d}")
        )
        self._token_factory = (
            token_factory if token_factory is not None else (lambda: secrets.token_urlsafe(32))
        )
        self._invites = {}          # six-digit code -> {label, platform, expires_at}
        self._pair_failures = collections.deque()
        self._used_token_digests = set()
        self._store = None
        try:
            if db_path is not None:
                self._store = Store(db_path)
                loaded = self._store.load()
            else:
                loaded = None
        except StorageError as exc:
            if self._store is not None:
                self._store.close()
                self._store = None
            raise CoordinatorError(500, str(exc)) from exc
        if loaded is None:
            now_utc = self._wall_datetime_utc()
            now = _format_utc(now_utc)
            self._version = 1
            self._profiles = {}
            for pid, name in PROFILE_SPECS:
                policy = copy.deepcopy(clean)
                self._profiles[pid] = {
                    "id": pid,
                    "name": name,
                    "policy": policy,
                    "history": [
                        {
                            "revision": policy["revision"],
                            "action": "initial",
                            "restoredFrom": None,
                            "createdAt": now,
                            "policy": copy.deepcopy(policy),
                        }
                    ],
                }
            self._devices = []
            self._management = self._default_management_locked(
                self._profiles, self._devices, now_utc
            )
            if self._store is not None:
                try:
                    self._persist_payload_locked(
                        self._version, self._profiles, self._devices, self._management
                    )
                except Exception:
                    self._store.close()
                    self._store = None
                    raise
        else:
            try:
                self._validate_loaded(loaded)
            except Exception as exc:
                if self._store is not None:
                    self._store.close()
                    self._store = None
                raise CoordinatorError(500, "corrupted database") from exc

    # -- clock / validation helpers --------------------------------------
    def _wall_datetime_utc(self):
        raw = self._wall_clock() if self._wall_clock is not None else datetime.now(timezone.utc)
        if isinstance(raw, datetime):
            dt = raw
        elif isinstance(raw, (int, float)) and not isinstance(raw, bool):
            dt = datetime.fromtimestamp(raw, timezone.utc)
        elif isinstance(raw, str):
            text = raw.strip()
            if text.endswith("Z"):
                text = text[:-1] + "+00:00"
            try:
                dt = datetime.fromisoformat(text)
            except ValueError:
                dt = datetime.now(timezone.utc)
        else:
            dt = datetime.now(timezone.utc)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)

    def _timestamp(self):
        return _format_utc(self._wall_datetime_utc())

    def _clean_policy(self, policy):
        try:
            return reference.validate_policy(policy)
        except Exception as exc:
            raise CoordinatorError(400, "invalid policy") from exc

    def _make_policy(self, source, revision):
        candidate = {
            "schema": source["schema"],
            "revision": revision,
            "startHour": source["startHour"],
            "endHour": source["endHour"],
            "downtimeEnabled": source["downtimeEnabled"],
            "services": dict(source["services"]),
        }
        return self._clean_policy(candidate)

    def _check_profile_id(self, profile_id):
        if type(profile_id) is not str:
            raise CoordinatorError(400, "invalid profile")

    def _require_profile_locked(self, profile_id, status=404):
        if type(profile_id) is not str or profile_id not in self._profiles:
            raise CoordinatorError(status, "unknown profile")

    def _normalize_schedule(self, windows, holidays):
        schedule = {"windows": windows, "holidays": holidays}
        try:
            clean = validate_schedule(schedule)
        except Exception as exc:
            raise CoordinatorError(400, "invalid schedule") from exc
        if type(clean) is not dict or set(clean.keys()) != {"windows", "holidays"}:
            raise CoordinatorError(400, "invalid schedule")
        return clean

    def _validate_config(self, config):
        if type(config) is not dict:
            raise CoordinatorError(400, "invalid config")
        try:
            in_depth = _config_depth_ok(config)
        except RecursionError as exc:
            raise CoordinatorError(400, "invalid config") from exc
        if not in_depth:
            raise CoordinatorError(400, "invalid config")
        if set(config.keys()) != {"schema", "profiles"}:
            raise CoordinatorError(400, "invalid config")
        if type(config.get("schema")) is not str or config.get("schema") != _CONFIG_SCHEMA:
            raise CoordinatorError(400, "invalid config")
        raw_profiles = config.get("profiles")
        if (
            type(raw_profiles) is not list
            or not len(PROFILE_IDS) <= len(raw_profiles) <= MAX_PROFILES
        ):
            raise CoordinatorError(400, "invalid config")
        clean_profiles = []
        for index, raw in enumerate(raw_profiles):
            if type(raw) is not dict or set(raw.keys()) != {
                "id",
                "name",
                "policy",
                "schedule",
            }:
                raise CoordinatorError(400, "invalid profile entry")
            if index < len(PROFILE_IDS):
                expected_id = PROFILE_IDS[index]
                expected_name = PROFILE_SPECS[index][1]
            else:
                expected_id = f"custom-{index - len(PROFILE_IDS) + 1}"
                expected_name = None
            pid = raw.get("id")
            name = raw.get("name")
            if type(pid) is not str or pid != expected_id:
                raise CoordinatorError(400, "invalid profile id")
            if expected_name is not None:
                if type(name) is not str or name != expected_name:
                    raise CoordinatorError(400, "invalid profile name")
            elif not _valid_profile_name(name):
                raise CoordinatorError(400, "invalid profile name")
            try:
                policy = reference.validate_policy(raw.get("policy"))
            except Exception as exc:
                raise CoordinatorError(400, "invalid policy") from exc
            if policy.get("revision") != 1:
                raise CoordinatorError(400, "invalid policy")
            raw_schedule = raw.get("schedule")
            if type(raw_schedule) is not dict:
                raise CoordinatorError(400, "invalid schedule")
            try:
                schedule = validate_schedule(raw_schedule)
            except Exception as exc:
                raise CoordinatorError(400, "invalid schedule") from exc
            if type(schedule) is not dict or set(schedule.keys()) != {
                "windows",
                "holidays",
            }:
                raise CoordinatorError(400, "invalid schedule")
            clean_profiles.append(
                {
                    "id": pid,
                    "name": name,
                    "policy": policy,
                    "schedule": schedule,
                }
            )
        return clean_profiles

    # -- management helpers (pure-ish, operating on supplied values) ------
    def _effective_settings(self, profile_policy, schedule, exceptions, now_local):
        try:
            clean = effective_policy(
                copy.deepcopy(profile_policy),
                copy.deepcopy(schedule),
                copy.deepcopy(exceptions),
                now_local,
            )
            clean = reference.validate_policy(clean)
        except CoordinatorError:
            raise
        except Exception as exc:
            raise CoordinatorError(500, "schedule evaluation failed") from exc
        settings = {
            "schema": clean["schema"],
            "startHour": clean["startHour"],
            "endHour": clean["endHour"],
            "downtimeEnabled": clean["downtimeEnabled"],
            "services": dict(clean["services"]),
        }
        digest = hashlib.sha256(
            json.dumps(settings, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode(
                "utf-8"
            )
        ).hexdigest()
        return clean, digest

    def _exceptions_for_label(self, management, label):
        return [
            copy.deepcopy(entry)
            for entry in management["exceptions"]
            if entry["label"] == label
        ]

    def _active_device_from(self, devices, label):
        for device in devices:
            if device["label"] == label and device["status"] != "revoked":
                return device
        return None

    def _default_management_locked(self, profiles, devices, now_utc):
        management = {
            "schedules": {
                pid: {"windows": [], "holidays": []} for pid in profiles
            },
            "exceptions": [],
            "requests": [],
            "audit": [],
            "effective": {},
            "pairings": {},
        }
        now_local = now_utc.astimezone(self._tz)
        for device in devices:
            if device["status"] == "revoked":
                continue
            profile = profiles[device["profileId"]]
            _, digest = self._effective_settings(
                profile["policy"], management["schedules"][device["profileId"]], [], now_local
            )
            management["effective"][device["label"]] = digest
        return management

    def _validate_management(self, raw, profiles, devices):
        if type(raw) is not dict:
            raise CoordinatorError(500, "corrupted database")
        raw_keys = set(raw.keys())
        if raw_keys != _MANAGEMENT_KEYS and raw_keys != _MANAGEMENT_KEYS_V9:
            raise CoordinatorError(500, "corrupted database")
        raw_schedules = raw.get("schedules")
        if type(raw_schedules) is not dict or set(raw_schedules.keys()) != set(profiles.keys()):
            raise CoordinatorError(500, "corrupted database")
        schedules = {}
        for pid in profiles:
            value = raw_schedules.get(pid)
            if type(value) is not dict or set(value.keys()) != {"windows", "holidays"}:
                raise CoordinatorError(500, "corrupted database")
            try:
                normalized = validate_schedule(value)
            except Exception as exc:
                raise CoordinatorError(500, "corrupted database") from exc
            if type(normalized) is not dict or set(normalized.keys()) != {"windows", "holidays"}:
                raise CoordinatorError(500, "corrupted database")
            schedules[pid] = copy.deepcopy(normalized)
        active_labels = {
            device["label"] for device in devices if device["status"] != "revoked"
        }
        raw_effective = raw.get("effective")
        if type(raw_effective) is not dict or set(raw_effective.keys()) != active_labels:
            raise CoordinatorError(500, "corrupted database")
        effective = {}
        for label, digest in raw_effective.items():
            if not _is_digest(digest):
                raise CoordinatorError(500, "corrupted database")
            effective[label] = digest
        if "pairings" not in raw:
            # Databases created before per-pairing request scopes still get
            # fresh scopes for active pairings without altering history.
            pairings = {label: uuid.uuid4().hex for label in active_labels}
        else:
            raw_pairings = raw.get("pairings")
            if type(raw_pairings) is not dict or set(raw_pairings.keys()) != active_labels:
                raise CoordinatorError(500, "corrupted database")
            pairings = {}
            seen_scopes = set()
            for label, scope in raw_pairings.items():
                if not _is_scope_id(scope) or scope in seen_scopes:
                    raise CoordinatorError(500, "corrupted database")
                seen_scopes.add(scope)
                pairings[label] = scope
        raw_exceptions = raw.get("exceptions")
        if type(raw_exceptions) is not list:
            raise CoordinatorError(500, "corrupted database")
        exceptions = []
        seen_exc_ids = set()
        seen_exc_pairs = set()
        for entry in raw_exceptions:
            if type(entry) is not dict or set(entry.keys()) != _EXCEPTION_KEYS:
                raise CoordinatorError(500, "corrupted database")
            exc_id = entry.get("id")
            label = entry.get("label")
            service = entry.get("service")
            expires_at = entry.get("expiresAt")
            source = entry.get("source")
            if (
                type(exc_id) is not str
                or not exc_id
                or exc_id in seen_exc_ids
                or type(label) is not str
                or label not in LABEL_PLATFORMS
                or label not in active_labels
                or type(service) is not str
                or service not in SERVICE_IDS
                or type(source) is not str
                or source not in ("admin", "request")
                or (label, service) in seen_exc_pairs
            ):
                raise CoordinatorError(500, "corrupted database")
            try:
                _parse_utc(expires_at)
            except Exception as exc:
                raise CoordinatorError(500, "corrupted database") from exc
            seen_exc_ids.add(exc_id)
            seen_exc_pairs.add((label, service))
            exceptions.append(
                {
                    "id": exc_id,
                    "label": label,
                    "service": service,
                    "expiresAt": expires_at,
                    "source": source,
                }
            )
        raw_requests = raw.get("requests")
        if type(raw_requests) is not list:
            raise CoordinatorError(500, "corrupted database")
        requests = []
        seen_req_ids = set()
        pending_pairs = set()
        for entry in raw_requests:
            if type(entry) is not dict or set(entry.keys()) != _REQUEST_KEYS:
                raise CoordinatorError(500, "corrupted database")
            req_id = entry.get("id")
            label = entry.get("label")
            service = entry.get("service")
            minutes = entry.get("minutes")
            status = entry.get("status")
            created_at = entry.get("createdAt")
            decided_at = entry.get("decidedAt")
            if (
                type(req_id) is not str
                or not req_id
                or req_id in seen_req_ids
                or type(label) is not str
                or label not in LABEL_PLATFORMS
                or type(service) is not str
                or service not in SERVICE_IDS
                or not _is_int(minutes)
                or not 1 <= minutes <= 120
                or status not in ("pending", "approved", "denied", "cancelled")
            ):
                raise CoordinatorError(500, "corrupted database")
            try:
                _parse_utc(created_at)
            except Exception as exc:
                raise CoordinatorError(500, "corrupted database") from exc
            if status == "pending":
                if decided_at is not None or (label, service) in pending_pairs:
                    raise CoordinatorError(500, "corrupted database")
                pending_pairs.add((label, service))
            else:
                if type(decided_at) is not str:
                    raise CoordinatorError(500, "corrupted database")
                try:
                    _parse_utc(decided_at)
                except Exception as exc:
                    raise CoordinatorError(500, "corrupted database") from exc
            seen_req_ids.add(req_id)
            requests.append(
                {
                    "id": req_id,
                    "label": label,
                    "service": service,
                    "minutes": minutes,
                    "status": status,
                    "createdAt": created_at,
                    "decidedAt": decided_at,
                }
            )
        raw_audit = raw.get("audit")
        if type(raw_audit) is not list or len(raw_audit) > MAX_AUDIT:
            raise CoordinatorError(500, "corrupted database")
        audit = []
        seen_audit_ids = set()
        for entry in raw_audit:
            if type(entry) is not dict or set(entry.keys()) != _AUDIT_KEYS:
                raise CoordinatorError(500, "corrupted database")
            audit_id = entry.get("id")
            at = entry.get("at")
            action = entry.get("action")
            label = entry.get("label")
            profile_id = entry.get("profileId")
            detail = entry.get("detail")
            if (
                type(audit_id) is not str
                or not audit_id
                or audit_id in seen_audit_ids
                or type(action) is not str
                or not action
                or not (label is None or (type(label) is str and label in LABEL_PLATFORMS))
                or not (
                    profile_id is None
                    or (type(profile_id) is str and profile_id in profiles)
                )
                or type(detail) is not str
            ):
                raise CoordinatorError(500, "corrupted database")
            try:
                _parse_utc(at)
            except Exception as exc:
                raise CoordinatorError(500, "corrupted database") from exc
            seen_audit_ids.add(audit_id)
            audit.append(
                {
                    "id": audit_id,
                    "at": at,
                    "action": action,
                    "label": label,
                    "profileId": profile_id,
                    "detail": detail,
                }
            )
        return {
            "schedules": schedules,
            "exceptions": exceptions,
            "requests": requests,
            "audit": audit,
            "effective": effective,
            "pairings": pairings,
        }

    def _validate_loaded(self, loaded):
        if type(loaded) is not dict:
            raise CoordinatorError(500, "corrupted database")
        version = loaded.get("version")
        profiles = loaded.get("profiles")
        devices = loaded.get("devices")
        if (
            not _is_int(version)
            or version < 1
            or version > reference.MAX_REVISION
            or type(profiles) is not dict
            or type(devices) is not list
        ):
            raise CoordinatorError(500, "corrupted database")
        keys = list(profiles.keys())
        if len(keys) < len(PROFILE_IDS) or len(keys) > MAX_PROFILES:
            raise CoordinatorError(500, "corrupted database")
        if tuple(keys[: len(PROFILE_IDS)]) != PROFILE_IDS:
            raise CoordinatorError(500, "corrupted database")
        for index, pid in enumerate(keys[len(PROFILE_IDS) :], start=1):
            if pid != f"custom-{index}":
                raise CoordinatorError(500, "corrupted database")
        built_in_names = {pid: name for pid, name in PROFILE_SPECS}
        seen_names = set()
        clean_profiles = {}
        for pid in keys:
            prof = profiles.get(pid)
            if type(prof) is not dict or set(prof.keys()) != {"id", "name", "policy", "history"}:
                raise CoordinatorError(500, "corrupted database")
            name = prof.get("name")
            if prof.get("id") != pid:
                raise CoordinatorError(500, "corrupted database")
            if pid in _PROFILE_SET:
                if name != built_in_names[pid]:
                    raise CoordinatorError(500, "corrupted database")
            else:
                if not _valid_profile_name(name):
                    raise CoordinatorError(500, "corrupted database")
            if name.lower() in seen_names:
                raise CoordinatorError(500, "corrupted database")
            seen_names.add(name.lower())
            policy = self._clean_policy(prof.get("policy"))
            history = prof.get("history")
            if type(history) is not list or not history:
                raise CoordinatorError(500, "corrupted database")
            previous_revision = None
            clean_history = []
            for entry in history:
                if type(entry) is not dict or set(entry.keys()) != {
                    "revision",
                    "action",
                    "restoredFrom",
                    "createdAt",
                    "policy",
                }:
                    raise CoordinatorError(500, "corrupted database")
                revision = entry.get("revision")
                action = entry.get("action")
                restored_from = entry.get("restoredFrom")
                created_at = entry.get("createdAt")
                entry_policy = self._clean_policy(entry.get("policy"))
                if (
                    not _is_int(revision)
                    or revision < 1
                    or action not in ("initial", "publish", "restore")
                    or not (restored_from is None or (_is_int(restored_from) and 1 <= restored_from < revision))
                    or type(created_at) is not str
                    or not created_at
                    or entry_policy.get("revision") != revision
                ):
                    raise CoordinatorError(500, "corrupted database")
                if action == "initial":
                    if restored_from is not None:
                        raise CoordinatorError(500, "corrupted database")
                elif action == "restore":
                    if restored_from is None:
                        raise CoordinatorError(500, "corrupted database")
                else:
                    if restored_from is not None:
                        raise CoordinatorError(500, "corrupted database")
                if previous_revision is not None and revision >= previous_revision:
                    raise CoordinatorError(500, "corrupted database")
                previous_revision = revision
                clean_history.append(
                    {
                        "revision": revision,
                        "action": action,
                        "restoredFrom": restored_from,
                        "createdAt": created_at,
                        "policy": entry_policy,
                    }
                )
            if clean_history[-1]["action"] != "initial" or clean_history[0]["policy"] != policy:
                raise CoordinatorError(500, "corrupted database")
            if clean_history[0]["revision"] != policy["revision"]:
                raise CoordinatorError(500, "corrupted database")
            clean_profiles[pid] = {
                "id": pid,
                "name": name,
                "policy": policy,
                "history": clean_history,
            }
        clean_devices = []
        seen_labels = set()
        seen_digests = set()
        for device in devices:
            if type(device) is not dict:
                raise CoordinatorError(500, "corrupted database")
            label = device.get("label")
            platform = device.get("platform")
            profile_id = device.get("profileId")
            target_revision = device.get("targetRevision")
            last_revision = device.get("lastRevision")
            status = device.get("status")
            last_sync_at = device.get("lastSyncAt")
            digest = device.get("tokenDigest")
            if (
                type(label) is not str
                or label not in LABEL_PLATFORMS
                or platform != LABEL_PLATFORMS[label]
                or profile_id not in clean_profiles
                or not _is_int(target_revision)
                or target_revision < 1
                or target_revision > reference.MAX_REVISION
                or not _is_int(last_revision)
                or last_revision < 0
                or status not in ("pending", "synced", "revoked")
                or not (last_sync_at is None or type(last_sync_at) is str)
                or label in seen_labels
            ):
                raise CoordinatorError(500, "corrupted database")
            seen_labels.add(label)
            if digest is not None and not _is_digest(digest):
                raise CoordinatorError(500, "corrupted database")
            if status == "revoked":
                if digest is not None:
                    raise CoordinatorError(500, "corrupted database")
            else:
                if not _is_digest(digest) or digest in seen_digests:
                    raise CoordinatorError(500, "corrupted database")
                seen_digests.add(digest)
            clean_devices.append(
                {
                    "label": label,
                    "platform": platform,
                    "profileId": profile_id,
                    "targetRevision": target_revision,
                    "lastRevision": last_revision,
                    "status": status,
                    "lastSyncAt": last_sync_at,
                    "tokenDigest": digest,
                }
            )
        raw_management = loaded.get("management")
        now_utc = self._wall_datetime_utc()
        if raw_management is None:
            management = self._default_management_locked(
                clean_profiles, clean_devices, now_utc
            )
        else:
            management = self._validate_management(
                raw_management, clean_profiles, clean_devices
            )
        self._version = version
        self._profiles = clean_profiles
        self._devices = clean_devices
        self._management = management
        self._used_token_digests = set(seen_digests)

    # -- storage / clone helpers (callers hold the lock) ------------------
    def _persist_payload_locked(self, version, profiles, devices, management):
        if not _is_int(version) or version < 1 or version > reference.MAX_REVISION:
            raise CoordinatorError(409, "revision limit reached")
        if self._store is None:
            return
        try:
            self._store.save(
                {
                    "version": version,
                    "profiles": profiles,
                    "devices": devices,
                    "management": management,
                }
            )
        except StorageError as exc:
            raise CoordinatorError(500, str(exc)) from exc
        except Exception as exc:
            raise CoordinatorError(500, "storage write failed") from exc

    def _commit_persistent_locked(self, version, profiles, devices, management):
        self._persist_payload_locked(version, profiles, devices, management)
        self._version = version
        self._profiles = profiles
        self._devices = devices
        self._management = management

    def _clone_persistent_locked(self):
        return (
            self._version,
            copy.deepcopy(self._profiles),
            copy.deepcopy(self._devices),
            copy.deepcopy(self._management),
        )

    def _close_store(self):
        if self._store is not None:
            self._store.close()
            self._store = None

    def close(self):
        with self._lock:
            self._close_store()

    # -- in-memory invite/token helpers (callers hold the lock) ----------
    def _prune_invites(self):
        now = self._clock()
        expired = [code for code, inv in self._invites.items() if inv["expires_at"] <= now]
        for code in expired:
            del self._invites[code]

    def _prune_failures(self):
        cutoff = self._clock() - WRONG_PAIR_WINDOW
        while self._pair_failures and self._pair_failures[0] <= cutoff:
            self._pair_failures.popleft()

    def _record_failure(self):
        self._pair_failures.append(self._clock())

    def _too_many_failures(self):
        self._prune_failures()
        return len(self._pair_failures) >= MAX_WRONG_PAIR_ATTEMPTS

    def _active_device_locked(self, label):
        for device in self._devices:
            if device["label"] == label and device["status"] != "revoked":
                return device
        return None

    def _device_for_token_locked(self, token):
        if type(token) is not str or not token:
            raise CoordinatorError(401, "invalid or revoked token")
        digest = _token_digest(token)
        for device in self._devices:
            stored = device.get("tokenDigest")
            if (
                device["status"] != "revoked"
                and type(stored) is str
                and hmac.compare_digest(stored, digest)
            ):
                return device
        raise CoordinatorError(401, "invalid or revoked token")

    def _invalidate_invites_for_label_locked(self, label):
        for code in [c for c, inv in self._invites.items() if inv["label"] == label]:
            del self._invites[code]

    def _new_code_locked(self):
        for _ in range(100):
            code = self._code_factory()
            if (
                type(code) is str
                and len(code) == 6
                and all(ch in _DIGITS for ch in code)
            ):
                if code not in self._invites:
                    return code
            else:
                raise RuntimeError("code factory must return six ASCII digits")
        raise RuntimeError("unable to allocate unique invite code")

    def _new_token_locked(self):
        active_digests = {
            d.get("tokenDigest")
            for d in self._devices
            if d["status"] != "revoked" and d.get("tokenDigest") is not None
        }
        for _ in range(100):
            token = self._token_factory()
            if type(token) is str and len(token) >= 16:
                digest = _token_digest(token)
                if digest not in active_digests and digest not in self._used_token_digests:
                    return token, digest
        raise RuntimeError("unable to allocate unique device token")

    def _home_can_rollback_locked(self, profiles=None):
        profiles = self._profiles if profiles is None else profiles
        history = profiles["home"]["history"]
        return len(history) >= 2 and history[0]["action"] == "publish"

    # -- management / reconciliation helpers ------------------------------
    def _append_audit(self, management, at, action, label, profile_id, detail):
        management["audit"].insert(
            0,
            {
                "id": uuid.uuid4().hex,
                "at": at,
                "action": action,
                "label": label,
                "profileId": profile_id,
                "detail": detail,
            },
        )
        if len(management["audit"]) > MAX_AUDIT:
            del management["audit"][MAX_AUDIT:]

    def _trim_requests(self, management):
        requests = management["requests"]
        while sum(1 for req in requests if req["status"] != "pending") > MAX_RESOLVED_REQUESTS:
            for index in range(len(requests) - 1, -1, -1):
                if requests[index]["status"] != "pending":
                    del requests[index]
                    break

    def _cleanup_label_management(self, management, label, timestamp):
        management["exceptions"] = [
            entry for entry in management["exceptions"] if entry["label"] != label
        ]
        for req in management["requests"]:
            if req["label"] == label and req["status"] == "pending":
                req["status"] = "cancelled"
                req["decidedAt"] = timestamp
        management["effective"].pop(label, None)
        management["pairings"].pop(label, None)

    def _refresh_effective_cache(self, devices, profiles, management, labels, now_local):
        for label in set(labels):
            device = self._active_device_from(devices, label)
            if device is None:
                management["effective"].pop(label, None)
                continue
            profile = profiles[device["profileId"]]
            schedule = management["schedules"][device["profileId"]]
            exceptions = self._exceptions_for_label(management, label)
            _, digest = self._effective_settings(
                profile["policy"], schedule, exceptions, now_local
            )
            management["effective"][label] = digest

    def _touch_profile_devices(self, devices, profiles, management, profile_id, new_version, now_local):
        labels = []
        for device in devices:
            if device["profileId"] == profile_id and device["status"] != "revoked":
                device["targetRevision"] = new_version
                device["status"] = "pending"
                labels.append(device["label"])
        self._refresh_effective_cache(devices, profiles, management, labels, now_local)

    def _touch_device_label(self, devices, profiles, management, label, new_version, now_local):
        device = self._active_device_from(devices, label)
        if device is None:
            return
        device["targetRevision"] = new_version
        device["status"] = "pending"
        self._refresh_effective_cache(devices, profiles, management, [label], now_local)

    def _device_policy_from(self, device, profiles, management, now_local):
        profile = profiles[device["profileId"]]
        schedule = management["schedules"][device["profileId"]]
        exceptions = self._exceptions_for_label(management, device["label"])
        clean, _digest = self._effective_settings(
            profile["policy"], schedule, exceptions, now_local
        )
        clean["revision"] = device["targetRevision"]
        return clean

    def _device_policy_locked(self, device, profiles=None, management=None, now_local=None):
        profiles = self._profiles if profiles is None else profiles
        management = self._management if management is None else management
        if now_local is None:
            now_local = self._wall_datetime_utc().astimezone(self._tz)
        return self._device_policy_from(device, profiles, management, now_local)

    def _reconcile_locked(self, now_utc=None):
        if now_utc is None:
            now_utc = self._wall_datetime_utc()
        now_local = now_utc.astimezone(self._tz)
        now_text = _format_utc(now_utc)
        expired = []
        for entry in self._management["exceptions"]:
            try:
                expires = _parse_utc(entry["expiresAt"])
            except ValueError:
                expires = now_utc
            if expires <= now_utc:
                expired.append(entry)
        working = self._management
        if expired:
            working = copy.deepcopy(self._management)
            expired_ids = {entry["id"] for entry in expired}
            working["exceptions"] = [
                entry for entry in working["exceptions"] if entry["id"] not in expired_ids
            ]
            for entry in expired:
                active = self._active_device_from(self._devices, entry["label"])
                profile_id = active["profileId"] if active is not None else None
                self._append_audit(
                    working,
                    now_text,
                    "exception.expire",
                    entry["label"],
                    profile_id,
                    f"{entry['service']} expired",
                )
        changed_labels = []
        new_digests = {}
        for device in self._devices:
            if device["status"] == "revoked":
                continue
            profile = self._profiles[device["profileId"]]
            schedule = working["schedules"][device["profileId"]]
            exceptions = self._exceptions_for_label(working, device["label"])
            _, digest = self._effective_settings(
                profile["policy"], schedule, exceptions, now_local
            )
            new_digests[device["label"]] = digest
            if working["effective"].get(device["label"]) != digest:
                changed_labels.append(device["label"])
        if changed_labels:
            if self._version >= reference.MAX_REVISION:
                raise CoordinatorError(409, "revision limit reached")
            if working is self._management:
                working = copy.deepcopy(self._management)
            new_version = self._version + 1
            new_devices = copy.deepcopy(self._devices)
            changed_set = set(changed_labels)
            for device in new_devices:
                if device["label"] in changed_set and device["status"] != "revoked":
                    device["targetRevision"] = new_version
                    device["status"] = "pending"
                    working["effective"][device["label"]] = new_digests[device["label"]]
            self._commit_persistent_locked(
                new_version, self._profiles, new_devices, working
            )
            return now_utc
        if expired:
            self._commit_persistent_locked(
                self._version, self._profiles, self._devices, working
            )
        return now_utc

    # -- rich state ------------------------------------------------------
    def _family_payload_locked(self):
        profiles = []
        for pid in self._profiles:
            profile = self._profiles[pid]
            history = [
                {
                    "revision": entry["revision"],
                    "action": entry["action"],
                    "restoredFrom": entry["restoredFrom"],
                    "createdAt": entry["createdAt"],
                    "policy": _clone_policy(entry["policy"]),
                }
                for entry in profile["history"]
            ]
            profiles.append(
                {
                    "id": pid,
                    "name": profile["name"],
                    "policy": _clone_policy(profile["policy"]),
                    "history": history,
                }
            )
        devices = [
            {
                "label": device["label"],
                "platform": device["platform"],
                "profileId": device["profileId"],
                "targetRevision": device["targetRevision"],
                "lastRevision": device["lastRevision"],
                "status": device["status"],
                "lastSyncAt": device["lastSyncAt"],
            }
            for device in self._devices
        ]
        return {
            "version": self._version,
            "profiles": profiles,
            "devices": devices,
            "persistent": self._store is not None,
        }

    def family(self):
        with self._lock:
            self._reconcile_locked()
            return self._family_payload_locked()

    def family_state(self):
        return self.family()

    def manage(self):
        with self._lock:
            now_utc = self._reconcile_locked()
            now_local = now_utc.astimezone(self._tz)
            state = self._family_payload_locked()
            effective = {}
            for device in self._devices:
                if device["status"] != "revoked":
                    effective[device["label"]] = self._device_policy_from(
                        device, self._profiles, self._management, now_local
                    )
            schedules = {
                pid: {
                    "windows": copy.deepcopy(self._management["schedules"][pid]["windows"]),
                    "holidays": copy.deepcopy(self._management["schedules"][pid]["holidays"]),
                }
                for pid in self._profiles
            }
            exceptions = [
                copy.deepcopy(entry) for entry in self._management["exceptions"]
            ]
            requests = [
                copy.deepcopy(entry) for entry in self._management["requests"]
            ]
            audit = [copy.deepcopy(entry) for entry in self._management["audit"]]
            state.update(
                {
                    "timezone": TIMEZONE,
                    "now": _format_utc(now_utc),
                    "schedules": schedules,
                    "effective": effective,
                    "exceptions": exceptions,
                    "requests": requests,
                    "audit": audit,
                }
            )
            return state

    # -- legacy Home profile admin operations ----------------------------
    def _legacy_state_locked(self):
        home = self._profiles["home"]
        return {
            "policy": _clone_policy(home["policy"]),
            "canRollback": self._home_can_rollback_locked(),
            "devices": [
                {
                    "label": device["label"],
                    "platform": device["platform"],
                    "lastRevision": device["lastRevision"],
                    "status": device["status"],
                }
                for device in self._devices
            ],
        }

    def state(self):
        with self._lock:
            self._reconcile_locked()
            return self._legacy_state_locked()

    def invite(self, label, platform):
        if (
            type(label) is not str
            or label not in LABEL_PLATFORMS
            or type(platform) is not str
            or platform not in PLATFORMS
            or LABEL_PLATFORMS[label] != platform
        ):
            raise CoordinatorError(400, "invalid label or platform")
        with self._lock:
            self._reconcile_locked()
            if self._active_device_locked(label) is not None:
                raise CoordinatorError(409, "device already paired")
            self._prune_invites()
            code = self._new_code_locked()
            self._invites[code] = {
                "label": label,
                "platform": platform,
                "expires_at": self._clock() + INVITE_TTL,
            }
            return {"code": code, "expiresIn": INVITE_TTL}

    def publish(self, expected_revision, policy):
        if not _is_int(expected_revision):
            raise CoordinatorError(400, "invalid expectedRevision")
        clean = self._clean_policy(policy)
        with self._lock:
            now_utc = self._reconcile_locked()
            now_text = _format_utc(now_utc)
            now_local = now_utc.astimezone(self._tz)
            home = self._profiles["home"]
            current = home["policy"]
            if expected_revision != current["revision"]:
                raise CoordinatorError(409, "stale revision")
            if clean["revision"] != expected_revision:
                raise CoordinatorError(400, "policy revision mismatch")
            if _settings(clean) == _settings(current):
                raise CoordinatorError(409, "policy unchanged")
            if current["revision"] >= reference.MAX_REVISION:
                raise CoordinatorError(409, "revision limit reached")
            new_profile_revision = current["revision"] + 1
            new_policy = self._make_policy(clean, new_profile_revision)
            new_version, profiles, devices, management = self._clone_persistent_locked()
            home_new = profiles["home"]
            home_new["policy"] = new_policy
            home_new["history"].insert(
                0,
                {
                    "revision": new_profile_revision,
                    "action": "publish",
                    "restoredFrom": None,
                    "createdAt": now_text,
                    "policy": _clone_policy(new_policy),
                },
            )
            new_version += 1
            self._touch_profile_devices(
                devices, profiles, management, "home", new_version, now_local
            )
            self._append_audit(
                management,
                now_text,
                "publish",
                None,
                "home",
                f"revision {new_profile_revision}",
            )
            self._commit_persistent_locked(new_version, profiles, devices, management)
            return self._legacy_state_locked()

    def rollback(self, expected_revision):
        if not _is_int(expected_revision):
            raise CoordinatorError(400, "invalid expectedRevision")
        with self._lock:
            now_utc = self._reconcile_locked()
            now_text = _format_utc(now_utc)
            now_local = now_utc.astimezone(self._tz)
            home = self._profiles["home"]
            current = home["policy"]
            if expected_revision != current["revision"]:
                raise CoordinatorError(409, "stale revision")
            history = home["history"]
            if not self._home_can_rollback_locked() or len(history) < 2:
                raise CoordinatorError(409, "nothing to roll back")
            if current["revision"] >= reference.MAX_REVISION:
                raise CoordinatorError(409, "revision limit reached")
            previous_entry = history[1]
            new_profile_revision = current["revision"] + 1
            new_policy = self._make_policy(previous_entry["policy"], new_profile_revision)
            new_version, profiles, devices, management = self._clone_persistent_locked()
            home_new = profiles["home"]
            home_new["policy"] = new_policy
            home_new["history"].insert(
                0,
                {
                    "revision": new_profile_revision,
                    "action": "restore",
                    "restoredFrom": previous_entry["revision"],
                    "createdAt": now_text,
                    "policy": _clone_policy(new_policy),
                },
            )
            new_version += 1
            self._touch_profile_devices(
                devices, profiles, management, "home", new_version, now_local
            )
            self._append_audit(
                management,
                now_text,
                "restore",
                None,
                "home",
                f"from revision {previous_entry['revision']}",
            )
            self._commit_persistent_locked(new_version, profiles, devices, management)
            return self._legacy_state_locked()

    def revoke(self, label):
        if type(label) is not str:
            raise CoordinatorError(400, "invalid label")
        with self._lock:
            now_utc = self._reconcile_locked()
            now_text = _format_utc(now_utc)
            matches = [device for device in self._devices if device["label"] == label]
            if not matches:
                raise CoordinatorError(404, "unknown device")
            new_version, profiles, devices, management = self._clone_persistent_locked()
            changed = False
            profile_id = matches[0]["profileId"]
            for device in devices:
                if device["label"] == label and device["status"] != "revoked":
                    device["status"] = "revoked"
                    device["tokenDigest"] = None
                    changed = True
            if changed:
                self._cleanup_label_management(management, label, now_text)
                self._append_audit(
                    management, now_text, "revoke", label, profile_id, "revoked"
                )
                self._commit_persistent_locked(
                    new_version, profiles, devices, management
                )
                self._invalidate_invites_for_label_locked(label)
            return self._legacy_state_locked()

    # -- profile admin operations ----------------------------------------
    def assign(self, label, profile_id, expected_version):
        if type(label) is not str or label not in LABEL_PLATFORMS:
            raise CoordinatorError(400, "invalid label")
        self._check_profile_id(profile_id)
        if not _is_int(expected_version):
            raise CoordinatorError(400, "invalid expectedVersion")
        with self._lock:
            now_utc = self._reconcile_locked()
            now_text = _format_utc(now_utc)
            now_local = now_utc.astimezone(self._tz)
            if type(profile_id) is not str or profile_id not in self._profiles:
                raise CoordinatorError(400, "invalid profile")
            if expected_version != self._version:
                raise CoordinatorError(409, "stale version")
            matches = [device for device in self._devices if device["label"] == label]
            if not matches:
                raise CoordinatorError(404, "unknown device")
            device = matches[0]
            if device["status"] == "revoked":
                raise CoordinatorError(409, "device revoked")
            if device["profileId"] == profile_id:
                raise CoordinatorError(409, "assignment unchanged")
            old_profile = device["profileId"]
            new_version, profiles, devices, management = self._clone_persistent_locked()
            new_version += 1
            target = next(dev for dev in devices if dev["label"] == label)
            target["profileId"] = profile_id
            target["targetRevision"] = new_version
            target["status"] = "pending"
            self._refresh_effective_cache(
                devices, profiles, management, [label], now_local
            )
            self._append_audit(
                management,
                now_text,
                "assign",
                label,
                profile_id,
                f"{old_profile} to {profile_id}",
            )
            self._commit_persistent_locked(new_version, profiles, devices, management)
            return self._family_payload_locked()

    def publish_profile(self, profile_id, expected_version, policy):
        self._check_profile_id(profile_id)
        if not _is_int(expected_version):
            raise CoordinatorError(400, "invalid expectedVersion")
        clean = self._clean_policy(policy)
        with self._lock:
            now_utc = self._reconcile_locked()
            now_text = _format_utc(now_utc)
            now_local = now_utc.astimezone(self._tz)
            if type(profile_id) is not str or profile_id not in self._profiles:
                raise CoordinatorError(400, "invalid profile")
            if expected_version != self._version:
                raise CoordinatorError(409, "stale version")
            profile = self._profiles[profile_id]
            current = profile["policy"]
            if clean["revision"] != current["revision"]:
                raise CoordinatorError(400, "policy revision mismatch")
            if _settings(clean) == _settings(current):
                raise CoordinatorError(409, "policy unchanged")
            if current["revision"] >= reference.MAX_REVISION:
                raise CoordinatorError(409, "revision limit reached")
            new_profile_revision = current["revision"] + 1
            new_policy = self._make_policy(clean, new_profile_revision)
            new_version, profiles, devices, management = self._clone_persistent_locked()
            profile_new = profiles[profile_id]
            profile_new["policy"] = new_policy
            profile_new["history"].insert(
                0,
                {
                    "revision": new_profile_revision,
                    "action": "publish",
                    "restoredFrom": None,
                    "createdAt": now_text,
                    "policy": _clone_policy(new_policy),
                },
            )
            new_version += 1
            self._touch_profile_devices(
                devices, profiles, management, profile_id, new_version, now_local
            )
            self._append_audit(
                management,
                now_text,
                "publish",
                None,
                profile_id,
                f"revision {new_profile_revision}",
            )
            self._commit_persistent_locked(new_version, profiles, devices, management)
            return self._family_payload_locked()

    def restore_profile(self, profile_id, expected_version, revision):
        self._check_profile_id(profile_id)
        if not _is_int(expected_version):
            raise CoordinatorError(400, "invalid expectedVersion")
        if not _is_int(revision) or revision < 1:
            raise CoordinatorError(400, "invalid revision")
        with self._lock:
            now_utc = self._reconcile_locked()
            now_text = _format_utc(now_utc)
            now_local = now_utc.astimezone(self._tz)
            if type(profile_id) is not str or profile_id not in self._profiles:
                raise CoordinatorError(400, "invalid profile")
            if expected_version != self._version:
                raise CoordinatorError(409, "stale version")
            profile = self._profiles[profile_id]
            current = profile["policy"]
            entry = None
            for candidate in profile["history"]:
                if candidate["revision"] == revision:
                    entry = candidate
                    break
            if entry is None:
                raise CoordinatorError(404, "unknown revision")
            if _settings(entry["policy"]) == _settings(current):
                raise CoordinatorError(409, "policy unchanged")
            if current["revision"] >= reference.MAX_REVISION:
                raise CoordinatorError(409, "revision limit reached")
            new_profile_revision = current["revision"] + 1
            new_policy = self._make_policy(entry["policy"], new_profile_revision)
            new_version, profiles, devices, management = self._clone_persistent_locked()
            profile_new = profiles[profile_id]
            profile_new["policy"] = new_policy
            profile_new["history"].insert(
                0,
                {
                    "revision": new_profile_revision,
                    "action": "restore",
                    "restoredFrom": revision,
                    "createdAt": now_text,
                    "policy": _clone_policy(new_policy),
                },
            )
            new_version += 1
            self._touch_profile_devices(
                devices, profiles, management, profile_id, new_version, now_local
            )
            self._append_audit(
                management,
                now_text,
                "restore",
                None,
                profile_id,
                f"from revision {revision}",
            )
            self._commit_persistent_locked(new_version, profiles, devices, management)
            return self._family_payload_locked()

    def profile_publish(self, profile_id, expected_version, policy):
        return self.publish_profile(profile_id, expected_version, policy)

    def profile_restore(self, profile_id, expected_version, revision):
        return self.restore_profile(profile_id, expected_version, revision)

    # -- management operations --------------------------------------------
    def create_profile(self, name, copy_from, expected_version):
        if not _valid_profile_name(name):
            raise CoordinatorError(400, "invalid profile name")
        if type(copy_from) is not str:
            raise CoordinatorError(400, "invalid source profile")
        if not _is_int(expected_version):
            raise CoordinatorError(400, "invalid expectedVersion")
        with self._lock:
            now_utc = self._reconcile_locked()
            now_text = _format_utc(now_utc)
            if expected_version != self._version:
                raise CoordinatorError(409, "stale version")
            if copy_from not in self._profiles:
                raise CoordinatorError(404, "unknown profile")
            if len(self._profiles) >= MAX_PROFILES:
                raise CoordinatorError(409, "profile limit reached")
            for profile in self._profiles.values():
                if profile["name"].lower() == name.lower():
                    raise CoordinatorError(409, "profile name already exists")
            new_pid = f"custom-{len(self._profiles) - len(PROFILE_IDS) + 1}"
            new_policy = self._make_policy(self._profiles[copy_from]["policy"], 1)
            new_version, profiles, devices, management = self._clone_persistent_locked()
            profiles[new_pid] = {
                "id": new_pid,
                "name": name,
                "policy": new_policy,
                "history": [
                    {
                        "revision": 1,
                        "action": "initial",
                        "restoredFrom": None,
                        "createdAt": now_text,
                        "policy": _clone_policy(new_policy),
                    }
                ],
            }
            management["schedules"][new_pid] = {"windows": [], "holidays": []}
            new_version += 1
            self._append_audit(
                management,
                now_text,
                "create",
                None,
                new_pid,
                f"copied from {copy_from}",
            )
            self._commit_persistent_locked(new_version, profiles, devices, management)
            return self.manage()

    def rename_profile(self, profile_id, name, expected_version):
        if type(profile_id) is not str:
            raise CoordinatorError(400, "invalid profile")
        if not _valid_profile_name(name):
            raise CoordinatorError(400, "invalid profile name")
        if not _is_int(expected_version):
            raise CoordinatorError(400, "invalid expectedVersion")
        with self._lock:
            now_utc = self._reconcile_locked()
            now_text = _format_utc(now_utc)
            if expected_version != self._version:
                raise CoordinatorError(409, "stale version")
            if profile_id not in self._profiles:
                raise CoordinatorError(404, "unknown profile")
            if profile_id in _PROFILE_SET:
                raise CoordinatorError(400, "built-in profile cannot be renamed")
            profile = self._profiles[profile_id]
            if name == profile["name"]:
                raise CoordinatorError(409, "name unchanged")
            for other in self._profiles.values():
                if other["id"] != profile_id and other["name"].lower() == name.lower():
                    raise CoordinatorError(409, "profile name already exists")
            new_version, profiles, devices, management = self._clone_persistent_locked()
            profiles[profile_id]["name"] = name
            new_version += 1
            self._append_audit(
                management, now_text, "rename", None, profile_id, "profile renamed"
            )
            self._commit_persistent_locked(new_version, profiles, devices, management)
            return self.manage()

    def set_schedule(self, profile_id, windows, holidays, expected_version):
        if type(profile_id) is not str:
            raise CoordinatorError(400, "invalid profile")
        if not _is_int(expected_version):
            raise CoordinatorError(400, "invalid expectedVersion")
        normalized = self._normalize_schedule(windows, holidays)
        with self._lock:
            now_utc = self._reconcile_locked()
            now_text = _format_utc(now_utc)
            now_local = now_utc.astimezone(self._tz)
            if expected_version != self._version:
                raise CoordinatorError(409, "stale version")
            if profile_id not in self._profiles:
                raise CoordinatorError(404, "unknown profile")
            if normalized == self._management["schedules"][profile_id]:
                raise CoordinatorError(409, "schedule unchanged")
            new_version, profiles, devices, management = self._clone_persistent_locked()
            management["schedules"][profile_id] = normalized
            new_version += 1
            self._touch_profile_devices(
                devices, profiles, management, profile_id, new_version, now_local
            )
            self._append_audit(
                management,
                now_text,
                "schedule",
                None,
                profile_id,
                f"{len(normalized['windows'])} windows, {len(normalized['holidays'])} holidays",
            )
            self._commit_persistent_locked(new_version, profiles, devices, management)
            return self.manage()

    schedule = set_schedule

    def add_exception(self, label, service, minutes, expected_version):
        if type(label) is not str or label not in LABEL_PLATFORMS:
            raise CoordinatorError(400, "invalid label")
        if type(service) is not str or service not in SERVICE_IDS:
            raise CoordinatorError(400, "invalid service")
        if not _is_int(minutes) or not 1 <= minutes <= 120:
            raise CoordinatorError(400, "invalid minutes")
        if not _is_int(expected_version):
            raise CoordinatorError(400, "invalid expectedVersion")
        with self._lock:
            now_utc = self._reconcile_locked()
            now_text = _format_utc(now_utc)
            now_local = now_utc.astimezone(self._tz)
            if expected_version != self._version:
                raise CoordinatorError(409, "stale version")
            matches = [device for device in self._devices if device["label"] == label]
            if not matches:
                raise CoordinatorError(404, "unknown device")
            if matches[0]["status"] == "revoked":
                raise CoordinatorError(409, "device revoked")
            profile_id = matches[0]["profileId"]
            new_version, profiles, devices, management = self._clone_persistent_locked()
            management["exceptions"] = [
                entry
                for entry in management["exceptions"]
                if not (entry["label"] == label and entry["service"] == service)
            ]
            expires_at = _format_utc(
                now_utc + timedelta(minutes=minutes)
            )
            management["exceptions"].append(
                {
                    "id": uuid.uuid4().hex,
                    "label": label,
                    "service": service,
                    "expiresAt": expires_at,
                    "source": "admin",
                }
            )
            new_version += 1
            self._touch_device_label(
                devices, profiles, management, label, new_version, now_local
            )
            self._append_audit(
                management,
                now_text,
                "exception.add",
                label,
                profile_id,
                f"{service} for {minutes} min",
            )
            self._commit_persistent_locked(new_version, profiles, devices, management)
            return self.manage()

    def cancel_exception(self, exception_id, expected_version):
        if type(exception_id) is not str or not exception_id:
            raise CoordinatorError(400, "invalid exception id")
        if not _is_int(expected_version):
            raise CoordinatorError(400, "invalid expectedVersion")
        with self._lock:
            now_utc = self._reconcile_locked()
            now_text = _format_utc(now_utc)
            now_local = now_utc.astimezone(self._tz)
            if expected_version != self._version:
                raise CoordinatorError(409, "stale version")
            entry = None
            for candidate in self._management["exceptions"]:
                if candidate["id"] == exception_id:
                    entry = candidate
                    break
            if entry is None:
                raise CoordinatorError(404, "unknown exception")
            active = self._active_device_locked(entry["label"])
            profile_id = active["profileId"] if active is not None else None
            new_version, profiles, devices, management = self._clone_persistent_locked()
            management["exceptions"] = [
                item
                for item in management["exceptions"]
                if item["id"] != exception_id
            ]
            new_version += 1
            self._touch_device_label(
                devices, profiles, management, entry["label"], new_version, now_local
            )
            self._append_audit(
                management,
                now_text,
                "exception.cancel",
                entry["label"],
                profile_id,
                entry["service"],
            )
            self._commit_persistent_locked(new_version, profiles, devices, management)
            return self.manage()

    def decide_request(self, request_id, decision, expected_version):
        if type(request_id) is not str or not request_id:
            raise CoordinatorError(400, "invalid request id")
        if decision not in ("approve", "deny"):
            raise CoordinatorError(400, "invalid decision")
        if not _is_int(expected_version):
            raise CoordinatorError(400, "invalid expectedVersion")
        with self._lock:
            now_utc = self._reconcile_locked()
            now_text = _format_utc(now_utc)
            now_local = now_utc.astimezone(self._tz)
            if expected_version != self._version:
                raise CoordinatorError(409, "stale version")
            request = None
            for candidate in self._management["requests"]:
                if candidate["id"] == request_id:
                    request = candidate
                    break
            if request is None:
                raise CoordinatorError(404, "unknown request")
            if request["status"] != "pending":
                raise CoordinatorError(409, "request already resolved")
            active = self._active_device_locked(request["label"])
            if decision == "approve" and active is None:
                raise CoordinatorError(409, "device revoked")
            profile_id = active["profileId"] if active is not None else None
            new_version, profiles, devices, management = self._clone_persistent_locked()
            for item in management["requests"]:
                if item["id"] == request_id:
                    item["status"] = "approved" if decision == "approve" else "denied"
                    item["decidedAt"] = now_text
                    break
            new_version += 1
            if decision == "approve":
                management["exceptions"] = [
                    entry
                    for entry in management["exceptions"]
                    if not (
                        entry["label"] == request["label"]
                        and entry["service"] == request["service"]
                    )
                ]
                expires_at = _format_utc(
                    now_utc + timedelta(minutes=request["minutes"])
                )
                management["exceptions"].append(
                    {
                        "id": uuid.uuid4().hex,
                        "label": request["label"],
                        "service": request["service"],
                        "expiresAt": expires_at,
                        "source": "request",
                    }
                )
                self._touch_device_label(
                    devices,
                    profiles,
                    management,
                    request["label"],
                    new_version,
                    now_local,
                )
                action = "approve"
            else:
                action = "deny"
            self._trim_requests(management)
            self._append_audit(
                management,
                now_text,
                action,
                request["label"],
                profile_id,
                f"{request['service']} for {request['minutes']} min",
            )
            self._commit_persistent_locked(new_version, profiles, devices, management)
            return self.manage()

    # -- bulk and config operations ---------------------------------------
    def bulk_assign(self, labels, profile_id, expected_version):
        if type(labels) is not list or not labels:
            raise CoordinatorError(400, "invalid labels")
        cleaned_labels = []
        seen_labels = set()
        for label in labels:
            if type(label) is not str or label not in LABEL_PLATFORMS:
                raise CoordinatorError(400, "invalid label")
            if label in seen_labels:
                raise CoordinatorError(400, "duplicate label")
            seen_labels.add(label)
            cleaned_labels.append(label)
        self._check_profile_id(profile_id)
        if not _is_int(expected_version):
            raise CoordinatorError(400, "invalid expectedVersion")
        with self._lock:
            now_utc = self._reconcile_locked()
            now_text = _format_utc(now_utc)
            now_local = now_utc.astimezone(self._tz)
            if type(profile_id) is not str or profile_id not in self._profiles:
                raise CoordinatorError(400, "invalid profile")
            if expected_version != self._version:
                raise CoordinatorError(409, "stale version")
            devices_by_label = {}
            for label in cleaned_labels:
                matches = [d for d in self._devices if d["label"] == label]
                if not matches:
                    raise CoordinatorError(404, "unknown device")
                if matches[0]["status"] == "revoked":
                    raise CoordinatorError(409, "device revoked")
                devices_by_label[label] = matches[0]
            changed = [
                label
                for label in cleaned_labels
                if devices_by_label[label]["profileId"] != profile_id
            ]
            if not changed:
                raise CoordinatorError(409, "assignment unchanged")
            if self._version >= reference.MAX_REVISION:
                raise CoordinatorError(409, "revision limit reached")
            new_version, profiles, devices, management = self._clone_persistent_locked()
            new_version += 1
            for label in changed:
                target = next(dev for dev in devices if dev["label"] == label)
                old_profile = target["profileId"]
                target["profileId"] = profile_id
                target["targetRevision"] = new_version
                target["status"] = "pending"
                self._refresh_effective_cache(
                    devices, profiles, management, [label], now_local
                )
                self._append_audit(
                    management,
                    now_text,
                    "assign",
                    label,
                    profile_id,
                    f"{old_profile} to {profile_id}",
                )
            self._commit_persistent_locked(new_version, profiles, devices, management)
            return self.manage()

    def export_config(self):
        with self._lock:
            ordered_ids = list(PROFILE_IDS) + [
                f"custom-{index}"
                for index in range(1, len(self._profiles) - len(PROFILE_IDS) + 1)
            ]
            profiles = []
            for pid in ordered_ids:
                profile = self._profiles[pid]
                schedule = self._management["schedules"][pid]
                profiles.append(
                    {
                        "id": pid,
                        "name": profile["name"],
                        "policy": self._make_policy(profile["policy"], 1),
                        "schedule": {
                            "windows": copy.deepcopy(schedule["windows"]),
                            "holidays": copy.deepcopy(schedule["holidays"]),
                        },
                    }
                )
            return {"schema": _CONFIG_SCHEMA, "profiles": profiles}

    def restore_config(self, config, expected_version):
        if not _is_int(expected_version):
            raise CoordinatorError(400, "invalid expectedVersion")
        clean_profiles = self._validate_config(config)
        by_id = {entry["id"]: entry for entry in clean_profiles}
        with self._lock:
            now_utc = self._reconcile_locked()
            now_text = _format_utc(now_utc)
            now_local = now_utc.astimezone(self._tz)
            if expected_version != self._version:
                raise CoordinatorError(409, "stale version")
            modified = {}
            inserted_ids = []
            for entry in clean_profiles:
                pid = entry["id"]
                if pid in self._profiles:
                    existing = self._profiles[pid]
                    name_changed = entry["name"] != existing["name"]
                    policy_changed = _settings(entry["policy"]) != _settings(
                        existing["policy"]
                    )
                    schedule_changed = (
                        entry["schedule"] != self._management["schedules"][pid]
                    )
                    if name_changed or policy_changed or schedule_changed:
                        modified[pid] = (name_changed, policy_changed, schedule_changed)
                else:
                    inserted_ids.append(pid)
            if not modified and not inserted_ids:
                raise CoordinatorError(409, "config unchanged")
            proposed_names = {}
            for pid, existing in self._profiles.items():
                if pid in by_id:
                    proposed_names[pid] = by_id[pid]["name"]
                else:
                    proposed_names[pid] = existing["name"]
            for pid in inserted_ids:
                proposed_names[pid] = by_id[pid]["name"]
            if len(proposed_names) > MAX_PROFILES:
                raise CoordinatorError(409, "profile limit reached")
            seen_names = set()
            for name in proposed_names.values():
                lowered = name.lower()
                if lowered in seen_names:
                    raise CoordinatorError(409, "profile name already exists")
                seen_names.add(lowered)
            for pid, changes in modified.items():
                if changes[1] and (
                    self._profiles[pid]["policy"]["revision"]
                    >= reference.MAX_REVISION
                ):
                    raise CoordinatorError(409, "revision limit reached")
            if self._version >= reference.MAX_REVISION:
                raise CoordinatorError(409, "revision limit reached")
            new_version, profiles, devices, management = self._clone_persistent_locked()
            new_version += 1
            affected_profiles = set()
            for entry in clean_profiles:
                pid = entry["id"]
                if pid in profiles:
                    profile = profiles[pid]
                    name_changed, policy_changed, schedule_changed = modified.get(
                        pid, (False, False, False)
                    )
                    if name_changed:
                        profile["name"] = entry["name"]
                    if policy_changed:
                        new_revision = profile["policy"]["revision"] + 1
                        new_policy = self._make_policy(entry["policy"], new_revision)
                        profile["policy"] = new_policy
                        profile["history"].insert(
                            0,
                            {
                                "revision": new_revision,
                                "action": "publish",
                                "restoredFrom": None,
                                "createdAt": now_text,
                                "policy": _clone_policy(new_policy),
                            },
                        )
                    if schedule_changed:
                        management["schedules"][pid] = copy.deepcopy(
                            entry["schedule"]
                        )
                    if policy_changed or schedule_changed:
                        affected_profiles.add(pid)
                else:
                    new_policy = self._make_policy(entry["policy"], 1)
                    profiles[pid] = {
                        "id": pid,
                        "name": entry["name"],
                        "policy": new_policy,
                        "history": [
                            {
                                "revision": 1,
                                "action": "initial",
                                "restoredFrom": None,
                                "createdAt": now_text,
                                "policy": _clone_policy(new_policy),
                            }
                        ],
                    }
                    management["schedules"][pid] = copy.deepcopy(entry["schedule"])
            for pid in affected_profiles:
                self._touch_profile_devices(
                    devices, profiles, management, pid, new_version, now_local
                )
            changed_ids = list(modified.keys()) + list(inserted_ids)
            audit_profile = changed_ids[0] if len(changed_ids) == 1 else None
            self._append_audit(
                management,
                now_text,
                "config.restore",
                None,
                audit_profile,
                f"{len(modified)} updated, {len(inserted_ids)} added",
            )
            self._commit_persistent_locked(new_version, profiles, devices, management)
            return self.manage()

    # -- device operations ----------------------------------------------
    def pair(self, code, platform):
        with self._lock:
            now_utc = self._reconcile_locked()
            now_text = _format_utc(now_utc)
            now_local = now_utc.astimezone(self._tz)
            self._prune_invites()
            if self._too_many_failures():
                raise CoordinatorError(429, "too many attempts")
            if (
                type(code) is not str
                or len(code) != 6
                or not all(ch in _DIGITS for ch in code)
                or type(platform) is not str
                or platform not in PLATFORMS
            ):
                self._record_failure()
                raise CoordinatorError(400, "invalid pairing request")
            invite = self._invites.get(code)
            if invite is None:
                self._record_failure()
                raise CoordinatorError(400, "invalid or expired code")
            if invite["platform"] != platform:
                self._record_failure()
                raise CoordinatorError(400, "wrong platform")
            label = invite["label"]
            if self._active_device_locked(label) is not None:
                raise CoordinatorError(409, "device already paired")
            new_version, profiles, devices, management = self._clone_persistent_locked()
            devices = [
                device
                for device in devices
                if not (device["label"] == label and device["status"] == "revoked")
            ]
            self._cleanup_label_management(management, label, now_text)
            management["pairings"][label] = uuid.uuid4().hex
            token, digest = self._new_token_locked()
            device = {
                "label": label,
                "platform": platform,
                "profileId": "home",
                "targetRevision": new_version,
                "lastRevision": 0,
                "status": "pending",
                "lastSyncAt": None,
                "tokenDigest": digest,
            }
            devices.append(device)
            self._refresh_effective_cache(
                devices, profiles, management, [label], now_local
            )
            self._append_audit(
                management, now_text, "pair", label, "home", "paired"
            )
            new_invites = copy.deepcopy(self._invites)
            del new_invites[code]
            self._persist_payload_locked(new_version, profiles, devices, management)
            self._version = new_version
            self._profiles = profiles
            self._devices = devices
            self._management = management
            self._invites = new_invites
            self._used_token_digests.add(digest)
            self._pair_failures.clear()
            return {
                "token": token,
                "label": label,
                "policy": self._device_policy_locked(
                    device, profiles, management, now_local
                ),
            }

    def authenticate(self, token):
        with self._lock:
            self._device_for_token_locked(token)
            return {"ok": True}

    def sync(self, token):
        with self._lock:
            self._device_for_token_locked(token)
            now_utc = self._reconcile_locked()
            device = self._device_for_token_locked(token)
            now_local = now_utc.astimezone(self._tz)
            return {"policy": self._device_policy_locked(device, now_local=now_local)}

    def ack(self, token, revision):
        if not _is_int(revision) or revision < 1:
            raise CoordinatorError(400, "invalid revision")
        with self._lock:
            self._device_for_token_locked(token)
            now_utc = self._reconcile_locked()
            device = self._device_for_token_locked(token)
            if revision != device["targetRevision"]:
                raise CoordinatorError(409, "stale revision")
            timestamp = _format_utc(now_utc)
            if self._store is not None:
                try:
                    self._store.update_ack(
                        device["label"], device["tokenDigest"], revision, timestamp
                    )
                except StorageError as exc:
                    raise CoordinatorError(500, str(exc)) from exc
                except Exception as exc:
                    raise CoordinatorError(500, "storage write failed") from exc
            device["lastRevision"] = revision
            device["status"] = "synced"
            device["lastSyncAt"] = timestamp
            return {"ok": True}

    def unpair(self, token):
        with self._lock:
            self._device_for_token_locked(token)
            now_utc = self._reconcile_locked()
            now_text = _format_utc(now_utc)
            device = self._device_for_token_locked(token)
            label = device["label"]
            profile_id = device["profileId"]
            new_version, profiles, devices, management = self._clone_persistent_locked()
            target = next(dev for dev in devices if dev["label"] == label)
            target["status"] = "revoked"
            target["tokenDigest"] = None
            self._cleanup_label_management(management, label, now_text)
            self._append_audit(
                management, now_text, "unpair", label, profile_id, "unpaired"
            )
            self._commit_persistent_locked(new_version, profiles, devices, management)
            self._invalidate_invites_for_label_locked(label)
            return {"ok": True}

    def request(self, token, service, minutes):
        with self._lock:
            device = self._device_for_token_locked(token)
            if type(service) is not str or service not in SERVICE_IDS:
                raise CoordinatorError(400, "invalid service")
            if not _is_int(minutes) or not 1 <= minutes <= 120:
                raise CoordinatorError(400, "invalid minutes")
            now_utc = self._reconcile_locked()
            now_text = _format_utc(now_utc)
            device = self._device_for_token_locked(token)
            label = device["label"]
            for entry in self._management["requests"]:
                if (
                    entry["label"] == label
                    and entry["service"] == service
                    and entry["status"] == "pending"
                ):
                    raise CoordinatorError(409, "request already pending")
            management = copy.deepcopy(self._management)
            scope = self._management["pairings"][label]
            management["requests"].insert(
                0,
                {
                    "id": f"{scope}:{uuid.uuid4().hex}",
                    "label": label,
                    "service": service,
                    "minutes": minutes,
                    "status": "pending",
                    "createdAt": now_text,
                    "decidedAt": None,
                },
            )
            self._trim_requests(management)
            self._append_audit(
                management,
                now_text,
                "request",
                label,
                device["profileId"],
                f"{service} for {minutes} min",
            )
            self._commit_persistent_locked(
                self._version, self._profiles, self._devices, management
            )
            return {"ok": True, "status": "pending"}

    def request_status(self, token):
        with self._lock:
            self._device_for_token_locked(token)
            now_utc = self._reconcile_locked()
            now_text = _format_utc(now_utc)
            device = self._device_for_token_locked(token)
            label = device["label"]
            scope = self._management["pairings"][label]
            prefix = scope + ":"
            requests = []
            seen_services = set()
            for entry in self._management["requests"]:
                if entry["label"] != label:
                    continue
                if type(entry["id"]) is not str or not entry["id"].startswith(prefix):
                    continue
                service = entry["service"]
                if service in seen_services:
                    continue
                seen_services.add(service)
                requests.append(
                    {
                        "service": service,
                        "minutes": entry["minutes"],
                        "status": entry["status"],
                        "createdAt": entry["createdAt"],
                        "decidedAt": entry["decidedAt"],
                    }
                )
                if len(requests) >= 5:
                    break
            exceptions = [
                {
                    "service": entry["service"],
                    "expiresAt": entry["expiresAt"],
                    "source": entry["source"],
                }
                for entry in self._management["exceptions"]
                if entry["label"] == label
            ]
            return {"now": now_text, "requests": requests, "exceptions": exceptions}
