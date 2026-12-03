/* Calendar page: pick ONE resource, see its calendar, book it in the side panel.
   The server stays authoritative; the calendar only fills in the form and shows what exists.
   Two orientations: dates across the top (normal time grid) or dates down the side with the
   hours across (an EventCalendar resource timeline whose "resources" are the days). */
(() => {
  const root = document.getElementById('calendar-app');
  if (!root || typeof EventCalendar === 'undefined') return;

  const cfg = root.dataset;
  const $ = (id) => document.getElementById(id);
  const REF = '2001-01-01'; // every day is drawn on this one reference day in the rotated layout
  const store = {
    get: (k, d) => { try { return localStorage.getItem(k) || d; } catch { return d; } },
    set: (k, v) => { try { localStorage.setItem(k, v); } catch { /* private mode */ } },
  };

  let resource = null; // {id, name, min, max}
  let ec = null;
  let rotated = store.get('irbs-cal-rotated', '0') === '1';
  let view = store.get('irbs-cal-view', 'week');
  const today = () => new Date().toLocaleDateString('en-CA', {timeZone: cfg.timezone});
  let anchor = today();

  // ---- date helpers on YYYY-MM-DD strings (UTC maths so DST never shifts a day) ------------
  const utc = (s) => new Date(`${s}T00:00:00Z`);
  const str = (d) => d.toISOString().slice(0, 10);
  const addDays = (s, n) => { const d = utc(s); d.setUTCDate(d.getUTCDate() + n); return str(d); };
  const mondayOf = (s) => addDays(s, -((utc(s).getUTCDay() + 6) % 7));
  const daysIn = (s) => new Date(Date.UTC(+s.slice(0, 4), +s.slice(5, 7), 0)).getUTCDate();
  const dayLabel = (s) => utc(s).toLocaleDateString('en-GB', {weekday: 'short', day: 'numeric', month: 'short', timeZone: 'UTC'});

  /* Wall-clock {d: date, t: HH:MM:SS} in the institution timezone from an ISO string. */
  const wall = (iso) => {
    if (!/(Z|[+-]\d\d:\d\d)$/.test(iso)) return {d: iso.slice(0, 10), t: `${iso.slice(11, 16)}:00`};
    const p = Object.fromEntries(new Intl.DateTimeFormat('en-CA', {
      timeZone: cfg.timezone, year: 'numeric', month: '2-digit', day: '2-digit',
      hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
    }).formatToParts(new Date(iso)).map((x) => [x.type, x.value]));
    return {d: `${p.year}-${p.month}-${p.day}`, t: `${p.hour}:${p.minute}:00`};
  };

  const getJSON = async (url, params) => {
    const res = await fetch(`${url}?${new URLSearchParams(params)}`, {
      headers: {Accept: 'application/json'}, credentials: 'same-origin',
    });
    if (!res.ok) throw new Error(`Request failed (${res.status})`);
    return res.json();
  };

  // ---- details of a clicked event (textContent only: never inject server strings as HTML) --
  const showDetail = (title, lines, url) => {
    const box = $('cal-result');
    box.className = 'alert alert-info mb-2';
    box.replaceChildren();
    const wrap = document.createElement('div');
    const h = document.createElement('p');
    h.className = 'font-semibold';
    h.textContent = title;
    wrap.append(h);
    lines.forEach((l) => { const p = document.createElement('p'); p.className = 'text-sm'; p.textContent = l; wrap.append(p); });
    if (url && url.startsWith('/bookings/')) {
      const a = document.createElement('a');
      a.className = 'link text-sm'; a.textContent = 'Open booking'; a.href = url;
      wrap.append(a);
    }
    box.append(wrap);
    box.hidden = false;
  };

  const onEventClick = ({event}) => {
    const p = event.extendedProps || {};
    if (!p.kind || p.kind === 'closed') return;
    const lines = [];
    if (p.status) lines.push(`Status: ${p.status}`);
    if (p.requester) lines.push(`Booked by ${p.requester}`);
    if (p.purpose) lines.push(p.purpose);
    if (p.reason) lines.push(`Reason: ${p.reason}`);
    showDetail(event.title, lines, p.url);
  };

  // ---- filling the booking form from the calendar ------------------------------------------
  function fill({date, start, end, endDate, lastDay, wholeDay}) {
    const f = document.querySelector('#book-panel form');
    if (!f) return;
    const set = (name, v) => { if (f.elements[name]) f.elements[name].value = v; };
    set('start', `${date}T${(start || '09:00').slice(0, 5)}`);
    set('end', end ? `${endDate || date}T${end.slice(0, 5)}` : '');
    set('repeat_until', lastDay || '');
    const w = f.elements.whole_day;
    if (w) { w.checked = Boolean(wholeDay); w.dispatchEvent(new Event('change')); }
    f.scrollIntoView({behavior: 'smooth', block: 'nearest'});
    (f.elements.title || f.elements.start).focus({preventScroll: true});
  }

  const onSelect = (info) => {
    if (rotated) { // rows are days, columns are hours on REF
      const date = info.resource && info.resource.id;
      if (!date) return;
      const s = wall(info.startStr), e = wall(info.endStr);
      fill({date, start: s.t, end: e.d > REF ? '24:00' : e.t, endDate: e.d > REF ? addDays(date, 1) : date});
      if (e.d > REF) fixMidnight(date);
    } else if (info.allDay || /^\d{4}-\d\d-\d\d$/.test(info.startStr)) { // month: whole days, end exclusive
      const first = info.startStr.slice(0, 10);
      const last = addDays(info.endStr.slice(0, 10), -1);
      fill({date: first, lastDay: last > first ? last : '', wholeDay: true});
    } else {
      const s = wall(info.startStr), e = wall(info.endStr);
      fill({date: s.d, start: s.t, end: e.d > s.d ? '24:00' : e.t, endDate: e.d > s.d ? addDays(s.d, 1) : s.d});
      if (e.d > s.d) fixMidnight(s.d);
    }
    ec.unselect();
  };
  // A datetime-local input cannot hold 24:00; ending at the next midnight is the same thing.
  function fixMidnight(date) {
    const f = document.querySelector('#book-panel form');
    if (f && f.elements.end) f.elements.end.value = `${addDays(date, 1)}T00:00`;
  }

  // ---- building the calendar ---------------------------------------------------------------
  const VIEWS = {
    normal: [['day', 'Day', 'timeGridDay'], ['week', 'Week', 'timeGridWeek'], ['month', 'Month', 'dayGridMonth'], ['list', 'List', 'listWeek']],
    rotated: [['day', 'Day', null], ['week', 'Week', null], ['month', 'Month', null]],
  };
  const choices = () => (rotated ? VIEWS.rotated : VIEWS.normal);

  function renderViewSelect() {
    if (!choices().some(([k]) => k === view)) view = 'week';
    $('cal-view').replaceChildren(...choices().map(([k, label]) => new Option(label, k, false, k === view)));
    $('cal-orient').setAttribute('aria-pressed', rotated ? 'true' : 'false');
    $('cal-orient').querySelector('span').textContent = rotated ? 'Dates across the top' : 'Dates down the side';
  }

  const rotatedRange = () => {
    if (view === 'day') return [anchor, 1];
    if (view === 'month') { const first = `${anchor.slice(0, 8)}01`; return [first, daysIn(first)]; }
    return [mondayOf(anchor), 7];
  };
  const rotatedRows = () => {
    const [s, n] = rotatedRange();
    return Array.from({length: n}, (_, i) => { const d = addDays(s, i); return {id: d, title: dayLabel(d)}; });
  };
  function setRotatedTitle() {
    const [s, n] = rotatedRange();
    $('cal-title').textContent = n === 1 ? dayLabel(s) : `${dayLabel(s)} – ${dayLabel(addDays(s, n - 1))}`;
  }

  /* Move a server event onto the reference day, one row per date. */
  const rotate = (e) => {
    if (e.allDay) return null;
    const a = wall(e.start), b = wall(e.end);
    return {
      ...e, resourceIds: [a.d], start: `${REF}T${a.t}`,
      end: b.d === a.d ? `${REF}T${b.t}` : `${addDays(REF, 1)}T00:00:00`,
    };
  };

  async function fetchEvents(start, end) {
    return getJSON(cfg.eventsUrl, {start, end, resources: resource.id});
  }

  function build() {
    if (ec) { EventCalendar.destroy(ec); ec = null; }
    $('ec').replaceChildren();
    const common = {
      timeZone: cfg.timezone, firstDay: 1, nowIndicator: true, allDaySlot: false,
      headerToolbar: {start: '', center: '', end: ''}, // we draw our own toolbar
      slotMinTime: resource.min, slotMaxTime: resource.max, slotDuration: '00:30:00',
      height: 'auto', selectable: true, selectMinDistance: 4, unselectAuto: false,
      select: onSelect, eventClick: onEventClick,
      loading: (busy) => root.setAttribute('aria-busy', busy ? 'true' : 'false'),
    };
    if (rotated) {
      ec = EventCalendar.create($('ec'), {
        ...common, view: 'resourceTimelineDay', date: REF, resources: rotatedRows(),
        slotLabelInterval: '01:00', slotWidth: 40, dayHeaderFormat: () => '', scrollTime: resource.min,
        eventSources: [{events: async () => {
          const [s, n] = rotatedRange();
          const list = await fetchEvents(s, addDays(s, n));
          return list.map(rotate).filter(Boolean);
        }}],
      });
      setRotatedTitle();
    } else {
      ec = EventCalendar.create($('ec'), {
        ...common, view: choices().find(([k]) => k === view)[2], date: anchor,
        scrollTime: resource.min, height: view === 'month' || view === 'list' ? 'auto' : '70vh',
        buttonText: {today: 'Today'},
        datesSet: ({view: v}) => { $('cal-title').textContent = v.title; },
        eventSources: [{events: ({startStr, endStr}) => fetchEvents(startStr, endStr)}],
        eventFilter: ({event, view: v}) => event.display !== 'background' || /TimeGrid|Timeline|timeGrid/.test(v.type),
      });
    }
  }

  function refresh() { // rotated: new rows/range; normal: ask the library
    if (!ec) return;
    if (rotated) { ec.setOption('resources', rotatedRows()); setRotatedTitle(); ec.refetchEvents(); }
  }

  // ---- toolbar -----------------------------------------------------------------------------
  const step = (dir) => {
    if (rotated) {
      anchor = view === 'month' ? addDays(`${anchor.slice(0, 8)}01`, dir > 0 ? daysIn(anchor) : -1)
        : addDays(anchor, dir * (view === 'day' ? 1 : 7));
      refresh();
    } else {
      dir > 0 ? ec.next() : ec.prev();
    }
  };
  $('cal-prev').addEventListener('click', () => step(-1));
  $('cal-next').addEventListener('click', () => step(1));
  $('cal-today').addEventListener('click', () => {
    anchor = today();
    if (rotated) refresh(); else ec.setOption('date', anchor);
  });
  $('cal-view').addEventListener('change', (e) => {
    view = e.target.value; store.set('irbs-cal-view', view);
    if (rotated) refresh(); else build();
  });
  $('cal-orient').addEventListener('click', () => {
    rotated = !rotated; store.set('irbs-cal-rotated', rotated ? '1' : '0');
    renderViewSelect(); build();
  });

  // ---- resource picking --------------------------------------------------------------------
  const cards = [...document.querySelectorAll('.cal-card')];
  function choose(card) {
    cards.forEach((c) => c.setAttribute('aria-pressed', c === card ? 'true' : 'false'));
    cards.forEach((c) => c.classList.toggle('border-primary', c === card));
    cards.forEach((c) => c.classList.toggle('bg-primary/5', c === card));
    resource = {id: card.dataset.id, name: card.dataset.name, min: card.dataset.min, max: card.dataset.max};
    const url = new URL(location); url.searchParams.set('resource', resource.id); history.replaceState(null, '', url);
    $('cal-empty').hidden = true; $('cal-main').hidden = false; $('cal-result').hidden = true;
    renderViewSelect(); build();
    $('cal-side').innerHTML = '<span class="loading loading-spinner"></span>';
    htmx.ajax('GET', `${cfg.sideUrl}?resource=${resource.id}`, {target: '#cal-side', swap: 'innerHTML'});
  }
  cards.forEach((c) => c.addEventListener('click', () => choose(c)));
  $('cal-category').addEventListener('change', (e) => {
    document.querySelectorAll('#cal-picker li[data-category]').forEach((li) => {
      li.hidden = Boolean(e.target.value) && li.dataset.category !== e.target.value;
    });
  });

  // A new booking changes what the calendar shows.
  document.body.addEventListener('booking-created', () => ec && ec.refetchEvents());
  document.body.addEventListener('htmx:afterSwap', () => window.lucide && window.lucide.createIcons());

  const wanted = new URLSearchParams(location.search).get('resource');
  const pre = cards.find((c) => c.dataset.id === wanted) || (cards.length === 1 ? cards[0] : null);
  if (pre) choose(pre);
})();
