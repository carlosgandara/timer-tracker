"""Integration tests. PostgreSQL requires a new, empty loopback test database."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta
import json
from io import BytesIO
import os
from pathlib import Path
import sqlite3
import tempfile
from threading import Barrier
import unittest
from unittest.mock import patch

from sqlalchemy import create_engine, inspect
from sqlalchemy.engine import make_url


test_directory = tempfile.TemporaryDirectory()
test_url = os.getenv("TIMER_TRACKER_TEST_DATABASE_URL")
if test_url:
    url = make_url(test_url)
    if (url.get_backend_name() != "postgresql" or url.host not in {"localhost", "127.0.0.1", "::1"}
            or not (url.database or "").startswith("timer_tracker_test")):
        raise RuntimeError("Use a disposable loopback PostgreSQL database named timer_tracker_test*.")
    engine = create_engine(test_url)
    try:
        if inspect(engine).get_table_names():
            raise RuntimeError("The PostgreSQL test database must be empty.")
    finally:
        engine.dispose()
else:
    test_url = "sqlite:///" + (Path(test_directory.name) / "test.db").as_posix()

os.environ.update({
    "DATABASE_URL": test_url, "INITIALIZE_DATABASE": "1", "REQUIRE_EXISTING_DATABASE": "0",
    "SECRET_KEY": "test-session-secret-for-local-tests-only",
    "JWT_SECRET_KEY": "test-jwt-secret-for-local-tests-only",
    "BASE_URL": "http://127.0.0.1:5000", "COOKIE_SECURE": "0",
})

from app import app
from auth import digest, PRIVACY_VERSION, TERMS_VERSION
from dashboard_time import dashboard_zone, gap_input_time
from models import AccountToken, AuthAttempt, ColorMap, Countdown, Log, PolicyAcceptance, User, db


POLICY_FIELDS = {"terms_version": TERMS_VERSION, "privacy_version": PRIVACY_VERSION,
                 "age_confirmed": "1", "policy_agreed": "1"}


def submit(client, path, data=None, *, as_json=False):
    with client.session_transaction() as session:
        csrf = session["csrf_token"]
    payload = {"json": data or {}} if as_json else {"data": data or {}}
    return client.post(path, headers={"X-CSRF-Token": csrf}, **payload)


class AccountWorkflowTest(unittest.TestCase):
    def test_activity_icons_can_be_saved_exported_and_removed(self):
        client = app.test_client()
        self.register(client, "icon-workflow@example.test")
        self.assertEqual(submit(client, "/settings", {"action": "add", "color": "drive", "activity": "Drive",
                                                      "hex_code": "#4579bc", "icon": "drive"}).status_code, 302)
        self.assertIn(b"activity-rabbits.svg#drive", client.get("/").data)
        self.assertEqual(submit(client, "/log", {"color": "drive", "duration": 30}, as_json=True).status_code, 200)
        self.assertIn(b"activity-rabbits.svg#drive", client.get("/dashboard?offset=0").data)
        with app.app_context():
            owner = User.query.filter_by(email="icon-workflow@example.test").one()
            color_id = ColorMap.query.filter_by(owner_id=owner.id, color="drive").one().id
        edit = {"action": "edit", "color_id": color_id, "activity": "Drive", "hex_code": "#4579bc"}
        submit(client, "/settings", {**edit, "icon": "🚗"})
        with closing(sqlite3.connect(":memory:")) as snapshot:
            snapshot.deserialize(client.get("/export-database").data)
            self.assertEqual(snapshot.execute("SELECT icon FROM color_maps WHERE color='drive'").fetchone(), ("🚗",))
        submit(client, "/settings", {**edit, "icon": ""})
        self.assertNotIn(b"activity-rabbits.svg#drive", client.get("/").data)
        journal = client.get("/dashboard?offset=0").data
        self.assertNotIn(b"activity-rabbits.svg#drive", journal)
        self.assertIn(b'<span class="log-dot"', journal)

    def test_email_registration_and_login_workflow(self):
        client = app.test_client()
        email = "email-workflow@example.test"
        self.register(client, email)
        self.assertIn(email.encode(), client.get("/profile").data)
        self.assertEqual(submit(client, "/logout").status_code, 303)
        self.assertTrue(client.get("/profile").location.endswith("/login"))

    def test_neon_login_requires_verified_token_and_explicit_profile_link(self):
        import jwt
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from types import SimpleNamespace

        tracker, visitor = app.test_client(), app.test_client()
        email = "neon-link@example.test"
        self.register(tracker, email)
        self.assertEqual(submit(tracker, "/log", {"color": "blue", "duration": 60}, as_json=True).status_code, 200)
        key = Ed25519PrivateKey.generate()
        now = datetime.now().timestamp()
        issuer = "https://neon-auth.example.test"
        claims = dict(iss=issuer, aud=issuer, sub="test-neon-subject", exp=now + 600, iat=now,
                      email=email, emailVerified=True, role="authenticated")

        def signed(**changes):
            return jwt.encode({**claims, **changes}, key, algorithm="EdDSA")

        with patch.dict(app.config, {"NEON_AUTH_LINKING": True, "NEON_AUTH_BASE_URL": issuer + "/auth"}), \
                patch("auth.neon_public_keys") as keys:
            keys.return_value.get_signing_key_from_jwt.return_value = SimpleNamespace(key=key.public_key())
            visitor.get("/login")
            self.assertEqual(submit(visitor, "/neon-account/signup", {"token": signed()}, as_json=True).status_code, 400)
            self.assertEqual(submit(visitor, "/neon-account/signup", {"token": signed(), **POLICY_FIELDS}, as_json=True).status_code, 409)
            self.assertEqual(submit(visitor, "/neon-account/signin", {"token": signed()}, as_json=True).status_code, 403)
            self.assertEqual(submit(tracker, "/neon-account/link", {"token": signed(emailVerified=False)}, as_json=True).status_code, 401)
            self.assertEqual(submit(tracker, "/neon-account/link", {"token": signed(email="other@example.test")}, as_json=True).status_code, 403)
            self.assertEqual(submit(tracker, "/neon-account/link", {"token": signed(aud="https://wrong.example.test")}, as_json=True).status_code, 401)
            self.assertEqual(submit(tracker, "/neon-account/link", {"token": signed()}, as_json=True).status_code, 200)
            self.assertEqual(submit(tracker, "/neon-account/link", {"token": signed(sub="different")}, as_json=True).status_code, 409)
            self.assertEqual(submit(visitor, "/neon-account/signin", {"token": signed()}, as_json=True).status_code, 200)
            self.assertIn(email.encode(), visitor.get("/profile").data)
            with closing(sqlite3.connect(":memory:")) as snapshot:
                snapshot.deserialize(visitor.get("/export-database").data)
                self.assertEqual(snapshot.execute("SELECT activity, duration FROM logs").fetchall(), [("Work", 60)])
            newcomer = app.test_client()
            self.assertIn(b'google-signup-recovery', newcomer.get("/neon-account/signin").data)
            self.assertEqual(newcomer.get("/neon-account/signup").status_code, 200)
            new_email = "google-new@example.test"
            new_token = signed(sub="new-google-id", email=new_email)
            missing = submit(newcomer, "/neon-account/signin", {"token": new_token}, as_json=True)
            self.assertEqual(missing.json["code"], "google_signup_available")
            self.assertEqual(submit(newcomer, "/neon-account/signup", {"token": new_token, **POLICY_FIELDS}, as_json=True).status_code, 400)
            new_password = "Happi123!"
            self.assertEqual(submit(newcomer, "/neon-account/signup", {"token": new_token, "password": new_password, **POLICY_FIELDS}, as_json=True).status_code, 200)
            self.assertIn(new_email.encode(), newcomer.get("/profile").data)
            with app.app_context():
                created = User.query.filter_by(email=new_email).one()
                self.assertEqual(ColorMap.query.filter_by(owner_id=created.id).count(), 8)
                self.assertEqual(Log.query.filter_by(owner_id=created.id).count(), 0)
                self.assertTrue(PolicyAcceptance.query.filter_by(user_id=created.id).first())
            self.sign_in(app.test_client(), new_email, new_password)

    def test_time_report_exports_only_the_accounts_selected_local_dates(self):
        first, second = app.test_client(), app.test_client()
        self.register(first, "report-first@example.test")
        self.register(second, "report-second@example.test")
        with app.app_context():
            owner = User.query.filter_by(email="report-first@example.test").one()
            other = User.query.filter_by(email="report-second@example.test").one()
            db.session.add_all([
                Log(owner_id=owner.id, color="blue", activity="=Plan", duration=7200, timestamp=datetime(2026, 3, 8, 9)),
                Log(owner_id=other.id, color="red", activity="Private activity", duration=600, timestamp=datetime(2026, 3, 8, 9)),
            ])
            db.session.commit()
        path = "/profile/time-report?period=custom&start=2026-03-08&end=2026-03-08&tz=America/Los_Angeles"
        csv_response = first.get(path + "&format=csv")
        self.assertEqual(csv_response.status_code, 200)
        self.assertIn(b"'=Plan,2026-03-08T00:00:00-08:00,2026-03-08T01:00:00-08:00,3600", csv_response.data)
        self.assertNotIn(b"Private activity", csv_response.data)
        page = first.get(path)
        self.assertIn(b"report-chart", page.data)
        self.assertIn(b"1h 0m 0s", page.data)
        self.assertNotIn(b"Private activity", page.data)
        self.assertEqual(first.get(path.replace("end=2026-03-08", "end=2026-03-07")).status_code, 400)

    def setUp(self):
        with app.app_context():
            AuthAttempt.query.delete()
            db.session.commit()

    def sign_in(self, client, email, password="Password123!"):
        client.get("/login")
        self.assertEqual(submit(client, "/login", {"email": email, "password": password}).status_code, 303)
        self.assertEqual(client.get("/").status_code, 200)

    def register(self, client, email):
        client.get("/register")
        with patch("auth.send_email") as email_service:
            payload = {"email": email, "password": "Password123!", **POLICY_FIELDS}
            self.assertEqual(submit(client, "/register", payload).status_code, 200)
            raw = email_service.call_args.args[-1]
        self.assertEqual(submit(client, "/login", payload).status_code, 401)
        with app.app_context():
            user = User.query.filter_by(email=email).one()
            db.session.add(AccountToken(
                digest=digest("expired-verification"), user_id=user.id, purpose="verify",
                expires_at=datetime.utcnow() - timedelta(seconds=1),
            ))
            db.session.commit()
        self.assertEqual(submit(client, "/verify-email?token=expired-verification").status_code, 400)
        with app.app_context():
            db.session.delete(db.session.get(AccountToken, digest("expired-verification")))
            db.session.commit()
        link = "/verify-email?token=" + raw
        self.assertEqual(client.get(link).status_code, 200)
        self.assertEqual(submit(client, link).status_code, 200)
        self.assertEqual(submit(client, link).status_code, 400)
        self.sign_in(client, email)

    def test_policy_confirmation_is_required_and_versioned(self):
        client = app.test_client()
        for path in ("/terms", "/privacy", "/register"):
            self.assertEqual(client.get(path).status_code, 200)
        for path in ("/login", "/register"):
            page = client.get(path).data
            self.assertIn(b'href="/terms"', page)
            self.assertIn(b'href="/privacy"', page)
        payload = {"email": "policy@example.test", "password": "Password123!", **POLICY_FIELDS}
        with patch("auth.send_email") as email_service:
            for field in ("age_confirmed", "policy_agreed", "terms_version", "privacy_version"):
                denied = submit(client, "/register", {**payload, field: ""})
                self.assertEqual(denied.status_code, 400)
            email_service.assert_not_called()
        with app.app_context():
            self.assertIsNone(User.query.filter_by(email=payload["email"]).first())
        self.register(client, payload["email"])
        with app.app_context():
            user = User.query.filter_by(email=payload["email"]).one()
            user_id = user.id
            acceptance = db.session.get(PolicyAcceptance, (user_id, TERMS_VERSION, PRIVACY_VERSION))
            self.assertIsNotNone(acceptance.accepted_at)
            db.session.delete(acceptance)
            db.session.commit()
        self.assertTrue(client.get("/").location.endswith("/accept-policies"))
        self.assertEqual(client.get("/active-timer").status_code, 403)
        self.assertEqual(client.get("/accept-policies").status_code, 200)
        self.assertEqual(submit(client, "/accept-policies", {**POLICY_FIELDS, "age_confirmed": ""}).status_code, 400)
        self.assertEqual(submit(client, "/accept-policies", POLICY_FIELDS).status_code, 303)
        home = client.get("/")
        self.assertEqual(home.status_code, 200)
        self.assertNotIn(b'href="/terms"', home.data)
        self.assertNotIn(b'href="/privacy"', home.data)
        runner = app.test_cli_runner()
        cancelled = runner.invoke(args=["close-account", payload["email"]], input="n\n")
        self.assertNotEqual(cancelled.exit_code, 0)
        self.assertEqual(client.get("/").status_code, 200)
        closed = runner.invoke(args=["close-account", payload["email"]], input="y\n")
        self.assertEqual(closed.exit_code, 0, closed.output)
        with app.app_context():
            self.assertIsNone(db.session.get(User, user_id))
            self.assertIsNone(db.session.get(PolicyAcceptance, (user_id, TERMS_VERSION, PRIVACY_VERSION)))
        self.assertTrue(client.get("/").location.endswith("/login"))

    def test_verification_email_has_button_and_one_hour_expiry(self):
        email = "verification@example.test"
        client = app.test_client()
        client.get("/register")
        with patch.dict(app.config, {"BREVO_API_KEY": "test-key", "EMAIL_FROM": "sender@example.test"}):
            with patch("auth.urlopen") as delivery:
                response = submit(client, "/register", {"email": email, "password": "Password123!", **POLICY_FIELDS})
        self.assertIn(b"The link works for 1 hour", response.data)
        payload = json.loads(delivery.call_args.args[0].data)
        self.assertIn("Verify my email</a>", payload["htmlContent"])
        self.assertIn("/verify-email?token=", payload["htmlContent"])
        self.assertIn("/verify-email?token=", payload["textContent"])
        with app.app_context():
            user_id = User.query.filter_by(email=email).one().id
            remaining = AccountToken.query.filter_by(user_id=user_id, purpose="verify").one().expires_at - datetime.utcnow()
            self.assertGreater(remaining, timedelta(minutes=59))
            self.assertLessEqual(remaining, timedelta(hours=1))

    def test_dashboard_named_zones_keep_elapsed_time_across_clock_changes(self):
        client = app.test_client()
        email = "timezone@example.test"
        self.register(client, email)
        spring = datetime(2026, 3, 8, 10, 30)
        fall = datetime(2026, 11, 1, 9, 30)
        midnight = datetime(2026, 3, 7, 8, 30)
        with app.app_context():
            owner_id = User.query.filter_by(email=email).one().id
            db.session.add_all(Log(owner_id=owner_id, color="blue", activity="Work", duration=3600, timestamp=end)
                               for end in (spring, fall, midnight))
            db.session.commit()

        week = spring.isocalendar().week
        pacific = client.get(f"/dashboard?year=2026&week={week}&tz=America/Los_Angeles").data
        eastern = client.get(f"/dashboard?year=2026&week={week}&tz=America/New_York").data
        fallback = client.get(f"/dashboard?year=2026&week={week}&offset=480").data
        self.assertIn(b"America/Los_Angeles", pacific)
        self.assertIn(b"01:30 AM PST", pacific)
        self.assertIn(b"03:30 AM PDT", pacific)
        self.assertEqual(pacific.count(b">30.0m</span>"), 2)
        self.assertEqual(pacific.count(b">60.0m</span>"), 1)
        self.assertIn(b"America/New_York", eastern)
        self.assertEqual(eastern.count(b">60.0m</span>"), 2)
        self.assertIn(b"02:30 AM", fallback)
        autumn = client.get(f"/dashboard?year=2026&week={fall.isocalendar().week}&tz=America/Los_Angeles").data
        self.assertIn(b"01:30 AM PDT", autumn)
        self.assertIn(b"01:30 AM PST", autumn)
        self.assertIn(b">60.0m</span>", autumn)

        zone, _, _ = dashboard_zone("America/Los_Angeles", 0)
        day = datetime(2026, 3, 8)
        gap = (datetime(2026, 3, 8, 8), datetime(2026, 3, 9, 7))
        with self.assertRaises(ValueError):
            gap_input_time(day, datetime.strptime("02:30", "%H:%M").time(), zone, gap)
        self.assertEqual(gap_input_time(day, datetime.min.time(), zone, gap, end=True), gap[1])
        response = submit(client, "/dashboard/logs/add?tz=America/Los_Angeles", {
            "date": "2026-03-08", "gap": "2026-03-08T11:00:00+00:00/2026-03-09T07:00:00+00:00",
            "start_time": "04:00", "end_time": "04:30", "color": "red",
        })
        self.assertIn("tz=America/Los_Angeles", response.location)
        self.assertNotIn("gap_error", response.location)
        with app.app_context():
            log = Log.query.filter_by(owner_id=owner_id, color="red").one()
            self.assertEqual(log.timestamp, datetime(2026, 3, 8, 11, 30))
            self.assertEqual(log.duration, 1800)

    def test_profile_password_and_account_deletion(self):
        client, other, anonymous = [app.test_client() for _ in range(3)]
        email = "profile@example.test"
        previous_password = "Password123!"
        new_password = "Changed456!"
        self.assertTrue(anonymous.get("/profile").location.endswith("/login"))
        self.register(client, email)
        self.sign_in(other, email)
        self.assertIn(email.encode(), client.get("/profile").data)
        self.assertEqual(client.get("/profile/password").status_code, 200)
        update = {"current_password": previous_password, "new_password": new_password,
                  "confirm_password": new_password}
        self.assertEqual(submit(client, "/profile/password", {**update, "current_password": "wrong"}).status_code, 400)
        self.assertEqual(submit(client, "/profile/password", {**update, "confirm_password": "wrong"}).status_code, 400)
        with patch("auth.send_email") as mail:
            self.assertEqual(submit(client, "/profile/password", update).status_code, 303)
            mail.assert_not_called()
        self.assertEqual(client.get("/profile").status_code, 200)
        self.assertTrue(other.get("/profile").location.endswith("/login"))
        other.get("/login")
        self.assertEqual(submit(other, "/login", {"email": email, "password": previous_password}).status_code, 401)
        self.sign_in(other, email, new_password)
        self.assertEqual(submit(client, "/log", {"color": "blue", "duration": 60}, as_json=True).status_code, 200)
        self.assertEqual(submit(client, "/start", {"color": "red", "minutes": 1}, as_json=True).status_code, 200)
        self.assertIn(b"Permanently Delete Account", client.get("/profile/delete").data)
        self.assertEqual(submit(client, "/profile/delete", {"current_password": new_password}).status_code, 400)
        self.assertEqual(submit(client, "/profile/delete", {"current_password": previous_password, "confirm_delete": "1"}).status_code, 400)
        with app.app_context():
            user_id = User.query.filter_by(email=email).one().id
            self.assertEqual(Log.query.filter_by(owner_id=user_id).count(), 1)
        deleted = submit(client, "/profile/delete", {"current_password": new_password, "confirm_delete": "1"})
        self.assertTrue(deleted.location.endswith("/login"))
        self.assertTrue(other.get("/profile").location.endswith("/login"))
        with app.app_context():
            self.assertIsNone(db.session.get(User, user_id))
            for model in (Log, Countdown):
                self.assertEqual(model.query.filter_by(owner_id=user_id).count(), 0)

    def test_profile_import_backs_up_and_replaces_only_matching_local_dates(self):
        source, target = app.test_client(), app.test_client()
        self.register(source, "import-source@example.test")
        self.register(target, "import-target@example.test")
        with app.app_context():
            source_id = User.query.filter_by(email="import-source@example.test").one().id
            target_id = User.query.filter_by(email="import-target@example.test").one().id
            db.session.add_all([
                ColorMap(owner_id=source_id, color="yoga", hex_code="#124644", activity="Yoga", is_gradient=False),
                Log(owner_id=source_id, color="yoga", activity="Yoga", duration=1800, timestamp=datetime(2026, 3, 8, 9)),
                Log(owner_id=target_id, color="blue", activity="Work", duration=7200, timestamp=datetime(2026, 3, 8, 9)),
                Log(owner_id=target_id, color="red", activity="Exercise", duration=900, timestamp=datetime(2026, 3, 9, 9)),
            ])
            db.session.commit()
        snapshot = source.get("/export-database").data
        self.assertIn(b"Import Database", target.get("/profile").data)
        self.assertEqual(target.get("/profile/import").status_code, 200)

        def upload(**fields):
            return submit(target, "/profile/import", {"snapshot": (BytesIO(snapshot), "colors.db"), **fields})

        preview = upload(tz="America/Los_Angeles")
        self.assertEqual(preview.status_code, 200, preview.data)
        self.assertEqual(preview.json["dates"], ["2026-03-08"])
        self.assertEqual(preview.json["replaced_logs"], 1)
        token = preview.json["preview_token"]
        self.assertEqual(upload(action="import", preview_token=token, replace_confirmed="1").status_code, 400)
        self.assertEqual(submit(source, "/profile/import/backup", {"preview_token": token}).status_code, 409)
        backup = submit(target, "/profile/import/backup", {"preview_token": token})
        self.assertEqual(backup.status_code, 200)
        with closing(sqlite3.connect(":memory:")) as database:
            database.deserialize(backup.data)
            self.assertEqual(database.execute("SELECT duration FROM logs ORDER BY timestamp").fetchall(), [(7200,), (900,)])
        proof = backup.headers["X-Import-Backup"]
        self.assertEqual(upload(action="import", preview_token=token, backup_token=proof).status_code, 400)
        applied = upload(action="import", preview_token=token, backup_token=proof, replace_confirmed="1")
        self.assertEqual(applied.status_code, 200, applied.data)
        self.assertEqual(upload(action="import", preview_token=token, backup_token=proof, replace_confirmed="1").status_code, 409)
        with app.app_context():
            target_logs = Log.query.filter_by(owner_id=target_id).order_by(Log.timestamp).all()
            self.assertEqual([(row.activity, row.duration) for row in target_logs],
                             [("Work", 3600), ("Yoga", 1800), ("Exercise", 900)])
            self.assertEqual(target_logs[0].timestamp, datetime(2026, 3, 8, 8))
            self.assertEqual(Log.query.filter_by(owner_id=source_id).count(), 1)
            self.assertIsNotNone(ColorMap.query.filter_by(owner_id=target_id, activity="Yoga").first())

    def test_private_accounts_and_one_cross_device_timer(self):
        anonymous, first, same, second = [app.test_client() for _ in range(4)]
        self.assertEqual(anonymous.get("/health").status_code, 200)
        self.assertEqual(anonymous.get("/export-database").status_code, 303)
        self.assertEqual(anonymous.get("/active-timer").status_code, 401)
        self.assertEqual(anonymous.post("/register", data={}).status_code, 400)
        self.register(first, "first@example.test")
        self.sign_in(same, "first@example.test")
        self.register(second, "second@example.test")

        barrier = Barrier(2)
        def start(client):
            barrier.wait(timeout=5)
            return submit(client, "/start", {"color": "blue"}, as_json=True)
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = tuple(executor.map(start, (first, same)))
        self.assertEqual(sorted(result.status_code for result in results), [200, 409])
        identity = next(result.json["start_time"] for result in results if result.status_code == 200)
        self.assertEqual(same.get("/active-timer").json["start_time"], identity)
        self.assertEqual(second.get("/active-timer").json, {"active": False})
        second_start = submit(second, "/start", {"color": "red"}, as_json=True)
        self.assertEqual(second_start.status_code, 200)
        self.assertEqual(second.get("/active-timer").json["color"], "red")
        self.assertEqual(same.get("/active-timer").json["color"], "blue")
        self.assertEqual(submit(second, "/start", {"color": "red", "minutes": 1}, as_json=True).status_code, 409)
        stop = {"color": "blue", "start_time": identity}
        self.assertEqual(submit(second, "/stop", stop, as_json=True).status_code, 409)
        self.assertEqual(submit(second, "/stop", {"color": "red", "start_time": second_start.json["start_time"]}, as_json=True).status_code, 200)
        self.assertEqual(submit(same, "/stop", stop, as_json=True).status_code, 200)
        self.assertEqual(submit(first, "/stop", stop, as_json=True).status_code, 409)
        with app.app_context():
            owner = User.query.filter_by(email="first@example.test").one()
            log_id = Log.query.filter_by(owner_id=owner.id).one().id
        log_action = f"/dashboard/logs/{log_id}/delete".encode()
        for browser in (first, second):
            loading = browser.get("/dashboard")
            self.assertNotIn(log_action, loading.data)
            self.assertIn(b"Loading your week", loading.data)
        self.assertIn(log_action, first.get("/dashboard?offset=0").data)
        self.assertNotIn(log_action, second.get("/dashboard?offset=0").data)
        self.assertEqual(submit(second, f"/dashboard/logs/{log_id}/delete").status_code, 303)

        countdown = submit(second, "/start", {"color": "red", "minutes": 1}, as_json=True)
        self.assertEqual(countdown.status_code, 200)
        self.assertEqual(first.get("/active-timer").json, {"active": False})
        first_countdown = submit(first, "/start", {"color": "blue", "minutes": 1}, as_json=True)
        self.assertEqual(first_countdown.status_code, 200)
        self.assertNotEqual(first_countdown.json["token"], countdown.json["token"])
        self.assertEqual(same.get("/active-timer").json["token"], first_countdown.json["token"])
        self.assertEqual(submit(first, "/start", {"color": "blue"}, as_json=True).status_code, 409)
        self.assertNotIn("duration_seconds", submit(first, "/stop", {"token": countdown.json["token"]}, as_json=True).json)
        self.assertEqual(second.get("/active-timer").json["token"], countdown.json["token"])
        with app.app_context():
            active = Countdown.query.filter_by(token=countdown.json["token"]).one()
            active.end_time = datetime.utcnow() - timedelta(seconds=1)
            active.start_time = active.end_time - timedelta(minutes=1)
            db.session.commit()
        self.assertEqual(first.get("/active-timer").json["token"], first_countdown.json["token"])
        with app.app_context():
            self.assertIsNotNone(Countdown.query.filter_by(token=countdown.json["token"]).first())
        self.assertEqual(second.get("/active-timer").json, {"active": False})

        backup = first.get("/export-database")
        self.assertEqual(backup.status_code, 200)
        with closing(sqlite3.connect(":memory:")) as snapshot:
            snapshot.deserialize(backup.data)
            self.assertEqual(snapshot.execute("PRAGMA integrity_check").fetchone(), ("ok",))
            self.assertEqual(snapshot.execute("SELECT activity FROM logs").fetchall(), [("Work",)])
            self.assertEqual(snapshot.execute("SELECT name FROM sqlite_master WHERE name='users'").fetchall(), [])

        third = app.test_client()
        self.register(third, "import@example.test")
        path = Path(test_directory.name) / "backup.db"
        path.write_bytes(backup.data)
        runner = app.test_cli_runner()
        args = ["import-tracker", str(path), "--email", "import@example.test"]
        result = runner.invoke(args=args)
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertIn("already been imported", runner.invoke(args=args).output)

        first.delete_cookie("access_token")
        old_refresh = first.get_cookie("refresh_token").value
        self.assertEqual(first.get("/").status_code, 200)
        self.assertNotEqual(first.get_cookie("refresh_token").value, old_refresh)
        anonymous.set_cookie("refresh_token", old_refresh)
        self.assertEqual(anonymous.get("/").status_code, 303)
        with patch("auth.send_email") as email_service:
            submit(first, "/forgot-password", {"email": "first@example.test"})
            reset_path = "/reset-password?token=" + email_service.call_args.args[-1]
        self.assertEqual(submit(first, reset_path, {"password": "Changed123!"}).status_code, 200)
        self.assertEqual(same.get("/").status_code, 303)
        self.assertEqual(submit(first, reset_path, {"password": "Changed123!"}).status_code, 400)
        self.sign_in(first, "first@example.test", "Changed123!")
        self.assertEqual(submit(first, "/logout").status_code, 303)
        self.assertEqual(first.get("/").status_code, 303)

    @classmethod
    def tearDownClass(cls):
        with app.app_context():
            db.session.remove()
            db.engine.dispose()
        test_directory.cleanup()
