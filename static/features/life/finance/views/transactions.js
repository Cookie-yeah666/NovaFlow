(function () {
  'use strict';

  async function load({ state, api }) {
    const budgetId = encodeURIComponent(state.budgetId);
    const [accounts, categories, payees, tags, transactions] = await Promise.all([
      api.get(`/accounts?budget_id=${budgetId}`),
      api.get(`/categories?budget_id=${budgetId}`),
      api.get(`/payees?budget_id=${budgetId}`),
      api.get(`/tags?budget_id=${budgetId}`),
      api.get(`/transactions?budget_id=${budgetId}&limit=100`),
    ]);
    return { accounts, categories, payees, tags, transactions };
  }

  function render({ state, money, escapeHtml }) {
    const data = state.cache.get(`${state.view}:${state.budgetId}:${state.month}`);
    if (!data) return '';
    const accounts = data.accounts.items || [];
    const categories = data.categories.items || [];
    const payees = data.payees.items || [];
    const tags = data.tags.items || [];
    const transactions = data.transactions.items || [];
    const today = new Date().toISOString().slice(0, 10);
    return `
      <section class="life-panel">
        <div class="life-panel-head"><div><h2>记一笔</h2><p>金额使用收入正数、支出负数；每笔交易都进入真实账本。</p></div></div>
        <form class="finance-form-grid" data-finance-form="transaction">
          <label><span>日期</span><input type="date" name="occurred_on" required value="${today}"></label>
          <label><span>金额</span><input type="number" name="amount" step="0.01" required placeholder="-28.50"></label>
          <label><span>账户</span><select name="account_id" required>${accounts.map((item) => `<option value="${escapeHtml(item.id)}">${escapeHtml(item.name)}</option>`).join('')}</select></label>
          <label><span>分类</span><select name="category_id"><option value="">未分类</option>${categories.map((item) => `<option value="${escapeHtml(item.id)}">${escapeHtml(item.name)}</option>`).join('')}</select></label>
          <label><span>收款方</span><select name="payee_id"><option value="">未指定</option>${payees.map((item) => `<option value="${escapeHtml(item.id)}">${escapeHtml(item.name)}</option>`).join('')}</select></label>
          <label><span>标签</span><select name="tag_ids" multiple size="3">${tags.map((item) => `<option value="${escapeHtml(item.id)}">${escapeHtml(item.name)}</option>`).join('')}</select></label>
          <label class="wide"><span>备注</span><input name="note" maxlength="1000" placeholder="这笔钱花在了哪里"></label>
          <label class="finance-check"><input type="checkbox" name="cleared"><span>标记为已清算</span></label>
          <div class="finance-form-actions"><button type="submit" class="life-button primary">保存交易</button></div>
        </form>
      </section>
      <section class="life-panel">
        <div class="life-panel-head"><div><h2>交易明细</h2><p>最近 100 笔；后续规则和导入结果也会出现在这里。</p></div><span>${data.transactions.total} 笔</span></div>
        ${transactions.length ? `<div class="finance-transaction-list">${transactions.map((item) => `
          <article data-transaction-id="${escapeHtml(item.id)}">
            <time>${escapeHtml(item.occurred_on)}</time>
            <div>
              <strong>${escapeHtml(item.payee_name || item.imported_payee || item.note || item.category_name || '未命名交易')}</strong>
              <span>${escapeHtml(item.account_name)} · ${escapeHtml(item.category_name || '未分类')}${item.splits?.length ? ` · ${item.splits.length} 项拆分` : ''}${item.reconciled ? ' · 已对账' : item.cleared ? ' · 已清算' : ''}</span>
              ${item.tags?.length ? `<div class="finance-inline-tags">${item.tags.map((tag) => `<span>${escapeHtml(tag.name)}</span>`).join('')}</div>` : ''}
            </div>
            <b class="${item.amount_minor > 0 ? 'is-positive' : ''}">${money(item.amount_minor)}</b>
            <button type="button" class="life-text-button danger" data-finance-action="delete-transaction" data-id="${escapeHtml(item.id)}">删除</button>
          </article>`).join('')}</div>` : '<p class="finance-muted">还没有交易。</p>'}
      </section>`;
  }

  async function handleSubmit(form, { state, api, toast, reload }) {
    if (form.dataset.financeForm !== 'transaction') return false;
    const values = Object.fromEntries(new FormData(form).entries());
    await api.post('/transactions', {
      budget_id: state.budgetId,
      account_id: values.account_id,
      occurred_on: values.occurred_on,
      amount: values.amount,
      category_id: values.category_id || null,
      payee_id: values.payee_id || null,
      note: values.note,
      cleared: form.elements.cleared.checked,
      tag_ids: Array.from(form.elements.tag_ids.selectedOptions, (option) => option.value),
    });
    toast('交易已保存。');
    await reload();
    return true;
  }

  async function handleClick(event, { api, toast, reload }) {
    const action = event.target.closest('[data-finance-action="delete-transaction"]');
    if (!action) return false;
    event.preventDefault();
    if (!window.confirm('删除这笔交易？')) return true;
    await api.delete(`/transactions/${encodeURIComponent(action.dataset.id)}`);
    toast('交易已删除。');
    await reload();
    return true;
  }

  window.StudyForgeFinanceViews = window.StudyForgeFinanceViews || {};
  window.StudyForgeFinanceViews.transactions = { load, render, handleSubmit, handleClick };
})();
