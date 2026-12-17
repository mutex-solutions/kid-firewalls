#!/usr/bin/env python3
"""Pure schedule validation and effective policy resolution.

This module contains no I/O, persistence, network, device or clock access.
``effective_policy`` resolves synthetic rules for a caller-supplied
timezone-aware ``now`` in the fixed lab timezone ``Asia/Ho_Chi_Minh``.
"""
from __future__ import annotations

import copy
import re
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

TIMEZONE = "Asia/Ho_Chi_Minh"

_LOCAL_TZ = ZoneInfo(TIMEZONE)

SERVICES = ("facebook", "youtube", "instagram", "zalo", "tiktok")
RULES = ("allow", "limit", "block")
KINDS = ("study", "bedtime", "weekend", "holiday")
ALL_SERVICE = "all"

MAX_WINDOWS = 32
MAX_HOLIDAYS = 60

_WINDOW_KEYS = frozenset({"kind", "days", "start", "end", "service", "rule"})
_SCHEDULE_KEYS = frozenset({"windows", "holidays"})
_TIME_RE = re.compile(r"^([01][0-9]|2[0-3]):([0-5][0-9])$", re.ASCII)
_DATE_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$", re.ASCII)
_UTC_Z_RE = re.compile(
    r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T(?:[01][0-9]|2[0-3]):[0-5][0-9]:[0-5][0-9]"
    r"(?:\.[0-9]{1,6})?Z$",
    re.ASCII,
)

# Lowest precedence to highest precedence. Exceptions are applied last.
_PRECEDENCE = ("weekend", "study", "bedtime", "holiday")


def _parse_time(value, field):
    if type(value) is not str or _TIME_RE.match(value) is None:
        raise ValueError(f"window {field} must be strict HH:MM")
    hour = int(value[0:2])
    minute = int(value[3:5])
    return hour * 60 + minute


def _parse_holiday_date(value):
    if type(value) is not str or _DATE_RE.match(value) is None:
        raise ValueError("holiday date must be strict YYYY-MM-DD")
    try:
        date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError("holiday date is not a valid calendar date") from exc


def _parse_expires_at(value):
    if type(value) is not str or _UTC_Z_RE.match(value) is None:
        raise ValueError("exception expiresAt must be UTC ISO 8601 Z")
    body = value[:-1]
    if "." in body:
        whole, fraction = body.split(".", 1)
        body = whole + "." + fraction.ljust(6, "0")
    try:
        return datetime.fromisoformat(body + "+00:00")
    except ValueError as exc:
        raise ValueError("exception expiresAt is not a valid UTC timestamp") from exc


def validate_schedule(schedule):
    """Validate a schedule strictly and return a fresh normalized copy.

    The accepted shape is exactly
    ``{"windows": [...], "holidays": [...]}``. Window array order is
    preserved because later items win within the same precedence level.
    Raises ``ValueError`` without mutating the input on any violation.
    """
    if type(schedule) is not dict:
        raise ValueError("schedule must be an object")
    if frozenset(schedule.keys()) != _SCHEDULE_KEYS:
        raise ValueError("schedule keys must be exactly windows and holidays")

    raw_windows = schedule["windows"]
    raw_holidays = schedule["holidays"]

    if type(raw_windows) is not list:
        raise ValueError("windows must be an array")
    if len(raw_windows) > MAX_WINDOWS:
        raise ValueError(f"at most {MAX_WINDOWS} windows are allowed")
    if type(raw_holidays) is not list:
        raise ValueError("holidays must be an array")
    if len(raw_holidays) > MAX_HOLIDAYS:
        raise ValueError(f"at most {MAX_HOLIDAYS} holiday dates are allowed")

    clean_holidays = []
    seen_holidays = set()
    for item in raw_holidays:
        _parse_holiday_date(item)
        if item in seen_holidays:
            raise ValueError("holiday dates must be unique")
        seen_holidays.add(item)
        clean_holidays.append(item)

    clean_windows = []
    for raw in raw_windows:
        if type(raw) is not dict:
            raise ValueError("window must be an object")
        if frozenset(raw.keys()) != _WINDOW_KEYS:
            raise ValueError(
                "window keys must be exactly kind, days, start, end, service, rule"
            )

        kind = raw["kind"]
        if type(kind) is not str or kind not in KINDS:
            raise ValueError("window kind must be study, bedtime, weekend or holiday")

        raw_days = raw["days"]
        if type(raw_days) is not list or not raw_days:
            raise ValueError("window days must be a nonempty array")
        days = []
        seen_days = set()
        for day_value in raw_days:
            if type(day_value) is not int or not 1 <= day_value <= 7:
                raise ValueError("window days must be integers in 1..7")
            if day_value in seen_days:
                raise ValueError("window days must be unique")
            seen_days.add(day_value)
            days.append(day_value)

        if kind == "weekend" and not seen_days.issubset({6, 7}):
            raise ValueError("weekend windows may start only on Saturday or Sunday")

        start = raw["start"]
        end = raw["end"]
        start_minutes = _parse_time(start, "start")
        end_minutes = _parse_time(end, "end")
        if start_minutes == end_minutes:
            raise ValueError("window start and end must not be equal")

        service = raw["service"]
        if type(service) is not str or (
            service not in SERVICES and service != ALL_SERVICE
        ):
            raise ValueError("window service must be a known service or all")

        rule = raw["rule"]
        if type(rule) is not str or rule not in RULES:
            raise ValueError("window rule must be allow, limit or block")

        clean_windows.append(
            {
                "kind": kind,
                "days": days,
                "start": start,
                "end": end,
                "service": service,
                "rule": rule,
            }
        )

    return {"windows": clean_windows, "holidays": clean_holidays}


def _clean_policy(policy):
    if type(policy) is not dict:
        raise ValueError("policy must be an object")
    clean = copy.deepcopy(policy)
    services = clean.get("services")
    if type(services) is not dict:
        raise ValueError("policy services must be an object")
    if frozenset(services.keys()) != frozenset(SERVICES):
        raise ValueError("policy services keys mismatch")
    for service_id in SERVICES:
        rule = services[service_id]
        if type(rule) is not str or rule not in RULES:
            raise ValueError("policy service rule is invalid")
    if type(clean.get("downtimeEnabled")) is not bool:
        raise ValueError("policy downtimeEnabled must be a boolean")
    return clean


def _active_exception_services(exceptions, now_utc):
    if type(exceptions) is not list:
        raise ValueError("exceptions must be an array")
    active = set()
    for item in exceptions:
        if type(item) is not dict:
            raise ValueError("exception must be an object")
        service = item.get("service")
        if type(service) is not str or service not in SERVICES:
            raise ValueError("exception service must be one of the five services")
        expires_at = _parse_expires_at(item.get("expiresAt"))
        if now_utc < expires_at:
            active.add(service)
    return active


def _prepare_now(now):
    if not isinstance(now, datetime):
        raise ValueError("now must be a timezone-aware datetime")
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be a timezone-aware datetime")
    return now.astimezone(timezone.utc), now.astimezone(_LOCAL_TZ)


def _start_day_eligible(window, start_date, holiday_dates):
    iso_weekday = start_date.isoweekday()
    if iso_weekday not in window["days"]:
        return False
    kind = window["kind"]
    if kind == "weekend":
        return iso_weekday in (6, 7)
    if kind == "holiday":
        return start_date.isoformat() in holiday_dates
    return True


def _window_active(window, local_now, start_minutes, end_minutes, holiday_dates):
    now_minutes = local_now.hour * 60 + local_now.minute
    today = local_now.date()
    if start_minutes < end_minutes:
        if not (start_minutes <= now_minutes < end_minutes):
            return False
        return _start_day_eligible(window, today, holiday_dates)
    # Overnight window: the after-midnight portion belongs to the previous
    # local start day, including holiday and weekend eligibility.
    if now_minutes >= start_minutes:
        return _start_day_eligible(window, today, holiday_dates)
    if now_minutes < end_minutes:
        previous_day = today - timedelta(days=1)
        return _start_day_eligible(window, previous_day, holiday_dates)
    return False


def effective_policy(policy, schedule, exceptions, now):
    """Return a new POLICY snapshot resolved for ``now``.

    Precedence is unexpired exception > holiday > bedtime > study > weekend >
    base. Within one precedence level, later window array items win per
    service. An active window or unexpired exception disables the generic
    bedtime flag while retaining the base hours. Inputs are never modified.
    """
    clean_schedule = validate_schedule(schedule)
    result = _clean_policy(policy)
    now_utc, local_now = _prepare_now(now)
    active_exception_services = _active_exception_services(exceptions, now_utc)
    holiday_dates = frozenset(clean_schedule["holidays"])

    active_windows = []
    any_window_active = False
    for window in clean_schedule["windows"]:
        start_minutes = _parse_time(window["start"], "start")
        end_minutes = _parse_time(window["end"], "end")
        active = _window_active(
            window, local_now, start_minutes, end_minutes, holiday_dates
        )
        if active:
            any_window_active = True
        active_windows.append((window, active))

    services = result["services"]
    for kind in _PRECEDENCE:
        for window, active in active_windows:
            if not active or window["kind"] != kind:
                continue
            if window["service"] == ALL_SERVICE:
                for service_id in SERVICES:
                    services[service_id] = window["rule"]
            else:
                services[window["service"]] = window["rule"]

    for service_id in SERVICES:
        if service_id in active_exception_services:
            services[service_id] = "allow"

    if any_window_active or active_exception_services:
        result["downtimeEnabled"] = False

    return result
