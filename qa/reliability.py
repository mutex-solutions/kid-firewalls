#!/usr/bin/env python3
"""Sustained reliability harness for the synthetic Family Console lab.

Opt-in CLI. It owns an ephemeral private SQLite DB inside a TemporaryDirectory
and a console.py subprocess on dynamically allocated, isolated 127.0.0.1
loopback ports (never the fixed lab defaults, never a production target). It
drives seven distinct concurrent synthetic HTTP clients (one paired device
each) through repeated persisted policy updates, acks, per-device status
isolation and conflicting writes, then performs a controlled stop, proves the
endpoint is unavailable, and relaunches the same DB, verifying that device
credentials (token digests) and bindings survive and that every client still
works after the restart.

Standard library only, Python 3.9+. Loopback only; no network beyond the owned
subprocess. Invite codes and device tokens are secrets: they are never printed
and server output is discarded. A single non-secret JSON summary goes to
stdout; the exit code is nonzero on failure. The server lifecycle pattern
follows the LabServer helper used by the integration tests; it is
reimplemented here (rather than imported) so the harness stays self-contained
and free of unittest coupling.

Usage:
    python3 -B qa/reliability.py --rounds 10 --interval 0.1 --restart-every 5
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent          # repository root
CONSOLE = ROOT / "backend" / "console.py"
LAB_HEADER = {"X-Kidfw-Lab": "1"}

CLIENTS = 7
REQUEST_TIMEOUT = 8.0
STARTUP_TIMEOUT = 20.0
STOP_TIMEOUT = 5.0
PROBE_TIMEOUT = 2.0

# Synthetic device labels must match the lab contract (coordinator.LABEL_PLATFORMS).
DEVICES = (
    ("Pixel 3", "android"),
    ("Pixel 6", "android"),
    ("iPhone SE", "ios"),
    ("iPhone 16", "ios"),
    ("iPhone 17 Pro Max", "ios"),
    ("iPad Air", "ios"),
    ("iPad Pro", "ios"),
)
SERVICES = ("facebook", "instagram", "youtube", "zalo", "tiktok")

COUNTER_KEYS = (
    "devices_paired",
    "rounds_completed",
    "publishes",
    "syncs",
    "acks",
    "status_checks",
    "isolation_checks",
    "conflicts_expected",
    "unavailable_probes",
    "restarts",
    "restart_credential_checks",
)


class HarnessError(Exception):
    """A short, secret-free failure reason that is safe to report."""


class TransportDown(HarnessError):
    """Raised when a loopback endpoint refuses the connection (server down)."""


def _free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


_OPENER = urllib.request.build_opener(_NoRedirect())


def bearer(token):
    return {"Authorization": "Bearer " + token}


def _request(url, method, body=None, headers=None, timeout=REQUEST_TIMEOUT):
    """Return (status, parsed_json_or_None, raw_bytes). Bounded, no retries.

    Transport failures raise TransportDown carrying only the exception type
    name, so no secret or raw error text can escape into a report.
    """
    data = None
    hdrs = dict(headers or {})
    if body is not None:
        data = json.dumps(body).encode()
        hdrs.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    try:
        with _OPENER.open(req, timeout=timeout) as resp:
            status = getattr(resp, "status", resp.code)
            raw = resp.read()
    except urllib.error.HTTPError as e:
        try:
            raw = e.read()
        except Exception:
            raw = b""
        status = e.code
    except OSError as e:
        raise TransportDown(type(e).__name__) from None
    parsed = None
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError, AttributeError):
        parsed = None
    return status, parsed, raw


class LabServer:
    """One console.py subprocess on dynamic loopback ports and a private DB."""

    def __init__(self, db_path):
        self.db_path = str(db_path)
        self.proc = None
        self.admin = None
        self.device = None

    def start(self):
        a, d = _free_port(), _free_port()
        self.admin = "http://127.0.0.1:%d" % a
        self.device = "http://127.0.0.1:%d" % d
        cmd = [
            sys.executable, "-B", str(CONSOLE),
            "--admin-port", str(a),
            "--device-port", str(d),
            "--db", self.db_path,
        ]
        # Server output is discarded: codes/tokens must never be printed.
        self.proc = subprocess.Popen(
            cmd, cwd=str(ROOT),
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        deadline = time.monotonic() + STARTUP_TIMEOUT
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                raise HarnessError("server exited early (code %s)" % self.proc.returncode)
            try:
                status, _parsed, _raw = _request(self.admin + "/api/family", "GET")
                if status == 200:
                    return
            except TransportDown:
                pass
            time.sleep(0.1)
        self.stop()
        raise HarnessError("server not ready within %ss" % STARTUP_TIMEOUT)

    def stop(self):
        p, self.proc = self.proc, None
        if p is None or p.poll() is not None:
            return
        p.terminate()
        try:
            p.wait(timeout=STOP_TIMEOUT)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait(timeout=STOP_TIMEOUT)


class Reliability:
    def __init__(self, rounds, interval, restart_every):
        self.rounds = rounds
        self.interval = interval
        self.restart_every = restart_every
        self.counters = {k: 0 for k in COUNTER_KEYS}
        self.tokens = {}
        self.server = None
        self.tmp = None
        self.db_path = None
        self.failure = None

    # -- lifecycle --------------------------------------------------------
    def run(self):
        started = time.monotonic()
        self.tmp = tempfile.TemporaryDirectory(prefix="kidfw-rel-")
        try:
            self._setup()
            self._loop()
        except HarnessError as e:
            self.failure = str(e)
        except Exception as e:  # noqa: BLE001 - report type name only, never detail
            self.failure = "unexpected:" + type(e).__name__
        finally:
            self._teardown()
        return self._summary(time.monotonic() - started)

    def _teardown(self):
        if self.server is not None:
            try:
                self.server.stop()
            except Exception:
                pass
        if self.tmp is not None:
            try:
                self.tmp.cleanup()
            except Exception:
                pass

    def _setup(self):
        self.db_path = Path(self.tmp.name) / "family-reliability.db"
        self.server = LabServer(self.db_path)
        self.server.start()
        self._pair_all()
        fam = self._fam()
        if {d["label"] for d in fam["devices"]} != {label for label, _ in DEVICES}:
            raise HarnessError("paired device labels mismatch")
        self.counters["devices_paired"] = CLIENTS

    def _pair_all(self):
        for label, platform in DEVICES:
            st, body, _ = _request(
                self.server.admin + "/api/invite", "POST",
                {"label": label, "platform": platform}, headers=LAB_HEADER,
            )
            if st != 200:
                raise HarnessError("invite failed (%d)" % st)
            code = (body or {}).get("code")
            if not (isinstance(code, str) and len(code) == 6 and code.isdigit()):
                raise HarnessError("invite code shape")
            st, body, _ = _request(
                self.server.device + "/v1/pair", "POST",
                {"code": code, "platform": platform},
            )
            if st != 200:
                raise HarnessError("pair failed (%d)" % st)
            token = (body or {}).get("token")
            if not (isinstance(token, str) and token):
                raise HarnessError("pair token shape")
            self.tokens[label] = token
        if len(set(self.tokens.values())) != CLIENTS:
            raise HarnessError("device tokens not distinct")

    # -- reads ------------------------------------------------------------
    def _fam(self):
        st, fam, _ = _request(self.server.admin + "/api/family", "GET")
        if st != 200:
            raise HarnessError("family read failed (%d)" % st)
        return fam

    def _read_rev(self):
        st, state, _ = _request(self.server.admin + "/api/state", "GET")
        if st != 200:
            raise HarnessError("state read failed (%d)" % st)
        return state["policy"]["revision"]

    def _snapshot(self):
        fam = self._fam()
        rev = self._read_rev()
        devices = {
            d["label"]: (
                d["platform"], d["profileId"], d["targetRevision"],
                d["lastRevision"], d["status"],
            )
            for d in fam["devices"]
        }
        return {
            "version": fam["version"],
            "persistent": fam["persistent"],
            "rev": rev,
            "devices": devices,
        }

    # -- per-round operations --------------------------------------------
    def _publish_step(self, r):
        home = None
        st, state, _ = _request(self.server.admin + "/api/state", "GET")
        if st != 200:
            raise HarnessError("state read failed (%d)" % st)
        home = state["policy"]
        cur = home["revision"]
        services = dict(home["services"])
        svc = SERVICES[r % len(SERVICES)]
        services[svc] = "allow" if services[svc] == "limit" else "limit"
        policy = {
            "schema": home["schema"],
            "revision": cur,
            "startHour": home["startHour"],
            "endHour": home["endHour"],
            "downtimeEnabled": home["downtimeEnabled"],
            "services": services,
        }
        st, _body, _ = _request(
            self.server.admin + "/api/publish", "POST",
            {"expectedRevision": cur, "policy": policy}, headers=LAB_HEADER,
        )
        if st != 200:
            raise HarnessError("publish failed (%d)" % st)
        self.counters["publishes"] += 1

    def _assert_all_pending(self, expected_rev):
        fam = self._fam()
        devs = fam["devices"]
        if len(devs) != CLIENTS:
            raise HarnessError("device count mismatch")
        for d in devs:
            if d["status"] != "pending" or d["targetRevision"] != expected_rev:
                raise HarnessError("expected all pending at target revision")

    def _isolate_one_ack(self, expected_rev):
        # Prove status isolation: acking one device must not disturb the rest.
        label0 = DEVICES[0][0]
        token0 = self.tokens[label0]
        st, body, _ = _request(
            self.server.device + "/v1/sync", "POST", {}, bearer(token0))
        if st != 200:
            raise HarnessError("isolation sync failed (%d)" % st)
        rev = body["policy"]["revision"]
        if rev != expected_rev:
            raise HarnessError("isolation revision mismatch")
        st, _body, _ = _request(
            self.server.device + "/v1/ack", "POST",
            {"revision": rev}, bearer(token0))
        if st != 200:
            raise HarnessError("isolation ack failed (%d)" % st)
        fam = self._fam()
        devs = {d["label"]: d for d in fam["devices"]}
        if devs[label0]["status"] != "synced":
            raise HarnessError("acked device not synced")
        pending_others = sum(
            1 for l, d in devs.items() if l != label0 and d["status"] == "pending")
        if pending_others != CLIENTS - 1:
            raise HarnessError("other devices not isolated as pending")
        self.counters["isolation_checks"] += 1

    def _clients_step(self, expected_rev):
        # Seven distinct concurrent synthetic HTTP clients, one device each.
        def worker(i):
            label, _platform = DEVICES[i]
            token = self.tokens[label]
            rec = {"i": i, "ok": False, "error": None}
            try:
                st, body, _raw = _request(
                    self.server.device + "/v1/sync", "POST", {}, bearer(token))
                if st != 200:
                    raise HarnessError("sync (%d)" % st)
                rev = body["policy"]["revision"]
                if rev != expected_rev:
                    raise HarnessError("sync revision mismatch")
                st, _body, _ = _request(
                    self.server.device + "/v1/ack", "POST",
                    {"revision": rev}, bearer(token))
                if st != 200:
                    raise HarnessError("ack (%d)" % st)
                st, _body, raw = _request(
                    self.server.device + "/v1/status", "POST", {}, bearer(token))
                if st != 200:
                    raise HarnessError("status (%d)" % st)
                for other in self.tokens:
                    if other != label and other.encode() in raw:
                        raise HarnessError("device status leaked another device")
                rec["ok"] = True
            except HarnessError as e:
                rec["error"] = str(e)
            except Exception as e:  # noqa: BLE001 - never surface raw detail
                rec["error"] = "unexpected:" + type(e).__name__
            return rec

        with concurrent.futures.ThreadPoolExecutor(max_workers=CLIENTS) as pool:
            recs = list(pool.map(worker, range(CLIENTS)))
        for rec in recs:
            if not rec["ok"]:
                raise HarnessError("client step failed: %s" % rec["error"])
        self.counters["syncs"] += CLIENTS
        self.counters["acks"] += CLIENTS
        self.counters["status_checks"] += CLIENTS

    def _assert_all_synced(self, expected_rev):
        fam = self._fam()
        for d in fam["devices"]:
            if (d["status"] != "synced" or d["lastRevision"] != expected_rev
                    or d["targetRevision"] != expected_rev):
                raise HarnessError("expected all synced at target revision")

    def _conflict_step(self, expected_rev):
        # Conflicting writes must be rejected with 409, not silently applied.
        st, state, _ = _request(self.server.admin + "/api/state", "GET")
        if st != 200:
            raise HarnessError("state read failed (%d)" % st)
        home = state["policy"]
        cur = home["revision"]
        if cur != expected_rev:
            raise HarnessError("revision drifted before conflict probe")
        if cur >= 2:
            stale = dict(home)
            stale["revision"] = cur - 1
            stale["services"] = dict(home["services"])
            st, _body, _ = _request(
                self.server.admin + "/api/publish", "POST",
                {"expectedRevision": cur - 1, "policy": stale}, headers=LAB_HEADER)
            if st != 409:
                raise HarnessError("stale publish expected 409, got %d" % st)
            self.counters["conflicts_expected"] += 1
        # Publishing the unchanged current policy must be rejected.
        st, _body, _ = _request(
            self.server.admin + "/api/publish", "POST",
            {"expectedRevision": cur, "policy": home}, headers=LAB_HEADER)
        if st != 409:
            raise HarnessError("unchanged publish expected 409, got %d" % st)
        self.counters["conflicts_expected"] += 1
        # A device acking a stale revision must be rejected.
        stale_rev = expected_rev - 1
        if stale_rev >= 1:
            label0 = DEVICES[0][0]
            st, _body, _ = _request(
                self.server.device + "/v1/ack", "POST",
                {"revision": stale_rev}, bearer(self.tokens[label0]))
            if st != 409:
                raise HarnessError("stale device ack expected 409, got %d" % st)
            self.counters["conflicts_expected"] += 1

    def round_once(self, r):
        self._publish_step(r)
        expected_rev = self._read_rev()
        self._assert_all_pending(expected_rev)
        self._isolate_one_ack(expected_rev)
        self._clients_step(expected_rev)
        self._assert_all_synced(expected_rev)
        self._conflict_step(expected_rev)
        self.counters["rounds_completed"] += 1

    def _restart(self):
        snap_before = self._snapshot()
        old_admin, old_device = self.server.admin, self.server.device
        self.server.stop()
        # The endpoint must be unavailable once the process is stopped.
        for url in (old_admin, old_device):
            try:
                _request(url + "/api/family", "GET", timeout=PROBE_TIMEOUT)
                raise HarnessError("endpoint still available after stop")
            except TransportDown:
                self.counters["unavailable_probes"] += 1
        # Relaunch the same DB on fresh isolated loopback ports.
        self.server = LabServer(self.db_path)
        self.server.start()
        snap_after = self._snapshot()
        if not snap_after["persistent"]:
            raise HarnessError("storage not persistent after restart")
        if snap_after["version"] != snap_before["version"]:
            raise HarnessError("version not preserved across restart")
        if snap_after["rev"] != snap_before["rev"]:
            raise HarnessError("policy revision not preserved across restart")
        if set(snap_after["devices"]) != set(snap_before["devices"]):
            raise HarnessError("device bindings not preserved across restart")
        for label, vals in snap_before["devices"].items():
            if snap_after["devices"][label] != vals:
                raise HarnessError("device binding changed across restart")
        self.counters["restarts"] += 1
        # Credentials preserved: every old token must still authenticate.
        for label, token in self.tokens.items():
            st, _body, _ = _request(
                self.server.device + "/v1/sync", "POST", {}, bearer(token))
            if st != 200:
                raise HarnessError("credential lost after restart")
            self.counters["restart_credential_checks"] += 1
        # All seven clients must still work after the restart.
        self._clients_step(snap_after["rev"])

    def _loop(self):
        for r in range(self.rounds):
            self.round_once(r)
            if (r + 1) % self.restart_every == 0:
                self._restart()
            if r < self.rounds - 1:
                time.sleep(self.interval)

    def _summary(self, elapsed):
        return {
            "ok": self.failure is None,
            "failure": self.failure,
            "duration_seconds": round(elapsed, 3),
            "rounds_requested": self.rounds,
            "rounds_completed": self.counters["rounds_completed"],
            "clients": CLIENTS,
            "restart_every": self.restart_every,
            "counters": self.counters,
        }


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Opt-in sustained reliability harness for the synthetic lab.")
    parser.add_argument("--rounds", type=int, default=10)
    parser.add_argument("--interval", type=float, default=0.1)
    parser.add_argument("--restart-every", type=int, default=5)
    args = parser.parse_args(argv)
    if args.rounds < 1:
        parser.error("--rounds must be >= 1")
    if args.interval < 0:
        parser.error("--interval must be >= 0")
    if args.restart_every < 1:
        parser.error("--restart-every must be >= 1")
    summary = Reliability(args.rounds, args.interval, args.restart_every).run()
    print(json.dumps(summary, ensure_ascii=False, separators=(",", ":")))
    return 0 if summary["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
