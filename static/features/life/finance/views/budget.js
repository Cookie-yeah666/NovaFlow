(function () {
  'use strict';

  async function load({ state, api }) {
    const budgetId = encodeURIComponent(state.budgetId);
    const month = encodeURIComponent(state.month);
    const [monthData, groups] = await Promise.all([
      api.get(`/budget-months/${month}?budget_id=${budgetId}`),
      api.get(`/category-groups?budget_id=${budgetId}`),
    ]);
    return { ...monthData, groups: groups.items || [] };
  }

  function render({ state, money, escapeHtml }) {
    const data = state.cache.get(`${state.view}:${state.budgetId}:${state.month}`);
    if (!data) return '';
    const groups = new Map();
    for (const category of data.categories || []) {
      if (!groups.has(category.group_name)) groups.set(category.group_name, []);
      groups.get(category.group_name).push(category);
    }
    return `
      <section class="finance-panel-head">
        <div><h2>${escapeHtml(state.month)} 预算</h2><p>直接编辑分类预算；可用 = 预算 + 活动 + 结转。</p></div>
        <div class="finance-totals">
          <span>已分配 <b>${money(data.total_budgeted_minor)}</b></span>
          <span>活动 <b>${money(data.total_activity_minor)}</b></span>
          <span>可用 <b class="${data.total_available_minor < 0 ? 'is-negative' : ''}">${money(data.total_available_minor)}</b></span>
        </div>
      </section>
      <section class="life-panel">
        <div class="life-panel-head"><div><h2>预算结构</h2><p>先建分类组，再添加可分配预算的分类。</p></div></div>
        <div class="finance-structure-forms">
          <form class="finance-inline-form" data-finance-form="category-group">
            <input name="name" required placeholder="分类组，例如：日常">
            <select name="kind"><option value="expense">支出</option><option value="income">收入</option><option value="credit">信用</option></select>
            <button type="submit" class="life-button secondary">新建分类组</button>
          </form>
          <form class="finance-inline-form" data-finance-form="category">
            <select name="group_id" required>${(data.groups || []).map((item) => `<option value="${escapeHtml(item.id)}">${escapeHtml(item.name)}</option>`).join('')}</select>
            <input name="name" required placeholder="分类，例如：餐饮">
            <button type="submit" class="life-button secondary">新建分类</button>
          </form>
        </div>
      </section>
      <section class="finance-budget-table">
        <div class="finance-budget-head"><span>分类</span><span>预算</span><span>活动</span><span>可用</span></div>
        ${[...groups.entries()].map(([group, items]) => `
          <div class="finance-budget-group"><strong>${escapeHtml(group)}</strong><span>${items.length} 个分类</span></div>
          ${items.map((item) => `
            <article class="finance-budget-row" data-budget-category="${escapeHtml(item.category_id)}">
              <div><strong>${escapeHtml(item.category_name)}</strong><small>${item.rollover ? '结转' : '不结转'}</small></div>
              <form data-finance-form="budget-cell" data-category-id="${escapeHtml(item.category_id)}">
                <input name="amount" inputmode="decimal" value="${(item.budgeted_minor / 100).toFixed(2)}" aria-label="${escapeHtml(item.category_name)}预算">
              </form>
              <span class="${item.activity_minor < 0 ? 'is-negative' : ''}">${money(item.activity_minor)}</span>
              <strong class="${item.available_minor < 0 ? 'is-negative' : ''}">${money(item.available_minor)}</strong>
            </article>`).join('')}
        `).join('') || '<p class="finance-muted">还没有预算分类。</p>'}
      </section>`;
  }

  async function handleSubmit(form, { state, api, toast, reload }) {
    const kind = form.dataset.financeForm;
    const values = Object.fromEntries(new FormData(form).entries());
    if (kind === 'category-group') {
      await api.post('/category-groups', {
        budget_id: state.budgetId,
        name: values.name,
        kind: values.kind,
      });
      toast('分类组已创建。');
    } else if (kind === 'category') {
      await api.post('/categories', {
        budget_id: state.budgetId,
        group_id: values.group_id,
        name: values.name,
      });
      toast('分类已创建。');
    } else if (kind === 'budget-cell') {
      await api.put(
        `/budget-months/${encodeURIComponent(state.month)}/categories/${encodeURIComponent(form.dataset.categoryId)}`,
        { budget_id: state.budgetId, amount: values.amount },
      );
      toast('分类预算已保存。');
    } else {
      return false;
    }
    await reload();
    return true;
  }

  window.StudyForgeFinanceViews = window.StudyForgeFinanceViews || {};
  window.StudyForgeFinanceViews.budget = { load, render, handleSubmit };
})();
