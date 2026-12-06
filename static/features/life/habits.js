(function () {
  'use strict';

  const API_ROOT = '/api/v1/life';
  const WEEKDAYS = ['周一', '周二', '周三', '周四', '周五', '周六', '周日'];
  const STATE_LABELS = {
    yes: '完成',
    no: '未完成',
    skip: '跳过',
    unknown: '未知',
    auto: '自动完成',
    pending: '待记录',
    missed: '未完成',
    completed: '已完成',
    skipped: '已跳过',
  };

  const state = {
    initialized: false,
    mounted: false,
    loading: false,
    error: '',
    data: null,
    selectedId: '',
    detail: null,
    detailLoading: false,
    selectedIds: new Set(),
    view: 'board',
    mode: 'today',
    inspectorOpen: false,
    days: 7,
    query: '',
    status: 'all',
    sort: 'manual',
    category: '',
    showArchived: false,
    editorHabit: null,
    entryEditor: null,
    settingsOpen: false,
    preferences: {
      single_click: true,
      skip_enabled: true,
      unknown_enabled: false,
      midnight_delay: false,
      first_weekday: 0,
      animations: true,
      hide_completed: false,
      oldest_first: false,
    },
    dragId: '',
    searchTimer: 0,
  };

  function $(selector, root = document) {
    return root.querySelector(selector);
  }

  function $$(selector, root = document) {
    return Array.from(root.querySelectorAll(selector));
  }

  function escapeHtml(value) {
    return String(value ?? '')
      .replaceAll('&', '&amp;')
      .replaceAll('<', '&lt;')
      .replaceAll('>', '&gt;')
      .replaceAll('"', '&quot;')
      .replaceAll("'", '&#039;');
  }

  function localDate(value = new Date()) {
    const year = value.getFullYear();
    const month = String(value.getMonth() + 1).padStart(2, '0');
    const day = String(value.getDate()).padStart(2, '0');
    return `${year}-${month}-${day}`;
  }

  function currentHabitDate() {
    const now = new Date();
    if (state.preferences.midnight_delay && now.getHours() < 3) {
      return addDays(localDate(now), -1);
    }
    return localDate(now);
  }

  function addDays(isoDate, amount) {
    const date = new Date(`${isoDate}T12:00:00`);
    date.setDate(date.getDate() + amount);
    return localDate(date);
  }

  function dateRange(end, days) {
    return Array.from({ length: days }, (_, index) => addDays(end, index - days + 1));
  }

  function dayLabel(value) {
    const date = new Date(`${value}T12:00:00`);
    return String(date.getDate()).padStart(2, '0');
  }

  function weekdayLabel(value) {
    return ['日', '一', '二', '三', '四', '五', '六'][
      new Date(`${value}T12:00:00`).getDay()
    ];
  }

  function request(path, options = {}) {
    return window.StudyForge.api(`${API_ROOT}${path}`, options);
  }

  function toast(message) {
    window.StudyForge?.toast?.(message);
  }

  function celebrate() {
    if (
      !state.preferences.animations
      || window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches
    ) return;
    const layer = document.createElement('div');
    layer.className = 'habit-celebration';
    layer.setAttribute('aria-hidden', 'true');
    for (let index = 0; index < 14; index += 1) {
      const piece = document.createElement('i');
      piece.style.setProperty('--x', `${8 + Math.random() * 84}vw`);
      piece.style.setProperty('--delay', `${Math.random() * 90}ms`);
      piece.style.setProperty('--rotate', `${Math.random() * 220 - 110}deg`);
      piece.style.setProperty('--color', ['#2b6977', '#68aa9a', '#dfb85d', '#c9553c'][index % 4]);
      layer.appendChild(piece);
    }
    document.body.appendChild(layer);
    window.setTimeout(() => layer.remove(), 1150);
  }

  function icon(name) {
    return `<svg aria-hidden="true"><use href="#icon-${name}"></use></svg>`;
  }

  function stateGlyph(value) {
    return {
      yes: '✓',
      auto: '◐',
      skip: '↷',
      no: '×',
      unknown: '?',
    }[value] || '';
  }

  function frequencyMode(habit) {
    const numerator = habit.frequency?.numerator || 1;
    const denominator = habit.frequency?.denominator || 1;
    if (numerator === 1 && denominator === 1) return 'daily';
    if (numerator === 1) return 'every_days';
    if (denominator === 7) return 'per_week';
    if (denominator === 30 || denominator === 31) return 'per_month';
    return 'custom';
  }

  function statusForCell(item, value) {
    if (!value) return 'pending';
    if (Number.isInteger(value.value) && value.value <= 3) {
      return ['no', 'auto', 'yes', 'skip'][value.value + 1] || 'pending';
    }
    return 'yes';
  }

  function renderLoading() {
    return `
      <section class="life-shell habit-workspace" id="habit-root">
        <div class="life-loading-card">
          <span class="life-loading-dot"></span>
          <strong>正在整理习惯工作台</strong>
          <p>读取习惯、历史记录和今日状态。</p>
        </div>
      </section>`;
  }

  function renderError() {
    return `
      <section class="life-shell habit-workspace" id="habit-root">
        <div class="life-loading-card is-error">
          <strong>习惯工作台暂时无法载入</strong>
          <p>${escapeHtml(state.error)}</p>
          <button type="button" class="life-button primary" data-habit-action="retry">重新加载</button>
        </div>
      </section>`;
  }

  function categoryOptions() {
    return (state.data?.categories || []).map((category) => (
      `<option value="${escapeHtml(category)}" ${state.category === category ? 'selected' : ''}>${escapeHtml(category)}</option>`
    )).join('');
  }

  function renderToolbar() {
    const total = state.data?.matched_total ?? state.data?.items.length ?? 0;
    const completed = state.data?.matched_completed ?? (state.data?.items || []).filter((item) => (
      ['completed', 'skipped'].includes(item.today_status)
    )).length;
    const hideLabel = state.preferences.unknown_enabled || state.preferences.skip_enabled
      ? '隐藏已输入'
      : '隐藏已完成';
    const filtersActive = state.category || state.status !== 'all'
      || state.showArchived || state.preferences.hide_completed;
    return `
      <header class="habit-page-head">
        <div class="habit-title-block">
          <span class="habit-date-label">${currentHabitDate()} · 生活 / 记录</span>
          <h1>习惯</h1>
          <p>今天已完成 <strong>${completed}</strong> / ${total} 项。把注意力放在下一件事上。</p>
        </div>
        <div class="habit-head-actions">
          <label class="habit-search">
            ${icon('search')}
            <input type="search" data-habit-search value="${escapeHtml(state.query)}" placeholder="搜索名称、提问或备注">
          </label>
          <button type="button" class="life-button primary" data-habit-action="new">${icon('plus')} 新建习惯</button>
        </div>
      </header>
      <nav class="habit-view-tabs" aria-label="习惯视图">
        <button type="button" data-habit-mode="today" class="${state.mode === 'today' ? 'is-active' : ''}" aria-current="${state.mode === 'today' ? 'page' : 'false'}">今天</button>
        <button type="button" data-habit-mode="history" class="${state.mode === 'history' ? 'is-active' : ''}" aria-current="${state.mode === 'history' ? 'page' : 'false'}">历史记录</button>
        <span>历史记录支持补录与批量管理</span>
      </nav>
      ${state.mode === 'history' || filtersActive ? `
      <div class="habit-toolbar">
        <div class="habit-range" role="group" aria-label="日期范围">
          ${[7, 14, 30].map((days) => `
            <button type="button" data-habit-days="${days}" class="${state.days === days ? 'is-active' : ''}">${days} 天</button>
          `).join('')}
        </div>
        <label><span>分类</span><select data-habit-filter="category">
          <option value="">全部</option>${categoryOptions()}
        </select></label>
        <label><span>状态</span><select data-habit-filter="status">
          ${[
            ['all', '全部'],
            ['pending', '待记录'],
            ['completed', '已完成'],
            ['archived', '已归档'],
          ].map(([value, label]) => `<option value="${value}" ${state.status === value ? 'selected' : ''}>${label}</option>`).join('')}
        </select></label>
        <label><span>排序</span><select data-habit-filter="sort">
          ${[
            ['manual', '手动'],
            ['name', '名称'],
            ['score', '习惯强度'],
            ['status', '今日状态'],
            ['color', '颜色'],
          ].map(([value, label]) => `<option value="${value}" ${state.sort === value ? 'selected' : ''}>${label}</option>`).join('')}
        </select></label>
        <label class="habit-archive-toggle"><input type="checkbox" data-habit-pref="hide_completed" ${state.preferences.hide_completed ? 'checked' : ''}>${hideLabel}</label>
        <label class="habit-archive-toggle"><input type="checkbox" data-habit-filter="showArchived" ${state.showArchived ? 'checked' : ''}>显示归档</label>
        <button type="button" class="life-button secondary ${state.selectedIds.size ? '' : 'is-quiet'}" data-habit-action="bulk-archive" ${state.selectedIds.size ? '' : 'disabled'}>归档所选 ${state.selectedIds.size || ''}</button>
        ${state.selectedIds.size ? '<button type="button" class="life-text-button" data-habit-action="bulk-unarchive">取消归档所选</button>' : ''}
        ${state.selectedIds.size ? `<button type="button" class="life-text-button danger" data-habit-action="bulk-delete">删除所选</button>` : ''}
        <button type="button" class="life-button secondary" data-habit-action="settings">设置</button>
      </div>` : ''}`;
  }

  function renderToday() {
    const items = state.data?.items || [];
    const filtered = state.query || state.category || state.status !== 'all'
      || state.showArchived || state.preferences.hide_completed;
    return `<section class="habit-today-board" aria-label="今天的习惯">
      <header class="habit-today-head"><div><span>每日清单</span><h2>今天要做的事</h2></div><strong>${items.length} 项</strong></header>
      ${items.length ? `<div class="habit-today-list">${items.map((item) => {
        const entry = item.entries?.[currentHabitDate()];
        const status = STATE_LABELS[item.today_status] || '待记录';
        return `<article class="habit-today-card" style="--habit-color:${escapeHtml(item.color)}">
          <span class="habit-today-mark" aria-hidden="true"></span>
          <div class="habit-today-copy"><div class="habit-today-title"><h3>${escapeHtml(item.name)}</h3><span class="habit-today-status ${entry?.state === 'yes' ? 'is-done' : ''}">${escapeHtml(status)}</span></div>
            <p>${escapeHtml(item.question || item.frequency.label)}</p><small>${escapeHtml(item.category || '未分类')} · ${escapeHtml(item.frequency.label)} · 连续 ${item.current_streak || 0} 天</small></div>
          <div class="habit-today-actions">
            ${item.type === 'numerical'
              ? `<button type="button" class="life-button primary" data-habit-action="entry" data-habit-id="${item.id}" data-entry-date="${currentHabitDate()}">${entry?.numeric_value != null ? '修改数值' : '填写数值'}</button>`
              : `<button type="button" class="life-button ${entry?.state === 'yes' ? 'secondary' : 'primary'}" data-habit-action="quick-state" data-state="yes" data-habit-id="${item.id}" ${entry?.state === 'yes' ? 'disabled' : ''}>${entry?.state === 'yes' ? '已完成 ✓' : '标记完成'}</button>`}
            <button type="button" class="life-text-button" data-habit-action="inspect" data-habit-id="${item.id}">详情</button>
          </div>
        </article>`;
      }).join('')}</div>` : `<div class="habit-today-empty"><h3>${filtered ? '当前筛选下没有习惯' : '这里还没有要记录的习惯'}</h3><p>${filtered ? '试试显示全部习惯。' : '从一件容易坚持的小事开始。'}</p><button type="button" class="life-button primary" data-habit-action="${filtered ? 'clear-filters' : 'new'}">${filtered ? '显示全部习惯' : '新建习惯'}</button></div>`}
    </section>`;
  }

  function renderWidgets() {
    const item = state.data?.items.find((habit) => habit.id === state.selectedId);
    if (!item) return '';
    const detail = state.detail;
    const recent = dateRange(currentHabitDate(), 14);
    const todayEntry = item.entries?.[currentHabitDate()];
    const target = detail?.targets?.find((entry) => entry.period === 'day');
    const maxWeekday = detail ? Math.max(1, ...detail.weekday_frequency) : 1;
    return `
      <section class="habit-widget-strip" aria-label="习惯快捷组件">
        <article class="habit-widget widget-checkmark" style="--habit-color:${escapeHtml(item.color)}">
          <header><span>打卡</span><b>${escapeHtml(item.name)}</b></header>
          <button type="button" class="is-${todayEntry?.state || 'empty'}" data-habit-action="quick-state" data-state="${todayEntry?.state === 'yes' ? 'no' : 'yes'}" data-habit-id="${item.id}">
            ${escapeHtml(stateGlyph(todayEntry?.state) || '○')}
          </button>
          <small>${escapeHtml(STATE_LABELS[todayEntry?.state] || '待记录')}</small>
        </article>
        <article class="habit-widget" style="--habit-color:${escapeHtml(item.color)}">
          <header><span>历史</span><b>14 天</b></header>
          <div class="widget-mini-history">
            ${recent.map((value) => `<button type="button" class="is-${item.entries?.[value]?.state || 'empty'}" data-habit-entry data-habit-id="${item.id}" data-entry-date="${value}" title="${value}"></button>`).join('')}
          </div>
        </article>
        <article class="habit-widget" style="--habit-color:${escapeHtml(item.color)}">
          <header><span>强度</span><b>长期稳定</b></header>
          <div class="widget-score"><span style="--score:${Number(item.score) || 0}"><i></i></span><strong>${Number(item.score || 0).toFixed(0)}%</strong></div>
        </article>
        <article class="habit-widget" style="--habit-color:${escapeHtml(item.color)}">
          <header><span>连续</span><b>连续记录</b></header>
          <div class="widget-streak"><strong>${item.current_streak || 0}</strong><span>天</span></div>
        </article>
        <article class="habit-widget" style="--habit-color:${escapeHtml(item.color)}">
          <header><span>星期频率</span><b>星期节奏</b></header>
          <div class="widget-weekdays">
            ${(detail?.weekday_frequency || [0,0,0,0,0,0,0]).map((value, index) => `<i style="--value:${Math.max(3, value / maxWeekday * 36)}px"></i>`).join('')}
          </div>
        </article>
        <article class="habit-widget" style="--habit-color:${escapeHtml(item.color)}">
          <header><span>目标</span><b>${escapeHtml(item.unit || '完成次数')}</b></header>
          <div class="widget-target">
            <strong>${target ? target.value : 0}</strong>
            <span>/ ${target ? target.target : (item.type === 'boolean' ? 1 : item.target_value)}</span>
            <i style="--ratio:${target && target.target > 0 ? Math.min(100, target.value / target.target * 100) : 0}%"></i>
          </div>
        </article>
      </section>`;
  }

  function renderCell(item, entryDate) {
    const entry = item.entries?.[entryDate];
    if (item.type === 'numerical') {
      const numeric = entry?.numeric_value;
      const value = numeric != null ? `${Number(numeric.toFixed(2))}` : '';
      return `
        <button type="button" class="habit-day-cell is-numerical ${entry ? `is-${entry.state}` : ''}"
          data-habit-entry data-habit-id="${item.id}" data-entry-date="${entryDate}"
          title="${escapeHtml(entryDate)}${entry?.notes ? ` · ${entry.notes}` : ''}">
          <strong>${escapeHtml(value)}</strong>
          <small>${escapeHtml(value ? item.unit : '')}</small>
        </button>`;
    }
    return `
      <button type="button" class="habit-day-cell is-${entry?.state || 'empty'} ${entryDate === currentHabitDate() ? 'is-today' : ''}"
        data-habit-entry data-habit-id="${item.id}" data-entry-date="${entryDate}"
        title="${escapeHtml(entryDate)}${entry?.notes ? ` · ${entry.notes}` : ''}">
        ${escapeHtml(stateGlyph(entry?.state))}
      </button>`;
  }

  function renderHabitRow(item, dates) {
    const selected = state.selectedId === item.id;
    const checked = state.selectedIds.has(item.id);
    return `
      <article class="habit-row ${selected ? 'is-selected' : ''} ${item.archived ? 'is-archived' : ''}"
        data-habit-id="${item.id}" draggable="true" style="--habit-color:${escapeHtml(item.color)}">
        <label class="habit-select" title="选择习惯">
          <input type="checkbox" data-habit-select="${item.id}" ${checked ? 'checked' : ''}>
        </label>
        <div class="habit-name-cell">
          <span class="habit-score-ring" style="--score:${Number(item.score) || 0}"><i></i></span>
          <div>
            <strong>${escapeHtml(item.name)}</strong>
            <span>${escapeHtml(item.frequency.label)}${item.unit ? ` · ${escapeHtml(item.unit)}` : ''}${item.archived ? ' · 已归档' : ''}</span>
          </div>
        </div>
        <div class="habit-number-cell">
          <strong>${Number(item.score || 0).toFixed(0)}</strong>
          <span>强度</span>
        </div>
        <div class="habit-number-cell">
          <strong>${item.current_streak || 0}</strong>
          <span>连续</span>
        </div>
        ${dates.map((entryDate) => renderCell(item, entryDate)).join('')}
        <button type="button" class="habit-more" data-habit-action="inspect" data-habit-id="${item.id}" aria-label="查看详情">···</button>
      </article>`;
  }

  function renderTable() {
    const dates = dateRange(state.data.end, state.days);
    if (!state.preferences.oldest_first) dates.reverse();
    const items = state.data.items || [];
    const groups = new Map();
    for (const item of items) {
      const category = item.category || '未分类';
      if (!groups.has(category)) groups.set(category, []);
      groups.get(category).push(item);
    }
    const header = `
      <div class="habit-table-head" style="--days:${dates.length}">
        <span></span><span>习惯</span><span>强度</span><span>连续</span>
        ${dates.map((value) => `<span class="${value === currentHabitDate() ? 'is-today' : ''}"><small>周${weekdayLabel(value)}</small><b>${dayLabel(value)}</b></span>`).join('')}
        <span></span>
      </div>`;
    const rows = [];
    for (const [category, group] of groups.entries()) {
      rows.push(`
        <div class="habit-category-row" style="--days:${dates.length}">
          <span>${escapeHtml(category)}</span>
          <span class="habit-category-actions">
            <small>${group.length} 项</small>
            ${category !== '未分类' ? `<button type="button" data-habit-action="rename-category" data-category="${escapeHtml(category)}">重命名</button>` : ''}
          </span>
        </div>`);
      rows.push(...group.map((item) => renderHabitRow(item, dates)));
    }
    const hasMatchedHabits = (state.data?.matched_total || 0) > 0;
    return `
      <section class="habit-board">
        <div class="habit-history-hint"><strong>历史记录</strong><span>点击日期可补录；左右滑动查看更多日期</span></div>
        <div class="habit-table-scroll">
          <div class="habit-table" style="--days:${dates.length}">
            ${header}
            ${rows.length ? rows.join('') : `
              <div class="habit-empty-board">
                <strong>${hasMatchedHabits ? '当前筛选下没有习惯' : '还没有习惯'}</strong>
                <p>${hasMatchedHabits ? '今天要做的可能已经处理完，或当前状态筛选隐藏了它们。' : '从一个小到不可能失败的动作开始。'}</p>
                <button type="button" class="life-button ${hasMatchedHabits ? 'secondary' : 'primary'}" data-habit-action="${hasMatchedHabits ? 'clear-filters' : 'new'}">${hasMatchedHabits ? '显示全部习惯' : '新建第一个习惯'}</button>
              </div>`}
          </div>
        </div>
      </section>`;
  }

  function renderTargetRows(detail) {
    if (!detail) return '';
    return detail.targets.map((item) => {
      const ratio = item.target > 0 ? Math.min(100, item.value / item.target * 100) : 0;
      return `
        <div class="habit-target-row">
          <span>${({ day: '今日', week: '本周', month: '本月', quarter: '本季度', year: '今年' })[item.period]}</span>
          <div><i style="--ratio:${ratio}%"></i></div>
          <strong>${Number(item.value).toFixed(item.value % 1 ? 1 : 0)} / ${Number(item.target).toFixed(item.target % 1 ? 1 : 0)}</strong>
        </div>`;
    }).join('');
  }

  function renderInspector() {
    const item = state.data?.items.find((entry) => entry.id === state.selectedId);
    if (!item) {
      return `
        <aside class="habit-inspector">
          <div class="habit-inspector-empty">
            ${icon('calendar')}
            <strong>选择一个习惯</strong>
            <p>点击左侧任意习惯，查看今日操作、规则和统计。</p>
          </div>
        </aside>`;
    }
    const detail = state.detail;
    const todayEntry = item.entries?.[currentHabitDate()];
    const quickStates = [
      'yes',
      ...(state.preferences.skip_enabled ? ['skip'] : []),
      'no',
      ...(state.preferences.unknown_enabled ? ['unknown'] : []),
    ];
    return `
      <aside class="habit-inspector" id="habit-inspector" style="--habit-color:${escapeHtml(item.color)}">
        <header class="habit-inspector-head">
          <div class="habit-inspector-title">
            <span class="habit-color-dot"></span>
            <div><span>当前习惯</span><h2>${escapeHtml(item.name)}</h2></div>
          </div>
          <div class="habit-inspector-actions">
            <button type="button" class="life-button secondary" data-habit-action="edit" data-habit-id="${item.id}">编辑</button>
            <button type="button" class="life-text-button" data-habit-action="close-inspector">收起</button>
          </div>
        </header>
        <p class="habit-question">${escapeHtml(item.question || '今天完成了吗？')}</p>
        <div class="habit-meta-grid">
          <div><span>频率</span><strong>${escapeHtml(item.frequency.label)}</strong></div>
          <div><span>分类</span><strong>${escapeHtml(item.category || '未分类')}</strong></div>
          <div><span>提醒</span><strong>${item.reminder ? `${String(item.reminder.hour).padStart(2, '0')}:${String(item.reminder.minute).padStart(2, '0')}` : '未设置'}</strong></div>
          <div><span>今日</span><strong>${escapeHtml(STATE_LABELS[item.today_status] || item.today_status)}</strong></div>
        </div>
        <section class="habit-inspector-section">
          <div class="habit-section-title"><h3>今天</h3><button type="button" class="life-text-button" data-habit-action="entry" data-habit-id="${item.id}" data-entry-date="${currentHabitDate()}">填写备注</button></div>
          ${item.type === 'numerical' ? `
            <form class="habit-quick-number" data-habit-form="quick-number" data-habit-id="${item.id}">
              <input type="number" step="0.01" min="0" name="numeric_value" value="${todayEntry?.numeric_value ?? ''}" placeholder="0">
              <span>${escapeHtml(item.unit || '')}</span>
              <button type="submit" class="life-button primary">记录</button>
            </form>` : `
            <div class="habit-state-actions">
              ${quickStates.map((status) => `
                <button type="button" data-habit-action="quick-state" data-state="${status}" data-habit-id="${item.id}" class="${todayEntry?.state === status ? 'is-active' : ''}">
                  <b>${stateGlyph(status)}</b><span>${STATE_LABELS[status]}</span>
                </button>`).join('')}
            </div>`}
        </section>
        <section class="habit-inspector-section">
          <div class="habit-section-title"><h3>节奏</h3><span>${detail ? `${detail.overview.score}% 强度` : '统计中'}</span></div>
          ${detail ? `
            <div class="habit-inspector-stats">
              <div><strong>${detail.overview.current_streak}</strong><span>当前连续</span></div>
              <div><strong>${detail.streaks[0]?.length || 0}</strong><span>最佳连续</span></div>
              <div><strong>${detail.overview.total_completions}</strong><span>累计完成</span></div>
            </div>
            <div class="habit-target-list">${renderTargetRows(detail)}</div>` : '<p class="habit-muted">正在计算当前记录。</p>'}
        </section>
        <section class="habit-inspector-section">
          <div class="habit-section-title"><h3>记录</h3><button type="button" class="life-text-button" data-habit-action="archive" data-habit-id="${item.id}">${item.archived ? '取消归档' : '归档'}</button></div>
          <button type="button" class="habit-analysis-button" data-habit-action="analysis">
            <span><strong>查看完整分析</strong><small>强度、历史、连续与星期分布</small></span>
            ${icon('arrow')}
          </button>
        </section>
      </aside>`;
  }

  function renderEditor() {
    if (!state.editorHabit) return '';
    const habit = state.editorHabit === 'new' ? null : state.editorHabit;
    const mode = habit ? frequencyMode(habit) : 'daily';
    const type = habit?.type || 'boolean';
    const reminder = habit?.reminder;
    return `
      <div class="habit-overlay" data-habit-close-editor>
        <form class="habit-editor" data-habit-form="habit" data-habit-id="${habit?.id || ''}">
          <header>
            <div><span class="habit-form-kicker">${habit ? '调整规则与提醒' : '从一个可执行的小目标开始'}</span><h2>${habit ? '编辑习惯' : '新建习惯'}</h2></div>
            <button type="button" class="habit-close" data-habit-action="close-editor">×</button>
          </header>
          <div class="habit-editor-grid">
            <label><span>类型</span><select name="type">
              <option value="boolean" ${type === 'boolean' ? 'selected' : ''}>是 / 否</option>
              <option value="numerical" ${type === 'numerical' ? 'selected' : ''}>量化记录</option>
            </select></label>
            <label><span>颜色</span><input type="color" name="color" value="${escapeHtml(habit?.color || '#2D7560')}"></label>
            <label class="wide"><span>名称</span><input name="name" maxlength="80" required value="${escapeHtml(habit?.name || '')}" placeholder="例如：阅读 20 页"></label>
            <label class="wide"><span>提问</span><input name="question" maxlength="300" value="${escapeHtml(habit?.question || '')}" placeholder="例如：今天阅读了吗？"></label>
            <label><span>分类</span><input name="category" maxlength="60" value="${escapeHtml(habit?.category || '')}" placeholder="学习 / 健康 / 生活"></label>
            <label><span>频率模式</span><select name="frequency_mode">
              <option value="daily" ${mode === 'daily' ? 'selected' : ''}>每天</option>
              <option value="every_days" ${mode === 'every_days' ? 'selected' : ''}>每 X 天</option>
              <option value="per_week" ${mode === 'per_week' ? 'selected' : ''}>每周 X 次</option>
              <option value="per_month" ${mode === 'per_month' ? 'selected' : ''}>每月 X 次</option>
              <option value="custom" ${mode === 'custom' ? 'selected' : ''}>X 天完成 Y 次</option>
            </select></label>
            <label><span>频率次数 X</span><input type="number" name="frequency_n" min="1" value="${habit?.frequency?.numerator || 1}"></label>
            <label><span>频率天数 Y</span><input type="number" name="frequency_d" min="1" value="${habit?.frequency?.denominator || 1}"></label>
            <div class="habit-numerical-fields ${type === 'numerical' ? '' : 'is-hidden'}">
              <label><span>目标值</span><input type="number" name="target_value" min="0" step="0.01" value="${habit?.target_value || 0}"></label>
              <label><span>单位</span><input name="unit" maxlength="30" value="${escapeHtml(habit?.unit || '')}" placeholder="页 / 公里 / 分钟"></label>
              <label><span>目标方向</span><select name="target_type">
                <option value="at_least" ${(habit?.target_type || 'at_least') === 'at_least' ? 'selected' : ''}>至少达到</option>
                <option value="at_most" ${habit?.target_type === 'at_most' ? 'selected' : ''}>最多不超过</option>
              </select></label>
            </div>
            <label><span>提醒时间</span><input type="time" name="reminder_time" value="${reminder ? `${String(reminder.hour).padStart(2, '0')}:${String(reminder.minute).padStart(2, '0')}` : ''}"></label>
            <fieldset class="wide habit-weekdays"><legend>提醒星期</legend>
              ${WEEKDAYS.map((label, index) => `<label><input type="checkbox" name="reminder_days" value="${index}" ${ !reminder || reminder.days.includes(index) ? 'checked' : ''}><span>${label}</span></label>`).join('')}
            </fieldset>
            <label class="wide"><span>说明</span><textarea name="description" maxlength="3000" rows="3" placeholder="为什么建立它，或者执行时要注意什么">${escapeHtml(habit?.description || '')}</textarea></label>
          </div>
          <footer>
            <button type="button" class="life-button secondary" data-habit-action="close-editor">取消</button>
            <button type="submit" class="life-button primary">${habit ? '保存修改' : '创建习惯'}</button>
          </footer>
        </form>
      </div>`;
  }

  function renderEntryEditor() {
    const editor = state.entryEditor;
    if (!editor) return '';
    const item = state.data.items.find((habit) => habit.id === editor.habitId);
    if (!item) return '';
    const entry = item.entries?.[editor.date] || {};
    const entryStates = [
      'yes',
      ...(state.preferences.skip_enabled ? ['skip'] : []),
      'no',
      ...(state.preferences.unknown_enabled ? ['unknown'] : []),
    ];
    return `
      <div class="habit-overlay" data-habit-close-entry>
        <form class="habit-entry-editor" data-habit-form="entry" data-habit-id="${item.id}" data-entry-date="${editor.date}">
          <header>
            <div><span class="habit-form-kicker">${escapeHtml(editor.date)} · 补充记录</span><h2>${escapeHtml(item.name)}</h2></div>
            <button type="button" class="habit-close" data-habit-action="close-entry">×</button>
          </header>
          ${item.type === 'numerical' ? `
            <label><span>记录值 ${item.unit ? `（${escapeHtml(item.unit)}）` : ''}</span><input type="number" name="numeric_value" min="0" step="0.01" value="${entry.numeric_value ?? ''}"></label>` : `
            <div class="habit-state-actions large">
              ${entryStates.map((status) => `
                <label class="${entry.state === status ? 'is-active' : ''}"><input type="radio" name="state" value="${status}" ${entry.state === status ? 'checked' : ''}><b>${stateGlyph(status)}</b><span>${STATE_LABELS[status]}</span></label>`).join('')}
            </div>`}
          <label><span>当天备注</span><textarea name="notes" rows="4" maxlength="3000" placeholder="记录完成情况、原因或感受">${escapeHtml(entry.notes || '')}</textarea></label>
          <footer>
            <button type="button" class="life-button secondary" data-habit-action="close-entry">取消</button>
            <button type="submit" class="life-button primary">保存记录</button>
          </footer>
        </form>
      </div>`;
  }

  function renderSettings() {
    if (!state.settingsOpen) return '';
    const prefs = state.preferences;
    return `
      <div class="habit-overlay" data-habit-close-settings>
        <form class="habit-entry-editor habit-settings" data-habit-form="settings">
          <header>
            <div><span class="habit-form-kicker">记录方式与数据迁移</span><h2>习惯设置</h2></div>
            <button type="button" class="habit-close" data-habit-action="close-settings">×</button>
          </header>
          <div class="habit-settings-list">
            <label><span><b>单击切换记录</b><small>关闭后，单击日期会打开完整记录框。</small></span><input type="checkbox" name="single_click" ${prefs.single_click ? 'checked' : ''}></label>
            <label><span><b>启用跳过状态</b><small>跳过不降低强度，也不中断连续记录。</small></span><input type="checkbox" name="skip_enabled" ${prefs.skip_enabled ? 'checked' : ''}></label>
            <label><span><b>区分未记录与未完成</b><small>开启后，日期状态切换会包含未知问号。</small></span><input type="checkbox" name="unknown_enabled" ${prefs.unknown_enabled ? 'checked' : ''}></label>
            <label><span><b>凌晨 3 点切换新一天</b><small>适合经常在午夜后入睡的用户。</small></span><input type="checkbox" name="midnight_delay" ${prefs.midnight_delay ? 'checked' : ''}></label>
            <label><span><b>彩纸庆祝动画</b><small>完成记录时提供轻量反馈。</small></span><input type="checkbox" name="animations" ${prefs.animations ? 'checked' : ''}></label>
            <label><span><b>日期从旧到新</b><small>关闭时最新日期在左侧，便于快速完成今天。</small></span><input type="checkbox" name="oldest_first" ${prefs.oldest_first ? 'checked' : ''}></label>
            <label><span><b>一周起始日</b><small>用于统计周期和星期图。</small></span>
              <select name="first_weekday">${WEEKDAYS.map((label, index) => `<option value="${index}" ${prefs.first_weekday === index ? 'selected' : ''}>${label}</option>`).join('')}</select>
            </label>
          </div>
          <div class="habit-notification-setting">
            <div><strong>桌面提醒</strong><p>设置习惯提醒时间后，在浏览器或 Desktop 打开时发送系统通知。</p></div>
            <button type="button" class="life-button secondary" data-habit-action="enable-notifications">开启通知权限</button>
          </div>
          <div class="habit-data-actions">
            <div><strong>数据与迁移</strong><p>JSON 可完整恢复本工作台；CSV 用于表格分析；支持导入 Loop、Tickmate、Rewire 数据库和 HabitBull CSV。</p></div>
            <div>
              <button type="button" class="life-button secondary" data-habit-action="export-json">导出 JSON</button>
              <button type="button" class="life-button secondary" data-habit-action="export-csv">导出 CSV</button>
              <label class="life-button secondary habit-import-button">导入 JSON<input type="file" accept=".json,application/json" data-habit-import-json></label>
              <label class="life-button secondary habit-import-button">导入习惯数据<input type="file" accept=".db,.sqlite,.csv,application/vnd.sqlite3,text/csv" data-habit-import></label>
            </div>
          </div>
          <footer>
            <button type="button" class="life-button secondary" data-habit-action="close-settings">取消</button>
            <button type="submit" class="life-button primary">保存设置</button>
          </footer>
        </form>
      </div>`;
  }

  function sparkline(values) {
    if (!values.length) return '<div class="habit-chart-empty">还没有强度趋势</div>';
    if (values.length === 1) {
      return `<div class="habit-chart-empty"><strong>首个记录已建立</strong><span>继续记录后显示强度变化趋势</span></div>`;
    }
    const width = 620;
    const height = 150;
    const max = Math.max(100, ...values);
    const points = values.map((value, index) => {
      const x = values.length === 1 ? width / 2 : index / (values.length - 1) * width;
      const y = height - (value / max * (height - 20)) - 10;
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    }).join(' ');
    const dots = values.map((value, index) => {
      const x = values.length === 1 ? width / 2 : index / (values.length - 1) * width;
      const y = height - (value / max * (height - 20)) - 10;
      return `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="4"></circle>`;
    }).join('');
    return `<svg class="habit-sparkline" viewBox="0 0 ${width} ${height}" preserveAspectRatio="none"><polyline points="${points}"></polyline>${dots}</svg>`;
  }

  function renderAnalysis() {
    const detail = state.detail;
    const item = state.data.items.find((habit) => habit.id === state.selectedId);
    if (!detail || !item) return renderLoading();
    const values = detail.scores.map((entry) => entry.value);
    const history = detail.history.slice(-90);
    const maxBar = Math.max(1, ...detail.bars.map((entry) => Number(entry.value)));
    const maxWeekday = Math.max(1, ...detail.weekday_frequency);
    return `
      <section class="habit-analysis" style="--habit-color:${escapeHtml(item.color)}">
        <div class="habit-analysis-head">
          <button type="button" class="life-back-button" data-habit-action="back">← 返回习惯总表</button>
          <button type="button" class="life-button secondary" data-habit-action="edit" data-habit-id="${item.id}">编辑习惯</button>
        </div>
        <div class="habit-analysis-hero">
          <span class="habit-analysis-kicker">${escapeHtml(item.frequency.label)} · ${escapeHtml(item.category || '未分类')}</span>
          <h1>${escapeHtml(item.name)}</h1>
          <p>${escapeHtml(item.question || '今天完成了吗？')}</p>
        </div>
        <section class="habit-analysis-card">
          <header><h2>总览</h2><span>当前强度 ${detail.overview.score}%</span></header>
          <div class="habit-analysis-stats">
            <div><strong>${detail.overview.score}%</strong><span>习惯强度</span></div>
            <div><strong>${detail.overview.month_diff >= 0 ? '+' : ''}${detail.overview.month_diff}%</strong><span>较上月</span></div>
            <div><strong>${detail.overview.year_diff >= 0 ? '+' : ''}${detail.overview.year_diff}%</strong><span>较去年</span></div>
            <div><strong>${detail.overview.current_streak}</strong><span>当前连续</span></div>
            <div><strong>${detail.streaks[0]?.length || 0}</strong><span>最佳连续</span></div>
            <div><strong>${detail.overview.total_completions}</strong><span>累计完成</span></div>
          </div>
        </section>
        <section class="habit-analysis-card">
          <header><h2>目标</h2><span>${escapeHtml(item.unit || '完成次数')}</span></header>
          <div class="habit-target-list large">${renderTargetRows(detail)}</div>
        </section>
        <section class="habit-analysis-card">
          <header><h2>强度</h2><span>习惯强度趋势</span></header>
          ${sparkline(values)}
        </section>
        <section class="habit-analysis-card">
          <header><h2>完成记录</h2><span>按月汇总</span></header>
          <div class="habit-bar-chart">
            ${detail.bars.map((bar) => `<div><i style="--value:${Math.max(3, Number(bar.value) / maxBar * 118)}px"></i><span>${bar.period.slice(5)}</span><b>${bar.value}</b></div>`).join('') || '<p class="habit-muted">还没有完成记录。</p>'}
          </div>
        </section>
        <section class="habit-analysis-card">
          <header><h2>日历</h2><span>最近 90 天</span></header>
          <div class="habit-history-grid">
            ${history.map((entry) => `<button type="button" class="is-${entry.state}" data-habit-entry data-habit-id="${item.id}" data-entry-date="${entry.date}" title="${entry.date} ${escapeHtml(entry.notes)}">${entry.numeric_value ?? stateGlyph(entry.state) ?? dayLabel(entry.date)}</button>`).join('')}
          </div>
        </section>
        <section class="habit-analysis-card">
          <header><h2>最佳连续</h2><span>历史最佳十段</span></header>
          <div class="habit-streak-list">
            ${detail.streaks.map((streak, index) => `<div><span>${String(index + 1).padStart(2, '0')}</span><strong>${streak.length} 天</strong><small>${streak.start} → ${streak.end}</small></div>`).join('') || '<p class="habit-muted">还没有连续记录。</p>'}
          </div>
        </section>
        <section class="habit-analysis-card">
          <header><h2>星期频率</h2><span>你通常在哪些日子更稳定</span></header>
          <div class="habit-weekday-chart">
            ${detail.weekday_frequency.map((value, index) => `<div><i style="--value:${Math.max(3, value / maxWeekday * 118)}px"></i><span>${['一','二','三','四','五','六','日'][index]}</span><b>${Number(value.toFixed(1))}</b></div>`).join('')}
          </div>
        </section>
      </section>`;
  }

  function render() {
    if (state.loading && !state.data) return renderLoading();
    if (state.error) return renderError();
    if (!state.data) return renderLoading();
    if (state.view === 'analysis') {
      return `<section class="life-shell habit-workspace" id="habit-root">${renderAnalysis()}${renderEntryEditor()}${renderEditor()}${renderSettings()}</section>`;
    }
    const showInspector = state.selectedId && state.inspectorOpen;
    return `
      <section class="life-shell habit-workspace is-board" id="habit-root">
        ${renderToolbar()}
        <div class="habit-layout ${showInspector ? '' : 'is-empty'}">
          ${state.mode === 'today' ? renderToday() : renderTable()}
          ${showInspector ? renderInspector() : ''}
        </div>
        ${showInspector ? `<details class="habit-detail-metrics"><summary>所选习惯的详细数据</summary>${renderWidgets()}</details>` : ''}
        ${renderEntryEditor()}
        ${renderEditor()}
        ${renderSettings()}
      </section>`;
  }

  function paint() {
    const root = $('#view-root');
    if (!root) return;
    root.innerHTML = `<section class="view-page view-page-life">${render()}</section>`;
  }

  function queryString() {
    const params = new URLSearchParams({
      days: String(state.days),
      query: state.query,
      category: state.category,
      status: state.status,
      sort: state.sort,
      show_archived: String(state.showArchived),
      hide_completed: String(state.preferences.hide_completed),
      hide_entered: String(
        state.preferences.hide_completed
        && (state.preferences.skip_enabled || state.preferences.unknown_enabled)
      ),
      end: currentHabitDate(),
    });
    return `/habits?${params.toString()}`;
  }

  async function loadList() {
    state.loading = true;
    state.error = '';
    paint();
    try {
      state.data = await request(queryString());
      if (!state.selectedId || !state.data.items.some((item) => item.id === state.selectedId)) {
        state.selectedId = state.data.items[0]?.id || '';
      }
      state.selectedIds = new Set(
        [...state.selectedIds].filter((id) => state.data.items.some((item) => item.id === id)),
      );
      if (state.selectedId) await loadDetail(state.selectedId, false);
      else state.detail = null;
    } catch (error) {
      state.error = error?.message || '习惯数据加载失败';
    } finally {
      state.loading = false;
      paint();
      scheduleReminders();
    }
  }

  async function loadDetail(habitId, repaint = true) {
    state.detailLoading = true;
    try {
      state.detail = await request(`/habits/${encodeURIComponent(habitId)}/detail?end=${currentHabitDate()}`);
    } catch {
      state.detail = null;
    } finally {
      state.detailLoading = false;
      if (repaint) paint();
    }
  }

  async function setEntry(habitId, entryDate, payload) {
    await request(
      `/habits/${encodeURIComponent(habitId)}/entries/${encodeURIComponent(entryDate)}`,
      { method: 'PUT', body: payload },
    );
    const isToday = entryDate === currentHabitDate();
    state.selectedId = habitId;
    await loadList();
    if (isToday) state.selectedId = habitId;
    paint();
    if (payload.state === 'yes') celebrate();
  }

  function nextBooleanState(current) {
    if (!current) return 'yes';
    if (current === 'yes') return state.preferences.skip_enabled ? 'skip' : 'no';
    if (current === 'skip') return 'no';
    if (current === 'no' && state.preferences.unknown_enabled) return 'unknown';
    return 'yes';
  }

  async function loadHabitForEdit(habitId) {
    try {
      state.editorHabit = await request(`/habits/${encodeURIComponent(habitId)}`);
    } catch (error) {
      toast(error?.message || '习惯加载失败');
      return;
    }
    paint();
  }

  function payloadFromHabitForm(form) {
    const data = new FormData(form);
    const mode = String(data.get('frequency_mode') || 'daily');
    let numerator = Number(data.get('frequency_n') || 1);
    let denominator = Number(data.get('frequency_d') || 1);
    if (mode === 'daily') [numerator, denominator] = [1, 1];
    if (mode === 'every_days') [numerator, denominator] = [1, Math.max(1, denominator)];
    if (mode === 'per_week') denominator = 7;
    if (mode === 'per_month') denominator = 30;
    const reminderTime = String(data.get('reminder_time') || '');
    const reminderDays = data.getAll('reminder_days').map(Number);
    return {
      name: String(data.get('name') || ''),
      type: String(data.get('type') || 'boolean'),
      question: String(data.get('question') || ''),
      description: String(data.get('description') || ''),
      color: String(data.get('color') || '#2D7560'),
      category: String(data.get('category') || ''),
      frequency_numerator: Math.max(1, numerator),
      frequency_denominator: Math.max(1, denominator),
      target_value: Number(data.get('target_value') || 0),
      target_type: String(data.get('target_type') || 'at_least'),
      unit: String(data.get('unit') || ''),
      reminder: reminderTime ? {
        hour: Number(reminderTime.slice(0, 2)),
        minute: Number(reminderTime.slice(3, 5)),
        days: reminderDays,
      } : null,
    };
  }

  async function saveHabitForm(form) {
    const habitId = form.dataset.habitId;
    const payload = payloadFromHabitForm(form);
    const saved = await request(
      habitId ? `/habits/${encodeURIComponent(habitId)}` : '/habits',
      { method: habitId ? 'PATCH' : 'POST', body: payload },
    );
    state.editorHabit = null;
    state.selectedId = saved.id;
    state.detail = null;
    toast(habitId ? '习惯已更新。' : '习惯已创建。');
    await loadList();
  }

  async function saveEntryForm(form) {
    const data = new FormData(form);
    const item = state.data.items.find((habit) => habit.id === form.dataset.habitId);
    const payload = {
      state: item?.type === 'numerical' ? 'yes' : String(data.get('state') || 'yes'),
      notes: String(data.get('notes') || ''),
      numeric_value: item?.type === 'numerical' && data.get('numeric_value') !== ''
        ? Number(data.get('numeric_value'))
        : null,
    };
    state.entryEditor = null;
    await setEntry(form.dataset.habitId, form.dataset.entryDate, payload);
    toast('记录已保存。');
  }

  async function saveQuickNumber(form) {
    const numeric = Number(new FormData(form).get('numeric_value'));
    await setEntry(form.dataset.habitId, currentHabitDate(), {
      state: 'yes',
      numeric_value: numeric,
      notes: '',
    });
    toast('数值已记录。');
  }

  async function saveSettingsForm(form) {
    const data = new FormData(form);
    const payload = {
      single_click: data.has('single_click'),
      skip_enabled: data.has('skip_enabled'),
      unknown_enabled: data.has('unknown_enabled'),
      midnight_delay: data.has('midnight_delay'),
      first_weekday: Number(data.get('first_weekday') || 0),
      animations: data.has('animations'),
      hide_completed: state.preferences.hide_completed,
      oldest_first: data.has('oldest_first'),
    };
    state.preferences = await request('/habits/preferences', {
      method: 'PUT',
      body: payload,
    });
    state.settingsOpen = false;
    toast('习惯设置已保存。');
    await loadList();
  }

  function readFileBase64(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => {
        const bytes = new Uint8Array(reader.result);
        let binary = '';
        const chunkSize = 0x8000;
        for (let index = 0; index < bytes.length; index += chunkSize) {
          binary += String.fromCharCode(...bytes.subarray(index, index + chunkSize));
        }
        resolve(btoa(binary));
      };
      reader.onerror = () => reject(reader.error || new Error('文件读取失败'));
      reader.readAsArrayBuffer(file);
    });
  }

  function scheduleReminders() {
    if (!('Notification' in window) || Notification.permission !== 'granted') return;
    const now = new Date();
    for (const habit of state.data?.items || []) {
      if (!habit.reminder || habit.archived) continue;
      const day = (now.getDay() + 6) % 7;
      if (!habit.reminder.days.includes(day)) continue;
      const target = new Date(now);
      target.setHours(habit.reminder.hour, habit.reminder.minute, 0, 0);
      const delay = target.getTime() - now.getTime();
      if (delay <= 0 || delay > 24 * 60 * 60 * 1000) continue;
      window.setTimeout(() => {
        new Notification(habit.name, {
          body: habit.question || '今天完成了吗？',
          tag: `habit-${habit.id}-${currentHabitDate()}`,
        });
      }, delay);
    }
  }

  async function handleClick(event) {
    const mode = event.target.closest('[data-habit-mode]');
    if (mode) {
      state.mode = mode.dataset.habitMode;
      if (state.mode === 'today') state.inspectorOpen = false;
      paint();
      return;
    }
    if (event.target.matches('[data-habit-close-editor]')) {
      state.editorHabit = null;
      paint();
      return;
    }
    if (event.target.matches('[data-habit-close-entry]')) {
      state.entryEditor = null;
      paint();
      return;
    }
    if (event.target.matches('[data-habit-close-settings]')) {
      state.settingsOpen = false;
      paint();
      return;
    }
    const action = event.target.closest('[data-habit-action]');
    if (action) {
      const kind = action.dataset.habitAction;
      if (kind === 'retry') return loadList();
      if (kind === 'clear-filters') {
        state.query = '';
        state.status = 'all';
        state.category = '';
        state.showArchived = false;
        if (state.preferences.hide_completed) {
          state.preferences = await request('/habits/preferences', {
            method: 'PUT',
            body: { hide_completed: false },
          });
        }
        await loadList();
        return;
      }
      if (kind === 'new') {
        state.editorHabit = 'new';
        paint();
        return;
      }
      if (kind === 'close-editor') {
        state.editorHabit = null;
        paint();
        return;
      }
      if (kind === 'close-entry') {
        state.entryEditor = null;
        paint();
        return;
      }
      if (kind === 'settings') {
        state.settingsOpen = true;
        paint();
        return;
      }
      if (kind === 'close-settings') {
        state.settingsOpen = false;
        paint();
        return;
      }
      if (kind === 'enable-notifications') {
        if (!('Notification' in window)) {
          toast('当前环境不支持桌面通知。');
          return;
        }
        const permission = await Notification.requestPermission();
        toast(permission === 'granted' ? '桌面通知已开启。' : '未获得桌面通知权限。');
        scheduleReminders();
        return;
      }
      if (kind === 'export-json' || kind === 'export-csv') {
        const extension = kind === 'export-json' ? 'json' : 'csv';
        const anchor = document.createElement('a');
        anchor.href = `${API_ROOT}/habits/export.${extension}`;
        anchor.download = `studyforge-habits.${extension === 'json' ? 'json' : 'zip'}`;
        anchor.click();
        return;
      }
      if (kind === 'edit') return loadHabitForEdit(action.dataset.habitId);
      if (kind === 'close-inspector') {
        state.inspectorOpen = false;
        paint();
        return;
      }
      if (kind === 'inspect') {
        state.selectedId = action.dataset.habitId;
        state.inspectorOpen = true;
        await loadDetail(state.selectedId);
        if (window.innerWidth <= 1180) {
          requestAnimationFrame(() => $('#habit-inspector')?.scrollIntoView({ behavior: 'smooth', block: 'start' }));
        }
        return;
      }
      if (kind === 'entry') {
        state.entryEditor = { habitId: action.dataset.habitId, date: action.dataset.entryDate };
        paint();
        return;
      }
      if (kind === 'quick-state') {
        const habit = state.data.items.find((item) => item.id === action.dataset.habitId);
        const notes = habit?.entries?.[currentHabitDate()]?.notes || '';
        await setEntry(action.dataset.habitId, currentHabitDate(), {
          state: action.dataset.state,
          notes,
        });
        return;
      }
      if (kind === 'archive') {
        const habit = state.data.items.find((item) => item.id === action.dataset.habitId);
        await request('/habits/archive', {
          method: 'POST',
          body: { ids: [habit.id], archived: !habit.archived },
        });
        toast(habit.archived ? '习惯已取消归档。' : '习惯已归档。');
        await loadList();
        return;
      }
      if (kind === 'rename-category') {
        const next = window.prompt('新的分类名称', action.dataset.category);
        if (!next || next.trim() === action.dataset.category) return;
        await request('/habits/categories', {
          method: 'PUT',
          body: { old_name: action.dataset.category, new_name: next.trim() },
        });
        toast('分类已重命名。');
        await loadList();
        return;
      }
      if (kind === 'bulk-archive') {
        await request('/habits/archive', {
          method: 'POST',
          body: { ids: [...state.selectedIds], archived: true },
        });
        state.selectedIds.clear();
        await loadList();
        return;
      }
      if (kind === 'bulk-unarchive') {
        await request('/habits/archive', {
          method: 'POST',
          body: { ids: [...state.selectedIds], archived: false },
        });
        state.selectedIds.clear();
        await loadList();
        return;
      }
      if (kind === 'bulk-delete') {
        if (!window.confirm('永久删除所选习惯及其全部记录？')) return;
        await request('/habits/bulk', { method: 'DELETE', body: { ids: [...state.selectedIds] } });
        state.selectedIds.clear();
        await loadList();
        return;
      }
      if (kind === 'analysis') {
        if (state.selectedId) {
          state.view = 'analysis';
          await loadDetail(state.selectedId);
        }
        return;
      }
      if (kind === 'back') {
        state.view = 'board';
        paint();
        return;
      }
    }

    const days = event.target.closest('[data-habit-days]');
    if (days) {
      state.days = Number(days.dataset.habitDays);
      await loadList();
      return;
    }

    const select = event.target.closest('[data-habit-select]');
    if (select) {
      event.stopPropagation();
      if (select.checked) state.selectedIds.add(select.dataset.habitSelect);
      else state.selectedIds.delete(select.dataset.habitSelect);
      paint();
      return;
    }

    const entry = event.target.closest('[data-habit-entry]');
    if (entry) {
      const habit = state.data.items.find((item) => item.id === entry.dataset.habitId);
      if (!habit) return;
      if (habit.type === 'numerical' || !state.preferences.single_click) {
        state.entryEditor = { habitId: habit.id, date: entry.dataset.entryDate };
        paint();
      } else {
        const current = habit.entries?.[entry.dataset.entryDate]?.state;
        await setEntry(habit.id, entry.dataset.entryDate, {
          state: nextBooleanState(current),
          notes: habit.entries?.[entry.dataset.entryDate]?.notes || '',
        });
      }
      return;
    }

    const row = event.target.closest('.habit-row[data-habit-id]');
    if (row) {
      state.selectedId = row.dataset.habitId;
      state.inspectorOpen = true;
      await loadDetail(state.selectedId);
    }
  }

  async function handleSubmit(event) {
    const form = event.target.closest('[data-habit-form]');
    if (!form) return;
    event.preventDefault();
    try {
      if (form.dataset.habitForm === 'habit') await saveHabitForm(form);
      else if (form.dataset.habitForm === 'entry') await saveEntryForm(form);
      else if (form.dataset.habitForm === 'quick-number') await saveQuickNumber(form);
      else if (form.dataset.habitForm === 'settings') await saveSettingsForm(form);
    } catch (error) {
      toast(error?.message || '保存失败');
    }
  }

  function initialize() {
    if (state.initialized) return;
    state.initialized = true;
    document.addEventListener('click', (event) => {
      handleClick(event).catch((error) => toast(error?.message || '操作失败'));
    });
    document.addEventListener('submit', (event) => {
      handleSubmit(event).catch((error) => toast(error?.message || '保存失败'));
    });
    document.addEventListener('keydown', (event) => {
      if (event.key !== 'Escape') return;
      if (state.entryEditor) state.entryEditor = null;
      else if (state.editorHabit) state.editorHabit = null;
      else if (state.settingsOpen) state.settingsOpen = false;
      else return;
      paint();
    });
    document.addEventListener('contextmenu', (event) => {
      const cell = event.target.closest('[data-habit-entry]');
      if (!cell) return;
      event.preventDefault();
      state.entryEditor = { habitId: cell.dataset.habitId, date: cell.dataset.entryDate };
      paint();
    });
    document.addEventListener('change', async (event) => {
      if (event.target.matches('[data-habit-import-json]')) {
        const file = event.target.files?.[0];
        if (!file) return;
        try {
          const payload = JSON.parse(await file.text());
          const result = await request('/habits/import/json', {
            method: 'POST',
            body: payload,
          });
          state.settingsOpen = false;
          toast(`已恢复 ${result.habits} 个习惯和 ${result.entries} 条记录。`);
          await loadList();
        } catch (error) {
          toast(error?.message || 'JSON 习惯备份导入失败');
        } finally {
          event.target.value = '';
        }
        return;
      }
      if (event.target.matches('[data-habit-import]')) {
        const file = event.target.files?.[0];
        if (!file) return;
        try {
          const content = await readFileBase64(file);
          const result = await request('/habits/import', {
            method: 'POST',
            body: { filename: file.name, content_base64: content },
          });
          state.settingsOpen = false;
          toast(`已导入 ${result.habits} 个习惯和 ${result.entries} 条记录。`);
          await loadList();
        } catch (error) {
          toast(error?.message || '习惯数据导入失败');
        } finally {
          event.target.value = '';
        }
        return;
      }
      const filter = event.target.closest('[data-habit-filter]');
      if (filter) {
        const key = filter.dataset.habitFilter;
        state[key] = filter.type === 'checkbox' ? filter.checked : filter.value;
        await loadList();
        return;
      }
      const preferencesField = event.target.closest('[data-habit-pref]');
      if (preferencesField) {
        const key = preferencesField.dataset.habitPref;
        state.preferences = await request('/habits/preferences', {
          method: 'PUT',
          body: { [key]: preferencesField.checked },
        });
        await loadList();
        return;
      }
      if (event.target.matches('[data-habit-form="habit"] select[name="type"]')) {
        $('.habit-numerical-fields')?.classList.toggle('is-hidden', event.target.value !== 'numerical');
      }
    });
    document.addEventListener('input', (event) => {
      if (!event.target.matches('[data-habit-search]')) return;
      state.query = event.target.value;
      window.clearTimeout(state.searchTimer);
      state.searchTimer = window.setTimeout(() => {
        loadList().catch((error) => toast(error?.message || '搜索失败'));
      }, 260);
    });
    document.addEventListener('dragstart', (event) => {
      const row = event.target.closest('.habit-row[data-habit-id]');
      if (!row) return;
      state.dragId = row.dataset.habitId;
      event.dataTransfer.effectAllowed = 'move';
    });
    document.addEventListener('dragover', (event) => {
      if (event.target.closest('.habit-row[data-habit-id]')) event.preventDefault();
    });
    document.addEventListener('drop', async (event) => {
      const row = event.target.closest('.habit-row[data-habit-id]');
      if (!row || !state.dragId || state.dragId === row.dataset.habitId) return;
      event.preventDefault();
      const ids = state.data.items.map((item) => item.id).filter((id) => id !== state.dragId);
      const index = ids.indexOf(row.dataset.habitId);
      ids.splice(index, 0, state.dragId);
      try {
        await request('/habits/reorder', { method: 'POST', body: { ids } });
        state.dragId = '';
        await loadList();
      } catch (error) {
        toast(error?.message || '排序失败');
      }
    });
  }

  async function mount() {
    state.mounted = true;
    state.view = 'board';
    initialize();
    try {
      state.preferences = await request('/habits/preferences');
    } catch {
      // Keep local defaults when the preference endpoint is temporarily unavailable.
    }
    await loadList();
  }

  function unmount() {
    state.mounted = false;
  }

  window.StudyForgeHabits = {
    initialize,
    render,
    mount,
    unmount,
    reload: loadList,
  };

  initialize();
})();
