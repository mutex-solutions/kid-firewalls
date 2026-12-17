#!/usr/bin/env python3
"""Pure schedule insight helpers: simulation and conflict analysis.

No I/O, persistence, clock access, HTTP or coordinator imports. ``simulate``
evaluates one explicit local minute against a ``coordinator.manage()`` state
without mutating it. ``conflicts`` analyzes two or more schedule windows for
overlaps that can assign different rules to the same service.
"""
from __future__ import annotations

import copy
import datetime as _datetime
import importlib.util
import re
from pathlib import Path
from zoneinfo import ZoneInfo

try:
    import calendar_rules
except ImportError:  # standalone import when the server directory is not on sys.path
    _calendar_path = Path(__file__).resolve().parent / "calendar_rules.py"
    _calendar_spec = importlib.util.spec_from_file_location(
        "kidfw_insights_calendar_rules", _calendar_path
    )
    if _calendar_spec is None or _calendar_spec.loader is None:
        raise ImportError("cannot load calendar_rules")
    calendar_rules = importlib.util.module_from_spec(_calendar_spec)
    _calendar_spec.loader.exec_module(calendar_rules)

_REF_PATH = Path(__file__).resolve().parent.parent / "shared" / "contract" / "reference.py"
_REF_SPEC = importlib.util.spec_from_file_location(
    "kidfw_insights_contract_reference", _REF_PATH
)
if _REF_SPEC is None or _REF_SPEC.loader is None:
    raise ImportError("cannot load frozen contract reference")
reference = importlib.util.module_from_spec(_REF_SPEC)
_REF_SPEC.loader.exec_module(reference)

TIMEZONE = "Asia/Ho_Chi_Minh"
_LOCAL_TZ = ZoneInfo(TIMEZONE)
_LOCAL_UTC = _datetime.timezone.utc

SERVICES = tuple(reference.SERVICE_IDS)
KINDS = tuple(reference.KINDS)
ALL_SERVICE = "all"
_PRECEDENCE = ("weekend", "study", "bedtime", "holiday")
_PRECEDENCE_RANK = {"weekend": 0, "study": 1, "bedtime": 2, "holiday": 3}

_TIME_RE = re.compile(r"^([01][0-9]|2[0-3]):([0-5][0-9])$", re.ASCII)
_DATE_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$", re.ASCII)
_UTC_Z_RE = re.compile(
    r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T(?:[01][0-9]|2[0-3]):[0-5][0-9]:[0-5][0-9]"
    r"(?:\.[0-9]{1,6})?Z$",
    re.ASCII,
)


def _parse_utc(value, field):
    if type(value) is not str or _UTC_Z_RE.match(value) is None:
        raise ValueError(f"{field} must be a UTC ISO 8601 Z timestamp")
    body = value[:-1]
    if "." in body:
        whole, fraction = body.split(".", 1)
        body = whole + "." + fraction.ljust(6, "0")
    try:
        return _datetime.datetime.fromisoformat(body + "+00:00")
    except ValueError as exc:
        raise ValueError(f"{field} is not a valid UTC timestamp") from exc


def _parse_date_text(value):
    if type(value) is not str or _DATE_RE.match(value) is None:
        raise ValueError("date must be strict YYYY-MM-DD")
    try:
        return _datetime.date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError("date is not a valid calendar date") from exc


def _parse_time_text(value):
    if type(value) is not str or _TIME_RE.match(value) is None:
        raise ValueError("time must be strict HH:MM")
    return int(value[0:2]) * 60 + int(value[3:5])


def _time_minutes(value):
    if type(value) is not str or _TIME_RE.match(value) is None:
        raise ValueError("window time must be strict HH:MM")
    return int(value[0:2]) * 60 + int(value[3:5])


def _format_minutes(minutes):
    if minutes == 1440:
        return "24:00"
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def _instant_key(value):
    """Return an overflow-safe integer UTC microsecond key for a datetime."""
    offset = value.utcoffset()
    if offset is None:
        raise ValueError("timezone-aware datetime required")
    naive = value.replace(tzinfo=None)
    seconds = (
        naive.date().toordinal() * 86400
        + naive.hour * 3600
        + naive.minute * 60
        + naive.second
    )
    return (
        seconds - int(offset.total_seconds())
    ) * 1000000 + naive.microsecond


def _start_day_eligible(window, start_day, holiday_dates):
    iso_weekday = start_day.isoweekday()
    if iso_weekday not in window["days"]:
        return False
    kind = window["kind"]
    if kind == "weekend":
        return iso_weekday in (6, 7)
    if kind == "holiday":
        return start_day.isoformat() in holiday_dates
    return True


def _window_active(window, local_now, start_minutes, end_minutes, holiday_dates):
    now_minutes = local_now.hour * 60 + local_now.minute
    today = local_now.date()
    if start_minutes < end_minutes:
        if not (start_minutes <= now_minutes < end_minutes):
            return False
        return _start_day_eligible(window, today, holiday_dates)
    if now_minutes >= start_minutes:
        return _start_day_eligible(window, today, holiday_dates)
    if now_minutes < end_minutes:
        if today == _datetime.date.min:
            return False
        previous_day = today - _datetime.timedelta(days=1)
        return _start_day_eligible(window, previous_day, holiday_dates)
    return False


def _active_intervals(window, local_day, holiday_dates):
    start_minutes = _time_minutes(window["start"])
    end_minutes = _time_minutes(window["end"])
    if start_minutes < end_minutes:
        if _start_day_eligible(window, local_day, holiday_dates):
            return [(start_minutes, end_minutes, local_day)]
        return []
    intervals = []
    if end_minutes > 0 and local_day > _datetime.date.min:
        previous_day = local_day - _datetime.timedelta(days=1)
        if _start_day_eligible(window, previous_day, holiday_dates):
            intervals.append((0, end_minutes, previous_day))
    if _start_day_eligible(window, local_day, holiday_dates):
        intervals.append((start_minutes, 1440, local_day))
    return intervals


def _extract_context(state, label):
    if type(state) is not dict:
        raise ValueError("state must be an object")
    for key in ("profiles", "devices", "schedules", "exceptions", "now", "timezone"):
        if key not in state:
            raise ValueError(f"state is missing {key}")
    if state["timezone"] != TIMEZONE:
        raise ValueError(f"state timezone must be {TIMEZONE}")
    now_utc = _parse_utc(state["now"], "state now")

    profiles = state["profiles"]
    if type(profiles) is not list:
        raise ValueError("state profiles must be an array")
    profile_policies = {}
    for item in profiles:
        if type(item) is not dict:
            raise ValueError("profile must be an object")
        profile_id = item.get("id")
        if type(profile_id) is not str or not profile_id:
            raise ValueError("profile id must be a nonempty string")
        if profile_id in profile_policies:
            raise ValueError("profile ids must be unique")
        raw_policy = item.get("policy")
        if type(raw_policy) is not dict:
            raise ValueError("profile policy must be an object")
        try:
            clean_policy = reference.validate_policy(raw_policy)
        except ValueError as exc:
            raise ValueError(f"invalid profile policy: {exc}") from exc
        profile_policies[profile_id] = clean_policy

    if type(label) is not str or not label:
        raise ValueError("label must be a nonempty string")
    devices = state["devices"]
    if type(devices) is not list:
        raise ValueError("state devices must be an array")
    active_profile_ids = []
    for item in devices:
        if type(item) is not dict:
            raise ValueError("device must be an object")
        device_label = item.get("label")
        if type(device_label) is not str or not device_label:
            raise ValueError("device label must be a nonempty string")
        status = item.get("status")
        if type(status) is not str:
            raise ValueError("device status must be a string")
        if device_label == label and status != "revoked":
            profile_id = item.get("profileId")
            if type(profile_id) is not str:
                raise ValueError("device profileId must be a string")
            active_profile_ids.append(profile_id)
    if not active_profile_ids:
        raise ValueError("label must identify an active paired device")
    if len(active_profile_ids) != 1:
        raise ValueError("duplicate active device label in state")
    profile_id = active_profile_ids[0]
    if profile_id not in profile_policies:
        raise ValueError("device profileId is unknown")

    schedules = state["schedules"]
    if type(schedules) is not dict:
        raise ValueError("state schedules must be an object")
    clean_schedules = {}
    for schedule_profile_id, raw_schedule in schedules.items():
        if type(schedule_profile_id) is not str:
            raise ValueError("schedule keys must be profile ids")
        clean_schedules[schedule_profile_id] = calendar_rules.validate_schedule(
            raw_schedule
        )
    if profile_id not in clean_schedules:
        raise ValueError("missing schedule for device profile")
    schedule = clean_schedules[profile_id]

    exceptions = state["exceptions"]
    if type(exceptions) is not list:
        raise ValueError("state exceptions must be an array")
    label_exceptions = []
    for item in exceptions:
        if type(item) is not dict:
            raise ValueError("exception must be an object")
        exception_label = item.get("label")
        if type(exception_label) is not str or not exception_label:
            raise ValueError("exception label must be a nonempty string")
        service = item.get("service")
        if type(service) is not str or service not in SERVICES:
            raise ValueError("exception service must be a known service")
        expires_text = item.get("expiresAt")
        expires_at = _parse_utc(expires_text, "exception expiresAt")
        source = item.get("source")
        if source not in ("admin", "request"):
            raise ValueError("exception source must be admin or request")
        if "id" in item and type(item["id"]) is not str:
            raise ValueError("exception id must be a string")
        if exception_label == label:
            label_exceptions.append((service, expires_at, expires_text))

    return {
        "now_utc": now_utc,
        "policy": profile_policies[profile_id],
        "profile_id": profile_id,
        "schedule": schedule,
        "exceptions": label_exceptions,
    }


def _explanation(
    source,
    outcome,
    rule,
    service,
    kind,
    signal,
    date_text,
    time_text,
    window_index,
    windows,
    hour,
):
    clock = f"{date_text} {time_text} {TIMEZONE}"
    tail = f"; outcome is {outcome} for {service} ({kind}, signal={str(signal).lower()})."
    if source == "exception":
        return (
            f"An unexpired temporary allow exception for {service} overrides the "
            f"schedule and base policy at {clock}" + tail
        )
    if source == "downtime":
        return (
            f"Generic downtime is active at local hour {hour:02d} on {clock}; "
            f"it pauses {service} before base rule {rule} is applied" + tail
        )
    if source == "base":
        return (
            f"No schedule window or active exception applies at {clock}; base rule "
            f"{rule} for {service} is evaluated" + tail
        )
    window = windows[window_index]
    scope = "all services" if window["service"] == ALL_SERVICE else window["service"]
    return (
        f"Source {source}: window {window_index} ({window['start']}-{window['end']}, "
        f"{scope}: {window['rule']}) is active at {clock} and takes precedence over "
        f"lower-priority rules" + tail
    )


def simulate(state, label, date, time, service, kind, signal):
    """Simulate one explicit local minute for a paired label without mutation.

    ``date`` is strict YYYY-MM-DD and ``time`` is strict HH:MM in
    Asia/Ho_Chi_Minh. Current temporary grants are applied only for the current
    or a future minute and only while unexpired at the selected instant; they
    are never projected backwards into past minutes.
    """
    selected_day = _parse_date_text(date)
    selected_minutes = _parse_time_text(time)
    if type(service) is not str or service not in SERVICES:
        raise ValueError(f"service must be one of {list(SERVICES)}")
    if type(kind) is not str or kind not in KINDS:
        raise ValueError(f"kind must be one of {list(KINDS)}")
    if type(signal) is not bool:
        raise ValueError("signal must be an explicit boolean")

    context = _extract_context(state, label)
    hour = selected_minutes // 60
    minute = selected_minutes % 60
    local_dt = _datetime.datetime(
        selected_day.year,
        selected_day.month,
        selected_day.day,
        hour,
        minute,
        0,
        0,
        tzinfo=_LOCAL_TZ,
    )
    minute_key = 60000000
    selected_key = _instant_key(local_dt)
    now_key = _instant_key(context["now_utc"])
    grant_time_allowed = (selected_key // minute_key) >= (now_key // minute_key)

    active_exception_services = set()
    if grant_time_allowed:
        for exception_service, expires_at, _expires_text in context["exceptions"]:
            if selected_key < _instant_key(expires_at):
                active_exception_services.add(exception_service)

    schedule = context["schedule"]
    raw_windows = schedule["windows"]
    holiday_dates = frozenset(schedule["holidays"])
    resolved = copy.deepcopy(context["policy"])
    resolved_services = resolved["services"]
    winner_kind = None
    winner_index = None
    window_times = []
    active_windows = []
    any_window_active = False
    for window in raw_windows:
        window_times.append(
            (
                _time_minutes(window["start"]),
                _time_minutes(window["end"]),
            )
        )
        start_minutes, end_minutes = window_times[-1]
        active = _window_active(
            window, local_dt, start_minutes, end_minutes, holiday_dates
        )
        active_windows.append(active)
        if active:
            any_window_active = True
    for kind_name in _PRECEDENCE:
        for index, window in enumerate(raw_windows):
            if not active_windows[index] or window["kind"] != kind_name:
                continue
            if window["service"] == ALL_SERVICE:
                for service_id in SERVICES:
                    resolved_services[service_id] = window["rule"]
            else:
                resolved_services[window["service"]] = window["rule"]
            if window["service"] == ALL_SERVICE or window["service"] == service:
                winner_kind = kind_name
                winner_index = index
    for service_id in SERVICES:
        if service_id in active_exception_services:
            resolved_services[service_id] = "allow"
    if any_window_active or active_exception_services:
        resolved["downtimeEnabled"] = False
    outcome = reference.evaluate(resolved, service, kind, signal, hour)
    rule = resolved["services"][service]

    if service in active_exception_services:
        source = "exception"
        window_index = None
    elif winner_index is not None:
        source = winner_kind
        window_index = winner_index
    elif outcome == "paused":
        source = "downtime"
        window_index = None
    else:
        source = "base"
        window_index = None

    explanation = _explanation(
        source,
        outcome,
        rule,
        service,
        kind,
        signal,
        date,
        time,
        window_index,
        raw_windows,
        hour,
    )
    return {
        "outcome": outcome,
        "rule": rule,
        "source": source,
        "windowIndex": window_index,
        "explanation": explanation,
        "profileId": context["profile_id"],
        "timezone": TIMEZONE,
    }


def _services_overlap(first, second):
    if first["service"] == ALL_SERVICE or second["service"] == ALL_SERVICE:
        return True
    return first["service"] == second["service"]


def _overlap_scope_text(first, second):
    if first["service"] == ALL_SERVICE and second["service"] == ALL_SERVICE:
        return "all services"
    if first["service"] == ALL_SERVICE:
        return f"{second['service']} only"
    if second["service"] == ALL_SERVICE:
        return f"{first['service']} only"
    return first["service"]


def _conflict_reason(
    first_index,
    second_index,
    first,
    second,
    winner,
    days,
    sample,
    holiday_starts,
):
    winner_window = first if winner == first_index else second
    first_rank = _PRECEDENCE_RANK[first["kind"]]
    second_rank = _PRECEDENCE_RANK[second["kind"]]
    if first_rank != second_rank:
        if first_rank > second_rank:
            higher, lower = first["kind"], second["kind"]
        else:
            higher, lower = second["kind"], first["kind"]
        why = f"{higher} has higher priority than {lower}"
    else:
        why = (
            f"both windows are {first['kind']} and the later array item "
            f"(window {winner}) wins"
        )
    scope = _overlap_scope_text(first, second)
    sample_day, sample_start, sample_end = sample
    detail = (
        f"Window {first_index} ({first['kind']}, {first['rule']}, {first['service']}) "
        f"and window {second_index} ({second['kind']}, {second['rule']}, "
        f"{second['service']}) assign different rules to overlapping service scope "
        f"({scope}). They overlap on ISO days {days} (for example "
        f"{sample_day.isoformat()} {_format_minutes(sample_start)}-"
        f"{_format_minutes(sample_end)}). "
    )
    if holiday_starts:
        shown = ", ".join(sorted(holiday_starts)[:5])
        if len(holiday_starts) > 5:
            shown += f" and {len(holiday_starts) - 5} more"
        detail += f"Holiday start dates involved: {shown}. "
    detail += (
        f"Winner is window {winner} ({winner_window['kind']}, "
        f"{winner_window['rule']}) because {why}."
    )
    return detail


def conflicts(windows, holidays):
    """Return index-based overlapping-window conflicts for a schedule.

    Only pairs that can be simultaneously active, affect a common service
    (same service or either is ``all``), and assign different rules are
    reported. Holiday windows are active only on their listed start dates and
    overnight windows are attributed to the local day on which the overlap
    actually occurs. Inputs are validated strictly and never mutated.
    """
    clean = calendar_rules.validate_schedule(
        {"windows": windows, "holidays": holidays}
    )
    clean_windows = clean["windows"]
    clean_holidays = clean["holidays"]
    holiday_dates = frozenset(clean_holidays)

    candidate_days = set()
    base_monday = _datetime.date(2026, 1, 5)
    for offset in range(7):
        candidate_days.add(base_monday + _datetime.timedelta(days=offset))
    for holiday_text in clean_holidays:
        holiday_day = _datetime.date.fromisoformat(holiday_text)
        candidate_days.add(holiday_day)
        if holiday_day < _datetime.date.max:
            candidate_days.add(holiday_day + _datetime.timedelta(days=1))
    sorted_days = sorted(candidate_days)

    active_by_window = []
    for window in clean_windows:
        by_day = {}
        for local_day in sorted_days:
            intervals = _active_intervals(window, local_day, holiday_dates)
            if intervals:
                by_day[local_day] = intervals
        active_by_window.append(by_day)

    found = []
    count = len(clean_windows)
    for first_index in range(count):
        first = clean_windows[first_index]
        first_active = active_by_window[first_index]
        for second_index in range(first_index + 1, count):
            second = clean_windows[second_index]
            if first["rule"] == second["rule"]:
                continue
            if not _services_overlap(first, second):
                continue
            second_active = active_by_window[second_index]
            days = set()
            sample = None
            holiday_starts = set()
            for local_day in sorted_days:
                first_intervals = first_active.get(local_day)
                second_intervals = second_active.get(local_day)
                if not first_intervals or not second_intervals:
                    continue
                for first_start, first_end, first_start_day in first_intervals:
                    for second_start, second_end, second_start_day in second_intervals:
                        start = max(first_start, second_start)
                        end = min(first_end, second_end)
                        if start >= end:
                            continue
                        days.add(local_day.isoweekday())
                        candidate = (local_day, start, end)
                        if sample is None or candidate < sample:
                            sample = candidate
                        if (
                            first["kind"] == "holiday"
                            and first_start_day.isoformat() in holiday_dates
                        ):
                            holiday_starts.add(first_start_day.isoformat())
                        if (
                            second["kind"] == "holiday"
                            and second_start_day.isoformat() in holiday_dates
                        ):
                            holiday_starts.add(second_start_day.isoformat())
            if not days:
                continue
            first_rank = _PRECEDENCE_RANK[first["kind"]]
            second_rank = _PRECEDENCE_RANK[second["kind"]]
            if first_rank > second_rank:
                winner = first_index
            elif second_rank > first_rank:
                winner = second_index
            else:
                winner = second_index
            days_sorted = sorted(days)
            reason = _conflict_reason(
                first_index,
                second_index,
                first,
                second,
                winner,
                days_sorted,
                sample,
                holiday_starts,
            )
            found.append(
                {
                    "first": first_index,
                    "second": second_index,
                    "winner": winner,
                    "days": days_sorted,
                    "reason": reason,
                }
            )
    return {"conflicts": found}
