/* Resource calendar. All resources and events come from Django endpoints; nothing is hardcoded.
   The server is authoritative: a selection is only ever a request for a verdict. */
(() => {
  const root = document.getElementById('calendar-app');
  if (!root || typeof EventCalendar === 'undefined') return;

  const cfg = root.dataset;
  const single = Boolean(cfg.resourceId);
  const narrow = window.matchMedia('(max-width: 767px)').matches;
  const $ = (id) => document.getElementById(id);
  const MAX_DEFAULT = narrow ? 2 : 8;

  let allResources = [];
  let selected = [];
  let ec;

  const getJSON = async (url, params) => {
    const res = await fetch(`${url}?${new URLSearchParams(params)}`, {
      headers: {Accept: 'application/json'}, credentials: 'same-origin',
    });
    if (!res.ok) throw new Error(`Request failed (${res.status})`);
    return res.json();
  };

  const toResource = (r) => ({id: r.id, title: r.title, extendedProps: r.extendedProps});

  // ---- verdict panel (textContent only: never inject server strings as HTML) -------------
  const show = (kind, title, lines) => {
    const box = $('cal-result');
    box.className = `alert ${kind === 'ok' ? 'alert-success' : kind === 'error' ? 'alert-error' : 'alert-info'} mt-4`;
    box.replaceChildren();
    const wrap = document.createElement('div');
    const h = document.createElement('p');
    h.className = 'font-semibold';
    h.textContent = `${kind === 'ok' ? '✓ ' : kind === 'error' ? '✗ ' : ''}${title}`;
    wrap.append(h);
    if (lines.length) {
      const ul = document.createElement('ul');
      ul.className = 'list-disc ml-5 text-sm';
      lines.forEach((l) => { const li = document.createElement('li'); li.textContent = l; ul.append(li); });
      wrap.append(ul);
    }
    box.append(wrap);
    box.hidden = false;
  };

  const fmt = (iso) => new Date(iso).toLocaleString('en-IN', {
    timeZone: cfg.timezone, weekday: 'short', day: 'numeric', month: 'short',
    hour: '2-digit', minute: '2-digit', hour12: false,
  });

  async function check(resourceId, start, end) {
    show('info', 'Checking with the server…', []);
    try {
      const r = await getJSON(cfg.checkUrl, {resource: resourceId, start, end});
      const when = `${fmt(r.start)} – ${fmt(r.end).split(', ').pop()}`;
      if (r.ok) {
        show('ok', `${r.resource}: ${when} looks bookable`,
          ['Availability is only guaranteed once the booking is submitted.']);
        const a = document.createElement('a');
        a.className = 'btn btn-sm btn-primary mt-2';
        a.textContent = 'Continue to booking';
        a.href = `${cfg.bookUrl}?${new URLSearchParams({resource: resourceId, start: r.start, end: r.end})}`;
        $('cal-result').firstChild.append(a);
      }
      else show('error', `${r.resource}: ${when} cannot be booked`, r.errors);
    } catch (e) {
      show('error', 'Could not check this slot', [e.message]);
    }
  }

  // ---- calendar --------------------------------------------------------------------------
  const resourceViews = !single;
  const views = single
    ? 'timeGridDay,timeGridWeek,dayGridMonth,listWeek'
    : 'resourceTimeGridDay,resourceTimeGridWeek,resourceTimelineWeek,dayGridMonth,listWeek';
  const mobileViews = single ? 'timeGridDay,listWeek' : 'resourceTimeGridDay,listWeek';
  const isTimed = (type) => /TimeGrid|Timeline|timeGrid/.test(type);

  function build() {
    ec = EventCalendar.create($('ec'), {
      view: single ? (narrow ? 'timeGridDay' : 'timeGridWeek') : 'resourceTimeGridDay',
      timeZone: cfg.timezone,
      height: narrow ? '70vh' : '75vh',
      headerToolbar: {start: 'prev,next today', center: 'title', end: narrow ? mobileViews : views},
      buttonText: {
        today: 'Today',
        resourceTimeGridDay: 'Day', resourceTimeGridWeek: 'Week', resourceTimelineWeek: 'Timeline',
        timeGridDay: 'Day', timeGridWeek: 'Week', dayGridMonth: 'Month', listWeek: 'List',
      },
      firstDay: 1,
      nowIndicator: true,
      slotDuration: '00:30:00',
      scrollTime: '08:00:00',
      allDaySlot: false,
      resources: selected,
      eventSources: [{
        events: ({startStr, endStr}) => getJSON(cfg.eventsUrl, {
          start: startStr, end: endStr, resources: selected.map((r) => r.id).join(',') || '0',
        }),
      }],
      // Closed-hours shading only makes sense on time axes.
      eventFilter: ({event, view}) => event.display !== 'background' || isTimed(view.type),
      selectable: false,
      selectMinDistance: 4,
      select: ({startStr, endStr, resource}) => {
        const id = (resource && resource.id) || cfg.resourceId;
        if (!id) return;
        check(id, startStr, endStr);
        ec.unselect();
      },
      eventClick: ({event}) => {
        const p = event.extendedProps || {};
        if (!p.kind || p.kind === 'closed') return;
        const lines = [];
        if (p.status) lines.push(`Status: ${p.status}`);
        if (p.requester) lines.push(`Booked by ${p.requester}`);
        if (p.purpose) lines.push(p.purpose);
        if (p.reason) lines.push(`Reason: ${p.reason}`);
        show('info', event.title, lines);
        if (p.url && p.url.startsWith('/bookings/')) {
          const a = document.createElement('a');
          a.className = 'link mt-2 inline-block'; a.textContent = 'Open booking'; a.href = p.url;
          $('cal-result').firstChild.append(a);
        }
      },
      viewDidMount: ({view}) => ec.setOption('selectable', isTimed(view.type)),
      loading: (busy) => { root.setAttribute('aria-busy', busy ? 'true' : 'false'); },
    });
  }

  // ---- resource filters (multi mode) -----------------------------------------------------
  function renderChoices() {
    const box = $('cal-resources');
    box.replaceChildren();
    allResources.forEach((r) => {
      const label = document.createElement('label');
      label.className = 'flex items-center gap-2 py-1 text-sm';
      const cb = document.createElement('input');
      cb.type = 'checkbox'; cb.className = 'checkbox checkbox-sm'; cb.value = r.id;
      cb.checked = selected.some((s) => s.id === r.id);
      cb.addEventListener('change', () => {
        selected = allResources.filter((x) => box.querySelector(`input[value="${x.id}"]`).checked);
        applySelection();
      });
      const name = document.createElement('span'); name.textContent = r.title;
      label.append(cb, name);
      box.append(label);
    });
    const note = $('cal-limit');
    note.hidden = allResources.length <= MAX_DEFAULT;
    note.textContent = `Showing up to ${MAX_DEFAULT} resources by default. Tick more to compare.`;
    const pick = $('check-resource');
    if (pick) {
      pick.replaceChildren(...allResources.map((r) => new Option(r.title, r.id)));
    }
  }

  function applySelection() {
    ec.setOption('resources', selected);
    ec.refetchEvents();
    const ids = selected.map((r) => r.id).join(',');
    const url = new URL(window.location);
    ids ? url.searchParams.set('resources', ids) : url.searchParams.delete('resources');
    history.replaceState(null, '', url);
  }

  async function loadResources(category) {
    const list = await getJSON(cfg.resourcesUrl, category ? {category} : {});
    allResources = list.map(toResource);
    const wanted = new URLSearchParams(location.search).get('resources');
    const ids = wanted ? wanted.split(',') : null;
    selected = ids ? allResources.filter((r) => ids.includes(r.id)) : allResources.slice(0, MAX_DEFAULT);
    renderChoices();
    if (ec) applySelection();
  }

  async function init() {
    try {
      if (single) {
        allResources = (await getJSON(cfg.resourcesUrl, {ids: cfg.resourceId})).map(toResource);
        selected = allResources;
        build();
      } else {
        await loadResources('');
        build();
        $('cal-category').addEventListener('change', (e) => { history.replaceState(null, '', location.pathname); loadResources(e.target.value); });
      }
    } catch (e) {
      show('error', 'The calendar could not be loaded', [e.message]);
    }
  }

  // ---- keyboard / form alternative to dragging a slot -------------------------------------
  const form = $('check-form');
  if (form) form.addEventListener('submit', (ev) => {
    ev.preventDefault();
    const d = form.elements.date.value, s = form.elements.start.value, e = form.elements.end.value;
    const id = single ? cfg.resourceId : form.elements.resource.value;
    if (!id || !d || !s || !e) return show('error', 'Choose a resource, date, start and end.', []);
    check(id, `${d}T${s}`, `${d}T${e}`);
  });

  init();
})();
