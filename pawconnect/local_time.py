"""Dates and times: the database stores UTC, pages show Istanbul time.

Turkey has stayed on UTC+3, so a fixed offset is sufficient.

    {{ booking.start_at | local_datetime }}         -> "Mon 7 Dec 2026, 15:00"
    <input type="datetime-local" value="{{ slot.start_at | local_input }}">
    start_utc = parse_local_input(request.form["start_at"])   # None when empty or invalid
"""

from datetime import datetime, timedelta, timezone


LOCAL_TZ = timezone(timedelta(hours=3), "Istanbul")
INPUT_FORMAT = "%Y-%m-%dT%H:%M"  # what <input type="datetime-local"> sends


def to_local(value):
    """A naive UTC datetime from MySQL -> an aware Istanbul datetime."""
    if value is None:
        return None
    return value.replace(tzinfo=timezone.utc).astimezone(LOCAL_TZ)


def to_utc(value):
    """An aware or naive-local datetime -> a naive UTC datetime for MySQL."""
    if value.tzinfo is None:
        value = value.replace(tzinfo=LOCAL_TZ)
    return value.astimezone(timezone.utc).replace(tzinfo=None)


def utc_now():
    """The current time as a naive UTC datetime, comparable with DATETIME columns."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def parse_local_input(text):
    """Parse a datetime-local field (Istanbul time) into naive UTC; None when empty or invalid."""
    try:
        return to_utc(datetime.strptime((text or "").strip()[:16], INPUT_FORMAT))
    except ValueError:
        return None


def local_datetime(value, fmt="%a %-d %b %Y, %H:%M"):
    local = to_local(value)
    if local is None:
        return ""
    # %-d is not supported on Windows, so drop the leading zero by hand.
    return local.strftime(fmt.replace("%-d", str(local.day)))


def local_input(value):
    local = to_local(value)
    return local.strftime(INPUT_FORMAT) if local else ""


def init_app(app):
    app.add_template_filter(local_datetime, "local_datetime")
    app.add_template_filter(local_input, "local_input")
    app.add_template_filter(lambda value: local_datetime(value, "%H:%M"), "local_time")
    app.add_template_filter(lambda value: local_datetime(value, "%a %-d %b"), "local_date")
