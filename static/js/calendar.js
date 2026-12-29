const box = document.querySelector('[data-calendar]');
if (box) {
  const { view, date, only, wake, sleep, first, weekend, simple } = box.dataset;
  const phone = matchMedia('(max-width: 767px)').matches;
  const off = JSON.parse(weekend || '[]').map((d) => (d + 1) % 7);
  const late = sleep <= wake;
  // Times are the student's own wall clock, kept in UTC fields so the device's zone never matters.
  const wall = (d) => d.toISOString().slice(0, 19);
  const now = () => new Date().toLocaleString('sv', { timeZone: document.body.dataset.zone }).replace(' ', 'T');
  const change = async (info, extra = {}) => {
    const e = info.event;
    const reply = await dayline.send('/calendar/move/', {
      type: e.extendedProps.type, id: e.extendedProps.pk, day: e.extendedProps.day,
      start: wall(e.start), end: e.end && wall(e.end), allDay: e.allDay, ...extra,
    }).catch(() => null);
    if (reply?.ok) return true;
    info.revert();
    dayline.toast(reply ? await reply.text() : 'That was not saved. Check your connection.', true);
    return false;
  };
  const calendar = new FullCalendar.Calendar(box, {
    initialView: phone && view === 'dayGridMonth' ? 'listWeek' : phone && view === 'timeGridWeek' ? 'timeGridThree' : view,
    initialDate: date || undefined, firstDay: (+first + 1) % 7, timeZone: 'UTC', now, height: simple && view !== 'timeGridDay' ? 'auto' : 780,
    headerToolbar: simple ? false : phone ? { left: 'prev,next', center: 'title', right: 'dayGridMonth,timeGridThree,listWeek' }
      : { left: 'prev,next today', center: 'title', right: 'dayGridMonth,timeGridWeek,timeGridDay,listWeek' },
    views: { timeGridThree: { type: 'timeGrid', duration: { days: 3 }, buttonText: '3 days' } },
    buttonText: { today: 'Today', month: 'Month', week: 'Week', day: 'Day', list: 'List' },
    scrollTime: wake + ':00', nowIndicator: true, allDaySlot: true, dayMaxEvents: 4, eventMinHeight: 22,
    businessHours: { daysOfWeek: [0, 1, 2, 3, 4, 5, 6].filter((d) => !off.includes(d) || simple), startTime: wake, endTime: late ? '24:00' : sleep },
    slotLabelFormat: { hour: '2-digit', minute: '2-digit', hour12: false },
    eventTimeFormat: { hour: '2-digit', minute: '2-digit', hour12: false },
    events: { url: '/calendar/data/', extraParams: only ? { only } : {}, failure: () => dayline.toast('The calendar could not be loaded.', true) },
    droppable: true, selectable: true, selectLongPressDelay: 350, eventLongPressDelay: 350, snapDuration: '00:15',
    noEventsText: 'Nothing planned here yet.',
    select: (info) => dayline.open(`/new/events/?start=${wall(info.start).slice(0, 16)}&end=${wall(info.end).slice(0, 16)}${info.allDay ? '&all_day=on' : ''}`),
    eventDrop: async (info) => { if (await change(info)) dayline.toast('Moved.'); },
    eventResize: async (info) => { if (await change(info)) dayline.toast('Saved.'); },
    eventReceive: async (info) => {
      const end = new Date(info.event.start.getTime() + 60000 * info.draggedEl.dataset.minutes);
      if (await change(info, { type: 'task', id: +info.draggedEl.dataset.dragTask, end: wall(end) })) {
        info.draggedEl.remove();
        info.event.remove();
        calendar.refetchEvents();
        dayline.toast('Planned.');
      }
    },
    eventClick(info) {
      info.jsEvent.preventDefault();
      const { type, day } = info.event.extendedProps;
      if (type === 'event' || type === 'assignment') dayline.open(info.event.url + (day ? `?day=${day}` : ''));
      else location.href = info.event.url;
    },
    eventDidMount(info) {
      const detail = info.event.extendedProps.detail;
      info.el.title = [info.event.title, info.timeText, detail].filter(Boolean).join(', ');
    },
  });
  calendar.render();
  const tray = document.querySelector('[data-tray]');
  if (tray) {
    new FullCalendar.Draggable(tray, {
      itemSelector: '[data-drag-task]', longPressDelay: 250,
      eventData: (el) => ({ title: el.dataset.title, duration: { minutes: +el.dataset.minutes } }),
    });
  }
}
