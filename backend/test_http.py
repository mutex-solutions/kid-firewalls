#!/usr/bin/env python3
"""Loopback-only HTTP tests for both lab ports (no external network)."""
import http.client
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parent
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

import console  # noqa: E402


class HttpClient:
    def __init__(self, port):
        self.port = port

    def request(self, method, path, body=None, headers=None, raw=None, timeout=8):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=timeout)
        hdrs = dict(headers or {})
        data = raw
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            hdrs.setdefault("Content-Type", "application/json")
        try:
            conn.request(method, path, body=data, headers=hdrs)
            resp = conn.getresponse()
            payload = resp.read()
            parsed = None
            if payload:
                try:
                    parsed = json.loads(payload.decode("utf-8"))
                except Exception:
                    parsed = payload
            return resp.status, dict(resp.getheaders()), parsed
        finally:
            conn.close()


class HttpLabTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        web = Path(cls.tmp.name)
        (web / "index.html").write_text("<!doctype html><title>lab</title>", encoding="utf-8")
        (web / "app.js").write_text("console.log(lab);", encoding="utf-8")
        (web / "console.css").write_text("body{color:#111}", encoding="utf-8")
        (web / "secret.txt").write_text("do not serve", encoding="utf-8")
        cls.admin_srv, cls.device_srv, cls.coord = console.make_servers(
            admin_port=0, device_port=0, web_dir=web, coordinator=console.Coordinator(
                console.reference.load_policy(console.DEFAULT_POLICY)
            )
        )
        cls.admin_port = cls.admin_srv.server_address[1]
        cls.device_port = cls.device_srv.server_address[1]
        cls.admin = HttpClient(cls.admin_port)
        cls.device = HttpClient(cls.device_port)
        cls.threads = []
        for server in (cls.admin_srv, cls.device_srv):
            t = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
            t.start()
            cls.threads.append(t)

    @classmethod
    def tearDownClass(cls):
        for server in (cls.admin_srv, cls.device_srv):
            server.shutdown()
            server.server_close()
        for t in cls.threads:
            t.join(timeout=3)
        cls.tmp.cleanup()

    def admin_headers(self, origin=False):
        h = {"X-Kidfw-Lab": "1"}
        if origin:
            h["Origin"] = f"http://127.0.0.1:{self.admin_port}"
        return h

    def test_static_allowlist_and_separation(self):
        status, headers, body = self.admin.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn("text/html", headers["Content-Type"])
        status, headers, _ = self.admin.request("GET", "/app.js")
        self.assertEqual(status, 200)
        self.assertIn("javascript", headers["Content-Type"])
        status, headers, _ = self.admin.request("GET", "/console.css")
        self.assertEqual(status, 200)
        self.assertIn("text/css", headers["Content-Type"])
        for path in ("/secret.txt", "/../shared/contract/family-policy.json", "/api/nope", "/index"):
            with self.subTest(path=path):
                status, _, parsed = self.admin.request("GET", path)
                self.assertEqual(status, 404)
                self.assertIn("error", parsed)
        status, _, parsed = self.admin.request("GET", "/app.js?x=1")
        self.assertEqual(status, 400)
        self.assertIn("error", parsed)
        # Device port does not serve UI or admin routes.
        for path in ("/", "/app.js", "/console.css", "/api/state"):
            with self.subTest(path=path):
                status, _, parsed = self.device.request("GET", path)
                self.assertEqual(status, 404)
                self.assertIn("error", parsed)
        # Admin port does not expose device API.
        status, _, parsed = self.admin.request("POST", "/v1/pair", body={"code": "123456", "platform": "android"}, headers=self.admin_headers())
        self.assertEqual(status, 404)
        status, _, parsed = self.admin.request("POST", "/v1/sync", body={}, headers=self.admin_headers())
        self.assertEqual(status, 404)

    def test_host_origin_lab_header_and_no_cors(self):
        status, headers, parsed = self.admin.request("GET", "/api/state", headers={"Host": "evil.example"})
        self.assertEqual(status, 403)
        self.assertIn("error", parsed)
        port = self.admin_port
        status, headers, parsed = self.admin.request(
            "GET", "/api/state", headers={"Host": f"127.0.0.1:{port}", "Origin": "https://evil.example"}
        )
        self.assertEqual(status, 403)
        status, headers, parsed = self.admin.request("OPTIONS", "/api/state")
        self.assertEqual(status, 405)
        self.assertNotIn("Access-Control-Allow-Origin", headers)
        # Missing lab header rejected.
        status, _, _ = self.admin.request(
            "POST", "/api/invite", body={"label": "Pixel 3", "platform": "android"}
        )
        self.assertEqual(status, 403)
        # Valid admin state and same-origin write.
        status, headers, state = self.admin.request(
            "GET", "/api/state", headers={"Host": f"localhost:{port}"}
        )
        self.assertEqual(status, 200)
        self.assertEqual(state["policy"]["revision"], 1)
        self.assertIs(state["canRollback"], False)
        self.assertEqual(state["devices"], [])
        self.assertNotIn("Access-Control-Allow-Origin", headers)

    def test_http_end_to_end_flow(self):
        headers = self.admin_headers(origin=True)
        # Invite requires exact content type and bounded json.
        status, _, _ = self.admin.request(
            "POST", "/api/invite", raw=b"x", headers=dict(headers, **{"Content-Type": "text/plain"})
        )
        self.assertEqual(status, 415)
        status, _, _ = self.admin.request(
            "POST", "/api/invite", raw=b"{}", headers=dict(headers, **{"Content-Type": "application/json"})
        )
        self.assertEqual(status, 400)
        status, _, invite = self.admin.request(
            "POST", "/api/invite", body={"label": "Pixel 3", "platform": "android"}, headers=headers
        )
        self.assertEqual(status, 200)
        self.assertRegex(invite["code"], r"^[0-9]{6}$")
        self.assertEqual(invite["expiresIn"], 300)
        # Wrong platform rejected.
        status, _, parsed = self.device.request(
            "POST", "/v1/pair", body={"code": invite["code"], "platform": "ios"},
            headers={"Host": f"127.0.0.1:{self.device_port}"}
        )
        self.assertEqual(status, 400)
        # Pair.
        status, _, paired = self.device.request(
            "POST", "/v1/pair", body={"code": invite["code"], "platform": "android"}
        )
        self.assertEqual(status, 200)
        token = paired["token"]
        self.assertEqual(paired["label"], "Pixel 3")
        auth = {"Authorization": f"Bearer {token}"}
        # Sync and ack.
        status, _, synced = self.device.request("POST", "/v1/sync", body={}, headers=auth)
        self.assertEqual(status, 200)
        self.assertEqual(synced["policy"]["revision"], 1)
        status, _, acked = self.device.request("POST", "/v1/ack", body={"revision": 1}, headers=auth)
        self.assertEqual(status, 200)
        self.assertEqual(acked, {"ok": True})
        # Invalid token => 401 on authenticated endpoints.
        for path, body in (("/v1/sync", {}), ("/v1/ack", {"revision": 1}), ("/v1/unpair", {})):
            status, _, _ = self.device.request("POST", path, body=body, headers={"Authorization": "Bearer nope"})
            self.assertEqual(status, 401)
        # Bad malformed policy must not replace state.
        state = self.admin.request("GET", "/api/state")[2]
        policy = state["policy"]
        bad_policy = dict(policy, revision=1, services=dict(policy["services"], facebook="pause"))
        status, _, _ = self.admin.request(
            "POST", "/api/publish", body={"expectedRevision": 1, "policy": bad_policy}, headers=headers
        )
        self.assertEqual(status, 400)
        self.assertEqual(self.admin.request("GET", "/api/state")[2]["policy"]["revision"], 1)
        # Publish revision 2 and stale ack 409.
        good = dict(policy, revision=1, services=dict(policy["services"], facebook="allow"))
        status, _, published = self.admin.request(
            "POST", "/api/publish", body={"expectedRevision": 1, "policy": good}, headers=headers
        )
        self.assertEqual(status, 200)
        self.assertEqual(published["policy"]["revision"], 2)
        self.assertEqual(published["devices"][0]["status"], "pending")
        status, _, err = self.device.request("POST", "/v1/ack", body={"revision": 1}, headers=auth)
        self.assertEqual(status, 409)
        self.assertIn("error", err)
        status, _, _ = self.device.request("POST", "/v1/ack", body={"revision": 2}, headers=auth)
        self.assertEqual(status, 200)
        # Rollback revision 3.
        status, _, rolled = self.admin.request(
            "POST", "/api/rollback", body={"expectedRevision": 2}, headers=headers
        )
        self.assertEqual(status, 200)
        self.assertEqual(rolled["policy"]["revision"], 3)
        self.assertIs(rolled["canRollback"], False)
        # Revoke then device sync gets 401.
        status, _, revoked = self.admin.request(
            "POST", "/api/revoke", body={"label": "Pixel 3"}, headers=headers
        )
        self.assertEqual(status, 200)
        self.assertEqual(revoked["devices"][0]["status"], "revoked")
        status, _, _ = self.device.request("POST", "/v1/sync", body={}, headers=auth)
        self.assertEqual(status, 401)

    def test_bounded_body_and_strict_json(self):
        headers = self.admin_headers()
        headers["Content-Type"] = "application/json"
        oversized = b"{" + b" " * (console.MAX_BODY + 10) + b"}"
        status, _, _ = self.admin.request("POST", "/api/invite", raw=oversized, headers=headers)
        self.assertEqual(status, 413)
        status, _, _ = self.admin.request("POST", "/api/invite", raw=b"{\"label\":\"Pixel 3\",\"label\":\"Pixel 6\",\"platform\":\"android\"}", headers=headers)
        self.assertEqual(status, 400)

    def test_unauthorized_sync_closes_connection_then_new_pair_succeeds(self):
        # Regression: a 401 returned before the JSON body is consumed used to
        # leave bytes ({}) on a persistent HTTP/1.1 connection, so the next
        # request line could be misparsed as 501. Errors must close the
        # connection, after which a fresh pairing must succeed.
        admin_headers = self.admin_headers()
        status, _, invite = self.admin.request(
            "POST", "/api/invite", body={"label": "Pixel 6", "platform": "android"},
            headers=admin_headers
        )
        self.assertEqual(status, 200)
        status, _, paired = self.device.request(
            "POST", "/v1/pair", body={"code": invite["code"], "platform": "android"}
        )
        self.assertEqual(status, 200)
        stale_token = paired["token"]
        status, _, _ = self.admin.request(
            "POST", "/api/revoke", body={"label": "Pixel 6"}, headers=admin_headers
        )
        self.assertEqual(status, 200)
        conn = http.client.HTTPConnection("127.0.0.1", self.device_port, timeout=8)
        try:
            # Unauthorized sync with an unread JSON body on an HTTP/1.1 connection.
            payload = json.dumps({}).encode("utf-8")
            conn.request(
                "POST", "/v1/sync", body=payload,
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {stale_token}",
                },
            )
            resp = conn.getresponse()
            self.assertEqual(resp.status, 401)
            self.assertEqual((resp.getheader("Connection") or "").lower(), "close")
            self.assertTrue(resp.will_close)
            parsed = json.loads(resp.read().decode("utf-8"))
            self.assertIn("error", parsed)
            self.assertIsNone(conn.sock)
            # Same HTTPConnection object reconnects for a fresh invite + pair.
            status, _, invite2 = self.admin.request(
                "POST", "/api/invite", body={"label": "Pixel 6", "platform": "android"},
                headers=admin_headers
            )
            self.assertEqual(status, 200)
            pair_body = json.dumps({"code": invite2["code"], "platform": "android"}).encode("utf-8")
            conn.request(
                "POST", "/v1/pair", body=pair_body,
                headers={"Content-Type": "application/json"},
            )
            resp2 = conn.getresponse()
            self.assertEqual(resp2.status, 200)
            paired2 = json.loads(resp2.read().decode("utf-8"))
            self.assertEqual(paired2["label"], "Pixel 6")
            self.assertNotEqual(paired2["token"], stale_token)
        finally:
            conn.close()

    def test_notes_file_exists(self):
        notes = (BASE / "NOTES.md").read_text(encoding="utf-8")
        self.assertIn("no monitoring", notes.lower())
        self.assertIn("X-Kidfw-Lab", notes)


if __name__ == "__main__":
    unittest.main()
