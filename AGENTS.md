# Timer Tracker repository instructions

Happi Rabbit is a production application used by real people. Treat every change as work on a live product. Design for maintainability, data integrity, privacy, accessibility, recoverability, and predictable releases.

## Production engineering and repository structure

- Keep every change as simple and secure as possible. Reuse existing code and patterns when they meet the requirement. Give each business rule one clear home and avoid duplicate implementations, unnecessary abstractions, and dependencies that add little value. Preserve server-side validation, authorization, privacy, and safe defaults when simplifying.
- Before proposing, adding, or changing activity icons, review the full picker, including all existing rabbit artwork and emojis. Compare what each choice represents. Different labels or artwork can still represent the same activity, as with Rabbit driving and the Car emoji. Reuse the existing choice when it already serves the purpose. Review the full resulting picker again before release.
- Report existing overlaps with the exact choices and the proposed resolution. Get the user's approval before removing, replacing, or hiding an existing choice or changing saved selections. When the user asks why something happened, answer the question. Treat an explanation request as permission to investigate only.

- Keep the application entry point small. Separate authentication, timers, dashboard and reporting, imports and exports, and external provider integrations by responsibility. Keep routes focused on request validation, authorization, and responses. Put reusable business rules in the module that owns them.
- Keep browser source in `frontend/`, templates in `templates/`, static assets in `static/`, tests in `tests/`, and technical or operational documentation in `docs/`. Keep provider deployment settings outside application logic. Move code in small, reviewable changes and update imports, build configuration, and documentation together.
- Track source, dependency manifests and lockfiles, and reproducible build configuration. Keep virtual environments, caches, generated bundles, temporary output, local databases, backups, and secret files out of Git. Remove legacy tracked build artifacts from the index in a focused cleanup while preserving local copies and Git history.
- Enforce authorization and validation on the server. Design writes and migrations to preserve existing records, handle concurrent use, and recover cleanly from failure. Keep credentials and private account data out of logs, diagnostics, and test fixtures.
- Design for growth and multiple application workers. Keep request handling stateless across instances, persist shared state in the configured database, and use transactions and database constraints for invariants. Avoid cross-account locks, unbounded reads, and synchronous work that grows with all users. Use pagination, bounded requests, indexes, and background jobs where workloads justify them. Measure query and request behavior before adding infrastructure or claiming a change scales.
- Before release, test the affected user flows, including access checks, failure and retry cases, and preservation of existing data. Use disposable accounts and non-production data for tests. Verify that the deployed revision starts and serves the critical flows. Report any checks that remain unverified.
- Use the [Authentication runbook](docs/authentication.md) for email/password and Google flows, test commands, expected errors, and release checks. Update it and the relevant automated checks when authentication behavior changes. Keep user errors short and actionable. Record sanitized diagnostics by failure stage rather than asking for full logs, tokens, or callback URLs.
- Use small, reviewable commits. Keep a clear deployment and rollback path. Avoid production data changes as a side effect of a file move, refactor, build, or routine deployment.

## Communication

- Reply with facts, without apologies or emotional validation. Lead with the answer or immediate next action in plain language. Define unfamiliar terms when they first matter.
- For a process, give the full workflow from the user's current stage to a verified result. Include steps that depend on something the user cannot do yet. For each relevant step, identify who acts, what they prepare, who receives each copy, where and how it is submitted, deadlines, proof to keep, how to confirm success, and what to do if a deadline is missed or a submission fails. Use verified official links or exact addresses when available.
- When evaluating a decision, explain the facts that matter, why they matter, what can go wrong, what evidence would change the answer, and what to do in each likely case. Give a concrete example when needed. Use facts and documents already provided. Distinguish verified facts from assumptions and ask only for information that materially changes the work.
- When the user points out an omission, supply the missing detail or fix it. Skip self-blame, repeated summaries, and explanations of the assistant's process. Before replying, check that all parts are addressed and the user can act without another chat. Keep simple answers short.

## Sign-in and accounts

- Use the layout conventions of polished, established sign-in products. Place **Continue with Google** directly under the main sign-in button and before secondary links or the legal footer. Put Google's approved multicolor G inside each Google button, next to text that states the action. Follow Google's official branding guidelines for the mark, contrast, and spacing.

- Use the Happi Rabbit name in customer-facing authentication. Present Google sign-in and registration as professionally styled buttons, never as plain text links. Use clear labels and visible keyboard focus. Keep the Google handoff focused on Google, with no “Use my password” control. Keep the regular email/password form on the main sign-in page. Do not display a Google account linking action on the **You** page.
- Support registration with a Google account without requiring a separate customer-facing Neon account. After Google verifies the email, show a setup screen where the user creates a Happi Rabbit password and confirms their age and agreement to the policies. Create the tracker profile only after that screen is submitted. Use the production Google OAuth client for live sign-in. Keep OAuth secrets out of Git and tool output. Test the callback and tracker session separately, and report which steps were verified.
- Test both starting points for a first-time Google user: the registration page and **Continue with Google** on the sign-in page. If Google verifies the identity but there is no matching tracker account, show a **Create account with Google** button on that screen. Take the user to the required age and policy confirmations before creating the profile. If an existing tracker account has the same email, explain how to sign in to it without automatically linking the identity or creating a duplicate account.
- Show Terms of Service and Privacy Policy links below sign-in and alongside registration confirmations. Keep them off the signed-in footer. Validate both the 18+ confirmation and policy agreement on the server. Record the timestamp and policy versions without asking for a birth date or ID. Preserve the existing-account prompt for users without a recorded acceptance.
- Use plain, friendly language for password errors. Verification email should have a clear **Verify my email** button, a backup URL, and instructions for an expired link. New verification links last one hour.
- Keep the signed-in menu to **Timer**, **Weekly Journal**, **Activities**, and **You**. On the **You** page, show the account email, a large, easy-to-find **Sign Out** button, **Change Password**, **Export Database**, **Import Database**, and **Time Report & Export for AI**. Separate the red **Delete Account** action at the bottom.
- Changing an existing Happi Rabbit password from the **You** page requires the current password and the new password twice, with no email code. Account deletion requires the current password and final confirmation. Explain that deletion removes the live profile, activities, time logs, and active timer, and signs the user out. Preserve account ownership when adding sign-in methods, and never give a new identity access to an existing profile based solely on a matching email.

## Timers and navigation

- Allow one active stopwatch or countdown per account. The same account sees its active timer across devices. One account's timer must never block, appear in, or be controlled by a different account.
- Use the browser's named time zone in Weekly Journal and display it beside the page heading. Store timer instants in UTC. Apply the selected zone's daylight-saving rules and split sessions at local midnight without changing elapsed time. Keep existing links using a fixed offset usable.
- Keep navigation smooth on Weekly Journal, Activities, and **You**. Do not show stale account data while loading or when restoring browser history. Show the centered Grim Reaper clock only when a load takes long enough to notice. Keep the clock still when reduced motion is enabled.

## Import, export, and reports

- The database export in **You** is a portable SQLite backup of the signed-in user's tracker data, even when the live database is PostgreSQL. Keep account credentials and other users' data out of exports.
- Preview SQLite imports before changing data. Identify matching dates using the user's Weekly Journal time zone. Replace logs only on those dates, preserving unrelated dates and the portions of overnight entries outside the replaced dates. Require a fresh backup of the current data and a separate, explicit **Confirm and Replace** action. Show the warning before the action and provide a way to download the backup again. Do not hide the workflow behind a disabled checkbox.
- Offer weekly, monthly, yearly, and custom **From** and **Through** date ranges. CSV exports for AI and Excel include only the selected period, with activity names, start and end times, durations, and the time zone. The print-to-PDF report uses the current Happi Rabbit logo, a chart of time by activity, and activity totals ordered by time spent.
- Keep the report copy tied to the app's purpose. The requested lines are “Money comes back. Time doesn’t.”, “You only spend today once.”, “Track hours like dollars.”, “Where’d your day go?”, and “Spend time on purpose.”

## Keep the app portable

- Keep application code and its storage configuration independent of the hosting provider. Use the same database contract on a laptop, in Docker, on Railway, and on other hosts. Keep provider-specific setup in deployment configuration.
- Keep every external service independently replaceable. Use documented environment settings for provider selection, credentials, service URLs, and explicit enable/disable flags for optional services. Keep provider-specific calls behind a small integration boundary when changing or adding an integration. Do not require replacing the database just to change hosting, identity, or email delivery.
- Treat the web host, PostgreSQL database, identity provider, and transactional email provider as separate components. Keep the Docker build runnable on a standard Linux VPS, including from providers such as Namecheap, with standard PostgreSQL either on that VPS or on a separate host. Keep Railway-specific settings in deployment configuration.
- Fail clearly if required infrastructure such as the production database is missing. When an optional service is disabled, hide or clearly disable actions that depend on it and keep unrelated features usable. Check how users will sign in, verify email, and recover passwords before turning off any identity or mail service.
- For every external dependency, document the current provider, configuration keys without secret values, how to turn the integration on or off where supported, and how to switch providers. Include backup and restore, a test cutover, verification, and a rollback path where applicable. Identify any provider-specific identity data that needs explicit migration or account relinking. State whether switching has actually been tested.
- Keep the provider list in [External services](docs/external-services.md). Update it whenever the app adds, removes, or changes a provider.
- Keep the GitHub README current with what Happi Rabbit does, how to run it, and the roles of Neon, Railway, and Brevo.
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

`config.py` uses `DATABASE_URL` when set. Without it, local development falls back to `accounts.db` in the application directory. Set the database URL explicitly for a mounted SQLite deployment. Railway's current production deployment uses Neon PostgreSQL.

With `REQUIRE_EXISTING_DATABASE=1`, `app.py` checks for the existing database and its core tables before creating additive feature tables. To initialize a new, empty database, explicitly set `INITIALIZE_DATABASE=1` with the existing-database guard off. The eight default activities are added when a new tracker account is verified or created through verified Google registration. Attaching an empty volume does not copy existing data into it.

## Incident and recovery

After the December 1, 2026 dashboard end-time update, production showed only the defaults. Railway was confirmed to have no attached volume and no `DATABASE_URL`. A backup attempt via Railway file transfer timed out. A recovery was not completed at that time.

If this happens again, record the active Railway deployment and inspect its database settings, volumes, and backups. Check for an accessible copy from the old deployment. A code rollback redeploys an older image and does not recover SQLite writes from an ephemeral container. If no current copy is available, commit `e8bcf21` contains an older `colors.db` snapshot with 16 activities and 12 logs. Treat it as a partial recovery source and keep it out of new commits. It may be missing later Railway-only entries.

- [Railway GitHub autodeploys](https://docs.railway.com/deployments/github-autodeploys)
- [Railway ephemeral storage](https://docs.railway.com/deployments/reference#ephemeral-storage)
- [Railway persistent volumes](https://docs.railway.com/volumes)
- [Railway volume backups](https://docs.railway.com/volumes/backups)
