/* Site-wide behaviour. No inline scripts or handlers exist anywhere, so the Content-Security-Policy
   can forbid them. Templates opt in with data attributes. */
(() => {
  const icons = () => window.lucide && window.lucide.createIcons();

  // CSRF token for every htmx request.
  document.body.addEventListener('htmx:configRequest', (e) => {
    e.detail.headers['X-CSRFToken'] = document.body.dataset.csrf || '';
  });

  // <button data-dialog-open="id"> opens a <dialog>; <button data-dialog-close> closes its dialog.
  document.addEventListener('click', (e) => {
    const open = e.target.closest('[data-dialog-open]');
    if (open) document.getElementById(open.dataset.dialogOpen).showModal();
    const close = e.target.closest('[data-dialog-close]');
    if (close) close.closest('dialog').close();
  });

  // <form data-confirm="Are you sure?"> asks before submitting.
  document.addEventListener('submit', (e) => {
    const msg = e.target.dataset && e.target.dataset.confirm;
    if (msg && !window.confirm(msg)) e.preventDefault();
  });

  // "Whole opening hours" disables the end time; "Open 24 hours" disables the row's times.
  const syncWholeDay = (cb) => {
    const end = cb.form && cb.form.elements.end;
    if (end) end.disabled = cb.checked;
  };
  const syncAllDay = (cb) => {
    const row = cb.closest('tr');
    if (row) row.querySelectorAll('input[type=time]').forEach((t) => { t.disabled = cb.checked; });
  };
  const syncAll = (root) => {
    root.querySelectorAll('input[name=whole_day]').forEach(syncWholeDay);
    root.querySelectorAll('input[name$="-all_day"]').forEach(syncAllDay);
  };
  document.addEventListener('change', (e) => {
    if (e.target.name === 'whole_day') syncWholeDay(e.target);
    if (e.target.name && e.target.name.endsWith('-all_day')) syncAllDay(e.target);
  });

  document.body.addEventListener('htmx:afterSwap', (e) => { icons(); syncAll(e.target); });
  icons();
  syncAll(document);
})();
