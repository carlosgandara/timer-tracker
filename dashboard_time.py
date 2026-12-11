from datetime import UTC, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def dashboard_zone(name, offset):
    if name:
        try:
            zone = ZoneInfo(name)
            return zone, name, {"tz": name}
        except (ValueError, ZoneInfoNotFoundError):
            pass
    offset = offset if -1440 < offset < 1440 else 0
    zone = timezone(timedelta(minutes=-offset))
    return zone, zone.tzname(None), {"offset": offset}


def to_local(instant, zone):
    return instant.replace(tzinfo=UTC).astimezone(zone)


def to_utc(local):
    return local.astimezone(UTC).replace(tzinfo=None)


def local_boundary(day, zone):
    return to_utc(day.replace(tzinfo=zone))


def gap_input_time(day, clock, zone, gap, *, end=False):
    boundary = gap[1] if end else gap[0]
    if to_local(boundary, zone).time() == clock:
        return boundary
    wall = day.replace(hour=clock.hour, minute=clock.minute)
    # A skipped wall time has no valid instant. A repeated one can have two.
    candidates = {to_utc(wall.replace(tzinfo=zone, fold=fold)) for fold in (0, 1)}
    candidates = {instant for instant in candidates if gap[0] <= instant <= gap[1]
                  and to_local(instant, zone).replace(tzinfo=None) == wall}
    if len(candidates) != 1:
        raise ValueError("Choose an unambiguous time inside the open slot.")
    return candidates.pop()
