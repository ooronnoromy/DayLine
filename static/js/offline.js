// Installed app: offline pages, and tasks written without internet.
const db = () => new Promise((done, fail) => {
  const open = indexedDB.open('dayline', 1);
  open.onupgradeneeded = () => open.result.createObjectStore('tasks', { keyPath: 'client_id' });
  open.onsuccess = () => done(open.result);
  open.onerror = () => fail(open.error);
});
const store = async (mode, work) => {
  const base = await db();
  return new Promise((done, fail) => {
    const change = base.transaction('tasks', mode);
    const request = work(change.objectStore('tasks'));
    change.oncomplete = () => done(request?.result);
    change.onerror = () => fail(change.error);
  });
};
const person = document.body.dataset.user;
if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(() => {});
if (!person && document.body.dataset.signedOut && 'caches' in window) caches.delete('dayline-pages');

const badge = document.getElementById('waiting');
async function waiting() {
  return (await store('readonly', (s) => s.getAll())).filter((t) => t.user === person);
}
async function showWaiting() {
  if (!badge) return;
  const count = (await waiting()).length;
  badge.hidden = !count && navigator.onLine;
  badge.textContent = navigator.onLine ? `${count} task${count === 1 ? '' : 's'} waiting to be sent`
    : `Offline${count ? `. ${count} waiting to be sent` : ''}`;
}
let sending = false;
async function sync() {
  if (!person || sending || !navigator.onLine) return showWaiting();
  sending = true;
  try {
    const items = await waiting();
    if (items.length) {
      const reply = await dayline.send('/tasks/quick/', { items });
      if (reply.ok && !reply.redirected) {
        // Only what the server confirmed is removed. Sending twice is safe, each has its own id.
        const { accepted } = await reply.json();
        await store('readwrite', (s) => { accepted.forEach((id) => s.delete(id)); });
        if (accepted.length) dayline.toast(`${accepted.length} offline task${accepted.length === 1 ? '' : 's'} saved.`);
      } else if (reply.status !== 403) {
        dayline.toast('Your offline tasks could not be sent yet. They are kept on this device.', true);
      }
    }
  } catch { /* still offline: try again on the next change */ }
  sending = false;
  showWaiting();
}
document.getElementById('quick-form')?.addEventListener('submit', async (event) => {
  if (navigator.onLine) return;
  event.preventDefault();
  const input = event.target.elements.text;
  if (!input.value.trim()) return;
  await store('readwrite', (s) => s.put({ client_id: crypto.randomUUID(), text: input.value.trim(), user: person }));
  input.value = '';
  event.target.closest('dialog')?.close();
  dayline.toast('Saved on this device. It is sent when you are online.');
  showWaiting();
});
addEventListener('online', sync);
addEventListener('offline', showWaiting);
if (person) sync();
