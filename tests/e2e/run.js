// End-to-end test in a real browser. Start Dayline first, then run: npm test
// It signs up a new account each time, so use a development database.
// BASE_URL picks another address, and SHOTS a folder for screenshots of failures.
const { chromium } = require('playwright');
const assert = require('node:assert/strict');

const base = process.env.BASE_URL || 'http://127.0.0.1:8000';
const stamp = Date.now();
const email = `e2e-${stamp}@example.com`, password = 'Quiet-Meadow-88';
const steps = [];
const step = (name, work) => steps.push([name, work]);

const go = (page, path) => page.goto(base + path);
const toast = (page, text) => page.locator('.toast', { hasText: text }).first().waitFor();
const clock = async (page) => {
  await page.locator('[data-timer]', { hasText: /\d/ }).waitFor();
  return page.locator('[data-timer]').innerText();
};
const press = (page, name) => page.getByRole('button', { name, exact: true }).locator('visible=true').first().click();
async function dialog(page, open, values) {
  await open();
  const box = page.locator('#modal');
  await box.locator('form').first().waitFor();
  const more = box.locator('details:not([open]) > summary').first();
  if (await more.count()) await more.click();
  for (const [name, value] of Object.entries(values)) {
    const field = box.locator(`[name="${name}"]`).first();
    if (await field.evaluate((f) => f.tagName) === 'SELECT') await field.selectOption(value);
    else await field.fill(value);
  }
  await box.locator('form').first().evaluate((f) => f.requestSubmit());
}

step('sign up and set up', async (page) => {
  await go(page, '/accounts/signup/');
  await page.fill('[name="email"]', email);
  if (await page.locator('[name="first_name"]').count()) await page.fill('[name="first_name"]', 'Tester');
  for (const box of await page.locator('input[type="password"]').all()) await box.fill(password);
  await press(page, 'Create account');
  await page.waitForURL('**/welcome/');
  await page.fill('[name="first_name"]', 'Tester');
  await press(page, 'Start using Dayline');
  await page.waitForURL(base + '/');
  assert.match(await page.locator('h1, .hero').first().innerText(), /tester|today|count/i);
});

step('add a task from one line, finish it, undo a delete', async (page) => {
  await page.keyboard.press('n');
  await page.fill('#quick-text', 'Finish lab report tomorrow 5pm urgent 45 min');
  await press(page, 'Add task');
  await toast(page, 'Task added');
  await go(page, '/tasks/');
  const row = page.locator('.row', { hasText: 'Finish lab report' });
  await row.getByRole('button', { name: /^Done/ }).click();
  await toast(page, 'Done');
  await go(page, '/tasks/?view=upcoming');
  await dialog(page, () => page.keyboard.press('Control+k').then(() => page.fill('#palette input', 'new event'))
    .then(() => page.keyboard.press('Enter')), { title: 'Club meeting' });
  await toast(page, 'Event added');
  await go(page, '/list/events/');
  await page.locator('.row', { hasText: 'Club meeting' }).locator('details.menu summary').click();
  await page.locator('details.menu[open]').getByRole('button', { name: 'Delete' }).click();
  if (await page.locator('#confirm[open]').count()) await page.click('#confirm [value="yes"]');
  await page.locator('.toast').getByRole('button', { name: 'Undo' }).click();
  await toast(page, 'restored');
  await page.locator('.row', { hasText: 'Club meeting' }).waitFor();
});

step('a wrong form shows the error and keeps the text', async (page) => {
  await go(page, '/list/courses/');
  await go(page, '/list/semesters/');
  await dialog(page, () => page.locator('[data-dialog][href*="/new/semesters/"]').first().click(),
    { name: 'Spring', start: '2030-05-01', end: '2030-01-01' });
  await page.locator('#modal .error, #modal [role="alert"]').first().waitFor();
  assert.equal(await page.inputValue('#modal [name="name"]'), 'Spring');
  await page.fill('#modal [name="end"]', '2030-09-01');
  await page.locator('#modal form').first().evaluate((f) => f.requestSubmit());
  await toast(page, 'added');
});

step('drag a card on the board', async (page) => {
  await go(page, '/tasks/');
  await page.keyboard.press('n');
  await page.fill('#quick-text', 'Board card');
  await press(page, 'Add task');
  await go(page, '/tasks/?view=board');
  const card = page.locator('[data-id]', { hasText: 'Board card' });
  const saved = page.waitForResponse((r) => r.url().includes('/tasks/order/'));
  await card.dragTo(page.locator('[data-lane="progress"], [data-lane="doing"], [data-lane="in_progress"]').first(), { steps: 12 });
  assert.equal((await saved).status(), 200);
  await page.reload();
  const lane = await card.evaluate((c) => c.closest('[data-lane]').dataset.lane);
  assert.match(lane, /progress|doing/);
});

step('drag a task onto the timeline and keep the right hour', async (page) => {
  await go(page, '/my-day/');
  await page.locator('.fc-timegrid-slot').first().waitFor();
  const slot = page.locator('td.fc-timegrid-slot-lane[data-time="10:00:00"]');
  await slot.scrollIntoViewIfNeeded();
  const from = await page.locator('[data-drag-task]', { hasText: 'Board card' }).boundingBox();
  const to = await slot.boundingBox();
  const saved = page.waitForResponse((r) => r.url().includes('/calendar/move/'));
  await page.mouse.move(from.x + 40, from.y + 12);
  await page.mouse.down();
  await page.mouse.move(from.x - 30, from.y + 30, { steps: 5 });
  await page.mouse.move(to.x + 60, to.y + 4, { steps: 12 });
  await page.mouse.up();
  assert.equal((await saved).status(), 200);
  await page.reload();
  assert.match(await page.locator('.fc-event', { hasText: 'Board card' }).innerText(), /10:00/);
});

step('plan my day asks before it changes anything', async (page) => {
  await page.keyboard.press('n');
  await page.fill('#quick-text', 'Read chapter 30 min');
  await press(page, 'Add task');
  await go(page, '/assistant/');
  await page.fill('[name="text"]', 'Plan tomorrow');
  await page.keyboard.press('Enter');
  await page.locator('h1', { hasText: 'Plan tomorrow' }).waitFor();
  assert.ok(await page.locator('[name="chosen"]').count() > 0);
  await press(page, 'Apply ticked changes');
  await toast(page, '');
});

step('focus timer survives a reload', async (page) => {
  await go(page, '/focus/');
  await page.fill('#minutes', '25');
  await press(page, 'Start');
  await page.locator('[data-timer]', { hasText: '24:' }).waitFor();
  await page.waitForTimeout(2500);
  await page.reload();
  assert.match(await clock(page), /^24:5\d$/);
  await press(page, 'Pause');
  await page.getByRole('button', { name: 'Continue' }).waitFor();
  const paused = await clock(page);
  await page.waitForTimeout(1500);
  await page.reload();
  assert.equal(await clock(page), paused);
  await press(page, 'Finish and save');
});

step('notes save themselves and stop a lost update', async (page, context) => {
  await go(page, '/notes/');
  await page.keyboard.press('n');
  await page.locator('#quick').getByRole('button', { name: 'Note' }).click();
  await page.waitForURL(/notes\/\d+/);
  await page.fill('[name="title"]', 'Paging');
  await page.fill('[name="body"]', '# Pages\n\n- [ ] read\n\n$E = mc^2$\n\n```python\nprint(1)\n```');
  await page.locator('#save-state', { hasText: /^Saved$/ }).waitFor();
  await page.locator('#preview .katex').waitFor();
  await page.locator('#preview .hljs').waitFor();
  const second = await context.newPage();
  await second.goto(page.url());
  assert.match(await second.inputValue('[name="body"]'), /# Pages/);
  await second.fill('[name="body"]', 'from the second tab');
  await second.locator('#save-state', { hasText: /^Saved$/ }).waitFor();
  await page.fill('[name="body"]', 'from the first tab');
  await page.locator('#conflict').waitFor({ state: 'visible' });
  await page.click('#keep-mine');
  await page.locator('#save-state', { hasText: /^Saved$/ }).waitFor();
  await second.close();
});

step('settings change the look, dashboard remembers its order', async (page) => {
  await go(page, '/settings/');
  await page.selectOption('[name="theme"]', 'dark').catch(() => page.check('[name="theme"][value="dark"]'));
  await page.locator('form:has([name="theme"])').first().evaluate((f) => f.requestSubmit());
  await toast(page, 'Settings saved');
  assert.equal(await page.locator('html').getAttribute('data-theme'), 'dark');
  await go(page, '/?arrange=1');
  const names = () => page.locator('[data-widget]').evaluateAll((w) => w.map((x) => x.dataset.widget));
  const before = await names();
  const saved = page.waitForResponse((r) => r.url().includes('/layout/'));
  await page.locator('[data-widget] [data-shift="1"]').first().click();
  await saved;
  await page.reload();
  assert.deepEqual((await names()).slice(0, 2), [before[1], before[0]]);
});

step('search finds the note', async (page) => {
  await go(page, '/');
  await page.keyboard.press('Control+k');
  await page.fill('#palette input', 'Paging');
  await page.locator('#palette-found', { hasText: 'Paging' }).waitFor();
});

step('phone: works offline and sends tasks later', async (_page, context) => {
  const page = await context.newPage();
  await page.setViewportSize({ width: 390, height: 844 });
  await go(page, '/');
  await page.evaluate(() => navigator.serviceWorker.ready);
  await page.reload();
  await go(page, '/tasks/');
  await go(page, '/');
  await context.setOffline(true);
  await go(page, '/tasks/');
  await page.getByRole('button', { name: 'Add', exact: true }).locator('visible=true').click();
  await page.fill('#quick-text', 'Written on the bus');
  await press(page, 'Add task');
  await toast(page, 'Saved on this device');
  await go(page, '/finance/');
  await page.getByText('You are offline').waitFor();
  await context.setOffline(false);
  await go(page, '/tasks/');
  await page.waitForTimeout(1500);
  await page.reload();
  assert.equal(await page.locator('.row', { hasText: 'Written on the bus' }).count(), 1);
  assert.ok(await page.locator('#waiting').isHidden());
  await page.close();
});

step('no page is wider than the phone', async (_page, context) => {
  const page = await context.newPage();
  await page.setViewportSize({ width: 390, height: 844 });
  const wide = [];
  for (const path of ['/', '/my-day/', '/week/', '/calendar/', '/tasks/', '/tasks/?view=board', '/tasks/?view=matrix',
    '/university/', '/routine/', '/exams/', '/cgpa/', '/study/', '/coding/', '/list/projects/', '/roadmaps/', '/snippets/',
    '/habits/', '/goals/', '/notes/', '/journal/', '/finance/', '/wellness/', '/focus/', '/analytics/', '/reports/',
    '/assistant/', '/reminders/', '/notifications/', '/archive/', '/settings/', '/profile/', '/accounts/2fa/', '/accounts/sessions/']) {
    await go(page, path);
    if (await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1)) wide.push(path);
  }
  assert.deepEqual(wide, []);
  await page.close();
});

step('two-step sign-in with an authenticator app', async (page) => {
  const { createHmac } = require('node:crypto');
  await go(page, '/accounts/2fa/totp/activate/');
  if (await page.locator('input[type="password"]').count()) {
    await page.fill('input[type="password"]', password);
    await page.keyboard.press('Enter');
  }
  assert.ok(await page.locator('.auth img').evaluate((i) => i.complete && i.naturalWidth > 0));
  const secret = await page.locator('#authenticator_secret').inputValue();
  const bits = [...secret.replace(/=/g, '')].map((c) => 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567'.indexOf(c).toString(2).padStart(5, '0')).join('');
  const key = Buffer.from(bits.match(/.{8}/g).map((b) => parseInt(b, 2)));
  const count = Buffer.alloc(8);
  count.writeBigUInt64BE(BigInt(Math.floor(Date.now() / 30000)));
  const hash = createHmac('sha1', key).update(count).digest(), at = hash[19] & 15;
  await page.fill('[name="code"]', String((hash.readUInt32BE(at) & 0x7fffffff) % 1e6).padStart(6, '0'));
  await page.keyboard.press('Enter');
  await page.waitForURL(/recovery-codes/);
});

step('sign out', async (page) => {
  await go(page, '/profile/');
  await page.locator('details.menu summary[aria-label="Your account"]').click();
  await page.locator('details.menu[open]').getByRole('button', { name: 'Sign out' }).click();
  await page.waitForURL('**/accounts/login/**');
  await go(page, '/notes/');
  assert.match(page.url(), /login/);
});

(async () => {
  const browser = await chromium.launch();
  const context = await browser.newContext({ viewport: { width: 1360, height: 860 }, timezoneId: 'America/New_York' });
  context.setDefaultTimeout(5000);
  const problems = [];
  context.on('page', (page) => {
    page.on('pageerror', (e) => problems.push(`${page.url()} ${e.message}`));
    page.on('console', (m) => m.type() === 'error' && !/ERR_INTERNET_DISCONNECTED|409 \(Conflict\)|422 /.test(m.text())
      && problems.push(`${page.url()} ${m.text()}`));
    page.on('response', (r) => r.status() >= 500 && problems.push(`${r.status()} ${r.url()}`));
  });
  const page = await context.newPage();
  let failed = 0;
  for (const [name, work] of steps) {
    try {
      await work(page, context);
      console.log(`ok    ${name}`);
    } catch (error) {
      failed += 1;
      console.log(`FAIL  ${name}\n      ${page.url()}\n      ${String(error.message).split('\n').slice(0, 6).join('\n      ')}`);
      if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/fail-${failed}.png` }).catch(() => {});
      if (name === steps[0][0]) break;
      await context.setOffline(false).catch(() => {});
    }
  }
  await browser.close();
  const real = [...new Set(problems)].filter((p) => !/ViewTransition|Transition was/.test(p));
  if (real.length) console.log('Browser errors:\n  ' + real.join('\n  '));
  console.log(`${steps.length - failed} of ${steps.length} steps passed`);
  process.exit(failed || real.length ? 1 : 0);
})();
