(() => {
  'use strict';

  const root = document.querySelector('#swagger-ui');
  const tagNavigation = document.querySelector('[data-tag-navigation]');
  const operationCount = document.querySelector('[data-operation-count]');
  const serviceState = document.querySelector('[data-service-state]');
  const baseUrl = document.querySelector('[data-base-url]');
  const healthToggle = document.querySelector('[data-health-toggle]');
  const healthPanel = document.querySelector('[data-health-panel]');
  const healthResult = document.querySelector('[data-health-result]');
  const healthLatency = document.querySelector('[data-health-latency]');
  const healthVersion = document.querySelector('[data-health-version]');
  const runtimeToken = window.__STUDYFORGE_RUNTIME_TOKEN__ || '';

  if (baseUrl) baseUrl.textContent = window.location.origin;

  const translations = new Map([
    ['Try it out', '在线调试'],
    ['Cancel', '取消'],
    ['Execute', '发送请求'],
    ['Clear', '清空'],
    ['Parameters', '参数'],
    ['Request body', '请求体'],
    ['Responses', '响应'],
    ['Response headers', '响应头'],
    ['Schemas', '数据模型'],
    ['Schema', '字段结构'],
    ['Example Value', '示例值'],
    ['Model', '模型'],
    ['Authorize', '授权'],
    ['Available authorizations', '可用授权'],
    ['Close', '关闭'],
    ['No parameters', '无参数'],
    ['required', '必填'],
    ['default', '默认'],
    ['Code', '状态码'],
    ['Description', '说明'],
    ['Links', '关联'],
    ['Successful Response', '请求成功'],
    ['Media type', '媒体类型'],
    ['Controls Accept header.', '设置 Accept 请求头。'],
    ['No links', '暂无关联'],
    ['Expand all', '展开全部'],
    ['Collapse all', '收起全部'],
  ]);

  function runtimeHeaders(method = 'GET') {
    const headers = {};
    if (!runtimeToken) return headers;
    headers['X-StudyForge-Runtime-Token'] = runtimeToken;
    if (!['GET', 'HEAD', 'OPTIONS'].includes(String(method).toUpperCase())) {
      headers['X-StudyForge-Runtime-Request'] = '1';
    }
    return headers;
  }

  async function request(path) {
    const response = await fetch(path, {
      credentials: 'same-origin',
      headers: runtimeHeaders(),
    });
    if (!response.ok) {
      throw new Error(`${path} 返回 ${response.status}`);
    }
    return response.json();
  }

  function collectTags(spec) {
    const counts = new Map();
    Object.values(spec.paths || {}).forEach((pathItem) => {
      Object.entries(pathItem || {}).forEach(([method, operation]) => {
        if (!operation || typeof operation !== 'object') return;
        if (!['get', 'post', 'put', 'patch', 'delete', 'head', 'options'].includes(method)) return;
        const tags = Array.isArray(operation.tags) && operation.tags.length
          ? operation.tags
          : ['其他接口'];
        tags.forEach((tag) => counts.set(tag, (counts.get(tag) || 0) + 1));
      });
    });
    const declared = (spec.tags || []).map((item) => item.name).filter(Boolean);
    const names = [...declared, ...counts.keys()].filter(
      (name, index, values) => values.indexOf(name) === index,
    );
    return names.map((name) => ({ name, count: counts.get(name) || 0 }));
  }

  function renderTagNavigation(tags) {
    if (!tagNavigation) return;
    tagNavigation.replaceChildren();
    tags.forEach((tag) => {
      const button = document.createElement('button');
      button.type = 'button';
      button.dataset.apiTag = tag.name;
      const label = document.createElement('b');
      label.textContent = tag.name;
      const count = document.createElement('span');
      count.textContent = String(tag.count);
      button.append(label, count);
      button.addEventListener('click', () => {
        const target = [...document.querySelectorAll('.opblock-tag')].find(
          (heading) => heading.textContent.trim().startsWith(tag.name),
        );
        if (!target) return;
        target.scrollIntoView({ block: 'start', behavior: 'smooth' });
        document.querySelectorAll('[data-api-tag]').forEach((item) => {
          item.classList.toggle('is-active', item === button);
        });
      });
      tagNavigation.append(button);
    });
  }

  function translateSwaggerLabels() {
    if (!root) return;
    const filter = root.querySelector('.operation-filter-input');
    if (filter && filter.placeholder === 'Filter by tag or path') {
      filter.placeholder = '按分组、路径或接口说明筛选';
    }
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    const nodes = [];
    while (walker.nextNode()) nodes.push(walker.currentNode);
    nodes.forEach((node) => {
      const original = node.nodeValue || '';
      const trimmed = original.trim();
      const translated = translations.get(trimmed);
      if (!translated) return;
      const leading = original.slice(0, original.indexOf(trimmed));
      const trailing = original.slice(original.indexOf(trimmed) + trimmed.length);
      node.nodeValue = `${leading}${translated}${trailing}`;
    });
  }

  function observeSwagger() {
    if (!root) return;
    let scheduled = false;
    const scheduleTranslation = () => {
      if (scheduled) return;
      scheduled = true;
      window.requestAnimationFrame(() => {
        scheduled = false;
        translateSwaggerLabels();
      });
    };
    new MutationObserver(scheduleTranslation).observe(root, {
      childList: true,
      subtree: true,
      characterData: true,
    });
    scheduleTranslation();
  }

  async function checkService() {
    const started = performance.now();
    try {
      const health = await request('/api/v1/health');
      const elapsed = Math.max(1, Math.round(performance.now() - started));
      if (serviceState) serviceState.textContent = '服务可用';
      if (healthResult) healthResult.textContent = health.status === 'ok' ? '正常' : '异常';
      if (healthLatency) healthLatency.textContent = `${elapsed} ms`;
      if (healthVersion) healthVersion.textContent = health.version || '—';
      return health;
    } catch {
      if (serviceState) serviceState.textContent = '服务不可用';
      if (healthResult) healthResult.textContent = '请求失败';
      if (healthLatency) healthLatency.textContent = '—';
      if (healthVersion) healthVersion.textContent = '—';
      return null;
    }
  }

  function setHealthPanel(open) {
    if (!healthPanel || !healthToggle) return;
    healthPanel.hidden = !open;
    healthToggle.setAttribute('aria-expanded', String(open));
    if (open) checkService();
  }

  healthToggle?.addEventListener('click', () => {
    setHealthPanel(healthPanel?.hidden !== false);
  });
  document.querySelector('[data-health-close]')?.addEventListener('click', () => {
    setHealthPanel(false);
  });
  document.querySelector('[data-health-refresh]')?.addEventListener('click', () => {
    checkService();
  });
  document.addEventListener('click', (event) => {
    if (!healthPanel || healthPanel.hidden) return;
    if (healthPanel.contains(event.target) || healthToggle?.contains(event.target)) return;
    setHealthPanel(false);
  });
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape') setHealthPanel(false);
  });

  async function initialize() {
    if (!root || !window.SwaggerUIBundle) {
      if (root) root.textContent = 'Swagger UI 资源加载失败。';
      return;
    }

    checkService();
    let spec = null;
    try {
      spec = await request('/openapi.json');
      const tags = collectTags(spec);
      const total = tags.reduce((sum, tag) => sum + tag.count, 0);
      if (operationCount) operationCount.textContent = String(total);
      renderTagNavigation(tags);
    } catch (error) {
      if (operationCount) operationCount.textContent = '—';
      if (tagNavigation) {
        tagNavigation.innerHTML = '<span class="api-docs-index-loading">接口目录暂不可用</span>';
      }
    }

    root.replaceChildren();
    window.StudyForgeApiDocs = window.SwaggerUIBundle({
      dom_id: '#swagger-ui',
      url: '/openapi.json',
      layout: 'BaseLayout',
      deepLinking: true,
      displayRequestDuration: true,
      displayOperationId: false,
      filter: true,
      tryItOutEnabled: false,
      withCredentials: true,
      persistAuthorization: false,
      defaultModelsExpandDepth: 0,
      defaultModelExpandDepth: 2,
      docExpansion: 'list',
      validatorUrl: null,
      oauth2RedirectUrl: `${window.location.origin}/static/vendor/swagger-ui/oauth2-redirect.html`,
      requestInterceptor: (requestValue) => {
        requestValue.credentials = 'same-origin';
        Object.entries(runtimeHeaders(requestValue.method)).forEach(([name, value]) => {
          requestValue.headers[name] = value;
        });
        return requestValue;
      },
      onComplete() {
        observeSwagger();
        translateSwaggerLabels();
      },
    });

    observeSwagger();
    window.addEventListener('hashchange', () => {
      window.requestAnimationFrame(translateSwaggerLabels);
    });
  }

  initialize();
})();
