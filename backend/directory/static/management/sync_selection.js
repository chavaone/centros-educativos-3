(() => {
  const form = document.getElementById('sync-selection');
  if (!form) return;
  const sections = [...form.querySelectorAll('[data-selection-section]')];
  const submit = document.getElementById('sync-submit');
  const total = document.getElementById('sync-total');
  if (!submit || !total) return;
  function update() {
    let fields = 0, centers = 0, additions = 0;
    for (const section of sections) {
      const boxes = [...section.querySelectorAll('input[type="checkbox"]')];
      const checked = boxes.filter(box => box.checked).length;
      const label = section.querySelector('[data-section-count]');
      if (label) label.textContent = `${checked} de ${boxes.length} seleccionados`;
      if (section.dataset.selectionSection === 'modified') fields = checked;
      else if (section.dataset.selectionSection === 'new') centers = checked;
      else additions += checked;
    }
    total.textContent = form.dataset.offerSync === "true" ? `${additions} cambios de oferta seleccionados` : `${fields} cambios de campo · ${centers} centros novos seleccionados`;
    submit.disabled = fields + centers + additions === 0;
  }
  for (const section of sections) {
    for (const button of section.querySelectorAll('[data-select]')) {
      button.addEventListener('click', () => {
        for (const box of section.querySelectorAll('input[type="checkbox"]')) box.checked = button.dataset.select === 'all';
        update();
      });
    }
    section.addEventListener('change', update);
  }
  const ownershipButton = form.querySelector('[data-select-ownership]');
  if (ownershipButton) {
    ownershipButton.disabled = !form.querySelector('[data-confirm-ownership]');
    ownershipButton.addEventListener('click', () => {
      for (const section of sections) {
        for (const box of section.querySelectorAll('input[type="checkbox"]')) {
          box.checked = box.hasAttribute('data-confirm-ownership');
        }
      }
      update();
    });
  }
  update();
})();
