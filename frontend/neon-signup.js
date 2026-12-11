import { createAuthClient } from '@neon/auth';
import { setupGoogleSignIn } from './google-signin.js';

const preview = document.getElementById('neon-signup-preview');
const mode = preview.dataset.mode;
const client = createAuthClient(preview.dataset.authUrl);
if (mode === 'preview') setupPreview();
else setupGoogleSignIn(client);

function setupPreview() {
const form = document.getElementById('neon-auth-form');
const message = document.getElementById('neon-auth-message');
const password = document.getElementById('neon-password');
const signout = document.getElementById('neon-auth-signout');
const buttons = form.querySelectorAll('button');
message.hidden = false;

async function showCurrentUser(fallback) {
    const { data, error } = await client.getSession();
    if (error) throw error;
    const user = data?.user;
    message.textContent = user ? `Current user: ${user.email}` : fallback;
    form.hidden = Boolean(user);
    signout.hidden = !user;
}

async function act(operation) {
    for (const button of buttons) button.disabled = true;
    signout.disabled = true;
    try {
        await operation();
    } catch {
        message.textContent = 'Neon could not complete the request. Check your details and try again.';
    } finally {
        for (const button of buttons) button.disabled = false;
        signout.disabled = false;
    }
}

form.addEventListener('submit', event => {
    event.preventDefault();
    const email = form.elements.email.value.trim();
    const signup = event.submitter?.value !== 'signin';
    const name = form.elements.display_name?.value.trim();
    if (signup && !name) {
        message.textContent = 'Enter a name to create the test account.';
        form.elements.display_name.focus();
        return;
    }
    act(async () => {
        const result = signup
            ? await client.signUp.email({ email, name, password: password.value, callbackURL: window.location.href })
            : await client.signIn.email({ email, password: password.value });
        password.value = '';
        if (result.error) throw result.error;
        await showCurrentUser('Check your email for verification, then sign in.');
    });
});

signout.addEventListener('click', () => act(async () => {
    const { error } = await client.signOut();
    if (error) throw error;
    await showCurrentUser('Signed out.');
}));

act(() => showCurrentUser('Create a test account or sign in.'));
}
