/* Branding admin page: choosing a theme fills in every colour, the light/dark mode and the fonts;
   editing any single colour switches the theme label to "Custom". */
document.addEventListener('DOMContentLoaded', () => { // admin loads this in <head>, before the form exists
  const theme = document.getElementById('id_theme');
  if (!theme || !theme.dataset.presets) return;
  const presets = JSON.parse(theme.dataset.presets);
  const field = (name) => document.getElementById(`id_${name}`);

  theme.addEventListener('change', () => {
    const p = presets[theme.value];
    if (!p) return; // "Custom" keeps whatever is there
    Object.entries(p).forEach(([name, value]) => { const el = field(name); if (el) el.value = value; });
  });
  document.querySelectorAll('input[type=color]').forEach((el) => {
    el.addEventListener('input', () => { theme.value = 'CUSTOM'; });
  });
});
