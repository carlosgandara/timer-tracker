export function setupGoogleSignIn(client) {
    const button = document.getElementById('google-auth-button');
    const message = document.getElementById('neon-auth-message');
    const route = window.location.pathname;
    const stateKey = `happi-google:${route}`;
    const current = new URL(window.location.href);
    const policyForm = document.getElementById('google-signup-policy');
    if (policyForm) policyForm.addEventListener('submit', event => event.preventDefault());

    function show(text) {
        message.textContent = text;
        message.hidden = !text;
    }

    async function completeSignIn(policy) {
        const { data: session, error } = await client.getSession();
        if (error || !session?.user) throw new Error('Google sign-in did not return a session. Try again.');
        const token = await client.token();
        if (token.error || !token.data?.token) throw new Error('Google sign-in could not be verified. Try again.');
        const response = await fetch(route, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRF-Token': document.querySelector('meta[name="csrf-token"]').content,
            },
            body: JSON.stringify({ ...policy, token: token.data.token }),
        });
        if (response.redirected) {
            window.location.assign(response.url);
            return;
        }
        const result = await response.json();
        if (!response.ok) throw new Error(result.error || 'Unable to connect this Google account.');
        window.location.replace(result.location);
    }

    button.addEventListener('click', async () => {
        if (policyForm && !policyForm.reportValidity()) return;
        button.disabled = true;
        show('Opening Google sign-in…');
        try {
            const nonce = crypto.randomUUID();
            const policy = policyForm ? Object.fromEntries(new FormData(policyForm)) : {};
            sessionStorage.setItem(stateKey, JSON.stringify({ nonce, policy }));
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
        completeSignIn(attempt.policy).catch(error => show(error.message)).finally(() => {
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
