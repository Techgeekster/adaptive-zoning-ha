"""Calendar chart period resolution for runtime comparison charts."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

VALID_CHART_RANGES = ("day", "week", "month", "quarter", "year")
VALID_COMPARE_MODES = ("off", "previous", "last_year")

_MONTH_NAMES = (
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
)


@dataclass(frozen=True)
class ChartPeriod:
    """Inclusive chart window in a local timezone."""

    start: datetime
    end: datetime
    label: str


@dataclass(frozen=True)
class ChartBucket:
    """One aligned bucket in the primary and optional compare period."""

    index: int
    label: str
    primary_end: datetime
    compare_end: datetime | None


@dataclass(frozen=True)
class ChartRangeContext:
    """Resolved primary/compare windows and aligned bucket boundaries."""

    range_id: str
    compare_mode: str
    primary: ChartPeriod
    compare: ChartPeriod | None
    buckets: tuple[ChartBucket, ...]
    primary_active_buckets: int


def _localize(dt: datetime, tz: ZoneInfo) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=tz)
    return dt.astimezone(tz)


def start_of_day(dt: datetime, tz: ZoneInfo) -> datetime:
    """Return local midnight for ``dt``."""
    local = _localize(dt, tz)
    return local.replace(hour=0, minute=0, second=0, microsecond=0)


def start_of_week(dt: datetime, tz: ZoneInfo) -> datetime:
    """Week starts on Sunday in the user's timezone."""
    local = start_of_day(dt, tz)
    days_since_sunday = (local.weekday() + 1) % 7
    return local - timedelta(days=days_since_sunday)


def start_of_month(dt: datetime, tz: ZoneInfo) -> datetime:
    local = start_of_day(dt, tz)
    return local.replace(day=1)


def start_of_quarter(dt: datetime, tz: ZoneInfo) -> datetime:
    local = start_of_month(dt, tz)
    quarter_month = ((local.month - 1) // 3) * 3 + 1
    return local.replace(month=quarter_month)


def start_of_year(dt: datetime, tz: ZoneInfo) -> datetime:
    local = start_of_day(dt, tz)
    return local.replace(month=1, day=1)


def _days_in_month(year: int, month: int) -> int:
    if month == 12:
        next_month = datetime(year + 1, 1, 1)
    else:
        next_month = datetime(year, month + 1, 1)
    this_month = datetime(year, month, 1)
    return (next_month - this_month).days


def _shift_years_safe(dt: datetime, years: int) -> datetime:
    """Move ``dt`` back/forward by calendar years, clamping Feb 29."""
    target_year = dt.year + years
    day = dt.day
    month = dt.month
    max_day = _days_in_month(target_year, month)
    if day > max_day:
        day = max_day
    return dt.replace(year=target_year, month=month, day=day)


def _hour_label(dt: datetime) -> str:
    hour = dt.strftime("%I").lstrip("0") or "12"
    suffix = dt.strftime("%p")
    return f"{hour}{suffix.lower()}"


def _bucket_day_label(bucket_day: datetime) -> str:
    """Short bucket label for rolling week/day charts."""
    return bucket_day.strftime("%a %m/%d")


def _update_active_buckets(
    bucket_start: datetime,
    local_now: datetime,
    index: int,
    active: int,
) -> int:
    """Mark a bucket active once local time enters it (including partial today)."""
    if bucket_start <= local_now:
        return index + 1
    return active


def transition_bucket_index(
    moment: datetime,
    period_start: datetime,
    range_id: str,
    tz: ZoneInfo | str,
) -> float:
    """Map a transition timestamp to the chart's fractional bucket index."""
    zone = ZoneInfo(tz) if isinstance(tz, str) else tz
    local_m = _localize(moment, zone)
    local_start = _localize(period_start, zone)
    if range_id == "day":
        return (local_m - local_start).total_seconds() / 3600.0 - 1.0
    if range_id in ("week", "month"):
        return (local_m - local_start).total_seconds() / 86400.0 - 1.0
    if range_id == "quarter":
        return (local_m - local_start).total_seconds() / (7 * 86400.0) - 1.0
    if range_id == "year":
        month_index = (local_m.year - local_start.year) * 12 + (
            local_m.month - local_start.month
        )
        days_in_month = _days_in_month(local_m.year, local_m.month)
        day_start = local_m.replace(hour=0, minute=0, second=0, microsecond=0)
        day_fraction = ((local_m - day_start).total_seconds() / 86400.0) / days_in_month
        return month_index + day_fraction - 1.0
    return 0.0


def _primary_period(range_id: str, now: datetime, tz: ZoneInfo) -> ChartPeriod:
    local_now = _localize(now, tz)
    if range_id == "day":
        start = start_of_day(local_now, tz)
        return ChartPeriod(start=start, end=local_now, label="Today")
    if range_id == "week":
        start = start_of_day(local_now, tz) - timedelta(days=6)
        return ChartPeriod(start=start, end=local_now, label="Last 7 days")
    if range_id == "month":
        start = start_of_month(local_now, tz)
        return ChartPeriod(start=start, end=local_now, label="This month")
    if range_id == "quarter":
        start = start_of_quarter(local_now, tz)
        return ChartPeriod(start=start, end=local_now, label="This quarter")
    if range_id == "year":
        start = start_of_year(local_now, tz)
        return ChartPeriod(start=start, end=local_now, label="This year")
    raise ValueError(f"Unknown chart range: {range_id}")


def _compare_period(
    range_id: str,
    compare_mode: str,
    primary: ChartPeriod,
    tz: ZoneInfo,
) -> ChartPeriod | None:
    if compare_mode == "off":
        return None
    start = primary.start
    if compare_mode == "previous":
        if range_id == "day":
            prev_start = start - timedelta(days=1)
            prev_end = start
            return ChartPeriod(prev_start, prev_end, "Yesterday")
        if range_id == "week":
            prev_start = start - timedelta(days=7)
            prev_end = start
            return ChartPeriod(prev_start, prev_end, "Last week")
        if range_id == "month":
            prev_month = start.month - 1 or 12
            prev_year = start.year - (1 if start.month == 1 else 0)
            prev_start = start.replace(year=prev_year, month=prev_month, day=1)
            return ChartPeriod(prev_start, start, "Last month")
        if range_id == "quarter":
            prev_start = start - timedelta(days=91)
            prev_start = start_of_quarter(prev_start, tz)
            return ChartPeriod(prev_start, start, "Last quarter")
        if range_id == "year":
            prev_start = start.replace(year=start.year - 1)
            prev_end = start
            return ChartPeriod(prev_start, prev_end, "Last year")
    if compare_mode == "last_year":
        prev_start = _shift_years_safe(start, -1)
        if range_id == "day":
            prev_end = prev_start + timedelta(days=1)
            return ChartPeriod(prev_start, prev_end, "Same day last year")
        if range_id == "week":
            prev_end = prev_start + timedelta(days=7)
            return ChartPeriod(prev_start, prev_end, "Same week last year")
        if range_id == "month":
            month_end = start.replace(
                year=prev_start.year,
                month=prev_start.month,
                day=_days_in_month(prev_start.year, prev_start.month),
            ) + timedelta(days=1)
            return ChartPeriod(prev_start, month_end, "Same month last year")
        if range_id == "quarter":
            prev_end = prev_start + timedelta(days=92)
            return ChartPeriod(prev_start, prev_end, "Same quarter last year")
        if range_id == "year":
            prev_end = prev_start.replace(year=prev_start.year + 1)
            return ChartPeriod(prev_start, prev_end, "Year before")
    raise ValueError(f"Unknown compare mode: {compare_mode}")


def _build_buckets(
    range_id: str,
    primary: ChartPeriod,
    compare: ChartPeriod | None,
    now: datetime,
    tz: ZoneInfo,
) -> tuple[tuple[ChartBucket, ...], int]:
    local_now = _localize(now, tz)
    buckets: list[ChartBucket] = []
    active = 0

    if range_id == "day":
        for hour in range(24):
            bucket_start = primary.start + timedelta(hours=hour)
            primary_end = bucket_start + timedelta(hours=1)
            compare_end = (
                compare.start + timedelta(hours=hour + 1)
                if compare is not None
                else None
            )
            buckets.append(
                ChartBucket(hour, _hour_label(primary_end), primary_end, compare_end)
            )
            active = _update_active_buckets(bucket_start, local_now, hour, active)
        return tuple(buckets), active or 1

    if range_id == "week":
        for day in range(7):
            bucket_day = primary.start + timedelta(days=day)
            primary_end = bucket_day + timedelta(days=1)
            compare_end = (
                compare.start + timedelta(days=day + 1) if compare is not None else None
            )
            label = _bucket_day_label(bucket_day)
            buckets.append(ChartBucket(day, label, primary_end, compare_end))
            active = _update_active_buckets(bucket_day, local_now, day, active)
        return tuple(buckets), active or 1

    if range_id == "month":
        count = _days_in_month(primary.start.year, primary.start.month)
        for day in range(count):
            bucket_start = primary.start + timedelta(days=day)
            primary_end = bucket_start + timedelta(days=1)
            compare_end = None
            if compare is not None:
                compare_day = day + 1
                if compare_day <= _days_in_month(
                    compare.start.year, compare.start.month
                ):
                    compare_end = compare.start + timedelta(days=compare_day)
            label = str(day + 1)
            buckets.append(ChartBucket(day, label, primary_end, compare_end))
            active = _update_active_buckets(bucket_start, local_now, day, active)
        return tuple(buckets), active or 1

    if range_id == "quarter":
        for week in range(13):
            bucket_start = primary.start + timedelta(weeks=week)
            primary_end = bucket_start + timedelta(weeks=1)
            compare_end = (
                compare.start + timedelta(weeks=week + 1)
                if compare is not None
                else None
            )
            label = f"W{week + 1}"
            buckets.append(ChartBucket(week, label, primary_end, compare_end))
            active = _update_active_buckets(bucket_start, local_now, week, active)
        return tuple(buckets), active or 1

    if range_id == "year":
        year = primary.start.year
        for month in range(12):
            month_index = month + 1
            bucket_start = datetime(year, month_index, 1, tzinfo=tz)
            if month_index == 12:
                primary_end = datetime(year + 1, 1, 1, tzinfo=tz)
            else:
                primary_end = datetime(year, month_index + 1, 1, tzinfo=tz)
            compare_end = None
            if compare is not None:
                compare_year = compare.start.year
                if month_index == 12:
                    compare_end = datetime(compare_year + 1, 1, 1, tzinfo=tz)
                else:
                    compare_end = datetime(compare_year, month_index + 1, 1, tzinfo=tz)
            buckets.append(
                ChartBucket(month, _MONTH_NAMES[month], primary_end, compare_end)
            )
            active = _update_active_buckets(bucket_start, local_now, month, active)
        return tuple(buckets), active or 1

    raise ValueError(f"Unknown chart range: {range_id}")


def resolve_chart_range(
    range_id: str,
    compare_mode: str,
    now: datetime,
    tz_name: str,
) -> ChartRangeContext:
    """Resolve calendar chart windows and aligned bucket boundaries."""
    if range_id not in VALID_CHART_RANGES:
        raise ValueError(f"Invalid chart range: {range_id}")
    if compare_mode not in VALID_COMPARE_MODES:
        raise ValueError(f"Invalid compare mode: {compare_mode}")
    tz = ZoneInfo(tz_name)
    now_local = _localize(now, tz)
    primary = _primary_period(range_id, now_local, tz)
    compare = _compare_period(range_id, compare_mode, primary, tz)
    buckets, active = _build_buckets(range_id, primary, compare, now_local, tz)
    return ChartRangeContext(
        range_id=range_id,
        compare_mode=compare_mode,
        primary=primary,
        compare=compare,
        buckets=buckets,
        primary_active_buckets=active,
    )
