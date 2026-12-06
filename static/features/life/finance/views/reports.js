(function () {
  'use strict';

  async function load({ state, api }) {
    const budgetId = encodeURIComponent(state.budgetId);
    const start = `${state.month}-01`;
    const endDate = new Date(Number(state.month.slice(0, 4)), Number(state.month.slice(5, 7)), 0);
    const end = `${state.month}-${String(endDate.getDate()).padStart(2, '0')}`;
    const [summary, saved] = await Promise.all([
      api.get(`/reports/summary?budget_id=${budgetId}&start_on=${start}&end_on=${end}`),
      api.get(`/reports?budget_id=${budgetId}`),
    ]);
    return { summary, saved, start, end };
  }

  function render({ state, money, escapeHtml }) {
    const data = state.cache.get(`${state.view}:${state.budgetId}:${state.month}`);
    if (!data) return '';
    const cash = data.summary.cash_flow || [];
    const spending = data.summary.spending || [];
    const worth = data.summary.net_worth || [];
    const maxSpending = Math.max(1, ...spending.map((item) => item.amount_minor));
    return `
      <div class="finance-summary-grid">
        <article><span>本月收入</span><strong class="is-positive">${money(cash.reduce((sum, item) => sum + item.income_minor, 0))}</strong></article>
        <article><span>本月支出</span><strong>${money(cash.reduce((sum, item) => sum + item.expense_minor, 0))}</strong></article>
        <article><span>现金流</span><strong>${money(cash.reduce((sum, item) => sum + item.net_minor, 0))}</strong></article>
        <article><span>净值</span><strong class="${worth.at(-1)?.balance_minor < 0 ? 'is-negative' : ''}">${money(worth.at(-1)?.balance_minor || 0)}</strong></article>
      </div>
      <div class="finance-overview-grid">
        <section class="life-panel">
          <div class="life-panel-head"><div><h2>分类支出</h2><p>当前报表范围 ${escapeHtml(data.start)} 至 ${escapeHtml(data.end)}。</p></div></div>
          ${spending.length ? `<div class="finance-report-bars">${spending.map((item) => `
            <div><span>${escapeHtml(item.key)}</span><i style="--ratio:${item.amount_minor / maxSpending * 100}%"></i><strong>${money(item.amount_minor)}</strong></div>
          `).join('')}</div>` : '<p class="finance-muted">本月还没有支出。</p>'}
        </section>
        <section class="life-panel">
          <div class="life-panel-head"><div><h2>已保存报表</h2><p>保存常用范围和分组方式。</p></div></div>
          <form class="finance-inline-form" data-finance-form="report">
            <input name="name" required placeholder="报表名称" value="本月分类">
            <select name="group_by"><option value="category">按分类</option><option value="category_group">按分类组</option><option value="payee">按收款方</option></select>
            <button type="submit" class="life-button secondary">保存报表</button>
          </form>
          <div class="finance-automation-list">
            ${(data.saved.items || []).map((item) => `<article><div><strong>${escapeHtml(item.name)}</strong><span>${escapeHtml(item.report_type)}</span></div><span>${escapeHtml(item.config.group_by || '')}</span></article>`).join('') || '<p class="finance-muted">还没有保存的报表。</p>'}
          </div>
        </section>
      </div>`;
  }

  async function handleSubmit(form, { state, api, toast, reload }) {
    if (form.dataset.financeForm !== 'report') return false;
    const values = Object.fromEntries(new FormData(form).entries());
    const endDate = new Date(Number(state.month.slice(0, 4)), Number(state.month.slice(5, 7)), 0);
    await api.post('/reports', {
      budget_id: state.budgetId,
      name: values.name,
      report_type: 'spending',
      config: {
        start_on: `${state.month}-01`,
        end_on: `${state.month}-${String(endDate.getDate()).padStart(2, '0')}`,
        group_by: values.group_by,
      },
    });
    toast('报表已保存。');
    await reload();
    return true;
  }

  window.StudyForgeFinanceViews = window.StudyForgeFinanceViews || {};
  window.StudyForgeFinanceViews.reports = { load, render, handleSubmit };
})();
