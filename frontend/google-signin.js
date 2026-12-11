export function setupGoogleSignIn(client) {
    const button = document.getElementById('google-auth-button');
    const message = document.getElementById('neon-auth-message');
    const route = window.location.pathname;
    const stateKey = `happi-google:${route}`;
    const current = new URL(window.location.href);
    const policyForm = document.getElementById('google-signup-policy');
    const signupRecovery = document.getElementById('google-signup-recovery');
    let signupToken;

    function show(text) {
        message.textContent = text;
        message.hidden = !text;
    }

    async function completeSignIn() {
        let signedToken;
        const { data: session, error } = await client.getSession({
            fetchOptions: { onSuccess: ({ response }) => { signedToken = response.headers.get('set-auth-jwt'); } },
        });
        if (error || !session?.user) throw new Error('Google sign-in did not return a session. Try again.');
        // Neon injects the signed JWT into the session returned from the OAuth exchange.
        const token = signedToken || session.session?.token;
        if (typeof token !== 'string' || token.split('.').length !== 3) {
            throw new Error('Google returned without a verified session. Start Google sign-in again.');
        }
        if (policyForm) {
            signupToken = token;
            policyForm.hidden = false;
            button.hidden = true;
            show('');
            policyForm.elements.password.focus();
            return;
        }
        await submitAccount(token);
    }

    async function submitAccount(token, details = {}) {
        const response = await fetch(route, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRF-Token': document.querySelector('meta[name="csrf-token"]').content,
            },
            body: JSON.stringify({ ...details, token }),
        });
        if (response.redirected) {
            window.location.assign(response.url);
            return;
        }
        const result = await response.json();
        if (signupRecovery && result.code === 'google_signup_available') {
            show(result.error);
            signupRecovery.hidden = false;
            signupRecovery.querySelector('button').focus();
            return;
        }
        if (!response.ok) throw new Error(result.error || 'Unable to connect this Google account.');
        window.location.replace(result.location);
    }

    if (policyForm) policyForm.addEventListener('submit', async event => {
        event.preventDefault();
        if (!signupToken || !policyForm.reportValidity()) return;
        const submit = event.submitter || policyForm.querySelector('button[type="submit"]');
        if (submit.disabled) return;
        submit.disabled = true;
        show('Creating your account…');
        try {
            await submitAccount(signupToken, Object.fromEntries(new FormData(policyForm)));
        } catch (error) {
            show(error.message);
        } finally {
            submit.disabled = false;
        }
    });

    button.addEventListener('click', async () => {
        if (signupRecovery) signupRecovery.hidden = true;
        button.disabled = true;
        show('Opening Google sign-in…');
        try {
            const nonce = crypto.randomUUID();
            sessionStorage.setItem(stateKey, JSON.stringify({ nonce }));
            const callback = new URL(route, window.location.origin);
            callback.searchParams.set('google_return', nonce);
            const errorCallback = new URL(route, window.location.origin);
            errorCallback.searchParams.set('google_error', nonce);
            const { error } = await client.signIn.social({ provider: 'google', callbackURL: callback.href,
                errorCallbackURL: errorCallback.href });
            if (error) throw error;
        } catch {
            sessionStorage.removeItem(stateKey);
            show('Google sign-in could not start. Try again.');
        } finally {
            button.disabled = false;
        }
    });

    const returned = current.searchParams.get('google_return');
    const failed = current.searchParams.has('google_error');
    let attempt;
    try { attempt = JSON.parse(sessionStorage.getItem(stateKey)); } catch { /* Ignore a stale attempt. */ }
    if (returned && returned === attempt?.nonce && !failed) {
        sessionStorage.removeItem(stateKey);
        show('Checking your Google sign-in…');
        completeSignIn().catch(error => show(error.message)).finally(() => {
            window.history.replaceState(null, '', route);
            button.disabled = false;
        });
    } else {
        if (returned || failed) {
            sessionStorage.removeItem(stateKey);
            window.history.replaceState(null, '', route);
            show('Google sign-in did not finish. Try again.');
        }
        button.disabled = false;
    }
}
