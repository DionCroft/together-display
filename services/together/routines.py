"""Clock and presentation rules shared by the simulator and phone."""
from datetime import datetime, time, timezone

SCENES = {"Read": 80, "Relax": 32, "Night": 8}
QUIET_START = "22:30"
QUIET_END = "07:00"


def clock_minutes(value):
    if not isinstance(value, str) or len(value) != 5 or value[2] != ":":
        raise ValueError("Use HH:MM for quiet hours")
    parsed = time.fromisoformat(value)
    if parsed.tzinfo is not None:
        raise ValueError("Use the display's local time")
    return parsed.hour * 60 + parsed.minute


def quiet_active(now, start, end, enabled=True):
    if not enabled or start == end:
        return False
    minute = now.hour * 60 + now.minute
    return start <= minute < end if start < end else minute >= start or minute < end


def local_deadline(value, zone):
    try:
        local = datetime.strptime(value, "%Y-%m-%dT%H:%M")
    except ValueError:
        raise ValueError("Choose a reminder date and time") from None
    choices = set()
    for fold in (0, 1):
        utc = local.replace(tzinfo=zone, fold=fold).astimezone(timezone.utc)
        if utc.astimezone(zone).replace(tzinfo=None) == local:
            choices.add(utc)
    if len(choices) != 1:
        raise ValueError("Choose a time outside the daylight saving clock change")
    return choices.pop()
