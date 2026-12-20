(() => {
  const form = document.getElementById('sync-selection');
  if (!form) return;
  // Enhance the existing single form: hidden panels retain their inputs
  // and all checked changes are submitted together, including other tabs.
  const panels = [...form.querySelectorAll('[data-review-tab]')];
  if (panels.length > 1) {
    const nav = document.createElement('div');
    nav.className = 'review-tabs';
    nav.setAttribute('role', 'tablist');
    nav.setAttribute('aria-label', 'Seccións da comparación');
    const tabs = panels.map((panel, i) => {
      const button = document.createElement('button');
      button.type = 'button';
      button.id = 'review-tab-' + i;
      panel.id = 'review-panel-' + i;
      button.setAttribute('role', 'tab');
      button.setAttribute('aria-controls', panel.id);
      panel.setAttribute('role', 'tabpanel');
      panel.setAttribute('aria-labelledby', button.id);
      button.textContent = panel.querySelector('h2').textContent.trim();
      nav.append(button);
      return button;
    });
    function activate(i, focus = false) {
      panels.forEach((panel, index) => {
        panel.hidden = index !== i;
        tabs[index].setAttribute('aria-selected', String(index === i));
        tabs[index].tabIndex = index === i ? 0 : -1;
      });
      if (focus) tabs[i].focus();
    }
    tabs.forEach((tab, i) => {
      tab.addEventListener('click', () => activate(i));
      tab.addEventListener('keydown', event => {
        const next = {ArrowRight: (i+1)%tabs.length, ArrowLeft: (i-1+tabs.length)%tabs.length, Home: 0, End: tabs.length-1}[event.key];
        if (next !== undefined) { event.preventDefault(); activate(next, true); }
      });
    });
    form.insertBefore(nav, panels[0]);
    activate(0);
  }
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
      const tab = document.getElementById(section.getAttribute('aria-labelledby'));
      if (tab) tab.textContent = `${section.querySelector('h2').textContent.trim()} · ${checked} marcados`;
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
