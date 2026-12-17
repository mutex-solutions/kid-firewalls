#!/usr/bin/env python3
"""Pure unit tests for calendar_rules using synthetic clocks only."""
from __future__ import annotations

import copy
import unittest
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import calendar_rules
from calendar_rules import TIMEZONE, effective_policy, validate_schedule


LOCAL_TZ = ZoneInfo("Asia/Ho_Chi_Minh")
UTC = timezone.utc
ALL_DAYS = [1, 2, 3, 4, 5, 6, 7]


def base_policy():
    return {
        "schema": "kidfw.lab/1",
        "revision": 3,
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


def local_dt(year, month, day, hour, minute=0, second=0, microsecond=0):
    return datetime(
        year, month, day, hour, minute, second, microsecond, tzinfo=LOCAL_TZ
    )


def month_day_local(month, day, hour, minute=0):
    # 2026-01-05 is a Monday; 2026-01-03/04 are Saturday/Sunday.
    return local_dt(2026, month, day, hour, minute)


class ValidateScheduleTests(unittest.TestCase):
    def test_timezone_string(self):
        self.assertEqual(TIMEZONE, "Asia/Ho_Chi_Minh")
        self.assertEqual(calendar_rules.TIMEZONE, "Asia/Ho_Chi_Minh")

    def test_empty_schedule_is_valid_and_independent(self):
        schedule = {"windows": [], "holidays": []}
        clean = validate_schedule(schedule)
        self.assertEqual(clean, {"windows": [], "holidays": []})
        self.assertIsNot(clean, schedule)
        clean["windows"].append(make_window())
        clean["holidays"].append("2026-01-01")
        self.assertEqual(schedule, {"windows": [], "holidays": []})

    def test_valid_complex_schedule_is_deep_copied_and_order_preserved(self):
        schedule = {
            "windows": [
                make_window("study", [5, 1], "08:00", "17:00", "all", "limit"),
                make_window("bedtime", [1, 2, 3, 4, 5], "21:00", "07:00", "all", "block"),
                make_window("weekend", [6, 7], "23:00", "02:00", "youtube", "allow"),
                make_window("holiday", ALL_DAYS, "09:00", "10:00", "zalo", "block"),
            ],
            "holidays": ["2026-01-01", "2025-12-31"],
        }
        snapshot = copy.deepcopy(schedule)
        clean = validate_schedule(schedule)
        self.assertEqual(clean, schedule)
        self.assertIsNot(clean, schedule)
        self.assertIsNot(clean["windows"], schedule["windows"])
        self.assertIsNot(clean["windows"][0], schedule["windows"][0])
        self.assertIsNot(clean["windows"][0]["days"], schedule["windows"][0]["days"])
        self.assertIsNot(clean["holidays"], schedule["holidays"])

        clean["windows"][0]["days"].append(7)
        clean["windows"][0]["rule"] = "allow"
        clean["windows"].pop()
        clean["holidays"].append("2027-01-01")
        self.assertEqual(schedule, snapshot)

    def test_valid_edge_cases(self):
        valid = [
            make_schedule(),
            make_schedule([make_window("study", [1], "00:00", "23:59")]),
            make_schedule([make_window("bedtime", ALL_DAYS, "22:00", "07:00")]),
            make_schedule([make_window("study", [1], "22:00", "00:00")]),
            make_schedule([make_window("bedtime", [1], "23:59", "00:00")]),
            make_schedule([make_window("weekend", [6], "10:00", "12:00")]),
            make_schedule([make_window("weekend", [7], "10:00", "12:00")]),
            make_schedule([make_window("weekend", [6, 7], "10:00", "12:00")]),
            make_schedule(
                [make_window("holiday", ALL_DAYS, "09:00", "10:00", "all", "limit")]
            ),
            make_schedule(holidays=["2024-02-29"]),
        ]
        for schedule in valid:
            with self.subTest(schedule=schedule):
                self.assertEqual(validate_schedule(schedule), schedule)

    def test_window_and_holiday_limits(self):
        windows_32 = [
            make_window("study", [1], "08:00", "09:00") for _ in range(32)
        ]
        self.assertEqual(len(validate_schedule(make_schedule(windows_32))["windows"]), 32)
        windows_33 = windows_32 + [make_window("study", [1], "08:00", "09:00")]
        with self.assertRaises(ValueError):
            validate_schedule(make_schedule(windows_33))

        start = date(2026, 1, 1)
        holidays_60 = [(start + timedelta(days=i)).isoformat() for i in range(60)]
        clean = validate_schedule(make_schedule(holidays=holidays_60))
        self.assertEqual(len(clean["holidays"]), 60)
        holidays_61 = holidays_60 + [(start + timedelta(days=60)).isoformat()]
        with self.assertRaises(ValueError):
            validate_schedule(make_schedule(holidays=holidays_61))

    def test_malformed_schedule_roots(self):
        bad_roots = [
            None,
            [],
            "schedule",
            1,
            {},
            {"windows": []},
            {"holidays": []},
            {"windows": [], "holidays": [], "extra": 1},
            {"windows": (), "holidays": []},
            {"windows": [], "holidays": ()},
            {"windows": {}, "holidays": []},
            {"windows": [], "holidays": {}},
        ]
        for bad in bad_roots:
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    validate_schedule(bad)

    def test_malformed_windows(self):
        bad_windows = [
            "not a window",
            [],
            {},
            {k: v for k, v in make_window().items() if k != "kind"},
            {k: v for k, v in make_window().items() if k != "days"},
            {k: v for k, v in make_window().items() if k != "start"},
            {k: v for k, v in make_window().items() if k != "end"},
            {k: v for k, v in make_window().items() if k != "service"},
            {k: v for k, v in make_window().items() if k != "rule"},
            {**make_window(), "extra": True},
            make_window(kind="study "),
            make_window(kind="nap"),
            make_window(kind=1),
            make_window(kind=None),
            make_window(days=[]),
            make_window(days=[1, 1]),
            make_window(days=[0]),
            make_window(days=[8]),
            make_window(days=[-1]),
            make_window(days=[True]),
            make_window(days=["1"]),
            make_window(days=[1.0]),
            make_window(days=[1, 7, 7]),
            {**make_window(), "days": 1},
            {**make_window(), "days": None},
            make_window(kind="weekend", days=[1]),
            make_window(kind="weekend", days=[1, 6]),
            make_window(kind="weekend", days=[5, 7]),
            make_window(start="8:00"),
            make_window(start="08:0"),
            make_window(start="08:00:00"),
            make_window(start="24:00"),
            make_window(start="23:60"),
            make_window(start="_08:00"),
            make_window(start="08:00 "),
            make_window(start="0800"),
            make_window(start=800),
            make_window(start=None),
            make_window(end="7:00"),
            make_window(end="23:60"),
            make_window(end=900),
            make_window(start="09:00", end="09:00"),
            make_window(start="00:00", end="00:00"),
            make_window(service="all "),
            make_window(service="snapchat"),
            make_window(service=""),
            make_window(service=None),
            make_window(service="ALL"),
            make_window(rule="pause"),
            make_window(rule="ALLOW"),
            make_window(rule=None),
            make_window(rule=True),
        ]
        for bad in bad_windows:
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    validate_schedule(make_schedule([bad]))

    def test_malformed_holidays(self):
        bad_holiday_lists = [
            "2026-01-01",
            {1: "2026-01-01"},
            [None],
            [20260101],
            ["2026-1-1"],
            ["2026/01/01"],
            ["2026-01-01T00:00:00Z"],
            ["2026-02-30"],
            ["2026-13-01"],
            ["2026-00-10"],
            ["2026-01-00"],
            ["2026-01-32"],
            ["2100-02-29"],
            ["2026-01-01 "],
            [" 2026-01-01"],
            ["2026-01-01", "2026-01-01"],
            [{"date": "2026-01-01"}],
        ]
        for bad in bad_holiday_lists:
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    validate_schedule(make_schedule(holidays=bad))

    def test_validation_failure_does_not_mutate_input(self):
        schedule = make_schedule(
            [make_window("weekend", [1], "10:00", "11:00")],
            ["2026-01-01"],
        )
        snapshot = copy.deepcopy(schedule)
        with self.assertRaises(ValueError):
            validate_schedule(schedule)
        self.assertEqual(schedule, snapshot)


class EffectivePolicyTests(unittest.TestCase):
    def test_empty_schedule_preserves_policy_as_new_copy(self):
        policy = base_policy()
        snapshot = copy.deepcopy(policy)
        now = month_day_local(1, 5, 22, 0)  # generic bedtime hours
        result = effective_policy(policy, make_schedule(), [], now)
        self.assertEqual(result, policy)
        self.assertEqual(result, snapshot)
        self.assertIsNot(result, policy)
        self.assertIsNot(result["services"], policy["services"])
        result["services"]["facebook"] = "block"
        result["downtimeEnabled"] = False
        self.assertEqual(policy, snapshot)

    def test_study_start_inclusive_end_exclusive_and_weekday(self):
        schedule = make_schedule(
            [make_window("study", [1], "08:00", "09:00", "facebook", "block")]
        )
        policy = base_policy()
        # Monday 2026-01-05.
        cases = [
            (local_dt(2026, 1, 5, 7, 59), "limit", True),
            (local_dt(2026, 1, 5, 8, 0), "block", False),
            (local_dt(2026, 1, 5, 8, 59), "block", False),
            (local_dt(2026, 1, 5, 9, 0), "limit", True),
            (local_dt(2026, 1, 6, 8, 30), "limit", True),  # Tuesday
        ]
        for now, expected_rule, expected_downtime in cases:
            with self.subTest(now=now):
                result = effective_policy(policy, schedule, [], now)
                self.assertEqual(result["services"]["facebook"], expected_rule)
                self.assertEqual(result["downtimeEnabled"], expected_downtime)
                self.assertEqual(result["services"]["youtube"], "limit")
                self.assertEqual(result["startHour"], 21)
                self.assertEqual(result["endHour"], 7)

    def test_overnight_belongs_to_previous_local_day(self):
        schedule = make_schedule(
            [make_window("study", [1], "22:00", "02:00", "youtube", "block")]
        )
        policy = base_policy()
        cases = [
            (local_dt(2026, 1, 5, 21, 59), "limit", True),   # Mon before start
            (local_dt(2026, 1, 5, 22, 0), "block", False),   # Mon start inclusive
            (local_dt(2026, 1, 5, 23, 59), "block", False),
            (local_dt(2026, 1, 6, 0, 0), "block", False),    # Tue uses Mon start
            (local_dt(2026, 1, 6, 1, 59), "block", False),
            (local_dt(2026, 1, 6, 2, 0), "limit", True),     # Tue end exclusive
            (local_dt(2026, 1, 6, 22, 0), "limit", True),    # Tue not selected
            (local_dt(2026, 1, 7, 1, 0), "limit", True),     # Wed uses Tue start
        ]
        for now, expected_rule, expected_downtime in cases:
            with self.subTest(now=now):
                result = effective_policy(policy, schedule, [], now)
                self.assertEqual(result["services"]["youtube"], expected_rule)
                self.assertEqual(result["downtimeEnabled"], expected_downtime)

    def test_weekend_start_day_and_overnight_wrap(self):
        policy = base_policy()
        saturday_start = make_schedule(
            [make_window("weekend", [6], "23:00", "02:00", "all", "block")]
        )
        # 2026-01-03 Saturday, 2026-01-04 Sunday, 2026-01-05 Monday.
        cases = [
            (local_dt(2026, 1, 3, 23, 0), "block", False),
            (local_dt(2026, 1, 4, 1, 0), "block", False),   # Sunday after Sat start
            (local_dt(2026, 1, 4, 2, 0), "limit", True),
            (local_dt(2026, 1, 4, 23, 0), "limit", True),   # Sunday not selected
            (local_dt(2026, 1, 5, 1, 0), "limit", True),    # Monday uses Sunday
        ]
        for now, fb_rule, downtime in cases:
            with self.subTest(now=now):
                result = effective_policy(policy, saturday_start, [], now)
                self.assertEqual(result["services"]["facebook"], fb_rule)
                self.assertEqual(result["downtimeEnabled"], downtime)

        sunday_start = make_schedule(
            [make_window("weekend", [7], "23:00", "02:00", "all", "block")]
        )
        cases = [
            (local_dt(2026, 1, 4, 1, 0), "limit", True),    # belongs to Saturday
            (local_dt(2026, 1, 4, 23, 0), "block", False),
            (local_dt(2026, 1, 5, 1, 0), "block", False),   # Monday after Sun start
            (local_dt(2026, 1, 5, 2, 0), "limit", True),
        ]
        for now, fb_rule, downtime in cases:
            with self.subTest(now=now):
                result = effective_policy(policy, sunday_start, [], now)
                self.assertEqual(result["services"]["facebook"], fb_rule)
                self.assertEqual(result["downtimeEnabled"], downtime)

    def test_holiday_only_on_listed_date_and_days_filter(self):
        policy = base_policy()
        schedule = make_schedule(
            [make_window("holiday", ALL_DAYS, "09:00", "10:00", "all", "block")],
            ["2026-01-01"],  # Thursday
        )
        cases = [
            (local_dt(2026, 1, 1, 8, 59), "limit", True),
            (local_dt(2026, 1, 1, 9, 0), "block", False),
            (local_dt(2026, 1, 1, 9, 59), "block", False),
            (local_dt(2026, 1, 1, 10, 0), "limit", True),
            (local_dt(2026, 1, 2, 9, 30), "limit", True),  # not listed
        ]
        for now, fb_rule, downtime in cases:
            with self.subTest(now=now):
                result = effective_policy(policy, schedule, [], now)
                self.assertEqual(result["services"]["facebook"], fb_rule)
                self.assertEqual(result["downtimeEnabled"], downtime)

        monday_only = make_schedule(
            [make_window("holiday", [1], "09:00", "10:00", "all", "block")],
            ["2026-01-01", "2026-01-05"],
        )
        # Listed holiday on Thursday, but weekday selection is Monday only.
        result = effective_policy(
            policy, monday_only, [], local_dt(2026, 1, 1, 9, 30)
        )
        self.assertEqual(result["services"]["facebook"], "limit")
        self.assertTrue(result["downtimeEnabled"])
        # Listed holiday on Monday 2026-01-05.
        result = effective_policy(
            policy, monday_only, [], local_dt(2026, 1, 5, 9, 30)
        )
        self.assertEqual(result["services"]["facebook"], "block")
        self.assertFalse(result["downtimeEnabled"])

    def test_holiday_overnight_after_midnight_and_local_date(self):
        schedule = make_schedule(
            [make_window("holiday", ALL_DAYS, "23:00", "02:00", "all", "block")],
            ["2026-01-01"],
        )
        policy = base_policy()
        # Local 2026-01-02 01:00 is UTC 2026-01-01T18:00Z; previous local day
        # was the listed holiday.
        utc_crossing = datetime(2026, 1, 1, 18, 0, tzinfo=UTC)
        cases = [
            (local_dt(2026, 1, 1, 22, 0), "limit", True),
            (local_dt(2026, 1, 1, 23, 30), "block", False),
            (utc_crossing, "block", False),
            (local_dt(2026, 1, 2, 2, 0), "limit", True),
            (local_dt(2026, 1, 2, 23, 30), "limit", True),
            (local_dt(2026, 1, 3, 1, 0), "limit", True),
        ]
        for now, fb_rule, downtime in cases:
            with self.subTest(now=now):
                result = effective_policy(policy, schedule, [], now)
                self.assertEqual(result["services"]["facebook"], fb_rule)
                self.assertEqual(result["downtimeEnabled"], downtime)

    def test_local_timezone_resolution_and_non_utc_aware_now(self):
        schedule = make_schedule(
            [make_window("study", [5], "00:30", "01:30", "zalo", "block")]
        )
        policy = base_policy()
        # Thursday 18:00Z is Friday 01:00 local (inside Friday study).
        now_utc = datetime(2026, 1, 1, 18, 0, tzinfo=UTC)
        result = effective_policy(policy, schedule, [], now_utc)
        self.assertEqual(result["services"]["zalo"], "block")
        self.assertFalse(result["downtimeEnabled"])
        # Same instant expressed in a fixed -05:00 offset.
        offset_now = datetime.fromisoformat("2026-01-01T13:00:00-05:00")
        result = effective_policy(policy, schedule, [], offset_now)
        self.assertEqual(result["services"]["zalo"], "block")
        self.assertFalse(result["downtimeEnabled"])
        # Local Friday 01:30 exactly is end-exclusive.
        result = effective_policy(
            policy, schedule, [], datetime(2026, 1, 1, 18, 30, tzinfo=UTC)
        )
        self.assertEqual(result["services"]["zalo"], "allow")
        self.assertTrue(result["downtimeEnabled"])
        # Local Friday 08:00 (UTC Friday 01:00) is outside the window.
        result = effective_policy(
            policy, schedule, [], datetime(2026, 1, 2, 1, 0, tzinfo=UTC)
        )
        self.assertEqual(result["services"]["zalo"], "allow")
        self.assertTrue(result["downtimeEnabled"])

    def test_full_precedence_stack_and_exception_override(self):
        policy = base_policy()
        # Monday 2026-01-05 01:00 local; all windows started Sunday 2026-01-04.
        schedule = make_schedule(
            [
                make_window("weekend", [7], "22:00", "03:00", "all", "allow"),
                make_window("study", [7], "22:00", "03:00", "all", "limit"),
                make_window("bedtime", [7], "22:00", "03:00", "all", "block"),
                make_window(
                    "holiday", ALL_DAYS, "22:00", "03:00", "facebook", "allow"
                ),
            ],
            ["2026-01-04"],
        )
        now = local_dt(2026, 1, 5, 1, 0)
        result = effective_policy(policy, schedule, [], now)
        # Holiday beats bedtime for facebook; bedtime beats study/weekend for
        # every other service.
        self.assertEqual(
            result["services"],
            {
                "facebook": "allow",
                "instagram": "block",
                "youtube": "block",
                "zalo": "block",
                "tiktok": "block",
            },
        )
        self.assertFalse(result["downtimeEnabled"])

        exceptions = [
            {
                "id": "e1",
                "label": "Pixel 3",
                "service": "instagram",
                "expiresAt": "2026-01-04T19:00:00Z",  # later than 18:00Z now
                "source": "admin",
            }
        ]
        result = effective_policy(policy, schedule, exceptions, now)
        self.assertEqual(result["services"]["instagram"], "allow")
        self.assertEqual(result["services"]["facebook"], "allow")
        self.assertEqual(result["services"]["youtube"], "block")
        self.assertFalse(result["downtimeEnabled"])

    def test_pairwise_precedence_levels(self):
        policy = base_policy()
        # Saturday 2026-01-03 09:00: study beats weekend.
        schedule = make_schedule(
            [
                make_window("weekend", [6], "08:00", "10:00", "all", "block"),
                make_window("study", [6], "08:00", "10:00", "all", "limit"),
            ]
        )
        result = effective_policy(
            policy, schedule, [], local_dt(2026, 1, 3, 9, 0)
        )
        self.assertEqual(result["services"]["facebook"], "limit")

        # Monday 2026-01-05 09:00: bedtime beats study.
        schedule = make_schedule(
            [
                make_window("study", [1], "08:00", "10:00", "all", "allow"),
                make_window("bedtime", [1], "08:00", "10:00", "all", "block"),
            ]
        )
        result = effective_policy(
            policy, schedule, [], local_dt(2026, 1, 5, 9, 0)
        )
        self.assertEqual(result["services"]["facebook"], "block")

        # Thursday 2026-01-01 09:00: holiday beats bedtime.
        schedule = make_schedule(
            [
                make_window("bedtime", [4], "08:00", "10:00", "all", "limit"),
                make_window("holiday", ALL_DAYS, "08:00", "10:00", "all", "block"),
            ],
            ["2026-01-01"],
        )
        result = effective_policy(
            policy, schedule, [], local_dt(2026, 1, 1, 9, 0)
        )
        self.assertEqual(result["services"]["facebook"], "block")

    def test_same_priority_later_item_wins_per_service(self):
        policy = base_policy()
        now = local_dt(2026, 1, 5, 9, 0)
        schedule = make_schedule(
            [
                make_window("study", [1], "08:00", "10:00", "facebook", "block"),
                make_window("study", [1], "08:00", "10:00", "all", "limit"),
                make_window("study", [1], "08:00", "10:00", "facebook", "allow"),
            ]
        )
        result = effective_policy(policy, schedule, [], now)
        self.assertEqual(
            result["services"],
            {
                "facebook": "allow",
                "instagram": "limit",
                "youtube": "limit",
                "zalo": "limit",
                "tiktok": "limit",
            },
        )

        # Later specific item overrides earlier all; unmatched stays earlier all.
        schedule = make_schedule(
            [
                make_window("study", [1], "08:00", "10:00", "all", "block"),
                make_window("study", [1], "08:00", "10:00", "youtube", "allow"),
            ]
        )
        result = effective_policy(policy, schedule, [], now)
        self.assertEqual(result["services"]["youtube"], "allow")
        self.assertEqual(result["services"]["facebook"], "block")
        self.assertEqual(result["services"]["zalo"], "block")

        # Later all overrides earlier specific.
        schedule = make_schedule(
            [
                make_window("study", [1], "08:00", "10:00", "facebook", "allow"),
                make_window("study", [1], "08:00", "10:00", "all", "limit"),
            ]
        )
        result = effective_policy(policy, schedule, [], now)
        self.assertEqual(result["services"]["facebook"], "limit")
        self.assertEqual(result["services"]["zalo"], "limit")

    def test_unmatched_services_retain_base_or_lower_precedence(self):
        schedule = make_schedule(
            [
                make_window("bedtime", [1], "08:00", "10:00", "facebook", "block"),
                make_window(
                    "holiday", [1], "08:00", "10:00", "youtube", "allow"
                ),
            ],
            ["2026-01-05"],
        )
        result = effective_policy(
            base_policy(), schedule, [], local_dt(2026, 1, 5, 9, 0)
        )
        self.assertEqual(
            result["services"],
            {
                "facebook": "block",
                "instagram": "allow",
                "youtube": "allow",
                "zalo": "allow",
                "tiktok": "allow",
            },
        )
        self.assertFalse(result["downtimeEnabled"])

    def test_exception_active_and_expiry_boundaries(self):
        policy = base_policy()
        schedule = make_schedule(
            [make_window("holiday", [1], "08:00", "10:00", "all", "block")],
            ["2026-01-05"],
        )
        exceptions = [
            {
                "id": "e1",
                "label": "Pixel 3",
                "service": "facebook",
                "expiresAt": "2026-01-05T02:00:00Z",
                "source": "admin",
            }
        ]
        # 2026-01-05T02:00:00Z is exactly local Monday 09:00.
        before = datetime(2026, 1, 5, 1, 59, 59, 999999, tzinfo=UTC)
        result = effective_policy(policy, schedule, exceptions, before)
        self.assertEqual(result["services"]["facebook"], "allow")
        self.assertFalse(result["downtimeEnabled"])

        exact = datetime(2026, 1, 5, 2, 0, 0, tzinfo=UTC)
        result = effective_policy(policy, schedule, exceptions, exact)
        # Expired at exactly expiresAt, but schedule remains active.
        self.assertEqual(result["services"]["facebook"], "block")
        self.assertFalse(result["downtimeEnabled"])

        # Outside any window, expiry must not clear generic downtime early.
        empty = make_schedule()
        evening_expiry = "2026-01-05T15:00:00Z"  # local 22:00
        evening_exceptions = [
            {
                "id": "e2",
                "label": "Pixel 3",
                "service": "facebook",
                "expiresAt": evening_expiry,
                "source": "request",
            }
        ]
        active = datetime(2026, 1, 5, 14, 59, 59, 999999, tzinfo=UTC)
        result = effective_policy(policy, empty, evening_exceptions, active)
        self.assertEqual(result["services"]["facebook"], "allow")
        self.assertFalse(result["downtimeEnabled"])
        expired = datetime(2026, 1, 5, 15, 0, 0, tzinfo=UTC)
        result = effective_policy(policy, empty, evening_exceptions, expired)
        self.assertEqual(result["services"]["facebook"], "limit")
        self.assertTrue(result["downtimeEnabled"])

    def test_exception_fractional_seconds_and_multiple_services(self):
        policy = base_policy()
        now_active = datetime(2026, 1, 5, 15, 0, 0, 499999, tzinfo=UTC)
        now_expired = datetime(2026, 1, 5, 15, 0, 0, 500000, tzinfo=UTC)
        exceptions = [
            {
                "id": "e1",
                "label": "Pixel 3",
                "service": "facebook",
                "expiresAt": "2026-01-05T15:00:00.500Z",
                "source": "request",
            },
            {
                "id": "e2",
                "label": "Pixel 3",
                "service": "youtube",
                "expiresAt": "2026-01-05T16:00:00Z",
                "source": "admin",
            },
            {
                "id": "e3",
                "label": "Pixel 3",
                "service": "zalo",
                "expiresAt": "2026-01-05T14:59:59.999999Z",
                "source": "admin",
            },
        ]
        result = effective_policy(policy, make_schedule(), exceptions, now_active)
        self.assertEqual(result["services"]["facebook"], "allow")
        self.assertEqual(result["services"]["youtube"], "allow")
        self.assertEqual(result["services"]["zalo"], "allow")  # base allow
        self.assertEqual(result["services"]["instagram"], "allow")
        self.assertEqual(result["services"]["tiktok"], "allow")
        self.assertFalse(result["downtimeEnabled"])

        # Verify zalo's expired exception did not itself cause the override by
        # using a base where zalo is limit.
        policy2 = base_policy()
        policy2["services"]["zalo"] = "limit"
        result = effective_policy(policy2, make_schedule(), exceptions, now_active)
        self.assertEqual(result["services"]["zalo"], "limit")

        result = effective_policy(policy, make_schedule(), exceptions, now_expired)
        self.assertEqual(result["services"]["facebook"], "limit")
        self.assertEqual(result["services"]["youtube"], "allow")
        self.assertFalse(result["downtimeEnabled"])

        # At 16:00Z all exceptions are expired and generic downtime returns.
        all_expired = datetime(2026, 1, 5, 16, 0, 0, tzinfo=UTC)
        result = effective_policy(policy, make_schedule(), exceptions, all_expired)
        self.assertEqual(result["services"]["facebook"], "limit")
        self.assertEqual(result["services"]["youtube"], "limit")
        self.assertTrue(result["downtimeEnabled"])

    def test_exception_inputs_not_mutated_and_extra_fields_accepted(self):
        policy = base_policy()
        schedule = make_schedule()
        exceptions = [
            {
                "id": "opaque-id",
                "label": "Pixel 3",
                "service": "facebook",
                "expiresAt": "2026-01-06T00:00:00Z",
                "source": "admin",
                "extra": {"nested": [1, 2]},
            }
        ]
        policy_snapshot = copy.deepcopy(policy)
        schedule_snapshot = copy.deepcopy(schedule)
        exceptions_snapshot = copy.deepcopy(exceptions)
        result = effective_policy(
            policy,
            schedule,
            exceptions,
            local_dt(2026, 1, 5, 9, 0),
        )
        self.assertEqual(result["services"]["facebook"], "allow")
        self.assertEqual(policy, policy_snapshot)
        self.assertEqual(schedule, schedule_snapshot)
        self.assertEqual(exceptions, exceptions_snapshot)

    def test_downtime_override_only_when_window_or_exception_active(self):
        policy = base_policy()
        # Active window whose rule matches base still disables generic bedtime.
        schedule = make_schedule(
            [make_window("study", [1], "08:00", "09:00", "facebook", "limit")]
        )
        result = effective_policy(
            policy, schedule, [], local_dt(2026, 1, 5, 8, 30)
        )
        self.assertFalse(result["downtimeEnabled"])
        self.assertEqual(result["startHour"], 21)
        self.assertEqual(result["endHour"], 7)
        self.assertEqual(result["services"]["facebook"], "limit")

        # Inactive window leaves original policy values untouched.
        result = effective_policy(
            policy, schedule, [], local_dt(2026, 1, 5, 10, 0)
        )
        self.assertTrue(result["downtimeEnabled"])
        self.assertEqual(result["startHour"], 21)
        self.assertEqual(result["endHour"], 7)

        # Already-disabled downtime remains disabled.
        policy_disabled = base_policy()
        policy_disabled["downtimeEnabled"] = False
        result = effective_policy(
            policy_disabled, schedule, [], local_dt(2026, 1, 5, 10, 0)
        )
        self.assertFalse(result["downtimeEnabled"])
        result = effective_policy(
            policy_disabled, schedule, [], local_dt(2026, 1, 5, 8, 30)
        )
        self.assertFalse(result["downtimeEnabled"])

        # Active exception alone also disables generic bedtime and keeps hours.
        exceptions = [
            {
                "id": "e1",
                "label": "Pixel 3",
                "service": "facebook",
                "expiresAt": "2026-01-06T00:00:00Z",
                "source": "admin",
            }
        ]
        result = effective_policy(
            policy, make_schedule(), exceptions, local_dt(2026, 1, 5, 22, 0)
        )
        self.assertFalse(result["downtimeEnabled"])
        self.assertEqual(result["startHour"], 21)
        self.assertEqual(result["endHour"], 7)
        self.assertEqual(result["services"]["facebook"], "allow")

    def test_effective_policy_does_not_mutate_any_input(self):
        policy = base_policy()
        schedule = make_schedule(
            [
                make_window("study", [1], "08:00", "09:00", "all", "block"),
                make_window("weekend", [7], "22:00", "02:00", "facebook", "allow"),
            ],
            ["2026-01-05"],
        )
        exceptions = [
            {
                "id": "e1",
                "label": "Pixel 3",
                "service": "instagram",
                "expiresAt": "2026-01-06T00:00:00Z",
                "source": "request",
            }
        ]
        policy_snapshot = copy.deepcopy(policy)
        schedule_snapshot = copy.deepcopy(schedule)
        exceptions_snapshot = copy.deepcopy(exceptions)
        result = effective_policy(
            policy, schedule, exceptions, local_dt(2026, 1, 5, 8, 30)
        )
        self.assertEqual(policy, policy_snapshot)
        self.assertEqual(schedule, schedule_snapshot)
        self.assertEqual(exceptions, exceptions_snapshot)
        self.assertIsNot(result, policy)
        self.assertIsNot(result["services"], policy["services"])
        result["services"]["facebook"] = "allow"
        result["services"]["instagram"] = "block"
        self.assertEqual(policy, policy_snapshot)
        self.assertEqual(policy["services"]["facebook"], "limit")
        self.assertEqual(policy["services"]["instagram"], "allow")

    def test_malformed_effective_inputs(self):
        policy = base_policy()
        schedule = make_schedule()
        now = local_dt(2026, 1, 5, 9, 0)

        for bad_schedule in (
            None,
            {},
            make_schedule([make_window("weekend", [1])]),
            make_schedule(holidays=["2026-02-30"]),
        ):
            with self.subTest(bad_schedule=bad_schedule):
                with self.assertRaises(ValueError):
                    effective_policy(policy, bad_schedule, [], now)

        bad_policies = [
            None,
            [],
            {},
            {"downtimeEnabled": True},
            {
                "services": {"facebook": "limit"},
                "downtimeEnabled": True,
            },
            {
                "services": {
                    "facebook": "limit",
                    "instagram": "allow",
                    "youtube": "limit",
                    "zalo": "allow",
                    "tiktok": "allow",
                    "extra": "allow",
                },
                "downtimeEnabled": True,
            },
            {
                "services": {
                    "facebook": "pause",
                    "instagram": "allow",
                    "youtube": "limit",
                    "zalo": "allow",
                    "tiktok": "allow",
                },
                "downtimeEnabled": True,
            },
            {
                "services": {
                    "facebook": "limit",
                    "instagram": "allow",
                    "youtube": "limit",
                    "zalo": "allow",
                    "tiktok": "allow",
                },
                "downtimeEnabled": "yes",
            },
            {
                "services": {
                    "facebook": "limit",
                    "instagram": "allow",
                    "youtube": "limit",
                    "zalo": "allow",
                    "tiktok": "allow",
                },
                "downtimeEnabled": 1,
            },
        ]
        for bad_policy in bad_policies:
            with self.subTest(bad_policy=bad_policy):
                with self.assertRaises(ValueError):
                    effective_policy(bad_policy, schedule, [], now)

        for bad_now in (
            None,
            "2026-01-05T09:00:00+07:00",
            datetime(2026, 1, 5, 9, 0),
            date(2026, 1, 5),
            1767574800,
        ):
            with self.subTest(bad_now=bad_now):
                with self.assertRaises(ValueError):
                    effective_policy(policy, schedule, [], bad_now)

    def test_malformed_exceptions(self):
        policy = base_policy()
        schedule = make_schedule()
        now = local_dt(2026, 1, 5, 9, 0)
        good_expiry = "2026-01-06T00:00:00Z"
        bad_exception_lists = [
            None,
            {},
            "exception",
            [None],
            ["exception"],
            [{}],
            [{"service": "facebook"}],
            [{"expiresAt": good_expiry}],
            [{"service": "all", "expiresAt": good_expiry}],
            [{"service": "snapchat", "expiresAt": good_expiry}],
            [{"service": None, "expiresAt": good_expiry}],
            [{"service": "facebook", "expiresAt": None}],
            [{"service": "facebook", "expiresAt": 1234}],
            [{"service": "facebook", "expiresAt": "2026-01-06T00:00:00"}],
            [{"service": "facebook", "expiresAt": "2026-01-06T00:00:00+00:00"}],
            [{"service": "facebook", "expiresAt": "2026-01-06T00:00:00z"}],
            [{"service": "facebook", "expiresAt": "2026-01-06"}],
            [{"service": "facebook", "expiresAt": "2026-02-30T00:00:00Z"}],
            [{"service": "facebook", "expiresAt": "2026-01-06T24:00:00Z"}],
            [{"service": "facebook", "expiresAt": "2026-01-06T00:00:00.1234567Z"}],
        ]
        for bad in bad_exception_lists:
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    effective_policy(policy, schedule, bad, now)

        # Valid strict UTC ISO Z fractional forms are accepted.
        for expiry in (
            "2026-01-06T00:00:00Z",
            "2026-01-06T00:00:00.5Z",
            "2026-01-06T00:00:00.123Z",
            "2026-01-06T00:00:00.123456Z",
        ):
            with self.subTest(expiry=expiry):
                result = effective_policy(
                    policy,
                    schedule,
                    [{"service": "facebook", "expiresAt": expiry}],
                    now,
                )
                self.assertEqual(result["services"]["facebook"], "allow")


if __name__ == "__main__":
    unittest.main()
