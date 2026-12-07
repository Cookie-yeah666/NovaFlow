(() => {
  'use strict';

  const search = document.querySelector('#changelog-search');
  const dateFilter = document.querySelector('#changelog-date');
  const count = document.querySelector('#changelog-count');
  const empty = document.querySelector('#changelog-empty');
  const entries = [...document.querySelectorAll('[data-log-entry]')];
  if (!search || !dateFilter || !count || !entries.length) return;

  function applyFilters() {
    const query = search.value.trim().toLocaleLowerCase('zh-CN');
    const date = dateFilter.value;
    let visible = 0;
    entries.forEach((entry) => {
      const matchesDate = !date || entry.dataset.date === date;
      const matchesText = !query || entry.textContent.toLocaleLowerCase('zh-CN').includes(query);
      const show = matchesDate && matchesText;
      entry.hidden = !show;
      if (show) visible += 1;
    });
    count.textContent = `共 ${visible} 条更新`;
    if (empty) empty.hidden = visible !== 0;
  }

  search.addEventListener('input', applyFilters);
  dateFilter.addEventListener('change', applyFilters);
  applyFilters();
})();
