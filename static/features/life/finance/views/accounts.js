(function () {
  'use strict';

  async function load({ state, api }) {
    const budgetId = encodeURIComponent(state.budgetId);
    const [accounts, groups] = await Promise.all([
      api.get(`/accounts?budget_id=${budgetId}`),
      api.get(`/account-groups?budget_id=${budgetId}`),
    ]);
    return { accounts, groups };
  }

  function render({ state, money, escapeHtml }) {
    const data = state.cache.get(`${state.view}:${state.budgetId}:${state.month}`);
    if (!data) return '';
    const accounts = data.accounts.items || [];
    return `
      <section class="life-panel">
        <div class="life-panel-head"><div><h2>新建账户</h2><p>现金、银行卡、信用卡、投资和负债都使用独立账户。</p></div></div>
        <form class="finance-form-grid" data-finance-form="account">
          <label><span>账户名称</span><input name="name" maxlength="120" required placeholder="现金 / 银行卡"></label>
          <label><span>类型</span><select name="account_type">
            <option value="cash">现金</option><option value="checking">银行卡</option>
            <option value="savings">储蓄</option><option value="credit">信用卡</option>
            <option value="investment">投资</option><option value="loan">贷款</option>
            <option value="mortgage">房贷</option><option value="debt">负债</option><option value="other">其他</option>
          </select></label>
          <label><span>账户分组</span><select name="group_id"><option value="">不分组</option>${(data.groups.items || []).map((item) => `<option value="${escapeHtml(item.id)}">${escapeHtml(item.name)}</option>`).join('')}</select></label>
          <label class="finance-check"><input type="checkbox" name="on_budget" checked><span>计入预算</span></label>
          <div class="finance-form-actions"><button type="submit" class="life-button primary">创建账户</button></div>
        </form>
      </section>
      <section class="life-panel">
        <div class="life-panel-head"><div><h2>账户总览</h2><p>余额由期初和全部交易实时计算。</p></div><span>${accounts.length} 个</span></div>
        ${accounts.length ? `<div class="finance-account-grid">${accounts.map((item) => `
          <article class="${item.balance_minor < 0 ? 'is-negative' : ''}">
            <header><span>${escapeHtml(item.account_type)}</span><b>${item.on_budget ? '预算内' : '预算外'}</b></header>
            <h3>${escapeHtml(item.name)}</h3>
            <strong>${money(item.balance_minor)}</strong>
            <footer><button type="button" class="life-text-button" data-finance-view="transactions">查看交易</button></footer>
          </article>`).join('')}</div>` : '<p class="finance-muted">还没有账户。</p>'}
      </section>
      <section class="life-panel">
        <div class="life-panel-head"><div><h2>账户间转账</h2><p>两端自动配对，不计入收入或支出。</p></div></div>
        <form class="finance-form-grid" data-finance-form="transfer">
          <label><span>转出</span><select name="from_account_id" required>${accounts.map((item) => `<option value="${escapeHtml(item.id)}">${escapeHtml(item.name)}</option>`).join('')}</select></label>
          <label><span>转入</span><select name="to_account_id" required>${accounts.map((item) => `<option value="${escapeHtml(item.id)}">${escapeHtml(item.name)}</option>`).join('')}</select></label>
          <label><span>金额</span><input type="number" name="amount" min="0.01" step="0.01" required></label>
          <label><span>日期</span><input type="date" name="occurred_on" required value="${new Date().toISOString().slice(0, 10)}"></label>
          <label class="wide"><span>备注</span><input name="note" maxlength="1000"></label>
          <div class="finance-form-actions"><button type="submit" class="life-button secondary">记录转账</button></div>
        </form>
      </section>`;
  }

  async function handleSubmit(form, { state, api, toast, reload }) {
    const kind = form.dataset.financeForm;
    if (!['account', 'transfer'].includes(kind)) return false;
    const values = Object.fromEntries(new FormData(form).entries());
    if (kind === 'transfer') {
      await api.post('/transfers', {
        ...values,
        budget_id: state.budgetId,
      });
      toast('转账已记录。');
    } else {
      await api.post('/accounts', {
        budget_id: state.budgetId,
        name: values.name,
        account_type: values.account_type,
        group_id: values.group_id || null,
        on_budget: form.elements.on_budget.checked,
      });
      toast('账户已创建。');
    }
    await reload();
    return true;
  }

  window.StudyForgeFinanceViews = window.StudyForgeFinanceViews || {};
  window.StudyForgeFinanceViews.accounts = { load, render, handleSubmit };
})();
