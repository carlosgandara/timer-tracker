# Authentication workflows and tests

Use this runbook when changing or troubleshooting Happi Rabbit sign-in, registration, recovery, or account access. Provider configuration and replacement paths are in [External services](external-services.md).

## Email and password

1. Open `/register`. Enter an email and Happi Rabbit password, confirm age 18+, and accept the Terms of Service and acknowledge the Privacy Policy.
2. Open the Brevo verification email and select **Verify my email** within one hour. A user who tries signing in before verification sees a clear message. A used link cannot be used again.
3. Sign in at `/login`, open **You**, and confirm the email belongs to the signed-in account. Sign out and confirm that the browser cannot reopen **You** without signing in.
4. Test **Forgot password?** with a separate disposable account. The reset link is valid for 15 minutes. After resetting, verify the new password works and the old password and prior sessions no longer work.

## Google registration and sign-in

1. On `/register`, choose **Sign up with Google**. Also test starting from **Continue with Google** on `/login` with a fresh Google account. When no tracker profile exists, the sign-in screen offers **Create account with Google**.
2. Choose the Google account on Google's page. The app accepts a signed identity token from the configured Neon Auth branch. The Google email must be verified. After a successful return during registration, the app shows the setup page. No tracker account exists at this stage.
3. Set a Happi Rabbit password, confirm age 18+, and accept the Terms of Service and acknowledge the Privacy Policy. Submit the setup page, then verify the expected email on the **You** page and the default activities for the new account.
4. Sign out. Sign in again with **Continue with Google** and confirm the same tracker profile opens. Test email-and-password sign-in with the Happi Rabbit password set during setup. An existing profile with a matching email must not be claimed automatically or duplicated by a different identity.

## Automated checks

From the repository root with the Python dependencies installed and the virtual environment active:

```powershell
python -m unittest discover -s tests -k test_email_registration_and_login_workflow -k test_policy_confirmation_is_required_and_versioned -k test_verification_email_has_button_and_one_hour_expiry -v
python -m unittest discover -s tests -k test_neon_login_requires_verified_token_and_explicit_profile_link -v
python -m unittest discover -s tests -v
npm ci
npm run build:neon-auth
```

The first command checks email registration, policy acceptance, verification, and sign-in. The second checks Google registration and tracker session handling with locally signed test tokens. The suite uses a temporary SQLite database by default and mocks mail delivery. The Google test does not contact Google. The bundle build catches browser compilation failures. A successful build and unit tests do not prove a real browser completed provider consent and the callback.

## Browser release checks

- Use a disposable tracker account and an inbox or Google account controlled by the tester. Keep real credentials and OAuth callback values out of chat, code, screenshots, and logs. The tester completes provider consent and any browser verification steps.
- Run the email and Google workflows on the intended test environment before release. Repeat a smoke test on the deployed revision. Verify the provider return, the protected **You** page, the expected account and an account-owned record, and sign-out. Test the actual Google callback in a browser with default privacy settings.
- Reproduce failures at the stage where they occur. Capture the deployed revision, the route, the failed step, the HTTP status or safe error code, and whether the tracker profile was created. For authentication failures, avoid recording full response bodies, cookies, JWTs, verification links, passwords, or callback query strings.
- Report automated tests, provider preflight, and complete browser sign-in separately. A healthy app, a loaded signup page, or Google's account chooser alone does not confirm a user signed in.

## Expected failures and recovery

| Failure | What to check or do |
| --- | --- |
| Signup rejects missing policy confirmation | Check both boxes and retry. A rejected request should create no tracker account or send a verification email. |
| Email missing, expired, or already used | Check mail status and the inbox, including spam. Restart registration for a fresh verification link if needed. |
| Google shows `redirect_uri_mismatch` | Compare the exact Google Cloud redirect URI to the Neon Auth callback. Confirm Neon trusts the app origin. Recheck the provider redirect before rerunning the browser flow. |
| Google returns but no tracker session is created | Check whether the SDK's session response supplied a signed token. Then check whether Flask accepted that token and issued a tracker session. Capture only the safe error code or status. |
| Google sign-in finds no tracker account | Use **Create account with Google** and finish setup. The sign-in request must not create a profile by itself. |
| A different sign-in method already owns the email | Use the existing Happi Rabbit sign-in. Verify that the new request leaves the existing profile and logs untouched. |
