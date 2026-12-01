document.addEventListener('DOMContentLoaded', () => {
    const colorGrid = document.querySelector('.color-grid');
    if (!colorGrid) return;

    const setup = document.getElementById('countdown-setup');
    const minutes = document.getElementById('countdown-minutes');
    const preview = document.getElementById('countdown-preview');
    const timer = document.getElementById('timer-section');
    const timerBar = document.getElementById('timer-bar');
    const progress = document.getElementById('timer-progress-fill');
    const status = document.getElementById('timer-status');
    const stop = document.getElementById('stop-btn');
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
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(data)
        };
        const response = await fetch(path, options);
        const result = await response.json();
        if (!response.ok) throw new Error(result.error || 'Request failed.');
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

    colorGrid.querySelectorAll('.color-square').forEach(square => {
        square.addEventListener('click', () => {
            if (!ready || busy || session) return;
            enableChime();
            selectedColor = square.dataset.color;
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

    setup.addEventListener('submit', async event => {
        event.preventDefault();
        if (busy || session) return;
        enableChime();
        busy = true;
        status.textContent = 'Starting…';
        try {
            const data = await request('/start', { color: selectedColor, minutes: Number(minutes.value) });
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
    });

    function showTimer(data) {
        session = { ...data, receivedAt: Date.now() };
        setup.hidden = colorGrid.hidden = true;
        timer.hidden = false;
        status.textContent = '';
        document.getElementById('current-activity').textContent = data.activity || data.color;
        interval = setInterval(updateTimer, 200);
        updateTimer();
    }

    function updateTimer() {
        if (!session || pendingSave) return;
        const sinceLoad = (Date.now() - session.receivedAt) / 1000;
        const seconds = session.token
            ? Math.max(0, Math.ceil(session.remaining_seconds - sinceLoad))
            : Math.max(0, Math.floor(session.elapsed_seconds + sinceLoad));
        const formattedMinutes = String(Math.floor(seconds / 60)).padStart(2, '0');
        const formattedSeconds = String(seconds % 60).padStart(2, '0');
        timerBar.textContent = formattedMinutes + ':' + formattedSeconds;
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
                duration: Math.max(0, Math.floor(session.elapsed_seconds + (Date.now() - session.receivedAt) / 1000))
            };
            if (expired) chime();
        }
        clearInterval(interval);
        busy = true;
        stop.disabled = true;
        status.textContent = 'Saving…';
        try {
            await request('/stop', pendingSave);
            session = pendingSave = null;
            timer.hidden = true;
            colorGrid.hidden = false;
            status.textContent = 'Saved to the dashboard.';
        } catch {
            status.textContent = 'Could not save. Tap Retry Save.';
            stop.textContent = 'Retry Save';
            return;
        } finally {
            stop.disabled = busy = false;
        }
        stop.textContent = 'Stop & Save';
    }

    stop.addEventListener('click', () => {
        enableChime();
        saveTimer();
    });
    document.addEventListener('visibilitychange', updateTimer);
    document.addEventListener('pointerdown', () => {
        if (session?.token) enableChime();
    });

    request('/active-timer')
        .then(data => { if (data.active) showTimer(data); })
        .catch(() => { status.textContent = 'Could not check the timer.'; })
        .finally(() => { ready = true; });
});
