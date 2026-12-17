#!/usr/bin/env python3
"""Test-only loopback step driver for the synthetic family QA flow.

It owns one temporary ``backend/console.py`` child backed by a private SQLite
path, binds one threaded loopback step listener per configured native
participant, and drives the multi-profile admin API.  Invite codes and device
tokens are never logged.
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

DRIVER_HOST = "127.0.0.1"
ADMIN_HOST = "127.0.0.1"
DEFAULT_ADMIN_PORT = 18745
DEFAULT_DEVICE_PORT = 18744
HTTP_TIMEOUT_SECONDS = 8.0
STARTUP_TIMEOUT_SECONDS = 20.0
SHUTDOWN_TIMEOUT_SECONDS = 5.0
PHASE_TIMEOUT_SECONDS = 195.0
DRAIN_SECONDS = 1.0
PENDING_CHECK_SECONDS = 5.0
FLUSH_SECONDS = 2.0
MAX_DRIVER_REQUEST_BYTES = 4096
MAX_ADMIN_REQUEST_BYTES = 16384
MAX_ADMIN_RESPONSE_BYTES = 262144
POLICY_SCHEMA = "kidfw.lab/1"
MAX_REVISION = 2147483647
PROFILE_IDS = ("home", "study", "weekend")
PROFILE_NAMES = {"home": "Home", "study": "Study", "weekend": "Weekend"}
SERVICE_KEYS = ("facebook", "instagram", "youtube", "zalo", "tiktok")
POLICY_KEYS = (
    "schema",
    "revision",
    "startHour",
    "endHour",
    "downtimeEnabled",
    "services",
)
HISTORY_KEYS = ("revision", "action", "restoredFrom", "createdAt", "policy")
PROFILE_KEYS = ("id", "name", "policy", "history")
DEVICE_KEYS = (
    "label",
    "platform",
    "profileId",
    "targetRevision",
    "lastRevision",
    "status",
    "lastSyncAt",
)
STATE_KEYS = ("version", "profiles", "devices", "persistent")
DEVICE_STATUSES = {"synced", "pending", "revoked"}
HISTORY_ACTIONS = {"initial", "publish", "restore"}
STEPS = ("begin", "ready", "await", "allowed", "restored", "offline",
         "recovered", "done")
AWAIT_STAGES = {"ready", "allowed", "offline", "recovered"}
ISO_Z_RE = re.compile(
    r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"(?:\.[0-9]+)?Z$"
)

LABEL_PLATFORM = {
    "Pixel 3": "android",
    "Pixel 6": "android",
    "iPhone SE": "ios",
    "iPhone 16": "ios",
    "iPhone 17 Pro Max": "ios",
    "iPad Air": "ios",
    "iPad Pro": "ios",
}


class DriverError(Exception):
    def __init__(self, reason: str, status: int = 409) -> None:
        super().__init__(reason)
        self.reason = reason
        self.status = status


class StopRequested(Exception):
    pass


def _reject_json_constant(value):
    raise ValueError("invalid json constant")


def _no_duplicate_keys(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError("duplicate json key")
        out[key] = value
    return out


def _parse_json_bytes(raw: bytes):
    return json.loads(
        raw.decode("utf-8"),
        parse_constant=_reject_json_constant,
        object_pairs_hook=_no_duplicate_keys,
    )


def emit_error(reason: str) -> None:
    line = json.dumps({"error": reason}, ensure_ascii=False,
                      separators=(",", ":"))
    sys.stderr.write(line + "\n")
    sys.stderr.flush()


def emit_event(event: str, phase: str, **fields) -> None:
    payload = {"event": event, "phase": phase}
    payload.update(fields)
    line = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    sys.stdout.write(line + "\n")
    sys.stdout.flush()


def _is_int(value):
    return type(value) is int


def _require(condition, reason: str, status: int = 424) -> None:
    if not condition:
        raise DriverError(reason, status)


def _is_iso_z(value):
    return type(value) is str and bool(ISO_Z_RE.fullmatch(value))


def _validate_policy(policy, reason: str = "family state invalid") -> dict:
    _require(type(policy) is dict, reason)
    _require(set(policy.keys()) == set(POLICY_KEYS), reason)
    _require(policy.get("schema") == POLICY_SCHEMA, reason)
    revision = policy.get("revision")
    _require(_is_int(revision) and 1 <= revision <= MAX_REVISION, reason)
    start_hour = policy.get("startHour")
    end_hour = policy.get("endHour")
    _require(_is_int(start_hour) and 0 <= start_hour <= 23, reason)
    _require(_is_int(end_hour) and 0 <= end_hour <= 23, reason)
    _require(start_hour != end_hour, reason)
    _require(type(policy.get("downtimeEnabled")) is bool, reason)
    services = policy.get("services")
    _require(type(services) is dict, reason)
    _require(set(services.keys()) == set(SERVICE_KEYS), reason)
    for key in SERVICE_KEYS:
        _require(services.get(key) in ("allow", "limit"), reason)
    return policy


def _validate_history_entry(entry, reason: str = "family state invalid") -> dict:
    _require(type(entry) is dict, reason)
    _require(set(entry.keys()) == set(HISTORY_KEYS), reason)
    revision = entry.get("revision")
    _require(_is_int(revision) and 1 <= revision <= MAX_REVISION, reason)
    action = entry.get("action")
    _require(action in HISTORY_ACTIONS, reason)
    restored_from = entry.get("restoredFrom")
    if action == "restore":
        _require(_is_int(restored_from) and restored_from >= 1, reason)
    else:
        _require(restored_from is None, reason)
    _require(_is_iso_z(entry.get("createdAt")), reason)
    policy = _validate_policy(entry.get("policy"), reason)
    _require(policy["revision"] == revision, reason)
    return entry


def validate_family(data) -> dict:
    reason = "family state invalid"
    _require(type(data) is dict, reason)
    _require(set(data.keys()) == set(STATE_KEYS), reason)
    version = data.get("version")
    _require(_is_int(version) and 1 <= version <= MAX_REVISION, reason)
    _require(data.get("persistent") is True, reason)
    profiles = data.get("profiles")
    _require(type(profiles) is list and len(profiles) == len(PROFILE_IDS),
             reason)
    seen_ids = set()
    for profile in profiles:
        _require(type(profile) is dict, reason)
        _require(set(profile.keys()) == set(PROFILE_KEYS), reason)
        pid = profile.get("id")
        _require(pid in PROFILE_IDS and pid not in seen_ids, reason)
        seen_ids.add(pid)
        _require(profile.get("name") == PROFILE_NAMES[pid], reason)
        policy = _validate_policy(profile.get("policy"), reason)
        history = profile.get("history")
        _require(type(history) is list and len(history) >= 1, reason)
        previous_revision = None
        for entry in history:
            _validate_history_entry(entry, reason)
            entry_revision = entry["revision"]
            if previous_revision is not None:
                _require(entry_revision < previous_revision, reason)
            previous_revision = entry_revision
        _require(history[0]["revision"] == policy["revision"], reason)
        _require(history[0]["policy"] == policy, reason)
    _require(seen_ids == set(PROFILE_IDS), reason)
    devices = data.get("devices")
    _require(type(devices) is list, reason)
    labels = set()
    for device in devices:
        _require(type(device) is dict, reason)
        _require(set(device.keys()) == set(DEVICE_KEYS), reason)
        label = device.get("label")
        _require(label in LABEL_PLATFORM and label not in labels, reason)
        labels.add(label)
        _require(device.get("platform") == LABEL_PLATFORM[label], reason)
        _require(device.get("profileId") in PROFILE_IDS, reason)
        target = device.get("targetRevision")
        last = device.get("lastRevision")
        _require(_is_int(target) and 1 <= target <= MAX_REVISION, reason)
        _require(_is_int(last) and 0 <= last <= MAX_REVISION, reason)
        status = device.get("status")
        _require(status in DEVICE_STATUSES, reason)
        sync_at = device.get("lastSyncAt")
        _require(sync_at is None or _is_iso_z(sync_at), reason)
        if status == "synced":
            _require(last == target, reason)
        elif status == "pending":
            _require(last < target, reason)
        else:
            _require(last <= target, reason)
    return data


def profiles_map(state: dict) -> dict:
    return {profile["id"]: profile for profile in state["profiles"]}


def devices_map(state: dict) -> dict:
    return {device["label"]: device for device in state["devices"]}


def facebook_rule(state: dict, profile_id: str) -> str:
    return profiles_map(state)[profile_id]["policy"]["services"]["facebook"]


def state_summary(state: dict) -> dict:
    profiles = {}
    for profile in state["profiles"]:
        policy = profile["policy"]
        top = profile["history"][0]
        profiles[profile["id"]] = {
            "name": profile["name"],
            "revision": policy["revision"],
            "facebook": policy["services"]["facebook"],
            "historyCount": len(profile["history"]),
            "topAction": top["action"],
            "topRevision": top["revision"],
        }
    devices = {}
    for device in state["devices"]:
        devices[device["label"]] = {
            "platform": device["platform"],
            "profileId": device["profileId"],
            "targetRevision": device["targetRevision"],
            "lastRevision": device["lastRevision"],
            "status": device["status"],
            "hasLastSync": device["lastSyncAt"] is not None,
        }
    return {
        "version": state["version"],
        "persistent": state["persistent"],
        "profiles": profiles,
        "devices": devices,
    }


class AdminClient:
    def __init__(self, port: int) -> None:
        self.port = port

    def request(self, method: str, path: str, payload=None,
                timeout: float = HTTP_TIMEOUT_SECONDS) -> dict:
        headers = {
            "Host": f"127.0.0.1:{self.port}",
            "Accept": "application/json",
            "Connection": "close",
            "Origin": f"http://127.0.0.1:{self.port}",
        }
        body = None
        if payload is not None:
            try:
                body = json.dumps(
                    payload, ensure_ascii=False, separators=(",", ":")
                ).encode("utf-8")
            except (TypeError, ValueError, UnicodeError):
                raise DriverError("admin request invalid", 424) from None
            if len(body) > MAX_ADMIN_REQUEST_BYTES:
                raise DriverError("admin request too large", 424)
            headers["Content-Type"] = "application/json"
            headers["Content-Length"] = str(len(body))
            headers["X-Kidfw-Lab"] = "1"
        conn = None
        try:
            conn = HTTPConnection(ADMIN_HOST, self.port, timeout=timeout)
            conn.request(method, path, body=body, headers=headers)
            response = conn.getresponse()
            status = response.status
            raw = response.read(MAX_ADMIN_RESPONSE_BYTES + 1)
        except (OSError, HTTPException, ValueError):
            raise DriverError(f"admin {path} unavailable", 424) from None
        finally:
            if conn is not None:
                try:
                    conn.close()
                except OSError:
                    pass
        if status != 200:
            raise DriverError(f"admin {path} status {status}", 424)
        if len(raw) > MAX_ADMIN_RESPONSE_BYTES:
            raise DriverError("admin response too large", 424)
        try:
            data = _parse_json_bytes(raw)
        except (UnicodeError, ValueError, RecursionError):
            raise DriverError("admin response invalid", 424) from None
        if type(data) is not dict:
            raise DriverError("admin response invalid", 424)
        return data


class Participant:
    def __init__(self, label: str, port: int, profile: str) -> None:
        self.label = label
        self.port = port
        self.profile = profile
        self.platform = LABEL_PLATFORM[label]
        self.stage = "new"
        self.begin_revision = None
        self.assigned_target = None
        self.allow_target = None
        self.restore_target = None
        self.recovery_target = None
        self.limit_target = None
        self.await_target = 0


class Orchestrator:
    def __init__(self, args) -> None:
        self.participants = [
            Participant(label, port, profile)
            for label, port, profile in args.participant
        ]
        self.by_label = {p.label: p for p in self.participants}
        self.admin_port = args.admin_port
        self.device_port = args.device_port
        self.db_path = args.db
        self.admin = AdminClient(args.admin_port)
        self.admin_lock = threading.Lock()
        self.root = Path(__file__).resolve().parent.parent
        self.console = self.root / "backend" / "console.py"
        self.cond = threading.Condition(threading.RLock())
        self.stop_event = threading.Event()
        self.fatal = None
        self.phase = "startup"
        self.last_summary = None
        self.proc = None
        self.bound_servers = []
        self.running_servers = []
        self.server_threads = []
        self.configured_profiles = [
            pid for pid in PROFILE_IDS
            if any(p.profile == pid for p in self.participants)
        ]

    # -- small helpers ---------------------------------------------------
    def _check_alive(self) -> None:
        if self.stop_event.is_set():
            raise StopRequested()
        with self.cond:
            if self.fatal is not None:
                raise DriverError(self.fatal)

    def fatal_async(self, reason: str) -> None:
        with self.cond:
            if self.fatal is None:
                self.fatal = reason
            self.cond.notify_all()

    def _admin_call(self, method: str, path: str, payload=None,
                    timeout: float = HTTP_TIMEOUT_SECONDS) -> dict:
        with self.admin_lock:
            return self.admin.request(method, path, payload=payload,
                                      timeout=timeout)

    def _get_family(self, timeout: float = HTTP_TIMEOUT_SECONDS) -> dict:
        raw = self._admin_call("GET", "/api/family", timeout=timeout)
        state = validate_family(raw)
        with self.cond:
            self.last_summary = state_summary(state)
        return state

    def _invite(self, label: str, platform: str) -> str:
        response = self._admin_call(
            "POST", "/api/invite",
            {"label": label, "platform": platform},
        )
        code = response.get("code")
        _require(type(code) is str and len(code) == 6 and code.isascii()
                 and code.isdigit(), "invite response invalid")
        return code

    def _sleep_interruptible(self, seconds: float) -> None:
        deadline = time.monotonic() + seconds
        while True:
            self._check_alive()
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return
            with self.cond:
                self.cond.wait(min(remaining, 0.2))

    def _sleep_until(self, deadline: float) -> None:
        while True:
            self._check_alive()
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return
            with self.cond:
                self.cond.wait(min(remaining, 0.2))

    def _log_state(self, event: str, state: dict) -> None:
        summary = state_summary(state)
        with self.cond:
            self.last_summary = summary
            phase = self.phase
        emit_event(
            event, phase,
            version=summary["version"],
            profiles=summary["profiles"],
            devices=summary["devices"],
        )

    def _log_admin(self, event: str, state: dict, **fields) -> None:
        summary = state_summary(state)
        with self.cond:
            self.last_summary = summary
            phase = self.phase
        payload = {
            "version": summary["version"],
            "profiles": summary["profiles"],
            "devices": summary["devices"],
        }
        payload.update(fields)
        emit_event(event, phase, **payload)

    def _emit_marker(self, label: str, step: str, revision,
                     phase: str, summary) -> None:
        fields = {"label": label, "step": step}
        if revision is not None:
            fields["revision"] = revision
        if summary is not None:
            fields["version"] = summary.get("version")
            device = summary.get("devices", {}).get(label)
            if device is not None:
                fields["device"] = device
        emit_event("marker", phase, **fields)

    # -- child console lifecycle ----------------------------------------
    def start_console(self) -> dict:
        self._check_alive()
        _require(self.console.is_file(), "console missing", 424)
        cmd = [
            sys.executable,
            "-B",
            str(self.console),
            "--db",
            self.db_path,
            "--admin-port",
            str(self.admin_port),
            "--device-port",
            str(self.device_port),
        ]
        try:
            self.proc = subprocess.Popen(
                cmd,
                cwd=str(self.root),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                close_fds=True,
            )
        except OSError:
            self.proc = None
            raise DriverError("console start failed", 424) from None
        deadline = time.monotonic() + STARTUP_TIMEOUT_SECONDS
        while True:
            self._check_alive()
            proc = self.proc
            if proc is None:
                raise DriverError("console not running", 424)
            if proc.poll() is not None:
                code = proc.returncode
                self.proc = None
                raise DriverError(f"console exited code {code}", 424)
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise DriverError("console startup timeout", 424)
            try:
                return self._get_family(
                    timeout=min(HTTP_TIMEOUT_SECONDS, max(0.05, remaining))
                )
            except DriverError:
                pass
            self._sleep_interruptible(min(0.15, max(0.0, deadline
                                                      - time.monotonic())))

    def _stop_console(self) -> None:
        proc = self.proc
        self.proc = None
        if proc is None:
            return
        if proc.poll() is None:
            try:
                proc.terminate()
            except OSError:
                pass
            try:
                proc.wait(timeout=SHUTDOWN_TIMEOUT_SECONDS)
            except subprocess.TimeoutExpired:
                try:
                    proc.kill()
                except OSError:
                    pass
                try:
                    proc.wait(timeout=SHUTDOWN_TIMEOUT_SECONDS)
                except subprocess.TimeoutExpired:
                    pass
        else:
            try:
                proc.wait(timeout=0.1)
            except (subprocess.TimeoutExpired, OSError):
                pass

    # -- listener lifecycle ---------------------------------------------
    def start_listeners(self) -> None:
        try:
            for participant in self.participants:
                server = DriverHTTPServer(
                    (DRIVER_HOST, participant.port), self, participant.label
                )
                self.bound_servers.append(server)
        except OSError:
            raise DriverError("cannot bind participant port", 424) from None
        for server in self.bound_servers:
            thread = threading.Thread(
                target=server.serve_forever,
                kwargs={"poll_interval": 0.2},
                daemon=True,
            )
            thread.start()
            self.running_servers.append(server)
            self.server_threads.append(thread)

    def cleanup(self) -> None:
        self._stop_console()
        for server in self.running_servers:
            try:
                server.shutdown()
            except Exception:
                pass
        for server in self.bound_servers:
            try:
                server.server_close()
            except Exception:
                pass
        for thread in self.server_threads:
            try:
                thread.join(timeout=1.0)
            except Exception:
                pass
        self.running_servers = []
        self.bound_servers = []
        self.server_threads = []

    # -- HTTP step operations -------------------------------------------
    def handle_step(self, label: str, step: str) -> dict:
        participant = self.by_label[label]
        if step == "begin":
            return self._step_begin(participant)
        if step == "ready":
            return self._step_ready(participant)
        if step == "await":
            return self._step_await(participant)
        if step == "allowed":
            return self._step_marker(participant, "allowed", "ready",
                                     "allow_target")
        if step == "restored":
            return self._step_marker(participant, "restored", "allowed",
                                     "restore_target")
        if step == "offline":
            return self._step_offline(participant)
        if step == "recovered":
            return self._step_marker(participant, "recovered", "offline",
                                     "recovery_target")
        if step == "done":
            return self._step_marker(participant, "done", "recovered",
                                     "limit_target")
        raise DriverError("unknown step", 400)

    def _step_begin(self, p: Participant) -> dict:
        with self.cond:
            if p.stage != "new":
                raise DriverError("step out of order", 409)
            p.stage = "beginning"
        state0 = self._get_family()
        self._validate_pre_begin_state(state0)
        _require(p.label not in devices_map(state0),
                 "label already present", 409)
        code = self._invite(p.label, p.platform)
        state1 = self._get_family()
        _require(state1["version"] == state0["version"],
                 "invite changed version")
        _require(profiles_map(state1) == profiles_map(state0),
                 "invite changed profiles")
        _require(p.label not in devices_map(state1),
                 "invite created device")
        before_devices = devices_map(state0)
        after_devices = devices_map(state1)
        for label, old in before_devices.items():
            new = after_devices.get(label)
            if new is None:
                continue
            _require(
                new["profileId"] == old["profileId"]
                and new["targetRevision"] == old["targetRevision"]
                and new["platform"] == old["platform"],
                "invite changed device state",
            )
        home_revision = profiles_map(state1)["home"]["policy"]["revision"]
        revision = state1["version"]
        _require(revision == home_revision, "initial revision mismatch")
        with self.cond:
            p.begin_revision = revision
            p.stage = "begin"
            p.await_target = 0
            self.last_summary = state_summary(state1)
            phase = self.phase
            summary = self.last_summary
        emit_event(
            "marker", phase,
            label=p.label, step="begin", revision=revision,
            version=summary["version"], profiles=summary["profiles"],
            devices=summary["devices"],
        )
        return {"label": p.label, "code": code, "revision": revision}

    def _step_ready(self, p: Participant) -> dict:
        with self.cond:
            if p.stage != "begin":
                raise DriverError("step out of order", 409)
            p.stage = "ready"
            p.await_target = 0
            phase = self.phase
            summary = self.last_summary
            self.cond.notify_all()
        self._emit_marker(p.label, "ready", p.begin_revision, phase, summary)
        return {"ok": True}

    def _step_await(self, p: Participant) -> dict:
        with self.cond:
            if p.stage not in AWAIT_STAGES:
                raise DriverError("step out of order", 409)
            return {"revision": p.await_target}

    def _step_marker(self, p: Participant, step: str,
                     expected_stage: str, target_attr: str) -> dict:
        with self.cond:
            if p.stage != expected_stage:
                raise DriverError("step out of order", 409)
            if p.await_target <= 0:
                raise DriverError("step out of order", 409)
            expected_target = getattr(p, target_attr)
            if expected_target is None or p.await_target != expected_target:
                raise DriverError("stale await revision", 409)
            revision = p.await_target
            p.await_target = 0
            p.stage = step
            phase = self.phase
            summary = self.last_summary
            self.cond.notify_all()
        self._emit_marker(p.label, step, revision, phase, summary)
        return {"ok": True}

    def _step_offline(self, p: Participant) -> dict:
        with self.cond:
            if p.stage != "restored":
                raise DriverError("step out of order", 409)
            p.await_target = 0
            p.stage = "offline"
            phase = self.phase
            summary = self.last_summary
            self.cond.notify_all()
        self._emit_marker(p.label, "offline", p.restore_target, phase, summary)
        return {"ok": True}

    # -- state / isolation validation -----------------------------------
    def _validate_pre_begin_state(self, state: dict) -> None:
        _require(state["version"] == 1, "fresh version required")
        for pid in PROFILE_IDS:
            profile = profiles_map(state)[pid]
            _require(profile["policy"]["revision"] == 1,
                     "initial profile revision mismatch")
            _require(profile["policy"]["services"]["facebook"] == "limit",
                     "initial profile rule not limit")
            _require(len(profile["history"]) == 1
                     and profile["history"][0]["action"] == "initial"
                     and profile["history"][0]["revision"] == 1,
                     "initial profile history invalid")

    def _validate_initial_fresh(self, state: dict) -> None:
        self._validate_pre_begin_state(state)
        _require(state["devices"] == [], "persistent database not fresh")

    def _validate_profile_rules(self, state: dict,
                                overrides: dict) -> None:
        expected = {pid: "limit" for pid in PROFILE_IDS}
        expected.update(overrides)
        for pid in PROFILE_IDS:
            _require(facebook_rule(state, pid) == expected[pid],
                     f"profile rule mismatch: {pid}")

    def _validate_ready_state(self, state: dict) -> None:
        self._validate_pre_begin_state(state)
        devices = devices_map(state)
        _require(set(devices.keys()) == set(self.by_label.keys()),
                 "unexpected device set")
        for p in self.participants:
            device = devices[p.label]
            _require(device["platform"] == p.platform,
                     "device platform mismatch")
            _require(device["profileId"] == "home",
                     "device initial profile not home")
            _require(device["targetRevision"] == p.begin_revision,
                     "device initial target mismatch")
            _require(device["lastRevision"] == p.begin_revision,
                     "initial ack not verified")
            _require(device["status"] == "synced",
                     "initial ack status not synced")
            _require(device["lastSyncAt"] is not None,
                     "initial ack timestamp missing")

    def _map_targets(self, state: dict, attr: str) -> None:
        devices = devices_map(state)
        for p in self.participants:
            device = devices.get(p.label)
            _require(device is not None, "participant device missing")
            _require(device["profileId"] == p.profile,
                     "device profile mismatch")
            target = device["targetRevision"]
            _require(_is_int(target) and target >= 1,
                     "device target invalid")
            setattr(p, attr, target)

    def _release_await(self, target_attr: str, expected_stage: str,
                       phase_name: str) -> None:
        with self.cond:
            self.phase = phase_name
            for p in self.participants:
                _require(p.stage == expected_stage,
                         "participant not ready for release")
                target = getattr(p, target_attr)
                _require(_is_int(target) and target >= 1,
                         "release target invalid")
                p.await_target = target
            summary = self.last_summary
            self.cond.notify_all()
        targets = {p.label: getattr(p, target_attr)
                   for p in self.participants}
        emit_event(
            "release", phase_name,
            targets=targets,
            version=summary["version"] if summary else None,
            devices=summary["devices"] if summary else None,
        )

    def _validate_acks(self, state: dict, target_attr: str,
                       rule: str, label: str) -> None:
        overrides = {pid: rule for pid in self.configured_profiles}
        self._validate_profile_rules(state, overrides)
        devices = devices_map(state)
        _require(set(devices.keys()) == set(self.by_label.keys()),
                 "unexpected device set")
        for p in self.participants:
            device = devices[p.label]
            target = getattr(p, target_attr)
            _require(device["profileId"] == p.profile,
                     "device profile mismatch")
            _require(device["targetRevision"] == target,
                     "target revision mismatch")
            _require(device["status"] == "synced",
                     "device ack status not synced")
            _require(device["lastRevision"] == target,
                     "device ack revision not verified")
            _require(device["lastSyncAt"] is not None,
                     "device ack timestamp missing")
            _require(_is_iso_z(device["lastSyncAt"]),
                     "device ack timestamp invalid")

    # -- admin mutations -------------------------------------------------
    def _apply_profile_change(self, pid: str, target_rule: str,
                              restore_rev, event_name: str) -> dict:
        state = self._get_family()
        before_profiles = copy.deepcopy(profiles_map(state))
        before_devices = copy.deepcopy(devices_map(state))
        old_profile = before_profiles[pid]
        old_rev = old_profile["policy"]["revision"]
        old_rule = old_profile["policy"]["services"]["facebook"]
        _require(old_rule != target_rule, "profile publish would be a no-op")
        exp_version = state["version"]
        new_profile_rev = old_rev + 1
        _require(new_profile_rev <= MAX_REVISION, "revision limit reached")
        if restore_rev is None:
            policy = copy.deepcopy(old_profile["policy"])
            policy["services"]["facebook"] = target_rule
            _require(policy["revision"] == old_rev,
                     "policy revision mismatch")
            expected_policy = copy.deepcopy(policy)
            expected_policy["revision"] = new_profile_rev
            endpoint = "/api/profile/publish"
            payload = {
                "profileId": pid,
                "expectedVersion": exp_version,
                "policy": policy,
            }
            action = "publish"
            restored_from = None
        else:
            entry = None
            for item in old_profile["history"]:
                if item["revision"] == restore_rev:
                    entry = item
                    break
            _require(entry is not None, "restore revision missing")
            _require(entry["policy"]["services"]["facebook"] == target_rule,
                     "restore policy rule mismatch")
            expected_policy = copy.deepcopy(entry["policy"])
            expected_policy["revision"] = new_profile_rev
            endpoint = "/api/profile/restore"
            payload = {
                "profileId": pid,
                "expectedVersion": exp_version,
                "revision": restore_rev,
            }
            action = "restore"
            restored_from = restore_rev
        raw = self._admin_call("POST", endpoint, payload)
        response = validate_family(raw)
        _require(response["version"] == exp_version + 1,
                 "profile mutation version mismatch")
        after_profiles = profiles_map(response)
        for other in PROFILE_IDS:
            if other != pid:
                _require(after_profiles[other] == before_profiles[other],
                         "profile mutation touched other profile")
        new_profile = after_profiles[pid]
        _require(new_profile["policy"] == expected_policy,
                 "profile policy mismatch")
        _require(len(new_profile["history"]) == len(old_profile["history"]) + 1,
                 "profile history length mismatch")
        _require(new_profile["history"][1:] == old_profile["history"],
                 "profile history rewrite detected")
        top = new_profile["history"][0]
        _require(top["revision"] == new_profile_rev,
                 "profile history revision mismatch")
        _require(top["action"] == action, "profile history action mismatch")
        _require(top["restoredFrom"] == restored_from,
                 "profile history restoredFrom mismatch")
        _require(top["policy"] == new_profile["policy"],
                 "profile history policy mismatch")
        after_devices = devices_map(response)
        _require(set(after_devices.keys()) == set(before_devices.keys()),
                 "profile mutation changed device set")
        target_count = 0
        for label, old in before_devices.items():
            new = after_devices[label]
            _require(new["platform"] == old["platform"],
                     "device platform changed")
            if old["profileId"] == pid:
                target_count += 1
                _require(new["profileId"] == pid,
                         "target device profile changed")
                _require(new["targetRevision"] == response["version"],
                         "target device target revision mismatch")
                _require(new["status"] == "pending",
                         "target device not pending after publish")
                _require(response["version"] > old["targetRevision"],
                         "target revision not increasing")
                _require(old["targetRevision"] <= MAX_REVISION,
                         "target revision limit")
                _require(old["lastRevision"] <= new["lastRevision"]
                         <= old["targetRevision"],
                         "target device ack state invalid")
            else:
                _require(new["profileId"] == old["profileId"],
                         "unrelated device profile changed")
                _require(new["targetRevision"] == old["targetRevision"],
                         "publish changed other profile target")
        _require(target_count >= 1,
                 "published profile has no assigned devices")
        self._log_admin(
            event_name, response,
            profileId=pid, action=action, rule=target_rule,
            profileRevision=new_profile_rev,
            device=state_summary(response)["devices"],
        )
        return response

    def _publish_profiles(self, profile_ids, target_rule: str,
                          phase_name: str) -> dict:
        with self.cond:
            self.phase = phase_name
        for pid in profile_ids:
            self._check_alive()
            self._apply_profile_change(pid, target_rule, None,
                                       "profile_publish")
        return self._get_family()

    def _restore_profiles(self, profile_ids, phase_name: str) -> dict:
        with self.cond:
            self.phase = phase_name
        for pid in profile_ids:
            self._check_alive()
            state = self._get_family()
            profile = profiles_map(state)[pid]
            restore_entry = None
            for entry in profile["history"]:
                if entry["policy"]["services"]["facebook"] == "limit":
                    restore_entry = entry
                    break
            _require(restore_entry is not None,
                     "no historical limit revision")
            restore_rev = restore_entry["revision"]
            self._apply_profile_change(pid, "limit", restore_rev,
                                       "profile_restore")
        return self._get_family()

    def _assign_one(self, p: Participant) -> None:
        self._check_alive()
        state = self._get_family()
        devices = devices_map(state)
        device = devices.get(p.label)
        _require(device is not None, "participant device missing")
        if device["profileId"] == p.profile:
            p.assigned_target = device["targetRevision"]
            emit_event(
                "admin", self.phase,
                label=p.label, action="assign_skipped",
                profileId=p.profile, version=state["version"],
                device=state_summary(state)["devices"].get(p.label),
            )
            return
        _require(device["profileId"] == "home",
                 "device initial profile not home")
        _require(device["status"] == "synced",
                 "assignment before initial ack")
        _require(device["targetRevision"] == p.begin_revision,
                 "device initial target mismatch")
        _require(device["lastRevision"] == p.begin_revision,
                 "device initial ack mismatch")
        before_profiles = copy.deepcopy(profiles_map(state))
        before_devices = copy.deepcopy(devices)
        exp_version = state["version"]
        payload = {
            "label": p.label,
            "profileId": p.profile,
            "expectedVersion": exp_version,
        }
        raw = self._admin_call("POST", "/api/assign", payload)
        response = validate_family(raw)
        _require(response["version"] == exp_version + 1,
                 "assignment version mismatch")
        _require(profiles_map(response) == before_profiles,
                 "assignment changed profiles")
        after_devices = devices_map(response)
        _require(set(after_devices.keys()) == set(before_devices.keys()),
                 "assignment changed device set")
        for label, old in before_devices.items():
            if label == p.label:
                continue
            new = after_devices[label]
            _require(new["profileId"] == old["profileId"],
                     "assignment changed other profile")
            _require(new["targetRevision"] == old["targetRevision"],
                     "assignment changed other target")
        new_device = after_devices[p.label]
        _require(new_device["profileId"] == p.profile,
                 "assignment profile mismatch")
        _require(new_device["platform"] == p.platform,
                 "assignment platform mismatch")
        _require(new_device["targetRevision"] == response["version"],
                 "assignment target mismatch")
        _require(new_device["status"] == "pending",
                 "assigned device not pending")
        _require(new_device["lastRevision"] == device["lastRevision"],
                 "assignment changed last revision")
        p.assigned_target = new_device["targetRevision"]
        self._log_admin(
            "assign", response,
            label=p.label, profileId=p.profile,
            targetRevision=p.assigned_target,
        )

    # -- flow control ----------------------------------------------------
    def wait_for_stage(self, expected_stage: str, phase_name: str,
                       timeout: float = PHASE_TIMEOUT_SECONDS) -> None:
        with self.cond:
            self.phase = phase_name
        deadline = time.monotonic() + timeout
        while True:
            self._check_alive()
            with self.cond:
                if all(p.stage == expected_stage
                       for p in self.participants):
                    return
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise DriverError(f"timeout waiting for phase {phase_name}")
                self.cond.wait(min(remaining, 0.2))

    def _verify_persistence(self, snapshot: dict,
                            current: dict) -> None:
        _require(current["version"] == snapshot["version"],
                 "persistence version mismatch")
        _require(profiles_map(current) == profiles_map(snapshot),
                 "persistence profiles mismatch")
        old_devices = devices_map(snapshot)
        new_devices = devices_map(current)
        _require(set(old_devices.keys()) == set(new_devices.keys()),
                 "persistence device set mismatch")
        for label, old in old_devices.items():
            new = new_devices[label]
            for key in ("label", "platform", "profileId", "targetRevision",
                        "lastRevision", "status"):
                _require(new[key] == old[key],
                         "persistence device mismatch")
            if old["lastSyncAt"] is not None:
                _require(new["lastSyncAt"] is not None,
                         "persistence sync timestamp missing")
                _require(_is_iso_z(new["lastSyncAt"]),
                         "persistence sync timestamp invalid")

    def _validate_revoked(self, state: dict) -> None:
        self._validate_profile_rules(
            state, {pid: "limit" for pid in self.configured_profiles}
        )
        devices = devices_map(state)
        _require(set(devices.keys()) == set(self.by_label.keys()),
                 "unexpected device set")
        for p in self.participants:
            device = devices[p.label]
            _require(device["status"] == "revoked",
                     "device revoked status not verified")
            _require(device["lastRevision"] == p.limit_target,
                     "revoked last revision mismatch")
            _require(device["targetRevision"] == p.limit_target,
                     "revoked target revision mismatch")

    def run_control(self) -> None:
        self.wait_for_stage("ready", "ready_barrier")
        state = self._get_family()
        self._validate_ready_state(state)
        self._log_state("ready_barrier_complete", state)

        with self.cond:
            self.phase = "assigning"
        for p in self.participants:
            self._assign_one(p)

        state = self._publish_profiles(
            self.configured_profiles, "allow", "allow_publish"
        )
        self._validate_profile_rules(
            state, {pid: "allow" for pid in self.configured_profiles}
        )
        self._map_targets(state, "allow_target")
        self._release_await("allow_target", "ready", "await_allow")

        self.wait_for_stage("allowed", "allow_ack")
        state = self._get_family()
        self._validate_acks(state, "allow_target", "allow", "allow")
        self._log_state("allow_acks_verified", state)

        state = self._restore_profiles(
            self.configured_profiles, "restore_publish"
        )
        self._validate_profile_rules(
            state, {pid: "limit" for pid in self.configured_profiles}
        )
        self._map_targets(state, "restore_target")
        self._release_await("restore_target", "allowed", "await_restore")

        self.wait_for_stage("restored", "restore_ack")
        state = self._get_family()
        self._validate_acks(state, "restore_target", "limit", "restore")
        self._log_state("restore_acks_verified", state)

        snapshot = copy.deepcopy(state)
        with self.cond:
            self.phase = "offline_stop"
        self._check_alive()
        self._stop_console()
        emit_event(
            "console", "offline_stop",
            state="stopped",
            version=snapshot["version"],
            profiles=state_summary(snapshot)["profiles"],
            devices=state_summary(snapshot)["devices"],
        )

        self.wait_for_stage("offline", "offline_visible")
        emit_event("all_offline", "offline_visible", state="all_offline")

        with self.cond:
            self.phase = "restarting"
        restarted = self.start_console()
        self._verify_persistence(snapshot, restarted)
        self._log_state("persistence_verified", restarted)

        state = self._publish_profiles(
            self.configured_profiles, "allow", "recovery_publish"
        )
        self._validate_profile_rules(
            state, {pid: "allow" for pid in self.configured_profiles}
        )
        self._map_targets(state, "recovery_target")
        self._release_await("recovery_target", "offline", "await_recovery")

        self.wait_for_stage("recovered", "recovery_ack")
        state = self._get_family()
        self._validate_acks(state, "recovery_target", "allow", "recovery")
        self._log_state("recovery_acks_verified", state)

        final_deadline = time.monotonic() + PHASE_TIMEOUT_SECONDS
        with self.cond:
            self.phase = "final_drain"
        self._sleep_interruptible(DRAIN_SECONDS)
        state = self._get_family()
        self._validate_acks(state, "recovery_target", "allow", "recovery")

        state = self._publish_profiles(
            self.configured_profiles, "limit", "final_limit_publish"
        )
        published_at = time.monotonic()
        self._validate_profile_rules(
            state, {pid: "limit" for pid in self.configured_profiles}
        )
        devices = devices_map(state)
        for p in self.participants:
            device = devices[p.label]
            _require(device["profileId"] == p.profile,
                     "device profile mismatch")
            _require(device["status"] == "pending",
                     "device not pending after limit publish")
            _require(device["lastRevision"] == p.recovery_target,
                     "unexpected ack before manual sync")
            target = device["targetRevision"]
            _require(_is_int(target) and target >= 1,
                     "limit target invalid")
            p.limit_target = target
        self._release_await("limit_target", "recovered", "await_limit")

        with self.cond:
            self.phase = "pending_check"
        self._sleep_until(published_at + PENDING_CHECK_SECONDS)
        state = self._get_family()
        self._validate_profile_rules(
            state, {pid: "limit" for pid in self.configured_profiles}
        )
        devices = devices_map(state)
        for p in self.participants:
            device = devices[p.label]
            _require(device["profileId"] == p.profile,
                     "device profile mismatch")
            _require(device["targetRevision"] == p.limit_target,
                     "target revision changed before manual sync")
            _require(device["status"] == "pending",
                     "device acked while auto sync off")
            _require(device["lastRevision"] == p.recovery_target,
                     "previous synced revision changed while auto off")
        self._log_state("pending_no_ack_verified", state)

        remaining = final_deadline - time.monotonic()
        _require(remaining > 0, "timeout waiting for phase done")
        self.wait_for_stage("done", "done", timeout=remaining)
        state = self._get_family()
        self._validate_revoked(state)
        self._log_state("revoked_verified", state)

        with self.cond:
            self.phase = "flush"
        self._sleep_interruptible(FLUSH_SECONDS)
        emit_event(
            "complete", "complete",
            version=state["version"],
            profiles=state_summary(state)["profiles"],
            devices=state_summary(state)["devices"],
        )


class DriverRequestHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "FamilyQaDriverR7"
    sys_version = ""
    timeout = HTTP_TIMEOUT_SECONDS

    def log_message(self, format, *args):
        return

    def log_error(self, format, *args):
        return

    def _send(self, status: int, obj: dict) -> None:
        try:
            body = json.dumps(
                obj, ensure_ascii=False, separators=(",", ":")
            ).encode("utf-8")
        except (TypeError, ValueError, UnicodeError):
            body = b'{"error":"driver error"}'
        try:
            self.close_connection = True
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)
            self.wfile.flush()
        except (OSError, ValueError):
            pass

    def _fail(self, status: int, reason: str, fatal: bool = False) -> None:
        emit_error(reason)
        if fatal:
            self.server.orch.fatal_async(reason)
        self._send(status, {"error": reason})

    def do_POST(self) -> None:
        if self.path != "/step":
            self._fail(404, "not found")
            return
        media = (self.headers.get("Content-Type", "")
                 .split(";", 1)[0].strip().lower())
        if media != "application/json":
            self._fail(415, "json content type required")
            return
        if self.headers.get("Transfer-Encoding"):
            self._fail(400, "invalid request")
            return
        length_header = self.headers.get("Content-Length")
        if length_header is None:
            self._fail(400, "content length required")
            return
        try:
            length = int(length_header, 10)
        except (TypeError, ValueError):
            self._fail(400, "invalid request")
            return
        if length < 0 or length > MAX_DRIVER_REQUEST_BYTES:
            self._fail(413, "request too large")
            return
        try:
            raw = self.rfile.read(length)
        except (OSError, ValueError):
            self._fail(400, "invalid request")
            return
        if len(raw) != length:
            self._fail(400, "invalid request")
            return
        try:
            data = _parse_json_bytes(raw)
        except (UnicodeError, ValueError, RecursionError):
            self._fail(400, "invalid json")
            return
        if type(data) is not dict:
            self._fail(400, "invalid request")
            return
        step = data.get("step")
        if type(step) is not str:
            self._fail(400, "invalid step")
            return
        if step not in STEPS:
            self._fail(400, "unknown step")
            return
        try:
            result = self.server.orch.handle_step(self.server.label, step)
        except DriverError as exc:
            self._fail(exc.status, exc.reason, fatal=True)
            return
        except Exception:
            self._fail(409, "step failed", fatal=True)
            return
        self._send(200, result)

    def _other_method(self) -> None:
        if self.path == "/step":
            self._fail(405, "method not allowed")
        else:
            self._fail(404, "not found")

    do_GET = _other_method
    do_HEAD = _other_method
    do_PUT = _other_method
    do_PATCH = _other_method
    do_DELETE = _other_method
    do_OPTIONS = _other_method


class DriverHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, address, orch: Orchestrator, label: str) -> None:
        self.orch = orch
        self.label = label
        super().__init__(address, DriverRequestHandler)

    def server_bind(self):
        if self.server_address[0] != DRIVER_HOST:
            raise ValueError("driver must bind loopback")
        super().server_bind()

    def handle_error(self, request, client_address):
        return


def _parse_participant(text: str):
    parts = text.split(":")
    if len(parts) != 3:
        raise argparse.ArgumentTypeError(
            "participant must be LABEL:PORT:PROFILE"
        )
    label, port_text, profile = parts
    if label not in LABEL_PLATFORM:
        raise argparse.ArgumentTypeError("unsupported synthetic label")
    if profile not in PROFILE_IDS:
        raise argparse.ArgumentTypeError("unsupported profile")
    try:
        port = int(port_text, 10)
    except ValueError:
        raise argparse.ArgumentTypeError("invalid participant port") from None
    if not 1 <= port <= 65535:
        raise argparse.ArgumentTypeError("participant port out of range")
    return label, port, profile


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Test-only loopback family QA driver."
    )
    parser.add_argument("--participant", action="append", required=True,
                        type=_parse_participant)
    parser.add_argument("--db", required=True)
    parser.add_argument("--admin-port", type=int,
                        default=DEFAULT_ADMIN_PORT)
    parser.add_argument("--device-port", type=int,
                        default=DEFAULT_DEVICE_PORT)
    args = parser.parse_args(argv)
    if not 1 <= len(args.participant) <= 3:
        parser.error("one to three participants required")
    labels = set()
    ports = set()
    for label, port, _profile in args.participant:
        if label in labels:
            parser.error("duplicate participant label")
        if port in ports:
            parser.error("duplicate participant port")
        labels.add(label)
        ports.add(port)
    for name, value in (("--admin-port", args.admin_port),
                        ("--device-port", args.device_port)):
        if not 1 <= value <= 65535:
            parser.error(f"{name} out of range")
    if args.admin_port == args.device_port:
        parser.error("admin and device ports must differ")
    if ports & {args.admin_port, args.device_port}:
        parser.error("participant port conflicts with server port")
    if not os.path.isabs(args.db):
        parser.error("--db must be an absolute path")
    if os.path.isdir(args.db):
        parser.error("--db must not be a directory")
    parent = os.path.dirname(args.db)
    if not parent or not os.path.isdir(parent):
        parser.error("--db parent directory missing")
    return args


def main(argv=None) -> int:
    args = parse_args(argv)
    orch = Orchestrator(args)

    def _handle_signal(signum, frame):
        orch.stop_event.set()
        try:
            with orch.cond:
                orch.cond.notify_all()
        except Exception:
            pass

    signal.signal(signal.SIGTERM, _handle_signal)
    signal.signal(signal.SIGINT, _handle_signal)

    try:
        initial = orch.start_console()
        orch._validate_initial_fresh(initial)
        with orch.cond:
            orch.phase = "initializing"
            orch.last_summary = state_summary(initial)
        orch._log_state("initial_fresh_verified", initial)
        orch.start_listeners()
        with orch.cond:
            orch.phase = "ready_barrier"
        orch.run_control()
        return 0
    except StopRequested:
        emit_event("shutdown", "shutdown", reason="signal")
        return 0
    except DriverError as exc:
        emit_error(exc.reason)
        return 1
    except Exception as exc:
        emit_error(f"driver failed: {type(exc).__name__}")
        return 1
    finally:
        orch.cleanup()


if __name__ == "__main__":
    sys.exit(main())
