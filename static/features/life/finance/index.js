(function () {
  'use strict';

  const state = window.StudyForgeFinanceState;
  const api = window.StudyForgeFinanceAPI;
  const VIEWS = {
    overview: { label: '概览', key: 'Overview' },
    budget: { label: '预算', key: 'Budget' },
    accounts: { label: '账户', key: 'Accounts' },
    transactions: { label: '交易', key: 'Transactions' },
    automation: { label: '自动化', key: 'Automation' },
    reports: { label: '报表', key: 'Reports' },
    tools: { label: '工具', key: 'Tools' },
  };

  function $(selector, root = document) {
    return root.querySelector(selector);
  }

  function escapeHtml(value) {
    return String(value ?? '')
      .replaceAll('&', '&amp;')
      .replaceAll('<', '&lt;')
      .replaceAll('>', '&gt;')
      .replaceAll('"', '&quot;')
      .replaceAll("'", '&#039;');
  }

  function icon(name) {
    return `<svg aria-hidden="true"><use href="#icon-${name}"></use></svg>`;
  }

  function toast(message) {
    window.StudyForge?.toast?.(message);
  }

  function money(minor, currency = 'CNY') {
    const value = Number(minor || 0) / 100;
    try {
      return new Intl.NumberFormat('zh-CN', {
        style: 'currency',
        currency,
        minimumFractionDigits: 2,
      }).format(value);
    } catch {
      return `¥${value.toFixed(2)}`;
    }
  }

  function currentView() {
    return window.StudyForgeFinanceViews?.[state.view] || null;
  }

  function toolbar() {
    return `
      <header class="finance-titlebar">
        <div>
          <span class="life-eyebrow">PERSONAL FINANCE</span>
          <h1>记账</h1>
          <p>账户、预算、交易和报表使用同一套真实账本数据。</p>
        </div>
        <div class="finance-title-actions">
          <button type="button" class="life-button primary" data-finance-view="transactions">+ 记一笔</button>
          <select class="finance-budget-select" data-finance-budget-select aria-label="当前账本">
            ${state.budgets.map((budget) => `<option value="${escapeHtml(budget.id)}" ${budget.id === state.budgetId ? 'selected' : ''}>${escapeHtml(budget.name)}</option>`).join('')}
          </select>
          <button type="button" class="life-button secondary" data-finance-action="refresh">↻ 刷新</button>
        </div>
      </header>
      <nav class="finance-tabs" aria-label="记账功能">
        ${Object.entries(VIEWS).map(([id, item]) => `
          <button type="button" data-finance-view="${id}" class="${state.view === id ? 'is-active' : ''}">
            ${escapeHtml(item.label)}
          </button>`).join('')}
      </nav>`;
  }

  function loadingView() {
    return `
      <section class="life-shell finance-workspace" id="finance-root">
        ${toolbar()}
        <div class="life-loading-card">
          <span class="life-loading-dot"></span>
          <strong>正在读取账本</strong>
          <p>账户、预算和交易正在对齐。</p>
        </div>
      </section>`;
  }

  function errorView() {
    return `
      <section class="life-shell finance-workspace" id="finance-root">
        ${toolbar()}
        <div class="life-loading-card is-error">
          <strong>记账工作台暂时无法载入</strong>
          <p>${escapeHtml(state.error)}</p>
          <button type="button" class="life-button primary" data-finance-action="refresh">重新加载</button>
        </div>
      </section>`;
  }

  function render() {
    if (state.loading && !state.cache.has(`${state.view}:${state.budgetId}:${state.month}`)) {
      return loadingView();
    }
    if (state.error) return errorView();
    const view = currentView();
    return `
      <section class="life-shell finance-workspace" id="finance-root">
        ${toolbar()}
        ${view ? view.render({ state, money, escapeHtml, icon, api }) : '<p>功能模块未加载。</p>'}
      </section>`;
  }

  function paint() {
    const root = $('#view-root');
    if (!root) return;
    root.innerHTML = `<section class="view-page view-page-life">${render()}</section>`;
  }

  function cacheKey() {
    return `${state.view}:${state.budgetId}:${state.month}`;
  }

  async function loadBudgets() {
    const result = await api.get('/budgets');
    state.budgets = result.items || [];
    if (!state.budgets.length) {
      const created = await api.post('/budgets', { name: '生活账本', currency: 'CNY' });
      state.budgets = [created];
    }
    if (!state.budgets.some((item) => item.id === state.budgetId)) {
      state.budgetId = state.budgets[0].id;
    }
  }

  async function loadView(force = false) {
    try {
      if (!state.budgets.length) await loadBudgets();
      const key = cacheKey();
      if (!force && state.cache.has(key)) {
        state.loading = false;
        paint();
        return;
      }
      state.loading = true;
      state.error = '';
      paint();
      const view = currentView();
      if (!view) throw new Error('记账功能模块未加载');
      state.cache.set(key, await view.load({ state, api }));
    } catch (error) {
      state.error = error?.message || '记账数据加载失败';
    } finally {
      state.loading = false;
      paint();
    }
  }

  async function switchView(view) {
    if (!VIEWS[view] || state.busy) return;
    state.view = view;
    await loadView();
  }

  async function handleClick(event) {
    const viewButton = event.target.closest('[data-finance-view]');
    if (viewButton) {
      event.preventDefault();
      await switchView(viewButton.dataset.financeView);
      return;
    }
    const action = event.target.closest('[data-finance-action]');
    if (action?.dataset.financeAction === 'refresh') {
      event.preventDefault();
      state.cache.clear();
      await loadView(true);
      return;
    }
    const view = currentView();
    if (view?.handleClick) await view.handleClick(event, { state, api, money, toast, reload: () => loadView(true) });
  }

  async function handleSubmit(event) {
    const form = event.target.closest('[data-finance-form]');
    if (!form) return;
    event.preventDefault();
    const view = currentView();
    if (!view?.handleSubmit) return;
    try {
      await view.handleSubmit(form, { state, api, toast, reload: () => loadView(true) });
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
    document.addEventListener('change', (event) => {
      if (event.target.matches('[data-finance-budget-select]')) {
        state.budgetId = event.target.value;
        state.error = '';
        loadView(true).catch((error) => toast(error?.message || '账本切换失败'));
        return;
      }
      const view = currentView();
      view?.handleChange?.(event, { state, reload: () => loadView(true) });
    });
  }

  async function mount() {
    state.mounted = true;
    state.view = 'overview';
    initialize();
    await loadView(true);
  }

  function unmount() {
    state.mounted = false;
  }

  window.StudyForgeFinance = {
    render,
    mount,
    unmount,
    reload: () => loadView(true),
  };
})();
