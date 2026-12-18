#!/usr/bin/env python3
"""Two-port loopback-only HTTP server for the synthetic Family Console lab.

Run:
    python3 -B backend/console.py --admin-port 18745 --device-port 18744

Admin UI/API listens on 127.0.0.1:<admin-port>; the device-only API listens on
127.0.0.1:<device-port>. Standard library only, explicit separation between
admin and device handlers, bounded request bodies, strict JSON, no request
logging, no redirects, no CORS, no outbound network, no persistence unless a
private --db path is supplied.
"""
from __future__ import annotations

import argparse
import http.server
import json
import socket
import sys
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

from coordinator import Coordinator, CoordinatorError, LABEL_PLATFORMS, PLATFORMS, reference

import insights
import settings

BASE_DIR = Path(__file__).resolve().parent
ROOT_DIR = BASE_DIR.parent
DEFAULT_WEB_DIR = ROOT_DIR / "apps" / "web"
DEFAULT_POLICY = ROOT_DIR / "shared" / "contract" / "family-policy.json"
MAX_BODY = 16384
MAX_RESTORE_BODY = 262144
REQUEST_TIMEOUT = 8

STATIC_FILES = {
    **{f"/{n}.js": (f"{n}.js", "text/javascript; charset=utf-8")
       for n in ("planner", "tools", "locale", "hub", "compare")},
    **{f"/{n}.css": (f"{n}.css", "text/css; charset=utf-8")
       for n in ("planner", "tools", "hub", "compare")},
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/console.css": ("console.css", "text/css; charset=utf-8"),
}

ADMIN_WRITE_ROUTES = {
    "/api/assign/bulk", "/api/config/restore", "/api/simulate", "/api/conflicts",
    "/api/invite",
    "/api/publish",
    "/api/rollback",
    "/api/revoke",
    "/api/assign",
    "/api/profile/publish",
    "/api/profile/restore",
    "/api/profile/create",
    "/api/profile/rename",
    "/api/schedule",
    "/api/exception",
    "/api/exception/cancel",
    "/api/request/decide",
}


class LabServer(http.server.ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True
    request_queue_size = 32

    def __init__(self, address, handler, coordinator, role, web_dir):
        self.coordinator = coordinator
        self.role = role
        self.web_dir = Path(web_dir)
        super().__init__(address, handler)

    def server_bind(self):
        # Default to IPv4 loopback; containers may explicitly opt into the
        # private container network with 0.0.0.0 while publishing only loopback.
        if self.server_address[0] not in ("127.0.0.1", "0.0.0.0"):
            raise ValueError("lab server must bind loopback or the container wildcard")
        super().server_bind()

    def handle_error(self, request, client_address):
        # Never print tracebacks that might echo credentials or request data.
        return


class BaseHandler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "FamilyConsole/" + settings.VERSION
    sys_version = ""
    timeout = REQUEST_TIMEOUT

    # Suppress all request/error logging (credentials and codes never logged).
    def log_message(self, format, *args):
        return

    def log_error(self, format, *args):
        return

    # -- response helpers ------------------------------------------------
    def _send_bytes(self, status, body, content_type, extra_headers=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if extra_headers:
            for name, value in extra_headers:
                self.send_header(name, value)
        self.end_headers()
        if self.command != "HEAD":
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError, OSError):
                pass

    def _send_json(self, status, payload, extra_headers=None):
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self._send_bytes(status, body, "application/json; charset=utf-8", extra_headers)

    def _fail(self, status, message):
        # Errors may leave unread request bytes on a persistent HTTP/1.1
        # connection (for example an authenticated call rejected before its
        # body is read). Always close the connection so stale bytes cannot be
        # parsed as the next request line.
        self.close_connection = True
        self._send_json(status, {"error": message}, extra_headers=[("Connection", "close")])

    # -- request validation ---------------------------------------------
    def _bound_port(self):
        return self.server.server_address[1]

    def _check_host_and_origin(self):
        port = self._bound_port()
        allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
        host = self.headers.get("Host")
        if host is None or host.strip().lower() not in allowed_hosts:
            self._fail(403, "invalid host")
            return False
        origin = self.headers.get("Origin")
        if origin is not None:
            allowed_origins = {f"http://127.0.0.1:{port}", f"http://localhost:{port}"}
            if origin.strip().lower() not in allowed_origins:
                self._fail(403, "invalid origin")
                return False
        return True

    def _clean_path(self):
        if not self.path.startswith("/"):
            return None
        split = urlsplit(self.path)
        if split.scheme or split.netloc or split.query or split.fragment:
            return None
        return split.path

    def _body_limit(self):
        return MAX_RESTORE_BODY if self._clean_path() == "/api/config/restore" else MAX_BODY

    def _check_post_headers(self):
        if self.headers.get("Transfer-Encoding") is not None:
            self._fail(400, "transfer encoding not supported")
            return False
        content_type = self.headers.get("Content-Type", "")
        media_type = content_type.split(";", 1)[0].strip().lower()
        if media_type != "application/json":
            self._fail(415, "content type must be application/json")
            return False
        raw_length = self.headers.get("Content-Length")
        if raw_length is None:
            self._fail(411, "content length required")
            return False
        raw_length = raw_length.strip()
        if not raw_length or not raw_length.isdigit():
            self._fail(400, "invalid content length")
            return False
        length = int(raw_length)
        if length > self._body_limit():
            self._fail(413, "payload too large")
            return False
        return True

    def _read_json_body(self):
        raw_length = self.headers.get("Content-Length", "0").strip()
        try:
            length = int(raw_length)
        except ValueError:
            self._fail(400, "invalid content length")
            return None
        if length < 0 or length > self._body_limit():
            self._fail(413 if length > 0 else 400, "payload too large" if length > 0 else "invalid content length")
            return None
        raw = self.rfile.read(length)
        if len(raw) != length:
            self._fail(400, "incomplete body")
            return None
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            self._fail(400, "invalid JSON")
            return None
        try:
            data = reference._loads(text)
        except (reference.ContractError, RecursionError, ValueError):
            self._fail(400, "invalid JSON")
            return None
        if type(data) is not dict:
            self._fail(400, "JSON body must be an object")
            return None
        return data

    def _expect_keys(self, data, keys):
        if set(data.keys()) != set(keys):
            self._fail(400, "invalid request body")
            return False
        return True

    def _dispatch_error(self, exc):
        if isinstance(exc, CoordinatorError):
            self._fail(exc.status, exc.message)
        else:
            # Never leak internal details or credentials.
            self._fail(400, "request failed")

    # -- shared method guards -------------------------------------------
    def do_OPTIONS(self):
        self._fail(405, "method not allowed")

    def do_HEAD(self):
        self._fail(405, "method not allowed")

    def do_PUT(self):
        self._fail(405, "method not allowed")

    def do_DELETE(self):
        self._fail(405, "method not allowed")

    def do_PATCH(self):
        self._fail(405, "method not allowed")


class AdminHandler(BaseHandler):
    """Admin UI and management API; never exposes device API routes."""

    def do_GET(self):
        if not self._check_host_and_origin():
            return
        path = self._clean_path()
        if path is None:
            self._fail(400, "invalid path")
            return
        if path == "/api/state":
            self._send_json(200, self.server.coordinator.state())
            return
        if path == "/api/family":
            self._send_json(200, self.server.coordinator.family())
            return
        if path == "/api/config/export":
            try:
                self._send_json(200, self.server.coordinator.export_config())
            except CoordinatorError as exc:
                self._dispatch_error(exc)
            return
        if path == "/api/manage":
            self._send_json(200, self.server.coordinator.manage())
            return
        if path in STATIC_FILES:
            filename, content_type = STATIC_FILES[path]
            try:
                body = (self.server.web_dir / filename).read_bytes()
            except OSError:
                self._fail(404, "not found")
                return
            self._send_bytes(200, body, content_type)
            return
        self._fail(404, "not found")

    def do_POST(self):
        if not self._check_host_and_origin():
            return
        path = self._clean_path()
        if path is None:
            self._fail(400, "invalid path")
            return
        if path not in ADMIN_WRITE_ROUTES:
            self._fail(404, "not found")
            return
        if self.headers.get("X-Kidfw-Lab") != "1":
            self._fail(403, "missing lab header")
            return
        if not self._check_post_headers():
            return
        data = self._read_json_body()
        if data is None:
            return
        coordinator = self.server.coordinator
        try:
            if path == "/api/assign/bulk":
                if not self._expect_keys(data, ("labels", "profileId", "expectedVersion")):
                    return
                self._send_json(200, coordinator.bulk_assign(
                    data["labels"], data["profileId"], data["expectedVersion"]))
            elif path == "/api/config/restore":
                if not self._expect_keys(data, ("config", "expectedVersion")):
                    return
                self._send_json(200, coordinator.restore_config(data["config"], data["expectedVersion"]))
            elif path == "/api/simulate":
                keys = ("label", "date", "time", "service", "kind", "signal")
                if not self._expect_keys(data, keys):
                    return
                self._send_json(200, insights.simulate(coordinator.manage(), *(data[k] for k in keys)))
            elif path == "/api/conflicts":
                if not self._expect_keys(data, ("windows", "holidays")):
                    return
                self._send_json(200, insights.conflicts(data["windows"], data["holidays"]))
            elif path == "/api/invite":
                if not self._expect_keys(data, ("label", "platform")):
                    return
                result = coordinator.invite(data["label"], data["platform"])
                self._send_json(200, result)
            elif path == "/api/publish":
                if not self._expect_keys(data, ("expectedRevision", "policy")):
                    return
                result = coordinator.publish(data["expectedRevision"], data["policy"])
                self._send_json(200, result)
            elif path == "/api/rollback":
                if not self._expect_keys(data, ("expectedRevision",)):
                    return
                result = coordinator.rollback(data["expectedRevision"])
                self._send_json(200, result)
            elif path == "/api/revoke":
                if not self._expect_keys(data, ("label",)):
                    return
                result = coordinator.revoke(data["label"])
                self._send_json(200, result)
            elif path == "/api/assign":
                if not self._expect_keys(data, ("label", "profileId", "expectedVersion")):
                    return
                result = coordinator.assign(
                    data["label"], data["profileId"], data["expectedVersion"]
                )
                self._send_json(200, result)
            elif path == "/api/profile/publish":
                if not self._expect_keys(data, ("profileId", "expectedVersion", "policy")):
                    return
                result = coordinator.publish_profile(
                    data["profileId"], data["expectedVersion"], data["policy"]
                )
                self._send_json(200, result)
            elif path == "/api/profile/restore":
                if not self._expect_keys(data, ("profileId", "expectedVersion", "revision")):
                    return
                result = coordinator.restore_profile(
                    data["profileId"], data["expectedVersion"], data["revision"]
                )
                self._send_json(200, result)
            elif path == "/api/profile/create":
                if not self._expect_keys(data, ("name", "copyFrom", "expectedVersion")):
                    return
                result = coordinator.create_profile(
                    data["name"], data["copyFrom"], data["expectedVersion"]
                )
                self._send_json(200, result)
            elif path == "/api/profile/rename":
                if not self._expect_keys(data, ("profileId", "name", "expectedVersion")):
                    return
                result = coordinator.rename_profile(
                    data["profileId"], data["name"], data["expectedVersion"]
                )
                self._send_json(200, result)
            elif path == "/api/schedule":
                if not self._expect_keys(data, ("profileId", "windows", "holidays", "expectedVersion")):
                    return
                result = coordinator.set_schedule(
                    data["profileId"], data["windows"], data["holidays"], data["expectedVersion"]
                )
                self._send_json(200, result)
            elif path == "/api/exception":
                if not self._expect_keys(data, ("label", "service", "minutes", "expectedVersion")):
                    return
                result = coordinator.add_exception(
                    data["label"], data["service"], data["minutes"], data["expectedVersion"]
                )
                self._send_json(200, result)
            elif path == "/api/exception/cancel":
                if not self._expect_keys(data, ("id", "expectedVersion")):
                    return
                result = coordinator.cancel_exception(
                    data["id"], data["expectedVersion"]
                )
                self._send_json(200, result)
            elif path == "/api/request/decide":
                if not self._expect_keys(data, ("id", "decision", "expectedVersion")):
                    return
                result = coordinator.decide_request(
                    data["id"], data["decision"], data["expectedVersion"]
                )
                self._send_json(200, result)
        except Exception as exc:  # noqa: BLE001 - converted to short JSON error
            self._dispatch_error(exc)


class DeviceHandler(BaseHandler):
    """Device-only API; never serves the UI or admin routes."""

    def do_GET(self):
        if not self._check_host_and_origin():
            return
        self._fail(404, "not found")

    def _bearer_token(self):
        header = self.headers.get("Authorization")
        if header is None:
            return None
        parts = header.split()
        if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1]:
            return None
        return parts[1]

    def do_POST(self):
        if not self._check_host_and_origin():
            return
        path = self._clean_path()
        if path is None:
            self._fail(400, "invalid path")
            return
        if path not in ("/v1/pair", "/v1/sync", "/v1/ack", "/v1/unpair", "/v1/request", "/v1/status"):
            self._fail(404, "not found")
            return
        coordinator = self.server.coordinator
        token = None
        if path != "/v1/pair":
            token = self._bearer_token()
            try:
                coordinator.authenticate(token)
            except CoordinatorError as exc:
                self._fail(exc.status, exc.message)
                return
        if not self._check_post_headers():
            return
        data = self._read_json_body()
        if data is None:
            return
        try:
            if path == "/v1/pair":
                if not self._expect_keys(data, ("code", "platform")):
                    return
                result = coordinator.pair(data["code"], data["platform"])
                self._send_json(200, result)
            elif path == "/v1/sync":
                if not self._expect_keys(data, ()):
                    return
                self._send_json(200, coordinator.sync(token))
            elif path == "/v1/ack":
                if not self._expect_keys(data, ("revision",)):
                    return
                self._send_json(200, coordinator.ack(token, data["revision"]))
            elif path == "/v1/unpair":
                if not self._expect_keys(data, ()):
                    return
                self._send_json(200, coordinator.unpair(token))
            elif path == "/v1/status":
                if not self._expect_keys(data, ()):
                    return
                self._send_json(200, coordinator.request_status(token))
            elif path == "/v1/request":
                if not self._expect_keys(data, ("service", "minutes")):
                    return
                self._send_json(200, coordinator.request(token, data["service"], data["minutes"]))
        except Exception as exc:  # noqa: BLE001 - converted to short JSON error
            self._dispatch_error(exc)


def make_servers(admin_port=0, device_port=0, web_dir=DEFAULT_WEB_DIR, policy_path=DEFAULT_POLICY,
                 coordinator=None, db_path=None, bind_host="127.0.0.1"):
    """Create (but do not start) the admin and device listeners."""
    if bind_host not in ("127.0.0.1", "0.0.0.0"):
        raise ValueError("bind_host must be 127.0.0.1 or 0.0.0.0")
    if coordinator is None:
        policy = reference.load_policy(policy_path)
        coordinator = Coordinator(policy, db_path=db_path)
    admin = LabServer((bind_host, admin_port), AdminHandler, coordinator, "admin", web_dir)
    try:
        device = LabServer((bind_host, device_port), DeviceHandler, coordinator, "device", web_dir)
    except Exception:
        admin.server_close()
        raise
    return admin, device, coordinator


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Loopback-only synthetic Family Console lab server (no monitoring)."
    )
    parser.add_argument("--version", action="version", version=settings.VERSION)
    parser.add_argument("--admin-port", type=int)
    parser.add_argument("--device-port", type=int)
    parser.add_argument("--bind-host", default=None)
    parser.add_argument("--web-dir", default=str(DEFAULT_WEB_DIR))
    parser.add_argument("--policy", default=str(DEFAULT_POLICY))
    parser.add_argument("--db", default=None)
    args = parser.parse_args(argv)
    try:
        if args.admin_port is None:
            args.admin_port = settings.port('admin_port')
        if args.device_port is None:
            args.device_port = settings.port('device_port')
        if args.db is None:
            args.db = settings.db_path()
        if args.bind_host is None:
            args.bind_host = settings.bind_host()
    except ValueError as exc:
        parser.error(str(exc))
    for name, value in (("admin-port", args.admin_port), ("device-port", args.device_port)):
        if not 0 <= value <= 65535:
            parser.error(f"{name} must be in 0..65535")
    if args.admin_port != 0 and args.admin_port == args.device_port:
        parser.error("admin-port and device-port must differ")
    if args.bind_host not in ("127.0.0.1", "0.0.0.0"):
        parser.error("bind-host must be 127.0.0.1 or 0.0.0.0")
    return args


def main(argv=None):
    args = parse_args(argv)
    try:
        admin, device, coordinator = make_servers(
            admin_port=args.admin_port,
            device_port=args.device_port,
            web_dir=args.web_dir,
            policy_path=args.policy,
            db_path=args.db,
            bind_host=args.bind_host,
        )
    except CoordinatorError as exc:
        print(f"cannot initialize lab state: {exc.message}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"cannot bind lab ports: {exc}", file=sys.stderr)
        return 2
    threads = []
    for server in (admin, device):
        thread = threading.Thread(
            target=server.serve_forever,
            kwargs={"poll_interval": 0.2},
            daemon=True,
        )
        thread.start()
        threads.append(thread)
    try:
        while any(thread.is_alive() for thread in threads):
            time.sleep(0.2)
    except KeyboardInterrupt:
        pass
    finally:
        for server in (admin, device):
            try:
                server.shutdown()
            except Exception:
                pass
            server.server_close()
        coordinator.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
