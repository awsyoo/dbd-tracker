(() => {
  const tabs = Array.from(document.querySelectorAll('[role="tab"]'));
  function activate(tab, focus = false) {
    for (const item of tabs) {
      const selected = item === tab;
      item.setAttribute('aria-selected', String(selected));
      item.tabIndex = selected ? 0 : -1;
      item.classList.toggle('selected', selected);
      document.getElementById(item.getAttribute('aria-controls')).hidden = !selected;
    }
    if (focus) tab.focus({preventScroll: true});
  }
  tabs.forEach((tab, i) => {
    tab.addEventListener('click', () => activate(tab));
    tab.addEventListener('keydown', event => {
      const offsets = {ArrowRight: 1, ArrowLeft: -1, ArrowDown: 1, ArrowUp: -1};
      let index;
      if (event.key in offsets) index = (i + offsets[event.key] + tabs.length) % tabs.length;
      else if (event.key === 'Home') index = 0;
      else if (event.key === 'End') index = tabs.length - 1;
      else return;
      event.preventDefault();
      activate(tabs[index], true);
    });
  });
  document.querySelectorAll('[data-open-tab]').forEach(link => {
    link.addEventListener('click', event => {
      const tab = tabs.find(item => item.dataset.tab === link.dataset.openTab);
      if (!tab) return;
      event.preventDefault();
      activate(tab, true);
      document.getElementById('preview').scrollIntoView({block: 'start'});
      history.replaceState(null, '', '#preview');
    });
  });
})();
