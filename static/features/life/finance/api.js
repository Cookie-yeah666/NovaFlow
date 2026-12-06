(function () {
  'use strict';

  const ROOT = '/api/v1/finance';

  async function request(path, options = {}) {
    if (!window.StudyForge?.api) throw new Error('NovaFlow API 尚未就绪');
    return window.StudyForge.api(`${ROOT}${path}`, options);
  }

  window.StudyForgeFinanceAPI = {
    request,
    get: (path) => request(path),
    post: (path, body) => request(path, { method: 'POST', body }),
    put: (path, body) => request(path, { method: 'PUT', body }),
    patch: (path, body) => request(path, { method: 'PATCH', body }),
    delete: (path) => request(path, { method: 'DELETE' }),
  };
})();
