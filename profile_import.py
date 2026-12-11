"""Validate and plan a per-account import from a portable tracker export."""

from bisect import bisect_right
from contextlib import closing
from datetime import datetime, time, timedelta
from hashlib import sha256
import re
import sqlite3
from uuid import uuid4

from dashboard_time import local_boundary, to_local
from activity_icons import valid_activity_icon
from models import ColorMap, Log, db
from tracker_backup import TRACKER_TABLES, snapshot_fields


MAX_IMPORT_BYTES = 16 * 1024 * 1024
DAY = timedelta(days=1)
TICK = timedelta(microseconds=1)


def read_tracker_upload(upload):
    if not upload:
        raise ValueError("Choose a Happi Rabbit SQLite export.")
    data = upload.stream.read(MAX_IMPORT_BYTES + 1)
    if len(data) > MAX_IMPORT_BYTES:
        raise ValueError("Choose a SQLite export under 16 MB.")
    if not data.startswith(b"SQLite format 3\x00"):
        raise ValueError("Choose a valid SQLite export file.")
    with closing(sqlite3.connect(":memory:")) as source:
        source.deserialize(data)
        source.execute("PRAGMA trusted_schema=OFF")
        source.execute("PRAGMA query_only=ON")
        tables = {name for _, name, kind, *_ in source.execute("PRAGMA table_list") if kind == "table"}
        if not {"logs", "color_maps"}.issubset(tables) or source.execute("PRAGMA quick_check").fetchone() != ("ok",):
            raise ValueError("This file is missing tracker data or failed its integrity check.")
        source.row_factory = sqlite3.Row
        rows = {}
        for model in (ColorMap, Log):
            fields = snapshot_fields(source, model, TRACKER_TABLES[model][1:])
            rows[model] = [dict(row) for row in source.execute(f"SELECT {fields} FROM {model.__tablename__}")]
        running = any(source.execute(f"SELECT 1 FROM {name} LIMIT 1").fetchone()
                      for name in ("timer_sessions", "countdowns") if name in tables)

    activities = rows[ColorMap]
    for item in activities:
        color, activity, paint = item["color"], item["activity"], item["hex_code"]
        if not valid_text(color, 20) or not valid_text(activity, 50) or not valid_text(paint, 50):
            raise ValueError("The file contains an invalid activity.")
        safe_paint = re.fullmatch(r"#[0-9a-f]{3,8}|linear-gradient\([a-z0-9#%,. +\-]+\)", paint, re.I)
        if not safe_paint or item["is_gradient"] not in (None, 0, 1):
            raise ValueError("The file contains an invalid activity color.")
        item["is_gradient"] = bool(item["is_gradient"])
        if not valid_activity_icon(item["icon"]):
            raise ValueError("The file contains an invalid activity icon.")
    if (len({item["color"] for item in activities}) != len(activities)
            or len({item["activity"] for item in activities}) != len(activities)):
        raise ValueError("The file contains duplicate activities.")

    logs = rows[Log]
    for item in logs:
        if not valid_text(item["color"], 20) or (item["activity"] is not None and not valid_text(item["activity"], 50)):
            raise ValueError("The file contains an invalid activity log.")
        if type(item["duration"]) is not int or not 0 <= item["duration"] <= 2147483647:
            raise ValueError("The file contains an invalid duration.")
        try:
            stamp = datetime.fromisoformat(item["timestamp"])
        except (TypeError, ValueError):
            raise ValueError("The file contains an invalid tracker timestamp.") from None
        if stamp.tzinfo is not None or not 2 <= stamp.year <= 9998:
            raise ValueError("The file contains an invalid tracker timestamp.")
        item["timestamp"] = stamp.replace(microsecond=0)
    logs.sort(key=lambda row: row["timestamp"] - timedelta(seconds=row["duration"]))
    previous_end = None
    for item in logs:
        if item["duration"]:
            start = item["timestamp"] - timedelta(seconds=item["duration"])
            if previous_end is not None and start < previous_end:
                raise ValueError("This file contains overlapping time logs. Fix the overlap before importing.")
            previous_end = item["timestamp"]
    if not logs and not activities:
        raise ValueError("The file has no activities or time logs to import.")
    return activities, logs, running, sha256(data).hexdigest()


def valid_text(value, max_length):
    return isinstance(value, str) and 0 < len(value) <= max_length and "\x00" not in value


def replacement_ranges(logs, zone):
    dates = []
    for item in logs:
        end = item["timestamp"]
        start = end - timedelta(seconds=item["duration"])
        first = to_local(start, zone).date()
        last = to_local(end - TICK if end > start else end, zone).date()
        dates.append((first, last + DAY))
    merged = []
    for start, end in sorted(dates):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    return [(local_boundary(datetime.combine(start, time.min), zone),
             local_boundary(datetime.combine(end, time.min), zone)) for start, end in merged]


def plan_replacement(owner_id, incoming, zone):
    ranges = replacement_ranges(incoming, zone)
    range_ends = [end for _, end in ranges]
    changes, matching_dates = [], set()
    for log in Log.query.filter_by(owner_id=owner_id).order_by(Log.id):
        end = log.timestamp.replace(microsecond=0)
        start = end - timedelta(seconds=max(0, log.duration))
        cursor, kept, matched = start, [], False
        for index in range(bisect_right(range_ends, start), len(ranges)):
            cut_start, cut_end = ranges[index]
            if cut_start > end or (cut_start == end and start < end):
                break
            overlap_start, overlap_end = max(start, cut_start), min(end, cut_end)
            first = to_local(overlap_start, zone).date()
            last = to_local(overlap_end - TICK if overlap_end > overlap_start else overlap_end, zone).date()
            matching_dates.update(first + DAY * index for index in range((last - first).days + 1))
            matched = True
            if cursor < cut_start:
                kept.append((cursor, cut_start))
            cursor = max(cursor, cut_end)
        if matched:
            if cursor < end:
                kept.append((cursor, end))
            changes.append((log, kept))
    return changes, sorted(matching_dates)


def apply_tracker_import(owner_id, activities, logs, changes):
    current = ColorMap.query.filter_by(owner_id=owner_id).all()
    by_name = {row.activity: row.color for row in current}
    used_colors = {row.color for row in current}
    color_keys = {}
    for item in activities:
        name, key = item["activity"], item["color"]
        if name not in by_name:
            while key in used_colors:
                key = "import-" + uuid4().hex[:12]
            db.session.add(ColorMap(owner_id=owner_id, **{**item, "color": key}))
            by_name[name] = key
            used_colors.add(key)
        color_keys[item["color"]] = by_name[name]

    for row, kept in changes:
        db.session.delete(row)
        for start, end in kept:
            db.session.add(Log(owner_id=owner_id, color=row.color, activity=row.activity,
                               timestamp=end, duration=int((end - start).total_seconds())))
    for item in logs:
        db.session.add(Log(owner_id=owner_id, **{**item, "color": color_keys.get(item["color"], item["color"])}))
    db.session.commit()
