# Timer Tracker repository instructions

### Platform independence — Mandatory

Build a portable, hosting-provider-independent application.

Do not assume Railway, Render, AWS, or any other hosting provider is the permanent deployment environment.

- Keep hosting-specific configuration separate from application logic.
- Support local Windows development and Linux production.
- Use environment variables for configurable resources.
- Avoid hardcoded filesystem paths, domains, ports, and database locations.
- Maintain a documented Python runtime and pinned dependencies.
- Make database backups transferable between environments.
- Preserve a migration path from SQLite to PostgreSQL.
- Do not introduce proprietary hosting services without explicit approval.
- Verify local functionality before introducing provider-specific deployment configuration.
- Obtain approval before selecting a production hosting provider.

Apply these requirements to every development phase.

## Copy-ready prompts

### AI prompt

> Before editing Timer Tracker, explain the proposed user flow in plain language. Name the buttons, the default mode, what each tap does, and when the session is saved. Confirm any behavior or layout that the owner has not explicitly approved. Treat an added feature as an addition to the existing workflow.
>
> The approved home page opens in Stopwatch mode. Under **Tap a Color to Start**, the small **Timer** button switches the same activity grid to countdown mode. In Stopwatch mode, tapping a color starts counting up immediately, and **Stop** saves the elapsed time. In Timer mode, tapping a color selects the activity. Swiping the duration slider and releasing starts the countdown. At zero, the open page chimes and the app saves the session. **Stop & Save** saves elapsed time when stopped early. **Back to Stopwatch** returns to the count-up mode.
>
> Test both flows locally. Treat implementation approval and production deployment approval as separate decisions. Before pushing to a deployment branch, verify that production uses its existing persistent database and record known activities and logs to check afterward. Keep the database connection and mounted storage unchanged during feature releases. After deploying, verify the intended revision and that those records remain visible. Report what you actually verified and any blockers.

### Human prompt

> Keep the original Stopwatch as the default. When I tap a color, it should count up immediately. **Stop** saves that session. Give me a small **Timer** button below **Tap a Color to Start**. It uses the same colors, lets me swipe to set a countdown, and chimes and saves at zero. **Back to Stopwatch** takes me back.
>
> Tell me how the change will work before building it. If something is unclear, ask me. Test both modes before asking me to deploy. When I approve deployment, use the same production database and check that my saved tasks and logs still appear after the update.

## Keep the app portable

- Keep application code and its storage configuration independent of the hosting provider. Use the same database contract on a laptop, in Docker, on Railway, and on other hosts. Keep provider-specific setup in deployment configuration.
- Local development may use SQLite out of the box. In hosted deployments, use `DATABASE_URL` to point to an existing SQLite database on persistent storage or to an existing PostgreSQL database.
- Production startup must fail if the configured database is missing, unreadable, or uninitialized. Validate it before creating tables or seeding default activities. Creating a new database must be an explicit setup step.
- In production, set `REQUIRE_EXISTING_DATABASE=1` together with `DATABASE_URL`. For SQLite on a volume mounted at `/data`, set `DATABASE_URL=sqlite:////data/colors.db` after the verified database file has been copied there.

## Protect production data before deploying

- Treat pushes and merges to `main` as production deployments. Railway watches this branch. Review the diff and verify production storage before pushing to it, even for documentation-only changes. If storage cannot be verified, publish the work on a separate branch and report what is missing.
- Confirm the Railway `timer-tracker` service uses either an attached persistent volume containing its existing SQLite database or the existing external database configured through `DATABASE_URL`. Verify the actual database contains the expected tables and existing records. A healthy app, a mount path alone, or the eight default activity buttons do not establish that the existing data is present.
- For ordinary code changes, keep the database connection, volume, and mount path unchanged. Preserve all saved activities, timer logs, and active timer sessions. Do not commit SQLite files, database exports, or credentials to Git, or use a local copy as the production database.
- Before changing the storage configuration, restoring a backup, or migrating records, take a consistent backup of the live database and verify that it is readable. If the backup fails, stop before changing storage or redeploying. Preserve both the source and destination and verify any merge on copies before applying it. Get explicit approval before replacing, deleting, or resetting production data.
- After a deployment, check the deployed revision and verify that known custom activities and recent logs still appear. A successful health check alone is insufficient. If the app shows only defaults, stop further deployments and investigate storage before attempting a rollback.

## How database selection works

`config.py` uses `DATABASE_URL` when set. Otherwise it uses SQLite at `$RAILWAY_VOLUME_MOUNT_PATH/colors.db` when Railway provides a mount path, or `colors.db` in the application directory. A volume mounted at `/data` gives the app `/data/colors.db`. The application-directory fallback is suitable for local development. On Railway it uses the deployment container's ephemeral filesystem.

With `REQUIRE_EXISTING_DATABASE=1`, `app.py` checks for the existing database and its core tables before creating any feature tables, and skips default activity seeding. Without the guard, startup creates missing tables and seeds eight activities if the activity table is empty. Attaching an empty volume does not copy existing data into it.

## Incident and recovery

After the December 1, 2026 dashboard end-time update, production showed only the defaults. Railway was confirmed to have no attached volume and no `DATABASE_URL`. A backup attempt via Railway file transfer timed out. A recovery was not completed at that time.

If this happens again, record the active Railway deployment and inspect its database settings, volumes, and backups. Check for an accessible copy from the old deployment. A code rollback redeploys an older image and does not recover SQLite writes from an ephemeral container. If no current copy is available, commit `e8bcf21` contains an older `colors.db` snapshot with 16 activities and 12 logs. Treat it as a partial recovery source and keep it out of new commits. It may be missing later Railway-only entries.

- [Railway GitHub autodeploys](https://docs.railway.com/deployments/github-autodeploys)
- [Railway ephemeral storage](https://docs.railway.com/deployments/reference#ephemeral-storage)
- [Railway persistent volumes](https://docs.railway.com/volumes)
- [Railway volume backups](https://docs.railway.com/volumes/backups)
