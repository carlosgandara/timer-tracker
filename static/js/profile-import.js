const form = document.getElementById('tracker-import');
const picker = document.getElementById('tracker-snapshot');
const previewButton = document.getElementById('preview-tracker');
const review = document.getElementById('import-review');
const warning = document.getElementById('import-replacement');
const backupLink = document.getElementById('import-backup-link');
const finalStep = document.getElementById('import-final-confirmation');
const confirmButton = document.getElementById('confirm-import-replacement');
const cancelButton = document.getElementById('cancel-import-replacement');
const applyButton = document.getElementById('apply-import');
const statusMessage = document.getElementById('import-status');
let preview;
let backupToken;
let pending = false;

function updateButtons() {
    picker.disabled = previewButton.disabled = applyButton.disabled = cancelButton.disabled = pending;
    confirmButton.disabled = pending || !backupToken;
}

function showStatus(message) {
    statusMessage.textContent = message;
    statusMessage.hidden = !message;
}

function resetPreview() {
    preview = backupToken = null;
    clearBackupLink();
    finalStep.hidden = true;
    applyButton.hidden = false;
    review.hidden = true;
    showStatus('');
    updateButtons();
}

function clearBackupLink() {
    if (backupLink.hasAttribute('href')) URL.revokeObjectURL(backupLink.href);
    backupLink.removeAttribute('href');
}

async function send(url, data) {
    const response = await fetch(url, {
        method: 'POST', body: data, headers: { 'X-CSRF-Token': form.elements.csrf_token.value }
    });
    if (response.redirected) {
        window.location.assign(response.url);
        throw new Error('Sign in to continue.');
    }
    if (!response.ok) {
        const error = await response.json().catch(() => null);
        throw new Error(error?.error || 'The request failed. Please try again.');
    }
    return response;
}

async function run(message, operation) {
    pending = true;
    updateButtons();
    showStatus(message);
    try {
        await operation();
    } catch (error) {
        showStatus(error.message);
    } finally {
        pending = false;
        updateButtons();
    }
}

picker.addEventListener('change', resetPreview);

form.addEventListener('submit', event => {
    event.preventDefault();
    if (pending) return;
    const data = new FormData(form);
    resetPreview();
    data.set('tz', Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC');
    run('Checking your file…', async () => {
        preview = await (await send(form.action, data)).json();
        document.getElementById('import-summary').textContent =
            `${preview.logs} time logs and ${preview.activities} activities in the file. Dates use ${preview.zone}.`;
        document.getElementById('import-active-warning').hidden = !preview.source_running;
        warning.hidden = !preview.replaced_logs;
        const more = preview.date_count - preview.dates.length;
        document.getElementById('import-matching-dates').textContent =
            `${preview.replaced_logs} current logs touch these dates: ${preview.dates.join(', ')}${more ? ` and ${more} more` : ''}.`;
        applyButton.textContent = preview.replaced_logs ? 'Replace Matching Dates' : 'Import Database';
        applyButton.classList.toggle('danger-button', Boolean(preview.replaced_logs));
        review.hidden = false;
        showStatus('');
        document.getElementById('import-review-heading').focus();
    });
});

function prepareReplacement() {
    const data = new FormData();
    data.set('preview_token', preview.preview_token);
    run('Preparing your backup…', async () => {
        const response = await send(form.dataset.backupUrl, data);
        const token = response.headers.get('X-Import-Backup');
        if (!token) throw new Error('The backup could not be verified. Try downloading it again.');
        const url = URL.createObjectURL(await response.blob());
        clearBackupLink();
        backupLink.href = url;
        backupToken = token;
        applyButton.hidden = true;
        finalStep.hidden = false;
        backupLink.click();
        showStatus('');
        document.getElementById('import-final-heading').focus();
    });
}

function finishImport() {
    const data = new FormData(form);
    data.set('action', 'import');
    data.set('preview_token', preview.preview_token);
    if (backupToken) {
        data.set('backup_token', backupToken);
        data.set('replace_confirmed', '1');
    }
    run('Importing your data…', async () => {
        const result = await (await send(form.action, data)).json();
        window.location.assign(result.location);
    });
}

applyButton.addEventListener('click', () => {
    if (!preview || pending) return;
    if (preview.replaced_logs) prepareReplacement();
    else finishImport();
});

confirmButton.addEventListener('click', () => {
    if (preview && backupToken && !pending) finishImport();
});

cancelButton.addEventListener('click', () => {
    backupToken = null;
    clearBackupLink();
    finalStep.hidden = true;
    applyButton.hidden = false;
    showStatus('Nothing was replaced.');
    updateButtons();
    applyButton.focus();
});
