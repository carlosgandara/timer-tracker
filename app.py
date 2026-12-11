from flask import Flask, g, render_template, request, jsonify, redirect, url_for, flash, send_file, current_app
from config import Config
from models import (
    db, AccountToken, ColorMap, Countdown, Log, LoginSession, NeonIdentity, PolicyAcceptance,
    TimerSession, TrackerImport, User, next_timer_id,
)
from auth import hash_password, install_auth, password_error, password_matches, signed_out_response, throttle
from activity_icons import EMOJI_ICONS, RABBIT_ICONS, valid_activity_icon
from dashboard_time import dashboard_zone, gap_input_time, local_boundary, to_local, to_utc
from tracker_backup import export_tracker, import_tracker
from profile_import import MAX_IMPORT_BYTES, apply_tracker_import, plan_replacement, read_tracker_upload
import click
from hashlib import sha256
from itsdangerous import BadData, URLSafeTimedSerializer
from pathlib import Path
import sqlite3
from sqlalchemy import inspect, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.schema import CreateTable
from uuid import uuid4
from datetime import UTC, datetime, timedelta
from collections import defaultdict
from io import BytesIO, StringIO
import csv
from urllib.parse import urlsplit

app = Flask(__name__)
app.config.from_object(Config)
app.config["MAX_CONTENT_LENGTH"] = MAX_IMPORT_BYTES + 64 * 1024
for key in ("SECRET_KEY", "JWT_SECRET_KEY"):
    if len((app.config[key] or "").encode()) < 32:
        raise RuntimeError(f"{key} must contain at least 32 bytes.")
base_url = urlsplit(app.config["BASE_URL"])
if not base_url.hostname or base_url.scheme not in {"http", "https"}:
    raise RuntimeError("Set BASE_URL to the app's public URL.")
if app.config["COOKIE_SECURE"] and base_url.scheme != "https":
    raise RuntimeError("Secure cookies require an HTTPS BASE_URL.")
if not app.config["COOKIE_SECURE"] and base_url.hostname not in {"localhost", "127.0.0.1", "::1"}:
    raise RuntimeError("Insecure cookies are supported only for local development.")
app.config.update(SESSION_COOKIE_SECURE=app.config["COOKIE_SECURE"], SESSION_COOKIE_SAMESITE="Lax")

db.init_app(app)
install_auth(app)
app.jinja_env.globals.update(rabbit_icons=RABBIT_ICONS, emoji_icons=EMOJI_ICONS)

with app.app_context():
    require_existing_database = app.config["REQUIRE_EXISTING_DATABASE"]
    if require_existing_database:
        if not app.config["DATABASE_URL"]:
            raise RuntimeError("DATABASE_URL is required when REQUIRE_EXISTING_DATABASE=1.")
        database_url = db.engine.url
        if database_url.get_backend_name() == "sqlite":
            if not database_url.database or not Path(database_url.database).is_file():
                raise RuntimeError("The configured SQLite database file is missing.")
    try:
        inspector = inspect(db.engine)
        existing_tables = set(inspector.get_table_names())
        needs_activity_icon = False
        for table in db.metadata.tables.values():
            if table.name in existing_tables:
                columns = {column["name"] for column in inspector.get_columns(table.name)}
                missing = set(table.columns.keys()) - columns
                if table is ColorMap.__table__ and missing == {"icon"}:
                    needs_activity_icon = True
                elif missing:
                    raise RuntimeError("The database uses a different schema. Import its records into a new account database.")
    except SQLAlchemyError:
        raise RuntimeError("The configured database could not be opened.") from None
    additions = (PolicyAcceptance.__table__, NeonIdentity.__table__)
    core_tables = set(db.metadata.tables) - {table.name for table in additions}
    if not core_tables.issubset(existing_tables):
        if require_existing_database or not app.config["INITIALIZE_DATABASE"] or existing_tables:
            raise RuntimeError("Initialize a new, empty Timer Tracker database before starting.")
        db.create_all()
    elif needs_activity_icon or any(table.name not in existing_tables for table in additions):
        with db.engine.begin() as connection:
            if connection.dialect.name == "postgresql":
                connection.execute(text("SELECT pg_advisory_xact_lock(742037284)"))
            if needs_activity_icon and "icon" not in {column["name"] for column in inspect(connection).get_columns("color_maps")}:
                connection.execute(text("ALTER TABLE color_maps ADD COLUMN icon VARCHAR(24)"))
            for table in additions:
                if table.name not in existing_tables:
                    connection.execute(CreateTable(table, if_not_exists=True))

# ---------- Routes ----------

def owned(model):
    return model.query.filter_by(owner_id=g.user_id)


@app.cli.command("import-tracker")
@click.argument("snapshot", type=click.Path(exists=True, dir_okay=False))
@click.option("--email", required=True, help="Verified destination account.")
def import_tracker_command(snapshot, email):
    try:
        counts = import_tracker(snapshot, email)
    except (OSError, ValueError, SQLAlchemyError) as error:
        db.session.rollback()
        if isinstance(error, SQLAlchemyError):
            raise click.ClickException("Database import failed. No rows were committed.") from None
        raise click.ClickException(str(error)) from None
    click.echo(str(counts) if counts is not None else "This snapshot has already been imported.")


@app.route("/")
def index():
    colors = owned(ColorMap).all()
    return render_template("index.html", colors=colors)


@app.get("/export-database")
def export_database():
    lock_activity_writes()
    data = export_tracker(g.user_id)
    db.session.commit()

    response = send_file(
        BytesIO(data), mimetype="application/vnd.sqlite3",
        as_attachment=True, download_name="colors.db",
    )
    response.headers["Cache-Control"] = "no-store"
    return response

@app.route("/log", methods=["POST"])
def log():
    data = request.get_json()
    color = data.get("color")
    duration = data.get("duration")

    if not color or type(duration) is not int or duration < 0:
        return jsonify({"error": "Missing color or duration"}), 400

    lock_activity_writes()
    end = datetime.utcnow().replace(microsecond=0)
    try:
        start = end - timedelta(seconds=duration)
    except OverflowError:
        return jsonify({"error": "Invalid duration."}), 400
    if overlaps_saved_log(start, end) or overlaps_active_timer(start, end):
        return jsonify({"error": "Another activity already covers this time."}), 409

    color_map = owned(ColorMap).filter_by(color=color).first()
    activity = color_map.activity if color_map else color

    log_entry = Log(owner_id=g.user_id, color=color, activity=activity, duration=duration, timestamp=end)
    db.session.add(log_entry)
    db.session.commit()

    return jsonify({"success": True, "log_id": log_entry.id})


def log_bounds(log):
    end = log.timestamp.replace(microsecond=0)
    return end - timedelta(seconds=max(0, log.duration)), end


@app.get("/profile/time-report")
def time_report():
    zone, zone_label, zone_args = dashboard_zone(request.args.get("tz"), 0)
    today = to_local(datetime.utcnow(), zone).date()
    period = request.args.get("period", "weekly")
    try:
        if period == "custom":
            first = datetime.strptime(request.args.get("start", ""), "%Y-%m-%d").date()
            last = datetime.strptime(request.args.get("end", ""), "%Y-%m-%d").date()
        elif period == "yearly":
            first, last = today.replace(month=1, day=1), today.replace(month=12, day=31)
        elif period == "monthly":
            first = today.replace(day=1)
            last = (first + timedelta(days=32)).replace(day=1) - timedelta(days=1)
        else:
            period = "weekly"
            first = today - timedelta(days=today.weekday())
            last = first + timedelta(days=6)
        if first > last:
            raise ValueError
        start = local_boundary(datetime.combine(first, datetime.min.time()), zone)
        stop = local_boundary(datetime.combine(last + timedelta(days=1), datetime.min.time()), zone)
    except (ValueError, OverflowError):
        return render_template("time_report.html", period="custom", first=request.args.get("start", ""),
                               last=request.args.get("end", ""), zone_label=zone_label, zone_args=zone_args,
                               error="Choose a valid start and end date. The end must be on or after the start."), 400

    totals = defaultdict(int)
    entries = []
    for log in owned(Log).filter(Log.timestamp >= start).order_by(Log.timestamp, Log.id):
        log_start, log_end = log_bounds(log)
        begin, end = max(start, log_start), min(stop, log_end)
        if begin >= end and not (log_start == log_end and start <= log_end < stop):
            continue
        seconds = int((end - begin).total_seconds())
        activity = log.activity or log.color
        entries.append((begin, end, activity, seconds))
        totals[activity] += seconds

    if request.args.get("format") == "csv":
        output = StringIO(newline="")
        writer = csv.writer(output)
        writer.writerow(("Activity", "Start time", "End time", "Duration seconds", "Time zone"))
        for begin, end, activity, seconds in sorted(entries):
            # Spreadsheet apps can interpret activity names as formulas.
            if activity.lstrip().startswith(("=", "+", "-", "@")) or activity.startswith(("\t", "\r", "\n")):
                activity = "'" + activity
            writer.writerow((activity, to_local(begin, zone).isoformat(), to_local(end, zone).isoformat(), seconds, zone_label))
        return send_file(BytesIO(output.getvalue().encode("utf-8-sig")), mimetype="text/csv",
                         as_attachment=True, download_name=f"happi-rabbit-{first}-to-{last}.csv")

    ranked = sorted(totals.items(), key=lambda row: (-row[1], row[0].casefold()))
    total = sum(totals.values())
    palette = ("#78354f", "#236962", "#ba6334", "#62508b", "#396686", "#9b4667", "#707246", "#74655e")
    rows, chart, offset = [], [], 0
    for index, (name, seconds) in enumerate(ranked):
        share = seconds / total * 100 if total else 0
        color = palette[min(index, len(palette) - 1)]
        rows.append((name, seconds, share, color))
        if share and index < len(palette) - 1:
            chart.append((color, share, offset))
            offset += share
    if total and len(rows) >= len(palette):
        chart.append((palette[-1], sum(row[2] for row in rows[len(palette) - 1:]), offset))
    return render_template("time_report.html", period=period, first=first, last=last,
                           zone_label=zone_label, zone_args=zone_args, rows=rows, chart=chart,
                           total=total, count=len(entries))


def lock_activity_writes():
    # Serialize interval checks with writes across requests and workers.
    backend = db.engine.url.get_backend_name()
    if backend == "sqlite":
        db.session.execute(text("BEGIN IMMEDIATE"))
    elif backend == "postgresql":
        db.session.execute(text("LOCK TABLE logs IN SHARE ROW EXCLUSIVE MODE"))


@app.cli.command("close-account")
@click.argument("email")
def close_account(email):
    """Remove an account after the operator verifies its closure request."""
    email = email.strip().lower()
    click.confirm(f"Permanently close the verified account request for {email}?", abort=True)
    lock_activity_writes()
    user = User.query.filter_by(email=email).with_for_update().first()
    if user is None:
        click.echo("No matching account remains in the live database.")
        return
    delete_account_records(user)
    click.echo("Account and associated records removed from the live database.")


def delete_account_records(user):
    for model in (AccountToken, LoginSession, NeonIdentity, PolicyAcceptance):
        model.query.filter_by(user_id=user.id).delete()
    for model in (Log, ColorMap, TimerSession, Countdown, TrackerImport):
        model.query.filter_by(owner_id=user.id).delete()
    db.session.delete(user)
    db.session.commit()


@app.get("/profile")
def profile():
    user = db.session.get(User, g.user_id)
    if user is None:
        return signed_out_response()
    return render_template("profile.html", email=user.email)


def import_confirmation():
    return URLSafeTimedSerializer(current_app.secret_key, salt="tracker-file-import")


def read_import_confirmation():
    token = request.form.get("preview_token", "")
    details = import_confirmation().loads(token, max_age=900)
    if details.get("owner") != g.user_id or details.get("kind") != "preview":
        raise BadData("Wrong import preview")
    return details


def tracker_running():
    return owned(TimerSession).first() is not None or owned(Countdown).first() is not None


@app.route("/profile/import", methods=["GET", "POST"])
def import_profile():
    if request.method == "GET":
        return render_template("profile_import.html")
    try:
        activities, logs, source_running, fingerprint = read_tracker_upload(request.files.get("snapshot"))
    except ValueError as error:
        return jsonify(error=str(error)), 400
    except (sqlite3.Error, OverflowError, TypeError):
        return jsonify(error="The file could not be read as a Happi Rabbit SQLite export."), 400

    confirm = request.form.get("action") == "import"
    try:
        prior = read_import_confirmation() if confirm else None
    except BadData:
        return jsonify(error="This preview expired. Preview the file again."), 409
    zone, zone_label, zone_args = dashboard_zone(
        prior.get("tz") if prior else request.form.get("tz"), prior.get("offset", 0) if prior else 0,
    )
    lock_activity_writes()
    if tracker_running():
        return jsonify(error="Stop and save your running timer before importing."), 409
    snapshot = export_tracker(g.user_id)
    details = {"kind": "preview", "owner": g.user_id, "file": fingerprint,
               "state": sha256(snapshot).hexdigest(), **zone_args}
    if prior is not None and prior != details:
        return jsonify(error="Your file or tracker data changed. Preview the file again."), 409
    try:
        changes, dates = plan_replacement(g.user_id, logs, zone)
    except (OverflowError, ValueError):
        return jsonify(error="A date in the export is outside the supported range."), 400
    if not confirm:
        return jsonify(preview_token=import_confirmation().dumps(details), zone=zone_label,
                       logs=len(logs), activities=len(activities), source_running=source_running,
                       replaced_logs=len(changes), date_count=len(dates), dates=[date.isoformat() for date in dates[:12]])

    if changes:
        try:
            backup = import_confirmation().loads(request.form.get("backup_token", ""), max_age=900)
        except BadData:
            backup = None
        if backup != {**details, "kind": "backup"} or request.form.get("replace_confirmed") != "1":
            return jsonify(error="Download the current backup and confirm replacement first."), 400
    apply_tracker_import(g.user_id, activities, logs, changes)
    flash(f"Imported {len(logs)} time logs.")
    return jsonify(location=url_for("profile"))


@app.post("/profile/import/backup")
def import_profile_backup():
    try:
        details = read_import_confirmation()
    except BadData:
        return jsonify(error="This preview expired. Preview the file again."), 409
    lock_activity_writes()
    snapshot = export_tracker(g.user_id)
    if sha256(snapshot).hexdigest() != details["state"]:
        return jsonify(error="Your tracker data changed. Preview the file again."), 409
    db.session.commit()
    response = send_file(BytesIO(snapshot), mimetype="application/vnd.sqlite3",
                         as_attachment=True, download_name="happi-rabbit-before-import.db")
    response.headers["X-Import-Backup"] = import_confirmation().dumps({**details, "kind": "backup"})
    return response


@app.route("/profile/password", methods=["GET", "POST"])
def change_password():
    if request.method == "GET":
        return render_template("profile_security.html", deleting=False)
    throttle()
    if db.engine.dialect.name == "sqlite":
        db.session.execute(text("BEGIN IMMEDIATE"))
    user = User.query.filter_by(id=g.user_id).with_for_update().first()
    if not password_matches(user, request.form.get("current_password", "")):
        return render_template("profile_security.html", deleting=False, error="The current password is incorrect."), 400
    password = request.form.get("new_password", "")
    error = password_error(password)
    if password != request.form.get("confirm_password", ""):
        error = "The new passwords do not match."
    if error:
        return render_template("profile_security.html", deleting=False, error=error), 400
    user.password_hash = hash_password(password)
    LoginSession.query.filter(LoginSession.user_id == user.id, LoginSession.id != g.login_id).delete()
    AccountToken.query.filter_by(user_id=user.id, purpose="reset").delete()
    db.session.commit()
    flash("Password changed. Other devices have been signed out.")
    return redirect(url_for("profile"), code=303)


@app.route("/profile/delete", methods=["GET", "POST"])
def delete_profile():
    if request.method == "GET":
        return render_template("profile_security.html", deleting=True)
    throttle()
    if request.form.get("confirm_delete") != "1":
        return render_template("profile_security.html", deleting=True, error="Confirm that you want to permanently delete your account."), 400
    lock_activity_writes()
    user = User.query.filter_by(id=g.user_id).with_for_update().first()
    if not password_matches(user, request.form.get("current_password", "")):
        return render_template("profile_security.html", deleting=True, error="The current password is incorrect."), 400
    delete_account_records(user)
    return signed_out_response()


def overlaps_saved_log(start, end, owner_id=None):
    if start >= end:
        return False
    logs = Log.query.filter(Log.owner_id == (owner_id if owner_id is not None else g.user_id),
                            Log.timestamp > start, Log.duration > 0)
    return any(
        log_start < end and log_end > start
        for log_start, log_end in map(log_bounds, logs)
    )


def overlaps_active_timer(start, end):
    stopwatch = owned(TimerSession).first()
    countdown = owned(Countdown).first()
    return bool(
        (stopwatch and end > stopwatch.start_time.replace(microsecond=0))
        or (countdown and start < countdown.end_time.replace(microsecond=0)
            and end > countdown.start_time.replace(microsecond=0))
    )


def available_gaps(day_start, day_end, logs, now):
    end_of_day = min(day_end, now.replace(second=0, microsecond=0))
    cursor = day_start
    gaps = []
    for log in logs:
        if log["duration"] <= 0:
            continue
        start = min(log["timestamp"].replace(second=0), end_of_day)
        if start - cursor >= timedelta(minutes=1):
            gaps.append((cursor, start))
        occupied_until = log["timestamp"] + timedelta(seconds=log["duration"])
        next_minute = (occupied_until + timedelta(seconds=59)).replace(second=0)
        cursor = max(cursor, next_minute)
    if end_of_day - cursor >= timedelta(minutes=1):
        gaps.append((cursor, end_of_day))
    return gaps


@app.route("/dashboard")
def dashboard():
    if "offset" not in request.args and "tz" not in request.args:
        return render_template("dashboard.html", awaiting_timezone=True)
    zone, zone_label, zone_args = dashboard_zone(request.args.get("tz"), request.args.get("offset", 0, type=int))
    week_param = request.args.get("week")
    year_param = request.args.get("year")

    now_utc = datetime.utcnow()
    now_local = to_local(now_utc, zone)
    current_year, current_week, _ = now_local.isocalendar()

    try:
        selected_week = int(week_param) if week_param else current_week
        selected_year = int(year_param) if year_param else current_year
        monday_local = datetime.fromisocalendar(selected_year, selected_week, 1)
        monday_utc = local_boundary(monday_local, zone)
        local_boundary(monday_local + timedelta(days=7), zone)
    except (ValueError, OverflowError):
        selected_year, selected_week = current_year, current_week
        monday_local = datetime.fromisocalendar(selected_year, selected_week, 1)
        monday_utc = local_boundary(monday_local, zone)

    # Logs can end after this week and still contribute time to it.
    logs = owned(Log).filter(Log.timestamp >= monday_utc).order_by(Log.timestamp.asc()).all()

    days_data = {}
    for i in range(7):
        day = monday_local + timedelta(days=i)
        day_str = day.strftime("%Y-%m-%d")
        day_start = local_boundary(day, zone)
        day_end = local_boundary(day + timedelta(days=1), zone)
        show_zone = to_local(day_start, zone).utcoffset() != to_local(day_end, zone).utcoffset()
        days_data[day_str] = {
            "date": day.strftime("%A, %B %d"),
            "start": day_start,
            "end": day_end,
            "time_format": "%I:%M %p %Z" if show_zone else "%I:%M %p",
            "logs": []
        }

    summary = defaultdict(int)
    color_maps = {color_map.color: color_map for color_map in owned(ColorMap).all()}
    for log in logs:
        start_utc, end_utc = log_bounds(log)
        color_map = color_maps.get(log.color)
        for day in days_data.values():
            segment_start, segment_end = max(start_utc, day["start"]), min(end_utc, day["end"])
            if log.duration <= 0 and day["start"] <= end_utc < day["end"]:
                segment_start = segment_end = end_utc
            elif segment_start >= segment_end:
                continue
            seconds = int((segment_end - segment_start).total_seconds())
            day["logs"].append({
                "id": log.id,
                "timestamp": segment_start,
                "time": to_local(segment_start, zone).strftime(day["time_format"]),
                "end_time": to_local(segment_end, zone).strftime(day["time_format"]),
                "hex_code": color_map.hex_code if color_map else "#cccccc",
                "icon": color_map.icon if color_map else None,
                "activity": log.activity or log.color,
                "duration": seconds,
                "duration_min": round(seconds / 60, 1),
            })
            summary[log.color] += seconds

    for day in days_data.values():
        day["logs"].sort(key=lambda log: log["timestamp"])
        total_minutes = sum(log["duration"] for log in day["logs"]) / 60
        day["total"] = round(total_minutes, 1)
        day["total_hours"], day["remaining_minutes"] = divmod(round(total_minutes), 60)
        day["gaps"] = [
            {
                "value": f"{start.replace(tzinfo=UTC).isoformat()}/{end.replace(tzinfo=UTC).isoformat()}",
                "start": to_local(start, zone),
                "end": to_local(end, zone),
            }
            for start, end in available_gaps(day["start"], day["end"], day["logs"], now_utc)
        ]

    summary_list = []
    total_seconds = sum(summary.values())
    for color, seconds in sorted(summary.items(), key=lambda x: x[1], reverse=True):
        color_map = color_maps.get(color)
        activity = color_map.activity if color_map else color
        hex_code = color_map.hex_code if color_map else color

        minutes = round(seconds / 60)
        hours = round(minutes / 60, 1)
        display = f"{hours}h" if hours >= 1 else f"{minutes}m"
        percentage = round((seconds / total_seconds) * 100) if total_seconds > 0 else 0
        summary_list.append({
            "color": color,
            "activity": activity,
            "hex_code": hex_code,
            "display": display,
            "percentage": percentage,
            "minutes": minutes,
        })

    total_hours = round(total_seconds / 3600, 1) if total_seconds > 0 else 0
    years = list(range(selected_year - 2, selected_year + 3))

    return render_template(
        "dashboard.html",
        days=days_data,
        activities=sorted(color_maps.values(), key=lambda item: item.activity.casefold()),
        gap_error=request.args.get("gap_error") == "1",
        summary=summary_list,
        total_hours=total_hours,
        selected_week=selected_week,
        selected_year=selected_year,
        years=years,
        zone_label=zone_label,
        zone_args=zone_args,
    )

@app.post("/dashboard/logs/add")
def add_dashboard_log():
    zone, _, zone_args = dashboard_zone(request.args.get("tz"), request.args.get("offset", 0, type=int))
    try:
        date = datetime.fromisoformat(request.form["date"])
        day = datetime.combine(date.date(), datetime.min.time())
        start_text, end_text = request.form["gap"].split("/")
        gap_start, gap_end = map(datetime.fromisoformat, (start_text, end_text))
        gap_start = to_utc(gap_start) if gap_start.tzinfo else local_boundary(gap_start, zone)
        gap_end = to_utc(gap_end) if gap_end.tzinfo else local_boundary(gap_end, zone)
        start = datetime.strptime(request.form["start_time"], "%H:%M").time()
        end = datetime.strptime(request.form["end_time"], "%H:%M").time()
        if not local_boundary(day, zone) <= gap_start < gap_end <= local_boundary(day + timedelta(days=1), zone):
            raise ValueError
        gap = (gap_start, gap_end)
        start_utc = gap_input_time(day, start, zone, gap)
        end_utc = gap_input_time(day, end, zone, gap, end=True)
        if end_utc > datetime.utcnow() or end_utc - start_utc < timedelta(minutes=1):
            raise ValueError
    except (KeyError, ValueError, TypeError, OverflowError):
        return redirect(url_for("dashboard", gap_error=1, **zone_args), code=303)

    year, week, _ = day.isocalendar()
    target = {"year": year, "week": week, **zone_args}
    lock_activity_writes()
    activity = owned(ColorMap).filter_by(color=request.form.get("color")).first()
    if not activity or overlaps_saved_log(start_utc, end_utc) or overlaps_active_timer(start_utc, end_utc):
        return redirect(url_for("dashboard", **target, gap_error=1), code=303)

    db.session.add(Log(
        owner_id=g.user_id,
        color=activity.color,
        activity=activity.activity,
        duration=int((end_utc - start_utc).total_seconds()),
        timestamp=end_utc,
    ))
    db.session.commit()
    return redirect(url_for("dashboard", **target), code=303)


@app.post("/dashboard/logs/<int:log_id>/delete")
def delete_dashboard_log(log_id):
    lock_activity_writes()
    owned(Log).filter_by(id=log_id).delete()
    db.session.commit()
    _, _, zone_args = dashboard_zone(request.args.get("tz"), request.args.get("offset", 0, type=int))
    return redirect(url_for(
        "dashboard",
        week=request.args.get("week", type=int),
        year=request.args.get("year", type=int),
        **zone_args,
    ), code=303)


@app.route("/settings", methods=["GET", "POST"])
def settings():
    if request.method == "POST":
        lock_activity_writes()
        action = request.form.get("action")
        icon = request.form.get("icon") or None
        if action in {"add", "edit"} and not valid_activity_icon(icon):
            flash("Choose an icon from the list.", "error")
            return redirect(url_for("settings"))
        
        if action == "add":
            color = request.form.get("color")
            hex_code = request.form.get("hex_code")
            activity = request.form.get("activity")
            is_gradient = request.form.get("is_gradient") == "on"
            
            if color and hex_code and activity:
                existing_activity = owned(ColorMap).filter_by(activity=activity).first()
                if existing_activity:
                    flash(f'❌ "{activity}" already exists. Please choose a different name.', "error")
                    return redirect(url_for("settings"))
                
                existing_color = owned(ColorMap).filter_by(color=color).first()
                if not existing_color:
                    new_color = ColorMap(
                        owner_id=g.user_id,
                        color=color,
                        hex_code=hex_code,
                        activity=activity,
                        is_gradient=is_gradient,
                        icon=icon,
                    )
                    db.session.add(new_color)
                    db.session.commit()
                    flash(f'✅ "{activity}" added successfully!', "success")
                else:
                    flash(f'❌ Color "{color}" already exists. Please choose a different name.', "error")
        
        elif action == "edit":
            color_id = request.form.get("color_id")
            activity = request.form.get("activity")
            hex_code = request.form.get("hex_code")
            is_gradient = request.form.get("is_gradient") == "on"
            
            color_map = owned(ColorMap).filter_by(id=color_id).first()
            if color_map:
                existing = owned(ColorMap).filter(
                    ColorMap.activity == activity,
                    ColorMap.id != color_id
                ).first()
                if existing:
                    flash(f'❌ "{activity}" already exists. Please choose a different name.', "error")
                    return redirect(url_for("settings"))
                
                color_map.activity = activity
                color_map.hex_code = hex_code
                color_map.is_gradient = is_gradient
                if "icon" in request.form:
                    color_map.icon = icon
                db.session.commit()
                flash(f'✅ "{activity}" updated successfully!', "success")
        
        elif action == "delete":
            color_id = request.form.get("color_id")
            color_map = owned(ColorMap).filter_by(id=color_id).first()
            if color_map:
                activity_name = color_map.activity
                db.session.delete(color_map)
                db.session.commit()
                flash(f'✅ "{activity_name}" deleted successfully.', "success")
        
        return redirect(url_for("settings"))
    
    colors = owned(ColorMap).order_by(ColorMap.id).all()
    return render_template("settings.html", colors=colors)

@app.route("/api/logs/<date>")
def get_logs_by_date(date):
    try:
        target_date = datetime.strptime(date, "%Y-%m-%d").date()
        next_day = target_date + timedelta(days=1)
        logs = owned(Log).filter(
            Log.timestamp >= target_date,
            Log.timestamp < next_day
        ).order_by(Log.timestamp.asc()).all()
        data = []
        for log in logs:
            data.append({
                "time": log.timestamp.strftime("%I:%M %p"),
                "color": log.color,
                "activity": log.activity,
                "duration_min": round(log.duration / 60, 1),
                "duration_seconds": log.duration,
            })
        return jsonify(data)
    except ValueError:
        return jsonify({"error": "Invalid date format"}), 400

# ========== PERSISTENT TIMER ROUTES ==========

def finish_countdown(countdown, now):
    start = countdown.start_time.replace(microsecond=0)
    end = min(now, countdown.end_time).replace(microsecond=0)
    if overlaps_saved_log(start, end, countdown.owner_id):
        return False
    log_entry = Log(
        owner_id=countdown.owner_id,
        color=countdown.color, activity=countdown.activity,
        duration=max(0, int((end - start).total_seconds())), timestamp=end,
    )
    db.session.add(log_entry)
    db.session.delete(countdown)
    return log_entry


@app.before_request
def save_expired_countdown():
    if request.endpoint in {"index", "dashboard", "active_timer", "get_logs_by_date"}:
        now = datetime.utcnow()
        expired = owned(Countdown).filter(Countdown.end_time <= now)
        if expired.first():
            db.session.rollback()
            lock_activity_writes()
            countdown = expired.first()
            if countdown and finish_countdown(countdown, now):
                db.session.commit()
            else:
                db.session.rollback()


def countdown_status(countdown):
    return {
        "active": True,
        "token": countdown.token,
        "color": countdown.color,
        "activity": countdown.activity,
        "duration_seconds": (countdown.end_time - countdown.start_time).total_seconds(),
        "remaining_seconds": max(0, (countdown.end_time - datetime.utcnow()).total_seconds()),
    }


@app.route("/start", methods=["POST"])
def start_timer():
    """Start a timer session – saves to database."""
    data = request.get_json()
    color = data.get("color")
    
    if not color:
        return jsonify({"error": "Missing color"}), 400

    lock_activity_writes()
    now = datetime.utcnow()
    countdown = owned(Countdown).first()
    if countdown:
        if countdown.end_time > now or not finish_countdown(countdown, now):
            return jsonify({"error": "A countdown is already running or waiting to be saved."}), 409
        db.session.flush()
    if owned(TimerSession).first():
        return jsonify({"error": "A stopwatch is already running."}), 409
    
    color_map = owned(ColorMap).filter_by(color=color).first()
    if not color_map:
        return jsonify({"error": "Choose one of your saved activities."}), 400
    activity = color_map.activity

    if "minutes" in data:
        minutes = data["minutes"]
        if type(minutes) is not int or not 1 <= minutes <= 60 or not color_map:
            return jsonify({"error": "Choose an activity and a duration from 1 to 60 minutes."}), 400
        countdown = Countdown(
            id=next_timer_id(Countdown), owner_id=g.user_id, token=uuid4().hex, color=color, activity=activity,
            start_time=now, end_time=now + timedelta(minutes=minutes),
        )
        db.session.add(countdown)
        db.session.commit()
        return jsonify(countdown_status(countdown))

    # Create new session
    session = TimerSession(id=next_timer_id(TimerSession), owner_id=g.user_id, color=color, activity=activity)
    db.session.add(session)
    db.session.commit()

    return jsonify({
        "success": True,
        "start_time": session.start_time.isoformat(),
        "color": session.color,
        "activity": session.activity
    })

@app.route("/stop", methods=["POST"])
def stop_timer():
    """Stop the timer – saves the log and deletes the session."""
    data = request.get_json()
    lock_activity_writes()
    if "token" in data:
        token = data["token"]
        if not isinstance(token, str) or len(token) != 32:
            return jsonify({"error": "Invalid countdown token."}), 400
        countdown = owned(Countdown).filter_by(token=token).first()
        if countdown:
            log_entry = finish_countdown(countdown, datetime.utcnow())
            if not log_entry:
                return jsonify({"error": "Another activity already covers this time."}), 409
            db.session.commit()
            return jsonify(success=True, duration_seconds=log_entry.duration)
        return jsonify({"success": True})

    color = data.get("color")
    session = owned(TimerSession).first()
    if not session or session.color != color or (
        "start_time" in data and data["start_time"] != session.start_time.isoformat()
    ):
        return jsonify({"error": "This stopwatch is no longer active."}), 409
    start = session.start_time.replace(microsecond=0)
    end = datetime.utcnow().replace(microsecond=0)
    if overlaps_saved_log(start, end):
        return jsonify({"error": "Another activity already covers this time."}), 409
    log_entry = Log(
        owner_id=g.user_id, color=session.color, activity=session.activity, timestamp=end,
        duration=max(0, int((end - start).total_seconds())),
    )
    db.session.add(log_entry)
    db.session.delete(session)
    db.session.commit()

    return jsonify(success=True, log_id=log_entry.id, duration_seconds=log_entry.duration)

@app.route("/active-timer")
def active_timer():
    """Check if there's an active timer session."""
    countdown = owned(Countdown).first()
    if countdown:
        return jsonify(countdown_status(countdown))
    session = owned(TimerSession).first()
    if session:
        elapsed = (datetime.utcnow() - session.start_time).total_seconds()
        return jsonify({
            "active": True,
            "color": session.color,
            "activity": session.activity,
            "start_time": session.start_time.isoformat(),
            "elapsed_seconds": elapsed
        })
    return jsonify({"active": False})

if __name__ == "__main__":
    app.run()
