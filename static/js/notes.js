const form = document.querySelector('[data-note]');
if (form) {
  const title = form.querySelector('[name="title"]'), body = form.querySelector('[name="body"]');
  const status = document.getElementById('save-state'), preview = document.getElementById('preview');
  let stamp = form.dataset.stamp, timer, busy = false, again = false, stuck = false;
  const save = async (force = false) => {
    if (busy) { again = true; return; }
    if (stuck && !force) return;
    busy = true;
    status.textContent = 'Saving…';
    const reply = await dayline.send(form.dataset.note, { title: title.value, body: body.value, stamp, force }).catch(() => null);
    busy = false;
    if (reply?.ok && !reply.redirected) {
      stamp = (await reply.json()).stamp;
      stuck = false;
      document.getElementById('conflict').hidden = true;
      status.textContent = 'Saved';
      form.dataset.dirty = '';
    } else if (reply?.status === 409) {
      stuck = true;
      status.textContent = 'Not saved';
      document.getElementById('conflict').hidden = false;
    } else status.textContent = 'Not saved. Trying again soon.';
    if (again || (!reply && !stuck)) { again = false; clearTimeout(timer); timer = setTimeout(save, reply ? 300 : 5000); }
  };
  const render = async () => {
    const data = new FormData();
    data.append('body', body.value);
    data.append('csrfmiddlewaretoken', document.querySelector('meta[name="csrf"]').content);
    const reply = await fetch('/notes/preview/', { method: 'POST', body: data }).catch(() => null);
    if (reply?.ok) { preview.innerHTML = await reply.text(); dayline.render(preview); }
  };
  let drawing;
  form.addEventListener('input', () => {
    form.dataset.dirty = '1';
    status.textContent = 'Writing…';
    clearTimeout(timer); timer = setTimeout(save, 900);
    clearTimeout(drawing); drawing = setTimeout(render, 500);
  });
  form.addEventListener('submit', (event) => { event.preventDefault(); save(); });
  addEventListener('beforeunload', (event) => { if (form.dataset.dirty) event.preventDefault(); });
  document.getElementById('keep-mine').addEventListener('click', () => save(true));
  const put = (before, after = '', sample = '') => {
    const { selectionStart: a, selectionEnd: b, value } = body;
    const chosen = value.slice(a, b) || sample;
    body.setRangeText(before + chosen + after, a, b, 'end');
    body.setSelectionRange(a + before.length, a + before.length + chosen.length);
    body.focus();
    form.dispatchEvent(new Event('input'));
  };
  const line = (mark, sample) => {
    const start = body.value.lastIndexOf('\n', body.selectionStart - 1) + 1;
    body.setSelectionRange(start, body.selectionEnd);
    put(mark, '', sample);
  };
  const tools = {
    bold: () => put('**', '**', 'bold'), italic: () => put('*', '*', 'italic'), heading: () => line('## ', 'Heading'),
    list: () => line('- ', 'item'), check: () => line('- [ ] ', 'to do'), quote: () => line('> ', 'quote'),
    code: () => put('\n```python\n', '\n```\n', 'print("hello")'), math: () => put('$', '$', 'E = mc^2'),
    link: () => put('[', '](https://)', 'link text'),
    table: () => put('\n| Column | Column |\n| --- | --- |\n| ', ' | text |\n', 'text'),
  };
  form.addEventListener('click', (event) => {
    const tool = event.target.closest('[data-tool]');
    if (tool) tools[tool.dataset.tool]();
  });
  body.addEventListener('keydown', (event) => {
    if (!(event.ctrlKey || event.metaKey)) return;
    const tool = { b: 'bold', i: 'italic' }[event.key];
    if (tool) { event.preventDefault(); tools[tool](); }
    if (event.key === 's') { event.preventDefault(); save(); }
  });
  document.querySelectorAll('[data-insert]').forEach((b) => b.addEventListener('click', () => put(b.dataset.insert)));
  const tabs = document.querySelectorAll('[data-pane]');
  tabs.forEach((tab) => tab.addEventListener('click', () => {
    form.dataset.show = tab.dataset.pane;
    tabs.forEach((t) => t.setAttribute('aria-pressed', t === tab));
  }));
}
