#!/usr/bin/env python3
"""Pure unit tests for schedule insights using synthetic states and clocks only."""
from __future__ import annotations

import copy
import unittest
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import calendar_rules
import insights


LOCAL = ZoneInfo("Asia/Ho_Chi_Minh")
UTC = timezone.utc
ALL_DAYS = [1, 2, 3, 4, 5, 6, 7]
ALL_SERVICES = ("facebook", "youtube", "instagram", "zalo", "tiktok")
ALL_KINDS = ("short", "ordinary", "chat", "call")


def base_policy(**changes):
    policy = {
        "schema": "kidfw.lab/1",
        "revision": 1,
        "startHour": 21,
        "endHour": 7,
        "downtimeEnabled": True,
        "services": {
            "facebook": "limit",
            "instagram": "allow",
            "youtube": "limit",
            "zalo": "allow",
            "tiktok": "allow",
        },
    }
    policy.update(changes)
    return policy


def make_window(
    kind="study",
    days=(1,),
    start="08:00",
    end="09:00",
    service="facebook",
    rule="block",
):
    return {
        "kind": kind,
        "days": list(days),
        "start": start,
        "end": end,
        "service": service,
        "rule": rule,
    }


def make_schedule(windows=(), holidays=()):
    return {"windows": list(windows), "holidays": list(holidays)}


def local_utc_text(year, month, day, hour, minute=0, second=0):
    value = datetime(year, month, day, hour, minute, second, tzinfo=LOCAL)
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def make_exception(
    service="facebook",
    label="Pixel 3",
    expires="2026-01-05T12:00:00.000Z",
    source="admin",
    exception_id="exc-1",
):
    return {
        "id": exception_id,
        "label": label,
        "service": service,
        "expiresAt": expires,
        "source": source,
    }


def make_state(
    policy=None,
    schedule=None,
    exceptions=None,
    now="2026-01-01T00:00:00.000Z",
    label="Pixel 3",
    status="synced",
):
    policy = base_policy() if policy is None else policy
    schedule = make_schedule() if schedule is None else schedule
    exceptions = [] if exceptions is None else exceptions
    return {
        "version": 1,
        "profiles": [
            {
                "id": "home",
                "name": "Home",
                "policy": copy.deepcopy(policy),
                "history": [],
            }
        ],
        "devices": [
            {
                "label": label,
                "platform": "android",
                "profileId": "home",
                "targetRevision": 1,
                "lastRevision": 1,
                "status": status,
                "lastSyncAt": None,
            }
        ],
        "persistent": False,
        "timezone": "Asia/Ho_Chi_Minh",
        "now": now,
        "schedules": {"home": copy.deepcopy(schedule)},
        "effective": {},
        "exceptions": copy.deepcopy(exceptions),
        "requests": [],
        "audit": [],
    }


class SimulateBaseTests(unittest.TestCase):
    def test_module_surface_and_reference(self):
        self.assertEqual(insights.TIMEZONE, "Asia/Ho_Chi_Minh")
        self.assertIs(insights.reference, insights.reference)
        self.assertTrue(callable(insights.reference.evaluate))

    def test_base_rule_outcomes_and_shape(self):
        state = make_state()
        result = insights.simulate(
            state, "Pixel 3", "2026-01-05", "10:00", "facebook", "short", True
        )
        self.assertEqual(
            set(result.keys()),
            {
                "outcome",
                "rule",
                "source",
                "windowIndex",
                "explanation",
                "profileId",
                "timezone",
            },
        )
        self.assertEqual(result["outcome"], "limited")
        self.assertEqual(result["rule"], "limit")
        self.assertEqual(result["source"], "base")
        self.assertIsNone(result["windowIndex"])
        self.assertEqual(result["profileId"], "home")
        self.assertEqual(result["timezone"], "Asia/Ho_Chi_Minh")
        self.assertIsInstance(result["explanation"], str)
        self.assertIn("base", result["explanation"].lower())

        ordinary = insights.simulate(
            state, "Pixel 3", "2026-01-05", "10:00", "facebook", "ordinary", True
        )
        self.assertEqual(ordinary["outcome"], "allowed")
        self.assertEqual(ordinary["rule"], "limit")
        unavailable = insights.simulate(
            state, "Pixel 3", "2026-01-05", "10:00", "facebook", "short", False
        )
        self.assertEqual(unavailable["outcome"], "unavailable")

    def test_downtime_boundaries_and_base_rule(self):
        state = make_state()
        paused = insights.simulate(
            state, "Pixel 3", "2026-01-05", "22:00", "facebook", "ordinary", False
        )
        self.assertEqual(paused["outcome"], "paused")
        self.assertEqual(paused["source"], "downtime")
        self.assertIsNone(paused["windowIndex"])
        self.assertEqual(paused["rule"], "limit")
        self.assertIn("downtime", paused["explanation"].lower())

        early = insights.simulate(
            state, "Pixel 3", "2026-01-06", "06:59", "facebook", "short", True
        )
        self.assertEqual(early["outcome"], "paused")
        self.assertEqual(early["source"], "downtime")
        at_end = insights.simulate(
            state, "Pixel 3", "2026-01-06", "07:00", "facebook", "short", True
        )
        self.assertNotEqual(at_end["outcome"], "paused")
        self.assertEqual(at_end["source"], "base")
        at_start = insights.simulate(
            state, "Pixel 3", "2026-01-05", "21:00", "youtube", "ordinary", False
        )
        self.assertEqual(at_start["outcome"], "paused")
        before_start = insights.simulate(
            state, "Pixel 3", "2026-01-05", "20:59", "youtube", "ordinary", False
        )
        self.assertNotEqual(before_start["outcome"], "paused")

        disabled_state = make_state(policy=base_policy(downtimeEnabled=False))
        no_pause = insights.simulate(
            disabled_state, "Pixel 3", "2026-01-05", "22:00", "facebook", "short", True
        )
        self.assertEqual(no_pause["outcome"], "limited")
        self.assertEqual(no_pause["source"], "base")

    def test_matches_calendar_rules_and_reference_at_boundaries(self):
        policy = base_policy()
        schedule = make_schedule(
            [
                make_window("study", [1], "08:00", "09:00", "all", "block"),
                make_window("bedtime", ALL_DAYS, "21:00", "07:00", "facebook", "limit"),
                make_window("holiday", ALL_DAYS, "10:00", "11:00", "youtube", "allow"),
                make_window("weekend", [6, 7], "12:00", "13:00", "tiktok", "block"),
            ],
            holidays=["2026-01-05"],
        )
        state = make_state(policy=policy, schedule=schedule)
        samples = []
        for date_text, time_text in [
            ("2026-01-05", "07:59"),
            ("2026-01-05", "08:00"),
            ("2026-01-05", "08:59"),
            ("2026-01-05", "09:00"),
            ("2026-01-05", "10:00"),
            ("2026-01-05", "21:00"),
            ("2026-01-06", "06:59"),
            ("2026-01-06", "07:00"),
            ("2026-01-10", "12:00"),
            ("2026-01-10", "13:00"),
        ]:
            samples.append((date_text, time_text))
        for date_text in [
            "2026-01-05",
            "2026-01-06",
            "2026-01-10",
            "2026-01-11",
        ]:
            for time_text in ["00:00", "06:59", "07:00", "08:00", "12:30", "22:00"]:
                samples.append((date_text, time_text))
        for date_text, time_text in samples:
            local_dt = datetime(
                int(date_text[0:4]),
                int(date_text[5:7]),
                int(date_text[8:10]),
                int(time_text[0:2]),
                int(time_text[3:5]),
                tzinfo=LOCAL,
            )
            expected_policy = calendar_rules.effective_policy(
                policy, schedule, [], local_dt
            )
            for service in ALL_SERVICES:
                for kind in ALL_KINDS:
                    for signal in (False, True):
                        expected_outcome = insights.reference.evaluate(
                            expected_policy,
                            service,
                            kind,
                            signal,
                            local_dt.hour,
                        )
                        result = insights.simulate(
                            state,
                            "Pixel 3",
                            date_text,
                            time_text,
                            service,
                            kind,
                            signal,
                        )
                        self.assertEqual(result["outcome"], expected_outcome)
                        self.assertEqual(
                            result["rule"], expected_policy["services"][service]
                        )


class SimulateScheduleTests(unittest.TestCase):
    def test_window_boundaries_start_inclusive_end_exclusive(self):
        schedule = make_schedule(
            [make_window("study", [1], "08:00", "09:00", "all", "block")]
        )
        state = make_state(schedule=schedule)
        self.assertEqual(
            insights.simulate(
                state, "Pixel 3", "2026-01-05", "07:59", "facebook", "ordinary", False
            )["source"],
            "base",
        )
        at_start = insights.simulate(
            state, "Pixel 3", "2026-01-05", "08:00", "facebook", "ordinary", False
        )
        self.assertEqual(at_start["source"], "study")
        self.assertEqual(at_start["windowIndex"], 0)
        self.assertEqual(at_start["outcome"], "blocked")
        self.assertEqual(at_start["rule"], "block")
        self.assertIn("window 0", at_start["explanation"])
        at_end = insights.simulate(
            state, "Pixel 3", "2026-01-05", "09:00", "facebook", "ordinary", False
        )
        self.assertEqual(at_end["source"], "base")
        self.assertIsNone(at_end["windowIndex"])

    def test_precedence_holiday_bedtime_study_weekend_and_base(self):
        schedule = make_schedule(
            [
                make_window("weekend", [6, 7], "09:00", "12:00", "all", "limit"),
                make_window("study", [1, 2, 3, 4, 5, 6, 7], "09:00", "12:00", "facebook", "block"),
                make_window("bedtime", ALL_DAYS, "09:00", "12:00", "facebook", "allow"),
                make_window("holiday", ALL_DAYS, "09:00", "12:00", "facebook", "limit"),
                make_window("study", [1, 2, 3, 4, 5, 6, 7], "09:00", "12:00", "youtube", "block"),
                make_window("weekend", [6, 7], "09:00", "12:00", "youtube", "allow"),
            ],
            holidays=["2026-01-05"],
        )
        state = make_state(schedule=schedule)
        holiday = insights.simulate(
            state, "Pixel 3", "2026-01-05", "10:00", "facebook", "ordinary", False
        )
        self.assertEqual(holiday["source"], "holiday")
        self.assertEqual(holiday["windowIndex"], 3)
        self.assertEqual(holiday["rule"], "limit")

        non_holiday = insights.simulate(
            state, "Pixel 3", "2026-01-06", "10:00", "facebook", "ordinary", False
        )
        self.assertEqual(non_holiday["source"], "bedtime")
        self.assertEqual(non_holiday["windowIndex"], 2)
        self.assertEqual(non_holiday["rule"], "allow")
        self.assertEqual(non_holiday["outcome"], "allowed")

        study_vs_weekend = insights.simulate(
            state, "Pixel 3", "2026-01-10", "10:00", "youtube", "ordinary", False
        )
        self.assertEqual(study_vs_weekend["source"], "study")
        self.assertEqual(study_vs_weekend["windowIndex"], 4)
        self.assertEqual(study_vs_weekend["rule"], "block")

        weekend_only = insights.simulate(
            state, "Pixel 3", "2026-01-10", "10:00", "tiktok", "ordinary", False
        )
        self.assertEqual(weekend_only["source"], "weekend")
        self.assertEqual(weekend_only["windowIndex"], 0)
        self.assertEqual(weekend_only["rule"], "limit")

        unmatched = insights.simulate(
            state, "Pixel 3", "2026-01-10", "14:00", "instagram", "ordinary", False
        )
        self.assertEqual(unmatched["source"], "base")
        self.assertIsNone(unmatched["windowIndex"])

    def test_same_priority_later_window_wins_per_service(self):
        schedule = make_schedule(
            [
                make_window("study", [1], "08:00", "10:00", "facebook", "block"),
                make_window("study", [1], "09:00", "11:00", "facebook", "allow"),
                make_window("study", [1], "09:00", "11:00", "all", "limit"),
                make_window("study", [1], "09:30", "10:00", "all", "block"),
            ]
        )
        state = make_state(schedule=schedule)
        # all block at index 3 wins over earlier limit/allow for both services
        blocked = insights.simulate(
            state, "Pixel 3", "2026-01-05", "09:45", "facebook", "ordinary", False
        )
        self.assertEqual(blocked["source"], "study")
        self.assertEqual(blocked["windowIndex"], 3)
        self.assertEqual(blocked["rule"], "block")
        # before last window, index 2 all limit overrides earlier facebook windows
        limited = insights.simulate(
            state, "Pixel 3", "2026-01-05", "09:15", "facebook", "ordinary", False
        )
        self.assertEqual(limited["windowIndex"], 2)
        self.assertEqual(limited["rule"], "limit")
        # after index 2 ends at 11:00, index 1 allow ends at 11 too; 10:30 still index2
        # at 11:00 all later study windows ended, index0 ended at 10:00 -> base
        ended = insights.simulate(
            state, "Pixel 3", "2026-01-05", "11:00", "facebook", "ordinary", False
        )
        self.assertEqual(ended["source"], "base")

    def test_overnight_weekday_belongs_to_previous_start_day(self):
        schedule = make_schedule(
            [make_window("bedtime", [1], "22:00", "07:00", "all", "block")]
        )
        state = make_state(
            policy=base_policy(downtimeEnabled=False), schedule=schedule
        )
        before = insights.simulate(
            state, "Pixel 3", "2026-01-05", "21:59", "facebook", "ordinary", False
        )
        self.assertEqual(before["source"], "base")
        evening = insights.simulate(
            state, "Pixel 3", "2026-01-05", "22:00", "facebook", "ordinary", False
        )
        self.assertEqual(evening["source"], "bedtime")
        self.assertEqual(evening["windowIndex"], 0)
        after_midnight = insights.simulate(
            state, "Pixel 3", "2026-01-06", "06:59", "youtube", "ordinary", False
        )
        self.assertEqual(after_midnight["source"], "bedtime")
        after_end = insights.simulate(
            state, "Pixel 3", "2026-01-06", "07:00", "youtube", "ordinary", False
        )
        self.assertEqual(after_end["source"], "base")
        wrong_day = insights.simulate(
            state, "Pixel 3", "2026-01-05", "01:00", "facebook", "ordinary", False
        )
        self.assertEqual(wrong_day["source"], "base")
        tuesday_night = insights.simulate(
            state, "Pixel 3", "2026-01-06", "22:00", "facebook", "ordinary", False
        )
        self.assertEqual(tuesday_night["source"], "base")

    def test_overnight_holiday_and_weekend_start_day_eligibility(self):
        schedule = make_schedule(
            [
                make_window("holiday", [1], "22:00", "06:00", "all", "block"),
                make_window("weekend", [7], "22:00", "06:00", "zalo", "limit"),
            ],
            holidays=["2026-01-05"],
        )
        state = make_state(
            policy=base_policy(downtimeEnabled=False), schedule=schedule
        )
        holiday_evening = insights.simulate(
            state, "Pixel 3", "2026-01-05", "23:00", "facebook", "ordinary", False
        )
        self.assertEqual(holiday_evening["source"], "holiday")
        holiday_after_midnight = insights.simulate(
            state, "Pixel 3", "2026-01-06", "05:00", "facebook", "ordinary", False
        )
        self.assertEqual(holiday_after_midnight["source"], "holiday")
        self.assertEqual(holiday_after_midnight["windowIndex"], 0)
        next_day_after = insights.simulate(
            state, "Pixel 3", "2026-01-07", "05:00", "facebook", "ordinary", False
        )
        self.assertEqual(next_day_after["source"], "base")

        sunday_to_monday = insights.simulate(
            state, "Pixel 3", "2026-01-05", "05:00", "zalo", "ordinary", False
        )
        # Monday Jan 5 early comes from Sunday Jan 4, still weekend start.
        self.assertEqual(sunday_to_monday["source"], "weekend")
        monday_to_tuesday = insights.simulate(
            state, "Pixel 3", "2026-01-13", "05:00", "zalo", "ordinary", False
        )
        self.assertEqual(monday_to_tuesday["source"], "base")

    def test_active_window_disables_downtime_globally(self):
        schedule = make_schedule(
            [
                make_window(
                    "bedtime", ALL_DAYS, "22:00", "23:00", "facebook", "block"
                )
            ]
        )
        state = make_state(schedule=schedule)
        facebook = insights.simulate(
            state, "Pixel 3", "2026-01-05", "22:30", "facebook", "ordinary", False
        )
        self.assertEqual(facebook["source"], "bedtime")
        self.assertEqual(facebook["outcome"], "blocked")
        youtube = insights.simulate(
            state, "Pixel 3", "2026-01-05", "22:30", "youtube", "ordinary", False
        )
        self.assertEqual(youtube["source"], "base")
        self.assertNotEqual(youtube["outcome"], "paused")
        # Outside the active window, generic downtime still pauses.
        outside = insights.simulate(
            state, "Pixel 3", "2026-01-05", "23:30", "facebook", "ordinary", False
        )
        self.assertEqual(outside["source"], "downtime")
        self.assertEqual(outside["outcome"], "paused")


class SimulateExceptionTests(unittest.TestCase):
    def test_exception_precedence_and_expiry_at_selected_future_instant(self):
        schedule = make_schedule(
            [make_window("study", [1], "08:00", "12:00", "all", "block")]
        )
        expires = local_utc_text(2026, 1, 5, 10, 30)
        state = make_state(
            schedule=schedule,
            exceptions=[make_exception(service="facebook", expires=expires)],
            now=local_utc_text(2026, 1, 5, 8, 0),
        )
        active = insights.simulate(
            state, "Pixel 3", "2026-01-05", "10:00", "facebook", "ordinary", False
        )
        self.assertEqual(active["source"], "exception")
        self.assertEqual(active["rule"], "allow")
        self.assertEqual(active["outcome"], "allowed")
        self.assertIsNone(active["windowIndex"])
        self.assertIn("exception", active["explanation"].lower())
        self.assertEqual(
            insights.simulate(
                state, "Pixel 3", "2026-01-05", "10:00", "youtube", "ordinary", False
            )["source"],
            "study",
        )
        at_expiry = insights.simulate(
            state, "Pixel 3", "2026-01-05", "10:30", "facebook", "ordinary", False
        )
        self.assertEqual(at_expiry["source"], "study")
        self.assertEqual(at_expiry["outcome"], "blocked")
        after_expiry = insights.simulate(
            state, "Pixel 3", "2026-01-05", "10:31", "facebook", "ordinary", False
        )
        self.assertEqual(after_expiry["source"], "study")

    def test_no_time_travel_for_past_minutes(self):
        schedule = make_schedule(
            [make_window("study", [1], "08:00", "12:00", "all", "block")]
        )
        expires = local_utc_text(2026, 1, 5, 18, 0)
        state = make_state(
            schedule=schedule,
            exceptions=[make_exception(service="facebook", expires=expires)],
            now=local_utc_text(2026, 1, 5, 11, 0),
        )
        past = insights.simulate(
            state, "Pixel 3", "2026-01-05", "10:30", "facebook", "ordinary", False
        )
        self.assertEqual(past["source"], "study")
        self.assertEqual(past["outcome"], "blocked")
        current_future = insights.simulate(
            state, "Pixel 3", "2026-01-05", "11:00", "facebook", "ordinary", False
        )
        self.assertEqual(current_future["source"], "exception")
        future = insights.simulate(
            state, "Pixel 3", "2026-01-05", "11:01", "facebook", "ordinary", False
        )
        self.assertEqual(future["source"], "exception")

    def test_current_minute_with_seconds_still_applies_grant(self):
        schedule = make_schedule(
            [make_window("study", [1], "08:00", "12:00", "all", "block")]
        )
        expires = local_utc_text(2026, 1, 5, 12, 0)
        state = make_state(
            schedule=schedule,
            exceptions=[make_exception(service="facebook", expires=expires)],
            now=local_utc_text(2026, 1, 5, 10, 0, 45),
        )
        result = insights.simulate(
            state, "Pixel 3", "2026-01-05", "10:00", "facebook", "ordinary", False
        )
        self.assertEqual(result["source"], "exception")

    def test_expired_grant_ignored_at_future_selected_instant(self):
        schedule = make_schedule(
            [make_window("study", [1], "08:00", "12:00", "all", "block")]
        )
        expires = local_utc_text(2026, 1, 5, 9, 0)
        state = make_state(
            schedule=schedule,
            exceptions=[make_exception(service="facebook", expires=expires)],
            now=local_utc_text(2026, 1, 5, 8, 0),
        )
        result = insights.simulate(
            state, "Pixel 3", "2026-01-05", "09:01", "facebook", "ordinary", False
        )
        self.assertEqual(result["source"], "study")

    def test_exception_label_isolation_and_downtime_disable(self):
        state = make_state(
            exceptions=[
                make_exception(
                    service="facebook",
                    label="iPhone SE",
                    expires=local_utc_text(2026, 1, 6, 0, 0),
                )
            ],
            now=local_utc_text(2026, 1, 5, 20, 0),
        )
        isolated = insights.simulate(
            state, "Pixel 3", "2026-01-05", "22:00", "facebook", "ordinary", False
        )
        self.assertEqual(isolated["source"], "downtime")
        self.assertEqual(isolated["outcome"], "paused")

        active_state = make_state(
            exceptions=[
                make_exception(
                    service="facebook",
                    expires=local_utc_text(2026, 1, 6, 0, 0),
                )
            ],
            now=local_utc_text(2026, 1, 5, 20, 0),
        )
        facebook = insights.simulate(
            active_state, "Pixel 3", "2026-01-05", "22:00", "facebook", "ordinary", False
        )
        self.assertEqual(facebook["source"], "exception")
        self.assertEqual(facebook["outcome"], "allowed")
        youtube = insights.simulate(
            active_state, "Pixel 3", "2026-01-05", "22:00", "youtube", "ordinary", False
        )
        self.assertNotEqual(youtube["source"], "downtime")
        self.assertNotEqual(youtube["outcome"], "paused")
        self.assertEqual(youtube["source"], "base")

    def test_simulate_never_mutates_state(self):
        state = make_state(
            schedule=make_schedule(
                [make_window("study", [1], "08:00", "12:00", "all", "block")]
            ),
            exceptions=[
                make_exception(expires=local_utc_text(2026, 1, 5, 18, 0))
            ],
            now=local_utc_text(2026, 1, 5, 8, 0),
        )
        snapshot = copy.deepcopy(state)
        insights.simulate(
            state, "Pixel 3", "2026-01-05", "10:00", "facebook", "ordinary", False
        )
        self.assertEqual(state, snapshot)


class SimulateValidationTests(unittest.TestCase):
    def test_invalid_simulate_arguments(self):
        state = make_state()
        bad_calls = [
            ("2026-1-5", "10:00", "facebook", "ordinary", False),
            ("2026-02-30", "10:00", "facebook", "ordinary", False),
            (20260105, "10:00", "facebook", "ordinary", False),
            ("2026-01-05", "8:00", "facebook", "ordinary", False),
            ("2026-01-05", "24:00", "facebook", "ordinary", False),
            ("2026-01-05", "10:60", "facebook", "ordinary", False),
            ("2026-01-05", "10:00", "all", "ordinary", False),
            ("2026-01-05", "10:00", "facebook", "bogus", False),
            ("2026-01-05", "10:00", "facebook", "ordinary", 1),
            ("2026-01-05", "10:00", "facebook", "ordinary", "true"),
        ]
        for date_text, time_text, service, kind, signal in bad_calls:
            with self.subTest(date=date_text, time=time_text, service=service):
                with self.assertRaises(ValueError):
                    insights.simulate(
                        state,
                        "Pixel 3",
                        date_text,
                        time_text,
                        service,
                        kind,
                        signal,
                    )

    def test_invalid_state_fields(self):
        base = make_state()
        bad_states = [None, [], {}, "state"]
        for bad in bad_states:
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    insights.simulate(
                        bad, "Pixel 3", "2026-01-05", "10:00", "facebook", "ordinary", False
                    )
        for key in ("profiles", "devices", "schedules", "exceptions", "now", "timezone"):
            bad = copy.deepcopy(base)
            del bad[key]
            with self.subTest(missing=key):
                with self.assertRaises(ValueError):
                    insights.simulate(
                        bad, "Pixel 3", "2026-01-05", "10:00", "facebook", "ordinary", False
                    )
        bad = copy.deepcopy(base)
        bad["timezone"] = "UTC"
        with self.assertRaises(ValueError):
            insights.simulate(
                bad, "Pixel 3", "2026-01-05", "10:00", "facebook", "ordinary", False
            )
        bad = copy.deepcopy(base)
        bad["now"] = "2026-01-01 00:00:00"
        with self.assertRaises(ValueError):
            insights.simulate(
                bad, "Pixel 3", "2026-01-05", "10:00", "facebook", "ordinary", False
            )
        bad = copy.deepcopy(base)
        bad["profiles"][0]["policy"]["services"]["facebook"] = "pause"
        with self.assertRaises(ValueError):
            insights.simulate(
                bad, "Pixel 3", "2026-01-05", "10:00", "facebook", "ordinary", False
            )
        bad = copy.deepcopy(base)
        bad["schedules"]["home"]["windows"] = [
            make_window("study", [1], "10:00", "10:00")
        ]
        with self.assertRaises(ValueError):
            insights.simulate(
                bad, "Pixel 3", "2026-01-05", "10:00", "facebook", "ordinary", False
            )
        bad = copy.deepcopy(base)
        bad["exceptions"] = [make_exception(service="all")]
        with self.assertRaises(ValueError):
            insights.simulate(
                bad, "Pixel 3", "2026-01-05", "10:00", "facebook", "ordinary", False
            )
        bad = copy.deepcopy(base)
        bad["exceptions"] = [make_exception(expires="not-a-time")]
        with self.assertRaises(ValueError):
            insights.simulate(
                bad, "Pixel 3", "2026-01-05", "10:00", "facebook", "ordinary", False
            )
        bad = copy.deepcopy(base)
        bad["exceptions"] = [make_exception(source="other")]
        with self.assertRaises(ValueError):
            insights.simulate(
                bad, "Pixel 3", "2026-01-05", "10:00", "facebook", "ordinary", False
            )

    def test_label_validation(self):
        state = make_state()
        for label in ("Unknown", "", None, 7):
            with self.subTest(label=label):
                with self.assertRaises(ValueError):
                    insights.simulate(
                        state, label, "2026-01-05", "10:00", "facebook", "ordinary", False
                    )
        revoked_state = make_state(status="revoked")
        with self.assertRaises(ValueError):
            insights.simulate(
                revoked_state,
                "Pixel 3",
                "2026-01-05",
                "10:00",
                "facebook",
                "ordinary",
                False,
            )


class ConflictsTests(unittest.TestCase):
    def test_empty_and_no_conflict_cases(self):
        self.assertEqual(insights.conflicts([], []), {"conflicts": []})
        # Same rule is not a conflict.
        windows = [
            make_window("study", [1], "08:00", "10:00", "all", "block"),
            make_window("study", [1], "09:00", "11:00", "all", "block"),
        ]
        self.assertEqual(insights.conflicts(windows, [])["conflicts"], [])
        # Different specific services do not overlap.
        windows = [
            make_window("study", [1], "08:00", "10:00", "facebook", "block"),
            make_window("study", [1], "08:00", "10:00", "youtube", "allow"),
        ]
        self.assertEqual(insights.conflicts(windows, [])["conflicts"], [])
        # Touching endpoints are not an overlap.
        windows = [
            make_window("study", [1], "08:00", "09:00", "all", "block"),
            make_window("study", [1], "09:00", "10:00", "all", "allow"),
        ]
        self.assertEqual(insights.conflicts(windows, [])["conflicts"], [])
        # Different rules on all/specific overlap.
        windows = [
            make_window("study", [1], "08:00", "10:00", "all", "block"),
            make_window("study", [1], "09:00", "10:00", "facebook", "allow"),
        ]
        result = insights.conflicts(windows, [])
        self.assertEqual(len(result["conflicts"]), 1)
        item = result["conflicts"][0]
        self.assertEqual(item["first"], 0)
        self.assertEqual(item["second"], 1)
        self.assertEqual(item["winner"], 1)
        self.assertEqual(item["days"], [1])
        self.assertIn("later array item", item["reason"])
        self.assertIn("facebook only", item["reason"])

    def test_precedence_winner_can_be_first_or_second(self):
        windows = [
            make_window("bedtime", [1], "09:00", "10:00", "all", "allow"),
            make_window("study", [1], "09:00", "10:00", "all", "block"),
        ]
        item = insights.conflicts(windows, [])["conflicts"][0]
        self.assertEqual(item["winner"], 0)
        self.assertIn("higher priority", item["reason"])
        windows = [
            make_window("study", [1], "09:00", "10:00", "all", "block"),
            make_window("bedtime", [1], "09:00", "10:00", "all", "allow"),
        ]
        item = insights.conflicts(windows, [])["conflicts"][0]
        self.assertEqual(item["winner"], 1)
        self.assertIn("higher priority", item["reason"])

    def test_same_kind_later_index_wins_even_when_same_window_count(self):
        windows = [
            make_window("study", [1], "09:00", "10:00", "facebook", "block"),
            make_window("study", [1], "09:00", "10:00", "facebook", "limit"),
            make_window("study", [1], "09:00", "10:00", "facebook", "allow"),
        ]
        result = insights.conflicts(windows, [])
        self.assertEqual(len(result["conflicts"]), 3)
        by_pair = {(c["first"], c["second"]): c for c in result["conflicts"]}
        self.assertEqual(by_pair[(0, 1)]["winner"], 1)
        self.assertEqual(by_pair[(0, 2)]["winner"], 2)
        self.assertEqual(by_pair[(1, 2)]["winner"], 2)

    def test_weekday_and_weekend_eligibility(self):
        windows = [
            make_window("weekend", [6], "10:00", "12:00", "all", "block"),
            make_window("study", [6, 7], "11:00", "13:00", "all", "allow"),
        ]
        item = insights.conflicts(windows, [])["conflicts"][0]
        self.assertEqual(item["days"], [6])
        windows = [
            make_window("weekend", [6], "10:00", "12:00", "all", "block"),
            make_window("study", [1], "11:00", "13:00", "all", "allow"),
        ]
        self.assertEqual(insights.conflicts(windows, [])["conflicts"], [])

    def test_overnight_conflict_days_shift_to_local_manifestation_days(self):
        windows = [
            make_window("study", [2], "06:00", "08:00", "all", "allow"),
            make_window("bedtime", [1], "22:00", "07:00", "all", "block"),
        ]
        item = insights.conflicts(windows, [])["conflicts"][0]
        self.assertEqual(item["days"], [2])
        self.assertEqual(item["winner"], 1)

        windows = [
            make_window("bedtime", [1, 2, 3, 4, 5], "22:00", "07:00", "all", "block"),
            make_window("study", [1, 2, 3, 4, 5], "06:00", "08:00", "all", "allow"),
        ]
        item = insights.conflicts(windows, [])["conflicts"][0]
        self.assertEqual(item["days"], [2, 3, 4, 5])

        # Saturday-night weekend window does not overlap Saturday early study.
        windows = [
            make_window("weekend", [6], "22:00", "06:00", "all", "block"),
            make_window("study", [6], "05:00", "07:00", "all", "allow"),
        ]
        self.assertEqual(insights.conflicts(windows, [])["conflicts"], [])
        windows = [
            make_window("weekend", [7], "22:00", "06:00", "all", "block"),
            make_window("study", [1], "05:00", "07:00", "all", "allow"),
        ]
        item = insights.conflicts(windows, [])["conflicts"][0]
        self.assertEqual(item["days"], [1])

    def test_overnight_boundary_and_zero_end(self):
        windows = [
            make_window("study", [1], "22:00", "00:00", "all", "block"),
            make_window("study", [2], "00:00", "01:00", "all", "allow"),
        ]
        self.assertEqual(insights.conflicts(windows, [])["conflicts"], [])
        windows = [
            make_window("study", [1], "22:00", "01:00", "all", "block"),
            make_window("study", [2], "01:00", "02:00", "all", "allow"),
        ]
        self.assertEqual(insights.conflicts(windows, [])["conflicts"], [])
        windows = [
            make_window("study", [1], "22:00", "02:00", "all", "block"),
            make_window("study", [2], "01:00", "03:00", "all", "allow"),
        ]
        item = insights.conflicts(windows, [])["conflicts"][0]
        self.assertEqual(item["days"], [2])

    def test_holiday_dates_only_and_overnight_holiday(self):
        # Holiday window active Monday only; no conflict with Tuesday study.
        windows = [
            make_window("study", [2], "09:00", "10:00", "all", "block"),
            make_window("holiday", ALL_DAYS, "09:00", "10:00", "all", "allow"),
        ]
        self.assertEqual(insights.conflicts(windows, [])["conflicts"], [])
        self.assertEqual(
            insights.conflicts(windows, ["2026-01-07"])["conflicts"], []
        )
        # Monday holiday overlaps Monday study.
        windows = [
            make_window("study", [1], "09:00", "10:00", "all", "block"),
            make_window("holiday", ALL_DAYS, "09:00", "10:00", "all", "allow"),
        ]
        item = insights.conflicts(windows, ["2026-01-05"])["conflicts"][0]
        self.assertEqual(item["days"], [1])
        self.assertEqual(item["winner"], 1)
        self.assertIn("2026-01-05", item["reason"])

        # Holiday overnight start Monday overlaps Tuesday early study.
        windows = [
            make_window("holiday", ALL_DAYS, "22:00", "06:00", "all", "block"),
            make_window("study", [2], "05:00", "07:00", "all", "allow"),
        ]
        item = insights.conflicts(windows, ["2026-01-05"])["conflicts"][0]
        self.assertEqual(item["days"], [2])
        self.assertIn("2026-01-05", item["reason"])
        self.assertIn("2026-01-05", item["reason"])
        # Same holiday window on a holiday not matching its days is inactive.
        windows = [
            make_window("holiday", [1], "09:00", "10:00", "all", "block"),
            make_window("study", ALL_DAYS, "09:00", "10:00", "all", "allow"),
        ]
        self.assertEqual(
            insights.conflicts(windows, ["2026-01-06"])["conflicts"], []
        )

    def test_conflicts_nonmutation_and_validation(self):
        windows = [
            make_window("study", [1], "08:00", "10:00", "facebook", "block"),
            make_window("study", [1], "09:00", "11:00", "facebook", "allow"),
        ]
        holidays = ["2026-01-05"]
        windows_copy = copy.deepcopy(windows)
        holidays_copy = copy.deepcopy(holidays)
        insights.conflicts(windows, holidays)
        self.assertEqual(windows, windows_copy)
        self.assertEqual(holidays, holidays_copy)

        bad_cases = [
            (None, []),
            ([], None),
            ([make_window(start="8:00")], []),
            ([make_window(start="09:00", end="09:00")], []),
            ([make_window(days=[0])], []),
            ([make_window(days=[1, 1])], []),
            ([make_window(kind="weekend", days=[5], start="10:00", end="11:00")], []),
            ([make_window(kind="holiday", days=[])], []),
            ([{"kind": "study"}], []),
            ([make_window()], ["2026-02-30"]),
            ([make_window()], ["2026-01-05", "2026-01-05"]),
            ([make_window()] * 33, []),
        ]
        for windows_bad, holidays_bad in bad_cases:
            with self.subTest(windows=windows_bad, holidays=holidays_bad):
                with self.assertRaises(ValueError):
                    insights.conflicts(windows_bad, holidays_bad)

    def test_maximum_32_windows_is_analytic_and_bounded(self):
        windows = [
            make_window(
                "study",
                [1, 2, 3, 4, 5],
                "08:00",
                "09:00",
                "all",
                "block" if index % 2 == 0 else "allow",
            )
            for index in range(32)
        ]
        result = insights.conflicts(windows, [])
        self.assertEqual(len(result["conflicts"]), 16 * 16)
        self.assertTrue(all(item["days"] == [1, 2, 3, 4, 5] for item in result["conflicts"]))
        self.assertTrue(all(isinstance(item["reason"], str) for item in result["conflicts"]))

    def test_strict_date_min_max_and_invalid_bounds(self):
        min_state = make_state(
            policy=base_policy(downtimeEnabled=False),
            now="0001-01-01T00:00:00.000Z",
        )
        min_result = insights.simulate(
            min_state, "Pixel 3", "0001-01-01", "00:00", "facebook", "ordinary", False
        )
        self.assertEqual(min_result["outcome"], "allowed")
        self.assertEqual(min_result["source"], "base")

        min_overnight_state = make_state(
            policy=base_policy(downtimeEnabled=False),
            schedule=make_schedule(
                [make_window("bedtime", ALL_DAYS, "22:00", "06:00", "all", "block")]
            ),
            now="0001-01-01T00:00:00.000Z",
        )
        min_early = insights.simulate(
            min_overnight_state,
            "Pixel 3",
            "0001-01-01",
            "00:30",
            "facebook",
            "ordinary",
            False,
        )
        self.assertEqual(min_early["source"], "base")

        max_state = make_state(
            policy=base_policy(downtimeEnabled=False),
            now="9999-12-31T16:00:00.000Z",
        )
        max_result = insights.simulate(
            max_state, "Pixel 3", "9999-12-31", "23:59", "facebook", "ordinary", False
        )
        self.assertEqual(max_result["source"], "base")

        for bad_date in (
            "0000-01-01",
            "10000-01-01",
            "9999-12-32",
            "2026-02-29",
            "2026-00-10",
        ):
            with self.subTest(bad_date=bad_date):
                with self.assertRaises(ValueError):
                    insights.simulate(
                        max_state,
                        "Pixel 3",
                        bad_date,
                        "10:00",
                        "facebook",
                        "ordinary",
                        False,
                    )


class ConflictsDateExtremeTests(unittest.TestCase):
    def test_conflicts_min_and_max_holiday_dates_do_not_overflow(self):
        windows = [
            make_window("holiday", ALL_DAYS, "22:00", "06:00", "all", "block"),
            make_window("study", ALL_DAYS, "05:00", "07:00", "all", "allow"),
        ]
        min_item = insights.conflicts(windows, ["0001-01-01"])["conflicts"][0]
        self.assertEqual(min_item["days"], [2])
        self.assertIn("0001-01-01", min_item["reason"])

        windows = [
            make_window("holiday", ALL_DAYS, "22:00", "23:59", "all", "block"),
            make_window("study", ALL_DAYS, "23:00", "23:59", "all", "allow"),
        ]
        max_item = insights.conflicts(windows, ["9999-12-31"])["conflicts"][0]
        self.assertEqual(max_item["days"], [5])
        self.assertIn("9999-12-31", max_item["reason"])


if __name__ == "__main__":
    unittest.main()
