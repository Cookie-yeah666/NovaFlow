(function () {
  'use strict';

  async function load({ state, api }) {
    const budgetId = encodeURIComponent(state.budgetId);
    return api.get(`/accounts?budget_id=${budgetId}`);
  }

  function render({ state, escapeHtml }) {
    const data = state.cache.get(`${state.view}:${state.budgetId}:${state.month}`);
    if (!data) return '';
    const accounts = data.items || [];
    return `
      <div class="finance-overview-grid">
        <section class="life-panel">
          <div class="life-panel-head"><div><h2>账本管理</h2><p>不同生活场景可使用独立账本。</p></div></div>
          <form class="finance-inline-form" data-finance-form="budget">
            <input name="name" required placeholder="新账本名称">
            <select name="currency"><option value="CNY">CNY</option><option value="USD">USD</option><option value="HKD">HKD</option><option value="EUR">EUR</option></select>
            <button type="submit" class="life-button secondary">创建账本</button>
          </form>
          <div class="finance-automation-list">
            ${(state.budgets || []).map((item) => `<article><div><strong>${escapeHtml(item.name)}</strong><span>${escapeHtml(item.currency)} · ${escapeHtml(item.budget_type)}</span></div><b>${item.id === state.budgetId ? '当前' : ''}</b></article>`).join('')}
          </div>
        </section>
        <section class="life-panel">
          <div class="life-panel-head"><div><h2>导入交易</h2><p>先生成预览，确认后才写入账本。</p></div></div>
          <form class="finance-form-grid" data-finance-form="import">
            <label><span>账户</span><select name="account_id" required>${accounts.map((item) => `<option value="${escapeHtml(item.id)}">${escapeHtml(item.name)}</option>`).join('')}</select></label>
            <label><span>格式</span><select name="format"><option value="csv">CSV</option><option value="ofx">OFX</option><option value="qfx">QFX</option><option value="qif">QIF</option></select></label>
            <label class="wide"><span>文件</span><input type="file" name="file" accept=".csv,.ofx,.qfx,.qif" required></label>
            <label><span>日期列</span><input name="date_field" value="日期"></label>
            <label><span>金额列</span><input name="amount_field" value="金额"></label>
            <label><span>摘要列</span><input name="payee_field" value="摘要"></label>
            <label><span>备注列</span><input name="memo_field" value="备注"></label>
            <label><span>交易号列</span><input name="external_id_field" value="交易号"></label>
            <div class="finance-form-actions"><button type="submit" class="life-button primary">预览并导入</button></div>
          </form>
        </section>
        <section class="life-panel">
          <div class="life-panel-head"><div><h2>备份与导出</h2><p>JSON 备份可恢复全部账本结构；CSV 适合表格查看。</p></div></div>
          <div class="finance-tool-actions">
            <a class="life-button secondary" href="/api/v1/finance/export/json" download="novaflow-finance-backup.json">下载完整备份</a>
            <a class="life-button secondary" href="/api/v1/finance/export/transactions.csv" download="novaflow-finance.csv">导出交易 CSV</a>
          </div>
          <form class="finance-form-grid" data-finance-form="restore">
            <label class="wide"><span>恢复 JSON 备份</span><input type="file" name="file" accept=".json" required></label>
            <div class="finance-form-actions"><button type="submit" class="life-button secondary">校验并恢复</button></div>
          </form>
        </section>
      </div>
      <section class="life-panel">
        <div class="life-panel-head"><div><h2>银行同步</h2><p>适配器入口已预留；没有服务商凭据时不会伪造同步结果。</p></div></div>
        <div class="finance-bank-grid">
          ${['Enable Banking', 'GoCardless', 'SimpleFIN', 'Akahu', 'Pluggy.ai'].map((name) => `<article><strong>${name}</strong><span>未配置</span><button type="button" class="life-text-button" data-finance-action="provider-help">配置说明</button></article>`).join('')}
        </div>
      </section>`;
  }

  function fileBase64(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => {
        const bytes = new Uint8Array(reader.result);
        let binary = '';
        for (let index = 0; index < bytes.length; index += 0x8000) {
          binary += String.fromCharCode(...bytes.subarray(index, index + 0x8000));
        }
        resolve(btoa(binary));
      };
      reader.onerror = () => reject(reader.error || new Error('文件读取失败'));
      reader.readAsArrayBuffer(file);
    });
  }

  async function handleSubmit(form, { state, api, toast, reload }) {
    const kind = form.dataset.financeForm;
    if (!['budget', 'import', 'restore'].includes(kind)) return false;
    const values = Object.fromEntries(new FormData(form).entries());
    if (kind === 'budget') {
      const created = await api.post('/budgets', {
        name: values.name,
        currency: values.currency,
      });
      state.budgets.push(created);
      state.budgetId = created.id;
      toast('新账本已创建。');
    } else if (kind === 'restore') {
      const file = form.elements.file.files?.[0];
      if (!file) throw new Error('请选择文件');
      const backup = JSON.parse(await file.text());
      if (!window.confirm('恢复会替换当前账本中的同名数据，是否继续？')) return true;
      const result = await api.post('/import/json', backup);
      toast(`已恢复 ${result.transactions} 笔交易。`);
    } else {
      const file = form.elements.file.files?.[0];
      if (!file) throw new Error('请选择文件');
      const content = await fileBase64(file);
      const preview = await api.post('/transactions/import/preview', {
        budget_id: state.budgetId,
        account_id: values.account_id,
        format: values.format,
        filename: file.name,
        content_base64: content,
        mapping: values.format === 'csv' ? {
          date: values.date_field,
          amount: values.amount_field,
          payee: values.payee_field,
          memo: values.memo_field,
          external_id: values.external_id_field,
        } : {},
      });
      const summary = preview.summary;
      if (!window.confirm(`识别 ${summary.total} 笔，新增 ${summary.new} 笔，重复 ${summary.duplicate} 笔。现在写入账本？`)) return true;
      const result = await api.post('/transactions/import/commit', {
        session_id: preview.session_id,
      });
      toast(`已导入 ${result.imported} 笔交易。`);
    }
    await reload();
    return true;
  }

  async function handleClick(event, { toast }) {
    const help = event.target.closest('[data-finance-action="provider-help"]');
    if (!help) return false;
    event.preventDefault();
    toast('银行适配器需要服务商账号和凭据，未配置时不会发起同步。');
    return true;
  }

  window.StudyForgeFinanceViews = window.StudyForgeFinanceViews || {};
  window.StudyForgeFinanceViews.tools = { load, render, handleSubmit, handleClick };
})();
