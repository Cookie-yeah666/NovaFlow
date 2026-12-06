(function () {
  'use strict';

  const now = new Date();
  const month = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}`;

  window.StudyForgeFinanceState = {
    mounted: false,
    initialized: false,
    loading: false,
    busy: false,
    error: '',
    view: 'overview',
    month,
    budgets: [],
    budgetId: '',
    cache: new Map(),
  };
})();
