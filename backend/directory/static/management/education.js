(() => {
  const form = document.querySelector('.annual-education-form');
  if (!form) return;
  const groups = Array.from(form.querySelectorAll('.fp-group'));
  const search = document.querySelector('#fp-search');
  const only = document.querySelector('#fp-show-selected');
  const fp = document.querySelector('#annual-fp-level');
  const counts = document.querySelector('#fp-selected-count');
  const norm = value => value.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
  let selectedOnly = false;
  function update() {
    const query = norm(search.value.trim());
    let total = 0, familyTotal = 0;
    for (const group of groups) {
      const family = group.querySelector('input[name="families"]');
      const rows = Array.from(group.querySelectorAll('.fp-program'));
      const checked = rows.filter(row => row.querySelector('input').checked).length;
      const selected = checked || family.checked;
      total += checked;
      familyTotal += Boolean(selected);
      group.querySelector('.fp-group-count').textContent = checked ? `${checked} seleccionados` : family.checked ? 'Familia' : '';
      const familyMatch = norm(group.dataset.family).includes(query);
      let visible = false;
      for (const row of rows) {
        const match = familyMatch || norm(row.dataset.program).includes(query);
        row.hidden = !(match && (!selectedOnly || row.querySelector('input').checked));
        visible ||= !row.hidden;
      }
      family.parentElement.hidden = !(familyMatch && (!selectedOnly || family.checked));
      group.hidden = !(visible || !family.parentElement.hidden);
      if (!group.hidden && (query || selectedOnly)) group.open = true;
    }
    counts.textContent = `${total} ensinanzas de FP · ${familyTotal} familias`;
  }
  form.addEventListener('change', event => {
    const target = event.target;
    if (target.name === 'programs' || target.name === 'families') {
      const group = target.closest('.fp-group');
      if (group && target.checked) {
        if (fp) fp.checked = true;
        if (target.name === 'programs') group.querySelector('input[name="families"]').checked = false;
        if (target.name === 'families') {
          // A family-only marker is redundant as soon as a cycle is known. Keep known cycles.
          if (group.querySelector('input[name="programs"]:checked')) target.checked = false;
        }
      }
      update();
    }
    if (target.name === 'options' && target.checked) target.closest('.education-level').querySelector('input[name="levels"]').checked = true;
    if (target.name === 'levels' && !target.checked && target !== fp) target.closest('.education-level').querySelectorAll('input[name="options"]').forEach(option => { option.checked = false; });
    if (target === fp && !target.checked && form.querySelector('input[name="programs"]:checked, input[name="families"]:checked')) target.checked = true;
  });
  search.addEventListener('input', update);
  only.addEventListener('click', () => { selectedOnly = !selectedOnly; only.setAttribute('aria-pressed', String(selectedOnly)); only.textContent = selectedOnly ? 'Ver todas' : 'Ver só selección'; update(); });
  const copy = document.querySelector('#copy-legacy-levels');
  if (copy) copy.addEventListener('click', () => { form.querySelectorAll('input[name="levels"][data-legacy]').forEach(input => { input.checked = true; }); copy.textContent = 'Niveis marcados'; });
  update();
})();
