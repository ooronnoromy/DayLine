// Shared behaviour for every page. No inline scripts, so the browser can block injected ones.
const $ = (q, root = document) => root.querySelector(q);
const $$ = (q, root = document) => [...root.querySelectorAll(q)];
const token = () => $('meta[name="csrf"]').content;

window.dayline = {
  send(url, data) {
    return fetch(url, {
      method: 'POST', body: JSON.stringify(data),
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': token() },
    });
  },
  // A real form post, so the server's answer and message appear on the next page.
  post(url, body = '') {
    const form = document.createElement('form');
    form.method = 'post';
    form.action = url;
    const fields = new URLSearchParams(body);
    fields.append('csrfmiddlewaretoken', token());
    for (const [name, value] of fields) {
      const input = document.createElement('input');
      input.type = 'hidden'; input.name = name; input.value = value;
      form.append(input);
    }
    document.body.append(form);
    form.submit();
  },
  toast(text, error = false) {
    const box = document.createElement('div');
    box.className = 'toast' + (error ? ' error' : '');
    box.setAttribute('role', error ? 'alert' : 'status');
    box.textContent = text;
    $('.toasts').append(box);
    setTimeout(() => box.remove(), 6000);
  },
  confirm(text, action = 'Yes') {
    const box = $('#confirm');
    $('p', box).textContent = text;
    $('[value="yes"]', box).textContent = action;
    box.returnValue = '';
    box.showModal();
    return new Promise((done) => box.addEventListener(
      'close', () => done(box.returnValue === 'yes'), { once: true }));
  },
  async open(url) {
    const box = $('#modal'), body = $('#modal-body');
    body.innerHTML = '<div class="grid gap-3">' + '<div class="skeleton h-11"></div>'.repeat(5) + '</div>';
    if (!box.open) box.showModal();
    try {
      const reply = await fetch(url, { headers: { 'HX-Request': 'true' } });
      if (!reply.ok) throw new Error();
      body.innerHTML = await reply.text();
      htmx.process(body);
      $('input:not([type=hidden]), textarea, select', body)?.focus();
    } catch {
      box.close();
      dayline.toast('That could not be opened. Check your connection.', true);
    }
  },
  json: (id) => JSON.parse(document.getElementById(id).textContent),
};

// ---------- clicks ----------
document.addEventListener('click', async (event) => {
  const el = event.target.closest('[data-dialog], [data-post], [data-open], [data-close], [data-print], [data-copy]');
  $$('details.menu[open]').forEach((m) => m.contains(event.target) || (m.open = false));
  if (!el || event.ctrlKey || event.metaKey) return;
  if (el.matches('[data-dialog]')) {
    event.preventDefault();
    el.closest('details')?.removeAttribute('open');
    dayline.open(el.href);
  } else if (el.matches('[data-post]')) {
    event.preventDefault();
    if (el.dataset.confirm && !(await dayline.confirm(el.dataset.confirm, el.dataset.yes))) return;
    el.disabled = true;
    dayline.post(el.dataset.post, el.dataset.body);
  } else if (el.matches('[data-open]')) {
    document.getElementById(el.dataset.open).showModal();
  } else if (el.matches('[data-close]')) {
    el.closest('dialog').close();
  } else if (el.matches('[data-print]')) {
    print();
  } else if (el.matches('[data-copy]')) {
    await navigator.clipboard.writeText(document.getElementById(el.dataset.copy).textContent);
    dayline.toast('Copied.');
  }
});
document.addEventListener('change', (event) => {
  if (event.target.matches('[data-submit]')) event.target.form.requestSubmit();
});
// A click on the dark area around a dialog closes it.
$$('dialog').forEach((box) => box.addEventListener('mousedown', (event) => {
  if (event.target !== box) return;
  const r = box.getBoundingClientRect();
  if (event.clientY < r.top || event.clientY > r.bottom || event.clientX < r.left || event.clientX > r.right) box.close();
}));
document.addEventListener('contextmenu', (event) => {
  const menu = event.target.closest('.row, .card')?.querySelector('details.menu');
  if (!menu || event.target.closest('input, textarea')) return;
  event.preventDefault();
  $$('details.menu[open]').forEach((m) => (m.open = false));
  menu.open = true;
});
$$('.toasts > .toast').forEach((t) => setTimeout(() => t.remove(), 9000));

// ---------- live clock ----------
const zone = document.body.dataset.zone;
const clocks = $$('[data-clock]');
if (clocks.length) {
  const tick = () => clocks.forEach((c) => {
    c.textContent = new Date().toLocaleTimeString('en-GB', { timeZone: zone, hour: '2-digit', minute: '2-digit' });
  });
  tick();
  setInterval(tick, 5000);
}

// ---------- command palette and search ----------
const palette = $('#palette');
if (palette) {
  const input = $('input', palette), list = $('#palette-list'), found = $('#palette-found');
  const commands = $$('a, button', list);
  let timer, active = 0;
  const visible = () => $$('a, button', palette).filter((x) => !x.hidden && x.offsetParent);
  const mark = () => visible().forEach((x, n) => x.classList.toggle('bg-tint', n === active));
  const openPalette = () => { palette.showModal(); input.select(); active = 0; mark(); };
  $$('[data-palette]').forEach((b) => b.addEventListener('click', openPalette));
  input.addEventListener('input', () => {
    const words = input.value.trim().toLowerCase();
    commands.forEach((c) => { c.hidden = !c.textContent.toLowerCase().includes(words); });
    active = 0;
    mark();
    clearTimeout(timer);
    if (words.length < 2) { found.replaceChildren(); return; }
    timer = setTimeout(async () => {
      const reply = await fetch('/search/?q=' + encodeURIComponent(words), { headers: { 'HX-Request': 'true' } }).catch(() => null);
      if (reply?.ok && input.value.trim().toLowerCase() === words) { found.innerHTML = await reply.text(); mark(); }
    }, 180);
  });
  input.addEventListener('keydown', (event) => {
    const items = visible();
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault();
      active = (active + (event.key === 'ArrowDown' ? 1 : -1) + items.length) % (items.length || 1);
      mark();
      items[active]?.scrollIntoView({ block: 'nearest' });
    } else if (event.key === 'Enter') {
      event.preventDefault();
      items[active]?.click();
    }
  });
  let went = 0;
  const places = { d: '/', m: '/my-day/', t: '/tasks/', c: '/calendar/', u: '/university/', n: '/notes/', f: '/focus/' };
  document.addEventListener('keydown', (event) => {
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
      event.preventDefault();
      if (!palette.open) openPalette();
      return;
    }
    if (event.ctrlKey || event.metaKey || event.altKey || $('dialog[open]')
        || event.target.closest('input, textarea, select, [contenteditable]')) return;
    if (Date.now() - went < 1200 && places[event.key]) { location.href = places[event.key]; return; }
    if (event.key === 'g') went = Date.now();
    else if (event.key === 'n') { event.preventDefault(); $('#quick').showModal(); }
    else if (event.key === '/') { event.preventDefault(); openPalette(); }
    else if (event.key === '?') $('#keys').showModal();
  });
}

// ---------- arranging: dashboard, sidebar, boards ----------
const arrange = $('[data-arrange]');
if (arrange) {
  const save = () => dayline.send('/layout/', {
    widget_order: $$('[data-widget]', arrange).map((w) => w.dataset.widget),
    widget_hidden: $$('[data-widget].off', arrange).map((w) => w.dataset.widget),
  }).then((r) => r.ok || dayline.toast('The layout was not saved.', true));
  Sortable.create(arrange, { animation: 160, onEnd: save, filter: 'button', preventOnFilter: false });
  arrange.addEventListener('click', (event) => {
    const button = event.target.closest('[data-hide]');
    const move = event.target.closest('[data-shift]');
    const widget = event.target.closest('[data-widget]');
    if (button) {
      const off = widget.classList.toggle('off');
      button.textContent = off ? 'Show' : 'Hide';
      save();
    } else if (move) {
      const other = move.dataset.shift === '-1' ? widget.previousElementSibling : widget.nextElementSibling;
      if (other) move.dataset.shift === '-1' ? other.before(widget) : other.after(widget);
      move.focus();
      save();
    } else if (event.target.closest('a')) event.preventDefault();
  });
}
const navEditor = $('[data-nav-editor]');
if (navEditor) {
  const save = () => dayline.send('/layout/', {
    nav_order: $$('[data-nav]', navEditor).map((x) => x.dataset.nav),
    nav_hidden: $$('[data-nav]', navEditor).filter((x) => !$('input', x).checked).map((x) => x.dataset.nav),
  }).then((r) => dayline.toast(r.ok ? 'Menu saved. It changes on the next page.' : 'The menu was not saved.', !r.ok));
  $$('ul', navEditor).forEach((ul) => Sortable.create(ul, { animation: 160, handle: '.grip', onEnd: save }));
  navEditor.addEventListener('change', save);
}
$('[data-collapse]')?.addEventListener('click', () => {
  const small = $('.shell').classList.toggle('small');
  dayline.send('/layout/', { sidebar_small: small });
});
$$('[data-lane]').forEach((lane) => Sortable.create(lane, {
  group: lane.dataset.group, animation: 160, delay: 180, delayOnTouchOnly: true,
  async onEnd(event) {
    const reply = await dayline.send(lane.dataset.url, {
      moved: +event.item.dataset.id, status: event.to.dataset.lane,
      order: $$('[data-id]', event.to).map((x) => +x.dataset.id),
    }).catch(() => null);
    if (!reply?.ok) { dayline.toast('That move was not saved.', true); return; }
    $$('[data-lane]').forEach((l) => {
      const count = l.parentElement.querySelector('[data-count]');
      if (count) count.textContent = $$('[data-id]', l).length;
    });
  },
}));

// ---------- swipe a task: right to finish, left for its menu ----------
$$('[data-swipe]').forEach((row) => {
  let x = 0, y = 0, dx = 0, on = false;
  row.addEventListener('touchstart', (e) => { x = e.touches[0].clientX; y = e.touches[0].clientY; dx = 0; on = true; }, { passive: true });
  row.addEventListener('touchmove', (e) => {
    if (!on) return;
    dx = e.touches[0].clientX - x;
    if (Math.abs(e.touches[0].clientY - y) > 30) { on = false; dx = 0; }
    row.style.transform = Math.abs(dx) > 12 ? `translateX(${Math.max(-90, Math.min(90, dx))}px)` : '';
  }, { passive: true });
  row.addEventListener('touchend', () => {
    row.style.transform = '';
    if (dx > 80) dayline.post(row.dataset.swipe);
    else if (dx < -80) { const menu = $('details.menu', row); if (menu) menu.open = true; }
    on = false;
  });
});

// ---------- choosing several tasks ----------
const bulk = $('#bulk');
if (bulk) {
  const update = () => {
    const count = $$('input[name="ids"]:checked').length;
    $('#bulk-bar').hidden = !count;
    $('#bulk-count').textContent = `${count} chosen`;
  };
  document.addEventListener('change', (e) => e.target.name === 'ids' && update());
  $('#bulk-select')?.addEventListener('click', () => {
    const on = document.body.classList.toggle('selecting');
    $$('[data-pick]').forEach((p) => { p.hidden = !on; });
  });
}

// ---------- code and formulas ----------
window.dayline.render = (root) => {
  if (window.hljs) $$('pre code', root).forEach((c) => hljs.highlightElement(c));
  if (window.renderMathInElement) {
    renderMathInElement(root, { throwOnError: false, delimiters: [
      { left: '$$', right: '$$', display: true }, { left: '$', right: '$', display: false }] });
  }
};
$$('[data-rich]').forEach((x) => dayline.render(x));

// ---------- notifications on this device ----------
const bell = $('#push');
if (bell) {
  const says = (text) => { $('#push-state').textContent = text; };
  const ios = /iphone|ipad/i.test(navigator.userAgent);
  const ready = 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window;
  const show = async () => {
    if (!ready) {
      bell.hidden = true;
      says(ios ? 'On iPhone, first add Dayline to the Home Screen from the Share menu, then open it from there.'
        : 'This browser cannot show notifications.');
      return;
    }
    if (Notification.permission === 'denied') {
      bell.hidden = true;
      says('Notifications are blocked. Allow them for this site in your browser settings.');
      return;
    }
    const worker = await navigator.serviceWorker.ready;
    const on = await worker.pushManager.getSubscription();
    bell.textContent = on ? 'Turn off on this device' : 'Turn on for this device';
    bell.dataset.on = on ? '1' : '';
    says(on ? 'Notifications are on for this device.' : 'Notifications are off for this device.');
  };
  bell.addEventListener('click', async () => {
    bell.disabled = true;
    try {
      const worker = await navigator.serviceWorker.ready;
      const now = await worker.pushManager.getSubscription();
      if (now) {
        await now.unsubscribe();
        await fetch('/notifications/device/', { method: 'DELETE', headers: { 'X-CSRFToken': token() } });
      } else if (await Notification.requestPermission() === 'granted') {
        const { key } = await (await fetch('/notifications/device/')).json();
        const raw = atob(key.replace(/-/g, '+').replace(/_/g, '/') + '='.repeat((4 - key.length % 4) % 4));
        const made = await worker.pushManager.subscribe({
          userVisibleOnly: true, applicationServerKey: Uint8Array.from(raw, (c) => c.charCodeAt(0)) });
        const reply = await dayline.send('/notifications/device/', made.toJSON());
        if (!reply.ok) { await made.unsubscribe(); throw new Error(); }
      }
    } catch {
      dayline.toast('Notifications could not be changed on this device.', true);
    }
    bell.disabled = false;
    show();
  });
  show();
}
let installer;
window.addEventListener('beforeinstallprompt', (event) => {
  event.preventDefault();
  installer = event;
  const button = $('#install');
  if (button) button.hidden = false;
});
$('#install')?.addEventListener('click', () => installer?.prompt());
$$('[data-move]').forEach((b) => b.addEventListener('click', async () => {
  const reply = await dayline.send('/calendar/move/', JSON.parse(b.dataset.move)).catch(() => null);
  reply?.ok ? location.reload() : dayline.toast('That was not saved.', true);
}));
$$('.heat').forEach((h) => { h.scrollLeft = h.scrollWidth; });  // newest weeks first in view
const here = $('.side [aria-current]');
if (here) here.closest('.side').scrollTop = Math.max(0, here.offsetTop - innerHeight / 2);
