#!/usr/bin/env python3
"""Test-only loopback step driver for the synthetic family console QA flow.

It talks only to the loopback admin endpoint and never logs invite codes or
pairing tokens.
"""
from __future__ import annotations

import argparse
import copy
import json
import sys
import time
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, HTTPServer

DRIVER_HOST = "127.0.0.1"
ADMIN_HOST = "127.0.0.1"
DEFAULT_PORT = 18746
DEFAULT_ADMIN_PORT = 18745
ACK_TIMEOUT_SECONDS = 5.0
POLL_INTERVAL_SECONDS = 0.1
HTTP_TIMEOUT_SECONDS = 8.0
MAX_DRIVER_REQUEST_BYTES = 4096
MAX_ADMIN_RESPONSE_BYTES = 65536
POLICY_SCHEMA = "kidfw.lab/1"

LABEL_PLATFORM = {
    "Pixel 3": "android",
    "Pixel 6": "android",
    "iPhone SE": "ios",
    "iPhone 16": "ios",
    "iPhone 17 Pro Max": "ios",
    "iPad Air": "ios",
    "iPad Pro": "ios",
}

STEPS = ("begin", "publish", "rollback", "revoke", "again", "done")
DEVICE_STATUSES = {"synced", "pending", "revoked"}


class DriverError(Exception):
    def __init__(self, reason: str, status: int = 409) -> None:
        super().__init__(reason)
        self.reason = reason
        self.status = status


def _reject_json_constant(value):
    raise ValueError("invalid json constant")


def _parse_json_bytes(raw: bytes):
    return json.loads(raw.decode("utf-8"), parse_constant=_reject_json_constant)


def emit_error(reason: str) -> None:
    line = json.dumps({"error": reason}, ensure_ascii=False, separators=(",", ":"))
    sys.stderr.write(line + "\n")
    sys.stderr.flush()


def emit_stage(label: str, step: str, revision: int, status: str, outcome: str) -> None:
    line = json.dumps(
        {
            "label": label,
            "step": step,
            "revision": revision,
            "status": status,
            "outcome": outcome,
        },
        ensure_ascii=False,
        separators=(",", ":"),
    )
    sys.stdout.write(line + "\n")
    sys.stdout.flush()


class AdminClient:
    def __init__(self, port: int) -> None:
        self.port = port

    def request(self, method: str, path: str, payload=None,
                timeout: float = HTTP_TIMEOUT_SECONDS,
                fail_reason: str = "admin request failed") -> dict:
        headers = {
            "Host": f"127.0.0.1:{self.port}",
            "Accept": "application/json",
            "Connection": "close",
        }
        body = None
        if payload is not None:
            try:
                body = json.dumps(
                    payload, ensure_ascii=False, separators=(",", ":")
                ).encode("utf-8")
            except (TypeError, ValueError, UnicodeError):
                raise DriverError("admin request invalid", 424) from None
            if len(body) > MAX_ADMIN_RESPONSE_BYTES:
                raise DriverError("admin request too large", 424) from None
            headers["Content-Type"] = "application/json"
            headers["Content-Length"] = str(len(body))
            headers["X-Kidfw-Lab"] = "1"
            headers["Origin"] = f"http://127.0.0.1:{self.port}"

        conn = None
        try:
            conn = HTTPConnection(ADMIN_HOST, self.port, timeout=timeout)
            conn.request(method, path, body=body, headers=headers)
            response = conn.getresponse()
            status = response.status
            raw = response.read(MAX_ADMIN_RESPONSE_BYTES + 1)
        except (OSError, HTTPException, ValueError):
            raise DriverError(fail_reason, 424) from None
        finally:
            if conn is not None:
                try:
                    conn.close()
                except OSError:
                    pass

        if status != 200:
            raise DriverError(fail_reason, 424)
        if len(raw) > MAX_ADMIN_RESPONSE_BYTES:
            raise DriverError("admin response too large", 424)
        try:
            data = _parse_json_bytes(raw)
        except (UnicodeError, ValueError, RecursionError):
            raise DriverError("admin response invalid", 424) from None
        if type(data) is not dict:
            raise DriverError("admin response invalid", 424)
        return data


def _validate_state(data: dict) -> dict:
    if type(data) is not dict:
        raise DriverError("admin state invalid", 424)
    policy = data.get("policy")
    if type(policy) is not dict:
        raise DriverError("admin state invalid", 424)
    if policy.get("schema") != POLICY_SCHEMA:
        raise DriverError("admin state invalid", 424)
    revision = policy.get("revision")
    if type(revision) is not int or not 1 <= revision <= 2147483647:
        raise DriverError("admin state invalid", 424)
    services = policy.get("services")
    if type(services) is not dict or type(services.get("facebook")) is not str:
        raise DriverError("admin state invalid", 424)
    devices = data.get("devices")
    if type(devices) is not list:
        raise DriverError("admin state invalid", 424)
    for row in devices:
        if type(row) is not dict:
            raise DriverError("admin state invalid", 424)
        if type(row.get("label")) is not str:
            raise DriverError("admin state invalid", 424)
        if row.get("status") not in DEVICE_STATUSES:
            raise DriverError("admin state invalid", 424)
    return data


class StepDriver:
    def __init__(self, label: str, admin_port: int) -> None:
        self.label = label
        self.platform = LABEL_PLATFORM[label]
        self.admin = AdminClient(admin_port)
        self.stage = "new"
        self.base_revision = None
        self.current_revision = None

    def _get_state(self, timeout: float = HTTP_TIMEOUT_SECONDS) -> dict:
        data = self.admin.request(
            "GET", "/api/state", timeout=timeout,
            fail_reason="admin state unavailable",
        )
        return _validate_state(data)

    def _find_device(self, state: dict):
        matches = [
            row for row in state["devices"]
            if row.get("label") == self.label
        ]
        if len(matches) > 1:
            raise DriverError("device state ambiguous", 424)
        return matches[0] if matches else None

    def _assert_policy(self, state: dict, revision: int, facebook: str,
                       reason: str) -> None:
        policy = state["policy"]
        if policy["revision"] != revision:
            raise DriverError("revision mismatch", 409)
        if policy["services"].get("facebook") != facebook:
            raise DriverError(reason, 409)

    def _issue_invite(self) -> str:
        response = self.admin.request(
            "POST", "/api/invite",
            {"label": self.label, "platform": self.platform},
            fail_reason="invite rejected",
        )
        code = response.get("code")
        if (type(code) is not str or len(code) != 6
                or not code.isascii() or not code.isdigit()):
            raise DriverError("invite response invalid", 424)
        return code

    def _wait_for_ack(self, expected_revision: int) -> dict:
        deadline = time.monotonic() + ACK_TIMEOUT_SECONDS
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            try:
                state = self._get_state(
                    timeout=min(HTTP_TIMEOUT_SECONDS, max(0.05, remaining))
                )
            except DriverError:
                state = None
            if state is not None:
                row = self._find_device(state)
                if (row is not None
                        and row.get("status") == "synced"
                        and row.get("lastRevision") == expected_revision):
                    return state
            pause = min(POLL_INTERVAL_SECONDS, deadline - time.monotonic())
            if pause > 0:
                time.sleep(pause)
        raise DriverError("device ack not verified", 409)

    def _wait_for_revoked(self) -> dict:
        deadline = time.monotonic() + ACK_TIMEOUT_SECONDS
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            try:
                state = self._get_state(
                    timeout=min(HTTP_TIMEOUT_SECONDS, max(0.05, remaining))
                )
            except DriverError:
                state = None
            if state is not None:
                row = self._find_device(state)
                if row is not None and row.get("status") == "revoked":
                    return state
            pause = min(POLL_INTERVAL_SECONDS, deadline - time.monotonic())
            if pause > 0:
                time.sleep(pause)
        raise DriverError("unpair not verified", 409)

    def begin(self) -> dict:
        if self.stage != "new":
            raise DriverError("step out of order", 409)
        state = self._get_state()
        revision = state["policy"]["revision"]
        self._assert_policy(state, revision, "limit", "unexpected initial policy")
        code = self._issue_invite()
        self.base_revision = revision
        self.current_revision = revision
        self.stage = "begin"
        emit_stage(
            self.label, "begin", revision,
            "invite_issued", "facebook_limit_verified",
        )
        return {"label": self.label, "code": code, "revision": revision}

    def publish(self) -> dict:
        if self.stage != "begin":
            raise DriverError("step out of order", 409)
        expected = self.base_revision
        state = self._wait_for_ack(expected)
        self._assert_policy(state, expected, "limit", "unexpected device policy")
        policy = copy.deepcopy(state["policy"])
        policy["revision"] = expected
        policy["services"]["facebook"] = "allow"
        response = self.admin.request(
            "POST", "/api/publish",
            {"expectedRevision": expected, "policy": policy},
            fail_reason="publish rejected",
        )
        response = _validate_state(response)
        if response["policy"]["revision"] != expected + 1:
            raise DriverError("publish revision mismatch", 424)
        if response["policy"]["services"].get("facebook") != "allow":
            raise DriverError("publish policy mismatch", 424)
        self.current_revision = expected + 1
        self.stage = "publish"
        emit_stage(
            self.label, "publish", expected + 1,
            "published", "device_ack_verified_and_facebook_allow",
        )
        return {"revision": expected + 1}

    def rollback(self) -> dict:
        if self.stage != "publish":
            raise DriverError("step out of order", 409)
        expected = self.current_revision
        state = self._wait_for_ack(expected)
        self._assert_policy(state, expected, "allow", "unexpected device policy")
        response = self.admin.request(
            "POST", "/api/rollback",
            {"expectedRevision": expected},
            fail_reason="rollback rejected",
        )
        response = _validate_state(response)
        if response["policy"]["revision"] != expected + 1:
            raise DriverError("rollback revision mismatch", 424)
        if response["policy"]["services"].get("facebook") != "limit":
            raise DriverError("rollback policy mismatch", 424)
        self.current_revision = expected + 1
        self.stage = "rollback"
        emit_stage(
            self.label, "rollback", expected + 1,
            "rolled_back", "device_ack_verified_and_facebook_limit",
        )
        return {"revision": expected + 1}

    def revoke(self) -> dict:
        if self.stage != "rollback":
            raise DriverError("step out of order", 409)
        expected = self.current_revision
        state = self._wait_for_ack(expected)
        self._assert_policy(state, expected, "limit", "unexpected device policy")
        response = self.admin.request(
            "POST", "/api/revoke",
            {"label": self.label},
            fail_reason="revoke rejected",
        )
        response = _validate_state(response)
        if response["policy"]["revision"] != expected:
            raise DriverError("revision mismatch", 424)
        row = self._find_device(response)
        if row is None or row.get("status") != "revoked":
            raise DriverError("revoke not reflected", 424)
        self.stage = "revoke"
        emit_stage(
            self.label, "revoke", expected,
            "revoked", "device_ack_verified",
        )
        return {"ok": True}

    def again(self) -> dict:
        if self.stage != "revoke":
            raise DriverError("step out of order", 409)
        expected = self.current_revision
        state = self._get_state()
        self._assert_policy(state, expected, "limit", "unexpected policy")
        row = self._find_device(state)
        if row is None or row.get("status") != "revoked":
            raise DriverError("device not revoked", 409)
        code = self._issue_invite()
        self.stage = "again"
        emit_stage(
            self.label, "again", expected,
            "invite_issued", "facebook_limit_verified",
        )
        return {"label": self.label, "code": code, "revision": expected}

    def done(self) -> dict:
        if self.stage != "again":
            raise DriverError("step out of order", 409)
        expected = self.current_revision
        state = self._wait_for_revoked()
        self._assert_policy(state, expected, "limit", "unexpected policy")
        self.stage = "done"
        emit_stage(
            self.label, "done", expected,
            "revoked", "unpair_verified",
        )
        return {"ok": True}


class DriverRequestHandler(BaseHTTPRequestHandler):
    server_version = "FamilyQaDriver"
    sys_version = ""

    def log_message(self, format, *args):
        return

    def _send(self, status: int, obj: dict) -> None:
        try:
            body = json.dumps(
                obj, ensure_ascii=False, separators=(",", ":")
            ).encode("utf-8")
        except (TypeError, ValueError, UnicodeError):
            body = b'{"error":"driver error"}'
        try:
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

    def _fail(self, status: int, reason: str) -> None:
        emit_error(reason)
        self._send(status, {"error": reason})

    def do_POST(self) -> None:
        if self.path != "/step":
            self._fail(404, "not found")
            return
        media = self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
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

        driver = self.server.driver
        try:
            if step == "begin":
                result = driver.begin()
            elif step == "publish":
                result = driver.publish()
            elif step == "rollback":
                result = driver.rollback()
            elif step == "revoke":
                result = driver.revoke()
            elif step == "again":
                result = driver.again()
            else:
                result = driver.done()
        except DriverError as exc:
            self._fail(exc.status, exc.reason)
            return
        except Exception:
            self._fail(409, "step failed")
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


class DriverHTTPServer(HTTPServer):
    allow_reuse_address = True

    def __init__(self, address, driver: StepDriver) -> None:
        self.driver = driver
        super().__init__(address, DriverRequestHandler)


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Test-only loopback step driver for synthetic QA."
    )
    parser.add_argument("--label", required=True)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--admin-port", type=int, default=DEFAULT_ADMIN_PORT)
    args = parser.parse_args(argv)
    if args.label not in LABEL_PLATFORM:
        parser.error("unsupported synthetic label")
    for name, value in (("--port", args.port), ("--admin-port", args.admin_port)):
        if not 1 <= value <= 65535:
            parser.error(f"{name} out of range")
    if args.port == args.admin_port:
        parser.error("ports must differ")
    return args


def main(argv=None) -> int:
    args = parse_args(argv)
    driver = StepDriver(args.label, args.admin_port)
    try:
        server = DriverHTTPServer((DRIVER_HOST, args.port), driver)
    except OSError:
        emit_error("cannot bind driver port")
        return 2
    try:
        server.serve_forever(poll_interval=0.2)
    except KeyboardInterrupt:
        pass
    finally:
        try:
            server.server_close()
        except OSError:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
