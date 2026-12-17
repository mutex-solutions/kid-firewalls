#!/usr/bin/env python3
"""Unit tests for the synthetic Family Console coordinator (no network)."""
import sys
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parent
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

import coordinator as mod  # noqa: E402
from coordinator import Coordinator, CoordinatorError, LABEL_PLATFORMS, reference  # noqa: E402

POLICY_PATH = BASE.parent / "shared" / "contract" / "family-policy.json"


class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


class CodeSeq:
    def __init__(self, start=123456):
        self.value = start

    def __call__(self):
        code = f"{self.value:06d}"
        self.value += 1
        return code


class TokenSeq:
    def __init__(self):
        self.n = 0

    def __call__(self):
        self.n += 1
        return f"opaque-test-token-{self.n:04d}-abcdef"


def make_coordinator(clock=None):
    policy = reference.load_policy(POLICY_PATH)
    return Coordinator(
        policy,
        clock=clock if clock is not None else FakeClock(),
        code_factory=CodeSeq(),
        token_factory=TokenSeq(),
    )


def pair_device(coord, label="Pixel 3"):
    platform = LABEL_PLATFORMS[label]
    invite = coord.invite(label, platform)
    return coord.pair(invite["code"], platform)


class CoordinatorTests(unittest.TestCase):
    def test_initial_state_and_defensive_copy(self):
        coord = make_coordinator()
        state = coord.state()
        self.assertEqual(state["policy"], reference.load_policy(POLICY_PATH))
        self.assertIs(state["canRollback"], False)
        self.assertEqual(state["devices"], [])
        state["policy"]["services"]["facebook"] = "block"
        state["policy"]["revision"] = 99
        fresh = coord.state()
        self.assertEqual(fresh["policy"]["revision"], 1)
        self.assertEqual(fresh["policy"]["services"]["facebook"], "limit")

    def test_invite_labels_platforms_and_no_codes_in_state(self):
        coord = make_coordinator()
        for label, platform in LABEL_PLATFORMS.items():
            result = coord.invite(label, platform)
            self.assertRegex(result["code"], r"^[0-9]{6}$")
            self.assertEqual(result["expiresIn"], 300)
        for label, platform in (
            ("Pixel 3", "ios"),
            ("iPhone 16", "android"),
            ("Unknown", "android"),
            ("Pixel 6", "windows"),
            (1, "android"),
            ("Pixel 3", None),
        ):
            with self.subTest(label=label, platform=platform):
                with self.assertRaises(CoordinatorError) as ctx:
                    coord.invite(label, platform)
                self.assertEqual(ctx.exception.status, 400)
        serialized = repr(coord.state())
        self.assertNotIn("123456", serialized)

    def test_pair_one_use_platform_and_expiry(self):
        clock = FakeClock()
        coord = make_coordinator(clock)
        invite = coord.invite("Pixel 3", "android")
        code = invite["code"]
        # Wrong platform is rejected and does not consume the code.
        with self.assertRaises(CoordinatorError) as ctx:
            coord.pair(code, "ios")
        self.assertEqual(ctx.exception.status, 400)
        result = coord.pair(code, "android")
        self.assertEqual(result["label"], "Pixel 3")
        self.assertEqual(result["policy"]["revision"], 1)
        self.assertNotIn(result["token"], repr(coord.state()))
        state = coord.state()
        self.assertEqual(state["devices"], [
            {"label": "Pixel 3", "platform": "android", "lastRevision": 0, "status": "pending"}
        ])
        # Reuse rejected.
        with self.assertRaises(CoordinatorError) as ctx:
            coord.pair(code, "android")
        self.assertEqual(ctx.exception.status, 400)
        # Expiry.
        invite2 = coord.invite("Pixel 6", "android")
        clock.advance(301)
        with self.assertRaises(CoordinatorError) as ctx:
            coord.pair(invite2["code"], "android")
        self.assertEqual(ctx.exception.status, 400)
        # Bad code formats.
        for bad in ("12345", "abcdef", 123456, None, "12345a"):
            with self.assertRaises(CoordinatorError) as ctx:
                coord.pair(bad, "android")
            self.assertEqual(ctx.exception.status, 400)

    def test_active_label_unique_and_repair_after_revoke(self):
        coord = make_coordinator()
        first = pair_device(coord)
        with self.assertRaises(CoordinatorError) as ctx:
            coord.invite("Pixel 3", "android")
        self.assertEqual(ctx.exception.status, 409)
        state = coord.revoke("Pixel 3")
        self.assertEqual(state["devices"][0]["status"], "revoked")
        # Old token rejected.
        for call in (
            lambda: coord.sync(first["token"]),
            lambda: coord.ack(first["token"], 1),
            lambda: coord.unpair(first["token"]),
        ):
            with self.assertRaises(CoordinatorError) as ctx:
                call()
            self.assertEqual(ctx.exception.status, 401)
        second = pair_device(coord)
        self.assertNotEqual(first["token"], second["token"])
        state = coord.state()
        self.assertEqual(len(state["devices"]), 1)
        self.assertEqual(state["devices"][0]["lastRevision"], 0)
        self.assertEqual(state["devices"][0]["status"], "pending")
        # Revoked token remains invalid after re-pair.
        with self.assertRaises(CoordinatorError) as ctx:
            coord.sync(first["token"])
        self.assertEqual(ctx.exception.status, 401)

    def test_ack_stale_rejected_without_false_synced(self):
        coord = make_coordinator()
        paired = pair_device(coord)
        token = paired["token"]
        self.assertEqual(coord.sync(token)["policy"]["revision"], 1)
        self.assertEqual(coord.ack(token, 1), {"ok": True})
        self.assertEqual(coord.state()["devices"][0]["status"], "synced")
        self.assertEqual(coord.state()["devices"][0]["lastRevision"], 1)
        with self.assertRaises(CoordinatorError) as ctx:
            coord.ack(token, 2)
        self.assertEqual(ctx.exception.status, 409)
        self.assertEqual(coord.state()["devices"][0]["status"], "synced")
        for bad in (True, 0, -1, "1", 1.0, None):
            with self.assertRaises(CoordinatorError) as ctx:
                coord.ack(token, bad)
            self.assertEqual(ctx.exception.status, 400)

    def test_publish_validation_noop_stale_and_pending(self):
        coord = make_coordinator()
        token = pair_device(coord)["token"]
        coord.ack(token, 1)
        policy = coord.state()["policy"]
        # Invalid revision / stale expected / mismatch.
        for expected, candidate in (
            (2, dict(policy, revision=2)),
            (1, dict(policy, revision=2)),
            (1, dict(policy, revision=1)),  # no-op
            (True, dict(policy, revision=1)),
        ):
            with self.assertRaises(CoordinatorError) as ctx:
                coord.publish(expected, candidate)
            self.assertIn(ctx.exception.status, (400, 409))
        self.assertEqual(coord.state()["policy"]["revision"], 1)
        bad = dict(policy, revision=1, services=dict(policy["services"], facebook="pause"))
        with self.assertRaises(CoordinatorError) as ctx:
            coord.publish(1, bad)
        self.assertEqual(ctx.exception.status, 400)
        # Valid publish revision 2.
        desired = dict(policy, revision=1, services=dict(policy["services"], facebook="allow"))
        state = coord.publish(1, desired)
        self.assertEqual(state["policy"]["revision"], 2)
        self.assertEqual(state["policy"]["services"]["facebook"], "allow")
        self.assertIs(state["canRollback"], True)
        self.assertEqual(state["devices"][0]["status"], "pending")
        self.assertEqual(state["devices"][0]["lastRevision"], 1)
        # Device gets revision 2 on sync; ack old stale, ack current synced.
        self.assertEqual(coord.sync(token)["policy"]["revision"], 2)
        with self.assertRaises(CoordinatorError) as ctx:
            coord.ack(token, 1)
        self.assertEqual(ctx.exception.status, 409)
        self.assertEqual(coord.ack(token, 2), {"ok": True})
        self.assertEqual(coord.state()["devices"][0]["status"], "synced")

    def test_rollback_new_revision_one_undo(self):
        coord = make_coordinator()
        token = pair_device(coord)["token"]
        coord.ack(token, 1)
        policy = coord.state()["policy"]
        coord.publish(1, dict(policy, revision=1, services=dict(policy["services"], facebook="allow")))
        # Stale rollback rejected.
        with self.assertRaises(CoordinatorError) as ctx:
            coord.rollback(1)
        self.assertEqual(ctx.exception.status, 409)
        state = coord.rollback(2)
        self.assertEqual(state["policy"]["revision"], 3)
        self.assertEqual(state["policy"]["services"]["facebook"], "limit")
        self.assertIs(state["canRollback"], False)
        self.assertEqual(state["devices"][0]["status"], "pending")
        # One undo only.
        with self.assertRaises(CoordinatorError) as ctx:
            coord.rollback(3)
        self.assertEqual(ctx.exception.status, 409)
        # A new publication re-enables one rollback.
        coord.publish(3, dict(state["policy"], revision=3, services=dict(state["policy"]["services"], facebook="block")))
        state = coord.rollback(4)
        self.assertEqual(state["policy"]["revision"], 5)
        self.assertEqual(state["policy"]["services"]["facebook"], "limit")
        self.assertIs(state["canRollback"], False)

    def test_revoke_unpair_and_errors(self):
        coord = make_coordinator()
        paired = pair_device(coord)
        token = paired["token"]
        with self.assertRaises(CoordinatorError) as ctx:
            coord.revoke("Pixel 6")
        self.assertEqual(ctx.exception.status, 404)
        self.assertEqual(coord.unpair(token), {"ok": True})
        self.assertEqual(coord.state()["devices"][0]["status"], "revoked")
        with self.assertRaises(CoordinatorError) as ctx:
            coord.sync(token)
        self.assertEqual(ctx.exception.status, 401)
        # Revoke is idempotent and retains the row.
        state = coord.revoke("Pixel 3")
        self.assertEqual(len(state["devices"]), 1)
        self.assertEqual(state["devices"][0]["status"], "revoked")
        # Missing/invalid tokens.
        for token_bad in (None, "", "not-a-token", 123):
            with self.assertRaises(CoordinatorError) as ctx:
                coord.sync(token_bad)
            self.assertEqual(ctx.exception.status, 401)

    def test_rate_limit_wrong_attempts_and_recovery(self):
        clock = FakeClock()
        coord = make_coordinator(clock)
        invite = coord.invite("Pixel 3", "android")
        for _ in range(mod.MAX_WRONG_PAIR_ATTEMPTS):
            with self.assertRaises(CoordinatorError) as ctx:
                coord.pair("000000" if invite["code"] != "000000" else "000001", "android")
            self.assertEqual(ctx.exception.status, 400)
        with self.assertRaises(CoordinatorError) as ctx:
            coord.pair(invite["code"], "android")
        self.assertEqual(ctx.exception.status, 429)
        clock.advance(mod.WRONG_PAIR_WINDOW + 1)
        result = coord.pair(invite["code"], "android")
        self.assertEqual(result["label"], "Pixel 3")

    def test_platform_mapping_contract(self):
        self.assertEqual(LABEL_PLATFORMS["Pixel 3"], "android")
        self.assertEqual(LABEL_PLATFORMS["Pixel 6"], "android")
        for label in ("iPhone SE", "iPhone 16", "iPhone 17 Pro Max", "iPad Air", "iPad Pro"):
            self.assertEqual(LABEL_PLATFORMS[label], "ios")
        self.assertGreaterEqual(len(LABEL_PLATFORMS), 7)


if __name__ == "__main__":
    unittest.main()
