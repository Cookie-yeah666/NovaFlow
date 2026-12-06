(function () {
  'use strict';

  async function load({ state, api }) {
    const budgetId = encodeURIComponent(state.budgetId);
    const month = encodeURIComponent(state.month);
    const [overview, budget, accounts, transactions] = await Promise.all([
      api.get(`/overview?month=${month}&budget_id=${budgetId}`),
      api.get(`/budget-months/${month}?budget_id=${budgetId}`),
      api.get(`/accounts?budget_id=${budgetId}`),
      api.get(`/transactions?budget_id=${budgetId}&limit=8`),
    ]);
    return { overview, budget, accounts, transactions };
  }

  function render({ state, money, escapeHtml }) {
    const data = state.cache.get(`${state.view}:${state.budgetId}:${state.month}`);
    if (!data) return '';
    const overview = data.overview;
    const accounts = data.accounts.items || [];
    const transactions = data.transactions.items || [];
    const groups = new Map();
    for (const category of data.budget.categories || []) {
      if (!groups.has(category.group_name)) groups.set(category.group_name, []);
      groups.get(category.group_name).push(category);
    }
    return `
      <div class="finance-summary-grid">
        <article><span>本月收入</span><strong class="is-positive">${money(overview.income * 100)}</strong><p>${overview.transaction_count} 笔交易</p></article>
        <article><span>本月支出</span><strong>${money(overview.expense * 100)}</strong><p>真实账本活动</p></article>
        <article><span>本月结余</span><strong class="${overview.balance < 0 ? 'is-negative' : ''}">${money(overview.balance * 100)}</strong><p>收入减支出</p></article>
        <article><span>预算可用</span><strong class="${overview.budget_remaining_minor < 0 ? 'is-negative' : ''}">${money(overview.budget_remaining_minor)}</strong><p>预算 ${money(overview.budget_minor)}</p></article>
      </div>
      <div class="finance-overview-grid">
        <section class="life-panel">
          <div class="life-panel-head"><div><h2>账户余额</h2><p>预算内和预算外账户统一显示。</p></div></div>
          ${accounts.length ? `<div class="finance-account-mini-list">${accounts.map((item) => `
            <article><div><strong>${escapeHtml(item.name)}</strong><span>${escapeHtml(item.account_type)}${item.on_budget ? ' · 预算内' : ' · 预算外'}</span></div><b class="${item.balance_minor < 0 ? 'is-negative' : ''}">${money(item.balance_minor)}</b></article>
          `).join('')}</div>` : '<p class="finance-muted">还没有账户。</p>'}
        </section>
        <section class="life-panel">
          <div class="life-panel-head"><div><h2>预算分类</h2><p>按本月可用金额排序。</p></div></div>
          ${data.budget.categories.length ? `<div class="finance-progress-list">${[...data.budget.categories].sort((a, b) => b.available_minor - a.available_minor).slice(0, 8).map((item) => {
            const total = Math.max(1, Math.abs(item.budgeted_minor), Math.abs(item.activity_minor));
            const ratio = Math.min(100, Math.abs(item.activity_minor) / total * 100);
            return `<div><span>${escapeHtml(item.category_name)}<small>${escapeHtml(item.group_name)}</small></span><i style="--ratio:${ratio}%"></i><strong>${money(item.available_minor)}</strong></div>`;
          }).join('')}</div>` : '<p class="finance-muted">先在预算页设置分类。</p>'}
        </section>
      </div>
      <section class="life-panel">
        <div class="life-panel-head"><div><h2>最近交易</h2><p>来自当前账本。</p></div><button type="button" class="life-button secondary" data-finance-view="transactions">查看全部</button></div>
        ${transactions.length ? `<div class="finance-transaction-list">${transactions.map((item) => `
          <article>
            <time>${escapeHtml(item.occurred_on)}</time>
            <div><strong>${escapeHtml(item.payee_name || item.note || '未命名交易')}</strong><span>${escapeHtml(item.account_name)} · ${escapeHtml(item.category_name || '未分类')}</span></div>
            <b class="${item.amount_minor > 0 ? 'is-positive' : ''}">${money(item.amount_minor)}</b>
          </article>`).join('')}</div>` : '<p class="finance-muted">本月还没有交易。</p>'}
      </section>`;
  }

  window.StudyForgeFinanceViews = window.StudyForgeFinanceViews || {};
  window.StudyForgeFinanceViews.overview = { load, render };
})();
