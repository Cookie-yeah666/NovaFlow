(() => {
  'use strict';

  const runtimeToken = window.__STUDYFORGE_RUNTIME_TOKEN__
    || sessionStorage.getItem('studyforge_runtime_token')
    || localStorage.getItem('studyforge_runtime_token')
    || '';

  const state = {
    ready: null,
    enabled: false,
    capabilities: null,
    user: null,
    source: 'experience',
    refreshPromise: null,
  };

  function csrfCookie() {
    const match = document.cookie.match(/(?:^|;\s*)studyforge_cloud_csrf=([^;]+)/);
    return match ? decodeURIComponent(match[1]) : '';
  }

  function errorFromBody(body, status) {
    const detail = body?.detail;
    const error = new Error(
      typeof detail === 'string'
        ? detail
        : detail?.message || body?.message || `请求失败 (${status})`,
    );
    error.status = status;
    error.code = detail?.code || body?.code || '';
    error.detail = detail?.detail || body?.detail || null;
    return error;
  }

  async function rawRequest(path, options = {}) {
    const headers = new Headers(options.headers || {});
    if (runtimeToken) {
      headers.set('X-StudyForge-Runtime-Token', runtimeToken);
      const method = String(options.method || 'GET').toUpperCase();
      if (!['GET', 'HEAD', 'OPTIONS'].includes(method)) {
        headers.set('X-StudyForge-Runtime-Request', '1');
      }
    }
    if (
      options.body !== undefined
      && options.body !== null
      && !(options.body instanceof FormData)
      && !(options.body instanceof Blob)
      && !headers.has('Content-Type')
    ) {
      headers.set('Content-Type', 'application/json');
    }
    const response = await fetch(path, {
      credentials: 'same-origin',
      ...options,
      headers,
    });
    if (response.ok) {
      if (response.status === 204) return null;
      return response.json();
    }
    let body = null;
    try {
      body = await response.json();
    } catch {
      // Keep the HTTP status when the response is not JSON.
    }
    throw errorFromBody(body, response.status);
  }

  async function refresh() {
    if (state.refreshPromise) return state.refreshPromise;
    const csrf = csrfCookie();
    state.refreshPromise = rawRequest('/api/v1/auth/refresh', {
      method: 'POST',
      headers: csrf ? { 'X-CSRF-Token': csrf } : {},
    })
      .then((session) => {
        state.user = session?.user || null;
        state.source = session?.user ? 'cloud' : state.source;
        return session;
      })
      .catch((error) => {
        state.user = null;
        state.source = 'cloud';
        throw error;
      })
      .finally(() => {
        state.refreshPromise = null;
      });
    return state.refreshPromise;
  }

  async function request(path, options = {}, settings = {}) {
    const authPath = path.startsWith('/api/v1/auth/');
    try {
      return await rawRequest(path, options);
    } catch (error) {
      if (
        error.status !== 401
        || authPath
        || !state.enabled
        || settings.retryAfterRefresh === false
      ) {
        throw error;
      }
      await refresh();
      return rawRequest(path, options);
    }
  }

  async function initialize() {
    try {
      const capabilities = await rawRequest('/api/v1/auth/capabilities', {
        retryAfterRefresh: false,
      });
      state.enabled = capabilities?.enabled === true;
      state.capabilities = capabilities;
    } catch (error) {
      if (error.status === 404 || error.status === 503) {
        state.enabled = false;
        state.source = 'experience';
        return state;
      }
      throw error;
    }

    if (!state.enabled) return state;
    state.source = 'cloud';
    try {
      state.user = await rawRequest('/api/v1/auth/me');
    } catch (error) {
      if (error.status !== 401) throw error;
      try {
        const session = await refresh();
        state.user = session?.user || (await rawRequest('/api/v1/auth/me'));
      } catch {
        state.user = null;
      }
    }
    return state;
  }

  function safeNext(value, fallback = '/app') {
    const candidate = String(value || '');
    if (!candidate.startsWith('/') || candidate.startsWith('//')) return fallback;
    if (!(candidate === '/app' || candidate.startsWith('/app#') || candidate.startsWith('/app?'))) {
      return fallback;
    }
    return candidate;
  }

  function loginUrl(next = '/app') {
    return `/login?next=${encodeURIComponent(safeNext(next))}`;
  }

  async function logout() {
    const csrf = csrfCookie();
    if (state.enabled) {
      await rawRequest('/api/v1/auth/logout', {
        method: 'POST',
        headers: csrf ? { 'X-CSRF-Token': csrf } : {},
      });
    } else {
      await rawRequest('/api/v1/experience/logout', { method: 'POST' });
    }
    state.user = null;
    state.source = state.enabled ? 'cloud' : 'experience';
  }

  state.ready = initialize();
  window.StudyForgeAuth = {
    state,
    ready: state.ready,
    initialize,
    request,
    rawRequest,
    refresh,
    logout,
    safeNext,
    loginUrl,
  };
})();
