document.addEventListener('DOMContentLoaded', () => {
    const reportLink = document.querySelector('[data-report-link]');
    if (reportLink) {
        const zone = Intl.DateTimeFormat().resolvedOptions().timeZone;
        if (zone) {
            const destination = new URL(reportLink.href);
            destination.searchParams.set('tz', zone);
            reportLink.href = destination.href;
        }
    }
    const loading = document.querySelector('[data-navigation-loading]');
    const navigation = document.querySelector('[data-loading-navigation]');
    let loadingDelay;
    function showLoadingIfSlow() {
        if (!loading) return;
        clearTimeout(loadingDelay);
        loadingDelay = setTimeout(() => { loading.hidden = false; }, 250);
    }
    function resetLoading() {
        clearTimeout(loadingDelay);
        if (loading) loading.hidden = true;
    }
    if (navigation) {
        navigation.addEventListener('click', event => {
            const link = event.target.closest('a[href]');
            if (!link || event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey ||
                event.shiftKey || event.altKey || link.href === window.location.href) return;
            showLoadingIfSlow();
        });
        window.addEventListener('pagehide', resetLoading);
        window.addEventListener('keydown', event => {
            if (event.key === 'Escape') resetLoading();
        });
    }

    const dashboardLink = document.querySelector('[data-dashboard-link]');
    if (dashboardLink) {
        const zone = Intl.DateTimeFormat().resolvedOptions().timeZone;
        const zoneParam = zone ? 'tz' : 'offset';
        const zoneValue = zone || new Date().getTimezoneOffset();
        const destination = new URL(dashboardLink.href);
        destination.searchParams.set(zoneParam, zoneValue);
        dashboardLink.href = destination.href;

        if (document.querySelector('[data-dashboard-loading]')) {
            const current = new URL(window.location.href);
            current.searchParams.set(zoneParam, zoneValue);
            showLoadingIfSlow();
            window.location.replace(current.href);
            return;
        }
    }

    const privateContent = document.querySelector('[data-private-history]');
    if (privateContent) {
        window.addEventListener('pagehide', event => {
            if (event.persisted) privateContent.style.visibility = 'hidden';
        });
        window.addEventListener('pageshow', event => {
            if (event.persisted) {
                showLoadingIfSlow();
                window.location.reload();
            }
        });
    }

    const colorGrid = document.querySelector('.color-grid');
    if (!colorGrid) return;

    const setup = document.getElementById('countdown-setup');
    const minutes = document.getElementById('countdown-minutes');
    const preview = document.getElementById('countdown-preview');
    const timer = document.getElementById('timer-section');
    const timerBar = document.getElementById('timer-bar');
    const timerReadable = document.getElementById('timer-readable');
    const progress = document.getElementById('timer-progress-fill');
    const status = document.getElementById('timer-status');
    const stop = document.getElementById('stop-btn');
    const modeButton = document.getElementById('timer-mode');
    const heading = document.getElementById('timer-heading');
    const hero = heading.closest('.hero');
    const result = document.getElementById('timer-result');
    const resultDuration = document.getElementById('result-duration');
    const activityColors = new Map(Array.from(colorGrid.querySelectorAll('.color-square'), square =>
        [square.dataset.color, square.style.background]));
    const csrfToken = document.querySelector('meta[name="csrf-token"]').content;
    let countdownMode = false;
    let selectedColor;
    let pointerStart;
    let session;
    let interval;
    let audio;
    let busy = false;
    let ready = false;
    let pendingSave;

    async function request(path, data) {
        const options = data && {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrfToken },
            body: JSON.stringify(data)
        };
        const response = await fetch(path, options);
        if (response.status === 401) {
            window.location.assign('/login');
            throw new Error('Sign in to continue.');
        }
        const result = await response.json().catch(() => null);
        if (response.status === 403 && result?.policy_url) {
            window.location.assign(result.policy_url);
        }
        if (!response.ok || !result) throw new Error(result?.error || 'Request failed. Reload and try again.');
        return result;
    }

    function enableChime() {
        if (!window.AudioContext) return;
        try {
            audio ??= new AudioContext();
            audio.resume().catch(() => {});
        } catch {
            // Audio availability does not affect saving.
        }
    }

    function chime() {
        if (audio?.state !== 'running') return;
        const oscillator = audio.createOscillator();
        const gain = audio.createGain();
        const now = audio.currentTime;
        oscillator.frequency.value = 880;
        gain.gain.setValueAtTime(0.18, now);
        gain.gain.exponentialRampToValueAtTime(0.001, now + 0.65);
        oscillator.connect(gain).connect(audio.destination);
        oscillator.start(now);
        oscillator.stop(now + 0.65);
    }

    function showDuration() {
        preview.textContent = minutes.value + ' min';
        minutes.setAttribute('aria-valuetext', minutes.value + ' minutes');
    }

    function selectMode(countdown) {
        countdownMode = countdown;
        heading.textContent = countdown ? 'Tap a Color to Set a Timer' : 'Tap a Color to Start';
        modeButton.textContent = countdown ? 'Back to Stopwatch' : 'Timer';
    }

    modeButton.addEventListener('click', () => {
        if (busy || session) return;
        selectMode(!countdownMode);
        setup.hidden = true;
        colorGrid.hidden = false;
        result.hidden = true;
        status.textContent = '';
    });

    colorGrid.querySelectorAll('.color-square').forEach(square => {
        square.addEventListener('click', () => {
            if (!ready || busy || session) return;
            selectedColor = square.dataset.color;
            result.hidden = true;
            if (!countdownMode) {
                startSession({ color: selectedColor });
                return;
            }
            enableChime();
            document.getElementById('countdown-activity').textContent = square.textContent.trim();
            minutes.value = minutes.min;
            showDuration();
            status.textContent = '';
            colorGrid.hidden = true;
            setup.hidden = false;
            minutes.focus();
        });
    });

    document.getElementById('change-color').addEventListener('click', () => {
        if (busy) return;
        setup.hidden = true;
        colorGrid.hidden = false;
        colorGrid.querySelector('.color-square')?.focus();
    });

    minutes.addEventListener('input', showDuration);
    minutes.addEventListener('pointerdown', event => {
        if (!event.isPrimary || event.button !== 0) return;
        pointerStart = { id: event.pointerId, x: event.clientX };
        minutes.setPointerCapture(event.pointerId);
        enableChime();
    });
    minutes.addEventListener('pointercancel', () => { pointerStart = null; });
    minutes.addEventListener('pointerup', event => {
        const moved = pointerStart?.id === event.pointerId &&
            Math.abs(event.clientX - pointerStart.x) >= 8;
        pointerStart = null;
        if (moved) setup.requestSubmit();
    });

    setup.addEventListener('submit', event => {
        event.preventDefault();
        if (!countdownMode || setup.hidden || busy || session) return;
        enableChime();
        startSession({ color: selectedColor, minutes: Number(minutes.value) });
    });

    async function startSession(payload) {
        busy = true;
        status.textContent = 'Starting…';
        try {
            const data = await request('/start', payload);
            showTimer(data);
        } catch (error) {
            // A lost response may still mean the server started the timer.
            const current = await request('/active-timer').catch(() => null);
            if (current?.active) showTimer(current);
            else status.textContent = error.message;
        } finally {
            busy = false;
            updateTimer();
        }
    }

    function showTimer(data) {
        clearInterval(interval);
        session = { elapsed_seconds: 0, ...data, receivedAt: Date.now() };
        selectMode(Boolean(data.token));
        modeButton.hidden = true;
        stop.textContent = data.token ? 'Stop & Save' : 'Stop';
        setup.hidden = colorGrid.hidden = true;
        hero.hidden = result.hidden = true;
        timer.hidden = false;
        timer.style.setProperty('--activity-color', activityColors.get(data.color) || '#f6ae96');
        status.textContent = '';
        document.getElementById('current-activity').textContent = data.activity || data.color;
        interval = setInterval(updateTimer, 200);
        updateTimer();
    }

    function showSelection() {
        clearInterval(interval);
        session = pendingSave = null;
        timer.hidden = true;
        hero.hidden = false;
        colorGrid.hidden = false;
        modeButton.hidden = false;
    }

    function updateTimer() {
        if (!session || pendingSave) return;
        const sinceLoad = (Date.now() - session.receivedAt) / 1000;
        const seconds = session.token
            ? Math.max(0, Math.ceil(session.remaining_seconds - sinceLoad))
            : Math.max(0, Math.floor(session.elapsed_seconds + sinceLoad));
        const formattedMinutes = String(Math.floor(seconds / 60)).padStart(2, '0');
        const formattedSeconds = String(seconds % 60).padStart(2, '0');
        timerBar.textContent = session.token ? formattedMinutes + ':' + formattedSeconds : seconds + 's';
        const elapsedMinutes = Math.floor(seconds / 60);
        timerReadable.hidden = Boolean(session.token) || elapsedMinutes < 1;
        if (!timerReadable.hidden) {
            const hours = Math.floor(elapsedMinutes / 60);
            timerReadable.textContent = hours
                ? hours + 'h ' + elapsedMinutes % 60 + 'm'
                : elapsedMinutes + ' min';
        }
        progress.style.width = session.token
            ? (1 - seconds / session.duration_seconds) * 100 + '%'
            : seconds % 60 / 60 * 100 + '%';
        if (session.token && seconds === 0) saveTimer(true);
    }

    async function saveTimer(expired = false) {
        if (!session || busy) return;
        if (!pendingSave) {
            pendingSave = session.token ? { token: session.token } : {
                color: session.color,
                start_time: session.start_time
            };
            if (expired) chime();
        }
        clearInterval(interval);
        busy = true;
        stop.disabled = true;
        status.textContent = 'Saving…';
        try {
            const { duration_seconds: seconds } = await request('/stop', pendingSave);
            const activity = session.activity || session.color;
            const color = activityColors.get(session.color) || '#f6ae96';
            showSelection();
            if (Number.isInteger(seconds)) {
                const hours = Math.floor(seconds / 3600);
                const mins = Math.floor(seconds / 60) % 60;
                const duration = hours ? `${hours}h ${mins}m` : mins ? `${mins} min` : `${seconds}s`;
                resultDuration.textContent = duration;
                result.style.setProperty('--activity-color', color);
                result.dataset.reaction = seconds >= 3600 ? 'cheer' : 'nod';
                result.hidden = false;
                status.textContent = `${duration} · ${activity} saved.`;
            } else {
                status.textContent = 'The timer has already stopped.';
            }
        } catch (error) {
            const current = await request('/active-timer').catch(() => null);
            if (current && !current.active) {
                showSelection();
                status.textContent = 'The timer has already stopped.';
                return;
            }
            status.textContent = error.message + ' Tap Retry Save.';
            stop.textContent = 'Retry Save';
            return;
        } finally {
            stop.disabled = busy = false;
        }
        stop.textContent = countdownMode ? 'Stop & Save' : 'Stop';
    }

    stop.addEventListener('click', () => {
        enableChime();
        saveTimer();
    });
    async function syncTimer() {
        if (busy || document.hidden) return;
        const previousSession = session;
        try {
            const current = await request('/active-timer');
            if (busy || session !== previousSession) return;
            if (current.active && (!session || current.token !== session.token ||
                current.start_time !== session.start_time)) {
                pendingSave = null;
                showTimer(current);
            } else if (!current.active && session) {
                showSelection();
                status.textContent = 'The timer has stopped.';
            }
            ready = true;
        } catch {
            if (!ready) status.textContent = 'Could not check the timer.';
        }
    }

    document.addEventListener('visibilitychange', () => {
        updateTimer();
        syncTimer();
    });
    document.addEventListener('pointerdown', () => {
        if (session?.token) enableChime();
    });

    syncTimer();
    setInterval(syncTimer, 5000);
});
