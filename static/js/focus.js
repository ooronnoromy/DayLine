// The server keeps the start time. This file only shows it, so a refresh never loses time.
const face = document.querySelector('[data-timer]');
if (face) {
  let state = dayline.json('timer-state'), at = Date.now(), over = false;
  const title = document.title;
  const show = () => {
    const passed = state.elapsed + (state.paused ? 0 : (Date.now() - at) / 1000);
    const left = state.planned ? Math.max(0, Math.ceil(state.planned - passed)) : Math.floor(passed);
    const h = Math.floor(left / 3600), m = Math.floor(left / 60) % 60, s = String(left % 60).padStart(2, '0');
    const text = h ? `${h}:${String(m).padStart(2, '0')}:${s}` : `${String(m).padStart(2, '0')}:${s}`;
    face.textContent = text;
    document.title = `${text} ${title}`;
    const ring = document.querySelector('[data-ring]');
    if (ring) ring.style.strokeDashoffset = state.planned ? 100 * (left / state.planned) - 100 : 0;
    if (state.planned && !left && !over) { over = true; finish(); }
  };
  const finish = async () => {
    try {
      const sound = new AudioContext();
      [523, 659, 784].forEach((f, n) => {
        const o = sound.createOscillator(), g = sound.createGain(), t = sound.currentTime + n * .22;
        o.frequency.value = f; o.connect(g).connect(sound.destination);
        g.gain.setValueAtTime(.0001, t); g.gain.exponentialRampToValueAtTime(.2, t + .02); g.gain.exponentialRampToValueAtTime(.0001, t + .6);
        o.start(t); o.stop(t + .7);
      });
    } catch { /* sound is optional */ }
    if ('Notification' in window && Notification.permission === 'granted' && document.hidden) {
      const worker = await navigator.serviceWorker?.getRegistration();
      worker?.showNotification('Time is up', { body: 'Open Dayline to take the next step.', icon: '/static/icons/icon-192.png' });
    }
    setTimeout(() => location.assign('/focus/'), 1200);
  };
  const refresh = async () => {
    const reply = await fetch('/focus/state/').catch(() => null);
    if (!reply?.ok) return;
    const now = await reply.json();
    if (!now.running) { if (!over) location.reload(); return; }
    if (now.paused !== state.paused || now.planned !== state.planned) { location.reload(); return; }
    state = now; at = Date.now(); show();
  };
  show();
  setInterval(show, 500);
  document.addEventListener('visibilitychange', () => document.hidden || refresh());
}
document.querySelector('[data-full]')?.addEventListener('click', () => {
  document.fullscreenElement ? document.exitFullscreen() : document.getElementById('focus-stage').requestFullscreen?.();
});

// Soft background sound, made in the browser. No recordings and no downloads.
let player;
const noise = (kind) => {
  const audio = new AudioContext(), size = audio.sampleRate * 6, buffer = audio.createBuffer(2, size, audio.sampleRate);
  for (let c = 0; c < 2; c++) {
    const data = buffer.getChannelData(c);
    let last = 0;
    for (let i = 0; i < size; i++) {
      const white = Math.random() * 2 - 1;
      last = (last + .02 * white) / 1.02;
      data[i] = kind === 'rain' ? white * .16 + last * 1.4 : last * 3.2;
    }
  }
  const source = audio.createBufferSource(), gain = audio.createGain(), filter = audio.createBiquadFilter();
  source.buffer = buffer; source.loop = true;
  filter.type = 'lowpass'; filter.frequency.value = kind === 'rain' ? 5200 : kind === 'waves' ? 700 : 420;
  gain.gain.value = .35;
  if (kind === 'waves') {
    const swell = audio.createOscillator(), depth = audio.createGain();
    swell.frequency.value = .09; depth.gain.value = .24;
    swell.connect(depth).connect(gain.gain); swell.start();
  }
  source.connect(filter).connect(gain).connect(audio.destination);
  source.start();
  return audio;
};
document.querySelector('[data-sound]')?.addEventListener('change', (event) => {
  player?.close();
  player = event.target.value ? noise(event.target.value) : null;
});
document.querySelectorAll('[name="kind"]').forEach((radio) => radio.addEventListener('change', () => {
  const minutes = document.querySelector('[name="minutes"]');
  minutes.closest('div').hidden = radio.value === 'stopwatch';
  minutes.value = { focus: 25, short: 5, long: 15 }[radio.value] || 25;
}));
document.querySelectorAll('[data-minutes]').forEach((b) => b.addEventListener('click', () => {
  document.querySelector('[name="minutes"]').value = b.dataset.minutes;
}));
