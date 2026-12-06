(function () {
  'use strict';

  async function load({ state, api }) {
    const budgetId = encodeURIComponent(state.budgetId);
    const [rules, schedules, accounts, categories] = await Promise.all([
      api.get(`/rules?budget_id=${budgetId}`),
      api.get(`/schedules?budget_id=${budgetId}`),
      api.get(`/accounts?budget_id=${budgetId}`),
      api.get(`/categories?budget_id=${budgetId}`),
    ]);
    return { rules, schedules, accounts, categories };
  }

  function render({ state, money, escapeHtml }) {
    const data = state.cache.get(`${state.view}:${state.budgetId}:${state.month}`);
    if (!data) return '';
    const accounts = data.accounts.items || [];
    const categories = data.categories.items || [];
    return `
      <div class="finance-overview-grid">
        <section class="life-panel">
          <div class="life-panel-head"><div><h2>交易规则</h2><p>匹配收款方后自动设置分类和清算状态。</p></div></div>
          <form class="finance-form-grid compact" data-finance-form="rule">
            <label><span>规则名称</span><input name="name" required value="自动分类"></label>
            <label><span>收款方包含</span><input name="payee_contains" required placeholder="咖啡"></label>
            <label><span>设置分类</span><select name="category_id" required>${categories.map((item) => `<option value="${escapeHtml(item.id)}">${escapeHtml(item.name)}</option>`).join('')}</select></label>
            <label class="finance-check"><input type="checkbox" name="cleared"><span>同时标记已清算</span></label>
            <div class="finance-form-actions"><button type="submit" class="life-button primary">创建规则</button></div>
          </form>
          <div class="finance-automation-list">
            ${(data.rules.items || []).map((item) => `<article><div><strong>${escapeHtml(item.name)}</strong><span>${escapeHtml(item.conditions[0]?.field || '')} ${escapeHtml(item.conditions[0]?.op || '')} ${escapeHtml(item.conditions[0]?.value || '')}</span></div><b>${item.enabled ? '启用' : '停用'}</b></article>`).join('') || '<p class="finance-muted">还没有规则。</p>'}
          </div>
        </section>
        <section class="life-panel">
          <div class="life-panel-head"><div><h2>定时交易</h2><p>记录下一次日期和真实周期。</p></div></div>
          <form class="finance-form-grid compact" data-finance-form="schedule">
            <label><span>名称</span><input name="name" required placeholder="早餐"></label>
            <label><span>账户</span><select name="account_id" required>${accounts.map((item) => `<option value="${escapeHtml(item.id)}">${escapeHtml(item.name)}</option>`).join('')}</select></label>
            <label><span>金额</span><input type="number" name="amount" step="0.01" required placeholder="-12.00"></label>
            <label><span>开始日期</span><input type="date" name="next_on" required></label>
            <label><span>周期</span><select name="unit"><option value="month">每月</option><option value="week">每周</option><option value="day">每天</option><option value="year">每年</option></select></label>
            <label><span>分类</span><select name="category_id"><option value="">未分类</option>${categories.map((item) => `<option value="${escapeHtml(item.id)}">${escapeHtml(item.name)}</option>`).join('')}</select></label>
            <div class="finance-form-actions"><button type="submit" class="life-button secondary">创建定时交易</button></div>
          </form>
          <div class="finance-automation-list">
            ${(data.schedules.items || []).map((item) => `<article><div><strong>${escapeHtml(item.name)}</strong><span>下一次 ${escapeHtml(item.next_on)} · ${escapeHtml(item.frequency.unit || '')}</span></div><b>${money(item.amount_minor || 0)}</b></article>`).join('') || '<p class="finance-muted">还没有定时交易。</p>'}
          </div>
        </section>
      </div>`;
  }

  async function handleSubmit(form, { state, api, toast, reload }) {
    const kind = form.dataset.financeForm;
    if (!['rule', 'schedule'].includes(kind)) return false;
    const values = Object.fromEntries(new FormData(form).entries());
    if (kind === 'rule') {
      await api.post('/rules', {
        budget_id: state.budgetId,
        name: values.name,
        match_mode: 'all',
        conditions: [
          { field: 'payee', op: 'contains', value: values.payee_contains },
        ],
        actions: [
          { field: 'category_id', value: values.category_id },
          { field: 'cleared', value: form.elements.cleared.checked },
        ],
      });
      toast('交易规则已创建。');
    } else {
      await api.post('/schedules', {
        budget_id: state.budgetId,
        account_id: values.account_id,
        name: values.name,
        next_on: values.next_on,
        frequency: { unit: values.unit, interval: 1 },
        template: {
          amount: values.amount,
          category_id: values.category_id || null,
        },
      });
      toast('定时交易已创建。');
    }
    await reload();
    return true;
  }

  window.StudyForgeFinanceViews = window.StudyForgeFinanceViews || {};
  window.StudyForgeFinanceViews.automation = { load, render, handleSubmit };
})();
