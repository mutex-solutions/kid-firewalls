#!/usr/bin/env python3
"""Test-only loopback step driver for the synthetic family QA flow."""
from __future__ import annotations

import argparse
import datetime
import os
import re
import signal
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sync_driver as r7  # noqa: E402

STEPS = ("begin", "ready", "await", "requested", "allowed", "done")
r7.STEPS = STEPS
PHASE_TIMEOUT_SECONDS = 190.0
FLUSH_SECONDS = 2.0
STUDY_LABELS = frozenset({"Pixel 6", "iPad Air", "iPad Pro"})
SERVICE_KEYS = r7.SERVICE_KEYS
POLICY_KEYS = r7.POLICY_KEYS
PROFILE_KEYS = r7.PROFILE_KEYS
DEVICE_KEYS = r7.DEVICE_KEYS
HISTORY_KEYS = r7.HISTORY_KEYS
RULES = ("allow", "limit", "block")
MANAGE_KEYS = ("timezone", "now", "schedules", "effective", "exceptions", "requests", "audit")
WINDOWS = (
    {"kind": "study", "days": [1, 2, 3, 4, 5, 6, 7], "start": "00:00", "end": "12:00", "service": "facebook", "rule": "block"},
    {"kind": "study", "days": [1, 2, 3, 4, 5, 6, 7], "start": "12:00", "end": "00:00", "service": "facebook", "rule": "block"},
)
TIME_RE = re.compile(r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")
DATE_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
_require, _is_int, _is_iso_z = r7._require, r7._is_int, r7._is_iso_z
DriverError, StopRequested = r7.DriverError, r7.StopRequested
emit_event, emit_error = r7.emit_event, r7.emit_error


def _keys(obj, keys, reason):
    _require(type(obj) is dict and set(obj.keys()) == set(keys), reason)


def _ts(value):
    return datetime.datetime.fromisoformat(value[:-1] + "+00:00").timestamp()


def validate_policy(policy, reason="policy invalid"):
    _keys(policy, POLICY_KEYS, reason)
    _require(policy["schema"] == r7.POLICY_SCHEMA and _is_int(policy["revision"])
             and 1 <= policy["revision"] <= r7.MAX_REVISION, reason)
    _require(_is_int(policy["startHour"]) and _is_int(policy["endHour"])
             and 0 <= policy["startHour"] <= 23 and 0 <= policy["endHour"] <= 23
             and policy["startHour"] != policy["endHour"]
             and type(policy["downtimeEnabled"]) is bool, reason)
    services = policy["services"]
    _require(type(services) is dict and set(services.keys()) == set(SERVICE_KEYS), reason)
    for key in SERVICE_KEYS:
        _require(services[key] in RULES, reason)
    return policy


def validate_manage(data):
    reason = "manage state invalid"
    _require(type(data) is dict, reason)
    for key in ("version", "profiles", "devices", "persistent") + MANAGE_KEYS:
        _require(key in data, reason)
    _require(_is_int(data["version"]) and 1 <= data["version"] <= r7.MAX_REVISION
             and data["persistent"] is True and data["timezone"] == "Asia/Ho_Chi_Minh"
             and _is_iso_z(data["now"]), reason)
    profiles = data["profiles"]
    _require(type(profiles) is list and len(profiles) >= 3, reason)
    ids = set()
    for prof in profiles:
        _keys(prof, PROFILE_KEYS, reason)
        pid = prof["id"]
        _require(type(pid) is str and pid and pid not in ids
                 and type(prof["name"]) is str and prof["name"], reason)
        ids.add(pid)
        policy = validate_policy(prof["policy"], reason)
        history = prof["history"]
        _require(type(history) is list and history, reason)
        prev = None
        for entry in history:
            _keys(entry, HISTORY_KEYS, reason)
            _require(_is_int(entry["revision"]) and 1 <= entry["revision"] <= r7.MAX_REVISION
                     and entry["action"] in ("initial", "publish", "restore")
                     and _is_iso_z(entry["createdAt"]), reason)
            if entry["action"] == "restore":
                _require(_is_int(entry["restoredFrom"]) and entry["restoredFrom"] >= 1, reason)
            else:
                _require(entry["restoredFrom"] is None, reason)
            _require(validate_policy(entry["policy"], reason)["revision"] == entry["revision"]
                     and (prev is None or entry["revision"] < prev), reason)
            prev = entry["revision"]
        _require(history[0]["revision"] == policy["revision"] and history[0]["policy"] == policy, reason)
    for pid in r7.PROFILE_IDS:
        _require(pid in ids, reason)
    devices = data["devices"]
    _require(type(devices) is list, reason)
    labels = set()
    for dev in devices:
        _keys(dev, DEVICE_KEYS, reason)
        label = dev["label"]
        _require(label in r7.LABEL_PLATFORM and label not in labels
                 and dev["platform"] == r7.LABEL_PLATFORM[label] and dev["profileId"] in ids, reason)
        labels.add(label)
        target, last, status = dev["targetRevision"], dev["lastRevision"], dev["status"]
        _require(_is_int(target) and 1 <= target <= r7.MAX_REVISION
                 and _is_int(last) and 0 <= last <= r7.MAX_REVISION
                 and status in ("synced", "pending", "revoked")
                 and (dev["lastSyncAt"] is None or _is_iso_z(dev["lastSyncAt"])), reason)
        _require((last == target) if status == "synced" else (last < target) if status == "pending" else (last <= target), reason)
    schedules = data["schedules"]
    _require(type(schedules) is dict, reason)
    for pid, sched in schedules.items():
        _require(pid in ids, reason)
        _keys(sched, ("windows", "holidays"), reason)
        _require(type(sched["windows"]) is list and len(sched["windows"]) <= 32
                 and type(sched["holidays"]) is list and len(sched["holidays"]) <= 60, reason)
        for holiday in sched["holidays"]:
            _require(type(holiday) is str and bool(DATE_RE.fullmatch(holiday)), reason)
        for win in sched["windows"]:
            _keys(win, ("kind", "days", "start", "end", "service", "rule"), reason)
            days = win["days"]
            _require(win["kind"] in ("study", "bedtime", "weekend", "holiday")
                     and type(days) is list and days and len(set(days)) == len(days)
                     and all(_is_int(d) and 1 <= d <= 7 for d in days)
                     and type(win["start"]) is str and type(win["end"]) is str
                     and bool(TIME_RE.fullmatch(win["start"])) and bool(TIME_RE.fullmatch(win["end"]))
                     and win["start"] != win["end"]
                     and win["service"] in SERVICE_KEYS + ("all",) and win["rule"] in RULES, reason)
    effective = data["effective"]
    _require(type(effective) is dict, reason)
    for label, policy in effective.items():
        _require(type(label) is str and label in r7.LABEL_PLATFORM, reason)
        validate_policy(policy, reason)
    exceptions, requests, audit = data["exceptions"], data["requests"], data["audit"]
    _require(type(exceptions) is list and type(requests) is list and type(audit) is list, reason)
    seen = set()
    for exc in exceptions:
        _keys(exc, ("id", "label", "service", "expiresAt", "source"), reason)
        _require(type(exc["id"]) is str and exc["id"] and exc["id"] not in seen
                 and exc["label"] in r7.LABEL_PLATFORM and exc["service"] in SERVICE_KEYS
                 and _is_iso_z(exc["expiresAt"]) and exc["source"] in ("admin", "request"), reason)
        seen.add(exc["id"])
    seen = set()
    for req in requests:
        _keys(req, ("id", "label", "service", "minutes", "status", "createdAt", "decidedAt"), reason)
        _require(type(req["id"]) is str and req["id"] and req["id"] not in seen
                 and req["label"] in r7.LABEL_PLATFORM and req["service"] in SERVICE_KEYS
                 and _is_int(req["minutes"]) and 1 <= req["minutes"] <= 120
                 and req["status"] in ("pending", "approved", "denied", "cancelled")
                 and _is_iso_z(req["createdAt"])
                 and (req["decidedAt"] is None or _is_iso_z(req["decidedAt"])), reason)
        seen.add(req["id"])
    for item in audit:
        _keys(item, ("id", "at", "action", "label", "profileId", "detail"), reason)
        _require(type(item["id"]) in (str, int) and _is_iso_z(item["at"])
                 and type(item["action"]) is str and type(item["detail"]) is str
                 and (item["label"] is None or type(item["label"]) is str)
                 and (item["profileId"] is None or type(item["profileId"]) is str), reason)
    return data


def profiles_map(state):
    return {profile["id"]: profile for profile in state["profiles"]}


def devices_map(state):
    return {device["label"]: device for device in state["devices"]}


class Participant:
    def __init__(self, label, port):
        self.label, self.port = label, port
        self.platform = r7.LABEL_PLATFORM[label]
        self.kind = "study" if label in STUDY_LABELS else "focus"
        self.profile = "study" if self.kind == "study" else None
        self.stage, self.begin_revision, self.await_target = "new", None, 0
        self.assigned_target = self.approved_target = self.reverted_target = None
        self.request_id = self.exception_id = None

    def original_rule(self):
        return "block" if self.kind == "focus" else "limit"

    def original_downtime(self):
        return self.kind == "study"


class Orchestrator(r7.Orchestrator):
    """Reuse the loopback listener, AdminClient and console lifecycle."""

    def __init__(self, args):
        self.participants = [Participant(label, port) for label, port in args.participant]
        self.by_label = {p.label: p for p in self.participants}
        self.admin_port, self.device_port, self.db_path = args.admin_port, args.device_port, args.db
        self.admin = r7.AdminClient(args.admin_port)
        self.admin_lock, self.begin_lock = threading.Lock(), threading.Lock()
        self.root = Path(__file__).resolve().parent.parent
        self.console = self.root / "backend" / "console.py"
        self.cond = threading.Condition(threading.RLock())
        self.stop_event, self.fatal, self.phase = threading.Event(), None, "startup"
        self.last_summary, self.proc, self.focus_id = None, None, None
        self.bound_servers, self.running_servers, self.server_threads = [], [], []

    def _get_family(self, timeout=r7.HTTP_TIMEOUT_SECONDS):
        state = validate_manage(self._admin_call("GET", "/api/manage", timeout=timeout))
        with self.cond:
            self.last_summary = r7.state_summary(state)
        return state

    def _manage(self):
        return self._get_family()

    def _mutate(self, path, payload):
        before = self._manage()
        body = dict(payload)
        body["expectedVersion"] = before["version"]
        raw = self._admin_call("POST", path, body)
        _require(type(raw) is dict and _is_int(raw.get("version"))
                 and raw["version"] > before["version"], "mutation version mismatch")
        if all(key in raw for key in MANAGE_KEYS):
            validate_manage(raw)
        after = self._manage()
        _require(after["version"] >= raw["version"], "version regressed")
        return before, raw, after

    def _effective_summary(self, state):
        return {label: {"revision": p["revision"], "facebook": p["services"]["facebook"],
                        "downtimeEnabled": p["downtimeEnabled"]} for label, p in state["effective"].items()}

    def _devices_summary(self, state):
        return {d["label"]: {k: d[k] for k in ("platform", "profileId", "targetRevision", "lastRevision", "status")}
                | {"hasLastSync": d["lastSyncAt"] is not None} for d in state["devices"]}

    def _requests_summary(self, state):
        return [{k: q[k] for k in ("label", "service", "minutes", "status")} for q in state["requests"]]

    def _log_state(self, event, state, **fields):
        payload = {"version": state["version"], "effective": self._effective_summary(state),
                   "devices": self._devices_summary(state), "requests": self._requests_summary(state),
                   "exceptions": [{"label": e["label"], "service": e["service"], "source": e["source"]}
                                  for e in state["exceptions"]]}
        payload.update(fields)
        emit_event(event, self.phase, **payload)

    def _emit_marker(self, p, step, revision=None):
        fields = {"label": p.label, "step": step, "stage": p.stage}
        if revision is not None:
            fields["revision"] = revision
        emit_event("marker", self.phase, **fields)

    # -- step protocol ---------------------------------------------------
    def handle_step(self, label, step):
        p = self.by_label[label]
        if step == "begin":
            return self._step_begin(p)
        if step == "ready":
            with self.cond:
                _require(p.stage == "begin", "step out of order", 409)
                p.stage, p.await_target = "ready", 0
                self.cond.notify_all()
            self._emit_marker(p, "ready", p.begin_revision)
            return {"ok": True}
        if step == "await":
            with self.cond:
                _require(p.stage in ("ready", "requested", "allowed"), "step out of order", 409)
                return {"revision": p.await_target}
        targets = {"requested": ("ready", "assigned_target"), "allowed": ("requested", "approved_target"),
                   "done": ("allowed", "reverted_target")}
        if step in targets:
            expected_stage, attr = targets[step]
            with self.cond:
                _require(p.stage == expected_stage, "step out of order", 409)
                target = getattr(p, attr)
                _require(target is not None and p.await_target > 0 and p.await_target == target,
                         "stale await revision", 409)
                p.await_target, p.stage = 0, step
                self.cond.notify_all()
            self._emit_marker(p, step, target)
            return {"ok": True}
        raise DriverError("unknown step", 400)

    def _step_begin(self, p):
        with self.cond:
            _require(p.stage == "new", "step out of order", 409)
            p.stage = "beginning"
        with self.begin_lock:
            state = self._manage()
            self._validate_fresh_profiles(state)
            _require(p.label not in devices_map(state), "label already present", 409)
            response = self._admin_call("POST", "/api/invite", {"label": p.label, "platform": p.platform})
            code = response.get("code")
            _require(type(code) is str and len(code) == 6 and code.isascii() and code.isdigit(),
                     "invite response invalid")
            after = self._manage()
            _require(after["version"] == state["version"] == 1, "initial revision mismatch")
            _require(profiles_map(after) == profiles_map(state), "invite changed profiles")
            _require(p.label not in devices_map(after), "invite created own device")
        with self.cond:
            p.begin_revision, p.stage, p.await_target = after["version"], "begin", 0
        self._emit_marker(p, "begin", after["version"])
        return {"label": p.label, "code": code, "revision": after["version"]}

    # -- validation ------------------------------------------------------
    def _validate_fresh_profiles(self, state):
        profiles = profiles_map(state)
        _require(set(profiles) == set(r7.PROFILE_IDS), "fresh profiles required")
        for pid in r7.PROFILE_IDS:
            prof = profiles[pid]
            _require(prof["name"] == r7.PROFILE_NAMES[pid] and prof["policy"]["revision"] == 1
                     and prof["policy"]["services"]["facebook"] == "limit" and len(prof["history"]) == 1
                     and prof["history"][0]["action"] == "initial" and prof["history"][0]["revision"] == 1,
                     "initial profile state invalid")

    def _validate_initial_fresh(self, state):
        _require(state["version"] == 1, "fresh version required")
        self._validate_fresh_profiles(state)
        _require(state["devices"] == [] and state["effective"] == {}
                 and state["exceptions"] == [] and state["requests"] == [], "persistent database not fresh")
        for sched in state["schedules"].values():
            _require(sched == {"windows": [], "holidays": []}, "fresh schedules required")

    def _assert_effective(self, state, p, rule, downtime, revision=None):
        dev = devices_map(state).get(p.label)
        _require(dev is not None, "participant device missing")
        policy = state["effective"].get(p.label)
        validate_policy(policy, "effective policy invalid")
        expected_revision = dev["targetRevision"] if revision is None else revision
        _require(policy["revision"] == expected_revision and policy["services"]["facebook"] == rule,
                 "effective revision/rule mismatch")
        profile = profiles_map(state)[dev["profileId"]]["policy"]
        _require(policy["schema"] == profile["schema"] and policy["startHour"] == profile["startHour"]
                 and policy["endHour"] == profile["endHour"], "effective base hours mismatch")
        for key in SERVICE_KEYS:
            if key != "facebook":
                _require(policy["services"][key] == profile["services"][key], "effective unrelated service changed")
        if downtime is not None:
            _require(policy["downtimeEnabled"] is downtime, "effective downtime mismatch")

    def _assert_scope_change(self, before, after, p, new_version):
        old_devices, new_devices = devices_map(before), devices_map(after)
        _require(set(old_devices) == set(new_devices), "device set changed")
        for label, old in old_devices.items():
            new = new_devices[label]
            _require(new["platform"] == old["platform"] and new["profileId"] == old["profileId"]
                     and new["lastRevision"] == old["lastRevision"], "device identity changed")
            if label == p.label:
                _require(new["targetRevision"] == new_version and new["status"] == "pending",
                         "affected target mismatch")
            else:
                _require(new == old, "unrelated device changed")

    def _release(self, attr, phase_name, expected_stage):
        self._release_await(attr, expected_stage, phase_name)

    def wait_stage(self, expected, phase_name):
        self.wait_for_stage(expected, phase_name, timeout=PHASE_TIMEOUT_SECONDS)

    # -- admin flow ------------------------------------------------------
    def _create_focus(self):
        before = self._manage()
        home = profiles_map(before)["home"]
        response = self._admin_call("POST", "/api/profile/create",
                                    {"name": "Focus", "copyFrom": "home", "expectedVersion": before["version"]})
        _require(type(response) is dict and _is_int(response.get("version"))
                 and response["version"] > before["version"], "profile create response invalid")
        if all(key in response for key in MANAGE_KEYS):
            validate_manage(response)
        after = self._manage()
        _require(after["version"] >= response["version"], "version regressed")
        old = profiles_map(before)
        new_list = [prof for prof in after["profiles"] if prof["id"] not in old]
        _require(len(new_list) == 1 and new_list[0]["name"] == "Focus", "focus profile not created")
        prof = new_list[0]
        fid = prof["id"]
        _require(re.fullmatch(r"custom-[1-9][0-9]*", fid) is not None
                 and prof["policy"]["revision"] == 1
                 and {k: v for k, v in prof["policy"].items() if k != "revision"}
                 == {k: v for k, v in home["policy"].items() if k != "revision"}
                 and prof["history"][0]["action"] == "initial" and prof["history"][0]["revision"] == 1,
                 "copied profile invalid")
        for pid, old_prof in old.items():
            _require(profiles_map(after)[pid] == old_prof, "profile create touched existing profile")
        _require(after["devices"] == before["devices"]
                 and after["schedules"].get(fid) == {"windows": [], "holidays": []},
                 "new profile schedule/devices invalid")
        self.focus_id = fid
        for p in self.participants:
            if p.kind == "focus":
                p.profile = fid
        self._log_state("profile_created", after, profileId=fid, profileName="Focus")

    def _schedule_focus(self):
        windows = [{**w, "days": list(w["days"])} for w in WINDOWS]
        before, _, after = self._mutate("/api/schedule",
                                        {"profileId": self.focus_id, "windows": windows, "holidays": []})
        _require(after["schedules"].get(self.focus_id) == {"windows": windows, "holidays": []}
                 and profiles_map(after) == profiles_map(before) and after["devices"] == before["devices"]
                 and after["effective"] == before["effective"], "schedule mismatch")
        self._log_state("schedule_published", after, profileId=self.focus_id, windows=len(windows), holidays=0)

    def _assign_one(self, p):
        before = self._manage()
        old_devices = devices_map(before)
        dev = old_devices.get(p.label)
        _require(dev is not None and dev["profileId"] == "home" and dev["status"] == "synced"
                 and dev["targetRevision"] == p.begin_revision
                 and dev["lastRevision"] == p.begin_revision, "device not ready for assignment")
        before, _, after = self._mutate("/api/assign", {"label": p.label, "profileId": p.profile})
        _require(profiles_map(after) == profiles_map(before), "assignment changed profiles")
        new_devices = devices_map(after)
        _require(set(new_devices) == set(old_devices), "assignment changed device set")
        for label, old in old_devices.items():
            new = new_devices[label]
            _require(new["platform"] == old["platform"], "assignment changed platform")
            if label == p.label:
                _require(new["profileId"] == p.profile and new["status"] == "pending"
                         and new["targetRevision"] == after["version"]
                         and new["lastRevision"] == old["lastRevision"], "assignment target mismatch")
                p.assigned_target = new["targetRevision"]
            else:
                _require(new == old, "assignment changed other device")
        self._log_state("assign", after, label=p.label, profileId=p.profile, targetRevision=p.assigned_target)

    def _verify_assigned(self):
        state = self._manage()
        _require(state["schedules"].get(self.focus_id) == {"windows": [dict(w) for w in WINDOWS], "holidays": []}
                 and set(state["effective"]) == set(self.by_label), "assigned state mismatch")
        for p in self.participants:
            dev = devices_map(state)[p.label]
            _require(dev["profileId"] == p.profile and dev["status"] == "pending"
                     and dev["targetRevision"] == p.assigned_target
                     and dev["lastRevision"] == p.begin_revision, "assigned device state mismatch")
            self._assert_effective(state, p, p.original_rule(), p.original_downtime(), p.assigned_target)
        kinds = {p.kind: p.original_rule() for p in self.participants}
        if len(kinds) == 2:
            _require(kinds["study"] != kinds["focus"], "assigned profiles not distinct")
        self._log_state("assigned_verified", state)

    def _verify_requested(self):
        state = self._manage()
        pending = [req for req in state["requests"] if req["status"] == "pending"]
        _require(state["exceptions"] == [] and len(state["requests"]) == len(self.participants)
                 and len(pending) == len(self.participants)
                 and {req["label"] for req in pending} == set(self.by_label), "pending request state mismatch")
        for p in self.participants:
            dev = devices_map(state)[p.label]
            _require(dev["profileId"] == p.profile and dev["status"] == "synced"
                     and dev["targetRevision"] == p.assigned_target
                     and dev["lastRevision"] == p.assigned_target and _is_iso_z(dev["lastSyncAt"]),
                     "assigned ack not verified")
            self._assert_effective(state, p, p.original_rule(), p.original_downtime(), p.assigned_target)
            mine = [req for req in pending if req["label"] == p.label]
            _require(len(mine) == 1 and mine[0]["service"] == "facebook"
                     and mine[0]["minutes"] == 15 and mine[0]["decidedAt"] is None, "pending request invalid")
            p.request_id = mine[0]["id"]
        self._log_state("requested_verified", state)

    def _approve_all(self):
        for p in self.participants:
            before, _, after = self._mutate("/api/request/decide", {"id": p.request_id, "decision": "approve"})
            new_version = after["version"]
            self._assert_scope_change(before, after, p, new_version)
            _require(profiles_map(after) == profiles_map(before), "approval changed profiles")
            self._assert_effective(after, p, "allow", False, new_version)
            old_exceptions = before["exceptions"]
            old_ids = {exc["id"] for exc in old_exceptions}
            added = [exc for exc in after["exceptions"] if exc["id"] not in old_ids]
            _require(len(added) == 1 and len(after["exceptions"]) == len(old_exceptions) + 1
                     and all(exc in after["exceptions"] for exc in old_exceptions),
                     "approval exception scope mismatch")
            exc = added[0]
            _require(exc["label"] == p.label and exc["service"] == "facebook"
                     and exc["source"] == "request" and _is_iso_z(exc["expiresAt"]), "approved exception invalid")
            _require(885 <= _ts(exc["expiresAt"]) - _ts(before["now"]) <= 915,
                     "approved exception not 15 minutes")
            for q in self.participants:
                if q is not p:
                    active = q.approved_target is not None and q.reverted_target is None
                    self._assert_effective(after, q, "allow" if active else q.original_rule(),
                                           False if active else q.original_downtime())
            request = next((req for req in after["requests"] if req["id"] == p.request_id), None)
            _require(request is not None and request["status"] == "approved"
                     and _is_iso_z(request["decidedAt"]), "approved request status invalid")
            p.exception_id, p.approved_target = exc["id"], new_version
            emit_event("approve", self.phase, label=p.label, version=new_version, targetRevision=new_version,
                       exceptionService="facebook", exceptionMinutes=15,
                       effective=self._effective_summary(after), devices=self._devices_summary(after))

    def _verify_approved_pending(self):
        state = self._manage()
        _require(len(state["exceptions"]) == len(self.participants), "active exception count mismatch")
        for p in self.participants:
            dev = devices_map(state)[p.label]
            _require(dev["status"] == "pending" and dev["targetRevision"] == p.approved_target
                     and dev["lastRevision"] == p.assigned_target, "approved target mismatch")
            self._assert_effective(state, p, "allow", False, p.approved_target)
            mine = [exc for exc in state["exceptions"] if exc["id"] == p.exception_id]
            _require(len(mine) == 1 and mine[0]["label"] == p.label and mine[0]["service"] == "facebook"
                     and mine[0]["source"] == "request", "approved exception missing")
        self._log_state("approved_verified", state)

    def _verify_allowed(self):
        state = self._manage()
        _require({exc["id"] for exc in state["exceptions"]} == {p.exception_id for p in self.participants},
                 "active exception set mismatch")
        for p in self.participants:
            dev = devices_map(state)[p.label]
            _require(dev["status"] == "synced" and dev["targetRevision"] == p.approved_target
                     and dev["lastRevision"] == p.approved_target and _is_iso_z(dev["lastSyncAt"]),
                     "allowed ack not verified")
            self._assert_effective(state, p, "allow", False, p.approved_target)
            request = next((req for req in state["requests"] if req["id"] == p.request_id), None)
            _require(request is not None and request["status"] == "approved", "request approval missing")
        self._log_state("allowed_acks_verified", state)

    def _cancel_all(self):
        for p in self.participants:
            before, _, after = self._mutate("/api/exception/cancel", {"id": p.exception_id})
            new_version = after["version"]
            self._assert_scope_change(before, after, p, new_version)
            _require(profiles_map(after) == profiles_map(before), "cancel changed profiles")
            remaining = [exc for exc in before["exceptions"] if exc["id"] != p.exception_id]
            _require(after["exceptions"] == remaining, "cancel exception scope mismatch")
            self._assert_effective(after, p, p.original_rule(), p.original_downtime(), new_version)
            for q in self.participants:
                if q is p:
                    continue
                if q.reverted_target is not None:
                    self._assert_effective(after, q, q.original_rule(), q.original_downtime())
                else:
                    self._assert_effective(after, q, "allow", False)
            p.reverted_target = new_version
            emit_event("cancel", self.phase, label=p.label, version=new_version, targetRevision=new_version,
                       effective=self._effective_summary(after), devices=self._devices_summary(after))

    def _verify_reverted_pending(self):
        state = self._manage()
        _require(state["exceptions"] == [], "exceptions remain after cancel")
        for p in self.participants:
            dev = devices_map(state)[p.label]
            _require(dev["status"] == "pending" and dev["targetRevision"] == p.reverted_target
                     and dev["lastRevision"] == p.approved_target, "reverted target mismatch")
            self._assert_effective(state, p, p.original_rule(), p.original_downtime(), p.reverted_target)
            request = next((req for req in state["requests"] if req["id"] == p.request_id), None)
            _require(request is not None and request["status"] == "approved", "request history missing")
        self._log_state("reverted_verified", state)

    def _verify_done(self):
        state = self._manage()
        devices = devices_map(state)
        _require(set(devices) == set(self.by_label), "unexpected device set")
        for p in self.participants:
            dev = devices[p.label]
            _require(dev["platform"] == p.platform and dev["profileId"] == p.profile
                     and dev["status"] == "revoked" and dev["lastRevision"] == p.reverted_target
                     and dev["targetRevision"] == p.reverted_target, "unpaired device state mismatch")
            request = next((req for req in state["requests"] if req["id"] == p.request_id), None)
            _require(request is not None and request["status"] == "approved", "request history lost")
        _require(state["exceptions"] == [] and not any(req["status"] == "pending" for req in state["requests"]),
                 "final state mismatch")
        self._log_state("done_revoked_verified", state)

    def run_control(self):
        self.wait_stage("ready", "ready_barrier")
        state = self._manage()
        _require(state["version"] == 1, "ready version mismatch")
        self._validate_fresh_profiles(state)
        devices = devices_map(state)
        _require(set(devices) == set(self.by_label), "unexpected device set")
        for p in self.participants:
            dev = devices[p.label]
            _require(dev["platform"] == p.platform and dev["profileId"] == "home"
                     and dev["targetRevision"] == p.begin_revision == 1
                     and dev["lastRevision"] == p.begin_revision and dev["status"] == "synced"
                     and _is_iso_z(dev["lastSyncAt"]), "initial ack not verified")
            self._assert_effective(state, p, "limit", True, p.begin_revision)
        _require(state["exceptions"] == [] and state["requests"] == [], "unexpected ready state")
        self._log_state("ready_acks_verified", state)

        for fn, phase in ((self._create_focus, "setup_profiles"), (self._schedule_focus, "schedule_focus")):
            with self.cond:
                self.phase = phase
            fn()
        with self.cond:
            self.phase = "assign_profiles"
        for p in self.participants:
            self._check_alive()
            self._assign_one(p)
        with self.cond:
            self.phase = "assigned_release"
        self._verify_assigned()
        self._release("assigned_target", "await_assigned", "ready")

        self.wait_stage("requested", "requested_wait")
        self._verify_requested()
        with self.cond:
            self.phase = "approving"
        self._approve_all()
        with self.cond:
            self.phase = "approved_release"
        self._verify_approved_pending()
        self._release("approved_target", "await_approved", "requested")

        self.wait_stage("allowed", "allowed_wait")
        self._verify_allowed()
        with self.cond:
            self.phase = "cancelling"
        self._cancel_all()
        with self.cond:
            self.phase = "reverted_release"
        self._verify_reverted_pending()
        self._release("reverted_target", "await_reverted", "allowed")

        self.wait_stage("done", "done_wait")
        with self.cond:
            self.phase = "finalizing"
        # Local UI clears before asynchronous revocation has reached the host.
        deadline = time.monotonic() + 12
        while time.monotonic() < deadline:
            rows = devices_map(self._manage())
            if all(rows[p.label]["status"] == "revoked" for p in self.participants):
                break
            self._sleep_interruptible(0.15)
        self._verify_done()
        self._sleep_interruptible(FLUSH_SECONDS)
        final_state = self._manage()
        self._verify_done()
        emit_event("complete", "complete", version=final_state["version"],
                   effective=self._effective_summary(final_state), devices=self._devices_summary(final_state),
                   exceptions=final_state["exceptions"], requests=self._requests_summary(final_state))


def _parse_participant(text):
    parts = text.split(":")
    if len(parts) != 2 or parts[0] not in r7.LABEL_PLATFORM:
        raise argparse.ArgumentTypeError("participant must be LABEL:PORT")
    try:
        port = int(parts[1], 10)
    except ValueError:
        raise argparse.ArgumentTypeError("invalid participant port") from None
    if not 1 <= port <= 65535:
        raise argparse.ArgumentTypeError("participant port out of range")
    return parts[0], port


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Test-only loopback family QA driver.")
    parser.add_argument("--participant", action="append", required=True, type=_parse_participant)
    parser.add_argument("--db", required=True)
    parser.add_argument("--admin-port", type=int, default=r7.DEFAULT_ADMIN_PORT)
    parser.add_argument("--device-port", type=int, default=r7.DEFAULT_DEVICE_PORT)
    args = parser.parse_args(argv)
    if len(args.participant) not in (1, 3):
        parser.error("one or three participants required")
    labels, ports = set(), set()
    for label, port in args.participant:
        if label in labels or port in ports:
            parser.error("duplicate participant")
        labels.add(label)
        ports.add(port)
    for name, value in (("--admin-port", args.admin_port), ("--device-port", args.device_port)):
        if not 1 <= value <= 65535:
            parser.error(f"{name} out of range")
    if args.admin_port == args.device_port or ports & {args.admin_port, args.device_port}:
        parser.error("port conflict")
    if not os.path.isabs(args.db) or os.path.isdir(args.db) or not os.path.isdir(os.path.dirname(args.db)):
        parser.error("--db must be an absolute path in an existing directory")
    return args


def main(argv=None):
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
