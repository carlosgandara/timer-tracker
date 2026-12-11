# Happi Rabbit

Happi Rabbit is a web app for tracking how you spend your time. Tap a color to start a stopwatch or countdown, then see what you logged on your weekly Dashboard. Each person has a private account with their own activities, timers, logs, and exports.

[Open Happi Rabbit](https://timer-tracker-production.up.railway.app/) · [Create an account](https://timer-tracker-production.up.railway.app/register)

## What you can do

| Screen | What it does |
| --- | --- |
| **Timer** | Tap an activity to start the default Stopwatch immediately. Press **Stop** to save the elapsed time. For a countdown, select **Timer**, choose an activity, and swipe the duration slider from 1 to 60 minutes. Releasing the slider after a swipe starts the countdown. You can also set it by keyboard and press **Start**. |
| **Dashboard** | Review Monday–Sunday logs with start times, end times, activity names, daily totals, and a weekly summary. Choose a different week and year to see earlier entries. |
| **Settings** | Add, rename, recolor, or remove activities. Your saved activities are available in the Stopwatch, countdown, and manual entry form. |
| **Profile** | See your sign-in email, sign out, change your password, export tracker data, or permanently delete your account. |

### Tracking time

Each account can have one stopwatch or countdown running at a time. Sign in to the same account on another device to see or stop its running timer. Other accounts track time independently. The app checks for overlapping entries within your own account.

At zero, a countdown saves and the open page plays a short chime if browser audio is enabled. **Stop & Save** ends a countdown early and records the time already spent. A countdown that finishes while the page is closed is saved on the next relevant visit using its planned end time. **Back to Stopwatch** returns to count-up mode when no timer is running.

Happi holds a stopwatch in the activity’s color while you track. When the save succeeds, he shows the logged duration. On idle screens, Happi and a Grim Reaper rabbit share the watch. The Reaper’s outfit follows the browser’s local calendar for New Year, Valentine’s Day, Halloween, and the November–December holiday season.

### Reviewing and correcting a week

The Dashboard shows the browser’s named time zone beside **Your Week**. Timestamps are stored in UTC, then shown in local time using the daylight-saving rules for each date. A one-hour session stays one hour when viewed from another time zone, even if it moves to another day. Overnight sessions are split at local midnight. For example, Wednesday 11 PM to Thursday 1 AM normally shows one hour on each day. Selecting **×** on either portion deletes the whole saved session after confirmation.

Use the **+** beside a date to add time you forgot to track. Choose an open slot, keep or adjust its start and end times, select a saved activity, and choose **Add**. Dates without an available slot have no **+**. The server checks that the entry is in the past and does not overlap a saved log or running timer.

### Accounts and your data

- **Registration** requires confirmation that you are 18 or older, agreement to the Terms of Service, and acknowledgment of the Privacy Policy. Open the verification email and choose **Verify my email** within one hour. Password reset uses a separate link that lasts 15 minutes.
- **Change Password** in Profile asks for your current password and the new password twice. This device stays signed in, and other devices are signed out.
- **Export Database** downloads a SQLite file with your activities, time logs, and active timer state. The export excludes passwords, account credentials, and login sessions. Keep downloaded copies private.
- **Import Database** previews a SQLite export in Profile. If it covers dates you already logged, download a fresh backup and confirm before replacing those dates. Dates follow your Dashboard time zone. The app preserves records outside the matching dates, adds missing activities, and keeps your existing settings for activities with the same name. An active timer in the file is skipped.
- **Delete Account** asks for your current password and a final confirmation. It removes your account, activities, logs, and active timer from the live database and signs you out on all devices. The Privacy Policy explains recovery copies and how to ask for help.

[Terms of Service](https://timer-tracker-production.up.railway.app/terms) · [Privacy Policy](https://timer-tracker-production.up.railway.app/privacy)

## How it is hosted

| Component | Role |
| --- | --- |
| **Flask and SQLAlchemy** | The Python app serves pages, handles accounts, and reads and writes tracker records. |
| **Railway** | Runs the current public deployment. [`railway.toml`](railway.toml) specifies the Gunicorn start command and `/health` check. Its startup probe checks Brevo access without sending mail. |
| **Neon PostgreSQL** | Stores the live accounts, activities, logs, active timers, and policy acceptance records. The current production schema is `timer_tracker`. |
| **Brevo** | Sends verification and password-reset emails through its HTTPS transactional API. It needs a transactional API key and a verified sender. If Brevo IP blocking is enabled, authorize the app server’s outbound IP and verify a real registration email after a hosting move. |
| **SQLite** | Supports local development and the portable tracker export format. |

The Flask app can also run on another Linux host. With the same Neon connection and authentication secrets, you can move the web service while keeping its data and account configuration. Set `BASE_URL` to the new HTTPS address before testing account emails.

## Run locally

Use Python **3.12**, the version pinned in [`.python-version`](.python-version). On Windows PowerShell, run these commands from the repository folder:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
$env:INITIALIZE_DATABASE = '1'
$env:COOKIE_SECURE = '0'
$env:BASE_URL = 'http://127.0.0.1:5000'
$env:SECRET_KEY = python -c "import secrets; print(secrets.token_urlsafe(32))"
$env:JWT_SECRET_KEY = python -c "import secrets; print(secrets.token_urlsafe(32))"
python -m flask --app app run
```

Open [the local app](http://127.0.0.1:5000). Without `DATABASE_URL`, first startup initializes `accounts.db` in the repository directory. Clear `INITIALIZE_DATABASE` after setup. To test real registration locally, configure `BREVO_API_KEY` and a verified `EMAIL_FROM`. Keep local secrets in an ignored `.env` file or your shell environment.

Run `python -m unittest discover -s tests -v` for the account, timer, and Dashboard tests. They use a temporary SQLite database and mock email delivery. To run them against PostgreSQL, set `TIMER_TRACKER_TEST_DATABASE_URL` to a new, empty loopback PostgreSQL database whose name starts with `timer_tracker_test`.

## Deploy on another server

### Managed Neon Auth preview

The optional preview exercises email/password signup, sign-in, session lookup, and sign-out through `@neon/auth`. It runs alongside the existing Flask accounts and does not connect Neon identities to tracker profiles or logs.

After setting up the local Flask environment, configure `NEON_AUTH_BASE_URL` from the linked Neon branch. Run `npm ci` and `npm run build:neon-auth`, set `NEON_AUTH_PREVIEW=1`, and start Flask with a localhost `BASE_URL`. Open `/neon-signup-preview` at that address. Leave the preview flag unset on public deployments.

To test Google registration and linking, set `NEON_AUTH_LINKING=1`. New users choose **Create account with Google**, confirm the age and terms requirements, and choose their Google account. Existing users sign in with their Happi Rabbit password and choose **Profile → Link Google Account** using the same verified email. **Continue with Google** then opens that same tracker profile. Public deployment requires the built browser bundle, the website’s HTTPS origin configured as a trusted Neon domain, and the app’s own Google OAuth credentials in Neon. [Neon Google OAuth setup](https://neon.com/docs/auth/guides/setup-oauth)

### Flask deployment

Install the pinned dependencies, configure the following environment variables, and run Gunicorn on Linux behind HTTPS:

| Variable | Value |
| --- | --- |
| `DATABASE_URL` | Private connection URL for the existing PostgreSQL database. Preserve TLS settings and the schema search path. The current dedicated schema uses `options=-csearch_path%3Dtimer_tracker`. |
| `SECRET_KEY`, `JWT_SECRET_KEY` | Two independent secrets of at least 32 bytes. Preserve them when moving an existing deployment. |
| `BASE_URL` | Public HTTPS URL used in verification and password-reset links. |
| `COOKIE_SECURE` | `1` for HTTPS deployments. |
| `BREVO_API_KEY`, `EMAIL_FROM` | Private transactional key and the email address of a verified Brevo sender. |
| `REQUIRE_EXISTING_DATABASE` | `1` for the established database. Startup rejects a missing, inaccessible, or incompatible core schema. |
| `INITIALIZE_DATABASE` | `0` or unset for routine deploys. Use `1` with the existing-database guard disabled only for an intentional first setup against an empty database. |
| `PORT` | Listening port provided by the host or set in its service configuration. |

```sh
gunicorn --workers 1 --bind "0.0.0.0:$PORT" app:app
```

Check `/health`, then verify sign-in, existing activities and logs, and registration email delivery. Railway auto-deploys from `main`. Before deploying, verify the target database and record sample activities and logs so you can confirm they remain available afterward. Follow [the deployment safeguards](AGENTS.md) before changing a database URL, volume, or live data. Keep credentials, database files, and exports out of Git.

## Data operations

- **Import a tracker export.** First verify the SQLite file with `PRAGMA integrity_check`, then register and verify a destination account with only its default activities. With the destination database configured, run `python -m flask --app app import-tracker PATH_TO_BACKUP --email OWNER_EMAIL`. Rehearse on a disposable database first. Afterward compare the reported counts, Dashboard entries, and a fresh export. Repeating the same import into the same account is a no-op.
- **Handle an emailed closure request.** Verify it through the registered email and give the user a chance to export their data. Check for legal or security holds. For a verified request, the operator can run `python -m flask --app app close-account OWNER_EMAIL` with the correct database configured. The command asks for confirmation, then removes the live account and associated records in one transaction. Record completion privately so the deletion can be reapplied if an older backup is restored.
