(function (global) {
  'use strict';

  const API_ROOT = '/api/v1/literature';
  global.LITERATURE_FRONTEND_BUILD_ID =
    global.LITERATURE_BUILD_ID || 'unknown';
  const LEGACY_TRANSLATE_ENDPOINT = `${API_ROOT}/translate`;
  const TRANSLATION_POLL_DELAYS_MS = [1000, 2000, 3000, 5000, 8000];
  const TRANSLATION_POLL_MAX_MS = 8000;
  const TRANSLATION_MAX_WAIT_MS = 12 * 60 * 1000;
  const TRANSLATION_MAX_NETWORK_RETRIES = 3;
  const TRANSLATION_JOB_STORAGE_PREFIX = 'studyforge.literature.translation.';
  const state = {
    mode: 'explore',
    searchSource: 'local',
    query: '',
    year: '',
    tag: '',
    items: [],
    saved: [],
    notes: [],
    collections: [],
    screening: { counts: {}, items: [] },
    collectionFilter: null,
    activePaperId: null,
    reading: null,
    readingDocument: null,
    readingAnalysis: null,
    readingAssistPanel: 'analysis',
    analysisTab: 'overview',
    readerMode: 'structured',
    structuredView: 'flow',
    pdfAnnotations: [],
    annotationTool: 'select',
    annotationActivePage: 1,
    highlightColor: 'yellow',
    markerColor: 'red',
    markerWidth: 4,
    pdfZoom: 1,
    annotationBusy: false,
    annotationHistory: [],
    annotationFuture: [],
    selectedImage: null,
    imageAnalysisPolling: false,
    readingRelated: null,
    readingLoading: false,
    readingTranslation: null,
    immersive: false,
    sidebarOpen: true,
    citationGraph: null,
    citationDirection: 'references',
    citationGraphLoading: false,
    verification: null,
    dataHealth: null,
    reviewOutline: null,
    matrix: null,
    translationSource: '',
    translation: null,
    translationJob: null,
    translationJobContext: '',
    translationPolling: false,
    translationStarting: false,
    translationConnectionIssue: false,
    translationResultMissing: false,
    translationForce: false,
    translationVisible: true,
    lookup: null,
    lookupBusy: false,
    notice: null,
    modelSettings: null,
    modelSettingsActive: 'text',
    modelSettingsFeedback: null,
    modelCatalogByType: {},
    capabilities: {},
    loading: true,
    busy: false,
    loaded: false,
  };

  let container = null;
  let mounted = false;
  let eventsBound = false;
  let translationPollTimer = null;
  let translationPollGeneration = 0;
  let translationStartPromise = null;
  let imageAnalysisPollTimer = null;
  let imageAnalysisGeneration = 0;
  let layoutValidationGeneration = 0;
  let continuousAnchorGeneration = 0;
  let annotationDrawing = null;

  function core() {
    return global.StudyForge || null;
  }

  async function api(path, options) {
    if (core() && typeof core().api === 'function') {
      return core().api(path, options);
    }
    const response = await fetch(path, {
      credentials: 'same-origin',
      headers: {
        'Content-Type': 'application/json',
        ...(options && options.headers ? options.headers : {}),
      },
      ...(options || {}),
    });
    const body = await response.json().catch(() => ({}));
    if (
      body.detail
      && typeof body.detail === 'object'
      && typeof body.detail.message === 'string'
    ) {
      body.message = body.detail.message;
    }
    if (!response.ok) {
      const error = new Error(body.message || body.detail || '文献服务请求失败');
      error.code = body.code || 'literature_request_failed';
      error.status = response.status;
      throw error;
    }
    return body;
  }

  async function apiWithTimeout(path, options, timeoutMs) {
    const controller = new AbortController();
    const timer = global.setTimeout(() => controller.abort(), timeoutMs);
    try {
      return await api(path, {
        ...(options || {}),
        signal: controller.signal,
      });
    } catch (error) {
      if (error?.name === 'AbortError') {
        const timeoutError = new Error('翻译状态查询超时');
        timeoutError.code = 'literature_translation_poll_timeout';
        timeoutError.status = 0;
        throw timeoutError;
      }
      throw error;
    } finally {
      global.clearTimeout(timer);
    }
  }

  function toast(message, type) {
    if (core() && typeof core().toast === 'function') {
      core().toast(message, type);
      return;
    }
    state.notice = { message, type: type || 'info' };
  }

  function emit(name, payload) {
    if (core() && typeof core().emit === 'function') {
      core().emit(name, payload);
    }
  }

  function escapeHtml(value) {
    return String(value ?? '')
      .replaceAll('&', '&amp;')
      .replaceAll('<', '&lt;')
      .replaceAll('>', '&gt;')
      .replaceAll('"', '&quot;')
      .replaceAll("'", '&#039;');
  }

  const MODEL_CONFIG_META = {
    text: {
      label: '文本模型',
      description: '用于全文翻译、论文总结、文献问答和学术内容整理。',
    },
    vision: {
      label: '视觉模型',
      description: '用于架构图、流程图、实验图表、电路图和图片内容理解。',
    },
    ocr: {
      label: 'OCR 引擎',
      description: '用于扫描版 PDF、图片内文字和局部区域文字识别。',
    },
  };

  function renderStandaloneModelSettings() {
    const settings = state.modelSettings || {};
    const sections = settings.sections || {};
    const providerCatalog = settings.provider_catalog || {};
    const activeType = state.modelSettingsActive;
    const modelOptions = state.modelCatalogByType[activeType]
      || Object.values(providerCatalog.models || {});
    const meta = MODEL_CONFIG_META[activeType] || MODEL_CONFIG_META.text;
    const section = sections[activeType] || {};
    const feedback = state.modelSettingsFeedback;
    const isOCR = activeType === 'ocr';
    return `
      <div class="literature-model-settings-modal" role="dialog" aria-modal="true"
        aria-label="模型与 API 设置">
        <div class="literature-model-settings-dialog">
          <header class="literature-model-settings-head">
            <div>
              <span class="literature-eyebrow">统一设置 · 模型与识别</span>
              <h2>AI 服务与模型</h2>
              <p>默认连接 DeepSeek。配置一次后，论文分析、翻译、图片理解和 OCR 使用对应能力。</p>
            </div>
            <button type="button" data-settings-close aria-label="关闭设置">×</button>
          </header>
          <div class="literature-model-settings-layout">
            <nav aria-label="配置分类">
              ${Object.entries(MODEL_CONFIG_META).map(([type, item]) => `
                <button type="button" data-settings-tab="${type}"
                  class="${type === activeType ? 'is-active' : ''}">
                  <span>${escapeHtml(item.label)}</span>
                  <small>${sections[type]?.configured ? '已配置' : '未配置'}</small>
                </button>`).join('')}
              <div class="literature-model-storage-note">
                <strong>密钥安全</strong>
                <span>${escapeHtml(
                  settings.storage?.kind === 'windows_dpapi'
                    ? 'Windows DPAPI 加密'
                    : settings.storage?.kind || '后端安全存储'
                )}</span>
                <small>页面只显示掩码，不返回完整 API Key。</small>
              </div>
            </nav>
            <section class="literature-model-settings-panel">
              <header>
                <div>
                  <span class="literature-eyebrow">${isOCR ? 'Local OCR' : 'OpenAI-compatible'}</span>
                  <h3>${escapeHtml(meta.label)}</h3>
                  <p>${escapeHtml(meta.description)}</p>
                </div>
                <span class="literature-model-config-state ${section.configured ? 'is-ready' : ''}">
                  ${section.configured ? '已配置' : '未配置'}
                </span>
              </header>
              <div class="literature-model-current">
                <span>来源：${escapeHtml(section.source || 'not_configured')}</span>
                <span>模型：${escapeHtml(section.model || section.engine || '尚未选择')}</span>
                <span>密钥：${escapeHtml(section.key_masked || (section.has_api_key ? '已保存' : '未保存'))}</span>
              </div>
              ${feedback ? `
                <div class="literature-model-feedback is-${escapeHtml(feedback.status)}">
                  ${escapeHtml(feedback.message)}
                </div>` : ''}
              <form data-standalone-model-form="${activeType}">
                ${isOCR ? `
                  <div class="literature-model-form-grid">
                    <label><span>OCR 引擎</span>
                      <select name="engine">
                        ${[
                          ['windows_media_ocr', 'Windows 本地 OCR'],
                          ['paddleocr', 'PaddleOCR'],
                          ['tesseract', 'Tesseract'],
                        ].map(([value, label]) => `
                          <option value="${value}" ${section.engine === value ? 'selected' : ''}>
                            ${label}
                          </option>`).join('')}
                      </select>
                    </label>
                    <label><span>识别语言</span>
                      <input name="language" value="${escapeHtml(section.language || 'zh-Hans-CN')}">
                    </label>
                    <label><span>识别超时（秒）</span>
                      <input name="timeout_seconds" type="number" min="5" max="600"
                        value="${Number(section.timeout_seconds || 90)}">
                    </label>
                    <label class="literature-model-enabled">
                      <input name="enabled" type="checkbox" ${section.enabled === false ? '' : 'checked'}>
                      <span>启用此 OCR 引擎</span>
                    </label>
                  </div>
                  <p class="literature-model-help">
                    当前状态：${escapeHtml(section.health?.status || '待检查')} ·
                    ${escapeHtml(section.health?.preferred_engine || section.engine || '无可用引擎')}
                  </p>
                ` : `
                  <div class="literature-model-form-grid">
                    <label><span>服务商名称</span>
                      <input name="provider" value="${escapeHtml(section.provider || 'DeepSeek')}"
                        placeholder="例如 DeepSeek、DashScope 或自定义">
                    </label>
                    <label><span>模型名称</span>
                      <input name="model" value="${escapeHtml(section.model || 'deepseek-flash')}"
                        list="standalone-model-list"
                        placeholder="DeepSeek 模型名称">
                    </label>
                  </div>
                  <label><span>API Base URL</span>
                    <input name="base_url" value="${escapeHtml(section.base_url || 'https://api.deepseek.com')}"
                      placeholder="https://api.deepseek.com">
                  </label>
                  <label><span>API Key</span>
                    <div class="literature-model-secret">
                      <input name="api_key" type="password" autocomplete="new-password"
                        placeholder="${escapeHtml(section.key_masked || '首次配置必须填写 API Key')}">
                      <button type="button" data-settings-toggle-secret>显示</button>
                    </div>
                    <small>已保存密钥时留空表示保持不变。</small>
                  </label>
                  <details class="literature-model-advanced">
                    <summary>高级参数</summary>
                    <div class="literature-model-form-grid">
                      <label><span>请求超时（秒）</span>
                        <input name="timeout_seconds" type="number" min="5" max="600"
                          value="${Number(section.timeout_seconds || 120)}">
                      </label>
                      <label><span>最大输入长度</span>
                        <input name="max_input_chars" type="number" min="2000" max="1000000"
                          value="${Number(section.max_input_chars || 120000)}">
                      </label>
                      <label class="literature-model-enabled">
                        <input name="enabled" type="checkbox" ${section.enabled === false ? '' : 'checked'}>
                        <span>启用此模型</span>
                      </label>
                    </div>
                  </details>
                `}
                ${!isOCR ? `
                  <datalist id="standalone-model-list">
                    ${modelOptions.map((item) => `
                      <option value="${escapeHtml(item.id || item)}">
                        ${escapeHtml(item.label || item.id || item)}
                      </option>`).join('')}
                  </datalist>` : ''}
                <div class="literature-model-form-actions">
                  ${activeType === 'vision' && sections.text?.configured ? `
                    <button type="button" class="literature-secondary"
                      data-settings-copy-text>使用文本模型配置</button>` : ''}
                  ${!isOCR ? `
                    <button type="button" class="literature-secondary"
                      data-settings-discover="${activeType}">获取模型列表</button>` : ''}
                  <button type="submit" class="literature-primary">保存配置</button>
                  <button type="button" class="literature-secondary"
                    data-settings-test="${activeType}">真实测试连接</button>
                  <button type="button" class="literature-text-button"
                    data-settings-reload>重新读取</button>
                  <button type="button" class="literature-text-button is-danger"
                    data-settings-delete="${activeType}">清空配置</button>
                </div>
                <p class="literature-model-help">
                  最近测试：${escapeHtml(section.test_status || 'not_tested')}
                  ${section.last_test_error ? ` · ${escapeHtml(section.last_test_error)}` : ''}
                </p>
              </form>
            </section>
          </div>
        </div>
      </div>`;
  }

  function closeStandaloneModelSettings() {
    document.querySelector('[data-standalone-model-settings]')?.remove();
  }

  function paintStandaloneModelSettings() {
    closeStandaloneModelSettings();
    const host = document.createElement('div');
    host.dataset.standaloneModelSettings = 'true';
    host.innerHTML = renderStandaloneModelSettings();
    document.body.appendChild(host);
    const modal = host.querySelector('.literature-model-settings-modal');
    modal.addEventListener('click', handleStandaloneModelSettingsClick);
    modal.addEventListener('submit', handleStandaloneModelSettingsSubmit);
  }

  async function loadStandaloneModelSettings() {
    state.modelSettings = await api('/api/v1/settings/models');
    const sections = state.modelSettings?.sections || {};
    if (!MODEL_CONFIG_META[state.modelSettingsActive]) {
      state.modelSettingsActive = 'text';
    }
    if (sections[state.modelSettingsActive]?.configured) return;
    state.modelSettingsActive = Object.keys(MODEL_CONFIG_META).find(
      (type) => !sections[type]?.configured
    ) || state.modelSettingsActive;
  }

  async function openLiteratureModelSettings() {
    try {
      await loadStandaloneModelSettings();
      paintStandaloneModelSettings();
    } catch (error) {
      setNotice(`无法读取模型配置：${errorMessage(error)}`, 'error');
      paint();
    }
  }

  async function handleStandaloneModelSettingsClick(event) {
    if (event.target.closest('[data-settings-close]')) {
      closeStandaloneModelSettings();
      return;
    }
    const tab = event.target.closest('[data-settings-tab]');
    if (tab) {
      state.modelSettingsActive = tab.dataset.settingsTab;
      state.modelSettingsFeedback = null;
      paintStandaloneModelSettings();
      return;
    }
    if (event.target.closest('[data-settings-reload]')) {
      state.modelSettingsFeedback = null;
      await openLiteratureModelSettings();
      return;
    }
    if (event.target.closest('[data-settings-toggle-secret]')) {
      const input = event.target.closest('.literature-model-secret')?.querySelector('input');
      if (input) {
        input.type = input.type === 'password' ? 'text' : 'password';
        event.target.closest('[data-settings-toggle-secret]').textContent =
          input.type === 'password' ? '显示' : '隐藏';
      }
      return;
    }
    if (event.target.closest('[data-settings-copy-text]')) {
      try {
        state.modelSettings = await api(
          '/api/v1/settings/models/vision/use-text',
          { method: 'POST' },
        );
        state.modelSettingsFeedback = {
          status: 'success',
          message: '已将文本模型配置复制到视觉模型。',
        };
      } catch (error) {
        state.modelSettingsFeedback = {
          status: 'error',
          message: `复制配置失败：${errorMessage(error)}`,
        };
      }
      paintStandaloneModelSettings();
      return;
    }
    const discoverButton = event.target.closest('[data-settings-discover]');
    if (discoverButton) {
      const type = discoverButton.dataset.settingsDiscover;
      discoverButton.disabled = true;
      discoverButton.textContent = '获取中…';
      try {
        const result = await api(
          `/api/v1/settings/models/discover/${encodeURIComponent(type)}`
        );
        state.modelCatalogByType[type] = result.models || [];
        state.modelSettingsFeedback = {
          status: 'success',
          message: `已获取 ${result.models?.length || 0} 个模型。`,
        };
      } catch (error) {
        state.modelSettingsFeedback = {
          status: 'error',
          message: `获取模型列表失败：${errorMessage(error)}`,
        };
      }
      paintStandaloneModelSettings();
      return;
    }
    const testButton = event.target.closest('[data-settings-test]');
    if (testButton) {
      const type = testButton.dataset.settingsTest;
      testButton.disabled = true;
      testButton.textContent = '测试中…';
      try {
        const result = await api(`/api/v1/settings/models/${type}/test`, {
          method: 'POST',
        });
        state.modelSettingsFeedback = {
          status: 'success',
          message: `连接成功：${result.model || result.engine || type}`
            + (result.latency_ms ? ` · ${result.latency_ms} ms` : ''),
        };
      } catch (error) {
        state.modelSettingsFeedback = {
          status: 'error',
          message: `连接失败：${errorMessage(error)}`,
        };
      }
      await loadStandaloneModelSettings();
      paintStandaloneModelSettings();
      return;
    }
    const deleteButton = event.target.closest('[data-settings-delete]');
    if (deleteButton) {
      const type = deleteButton.dataset.settingsDelete;
      if (!global.confirm(`确定清空${MODEL_CONFIG_META[type]?.label || type}配置？`)) {
        return;
      }
      try {
        state.modelSettings = await api(`/api/v1/settings/models/${type}`, {
          method: 'DELETE',
        });
        state.modelSettingsFeedback = {
          status: 'success',
          message: '配置已清空。',
        };
        paintStandaloneModelSettings();
      } catch (error) {
        state.modelSettingsFeedback = {
          status: 'error',
          message: `清空失败：${errorMessage(error)}`,
        };
        paintStandaloneModelSettings();
      }
    }
  }

  async function handleStandaloneModelSettingsSubmit(event) {
    const form = event.target.closest('[data-standalone-model-form]');
    if (!form) return;
    event.preventDefault();
    const type = form.dataset.standaloneModelForm;
    const values = Object.fromEntries(new FormData(form).entries());
    values.enabled = form.querySelector('[name="enabled"]')?.checked !== false;
    if (type === 'ocr') {
      values.timeout_seconds = Number(values.timeout_seconds);
    } else {
      values.timeout_seconds = Number(values.timeout_seconds);
      values.max_input_chars = Number(values.max_input_chars);
    }
    const submit = form.querySelector('[type="submit"]');
    submit.disabled = true;
    submit.textContent = '保存中…';
    try {
      state.modelSettings = await api(`/api/v1/settings/models/${type}`, {
        method: 'PUT',
        body: JSON.stringify(values),
      });
      state.modelSettingsFeedback = {
        status: 'success',
        message: '配置已保存，密钥已安全存储。',
      };
      paintStandaloneModelSettings();
    } catch (error) {
      state.modelSettingsFeedback = {
        status: 'error',
        message: `保存失败：${errorMessage(error)}`,
      };
      paintStandaloneModelSettings();
    }
  }

  function safeUrl(value) {
    try {
      const url = new URL(String(value || ''), global.location.origin);
      return ['http:', 'https:'].includes(url.protocol) ? url.href : '#';
    } catch (_error) {
      return '#';
    }
  }

  function noteCount(paperId) {
    return state.notes.filter((note) => note.paper_id === paperId).length;
  }

  function activePaper() {
    return state.saved.find((paper) => paper.paper_id === state.activePaperId)
      || state.saved[0]
      || null;
  }

  function currentScreening(paperId) {
    return (state.screening.items || []).find(
      (item) => item.paper_id === paperId
    ) || { paper_id: paperId, status: 'pending', reason: '' };
  }

  function renderScreeningControl(paper) {
    if (!paper) return '';
    const screening = currentScreening(paper.paper_id);
    return `
      <div class="literature-screening-control">
        <label>
          <span>综述筛选</span>
          <select data-screening-status>
            ${[
              ['pending', '待筛选'],
              ['included', '纳入'],
              ['excluded', '排除'],
              ['full_text', '待全文'],
            ].map(([value, label]) => `
              <option value="${value}" ${screening.status === value ? 'selected' : ''}>
                ${label}
              </option>`).join('')}
          </select>
        </label>
        <input data-screening-reason maxlength="2000"
          value="${escapeHtml(screening.reason || '')}" placeholder="筛选理由">
        <button type="button" class="literature-secondary"
          data-save-screening="${escapeHtml(paper.paper_id)}">保存状态</button>
      </div>`;
  }

  function renderCollectionsPanel(paper) {
    return `
      <section class="literature-collections-panel">
        <span class="literature-eyebrow">Collections</span>
        <h2>文献集合</h2>
        <div class="literature-collection-list">
          ${state.collections.length ? state.collections.map((collection) => `
            <div class="literature-collection-row
              ${state.collectionFilter === collection.collection_id ? 'is-active' : ''}">
              <button type="button" data-filter-collection="${escapeHtml(collection.collection_id)}">
                <strong>${escapeHtml(collection.name)}</strong>
                <span>${collection.count} 篇</span>
              </button>
              <button type="button" data-delete-collection="${escapeHtml(collection.collection_id)}"
                aria-label="删除集合">×</button>
            </div>`).join('') : `
            <p class="literature-muted">还没有文献集合。</p>`}
        </div>
        ${paper && state.collections.length ? `
          <div class="literature-add-collection">
            <select data-collection-select>
              ${state.collections.map((collection) => `
                <option value="${escapeHtml(collection.collection_id)}">
                  ${escapeHtml(collection.name)}
                </option>`).join('')}
            </select>
            <button type="button" class="literature-secondary"
              data-add-to-collection="${escapeHtml(paper.paper_id)}">加入</button>
          </div>` : ''}
        <form class="literature-collection-form" data-collection-form>
          <input name="name" required maxlength="120" placeholder="新集合名称">
          <input name="description" maxlength="1000" placeholder="说明（可选）">
          <button type="submit" class="literature-secondary">新建集合</button>
        </form>
      </section>`;
  }

  function renderPlainText(value) {
    return String(value || '')
      .split(/\n{2,}/)
      .map((paragraph) => `<p>${escapeHtml(paragraph).replaceAll('\n', '<br>')}</p>`)
      .join('');
  }

  function renderAnnotatedText(value, highlights) {
    const text = String(value || '');
    const marks = (highlights || [])
      .filter((highlight) => (
        Number.isInteger(highlight.start_offset)
        && Number.isInteger(highlight.end_offset)
        && highlight.start_offset >= 0
        && highlight.end_offset > highlight.start_offset
        && highlight.end_offset <= text.length
      ))
      .sort((left, right) => left.start_offset - right.start_offset);
    if (!marks.length) return renderPlainText(text);
    let cursor = 0;
    let html = '';
    for (const mark of marks) {
      if (mark.start_offset < cursor) continue;
      html += escapeHtml(text.slice(cursor, mark.start_offset)).replaceAll('\n', '<br>');
      html += `<mark class="literature-inline-highlight is-${escapeHtml(mark.color)}"
        data-highlight-id="${escapeHtml(mark.highlight_id)}"
        title="${escapeHtml(mark.note || '高亮批注')}">${
          escapeHtml(text.slice(mark.start_offset, mark.end_offset)).replaceAll('\n', '<br>')
        }</mark>`;
      cursor = mark.end_offset;
    }
    html += escapeHtml(text.slice(cursor)).replaceAll('\n', '<br>');
    return `<p>${html}</p>`;
  }

  function renderSelectionActions() {
    if (!state.lookup?.paperId) return '';
    return `
      <div class="literature-selection-actions">
        <div>
          <select data-highlight-color aria-label="高亮颜色">
            <option value="yellow">黄色高亮</option>
            <option value="green">绿色高亮</option>
            <option value="blue">蓝色高亮</option>
            <option value="pink">粉色高亮</option>
          </select>
          <input data-highlight-note maxlength="2000" placeholder="可选批注">
        </div>
        <button type="button" class="literature-primary" data-save-highlight>
          保存高亮
        </button>
      </div>`;
  }

  function resetPaperTools() {
    stopTranslationPolling();
    stopImageAnalysisPolling();
    state.translationSource = '';
    state.translation = null;
    state.translationJob = null;
    state.translationJobContext = '';
    state.translationPolling = false;
    state.translationStarting = false;
    state.translationConnectionIssue = false;
    state.translationResultMissing = false;
    translationStartPromise = null;
    state.translationVisible = true;
    state.lookup = null;
    state.lookupBusy = false;
    state.readingTranslation = null;
    state.selectedImage = null;
    state.readerMode = 'structured';
    state.structuredView = 'flow';
    state.immersive = false;
    state.sidebarOpen = true;
    state.readingAssistPanel = 'analysis';
    state.analysisTab = 'overview';
    state.pdfAnnotations = [];
    state.annotationTool = 'select';
    state.annotationActivePage = 1;
    state.pdfZoom = 1;
    state.annotationHistory = [];
    state.annotationFuture = [];
    state.annotationBusy = false;
    annotationDrawing = null;
  }

  function stopTranslationPolling() {
    translationPollGeneration += 1;
    if (translationPollTimer !== null) {
      global.clearTimeout(translationPollTimer);
      translationPollTimer = null;
    }
    state.translationPolling = false;
  }

  function stopImageAnalysisPolling() {
    imageAnalysisGeneration += 1;
    if (imageAnalysisPollTimer !== null) {
      global.clearTimeout(imageAnalysisPollTimer);
      imageAnalysisPollTimer = null;
    }
    state.imageAnalysisPolling = false;
  }

  function translationJobIsActive(job) {
    return Boolean(job && ['queued', 'running'].includes(job.status));
  }

  /* Legacy renderer retained during migration.
  function renderTranslationJobStatusLegacy() {
    const job = state.translationJob;
    if (!job || job.status === 'completed' || job.status === 'not_started') return '';
    const labels = {
      queued: '已进入后台队列',
      running: '正在后台翻译',
      retrying: '正在从检查点重试',
      failed: '翻译失败',
      cancelled: '翻译已取消',
    };
    const progress = Math.max(0, Math.min(100, Number(job.progress || 0)));
    return `
      <div class="literature-translation-job ${job.status === 'failed' ? 'is-error' : ''}"
        data-translation-job="${escapeHtml(job.job_id || '')}">
        <div>
          <strong>${escapeHtml(labels[job.status] || job.status)}</strong>
          <span>${job.completed_chunks || 0} / ${job.chunk_count || '?'} 个分块</span>
        </div>
        <progress max="100" value="${progress}">${progress}%</progress>
        ${job.error_message ? `<p>${escapeHtml(job.error_message)}</p>` : ''}
        ${job.retryable && job.job_id ? `
          <button type="button" class="literature-secondary" data-retry-translation>
            从检查点重试
          </button>` : ''}
      </div>`;
  }

  */

  function renderTranslationJobStatus() {
    const job = state.translationJob;
    if (!job || job.status === 'idle') return '';
    const translated = state.translationJobContext === 'reading'
      ? state.readingTranslation
      : state.translation;
    if (job.status === 'completed' && translated) return '';
    const labels = {
      queued: '已进入后台队列',
      running: '正在后台翻译',
      completed: state.translationResultMissing
        ? '任务已完成，译文读取失败'
        : '任务已完成，正在读取译文',
      failed: '翻译失败',
      cancelled: '翻译已取消',
    };
    const progress = Math.max(
      0,
      Math.min(100, Number(job.percent ?? job.progress ?? 0)),
    );
    const canCancel = translationJobIsActive(job);
    const canResume = !state.translationPolling && (
      state.translationConnectionIssue
      || state.translationResultMissing
      || job.status === 'completed'
    );
    return `
      <div class="literature-translation-job ${
        ['failed', 'cancelled'].includes(job.status)
        || state.translationConnectionIssue
          ? 'is-error'
          : ''
      }" data-translation-job="${escapeHtml(job.job_id || '')}">
        <div>
          <strong>${escapeHtml(labels[job.status] || job.status)}</strong>
          <span>${job.completed_chunks || 0} /
            ${job.total_chunks || job.chunk_count || '?'} 个分块</span>
        </div>
        <progress max="100" value="${progress}">${progress}%</progress>
        ${job.error_message ? `<p>${escapeHtml(job.error_message)}</p>` : ''}
        ${state.translationConnectionIssue
          ? '<p>网络连接暂时中断，后台任务未停止。</p>'
          : ''}
        ${job.retryable && job.status === 'failed' && job.job_id ? `
          <button type="button" class="literature-secondary" data-retry-translation>
            从检查点重试
          </button>` : ''}
        ${canResume ? `
          <button type="button" class="literature-secondary" data-resume-translation>
            继续查询任务
          </button>` : ''}
        ${canCancel ? `
          <button type="button" class="literature-danger" data-cancel-translation>
            取消翻译
          </button>` : ''}
      </div>`;
  }

  function renderLookupPopover() {
    if (!state.lookup) return '';
    const position = state.lookup.position || {};
    const style = [
      `left:${Number(position.left || 20)}px`,
      `top:${Number(position.top || 20)}px`,
    ].join(';');
    if (state.lookup.status === 'loading') {
      return `
        <aside class="literature-lookup" data-lookup-popover style="${style}">
          <div class="literature-lookup-head">
            <strong>${escapeHtml(state.lookup.term)}</strong>
            <button type="button" data-close-lookup aria-label="关闭查词">×</button>
          </div>
          <p>正在结合上下文判断词义…</p>
        </aside>`;
    }
    if (state.lookup.status === 'selection') {
      return `
        <aside class="literature-lookup" data-lookup-popover style="${style}">
          <div class="literature-lookup-head">
            <strong>${escapeHtml(state.lookup.term)}</strong>
            <button type="button" data-close-lookup aria-label="关闭">×</button>
          </div>
          <p>${escapeHtml(state.lookup.message || '已记录选区，可保存高亮或批注。')}</p>
          ${renderSelectionActions()}
        </aside>`;
    }
    if (state.lookup.status === 'error') {
      return `
        <aside class="literature-lookup is-error" data-lookup-popover style="${style}">
          <div class="literature-lookup-head">
            <strong>${escapeHtml(state.lookup.term)}</strong>
            <button type="button" data-close-lookup aria-label="关闭查词">×</button>
          </div>
          <p>${escapeHtml(state.lookup.message)}</p>
          ${renderSelectionActions()}
        </aside>`;
    }
    const result = state.lookup.result;
    return `
      <aside class="literature-lookup" data-lookup-popover style="${style}">
        <div class="literature-lookup-head">
          <div>
            <strong>${escapeHtml(result.term || result.selected_text)}</strong>
            ${result.pronunciation ? `<span>${escapeHtml(result.pronunciation)}</span>` : ''}
          </div>
          <button type="button" data-close-lookup aria-label="关闭查词">×</button>
        </div>
        <p class="literature-lookup-context">${escapeHtml(result.contextual_translation)}</p>
        ${result.context_reason ? `<p>${escapeHtml(result.context_reason)}</p>` : ''}
        <ol class="literature-meaning-list">
          ${result.candidates.map((candidate) => `
            <li>
              <div>
                <strong>${escapeHtml(candidate.meaning)}</strong>
                <span>${Math.round(candidate.confidence * 100)}%</span>
              </div>
              ${candidate.reason ? `<p>${escapeHtml(candidate.reason)}</p>` : ''}
              <i style="--confidence:${Math.max(4, candidate.confidence * 100)}%"></i>
            </li>`).join('')}
        </ol>
        <small>词义由 AI 结合上下文判断，请回到原文核对。</small>
        ${renderSelectionActions()}
      </aside>`;
  }

  function allTags() {
    return [...new Set(state.items.flatMap((paper) => paper.tags || []))].sort();
  }

  function sourceBadge(paper) {
    if (paper.external || paper.is_external || paper.source_status === 'external_index') {
      return '<span class="literature-source-badge is-external">外部索引</span>';
    }
    if (paper.is_local) {
      return '<span class="literature-source-badge is-local">本地论文</span>';
    }
    if (paper.source_status === 'direct_link') {
      return '<span class="literature-source-badge is-linked">来源直链</span>';
    }
    return '<span class="literature-source-badge is-review">待核验来源</span>';
  }

  function errorMessage(error) {
    if (error && error.code === 'literature_empty') {
      return error.message;
    }
    if (error && error.status === 0) {
      return '文献服务连接失败，请检查网络；本地已加载内容仍可查看。';
    }
    return error && error.message ? error.message : '文献服务暂时不可用。';
  }

  function renderNotice() {
    if (!state.notice) return '';
    return `
      <div class="literature-notice is-${escapeHtml(state.notice.type || 'info')}"
        role="status" aria-live="polite">
        <span>${escapeHtml(state.notice.message)}</span>
        <button type="button" data-dismiss-notice aria-label="关闭提示">×</button>
      </div>`;
  }

  function renderHeading() {
    return `
      <header class="literature-heading">
        <div class="literature-heading-copy">
          <span class="literature-eyebrow">Research Library</span>
          <h1>文献研究</h1>
          <p>从检索到收藏，从阅读笔记到可追溯的综述证据表。</p>
        </div>
        <div class="literature-heading-tools">
          <div class="literature-heading-stats">
            <span><strong>${state.saved.length}</strong> 篇在库</span>
            <span><strong>${state.notes.length}</strong> 条笔记</span>
            <span><strong>${(state.screening.items || []).length}</strong> 篇筛选中</span>
          </div>
          <div class="literature-quick-actions">
            <button type="button" class="literature-secondary"
              data-open-model-settings>模型设置</button>
            <button type="button" class="literature-secondary"
              data-quick-import>＋ 导入论文</button>
            <button type="button" class="literature-primary"
              data-literature-mode="review">整理综述</button>
          </div>
        </div>
      </header>`;
  }

  function renderTabs() {
    const tabs = [
      ['explore', '01', '探索', state.items.length],
      ['reading', '02', '阅读', state.reading ? 1 : 0],
      ['library', '03', '文献库', state.saved.length],
      ['review', '04', '综述', state.saved.length],
    ];
    return `
      <nav class="literature-tabs" aria-label="文献研究视图">
        ${tabs.map(([value, index, label, count]) => `
          <button type="button" class="literature-tab ${state.mode === value ? 'is-active' : ''}"
            data-literature-mode="${value}" aria-current="${state.mode === value ? 'page' : 'false'}">
            <span>${index}</span>
            <strong>${escapeHtml(label)}</strong>
            <em>${count}</em>
          </button>`).join('')}
      </nav>`;
  }

  function renderExplore() {
    const tags = allTags();
    const sourceLabel = {
      local: '本地全文与目录',
      openalex: 'OpenAlex 官方 API',
      crossref: 'Crossref 官方 API',
    }[state.searchSource] || '本地全文与目录';
    return `
      <details class="literature-import-entry">
        <summary>
          <span class="literature-eyebrow">Local paper</span>
          <strong>新建：导入本地论文</strong>
          <small>文件只进入当前用户的文献研究空间</small>
        </summary>
        <form class="literature-import-form" data-local-paper-import>
          <label class="literature-import-file">
            <span>论文文件</span>
            <input type="file" name="file" required
              accept=".pdf,.docx,.txt,.md,.markdown,.html,.htm,.tex">
            <small>支持 PDF、DOCX、TXT、Markdown、HTML、TeX，最大 20 MB</small>
          </label>
          <label>
            <span>标题（可留空）</span>
            <input name="title" maxlength="300" placeholder="默认使用文件名或文档元数据">
          </label>
          <label>
            <span>作者</span>
            <input name="authors" maxlength="1000" placeholder="多位作者用逗号分隔">
          </label>
          <label>
            <span>年份</span>
            <input name="year" type="number" min="1800" max="2100" placeholder="可选">
          </label>
          <label>
            <span>期刊 / 会议</span>
            <input name="venue" maxlength="200" placeholder="可选">
          </label>
          <label>
            <span>标签</span>
            <input name="tags" maxlength="500" placeholder="例如 RAG, Education">
          </label>
          <label>
            <span>所属方向</span>
            <input name="domain" maxlength="300" placeholder="例如 教育人工智能 · 证据推理">
          </label>
          <label class="literature-import-wide">
            <span>延伸方向</span>
            <input name="extension" maxlength="500"
              placeholder="这篇论文可以延伸到哪个研究问题？">
          </label>
          <label class="literature-import-wide">
            <span>来源链接（可选）</span>
            <input name="source_url" type="url" maxlength="1000"
              placeholder="https://...">
          </label>
          <div class="literature-import-actions">
            <span>导入后自动提取正文、摘要、方法、结果和局限章节。</span>
            <button type="submit" class="literature-primary" ${state.busy ? 'disabled' : ''}>
              导入并阅读
            </button>
          </div>
        </form>
      </details>
      <details class="literature-import-entry literature-csl-entry">
        <summary>
          <span class="literature-eyebrow">Zotero / CSL JSON</span>
          <strong>批量导入文献元数据</strong>
          <small>只导入公开元数据和摘要，不上传附件</small>
        </summary>
        <form class="literature-csl-form" data-csl-import-form>
          <input type="file" name="file" accept=".json,application/json" required>
          <button type="submit" class="literature-primary">导入 CSL JSON</button>
        </form>
      </details>
      <div class="literature-search-intro">
        <div>
          <span class="literature-eyebrow">Search workspace</span>
          <strong>当前检索：${escapeHtml(sourceLabel)}</strong>
          <small>${state.searchSource === 'local'
            ? '搜索静态目录、本地论文元数据和正文。'
            : '检索公开元数据；外部源不可用时自动回退本地。'}</small>
        </div>
        ${(state.query || state.year || state.tag) ? `
          <button type="button" class="literature-text-button" data-clear-search>
            清除筛选
          </button>` : ''}
      </div>
      <form class="literature-search" data-literature-search>
        <label class="literature-search-main">
          <span class="sr-only">搜索论文</span>
          <input name="q" value="${escapeHtml(state.query)}"
            placeholder="搜索标题、摘要、作者或标签，例如 multimodal" maxlength="100">
        </label>
        <label>
          <span>检索来源</span>
          <select name="source">
            <option value="local" ${state.searchSource === 'local' ? 'selected' : ''}>
              本地全文与目录
            </option>
            <option value="openalex" ${state.searchSource === 'openalex' ? 'selected' : ''}>
              OpenAlex
            </option>
            <option value="crossref" ${state.searchSource === 'crossref' ? 'selected' : ''}>
              Crossref
            </option>
          </select>
        </label>
        <label>
          <span>年份</span>
          <input name="year" type="number" min="1900" max="2100"
            value="${escapeHtml(state.year)}" placeholder="全部">
        </label>
        <label>
          <span>标签</span>
          <select name="tag">
            <option value="">全部标签</option>
            ${tags.map((tag) => `
              <option value="${escapeHtml(tag)}" ${state.tag === tag ? 'selected' : ''}>
                ${escapeHtml(tag)}
              </option>`).join('')}
          </select>
        </label>
        <button class="literature-primary" type="submit" ${state.busy ? 'disabled' : ''}>检索文献</button>
      </form>
      <div class="literature-layout">
        <section class="literature-paper-list" aria-label="检索结果">
          ${state.items.length ? state.items.map((paper, index) => `
            <article class="literature-paper-item">
              <div class="literature-paper-index">${String(index + 1).padStart(2, '0')}</div>
              <div class="literature-paper-body">
                <div class="literature-paper-kicker">
                  ${sourceBadge(paper)}
                  <span>${escapeHtml(paper.venue)} · ${paper.year}</span>
                </div>
                <h2>${escapeHtml(paper.title)}</h2>
                <p class="literature-paper-meta">
                  ${escapeHtml((paper.authors || []).join(', '))}
                  · ${Number(paper.citations || 0).toLocaleString('zh-CN')} 次引用
                </p>
                <p class="literature-paper-abstract" data-literature-translatable
                  data-paper-id="${escapeHtml(paper.paper_id)}">${escapeHtml(paper.abstract)}</p>
                ${paper.match_excerpt ? `
                  <p class="literature-match-excerpt">正文命中：${escapeHtml(paper.match_excerpt)}</p>` : ''}
                <div class="literature-paper-tags">
                  ${(paper.tags || []).map((tag) => `<span>${escapeHtml(tag)}</span>`).join('')}
                </div>
                <small class="literature-source-note">${escapeHtml(paper.source_note)}</small>
              </div>
              <div class="literature-paper-actions">
                ${paper.external ? `
                  <button type="button" class="literature-save ${paper.saved ? 'is-saved' : ''}"
                    data-save-external="${escapeHtml(paper.external_id)}"
                    ${state.busy ? 'disabled' : ''}>
                    ${paper.saved ? '已收藏' : '收藏并阅读'}
                  </button>
                  ${paper.saved ? `
                    <button type="button" class="literature-primary"
                      data-open-reading="${escapeHtml(
                        paper.stored_paper_id || paper.paper_id
                      )}">开始阅读</button>` : ''}
                ` : `
                  <button type="button" class="literature-primary"
                    data-open-reading="${escapeHtml(paper.paper_id)}">开始阅读</button>
                  <button type="button" class="literature-save ${paper.saved ? 'is-saved' : ''}"
                    data-save-paper="${escapeHtml(paper.paper_id)}" ${state.busy ? 'disabled' : ''}>
                    ${paper.saved ? '已收藏' : '加入文献库'}
                  </button>
                `}
                <a href="${escapeHtml(safeUrl(paper.source_url || paper.url))}"
                  target="_blank" rel="noreferrer">查看来源</a>
              </div>
            </article>`).join('') : `
            <div class="literature-empty">
              <strong>没有匹配文献</strong>
              <p>${escapeHtml(state.notice?.message || '清除关键词、年份或标签后再试。')}</p>
            </div>`}
        </section>
        <aside class="literature-side">
          <section>
            <span class="literature-eyebrow">Saved papers</span>
            <h2>文献库</h2>
            ${state.saved.length ? state.saved.slice(0, 5).map((paper) => `
              <div class="literature-mini-paper">
                <strong>${escapeHtml(paper.title)}</strong>
                <span>${paper.year} · ${noteCount(paper.paper_id)} 条笔记</span>
              </div>`).join('') : '<p class="literature-muted">先收藏一篇论文。</p>'}
            <button type="button" class="literature-secondary" data-literature-mode="library">
              打开文献库
            </button>
          </section>
          <section class="literature-source-health">
            <span class="literature-eyebrow">Source status</span>
            <h2>来源与模型</h2>
            <p>${escapeHtml(state.capabilities.external_sources?.message || '外部来源状态待加载。')}</p>
            <p>${escapeHtml(state.capabilities.ai_assistant?.message || '模型状态待加载。')}</p>
          </section>
        </aside>
      </div>`;
  }

  function renderLibrary() {
    const paper = activePaper();
    const visibleSaved = state.collectionFilter
      ? state.saved.filter((item) => {
        const collection = state.collections.find(
          (value) => value.collection_id === state.collectionFilter
        );
        return collection?.paper_ids?.includes(item.paper_id);
      })
      : state.saved;
    const translationMode =
      state.capabilities.full_text_translation?.status || 'not_configured';
    const translationAvailable = ['available', 'mock'].includes(
      translationMode
    );
    const paperNotes = paper
      ? state.notes.filter((note) => note.paper_id === paper.paper_id)
      : [];
    return `
      <div class="literature-library-layout">
        <aside class="literature-library-list">
          <span class="literature-eyebrow">Collection</span>
          <h2>已收藏 ${visibleSaved.length} 篇</h2>
          ${visibleSaved.length ? visibleSaved.map((item) => `
            <button type="button" class="literature-library-paper
              ${item.paper_id === paper?.paper_id ? 'is-active' : ''}"
              data-select-paper="${escapeHtml(item.paper_id)}">
              <span>${item.year}</span>
              <strong>${escapeHtml(item.title)}</strong>
              <small>${escapeHtml(item.venue)} · ${noteCount(item.paper_id)} 条笔记</small>
            </button>`).join('') : `
            <p class="literature-muted">还没有收藏论文，请先去探索页。</p>`}
          ${renderCollectionsPanel(paper)}
          <button type="button" class="literature-secondary"
            data-export-csl>导出全部为 CSL JSON</button>
        </aside>
        <section class="literature-library-detail">
          ${paper ? `
            <div class="literature-detail-head">
              <div>
                <div class="literature-paper-tags">
                  ${(paper.tags || []).map((tag) => `<span>${escapeHtml(tag)}</span>`).join('')}
                </div>
                <h2>${escapeHtml(paper.title)}</h2>
                <p>${escapeHtml((paper.authors || []).join(', '))} · ${paper.year}
                  · ${escapeHtml(paper.venue)}</p>
              </div>
              <div class="literature-detail-actions">
                <button type="button" class="literature-primary"
                  data-open-reading="${escapeHtml(paper.paper_id)}">开始阅读</button>
                <button type="button" class="literature-secondary"
                  data-export-citation="${escapeHtml(paper.paper_id)}"
                  data-citation-format="bibtex">导出 BibTeX</button>
                <button type="button" class="literature-secondary"
                  data-export-citation="${escapeHtml(paper.paper_id)}"
                  data-citation-format="ris">导出 RIS</button>
                <a href="${escapeHtml(safeUrl(paper.source_url || paper.url))}"
                  target="_blank" rel="noreferrer">打开来源</a>
                <button type="button" class="literature-danger"
                  data-remove-paper="${escapeHtml(paper.paper_id)}">移出文献库</button>
              </div>
            </div>
            <div class="literature-source-provenance">
              ${sourceBadge(paper)}
              <span>${escapeHtml(paper.source_note)}</span>
            </div>
            ${renderScreeningControl(paper)}
            <div class="literature-dimension-grid">
              <div data-literature-translatable data-paper-id="${escapeHtml(paper.paper_id)}">
                <span>方法</span><strong>${escapeHtml(paper.method || '待补充')}</strong>
              </div>
              <div data-literature-translatable data-paper-id="${escapeHtml(paper.paper_id)}">
                <span>证据</span><strong>${escapeHtml(paper.evidence || '待补充')}</strong>
              </div>
              <div data-literature-translatable data-paper-id="${escapeHtml(paper.paper_id)}">
                <span>局限</span><strong>${escapeHtml(paper.limitation || '待补充')}</strong>
              </div>
            </div>
            <section class="literature-translation-panel">
              <div class="literature-panel-heading">
                <div>
                  <span class="literature-eyebrow">Optional AI translation</span>
                  <h3>全文翻译与生词查词</h3>
                  <p>只有你点击翻译时才调用 AI；划选上方原文会结合上下文查词。</p>
                </div>
                <span>用户主动触发</span>
              </div>
              <button type="button" class="literature-secondary"
                data-open-model-settings>统一模型设置</button>
              ${translationAvailable ? '' : `
                <div class="literature-ai-status is-unavailable">
                  ${escapeHtml(state.capabilities.full_text_translation?.message
                    || 'AI 翻译尚未配置。')}
                </div>`}
              ${translationMode === 'mock' ? `
                <div class="literature-ai-status">
                  当前为模拟翻译：仅验证任务、进度、保存和恢复流程。
                </div>` : ''}
              <details class="literature-translation-control"
                ${state.translationSource ? 'open' : ''}>
                <summary>翻译全文（需要先提供已核对的原文）</summary>
                <p>文献库目录不包含论文正文。请粘贴从已核验来源读取的全文；
                  系统不会用摘要补写正文。</p>
                <textarea data-translation-source rows="6" maxlength="120000"
                  placeholder="粘贴论文全文或需要翻译的长段落…">${escapeHtml(state.translationSource)}</textarea>
                <div class="literature-translation-actions">
                  <span>${state.translationSource.length.toLocaleString('zh-CN')} / 120,000 字符</span>
                  <label class="literature-translation-force">
                    <input type="checkbox" data-translation-force
                      ${state.translationForce ? 'checked' : ''}>
                    忽略缓存
                  </label>
                  <button type="button" class="literature-primary" data-translate-full
                    ${state.translationPolling || state.translationStarting || !translationAvailable ? 'disabled' : ''}>
                    ${state.translationPolling || state.translationStarting ? '后台翻译中' : '翻译全文'}</button>
                </div>
                ${renderTranslationJobStatus()}
              </details>
              ${state.translation ? `
                <div class="literature-translation-result">
                  <div class="literature-panel-heading">
                    <div>
                      <h3>AI 译文</h3>
                      <p>${state.translation.chunk_count} 个分段 ·
                        ${state.translation.from_cache ? '来自缓存' : '本次生成'}</p>
                    </div>
                    <button type="button" class="literature-secondary"
                      data-toggle-translation>
                      ${state.translationVisible ? '隐藏译文' : '显示译文'}
                    </button>
                  </div>
                  ${state.translationVisible ? `
                    <div class="literature-translated-text" data-literature-translatable
                      data-paper-id="${escapeHtml(paper.paper_id)}">
                      ${renderPlainText(state.translation.translated_text)}
                    </div>` : ''}
                  <small>译文仅供阅读辅助。公式、术语和结论请回到原始来源核对。</small>
                </div>` : ''}
            </section>
            <div class="literature-notes-panel">
              <div class="literature-panel-heading">
                <div><h3>阅读笔记</h3><p>笔记按论文和维度独立保存，不自动补写论文内容。</p></div>
                <span>${paperNotes.length} 条</span>
              </div>
              <form class="literature-note-form" data-note-form>
                <input type="hidden" name="paper_id" value="${escapeHtml(paper.paper_id)}">
                <label>
                  <span>维度</span>
                  <select name="section">
                    <option value="question">研究问题</option>
                    <option value="method">方法</option>
                    <option value="evidence">证据</option>
                    <option value="limitation">局限</option>
                  </select>
                </label>
                <label class="literature-note-content">
                  <span>经过核对的笔记</span>
                  <textarea name="content" rows="3" maxlength="4000"
                    placeholder="只记录自己真正从原文核对过的内容"></textarea>
                </label>
                <button class="literature-primary" type="submit" ${state.busy ? 'disabled' : ''}>
                  保存笔记
                </button>
              </form>
              <div class="literature-note-list">
                ${paperNotes.length ? paperNotes.map((note) => `
                  <article class="literature-note-card">
                    <div>
                      <span>${escapeHtml(note.section)}</span>
                      <small>${escapeHtml(note.created_at.slice(0, 10))}</small>
                    </div>
                    <p>${escapeHtml(note.content)}</p>
                    <a href="${escapeHtml(safeUrl(note.source_url))}"
                      target="_blank" rel="noreferrer">回到来源</a>
                    <button type="button" data-delete-note="${escapeHtml(note.note_id)}">删除</button>
                  </article>`).join('') : `
                  <p class="literature-muted">还没有笔记。写笔记前请先核对论文原文。</p>`}
              </div>
            </div>` : `
            <div class="literature-empty">
              <strong>收藏一篇论文后开始做笔记</strong>
              <p>文献库会保留论文来源、方法和局限。</p>
              <button type="button" class="literature-primary" data-literature-mode="explore">
                去探索
              </button>
            </div>`}
        </section>
      </div>`;
  }

  function renderReview() {
    const matrix = state.matrix;
    if (!matrix) {
      return `
        <div class="literature-empty">
          <strong>正在整理证据表</strong>
          <p>每一行都会保留论文来源链接和时间。</p>
        </div>`;
    }
    return `
      <section class="literature-screening-summary">
        <span class="literature-eyebrow">Screening</span>
        <h2>文献筛选进度</h2>
        <div>
          <span>待筛选 <strong>${state.screening.counts?.pending || 0}</strong></span>
          <span>纳入 <strong>${state.screening.counts?.included || 0}</strong></span>
          <span>排除 <strong>${state.screening.counts?.excluded || 0}</strong></span>
          <span>待全文 <strong>${state.screening.counts?.full_text || 0}</strong></span>
        </div>
      </section>
      <section class="literature-matrix" aria-label="综述证据矩阵">
        <div class="literature-panel-heading">
          <div>
            <h2>${escapeHtml(matrix.title)}</h2>
            <p>${matrix.source_count} 篇论文 · ${matrix.note_count} 条笔记 ·
              每个判断都可回到来源</p>
          </div>
          <button type="button" class="literature-secondary" data-refresh-review
            ${state.busy ? 'disabled' : ''}>重新整理</button>
        </div>
        <div class="literature-table-scroll">
          <table>
            <thead>
              <tr><th>论文与来源</th><th>方法</th><th>证据</th><th>局限</th><th>笔记</th></tr>
            </thead>
            <tbody>
              ${matrix.rows.length ? matrix.rows.map((row) => `
                <tr>
                  <td>
                    <a href="${escapeHtml(safeUrl(row.source_url))}"
                      target="_blank" rel="noreferrer"><strong>${escapeHtml(row.title)}</strong></a>
                    <span>${row.year} · ${escapeHtml(row.venue)}</span>
                    ${sourceBadge(row)}
                  </td>
                  <td>${escapeHtml(row.method)}</td>
                  <td>${escapeHtml(row.evidence)}</td>
                  <td>${escapeHtml(row.limitation)}</td>
                  <td><button type="button" class="literature-note-count"
                    data-select-paper="${escapeHtml(row.paper_id)}">${row.note_count} 条</button></td>
                </tr>`).join('') : `
                <tr><td colspan="5">还没有已收藏论文。先收藏论文，再生成证据矩阵。</td></tr>`}
            </tbody>
          </table>
        </div>
        <div class="literature-gaps">
          <strong>研究缺口与待核验项</strong>
          ${matrix.gaps.map((gap) => `<span>${escapeHtml(gap)}</span>`).join('')}
        </div>
      </section>
      <section class="literature-review-outline">
        <div class="literature-panel-heading">
          <div>
            <span class="literature-eyebrow">Evidence-grounded outline</span>
            <h2>AI 综述提纲</h2>
            <p>只使用已收藏论文和你的高亮，每个论点必须回链论文 ID。</p>
          </div>
          <button type="button" class="literature-secondary"
            data-generate-outline ${state.busy ? 'disabled' : ''}>生成提纲</button>
        </div>
        ${state.reviewOutline ? `
          <h3>${escapeHtml(state.reviewOutline.title)}</h3>
          ${state.reviewOutline.sections.map((section) => `
            <article>
              <h4>${escapeHtml(section.heading)}</h4>
              ${section.points.map((point) => `
                <p>${escapeHtml(point.text)}
                  <small>${point.paper_ids.map((paperId) => `
                    <button type="button" data-open-reading="${escapeHtml(paperId)}">
                      ${escapeHtml(state.reviewOutline.papers?.[paperId]?.title || paperId)}
                    </button>`).join(' ')}</small>
                </p>`).join('')}
            </article>`).join('')}
          ${state.reviewOutline.gaps.length ? `
            <div class="literature-gaps">
              <strong>仍需补充的证据</strong>
              ${state.reviewOutline.gaps.map((gap) => `<span>${escapeHtml(gap)}</span>`).join('')}
            </div>` : ''}
        ` : '<p class="literature-muted">尚未生成提纲。</p>'}
      </section>
      ${renderDataHealth()}`;
  }

  function formatBytes(value) {
    const bytes = Number(value || 0);
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  }

  function renderDataHealth() {
    const health = state.dataHealth;
    if (!health) {
      return `
        <section class="literature-data-health">
          <span class="literature-eyebrow">Data stewardship</span>
          <h2>数据库健康与备份</h2>
          <p class="literature-muted">正在检查本地数据库、文档资源和可导出记录。</p>
        </section>`;
    }
    const counts = health.counts || {};
    const database = health.database || {};
    const index = health.search_index || {};
    return `
      <section class="literature-data-health" aria-label="数据库健康与备份">
        <div class="literature-panel-heading">
          <div>
            <span class="literature-eyebrow">Data stewardship</span>
            <h2>数据库健康与备份</h2>
            <p>保留现有 SQLite 数据，并支持完整工作区 JSON 快照。</p>
          </div>
          <button type="button" class="literature-secondary"
            data-export-workspace ${state.busy ? 'disabled' : ''}>
            导出完整工作区
          </button>
        </div>
        <div class="literature-health-grid">
          <article>
            <span>数据库检查</span>
            <strong>${escapeHtml(database.quick_check || '未检查')}</strong>
            <small>Schema v${escapeHtml(database.schema_version || '?')} ·
              ${escapeHtml(String(database.journal_mode || 'unknown').toUpperCase())}</small>
          </article>
          <article>
            <span>检索方式</span>
            <strong>${escapeHtml(index.engine || 'sqlite_scan')}</strong>
            <small>${escapeHtml(index.status || 'unknown')} ·
              ${escapeHtml(index.fallback || 'owner-scoped scan')}</small>
          </article>
          <article>
            <span>本地文档</span>
            <strong>${Number(counts.local_papers || 0).toLocaleString('zh-CN')}</strong>
            <small>${Number(counts.documents || 0).toLocaleString('zh-CN')} 份结构化文档 ·
              ${Number(counts.pdf_annotations || 0).toLocaleString('zh-CN')} 条 PDF 批注</small>
          </article>
          <article>
            <span>数据库体积</span>
            <strong>${escapeHtml(formatBytes(database.file_bytes))}</strong>
            <small>${Number(counts.translations || 0).toLocaleString('zh-CN')} 份译文 ·
              ${Number(counts.translation_jobs || 0).toLocaleString('zh-CN')} 个任务</small>
          </article>
        </div>
        <div class="literature-health-note">
          <strong>备份范围</strong>
          <span>快照包含论文正文、原始文件、版面结构、笔记、高亮、译文、筛选与集合；
            不包含 API Key。</span>
        </div>
      </section>`;
  }

  function renderRelatedPapers() {
    if (state.readingLoading) {
      return '<p class="literature-muted">正在从已核验文献库寻找相关论文…</p>';
    }
    const related = state.readingRelated;
    if (!related) {
      return '<p class="literature-muted">尚未生成相关论文建议。</p>';
    }
    if (!related.items.length) {
      return `
        <p class="literature-muted">${escapeHtml(
          related.message || '当前文献库中没有可追溯的相关论文。'
        )}</p>`;
    }
    return `
      <div class="literature-related-list">
        ${related.items.map((paper) => `
          <article class="literature-related-card">
            <div>
              ${sourceBadge(paper)}
              <span>${escapeHtml(paper.year || '年份未知')} · ${escapeHtml(paper.venue || '来源待补充')}</span>
            </div>
            <h4>${escapeHtml(paper.title)}</h4>
            <p>${escapeHtml(paper.relation)}</p>
            <div class="literature-related-actions">
              <button type="button" data-open-reading="${escapeHtml(paper.paper_id)}">
                阅读这篇
              </button>
              ${paper.source_url ? `
                <a href="${escapeHtml(safeUrl(paper.source_url))}"
                  target="_blank" rel="noreferrer">打开来源</a>` : ''}
            </div>
          </article>`).join('')}
      </div>
      <small>${escapeHtml(related.message)}</small>`;
  }

  function renderCitationGraphSection() {
    const graph = state.citationGraph;
    return `
      <section class="literature-citation-graph">
        <div class="literature-panel-heading">
          <div>
            <span class="literature-eyebrow">Citation network</span>
            <h3>引文网络</h3>
            <p>通过 OpenAlex 官方数据扩展参考文献和后续引用。</p>
          </div>
          <div class="literature-graph-actions">
            <button type="button" class="literature-secondary"
              data-citation-graph-direction="references">参考文献</button>
            <button type="button" class="literature-secondary"
              data-citation-graph-direction="citations">后续引用</button>
          </div>
        </div>
        ${state.citationGraphLoading ? `
          <p class="literature-muted">正在读取引文网络…</p>` : graph ? `
          <p class="literature-muted">${escapeHtml(graph.message)}</p>
          <div class="literature-related-list">
            ${graph.items.map((paper) => `
              <article class="literature-related-card">
                <div>
                  ${sourceBadge(paper)}
                  <span>${escapeHtml(paper.year || '年份未知')} ·
                    ${escapeHtml(paper.venue || '来源待补充')}</span>
                </div>
                <h4>${escapeHtml(paper.title)}</h4>
                <div class="literature-related-actions">
                  <button type="button" data-save-external="${escapeHtml(paper.external_id)}"
                    >
                    收藏并阅读
                  </button>
                  <a href="${escapeHtml(safeUrl(paper.source_url))}"
                    target="_blank" rel="noreferrer">打开来源</a>
                </div>
              </article>`).join('')}
          </div>` : `
          <p class="literature-muted">选择方向后读取 OpenAlex 引文关系。</p>`}
      </section>`;
  }

  function pageBboxOrigin(page) {
    const explicit = page?.bbox_origin
      || state.readingDocument?.layout?.bbox_origin;
    if (explicit === 'top_left' || explicit === 'bottom_left') {
      return explicit;
    }
    const parser = String(
      state.readingDocument?.layout?.parser || ''
    ).toLocaleLowerCase();
    return parser.includes('pymupdf') ? 'top_left' : 'bottom_left';
  }

  function _joinExtractedLines(lines) {
    if (!lines.length) return '';
    let value = lines[0];
    for (let index = 1; index < lines.length; index += 1) {
      const next = lines[index];
      if (
        /[A-Za-z]-$/.test(value)
        && /^[a-z]/.test(next)
      ) {
        value = `${value.slice(0, -1)}${next}`;
      } else if (
        /[\u3400-\u9fff]$/.test(value)
        || /^[\u3400-\u9fff]/.test(next)
      ) {
        value = `${value}${next}`;
      } else {
        value = `${value} ${next}`;
      }
    }
    return value;
  }

  function reflowExtractedText(text, blockType) {
    const normalized = String(text || '')
      .replace(/\r/g, '')
      .replace(/\u00a0/g, ' ')
      .replace(/[ \t]+\n/g, '\n')
      .trim();
    if (!normalized) return '';
    if (['equation', 'formula', 'table'].includes(blockType)) {
      return normalized;
    }
    const paragraphs = normalized.split(/\n\s*\n/);
    return paragraphs.map((paragraph) => {
      const lines = paragraph.split('\n').map((line) => line.trim()).filter(Boolean);
      if (!lines.length) return '';
      const listLike = lines.every(
        (line) => /^(?:[-*+•]|\d+[.)]|[A-Za-z][.)]|\[\d+\])\s+/.test(line)
      );
      if (listLike || blockType === 'heading') {
        return lines.join(blockType === 'heading' ? ' ' : '\n');
      }
      return _joinExtractedLines(lines);
    }).filter(Boolean).join('\n\n');
  }

  function structuredBlockGeometry(block, page) {
    const pageWidth = Math.max(1, Number(page.page_width || page.width || 1));
    const pageHeight = Math.max(1, Number(page.page_height || page.height || 1));
    const raw = Array.isArray(block.bbox) ? block.bbox : [0, 0, 0, 0];
    const x0 = Math.max(0, Math.min(pageWidth, Number(raw[0]) || 0));
    const y0 = Math.max(0, Math.min(pageHeight, Number(raw[1]) || 0));
    const x1 = Math.max(x0, Math.min(pageWidth, Number(raw[2]) || x0));
    const y1 = Math.max(y0, Math.min(pageHeight, Number(raw[3]) || y0));
    const topValue = pageBboxOrigin(page) === 'top_left'
      ? y0
      : pageHeight - y1;
    const fontSize = Math.max(
      1,
      Number(block.font_size) || (y1 - y0) * 0.82 || 10,
    );
    return {
      left: x0 / pageWidth * 100,
      top: Math.max(0, topValue / pageHeight * 100),
      width: Math.max(0.2, (x1 - x0) / pageWidth * 100),
      height: Math.max(0.2, (y1 - y0) / pageHeight * 100),
      fontCqw: Math.max(0.55, Math.min(8, fontSize / pageWidth * 100)),
    };
  }

  function structuredBlockStyle(block, page) {
    const geometry = structuredBlockGeometry(block, page);
    return [
      `left:${geometry.left.toFixed(4)}%`,
      `top:${geometry.top.toFixed(4)}%`,
      `width:${geometry.width.toFixed(4)}%`,
      `height:${geometry.height.toFixed(4)}%`,
      `--block-font-size:${geometry.fontCqw.toFixed(4)}cqw`,
    ].join(';');
  }

  function isVisibleReadingImage(block) {
    if (block?.type !== 'image') return true;
    if (block.visible_in_reading === false) return false;
    if (block.should_analyze_vision === false && block.is_decorative) {
      return false;
    }
    if (block.is_scan_background) return false;
    return ![
      'logo',
      'header_decoration',
      'footer_decoration',
      'watermark',
      'page_background',
      'background_or_logo',
      'page_scan',
      'scanned_page_background',
    ].includes(String(block.image_role || '').toLocaleLowerCase());
  }

  function renderStructuredPositionedBlock(block, paper, document, page) {
    if (!isVisibleReadingImage(block)) return '';
    const normalizedBlock = (
      block.type !== 'image'
      && block.type !== 'table'
      && block.type !== 'equation'
      && block.type !== 'formula'
    )
      ? {
        ...block,
        text: reflowExtractedText(block.text, block.type),
      }
      : block;
    return `
      <div class="literature-layout-positioned-block is-${escapeHtml(
        block.type || 'unknown'
      )} ${block.bbox_estimated ? 'is-estimated-geometry' : ''}"
        data-layout-block-id="${escapeHtml(block.block_id || '')}"
        data-layout-block-type="${escapeHtml(block.type || 'unknown')}"
        style="${structuredBlockStyle(normalizedBlock, page)}">
        ${renderDocumentBlock(normalizedBlock, paper, document)}
      </div>`;
  }

  function conciseImageSummary(value, limit = 220) {
    const text = String(value || '').replace(/\s+/g, ' ').trim();
    if (!text) return '';
    const sentences = text.match(/[^。！？.!?]+[。！？.!?]?/g) || [text];
    const summary = sentences.slice(0, 2).join('').trim();
    return summary.length > limit
      ? `${summary.slice(0, limit).replace(/[，,；;：:\s]+$/u, '')}…`
      : summary;
  }

  function imageRoleLabel(role, fallback) {
    const labels = {
      diagram: '架构与流程',
      chart: '实验图表',
      circuit_diagram: '电路结构',
      chip_structure: '芯片结构',
      micrograph: '显微图像',
      figure: '学术插图',
      table_image: '表格图片',
      unknown: fallback || '图片内容',
    };
    return labels[String(role || '').toLocaleLowerCase()]
      || fallback
      || '图片内容';
  }

  function renderImageAnalysisDetails(analysis, image) {
    const modules = analysis.modules || [];
    const connections = analysis.connections || [];
    const axes = analysis.axes || {};
    const legends = analysis.legends || [];
    const annotations = analysis.annotations || [];
    const keyData = analysis.key_data || [];
    const visibleText = analysis.visible_text
      || analysis.visible_labels
      || image.ai_visible_labels
      || [];
    const unreadable = analysis.unreadable || [];
    const inference = analysis.inference_notes || [];
    const hasDetailedContent = modules.length
      || connections.length
      || axes.x
      || axes.y
      || axes.units
      || legends.length
      || annotations.length
      || keyData.length
      || analysis.experiment_phenomenon
      || analysis.method_relation
      || analysis.body_relation
      || unreadable.length
      || inference.length;
    if (!hasDetailedContent) return '';
    return `
      <details class="literature-image-details">
        <summary>展开图示解读</summary>
        <div class="literature-image-detail-grid">
          ${modules.length ? `
            <section>
              <h5>主要模块</h5>
              <div class="literature-image-chips">
                ${modules.slice(0, 16).map((item) => `<span>${escapeHtml(item)}</span>`).join('')}
              </div>
            </section>` : ''}
          ${connections.length ? `
            <section>
              <h5>连接与数据流</h5>
              <ul class="literature-image-flow-list">
                ${connections.slice(0, 16).map((item) => `
                  <li>
                    <span>${escapeHtml(item.from)}</span>
                    <i>${escapeHtml(item.relation || '连接')}</i>
                    <span>${escapeHtml(item.to)}</span>
                  </li>`).join('')}
              </ul>
            </section>` : ''}
          ${(axes.x || axes.y || axes.units || legends.length) ? `
            <section>
              <h5>坐标轴与图例</h5>
              ${axes.x ? `<p><b>横轴：</b>${escapeHtml(axes.x)}</p>` : ''}
              ${axes.y ? `<p><b>纵轴：</b>${escapeHtml(axes.y)}</p>` : ''}
              ${axes.units ? `<p><b>单位：</b>${escapeHtml(axes.units)}</p>` : ''}
              ${legends.length ? `<p><b>图例：</b>${escapeHtml(legends.join('、'))}</p>` : ''}
            </section>` : ''}
          ${(keyData.length || analysis.experiment_phenomenon) ? `
            <section>
              <h5>关键信息</h5>
              ${keyData.length ? `<ul>${keyData.slice(0, 16).map((item) => `
                <li>${escapeHtml(item)}</li>`).join('')}</ul>` : ''}
              ${analysis.experiment_phenomenon
                ? `<p>${escapeHtml(analysis.experiment_phenomenon)}</p>`
                : ''}
            </section>` : ''}
          ${(analysis.method_relation || analysis.body_relation || annotations.length) ? `
            <section>
              <h5>与论文内容的关系</h5>
              ${analysis.method_relation
                ? `<p>${escapeHtml(analysis.method_relation)}</p>`
                : ''}
              ${analysis.body_relation
                ? `<p>${escapeHtml(analysis.body_relation)}</p>`
                : ''}
              ${annotations.length ? `<p><b>图中标注：</b>${escapeHtml(annotations.join('、'))}</p>` : ''}
            </section>` : ''}
          ${(unreadable.length || inference.length) ? `
            <section class="is-uncertain">
              <h5>待核对与视觉推断</h5>
              ${unreadable.length ? `<p><b>无法辨认：</b>${escapeHtml(unreadable.join('；'))}</p>` : ''}
              ${inference.length ? `<p><b>推断：</b>${escapeHtml(inference.join('；'))}</p>` : ''}
            </section>` : ''}
        </div>
        ${visibleText.length ? `
          <details class="literature-image-labels">
            <summary>查看识别到的图中文字（${visibleText.length}）</summary>
            <p>${escapeHtml(visibleText.join(' · '))}</p>
          </details>` : ''}
        <details class="literature-image-source-note">
          <summary>识别来源与状态</summary>
          <p>${analysis.mock || image.vision_is_mock
            ? '模拟视觉结果，仅用于验证流程，不代表真实识别质量。'
            : '视觉模型结果，仍需结合原图和论文正文核对。'}</p>
          ${analysis.model || image.vision_model
            ? `<p>模型：${escapeHtml(analysis.model || image.vision_model)}</p>`
            : ''}
          ${analysis.ocr?.engine
            ? `<p>本地 OCR：${escapeHtml(analysis.ocr.engine)}${analysis.ocr.confidence_available && analysis.ocr.confidence != null
              ? ` · 置信度 ${Math.round(Number(analysis.ocr.confidence) * 100)}%`
              : ' · 引擎不提供置信度'}</p>`
            : ''}
        </details>
      </details>`;
  }

  function renderDocumentBlock(block, paper, document) {
    const pageLink = document.original_url
      ? `${document.original_url}#page=${Number(block.page_number || 1)}`
      : '';
    const pageAction = pageLink ? `
      <a class="literature-page-locator" href="${escapeHtml(pageLink)}"
        target="_blank" rel="noreferrer">定位第 ${Number(block.page_number || 1)} 页</a>` : '';
    if (block.type === 'image') {
      if (!isVisibleReadingImage(block)) return '';
      const analysis = block.vision_analysis || {};
      const imageKey = block.image_id || block.block_id;
      const image = document.assets?.[block.asset_id];
      const imageUrl = block.asset_url || (image
        ? `${API_ROOT}/papers/${encodeURIComponent(paper.paper_id)}/assets/${encodeURIComponent(block.asset_id)}`
        : '');
      const coreSummary = conciseImageSummary(
        analysis.narrative_description
        || block.description
        || analysis.main_content
        || block.ai_description,
      );
      const hasAnalysis = Boolean(
        analysis.main_content
        || block.ai_description
        || block.vision_status === 'mock_completed'
      );
      return `
        <figure class="literature-document-image is-${escapeHtml(
          block.image_role || 'figure'
        )}" id="${escapeHtml(block.block_id)}"
          data-page-number="${Number(block.page_number || 1)}"
          data-image-role="${escapeHtml(block.image_role || 'figure')}">
          ${block.figure_number ? `
            <header class="literature-image-heading">
              <strong>${escapeHtml(block.figure_number)}</strong>
              <span>${escapeHtml(imageRoleLabel(block.image_role, block.image_type))}</span>
            </header>` : ''}
          <button type="button" class="literature-image-open"
            data-open-image="${escapeHtml(imageKey)}"
            aria-label="查看高清原图与图片分析">
            ${imageUrl ? `<img src="${escapeHtml(safeUrl(imageUrl))}"
              alt="${escapeHtml(block.alt_text || block.caption || '论文原始图片')}" loading="lazy">` : ''}
            <span class="literature-image-open-hint">查看原图</span>
          </button>
          ${block.figure_number || block.caption_text ? `
            <figcaption class="literature-image-caption">
              <span>原文图注</span>
              ${escapeHtml(block.caption_text || block.caption || '')}
            </figcaption>` : ''}
          ${(block.subfigures || []).length ? `
            <div class="literature-subfigures">
              ${block.subfigures.map((item) => `
                <span>(${escapeHtml(item.label)}) ${escapeHtml(item.caption)}</span>
              `).join('')}
            </div>` : ''}
          ${hasAnalysis && coreSummary ? `
            <div class="literature-image-summary">
              <span class="literature-image-summary-label">核心内容</span>
              <p>${escapeHtml(coreSummary)}</p>
              <span class="literature-image-model-badge ${block.vision_is_mock ? 'is-mock' : ''}">
                ${block.vision_is_mock
                  ? '模拟视觉结果，不代表真实识别质量'
                  : '视觉模型整理 · 原文图注另行标注'}
              </span>
            </div>
            ${renderImageAnalysisDetails(analysis, block)}` : `
            <div class="literature-image-analysis-empty">
              <p>${block.vision_status === 'failed'
                ? `视觉分析失败：${escapeHtml(block.vision_error || '请查看模型配置')}`
                : block.vision_status === 'running'
                  ? '图片正在分析中，原图仍可正常查看。'
                  : '尚未使用真实视觉模型分析此图。'}</p>
              <div>
                <button type="button" class="literature-text-button"
                  data-open-model-settings>统一模型设置</button>
                <button type="button" class="literature-text-button"
                  data-reanalyze-image="${escapeHtml(imageKey)}">重新分析</button>
              </div>
            </div>`}
          ${pageAction}
        </figure>`;
      const legacyImage = document.assets?.[block.asset_id];
      const legacyImageUrl = block.asset_url || (legacyImage ? `${API_ROOT}/papers/${encodeURIComponent(paper.paper_id)}/assets/${encodeURIComponent(block.asset_id)}` : '');
      const legacyImageKey = block.image_id || block.block_id;
      return `
        <figure class="literature-document-image ${block.is_decorative ? 'is-decorative' : ''}"
          id="${escapeHtml(block.block_id)}"
          data-page-number="${Number(block.page_number || 1)}">
          <button type="button" class="literature-image-open"
            data-open-image="${escapeHtml(legacyImageKey)}"
            aria-label="查看高清原图与图片分析">
            ${legacyImageUrl ? `<img src="${escapeHtml(safeUrl(legacyImageUrl))}"
              alt="${escapeHtml(block.alt_text || block.caption || '论文原始图片')}" loading="lazy">` : ''}
          </button>
          ${block.is_decorative ? '<small class="literature-image-role">背景或装饰元素</small>' : ''}
          ${block.figure_number || block.caption_text ? `
            <figcaption>
              ${block.figure_number ? `<strong>${escapeHtml(block.figure_number)}</strong> ` : ''}
              ${escapeHtml(block.caption_text || block.caption || '')}
            </figcaption>` : ''}
          ${(block.subfigures || []).length ? `
            <div class="literature-subfigures">
              ${block.subfigures.map((item) => `
                <span>(${escapeHtml(item.label)}) ${escapeHtml(item.caption)}</span>
              `).join('')}
            </div>` : ''}
          ${block.ai_description ? `
            <div class="literature-image-description">
              <strong>AI 图像识别 · ${escapeHtml(block.image_type || '图像')}（关联原图）</strong>
              <p>${escapeHtml(
                block.description
                || block.vision_analysis?.narrative_description
                || block.ai_description
              )}</p>
              ${(block.ai_visible_labels || block.vision_analysis?.visible_text || []).length ? `
                <small>图中可见标签：${escapeHtml(
                  (block.ai_visible_labels || block.vision_analysis?.visible_text || []).join(' · ')
                )}</small>` : ''}
              ${block.vision_is_mock ? '<small>当前为模拟视觉结果，不代表真实图片识别质量。</small>' : ''}
              ${block.ai_evidence ? `<small>${escapeHtml(block.ai_evidence)}</small>` : ''}
            </div>` : ''}
          ${block.vision_status && block.vision_status !== 'completed' ? `
            <small class="literature-image-vision-status">视觉分析：${escapeHtml(block.vision_status)}</small>` : ''}
          ${pageAction}
        </figure>`;
    }
    if (block.type === 'table') {
      const rows = Array.isArray(block.rows) ? block.rows : [];
      return `
        <figure class="literature-document-table" id="${escapeHtml(block.block_id)}"
          data-page-number="${Number(block.page_number || 1)}">
          <header>
            <strong>${block.table_number ? `表 ${escapeHtml(block.table_number)}` : '数据表'}</strong>
            <span>${Number(block.n_rows || rows.length)} 行 ·
              ${Number(block.n_cols || Math.max(0, ...rows.map((row) => row.length)))} 列</span>
          </header>
          <div class="literature-table-scroll">
            <table>
              <tbody>
                ${rows.map((row, rowIndex) => `
                  <tr>${(row || []).map((cell, columnIndex) => {
                    const cellImages = (block.cell_images || []).filter(
                      (item) => item.row === rowIndex && item.column === columnIndex
                    );
                    const content = `
                      ${escapeHtml(String(cell || '').replace(/⟦IMAGE:[^⟧]+⟧/g, ''))}
                      ${cellImages.map((item) => {
                        if (item.is_decorative) return '';
                        const image = document.assets?.[item.asset_id];
                        const imageUrl = image
                          ? `${API_ROOT}/papers/${encodeURIComponent(paper.paper_id)}/assets/${encodeURIComponent(item.asset_id)}`
                          : '';
                        const legacyAnalysis = block.cell_image_analysis?.[item.asset_id];
                        const analysisText = item.description || legacyAnalysis?.description;
                        return imageUrl
                          ? `<button type="button" class="literature-image-open"
                              data-open-image="${escapeHtml(item.image_id || item.asset_id)}">
                              <img class="literature-table-cell-image"
                                src="${escapeHtml(safeUrl(imageUrl))}"
                                alt="表格内原始图片" loading="lazy">
                            </button>
                            ${analysisText ? `<small class="literature-table-cell-description">
                              ${escapeHtml(analysisText)}<br>
                              ${escapeHtml(item.ai_evidence || legacyAnalysis?.evidence || '')}
                            </small>` : ''}`
                          : '';
                      }).join('')}`;
                    return rowIndex === 0
                      ? `<th scope="col">${content}</th>`
                      : `<td>${content}</td>`;
                  }).join('')}</tr>`).join('')}
              </tbody>
            </table>
          </div>
          ${block.caption_text ? `<figcaption>${escapeHtml(block.caption_text)}</figcaption>` : ''}
          ${(block.table_notes || []).length ? `
            <div class="literature-table-notes">
              ${block.table_notes.map((note) => `<p>${escapeHtml(note)}</p>`).join('')}
            </div>` : ''}
          ${pageAction}
        </figure>`;
    }
    if (block.type === 'equation' || block.type === 'formula') {
      const equationImage = block.asset_url || (
        block.asset_id
          ? `${API_ROOT}/papers/${encodeURIComponent(paper.paper_id)}/assets/${encodeURIComponent(block.asset_id)}`
          : ''
      );
      return `
        <figure class="literature-document-formula" id="${escapeHtml(block.block_id)}"
          data-page-number="${Number(block.page_number || 1)}">
          ${equationImage ? `<img src="${escapeHtml(safeUrl(equationImage))}"
            alt="公式原始图像" loading="lazy">` : ''}
          <code>${escapeHtml(block.raw_structure || block.text || '')}</code>
          ${block.equation_number ? `<span>公式 (${escapeHtml(block.equation_number)})</span>` : ''}
          ${block.needs_review ? `<small>公式结构待人工核对</small>` : ''}
          ${block.ai_description ? `
            <div class="literature-image-description">
              <strong>AI 公式图像辅助识别</strong>
              <p>${escapeHtml(block.ai_description)}</p>
              <small>${escapeHtml(block.ai_evidence || '')}</small>
            </div>` : ''}
          ${block.caption_text ? `<figcaption>${escapeHtml(block.caption_text)}</figcaption>` : ''}
          ${pageAction}
        </figure>`;
    }
    const text = reflowExtractedText(block.text, block.type);
    if (!text) return '';
    const tag = block.type === 'heading' || block.type === 'title' ? 'h4' : 'p';
    return `
      <div class="literature-document-text is-${escapeHtml(block.type || 'text')}"
        id="${escapeHtml(block.block_id)}"
        data-page-number="${Number(block.page_number || 1)}"
        data-literature-translatable data-paper-id="${escapeHtml(paper.paper_id)}">
        <${tag}>${escapeHtml(text)}</${tag}>
        ${pageAction}
      </div>`;
  }

  function renderStructuredPageHeader(page) {
    const pageAnnotations = annotationsForPage(page.page_number);
    return `
      <header>
        <strong>第 ${Number(page.page_number)} 页</strong>
        <span>${escapeHtml(page.layout || 'single_column')}</span>
        <span>${Math.round(Number(page.page_width || 0))} ×
          ${Math.round(Number(page.page_height || 0))}</span>
        <span>${escapeHtml(pageBboxOrigin(page))}</span>
        ${pageAnnotations.length ? `
          <button type="button" class="literature-page-annotation-count"
            data-annotation-jump="${Number(page.page_number)}">
            ${pageAnnotations.length} 条 PDF 批注
          </button>` : ''}
        <span class="literature-layout-overflow-warning"
          data-layout-overflow-count hidden></span>
        ${page.ocr?.confidence != null ? `
          <span>OCR ${Math.round(Number(page.ocr.confidence) * 100)}%</span>` : ''}
        <span class="literature-page-quality is-${escapeHtml(page.quality?.status || 'unknown')}">
          ${escapeHtml(page.quality?.status || 'unknown')}
        </span>
        <button type="button" class="literature-text-button"
          data-reparse-page="${Number(page.page_number)}">重新解析本页</button>
      </header>`;
  }

  function renderStructuredLayoutPage(page, paper, document) {
    const pageWidth = Math.max(1, Number(page.page_width || page.width || 1));
    const pageHeight = Math.max(1, Number(page.page_height || page.height || 1));
    const zoom = Number(state.pdfZoom || 1);
    const targetWidth = Math.round(920 * zoom);
    const widthStyle = zoom > 1
      ? `${targetWidth}px`
      : `min(100%, ${targetWidth}px)`;
    return `
      <article class="literature-layout-page literature-structured-page"
        data-page="${Number(page.page_number)}"
        data-structured-page="${Number(page.page_number)}"
        style="width:${widthStyle}">
        ${renderStructuredPageHeader(page)}
        ${(page.quality?.issues || []).length ? `
          <p class="literature-document-warning">
            ${escapeHtml(page.quality.issues.join(' · '))}
          </p>` : ''}
        <div class="literature-structured-page-frame">
          <div class="literature-pdf-annotation-stage literature-structured-annotation-stage"
            data-pdf-annotation-stage
            data-annotation-page="${Number(page.page_number)}"
            data-bbox-origin="${escapeHtml(pageBboxOrigin(page))}"
            data-coordinate-schema="${Number(
              page.coordinate_schema_version
              || document.layout?.coordinate_schema_version
              || 1
            )}"
            style="--pdf-page-aspect:${pageWidth} / ${pageHeight}">
            <div class="literature-structured-content-layer"
              data-structured-content-layer>
              ${(page.blocks || []).map((block) => (
                renderStructuredPositionedBlock(block, paper, document, page)
              )).join('')}
            </div>
            ${renderPdfAnnotationLayer(page)}
          </div>
        </div>
      </article>`;
  }

  function renderStructuredFlowPage(page, paper, document) {
    const groups = buildContinuousReadingGroups(page);
    return `
      <section class="literature-continuous-page"
        data-page="${Number(page.page_number)}"
        data-continuous-page="${Number(page.page_number)}">
        <header>
          <span>第 ${Number(page.page_number)} 页</span>
          <span>${escapeHtml(page.layout || 'single_column')}</span>
          ${page.ocr?.confidence != null ? `
            <span>OCR ${Math.round(Number(page.ocr.confidence) * 100)}%</span>` : ''}
          <span class="literature-page-quality is-${escapeHtml(page.quality?.status || 'unknown')}">
            ${escapeHtml(page.quality?.status || 'unknown')}
          </span>
          ${annotationsForPage(page.page_number).length ? `
            <button type="button" class="literature-page-annotation-count"
              data-annotation-jump="${Number(page.page_number)}">
              ${annotationsForPage(page.page_number).length} 条批注
            </button>` : ''}
        </header>
        ${(page.quality?.issues || []).length ? `
          <p class="literature-document-warning">
            ${escapeHtml(page.quality.issues.join(' · '))}
          </p>` : ''}
        <div class="literature-pdf-annotation-stage
          literature-continuous-annotation-stage"
          data-pdf-annotation-stage
          data-annotation-page="${Number(page.page_number)}"
          data-annotation-space="continuous_flow">
          <div class="literature-continuous-blocks literature-structured-content-layer"
            data-structured-content-layer>
            ${groups.map((group) => (
              renderContinuousReadingGroup(group, paper, document)
            )).join('')}
          </div>
          ${renderPdfAnnotationLayer(page)}
        </div>
      </section>`;
  }

  function continuousBlockText(block) {
    return reflowExtractedText(block.text, block.type);
  }

  function isContinuousParagraph(block) {
    return ['paragraph', 'text'].includes(block.type)
      && continuousBlockText(block);
  }

  function canMergeContinuousParagraph(previousBlock, currentBlock) {
    if (!isContinuousParagraph(previousBlock) || !isContinuousParagraph(currentBlock)) {
      return false;
    }
    const previousColumn = String(previousBlock.column || 'full').toLocaleLowerCase();
    const currentColumn = String(currentBlock.column || 'full').toLocaleLowerCase();
    const namedColumns = ['left', 'right'];
    if (
      namedColumns.includes(previousColumn)
      && namedColumns.includes(currentColumn)
      && previousColumn !== currentColumn
    ) {
      return false;
    }
    const previousBbox = previousBlock.bbox || [0, 0, 0, 0];
    const currentBbox = currentBlock.bbox || [0, 0, 0, 0];
    const previousLeft = Number(previousBbox[0] || 0);
    const previousRight = Number(previousBbox[2] || previousLeft);
    const currentLeft = Number(currentBbox[0] || 0);
    const currentRight = Number(currentBbox[2] || currentLeft);
    const overlap = Math.max(
      0,
      Math.min(previousRight, currentRight) - Math.max(previousLeft, currentLeft),
    );
    const narrowerWidth = Math.max(
      1,
      Math.min(previousRight - previousLeft, currentRight - currentLeft),
    );
    if (overlap / narrowerWidth < 0.45) return false;
    const font = Math.max(
      Number(previousBlock.font_size || 10),
      Number(currentBlock.font_size || 10),
    );
    const verticalGap = Math.abs(
      Number(previousBbox[1] || 0) - Number(currentBbox[3] || 0),
    );
    const indentationShift = Math.abs(currentLeft - previousLeft);
    if (indentationShift > font * 0.8) return false;
    if (verticalGap > font * 1.6) return false;
    const previousText = continuousBlockText(previousBlock);
    const currentText = continuousBlockText(currentBlock);
    if (
      verticalGap > font * 0.95
      && /[.!?。！？][”’"')\]]?$/.test(previousText)
      && /^[\p{Lu}\u3400-\u9fff]/u.test(currentText)
    ) {
      return false;
    }
    return true;
  }

  function buildContinuousReadingGroups(page) {
    const groups = [];
    for (const block of (page.blocks || []).filter(
      (item) => isVisibleReadingImage(item) && !item.is_scan_background
    )) {
      const previous = groups.at(-1);
      if (
        previous?.kind === 'paragraph'
        && canMergeContinuousParagraph(
          previous.blocks.at(-1),
          block,
        )
      ) {
        previous.blocks.push(block);
        continue;
      }
      if (isContinuousParagraph(block)) {
        groups.push({ kind: 'paragraph', blocks: [block] });
      } else {
        groups.push({ kind: 'block', blocks: [block] });
      }
    }
    return groups;
  }

  function continuousFragmentSeparator(previous, current) {
    return /[\u3400-\u9fff]$/.test(previous)
      || /^[\u3400-\u9fff]/.test(current)
      ? ''
      : ' ';
  }

  function renderContinuousReadingGroup(group, paper, document) {
    if (group.kind === 'paragraph') {
      let previousText = '';
      const fragments = group.blocks.map((block) => {
        const text = continuousBlockText(block);
        const separator = previousText
          ? continuousFragmentSeparator(previousText, text)
          : '';
        previousText = text;
        return `${separator}<span class="literature-continuous-text-fragment"
          data-continuous-block-id="${escapeHtml(block.block_id || '')}"
          data-pdf-block-id="${escapeHtml(block.block_id || '')}"
          data-literature-translatable
          data-paper-id="${escapeHtml(paper.paper_id)}">${escapeHtml(text)}</span>`;
      }).join('');
      return `
        <div class="literature-continuous-block is-paragraph">
          <p class="literature-continuous-paragraph">${fragments}</p>
        </div>`;
    }
    const block = group.blocks[0];
    const blockId = escapeHtml(block.block_id || '');
    return `
      <div class="literature-continuous-block is-${escapeHtml(block.type || 'unknown')}"
        data-continuous-block-id="${blockId}"
        data-pdf-block-id="${blockId}">
        ${renderDocumentBlock(block, paper, document)}
      </div>`;
  }

  function updateContinuousLayoutDiagnostics(pages) {
    const diagnostics = {
      originalTextBlocks: 0,
      mergedParagraphGroups: 0,
      mergedSoftBreaks: 0,
      headings: 0,
      listBlocks: 0,
      imageCaptions: 0,
      shortTextAnomalies: 0,
    };
    pages.forEach((page) => {
      const groups = buildContinuousReadingGroups(page);
      groups.forEach((group) => {
        if (group.kind === 'paragraph') {
          diagnostics.originalTextBlocks += group.blocks.length;
          diagnostics.mergedParagraphGroups += 1;
          diagnostics.mergedSoftBreaks += Math.max(0, group.blocks.length - 1);
          if (group.blocks.some((block) => continuousBlockText(block).length < 24)) {
            diagnostics.shortTextAnomalies += 1;
          }
          return;
        }
        const block = group.blocks[0];
        if (block.type === 'heading') diagnostics.headings += 1;
        if (block.type === 'list') diagnostics.listBlocks += 1;
        if (block.type === 'caption') diagnostics.imageCaptions += 1;
        if (
          ['paragraph', 'heading', 'list', 'reference'].includes(block.type)
          && continuousBlockText(block).length < 24
        ) {
          diagnostics.shortTextAnomalies += 1;
        }
      });
    });
    state.continuousDiagnostics = diagnostics;
  }

  function renderStructuredViewSwitch() {
    if (state.readerMode !== 'structured' || !hasAnnotatablePdf()) return '';
    return `
      <nav class="literature-structured-view-switch" aria-label="提取页面视图">
        <button type="button" data-structured-view="flow"
          class="${state.structuredView === 'flow' ? 'is-active' : ''}">
          连续阅读
        </button>
        <button type="button" data-structured-view="layout"
          class="${state.structuredView === 'layout' ? 'is-active' : ''}">
          PDF 版面辅助
        </button>
        <span>默认使用连续单栏阅读；PDF 版面仅用于坐标和原文对照。</span>
      </nav>`;
  }

  function renderStructuredDocument(paper) {
    const document = state.readingDocument;
    if (!document?.available || !document.layout?.pages?.length) return '';
    const useLayoutView = state.structuredView === 'layout'
      && paper.file_type === 'pdf';
    if (!useLayoutView) {
      updateContinuousLayoutDiagnostics(document.layout.pages);
    }
    const continuousDiagnostics = state.continuousDiagnostics;
    const ocr = document.layout.ocr || {};
    const warnings = document.layout.warnings || [];
    const quality = document.layout.quality || {};
    return `
      <section class="literature-document-viewer
        literature-annotation-mode-${escapeHtml(state.annotationTool)}">
        <div class="literature-panel-heading">
          <div>
            <span class="literature-eyebrow">Layout-aware source</span>
            <h3>原始版面与图文结构</h3>
            <p>${escapeHtml(document.layout.parser || '文档解析')} ·
              ${document.layout.page_count || 0} 页 ·
              ${escapeHtml(document.layout.pages[0]?.layout || 'single_column')}</p>
            <p>解析质量：${escapeHtml(quality.status || 'unknown')} ·
              待复核 ${Number((quality.pages_requiring_reparse || []).length)} 页</p>
          </div>
          <a href="${escapeHtml(safeUrl(document.original_url))}"
            target="_blank" rel="noreferrer">完整查看原始文件</a>
        </div>
        ${warnings.length ? `
          <div class="literature-document-warning">
            ${warnings.map((warning) => `<p>${escapeHtml(warning)}</p>`).join('')}
            ${ocr.requires_reprocess || ocr.available === false ? `
              <button type="button" class="literature-secondary" data-retry-ocr>
                重新识别低置信度页面
              </button>` : ''}
          </div>` : ''}
        ${!useLayoutView && continuousDiagnostics ? `
          <details class="literature-continuous-diagnostics">
            <summary>排版诊断</summary>
            <p>原始文字块 ${continuousDiagnostics.originalTextBlocks} ·
              合并后段落 ${continuousDiagnostics.mergedParagraphGroups} ·
              合并软换行 ${continuousDiagnostics.mergedSoftBreaks}</p>
            <p>标题 ${continuousDiagnostics.headings} ·
              列表 ${continuousDiagnostics.listBlocks} ·
              图注 ${continuousDiagnostics.imageCaptions} ·
              异常短块 ${continuousDiagnostics.shortTextAnomalies}</p>
          </details>` : ''}
        <div class="literature-layout-pages ${useLayoutView
          ? 'is-layout-view' : 'is-flow-view literature-continuous-reader'}">
          ${document.layout.pages.map((page) => (
            useLayoutView
              ? renderStructuredLayoutPage(page, paper, document)
              : renderStructuredFlowPage(page, paper, document)
          )).join('')}
        </div>
      </section>`;
  }

  function renderReaderModeSwitch() {
    return `
      <nav class="literature-reader-modes" aria-label="阅读模式">
        <button type="button" data-reader-mode="structured"
          class="${state.readerMode === 'structured' ? 'is-active' : ''}">
          结构化阅读
        </button>
        <button type="button" data-reader-mode="original"
          class="${state.readerMode === 'original' ? 'is-active' : ''}">
          原始 PDF
        </button>
      </nav>`;
  }

  const PDF_HIGHLIGHT_COLORS = [
    ['yellow', '黄色'],
    ['green', '绿色'],
    ['blue', '蓝色'],
    ['pink', '粉色'],
    ['orange', '橙色'],
  ];
  const PDF_MARKER_COLORS = [
    ['red', '红色'],
    ['blue', '蓝色'],
    ['black', '黑色'],
    ['green', '绿色'],
  ];
  const PDF_MARKER_WIDTHS = [
    [2, '细'],
    [5, '中'],
    [9, '粗'],
  ];

  function annotationIcon(name) {
    const paths = {
      select: '<path d="m5 3 12 7-5 1.4L9 17 5 3Z"/>',
      highlighter: '<path d="m9 4 11 4-4 11-6-2-1-13Z"/><path d="M5 5h4v11H5z"/>',
      marker: '<path d="m5 17 3-7 8-7 4 4-7 8-8 2Z"/><path d="m3 21 4-4"/>',
      eraser: '<path d="m4 15 8-11 8 6-7 10H8l-4-5Z"/><path d="m10 9 7 5M8 20h12"/>',
      undo: '<path d="M9 7 4 12l5 5"/><path d="M5 12h8a6 6 0 1 1 0 12"/>',
      redo: '<path d="m15 7 5 5-5 5"/><path d="M19 12h-8a6 6 0 1 0 0 12"/>',
      trash: '<path d="M5 7h14M9 7V4h6v3m-8 0 1 13h8l1-13M10 11v5m4-5v5"/>',
      zoomIn: '<circle cx="10" cy="10" r="6"/><path d="M10 7v6M7 10h6m2 6 5 5"/>',
      zoomOut: '<circle cx="10" cy="10" r="6"/><path d="M7 10h6m2 6 5 5"/>',
      download: '<path d="M12 3v12m-5-5 5 5 5-5M5 19h14"/>',
      list: '<path d="M8 6h12M8 12h12M8 18h12M4 6h.01M4 12h.01M4 18h.01"/>',
    };
    return `<svg viewBox="0 0 24 24" aria-hidden="true">${paths[name] || ''}</svg>`;
  }

  function annotationColorHex(color) {
    return {
      yellow: '#f1c84b',
      green: '#72b98b',
      blue: '#65a6d4',
      pink: '#df91ab',
      orange: '#eb9a53',
      red: '#d65757',
      black: '#242424',
    }[color] || '#f1c84b';
  }

  function activeAnnotationSpace() {
    return state.readerMode === 'structured'
      && state.structuredView === 'flow'
      ? 'continuous_flow'
      : 'pdf_page';
  }

  function annotationsForPage(pageNumber, coordinateSpace) {
    const space = coordinateSpace === undefined
      ? activeAnnotationSpace()
      : coordinateSpace;
    return state.pdfAnnotations.filter(
      (item) => Number(item.page_number) === Number(pageNumber)
        && (
          space === null
          || String(item.coordinate_space || 'pdf_page') === space
        )
    );
  }

  function hasAnnotatablePdf() {
    return Boolean(
      state.readingDocument?.available
      && state.readingDocument?.layout?.pages?.length
      && state.reading?.file_type === 'pdf'
    );
  }

  function normalizedMarkerPath(points) {
    if (!Array.isArray(points) || points.length < 2) return '';
    const scaled = points.map((point) => ({
      x: Number(point.x || 0) * 1000,
      y: Number(point.y || 0) * 1000,
    }));
    let path = `M ${scaled[0].x.toFixed(2)} ${scaled[0].y.toFixed(2)}`;
    for (let index = 1; index < scaled.length - 1; index += 1) {
      const point = scaled[index];
      const next = scaled[index + 1];
      path += ` Q ${point.x.toFixed(2)} ${point.y.toFixed(2)} ` +
        `${((point.x + next.x) / 2).toFixed(2)} ` +
        `${((point.y + next.y) / 2).toFixed(2)}`;
    }
    const last = scaled[scaled.length - 1];
    return `${path} L ${last.x.toFixed(2)} ${last.y.toFixed(2)}`;
  }

  function renderPdfTextLayer(page) {
    const pageWidth = Number(page.page_width || page.width || 1);
    const pageHeight = Number(page.page_height || page.height || 1);
    const bboxOrigin = pageBboxOrigin(page);
    const textTypes = new Set([
      'heading',
      'paragraph',
      'caption',
      'list',
      'reference',
      'equation',
    ]);
    return `
      <div class="literature-pdf-text-layer" data-pdf-text-layer
        data-literature-translatable
        data-paper-id="${escapeHtml(state.reading?.paper_id || '')}">
        ${(page.blocks || [])
          .filter((block) => textTypes.has(block.type) && block.text)
          .map((block, index) => {
            const bbox = block.bbox || [0, 0, 0, 0];
            const left = Number(bbox[0]) / pageWidth * 100;
            const top = (
              bboxOrigin === 'top_left'
                ? Number(bbox[1]) / pageHeight
                : 1 - Number(bbox[3]) / pageHeight
            ) * 100;
            const width = Math.max(
              0.2,
              (Number(bbox[2]) - Number(bbox[0])) / pageWidth * 100,
            );
            const height = Math.max(
              0.2,
              (Number(bbox[3]) - Number(bbox[1])) / pageHeight * 100,
            );
            const fontPercent = Math.max(
              0.55,
              Number(block.font_size || 10) / pageWidth * 100,
            );
            return `
              <span data-pdf-text-block="${escapeHtml(block.block_id || index)}"
                style="left:${left.toFixed(4)}%;top:${top.toFixed(4)}%;
                  width:${width.toFixed(4)}%;height:${height.toFixed(4)}%;
                  font-size:${Math.max(8, Number(block.font_size || 10))}px;
                  font-size:${fontPercent.toFixed(4)}cqw">
                ${escapeHtml(block.text)}
              </span>`;
          }).join('')}
      </div>`;
  }

  function renderPdfAnnotationLayer(page) {
    const pageNumber = Number(page.page_number || 1);
    const items = annotationsForPage(pageNumber);
    return `
      <svg class="literature-pdf-annotation-layer"
        data-annotation-layer data-annotation-page="${pageNumber}"
        viewBox="0 0 1000 1000" preserveAspectRatio="none"
        aria-label="第 ${pageNumber} 页 PDF 批注图层">
        ${items.map((item) => {
          if (item.annotation_type === 'highlight') {
            return (item.rects || []).map((rect, index) => `
              <rect data-annotation-id="${escapeHtml(item.annotation_id)}"
                data-annotation-segment="${index}"
                data-coordinate-space="${escapeHtml(item.coordinate_space || 'pdf_page')}"
                class="literature-annotation-highlight is-${escapeHtml(item.color)}
                  ${item.source_changed ? 'is-stale' : ''}
                  ${item.coordinate_space === 'continuous_flow' ? 'is-anchor-fallback' : ''}"
                x="${Number(rect.x) * 1000}" y="${Number(rect.y) * 1000}"
                width="${Number(rect.width) * 1000}"
                height="${Number(rect.height) * 1000}" rx="4"></rect>`).join('');
          }
          const path = normalizedMarkerPath(item.path);
          return path ? `
            <path data-annotation-id="${escapeHtml(item.annotation_id)}"
              data-coordinate-space="${escapeHtml(item.coordinate_space || 'pdf_page')}"
              class="literature-annotation-marker is-${escapeHtml(item.color)}
                ${item.source_changed ? 'is-stale' : ''}
                ${item.coordinate_space === 'continuous_flow' ? 'is-continuous-marker' : ''}"
              d="${path}" stroke="${annotationColorHex(item.color)}"
              stroke-width="${Math.max(1, Number(item.stroke_width || 4))}"
              fill="none" stroke-linecap="round" stroke-linejoin="round"></path>` : '';
        }).join('')}
      </svg>`;
  }

  function renderPdfAnnotationToolbar() {
    const pageNumber = Number(state.annotationActivePage || 1);
    const pageAnnotations = annotationsForPage(pageNumber);
    const staleCount = state.pdfAnnotations.filter(
      (item) => item.source_changed
    ).length;
    const toolButton = (tool, label, icon) => `
      <button type="button" class="literature-annotation-tool
        ${state.annotationTool === tool ? 'is-active' : ''}"
        data-annotation-tool="${tool}" title="${label}" aria-pressed="${state.annotationTool === tool}">
        ${annotationIcon(icon)}<span>${label}</span>
      </button>`;
    return `
      <div class="literature-annotation-toolbar" data-annotation-toolbar
        role="toolbar" aria-label="PDF 批注工具栏">
        <div class="literature-annotation-tools" role="group" aria-label="批注工具">
          ${toolButton('select', '阅读', 'select')}
          ${toolButton('highlighter', '荧光笔', 'highlighter')}
          ${toolButton('marker', '记号笔', 'marker')}
          ${toolButton('eraser', '橡皮擦', 'eraser')}
        </div>
        <div class="literature-annotation-options">
          ${state.annotationTool === 'highlighter' ? `
            <span class="literature-annotation-option-label">颜色</span>
            ${PDF_HIGHLIGHT_COLORS.map(([value, label]) => `
              <button type="button" class="literature-color-swatch is-${value}
                ${state.highlightColor === value ? 'is-active' : ''}"
                data-highlight-color="${value}" title="${label}荧光笔"></button>`).join('')}
          ` : ''}
          ${state.annotationTool === 'marker' ? `
            <span class="literature-annotation-option-label">颜色</span>
            ${PDF_MARKER_COLORS.map(([value, label]) => `
              <button type="button" class="literature-color-swatch is-${value}
                ${state.markerColor === value ? 'is-active' : ''}"
                data-marker-color="${value}" title="${label}记号笔"></button>`).join('')}
            <span class="literature-annotation-option-label">笔触</span>
            ${PDF_MARKER_WIDTHS.map(([value, label]) => `
              <button type="button" class="literature-stroke-option
                ${Number(state.markerWidth) === value ? 'is-active' : ''}"
                data-marker-width="${value}" title="${label}笔触">
                <i style="height:${Math.max(1, value / 2)}px"></i>${label}
              </button>`).join('')}
          ` : ''}
        </div>
        <div class="literature-annotation-actions">
          <button type="button" data-annotation-undo title="撤销"
            ${state.annotationHistory.length && !state.annotationBusy ? '' : 'disabled'}>
            ${annotationIcon('undo')}<span>撤销</span>
          </button>
          <button type="button" data-annotation-redo title="重做"
            ${state.annotationFuture.length && !state.annotationBusy ? '' : 'disabled'}>
            ${annotationIcon('redo')}<span>重做</span>
          </button>
          <button type="button" data-annotation-clear-page title="清除当前页全部批注"
            ${pageAnnotations.length && !state.annotationBusy ? '' : 'disabled'}>
            ${annotationIcon('trash')}<span>清空本页</span>
          </button>
        </div>
        <div class="literature-annotation-meta">
          <button type="button" data-pdf-page-prev title="上一页"
            ${pageNumber <= 1 ? 'disabled' : ''}>‹</button>
          <span>第 ${pageNumber} 页 · ${pageAnnotations.length} 条批注</span>
          <button type="button" data-pdf-page-next title="下一页"
            ${pageNumber >= Number(state.readingDocument?.layout?.page_count || pageNumber) ? 'disabled' : ''}>›</button>
          ${staleCount ? `<strong>${staleCount} 条批注基于旧版 PDF，请核对</strong>` : ''}
          ${state.annotationBusy ? '<em>正在保存…</em>' : '<em>批注自动保存</em>'}
        </div>
        <div class="literature-annotation-zoom" role="group" aria-label="缩放">
          <button type="button" data-pdf-zoom-out title="缩小">${annotationIcon('zoomOut')}</button>
          <button type="button" data-pdf-zoom-fit title="适合宽度">适合宽度</button>
          <button type="button" data-pdf-zoom-in title="放大">${annotationIcon('zoomIn')}</button>
        </div>
        <div class="literature-annotation-exports">
          <button type="button" data-export-annotations title="导出批注清单">
            ${annotationIcon('download')}<span>批注 JSON</span>
          </button>
          <button type="button" data-export-annotated-pdf title="导出带批注 PDF 副本">
            ${annotationIcon('download')}<span>PDF 副本</span>
          </button>
        </div>
      </div>`;
  }

  function renderPdfAnnotationList() {
    const items = [...state.pdfAnnotations].sort((left, right) => (
      Number(left.page_number) - Number(right.page_number)
      || String(left.created_at).localeCompare(String(right.created_at))
    ));
    return `
      <section class="literature-pdf-annotation-list">
        <div class="literature-panel-heading">
          <div>
            <span class="literature-eyebrow">PDF Annotations</span>
            <h3>全部页面批注</h3>
          </div>
          <span class="literature-count">${items.length}</span>
        </div>
        ${items.length ? `
          <div class="literature-pdf-annotation-items">
            ${items.map((item) => `
              <article class="literature-pdf-annotation-item
                is-${escapeHtml(item.color)} ${item.source_changed ? 'is-stale' : ''}">
                <button type="button" data-annotation-jump="${Number(item.page_number)}"
                  data-annotation-focus="${escapeHtml(item.annotation_id)}"
                  data-annotation-space="${escapeHtml(
                    item.coordinate_space || 'pdf_page'
                  )}">
                  <span>第 ${Number(item.page_number)} 页 ·
                    ${item.annotation_type === 'highlight' ? '荧光笔' : '记号笔'} ·
                    ${item.coordinate_space === 'continuous_flow'
                      ? '连续阅读坐标'
                      : 'PDF 页面坐标'}</span>
                  <strong>${escapeHtml(
                    item.selected_text
                    || (item.annotation_type === 'highlight'
                      ? '文字选区'
                      : '手写记号')
                  )}</strong>
                </button>
                <button type="button" data-delete-pdf-annotation="${escapeHtml(item.annotation_id)}"
                  title="删除这条批注">×</button>
              </article>`).join('')}
          </div>` : '<p class="literature-muted">尚无 PDF 页面批注。</p>'}
      </section>`;
  }

  function renderOriginalPdfReader(document) {
    if (!document?.original_url) {
      return '<div class="literature-empty"><strong>原始 PDF 不可用</strong></div>';
    }
    const pages = document.layout?.pages || [];
    return `
      <section class="literature-original-reader
        literature-annotation-mode-${escapeHtml(state.annotationTool)}"
        data-pdf-annotation-reader>
        <div class="literature-panel-heading">
          <div>
            <span class="literature-eyebrow">Original layout</span>
            <h3>原始 PDF 页面</h3>
            <p>页面按原始坐标渲染；荧光笔与记号笔保存在独立批注图层，不修改 PDF。</p>
          </div>
          <a href="${escapeHtml(safeUrl(document.original_url))}"
            target="_blank" rel="noreferrer">在新窗口打开</a>
        </div>
        ${pages.length ? `
          <div class="literature-page-reader">
            ${pages.map((page) => `
              <article class="literature-page-sheet"
                data-original-page="${Number(page.page_number || 1)}"
                style="width:min(100%, ${Math.round(920 * Number(state.pdfZoom || 1))}px)">
                <header>
                  <strong>第 ${Number(page.page_number || 1)} 页</strong>
                  <span>${escapeHtml(page.layout || 'single_column')}</span>
                </header>
                ${page.render_url ? `
                  <div class="literature-pdf-annotation-stage"
                    data-pdf-annotation-stage
                    data-annotation-page="${Number(page.page_number || 1)}"
                    style="--pdf-page-aspect:${Number(page.page_width || 1)} / ${Number(page.page_height || 1)}">
                    <img src="${escapeHtml(safeUrl(`${page.render_url}?width=1800`))}"
                      alt="原始 PDF 第 ${Number(page.page_number || 1)} 页"
                      draggable="false" loading="lazy">
                    ${renderPdfTextLayer(page)}
                    ${renderPdfAnnotationLayer(page)}
                  </div>`
                  : '<p class="literature-document-warning">当前页渲染暂不可用，请使用下方浏览器 PDF 查看器。</p>'}
              </article>`).join('')}
          </div>` : `
          <iframe src="${escapeHtml(safeUrl(document.original_url))}"
            title="原始 PDF 文档"></iframe>`}
        <details class="literature-original-preview">
          <summary>使用浏览器 PDF 查看器</summary>
          <iframe src="${escapeHtml(safeUrl(document.original_url))}"
            title="原始 PDF 文档"></iframe>
        </details>
      </section>`;
  }

  function analysisDimension(analysis, key) {
    return analysis?.dimensions?.[key] || null;
  }

  function analysisTypeLabel(type) {
    return {
      author_explicit: '作者明确陈述',
      experimental_result: '实验结果',
      model_inference: 'AI 推断',
      not_stated: '原文未说明',
    }[type] || '未标注';
  }

  function renderAnalysisPoint(label, item, empty = '原文未说明') {
    if (!item || item.status !== 'reported') {
      return `
        <article class="literature-analysis-point is-empty">
          <h5>${escapeHtml(label)}</h5>
          <p>${escapeHtml(empty)}</p>
        </article>`;
    }
    return `
      <article class="literature-analysis-point">
        <header>
          <h5>${escapeHtml(label)}</h5>
          <span>${escapeHtml(analysisTypeLabel(item.statement_type))}</span>
        </header>
        <p>${escapeHtml(item.summary || '')}</p>
        ${renderInlineEvidence(item.evidence)}
      </article>`;
  }

  function renderAnalysisOverview(analysis, paper) {
    if (!analysis?.dimensions) {
      return `
        <div class="literature-analysis-empty-state">
          <strong>尚未生成文章概览</strong>
          <p>${escapeHtml(paper.abstract || '生成后会基于论文原文整理研究主题、问题、贡献和结论。')}</p>
        </div>`;
    }
    return `
      <div class="literature-analysis-points">
        ${renderAnalysisPoint('研究主题与背景', analysisDimension(analysis, 'background'))}
        ${renderAnalysisPoint('核心研究问题', analysisDimension(analysis, 'research_questions'))}
        ${renderAnalysisPoint('研究目标', analysisDimension(analysis, 'objectives'))}
        ${renderAnalysisPoint('主要贡献', analysisDimension(analysis, 'innovations'))}
        ${renderAnalysisPoint('主要结论', analysisDimension(analysis, 'results'))}
      </div>`;
  }

  function renderAnalysisMethods(analysis) {
    const method = analysis?.method_overview;
    const experiment = analysis?.experiment_analysis;
    if (!method && !experiment) {
      return `
        <div class="literature-analysis-empty-state">
          <strong>尚未提取研究方法</strong>
          <p>分析完成后会展示技术路线、模型或算法、实验设计、数据、指标及有效条件。</p>
        </div>`;
    }
    return `
      <div class="literature-analysis-stack">
        <section>
          <h4>方法与技术路线</h4>
          ${(method?.fields || []).length ? `
            <div class="literature-analysis-points">
              ${method.fields.map((item) => renderAnalysisPoint(
                item.label,
                {
                  status: 'reported',
                  statement_type: item.statement_type,
                  summary: item.claim,
                  evidence: item.evidence,
                },
              )).join('')}
            </div>` : '<p class="literature-muted">原文未提供可核验的方法细节。</p>'}
        </section>
        ${(method?.modules || []).length ? `
          <section>
            <h4>核心模块与数据流</h4>
            <div class="literature-analysis-modules">
              ${method.modules.map((module) => `
                <article>
                  <h5>${escapeHtml(module.name)}</h5>
                  <dl>
                    <dt>输入</dt><dd>${escapeHtml(module.input || '原文未说明')}</dd>
                    <dt>输出</dt><dd>${escapeHtml(module.output || '原文未说明')}</dd>
                    <dt>连接</dt><dd>${escapeHtml(module.connection || '原文未说明')}</dd>
                  </dl>
                  ${renderInlineEvidence(module.evidence)}
                </article>`).join('')}
            </div>
          </section>` : ''}
        ${(experiment?.fields || []).length ? `
          <section>
            <h4>实验设计与条件</h4>
            <div class="literature-analysis-points">
              ${experiment.fields.map((item) => renderAnalysisPoint(
                item.label,
                {
                  status: 'reported',
                  statement_type: item.statement_type,
                  summary: item.claim,
                  evidence: item.evidence,
                },
              )).join('')}
            </div>
          </section>` : ''}
      </div>`;
  }

  function renderAnalysisArgument(analysis) {
    if (!analysis?.dimensions) {
      return '<div class="literature-analysis-empty-state"><strong>尚未生成论述概览</strong><p>将按问题、缺口、方案、实验证据和结论梳理论文论证链。</p></div>';
    }
    return `
      <ol class="literature-argument-chain">
        <li>
          ${renderAnalysisPoint('论文提出的问题', analysisDimension(analysis, 'research_questions'))}
        </li>
        <li>
          ${renderAnalysisPoint('为什么这个问题重要', analysisDimension(analysis, 'background'))}
        </li>
        <li>
          ${renderAnalysisPoint('现有研究的不足', analysisDimension(analysis, 'gaps'))}
        </li>
        <li>
          ${renderAnalysisPoint('作者提出的解决方案', analysisDimension(analysis, 'methods'))}
        </li>
        <li>
          ${renderAnalysisPoint('实验如何支持观点', analysisDimension(analysis, 'results'))}
        </li>
        <li>
          ${renderAnalysisPoint('结论边界与限制', analysisDimension(analysis, 'limitations'))}
        </li>
      </ol>`;
  }

  function renderAnalysisFuture(analysis) {
    if (!analysis?.dimensions) {
      return '<div class="literature-analysis-empty-state"><strong>尚未生成未来研究方向</strong><p>作者明确提出的方向与 AI 基于局限整理的推断会分开显示。</p></div>';
    }
    const future = analysisDimension(analysis, 'future_work');
    const gaps = analysisDimension(analysis, 'gaps');
    const limitations = analysisDimension(analysis, 'limitations');
    return `
      <div class="literature-analysis-stack">
        <section>
          <h4>作者明确提出</h4>
          ${future?.status === 'reported'
            ? renderAnalysisPoint('未来工作', future)
            : '<p class="literature-muted">论文没有明确给出未来研究方向。</p>'}
        </section>
        <section class="is-inferred">
          <h4>基于本文局限的进一步方向</h4>
          <p class="literature-analysis-disclaimer">
            以下是 AI 根据论文已陈述的局限和研究缺口整理的推断，不是作者原话。
          </p>
          ${limitations?.status === 'reported'
            ? renderAnalysisPoint('从局限延伸', limitations)
            : ''}
          ${gaps?.status === 'reported'
            ? renderAnalysisPoint('从研究缺口延伸', gaps)
            : ''}
          ${limitations?.status !== 'reported' && gaps?.status !== 'reported'
            ? '<p class="literature-muted">原文没有足够证据支持进一步方向推断。</p>'
            : ''}
        </section>
      </div>`;
  }

  function renderAnalysisRecommendations() {
    return `
      <section class="literature-analysis-recommendations">
        <header>
          <div>
            <h4>相关论文推荐</h4>
            <p>优先来自当前文献库或已核验目录；不会用模型虚构 DOI 和论文。</p>
          </div>
          <button type="button" class="literature-text-button"
            data-refresh-related ${state.readingLoading ? 'disabled' : ''}>刷新推荐</button>
        </header>
        ${renderRelatedPapers()}
      </section>`;
  }

  function analysisTabDefinitions() {
    return [
      ['overview', '文章概览'],
      ['methods', '研究方法'],
      ['argument', '论述概览'],
      ['future', '未来方向'],
      ['recommendations', '论文推荐'],
    ];
  }

  function renderPaperAnalysisV2(paper) {
    const analysis = state.readingAnalysis;
    const status = state.capabilities.paper_analysis?.status || 'not_configured';
    const available = ['available', 'mock'].includes(status);
    const modelName = analysis?.model
      || state.capabilities.runtime?.text_model
      || '';
    const connectedLabel = modelName.toLocaleLowerCase().includes('deepseek')
      ? 'DeepSeek 已连接'
      : 'AI 已连接';
    const tabs = analysisTabDefinitions();
    if (!tabs.some(([key]) => key === state.analysisTab)) {
      state.analysisTab = 'overview';
    }
    const activeTab = state.analysisTab;
    const content = {
      overview: () => renderAnalysisOverview(analysis, paper),
      methods: () => renderAnalysisMethods(analysis),
      argument: () => renderAnalysisArgument(analysis),
      future: () => renderAnalysisFuture(analysis),
      recommendations: () => renderAnalysisRecommendations(),
    }[activeTab]();
    return `
      <section class="literature-paper-analysis-v2">
        <header class="literature-analysis-head">
          <div>
            <span class="literature-eyebrow">AI paper analysis</span>
            <h3>AI 论文分析</h3>
            <p>${escapeHtml(
              modelName
              || (status === 'not_configured' ? 'DeepSeek 尚未配置' : '正在读取模型状态')
            )}</p>
          </div>
          <span class="literature-analysis-connection is-${escapeHtml(status)}">
            ${status === 'available' ? connectedLabel : status === 'mock' ? '模拟模型' : 'AI 尚未配置'}
          </span>
        </header>
        <nav class="literature-analysis-tabs" aria-label="AI 论文分析分类">
          ${tabs.map(([key, label]) => `
            <button type="button" data-analysis-tab="${key}"
              class="${key === activeTab ? 'is-active' : ''}">${label}</button>`).join('')}
        </nav>
        <div class="literature-analysis-content" id="analysis-content-${activeTab}">
          ${content}
        </div>
        <footer class="literature-analysis-footer">
          <span>${analysis?.generated_at
            ? `生成于 ${escapeHtml(analysis.generated_at.replace('T', ' ').slice(0, 16))}`
            : '尚无分析时间'}</span>
          <div>
            <button type="button" class="literature-text-button"
              data-copy-analysis="${activeTab}">复制</button>
            <button type="button" class="literature-text-button"
              data-regenerate-analysis="${activeTab}"
              ${available && !state.busy ? '' : 'disabled'}>
              ${analysis ? '重新生成' : '生成分析'}
            </button>
          </div>
        </footer>
        ${analysis?.evidence_count ? `
          <p class="literature-analysis-grounding">
            本次分析引用 ${Number(analysis.evidence_count)} 条原文证据，
            共 ${Number(analysis.batch_count || 1)} 个分析批次。
          </p>` : ''}
        ${state.readingDocument?.layout?.quality?.status
          && state.readingDocument.layout.quality.status !== 'good' ? `
          <p class="literature-analysis-grounding is-warning">
            当前 PDF 文本提取存在质量警告，分析可能遗漏部分内容。
          </p>` : ''}
      </section>`;
  }

  function renderReadingAssistPanel(paper) {
    const panels = [
      ['analysis', 'AI 分析'],
      ['images', '图片'],
      ['outline', '目录'],
      ['annotations', '批注'],
    ];
    const active = state.readingAssistPanel;
    const headings = [];
    for (const page of state.readingDocument?.layout?.pages || []) {
      for (const block of page.blocks || []) {
        if (['heading', 'title'].includes(block.type) && block.text) {
          headings.push({
            page: page.page_number,
            blockId: block.block_id,
            text: block.text,
            level: block.heading_level || block.type,
          });
        }
      }
    }
    const images = state.readingDocument?.images || [];
    let content = '';
    if (active === 'analysis') {
      content = renderPaperAnalysisV2(paper);
    } else if (active === 'images') {
      content = `
        <section class="literature-assist-images">
          <header>
            <h3>图片与图表</h3>
            <p>已排除 Logo、水印和页面装饰，仅显示 ${images.length} 张学术图片。</p>
          </header>
          ${images.length ? images.map((image) => `
            <article>
              <button type="button" data-open-image="${escapeHtml(image.image_id)}">
                <img src="${escapeHtml(safeUrl(image.image_path || ''))}" alt="${escapeHtml(image.caption || '论文图片')}" loading="lazy">
              </button>
              <div>
                <strong>${escapeHtml(image.figure_number || imageRoleLabel(image.image_role))}</strong>
                <p>${escapeHtml(
                  conciseImageSummary(
                    image.vision_analysis?.narrative_description
                    || image.description,
                    120,
                  ) || image.caption || '尚未生成图片说明'
                )}</p>
              </div>
            </article>`).join('') : `
            <div class="literature-analysis-empty-state">
              <strong>没有可展示的学术图片</strong>
              <p>装饰图片已过滤，原始页面仍可在 PDF 阅读模式查看。</p>
            </div>`}
        </section>`;
    } else if (active === 'outline') {
      content = `
        <section class="literature-assist-outline">
          <header><h3>论文目录</h3><p>根据结构化提取的标题生成。</p></header>
          ${headings.length ? `<nav>
            ${headings.map((heading) => `
              <button type="button" data-toc-jump="${escapeHtml(heading.blockId)}">
                <span>${escapeHtml(heading.text)}</span>
                <small>第 ${Number(heading.page || 1)} 页</small>
              </button>`).join('')}
          </nav>` : '<p class="literature-muted">当前文档没有识别到可导航的章节标题。</p>'}
        </section>`;
    } else {
      content = `
        <section class="literature-assist-annotations">
          <header><h3>批注</h3><p>批注与 PDF 原页、连续阅读坐标共用同一存储。</p></header>
          ${renderPdfAnnotationList()}
        </section>`;
    }
    return `
      <section class="literature-assist-panel">
        <nav class="literature-assist-tabs" aria-label="阅读辅助面板">
          ${panels.map(([key, label]) => `
            <button type="button" data-reading-assist="${key}"
              class="${active === key ? 'is-active' : ''}">${label}</button>`).join('')}
        </nav>
        ${content}
      </section>`;
  }

  function renderPaperAnalysis(paper) {
    const analysis = state.readingAnalysis;
    const analysisStatus = state.capabilities.paper_analysis?.status;
    const available = analysisStatus === 'available' || analysisStatus === 'mock';
    const typeLabels = {
      author_explicit: '作者明确陈述',
      experimental_result: '实验结果',
      model_inference: '模型推断',
      not_stated: '原文未说明',
    };
    return `
      <section class="literature-paper-analysis">
        <div class="literature-panel-heading">
          <div>
            <span class="literature-eyebrow">Evidence-grounded analysis</span>
            <h3>论文总结与研究方法</h3>
            <p>结论、实验和推断分开标记；已报告项必须能够回到原文引文。</p>
          </div>
          <div class="literature-analysis-actions">
            <button type="button" class="literature-secondary"
              data-generate-paper-analysis ${available && !state.busy ? '' : 'disabled'}>
              重新分析
            </button>
            <button type="button" class="literature-secondary"
              data-analyze-images ${available && !state.busy ? '' : 'disabled'}>
              关联图片描述
            </button>
          </div>
        </div>
        ${analysis?.available === false ? `
          <p class="literature-muted">${escapeHtml(analysis.message || '尚未生成论文总结。')}</p>` : ''}
        ${analysis?.method_overview?.status === 'reported' ? `
          <section class="literature-method-overview">
            <div class="literature-panel-heading">
              <div>
                <span class="literature-eyebrow">Method reconstruction</span>
                <h4>方法是如何工作的</h4>
                <p>每个字段均保留其原文证据；未说明的环节不会被补写。</p>
              </div>
            </div>
            <div class="literature-detail-grid">
              ${(analysis.method_overview.fields || []).map((item) => `
                <article class="literature-detail-card">
                  <strong>${escapeHtml(item.label)} · ${escapeHtml(
                    typeLabels[item.statement_type] || item.statement_type || '未标注'
                  )}</strong>
                  <p>${escapeHtml(item.claim)}</p>
                  ${renderInlineEvidence(item.evidence)}
                </article>`).join('')}
            </div>
            ${(analysis.method_overview.modules || []).length ? `
              <div class="literature-module-flow">
                ${analysis.method_overview.modules.map((module) => `
                  <article class="literature-module-card">
                    <h5>${escapeHtml(module.name)} · ${escapeHtml(
                      typeLabels[module.statement_type] || module.statement_type || '未标注'
                    )}</h5>
                    <dl>
                      <dt>输入</dt><dd>${escapeHtml(module.input || '原文未分别说明')}</dd>
                      <dt>输出</dt><dd>${escapeHtml(module.output || '原文未分别说明')}</dd>
                      <dt>连接</dt><dd>${escapeHtml(module.connection || '原文未分别说明')}</dd>
                    </dl>
                    ${renderInlineEvidence(module.evidence)}
                  </article>`).join('')}
              </div>` : ''}
            ${(analysis.method_overview.equations || []).length ? `
              <div class="literature-equation-evidence">
                <h5>关键公式及其含义</h5>
                ${analysis.method_overview.equations.map((equation) => `
                  <article>
                    <code>${escapeHtml(equation.expression)}</code>
                    <p>${escapeHtml(equation.meaning || '原文未解释该公式')} · ${escapeHtml(
                      typeLabels[equation.statement_type] || equation.statement_type || '未标注'
                    )}</p>
                    ${renderInlineEvidence(equation.evidence)}
                  </article>`).join('')}
              </div>` : ''}
          </section>` : ''}
        ${analysis?.experiment_analysis?.status === 'reported' ? `
          <section class="literature-experiment-analysis">
            <div class="literature-panel-heading">
              <div>
                <span class="literature-eyebrow">Experiment audit</span>
                <h4>实验条件与结果</h4>
                <p>数据、划分、指标、环境与结果分别核验，避免跨设置比较。</p>
              </div>
            </div>
            <div class="literature-detail-grid">
              ${(analysis.experiment_analysis.fields || []).map((item) => `
                <article class="literature-detail-card">
                  <small>${escapeHtml(item.label)} · ${escapeHtml(
                    typeLabels[item.statement_type] || item.statement_type || '未标注'
                  )}</small>
                  <p>${escapeHtml(item.claim)}</p>
                  ${renderInlineEvidence(item.evidence)}
                </article>`).join('')}
            </div>
          </section>` : ''}
        ${analysis?.dimensions ? `
          <div class="literature-analysis-dimensions">
            ${(analysis.dimension_order || Object.keys(analysis.dimensions)).map((key) => {
              const item = analysis.dimensions[key];
              if (!item) return '';
              return `
                <article class="literature-analysis-card is-${escapeHtml(item.status)}">
                  <header>
                    <h4>${escapeHtml(item.label)}</h4>
                    <span>${escapeHtml(typeLabels[item.statement_type] || item.statement_type)}</span>
                  </header>
                  <p>${escapeHtml(item.summary)}</p>
                  ${(item.evidence || []).length ? `
                    <details>
                      <summary>${item.evidence.length} 条原文证据</summary>
                      ${item.evidence.map((evidence) => `
                        <blockquote>
                          ${escapeHtml(evidence.quote)}
                          <a href="${escapeHtml(safeUrl(
                            `${state.readingDocument?.original_url || ''}#page=${Number(evidence.page_number || 1)}`
                          ))}" target="_blank" rel="noreferrer">
                            第 ${Number(evidence.page_number || 1)} 页
                          </a>
                        </blockquote>`).join('')}
                    </details>` : ''}
                </article>`;
            }).join('')}
          </div>` : ''}
      </section>`;
  }

  function renderInlineEvidence(evidence) {
    if (!(evidence || []).length) return '';
    return `
      <details class="literature-inline-evidence">
        <summary>${evidence.length} 条原文证据</summary>
        ${evidence.map((item) => `
          <blockquote>
            ${escapeHtml(item.quote)}
            <a href="${escapeHtml(safeUrl(
              `${state.readingDocument?.original_url || ''}#page=${Number(item.page_number || 1)}`
            ))}" target="_blank" rel="noreferrer">
              第 ${Number(item.page_number || 1)} 页
            </a>
          </blockquote>`).join('')}
      </details>`;
  }

  function findDocumentImage(imageId) {
    return (state.readingDocument?.images || []).find(
      (item) => item.image_id === imageId || item.asset_id === imageId
    ) || null;
  }

  function renderImageModal(paper) {
    const image = state.selectedImage;
    if (!image) return '';
    const analysis = image.vision_analysis || {};
    const evidenceChain = image.evidence_chain || {};
    const list = (items, empty) => (
      (items || []).length
        ? `<ul>${items.map((item) => `<li>${escapeHtml(item)}</li>`).join('')}</ul>`
        : `<p class="literature-muted">${escapeHtml(empty)}</p>`
    );
    return `
      <div class="literature-image-modal" role="dialog" aria-modal="true"
        aria-label="图片详情" data-image-modal>
        <div class="literature-image-modal-card">
          <header>
            <div>
              <span class="literature-eyebrow">Original image</span>
              <h3>${escapeHtml(image.figure_number || `图片 ${image.image_index || ''}`)}</h3>
              <p>第 ${Number(image.page_number || 1)} 页 · ${escapeHtml(image.source_type || '')}</p>
            </div>
            <button type="button" data-close-image aria-label="关闭图片详情">×</button>
          </header>
          <div class="literature-image-modal-body">
            <figure>
              <img src="${escapeHtml(safeUrl(image.image_path || ''))}"
                alt="${escapeHtml(image.caption || '论文原始图片')}">
              <figcaption>${escapeHtml(image.caption || '原始图注未识别')}</figcaption>
            </figure>
            <aside>
              <div class="literature-image-modal-actions">
                <a href="${escapeHtml(safeUrl(image.original_page_url || ''))}"
                  target="_blank" rel="noreferrer">回到原 PDF 第 ${Number(image.page_number || 1)} 页</a>
                <button type="button" class="literature-secondary"
                  data-reanalyze-image="${escapeHtml(image.image_id)}"
                  ${state.imageAnalysisPolling ? 'disabled' : ''}>重新分析此图</button>
              </div>
              ${image.vision_status && image.vision_status !== 'completed' ? `
                <p class="literature-image-vision-status">
                  视觉分析状态：${escapeHtml(image.vision_status)}
                </p>` : ''}
              ${evidenceChain.summary_evidence_id ? `
                <section class="literature-image-evidence-chain">
                  <h4>图片到总结的证据链</h4>
                  <p>原始图片 → 图注 → 正文引用 → ${
                    evidenceChain.related_section === 'method'
                      ? '方法'
                      : evidenceChain.related_section === 'experiment'
                      ? '实验'
                      : '未分类章节'
                  } → 总结证据 ${escapeHtml(evidenceChain.summary_evidence_id)}</p>
                  <p>图注：${escapeHtml(evidenceChain.caption || image.caption || '未识别')}</p>
                  ${(evidenceChain.body_reference_quotes || []).length ? `
                    <ul>${evidenceChain.body_reference_quotes.map((quote) => `
                      <li>${escapeHtml(quote)}</li>`).join('')}</ul>`
                    : '<p class="literature-muted">正文中没有找到对应 Figure 编号引用。</p>'}
                </section>` : ''}
              ${analysis.main_content ? `
                <div class="literature-image-analysis-source">
                  <span>${analysis.mock || image.vision_is_mock ? '模拟视觉结果' : '真实视觉模型结果'}</span>
                  <span>${escapeHtml(analysis.model || image.vision_model || '模型未记录')}</span>
                  <span>${escapeHtml(analysis.figure_focus || image.figure_focus || 'general_scientific_figure')}</span>
                </div>
                <section>
                  <h4>${escapeHtml(analysis.image_type || '图片内容')}</h4>
                  <p>${escapeHtml(
                    analysis.narrative_description || analysis.main_content
                  )}</p>
                </section>
                <section>
                  <h4>模块或对象</h4>
                  ${list(analysis.modules, '未识别到明确模块。')}
                </section>
                <section>
                  <h4>连接与数据流</h4>
                  ${(analysis.connections || []).length ? `
                    <ul>${analysis.connections.map((item) => `
                      <li>${escapeHtml(item.from)} → ${escapeHtml(item.to)}
                        ${item.relation ? `（${escapeHtml(item.relation)}）` : ''}</li>
                    `).join('')}</ul>` : '<p class="literature-muted">未识别到明确连接。</p>'}
                </section>
                <section>
                  <h4>坐标轴、图例与标注</h4>
                  <p>横轴：${escapeHtml(analysis.axes?.x || '未识别')} ·
                    纵轴：${escapeHtml(analysis.axes?.y || '未识别')} ·
                    单位：${escapeHtml(analysis.axes?.units || '未识别')}</p>
                  ${list(
                    [...(analysis.legends || []), ...(analysis.annotations || [])],
                    '未识别到图例或标注。',
                  )}
                </section>
                <section>
                  <h4>图片中直接可见的文字</h4>
                  ${list(
                    analysis.visible_text || analysis.visible_labels || image.ai_visible_labels,
                    '没有提取到可确认的图中文字；这不表示图片没有文字。',
                  )}
                  ${analysis.ocr?.engine ? `
                    <small>本地 OCR：${escapeHtml(analysis.ocr.engine)}
                      ${analysis.ocr.confidence_available && analysis.ocr.confidence != null
                        ? ` · 置信度 ${Math.round(Number(analysis.ocr.confidence) * 100)}%`
                        : ' · 引擎不提供置信度，结果需人工核对'}
                    </small>` : ''}
                </section>
                <section>
                  <h4>关键数据与实验现象</h4>
                  ${list(analysis.key_data, '未识别到可确认的关键数字。')}
                  <p>${escapeHtml(analysis.experiment_phenomenon || '未识别到实验现象说明。')}</p>
                </section>
                <section>
                  <h4>与论文方法和正文的关系</h4>
                  <p>${escapeHtml(analysis.method_relation || '未识别到方法关系。')}</p>
                  <p>${escapeHtml(analysis.body_relation || '未识别到正文关联。')}</p>
                </section>
                <section>
                  <h4>视觉推断与限定</h4>
                  ${list(
                    analysis.inference_notes,
                    '没有额外的视觉推断。',
                  )}
                </section>
                <section>
                  <h4>无法辨认内容</h4>
                  ${list(analysis.unreadable, '没有明确标记的不可辨认内容。')}
                  <small>${analysis.confidence == null
                    ? '模型未提供可靠置信度'
                    : `AI 置信度：${Math.round(Number(analysis.confidence) * 100)}%`}</small>
                </section>` : `
                <p class="literature-muted">该图片尚未完成视觉分析，原始高清图片仍可正常查看。</p>`}
            </aside>
          </div>
        </div>
      </div>`;
  }

  function renderReading() {
    const paper = state.reading;
    if (state.readingLoading && !paper) {
      return `
        <div class="literature-empty">
          <strong>正在打开论文</strong>
          <p>正在加载正文、研究方法和相关文献。</p>
        </div>`;
    }
    if (!paper) {
      return `
        <div class="literature-empty">
          <strong>还没有选择论文</strong>
          <p>从探索结果或文献库点击“开始阅读”。</p>
          <button type="button" class="literature-primary"
            data-literature-mode="explore">去选择论文</button>
        </div>`;
    }
    const bodyText = paper.full_text
      || paper.abstract
      || '当前来源还没有可读取的正文。';
    const translationMode =
      state.capabilities.full_text_translation?.status || 'not_configured';
    const translationUsable = ['available', 'mock'].includes(
      translationMode
    );
    const hasPdfDocument = hasAnnotatablePdf();
    const structuredDocument = renderStructuredDocument(paper);
    return `
      <div class="literature-reading-layout
        ${state.immersive ? 'is-immersive' : ''}
        ${state.sidebarOpen ? '' : 'is-sidebar-collapsed'}">
        <article class="literature-reading-article">
          <header class="literature-reading-head">
            <div>
              ${sourceBadge(paper)}
              <span>${escapeHtml(paper.domain || '研究方向待补充')}</span>
            </div>
            <h2>${escapeHtml(paper.title)}</h2>
            <p>${escapeHtml((paper.authors || []).join(', '))} ·
              ${paper.year || '年份未知'} · ${escapeHtml(paper.venue || '来源待补充')}</p>
            <div class="literature-reading-actions">
              <button type="button" class="literature-secondary"
                data-reading-assist="analysis">AI 分析</button>
              <button type="button" class="literature-secondary"
                data-reading-assist="annotations">批注</button>
              <button type="button"
                class="literature-ai-connection ${state.capabilities.runtime?.ai_mode === 'not_configured' ? 'is-unavailable' : 'is-ready'}"
                data-open-model-settings>
                ${state.capabilities.runtime?.ai_mode === 'not_configured'
                  ? 'AI 尚未配置'
                  : state.capabilities.runtime?.ai_mode === 'mock'
                    ? '模拟 AI'
                    : `AI 已连接${state.capabilities.runtime?.text_model ? ` · ${escapeHtml(state.capabilities.runtime.text_model)}` : ''}`}
              </button>
              <details class="literature-reading-more">
                <summary>阅读工具</summary>
                <div>
                  <button type="button" class="literature-secondary"
                    data-translate-reading="${escapeHtml(paper.paper_id)}"
                    ${translationUsable && !state.translationPolling && !state.translationStarting ? '' : 'disabled'}>
                    ${state.translationPolling || state.translationStarting ? '后台翻译中' : '翻译全文'}
                  </button>
                  <label class="literature-translation-force">
                    <input type="checkbox" data-translation-force
                      ${state.translationForce ? 'checked' : ''}>
                    强制重译
                  </label>
                  <button type="button" class="literature-secondary"
                    data-export-citation="${escapeHtml(paper.paper_id)}"
                    data-citation-format="bibtex">导出引用（BibTeX）</button>
                  <button type="button" class="literature-secondary"
                    data-export-citation="${escapeHtml(paper.paper_id)}"
                    data-citation-format="ris">导出引用（RIS）</button>
                  <button type="button" class="literature-secondary"
                    data-save-progress="${escapeHtml(paper.paper_id)}">保存阅读进度</button>
                  <button type="button" class="literature-secondary"
                    data-verify-paper="${escapeHtml(paper.paper_id)}">核验来源与撤稿状态</button>
                  <button type="button" class="literature-secondary"
                    data-toggle-immersive>${state.immersive ? '退出专注' : '专注阅读'}</button>
                  <button type="button" class="literature-secondary"
                    data-toggle-reading-sidebar>${state.sidebarOpen ? '收起侧栏' : '展开侧栏'}</button>
                </div>
              </details>
              <button type="button" class="literature-secondary"
                data-literature-mode="library">返回文献库</button>
              ${paper.source_url ? `
                <a href="${escapeHtml(safeUrl(paper.source_url))}"
                  target="_blank" rel="noreferrer">打开原始来源</a>` : ''}
              <button type="button" class="literature-secondary"
                data-translate-reading="${escapeHtml(paper.paper_id)}"
                ${translationUsable && !state.translationPolling && !state.translationStarting ? '' : 'disabled'}>
                ${state.translationPolling || state.translationStarting ? '后台翻译中' : '翻译全文'}</button>
              <button type="button" class="literature-secondary"
                data-open-model-settings>统一模型设置</button>
              <label class="literature-translation-force">
                <input type="checkbox" data-translation-force
                  ${state.translationForce ? 'checked' : ''}>
                强制重译
              </label>
              <button type="button" class="literature-secondary"
                data-export-citation="${escapeHtml(paper.paper_id)}"
                data-citation-format="bibtex">导出引用（BibTeX）</button>
              <button type="button" class="literature-secondary"
                data-export-citation="${escapeHtml(paper.paper_id)}"
                data-citation-format="ris">导出引用（RIS）</button>
              <button type="button" class="literature-secondary"
                data-save-progress="${escapeHtml(paper.paper_id)}">保存阅读进度</button>
              <button type="button" class="literature-secondary"
                data-verify-paper="${escapeHtml(paper.paper_id)}">核验来源与撤稿状态</button>
              <button type="button" class="literature-secondary"
                data-toggle-immersive>
                ${state.immersive ? '退出专注' : '专注阅读'}
              </button>
              <button type="button" class="literature-secondary"
                data-toggle-reading-sidebar aria-expanded="${state.sidebarOpen}">
                ${state.immersive || !state.sidebarOpen ? '显示侧栏' : '隐藏侧栏'}
              </button>
            </div>
            ${renderTranslationJobStatus()}
            ${translationMode === 'mock' ? `
              <p class="literature-translation-mode">
                当前为模拟翻译模式：会真实执行任务状态机、分块、保存和恢复，
                但译文内容仅用于交互验收。
              </p>` : ''}
            ${translationMode === 'not_configured' ? `
              <p class="literature-translation-mode is-error">
                真实翻译模型尚未配置。请在 studyforge/.env 中填写
                STUDYFORGE_LITERATURE_TEXT_BASE_URL、
                STUDYFORGE_LITERATURE_TEXT_API_KEY 和
                STUDYFORGE_LITERATURE_TEXT_MODEL，然后重启虚拟验证。
              </p>` : ''}
            ${paper.reading_progress ? `
              <p class="literature-reading-resume">
                上次读到 ${Number(paper.reading_progress.position_percent).toFixed(0)}%
                · ${escapeHtml(paper.reading_progress.updated_at.slice(0, 10))}
              </p>` : ''}
          </header>
          <div class="literature-reading-progress" aria-hidden="true"
            style="--reading-progress:${Number(paper.reading_progress?.position_percent || 0)}%">
            <i></i>
          </div>
          <div class="literature-reading-hint">
            <span>划选正文可查词、保存高亮和批注</span>
            <kbd>F</kbd><span>专注阅读</span>
            <kbd>Esc</kbd><span>关闭浮层</span>
          </div>
          ${renderReaderModeSwitch()}
          ${renderStructuredViewSwitch()}
          ${hasPdfDocument ? renderPdfAnnotationToolbar() : ''}
          ${state.readerMode === 'original'
            ? renderOriginalPdfReader(state.readingDocument)
            : `
              ${structuredDocument || `
                <section class="literature-reading-body" data-literature-translatable
                  data-paper-id="${escapeHtml(paper.paper_id)}">
                  ${renderAnnotatedText(bodyText, paper.highlights)}
                </section>`}
              ${renderPaperAnalysis(paper)}`}
          ${state.readingTranslation ? `
            <section class="literature-reading-translation">
              <div class="literature-panel-heading">
                <div>
                  <span class="literature-eyebrow">AI Translation</span>
                  <h3>全文译文</h3>
                  <p>${state.readingTranslation.chunk_count} 个分段 ·
                    ${state.readingTranslation.from_cache ? '来自缓存' : '本次生成'} ·
                    ${escapeHtml(
                      state.readingTranslation.provider
                      || state.readingTranslation.model
                      || '模型信息未知'
                    )}</p>
                </div>
                <button type="button" class="literature-secondary"
                  data-toggle-translation>
                  ${state.translationVisible ? '隐藏译文' : '显示译文'}
                </button>
              </div>
              ${state.translationVisible ? `
                <div class="literature-reading-body"
                  data-literature-translatable data-paper-id="${escapeHtml(paper.paper_id)}">
                  ${renderPlainText(state.readingTranslation.translated_text)}
                </div>` : `
                <p class="literature-muted">译文已保存，当前已隐藏。</p>`}
            </section>` : ''}
          <section class="literature-reading-limitations">
            <span class="literature-eyebrow">Limitations</span>
            <h3>论文不足与研究边界</h3>
            <p>${escapeHtml(
              paper.limitation || '原文未识别到明确的局限章节，不能自动替作者推断不足。'
            )}</p>
          </section>
          ${renderCitationGraphSection()}
          <section class="literature-reading-related">
            <div class="literature-panel-heading">
              <div>
                <span class="literature-eyebrow">Related literature</span>
                <h3>结合文献库的相关研究</h3>
                <p>推荐只来自已有目录或当前用户的本地论文，可回到具体来源。</p>
              </div>
              <button type="button" class="literature-secondary"
                data-refresh-related ${state.readingLoading ? 'disabled' : ''}>
                重新分析
              </button>
            </div>
            ${renderRelatedPapers()}
          </section>
        </article>
        <aside class="literature-reading-sidebar">
          ${renderReadingAssistPanel(paper)}
          <section>
            <span class="literature-eyebrow">Overview</span>
            <h3>文章大概</h3>
            <p>${escapeHtml(paper.abstract || '摘要待补充。')}</p>
          </section>
          <section>
            <span class="literature-eyebrow">Method</span>
            <h3>研究方法</h3>
            <p>${escapeHtml(paper.method || '方法章节待补充。')}</p>
          </section>
          <section>
            <span class="literature-eyebrow">Research extension</span>
            <h3>属于哪个方向的延伸</h3>
            <p>${escapeHtml(paper.extension || '延伸方向待补充。')}</p>
            <div class="literature-paper-tags">
              ${(paper.tags || []).map((tag) => `<span>${escapeHtml(tag)}</span>`).join('')}
            </div>
          </section>
          <section>
            <span class="literature-eyebrow">Evidence</span>
            <h3>主要证据</h3>
            <p>${escapeHtml(paper.evidence || '证据章节待补充。')}</p>
          </section>
          <section>
            <span class="literature-eyebrow">Highlights</span>
            <h3>高亮与批注</h3>
            <div class="literature-highlight-list">
              ${(paper.highlights || []).length ? paper.highlights.map((highlight) => `
                <article class="literature-highlight-item is-${escapeHtml(highlight.color)}">
                  <blockquote>${escapeHtml(highlight.quote)}</blockquote>
                  ${highlight.note ? `<p>${escapeHtml(highlight.note)}</p>` : ''}
                  <button type="button"
                    data-delete-highlight="${escapeHtml(highlight.highlight_id)}">删除</button>
                </article>`).join('') : `
                <p>在正文中划选文字即可保存高亮和批注。</p>`}
            </div>
          </section>
          ${renderPdfAnnotationList()}
          <section>
            <span class="literature-eyebrow">Provenance</span>
            <h3>来源核验</h3>
            <p>${escapeHtml(paper.source_note || '来源待核验。')}</p>
            ${state.verification ? `
              <div class="literature-verification is-${escapeHtml(state.verification.status)}">
                ${escapeHtml(state.verification.message)}
              </div>` : ''}
          </section>
          ${renderScreeningControl(paper)}
        </aside>
      </div>`;
  }

  function render() {
    if (state.loading && !state.loaded) {
      return `
        <section class="literature-feature" data-literature-root aria-busy="true">
          <div class="literature-empty">
            <strong>正在读取文献库</strong>
            <p>收藏和笔记会从独立文献存储加载。</p>
          </div>
        </section>`;
    }
    let body = renderExplore();
    if (state.mode === 'reading') body = renderReading();
    if (state.mode === 'library') body = renderLibrary();
    if (state.mode === 'review') body = renderReview();
    return `
      <section class="literature-feature" data-literature-root>
        ${renderHeading()}
        ${renderTabs()}
        ${renderNotice()}
        ${renderLookupPopover()}
        ${body}
        ${renderImageModal(state.reading)}
      </section>`;
  }

  function paint() {
    if (container) {
      container.innerHTML = render();
      scheduleStructuredLayoutValidation();
      scheduleContinuousAnnotationRender();
    }
  }

  function scheduleStructuredLayoutValidation() {
    layoutValidationGeneration += 1;
    const generation = layoutValidationGeneration;
    const run = () => {
      if (
        generation !== layoutValidationGeneration
        || state.mode !== 'reading'
        || state.readerMode !== 'structured'
        || state.structuredView !== 'layout'
      ) {
        return;
      }
      container
        ?.querySelectorAll('[data-structured-page]')
        .forEach((page) => {
          let overflowCount = 0;
          page.querySelectorAll('.literature-layout-positioned-block').forEach(
            (wrapper) => {
              const inner = wrapper.querySelector('.literature-document-text');
              if (!inner) return;
              const paragraph = inner.querySelector('p, h4');
              if (!paragraph) return;
              let fontPx = Number.parseFloat(
                global.getComputedStyle(paragraph).fontSize
              );
              let attempts = 0;
              while (
                inner.scrollHeight > wrapper.clientHeight + 2
                && fontPx > 6
                && attempts < 14
              ) {
                fontPx *= 0.94;
                paragraph.style.fontSize = `${fontPx.toFixed(2)}px`;
                attempts += 1;
              }
              if (inner.scrollHeight > wrapper.clientHeight + 2) {
                overflowCount += 1;
                wrapper.classList.add('is-layout-overflow');
                wrapper.dataset.layoutOverflow = 'true';
                wrapper.title = '提取文字未完全容纳在原始 bbox 内，请对照原始 PDF。';
              }
            }
          );
          const warning = page.querySelector('[data-layout-overflow-count]');
          if (warning) {
            warning.hidden = overflowCount === 0;
            warning.textContent = overflowCount
              ? `${overflowCount} 个文字块超出原框`
              : '';
          }
        });
    };
    if (typeof global.requestAnimationFrame === 'function') {
      global.requestAnimationFrame(run);
    } else {
      global.setTimeout(run, 0);
    }
  }

  function rangeFromTextOffsets(root, start, end) {
    const nodeFilter = global.NodeFilter?.SHOW_TEXT ?? 4;
    const walker = global.document.createTreeWalker(root, nodeFilter);
    const nodes = [];
    let total = 0;
    let node = walker.nextNode();
    while (node) {
      nodes.push({ node, start: total, end: total + node.data.length });
      total += node.data.length;
      node = walker.nextNode();
    }
    const locate = (offset) => {
      const bounded = Math.max(0, Math.min(total, offset));
      for (const item of nodes) {
        if (bounded <= item.end) {
          return {
            node: item.node,
            offset: Math.max(0, bounded - item.start),
          };
        }
      }
      const last = nodes.at(-1);
      return last
        ? { node: last.node, offset: last.node.data.length }
        : null;
    };
    const startPoint = locate(start);
    const endPoint = locate(end);
    if (!startPoint || !endPoint) return null;
    const range = global.document.createRange();
    range.setStart(startPoint.node, startPoint.offset);
    range.setEnd(endPoint.node, endPoint.offset);
    return range;
  }

  function anchoredHighlightRects(stage, item, fallbackRect) {
    const blocks = Array.isArray(item.anchor?.blocks) ? item.anchor.blocks : [];
    const generated = [];
    const stageRect = stage.getBoundingClientRect();
    if (!stageRect.width || !stageRect.height) return generated;
    const addRect = (rect) => {
      if (rect.width < 1 || rect.height < 1) return;
      const left = Math.max(rect.left, stageRect.left);
      const top = Math.max(rect.top, stageRect.top);
      const right = Math.min(rect.right, stageRect.right);
      const bottom = Math.min(rect.bottom, stageRect.bottom);
      if (right - left < 1 || bottom - top < 1) return;
      generated.push({
        x: (left - stageRect.left) / stageRect.width,
        y: (top - stageRect.top) / stageRect.height,
        width: (right - left) / stageRect.width,
        height: (bottom - top) / stageRect.height,
      });
    };
    for (const anchor of blocks) {
      const wrapper = stage.querySelector(
        `[data-continuous-block-id="${global.CSS?.escape
          ? global.CSS.escape(anchor.block_id)
          : anchor.block_id}"]`
      );
      const textRoot = wrapper?.matches('.literature-continuous-text-fragment')
        ? wrapper
        : wrapper?.querySelector(
          '.literature-document-text p, .literature-document-text h4'
        );
      if (!textRoot) continue;
      const range = rangeFromTextOffsets(
        textRoot,
        Number(anchor.start || 0),
        Number(anchor.end || 0),
      );
      if (!range || range.collapsed) continue;
      [...range.getClientRects()].forEach(addRect);
    }
    if (!generated.length && fallbackRect) {
      generated.push(fallbackRect);
    }
    return generated;
  }

  function scheduleContinuousAnnotationRender() {
    continuousAnchorGeneration += 1;
    const generation = continuousAnchorGeneration;
    const run = () => {
      if (
        generation !== continuousAnchorGeneration
        || state.mode !== 'reading'
        || state.readerMode !== 'structured'
        || state.structuredView !== 'flow'
      ) {
        return;
      }
      container
        ?.querySelectorAll('[data-annotation-space="continuous_flow"]')
        .forEach((stage) => {
          const svg = stage.querySelector('[data-annotation-layer]');
          if (!svg) return;
          svg.querySelectorAll('.is-anchor-generated').forEach((item) => item.remove());
          const pageNumber = Number(stage.dataset.annotationPage || 1);
          annotationsForPage(pageNumber, 'continuous_flow')
            .filter((item) => item.annotation_type === 'highlight')
            .forEach((item) => {
              const fallback = item.rects?.[0] || null;
              const rects = anchoredHighlightRects(stage, item, fallback);
              if (!rects.length) return;
              svg.querySelectorAll(
                `.is-anchor-fallback[data-annotation-id="${global.CSS?.escape
                  ? global.CSS.escape(item.annotation_id)
                  : item.annotation_id}"]`
              ).forEach((rect) => rect.remove());
              rects.forEach((rect, index) => {
                const element = global.document.createElementNS(
                  'http://www.w3.org/2000/svg',
                  'rect',
                );
                element.setAttribute('data-annotation-id', item.annotation_id);
                element.setAttribute('data-annotation-segment', String(index));
                element.setAttribute('data-coordinate-space', 'continuous_flow');
                element.setAttribute(
                  'class',
                  `literature-annotation-highlight is-anchor-generated is-${item.color}
                    ${item.source_changed ? 'is-stale' : ''}`,
                );
                element.setAttribute('x', String(rect.x * 1000));
                element.setAttribute('y', String(rect.y * 1000));
                element.setAttribute('width', String(rect.width * 1000));
                element.setAttribute('height', String(rect.height * 1000));
                element.setAttribute('rx', '4');
                svg.appendChild(element);
              });
            });
          annotationsForPage(pageNumber, 'continuous_flow')
            .filter((item) => item.annotation_type === 'marker')
            .forEach((item) => {
              const anchor = item.anchor || {};
              if (!anchor.block_id || !Array.isArray(item.path)) return;
              const wrapper = stage.querySelector(
                `[data-continuous-block-id="${global.CSS?.escape
                  ? global.CSS.escape(anchor.block_id)
                  : anchor.block_id}"]`
              );
              if (!wrapper || item.path.length < 2) return;
              const stageRect = stage.getBoundingClientRect();
              const blockRect = wrapper.getBoundingClientRect();
              if (!stageRect.width || !stageRect.height || !blockRect.width) {
                return;
              }
              const original = anchor.canvas || {};
              const originalWidth = Number(original.width) || stageRect.width;
              const xScale = stageRect.width / Math.max(1, originalWidth);
              const yScale = anchor.block_height
                ? blockRect.height / Math.max(1, Number(anchor.block_height))
                : 1;
              const first = item.path[0];
              const targetX = (
                blockRect.left
                - stageRect.left
                + Number(anchor.x_ratio || 0) * blockRect.width
              ) / stageRect.width;
              const targetY = (
                blockRect.top
                - stageRect.top
                + Number(anchor.offset_ratio || 0) * blockRect.height
              ) / stageRect.height;
              const transformed = item.path.map((point) => ({
                x: Math.max(
                  0,
                  Math.min(1, targetX + (point.x - first.x) * xScale),
                ),
                y: Math.max(
                  0,
                  Math.min(1, targetY + (point.y - first.y) * yScale),
                ),
              }));
              const path = svg.querySelector(
                `.literature-annotation-marker[data-annotation-id="${global.CSS?.escape
                  ? global.CSS.escape(item.annotation_id)
                  : item.annotation_id}"]`
              );
              if (!path) return;
              path.setAttribute('d', normalizedMarkerPath(transformed));
              path.classList.add('is-anchor-generated');
            });
        });
      container
        ?.querySelectorAll('.literature-continuous-block img')
        .forEach((image) => {
          if (image.complete) return;
          image.addEventListener(
            'load',
            scheduleContinuousAnnotationRender,
            { once: true },
          );
        });
    };
    if (typeof global.requestAnimationFrame === 'function') {
      global.requestAnimationFrame(run);
    } else {
      global.setTimeout(run, 0);
    }
  }

  function setNotice(message, type) {
    state.notice = message ? { message, type: type || 'info' } : null;
  }

  function syncBootstrap(payload) {
    state.items = Array.isArray(payload.items) ? payload.items : [];
    state.saved = Array.isArray(payload.saved) ? payload.saved : [];
    state.notes = Array.isArray(payload.notes) ? payload.notes : [];
    state.collections = Array.isArray(payload.collections) ? payload.collections : [];
    state.screening = payload.screening || { counts: {}, items: [] };
    state.capabilities = payload.capabilities || {};
    if (!state.activePaperId || !state.saved.some((paper) => paper.paper_id === state.activePaperId)) {
      state.activePaperId = state.saved[0]?.paper_id || null;
    }
    state.loaded = true;
  }

  async function loadBootstrap() {
    const payload = await api(`${API_ROOT}/bootstrap`);
    syncBootstrap(payload);
  }

  async function withBusy(task) {
    if (state.busy) return;
    state.busy = true;
    try {
      await task();
    } catch (error) {
      setNotice(errorMessage(error), 'error');
      toast(errorMessage(error), 'error');
    } finally {
      state.busy = false;
      paint();
    }
  }

  async function searchPapers() {
    await withBusy(async () => {
      const runLocalSearch = async () => {
        const params = new URLSearchParams();
        if (state.query) params.set('q', state.query);
        if (state.year) params.set('year', state.year);
        if (state.tag) params.set('tag', state.tag);
        return api(`${API_ROOT}/search?${params.toString()}`);
      };
      let payload;
      if (state.searchSource === 'local') {
        payload = await runLocalSearch();
      } else {
        if (state.query.length < 2) {
          setNotice('外部检索至少需要输入 2 个字符。', 'error');
          return;
        }
        try {
          const params = new URLSearchParams({
            q: state.query,
            provider: state.searchSource,
            limit: '20',
          });
          if (state.year) params.set('year', state.year);
          payload = await api(`${API_ROOT}/search/external?${params.toString()}`);
        } catch (error) {
          const externalMessage = errorMessage(error);
          state.searchSource = 'local';
          payload = await runLocalSearch();
          payload.message = `${externalMessage} 已自动改用本地全文检索。`;
        }
      }
      state.items = payload.items || [];
      state.notice = payload.status === 'empty'
        ? { message: payload.message, type: 'empty' }
        : payload.message
          ? { message: payload.message, type: 'info' }
          : null;
    });
  }

  async function togglePaper(paperId) {
    await withBusy(async () => {
      const result = await api(`${API_ROOT}/save`, {
        method: 'POST',
        body: JSON.stringify({ paper_id: paperId }),
      });
      setNotice(result.message, result.saved ? 'success' : 'info');
      toast(result.message, result.saved ? 'success' : 'info');
      emit('literature.paper.saved', {
        paper_id: paperId,
        saved: Boolean(result.saved),
      });
      if (!result.saved && state.activePaperId === paperId) {
        resetPaperTools();
      }
      state.matrix = null;
      await loadBootstrap();
    });
  }

  async function saveExternalPaper(externalId) {
    const paper = state.items.find((item) => item.external_id === externalId)
      || state.citationGraph?.items?.find(
        (item) => item.external_id === externalId
      );
    if (!paper) {
      setNotice('外部检索结果已过期，请重新检索。', 'error');
      paint();
      return;
    }
    if (paper.saved && paper.stored_paper_id) {
      await openReading(paper.stored_paper_id);
      return;
    }
    await withBusy(async () => {
      const result = await api(`${API_ROOT}/external/save`, {
        method: 'POST',
        body: JSON.stringify({
          provider: paper.provider,
          external_id: paper.external_id,
          title: paper.title,
          authors: paper.authors || [],
          year: paper.year,
          venue: paper.venue || '',
          citations: paper.citations || 0,
          abstract: paper.abstract || '',
          tags: paper.tags || [],
          domain: paper.domain || '',
          extension: paper.extension || '',
          source_url: paper.source_url || paper.url,
          doi: paper.doi || '',
        }),
      });
      setNotice(result.message, result.duplicate ? 'info' : 'success');
      toast(result.message, result.duplicate ? 'info' : 'success');
      emit('literature.paper.saved', {
        paper_id: result.paper.paper_id,
        external_id: paper.external_id,
        saved: true,
      });
      await loadBootstrap();
      state.activePaperId = result.paper.paper_id;
      await openReading(result.paper.paper_id);
    });
  }

  async function removePaper(paperId) {
    await withBusy(async () => {
      const result = await api(`${API_ROOT}/saved/${encodeURIComponent(paperId)}`, {
        method: 'DELETE',
      });
      setNotice(result.message, 'info');
      toast(result.message, 'info');
      emit('literature.paper.saved', { paper_id: paperId, saved: false });
      if (state.activePaperId === paperId) {
        resetPaperTools();
      }
      state.matrix = null;
      await loadBootstrap();
    });
  }

  async function saveNote(form) {
    const formData = new FormData(form);
    const content = String(formData.get('content') || '').trim();
    if (!content) {
      setNotice('先写下一条经过原文核对的笔记。', 'error');
      toast('先写下一条经过原文核对的笔记。', 'error');
      paint();
      return;
    }
    await withBusy(async () => {
      const note = await api(`${API_ROOT}/notes`, {
        method: 'POST',
        body: JSON.stringify({
          paper_id: formData.get('paper_id'),
          section: formData.get('section'),
          content,
        }),
      });
      setNotice('阅读笔记已保存，并关联到论文来源。', 'success');
      toast('阅读笔记已保存。', 'success');
      emit('literature.note.created', {
        note_id: note.note_id,
        paper_id: note.paper_id,
      });
      state.matrix = null;
      await loadBootstrap();
    });
  }

  async function deleteNote(noteId) {
    await withBusy(async () => {
      await api(`${API_ROOT}/notes/${encodeURIComponent(noteId)}`, {
        method: 'DELETE',
      });
      setNotice('阅读笔记已删除。', 'info');
      state.matrix = null;
      await loadBootstrap();
    });
  }

  async function saveScreening(paperId) {
    const status = container.querySelector('[data-screening-status]')?.value;
    const reason = String(
      container.querySelector('[data-screening-reason]')?.value || ''
    ).trim();
    await withBusy(async () => {
      await api(
        `${API_ROOT}/papers/${encodeURIComponent(paperId)}/screening`,
        {
          method: 'PUT',
          body: JSON.stringify({ status, reason }),
        },
      );
      setNotice('文献筛选状态已保存。', 'success');
      await loadBootstrap();
    });
  }

  async function createCollection(form) {
    const formData = new FormData(form);
    await withBusy(async () => {
      await api(`${API_ROOT}/collections`, {
        method: 'POST',
        body: JSON.stringify({
          name: String(formData.get('name') || '').trim(),
          description: String(formData.get('description') || '').trim(),
        }),
      });
      setNotice('文献集合已创建。', 'success');
      await loadBootstrap();
    });
  }

  async function addToCollection(paperId) {
    const collectionId = container.querySelector('[data-collection-select]')?.value;
    if (!collectionId) return;
    await withBusy(async () => {
      await api(
        `${API_ROOT}/collections/${encodeURIComponent(collectionId)}/items`,
        {
          method: 'POST',
          body: JSON.stringify({ paper_id: paperId }),
        },
      );
      setNotice('论文已加入文献集合。', 'success');
      await loadBootstrap();
    });
  }

  async function deleteCollection(collectionId) {
    await withBusy(async () => {
      await api(`${API_ROOT}/collections/${encodeURIComponent(collectionId)}`, {
        method: 'DELETE',
      });
      if (state.collectionFilter === collectionId) state.collectionFilter = null;
      setNotice('文献集合已删除，论文本身不会被删除。', 'info');
      await loadBootstrap();
    });
  }

  async function generateReviewOutline() {
    await withBusy(async () => {
      state.reviewOutline = await api(`${API_ROOT}/review/outline`, {
        method: 'POST',
      });
      setNotice('综述提纲已生成，并保留论文回链。', 'success');
    });
  }

  async function verifyPaper(paperId) {
    await withBusy(async () => {
      state.verification = await api(
        `${API_ROOT}/papers/${encodeURIComponent(paperId)}/verification`
      );
      setNotice(state.verification.message, state.verification.retracted ? 'error' : 'info');
    });
  }

  async function loadCitationGraph(paperId, direction) {
    if (state.citationGraphLoading) return;
    state.citationGraphLoading = true;
    state.citationDirection = direction;
    paint();
    try {
      state.citationGraph = await api(
        `${API_ROOT}/papers/${encodeURIComponent(paperId)}/citation-graph?direction=${encodeURIComponent(direction)}&limit=10`
      );
    } catch (error) {
      setNotice(errorMessage(error), 'error');
    } finally {
      state.citationGraphLoading = false;
      paint();
    }
  }

  function downloadText(content, filename, type) {
    const blob = new global.Blob([content], { type });
    const downloadUrl = global.URL.createObjectURL(blob);
    const anchor = global.document.createElement('a');
    anchor.href = downloadUrl;
    anchor.download = filename;
    anchor.click();
    global.URL.revokeObjectURL(downloadUrl);
  }

  async function exportCslJson() {
    try {
      const items = await api(`${API_ROOT}/export/csl-json`);
      downloadText(
        JSON.stringify(items, null, 2),
        'studyforge-literature.json',
        'application/json;charset=utf-8',
      );
    } catch (error) {
      setNotice(errorMessage(error), 'error');
      paint();
    }
  }

  async function exportWorkspace() {
    try {
      const snapshot = await api(`${API_ROOT}/export/workspace`);
      downloadText(
        JSON.stringify(snapshot, null, 2),
        `studyforge-literature-workspace-${new Date().toISOString().slice(0, 10)}.json`,
        'application/json;charset=utf-8',
      );
      setNotice(
        snapshot.manifest?.message || '完整文献工作区已导出。',
        'success',
      );
      paint();
    } catch (error) {
      setNotice(errorMessage(error), 'error');
      paint();
    }
  }

  async function importCslJson(form) {
    const file = form.querySelector('[type="file"]')?.files?.[0];
    if (!file) {
      setNotice('请选择 CSL JSON 文件。', 'error');
      paint();
      return;
    }
    await withBusy(async () => {
      let items;
      try {
        const parsed = JSON.parse(await file.text());
        items = Array.isArray(parsed) ? parsed : [parsed];
      } catch (_error) {
        throw new Error('CSL JSON 文件格式无效');
      }
      const result = await api(`${API_ROOT}/import/csl-json`, {
        method: 'POST',
        body: JSON.stringify({ items }),
      });
      setNotice(result.message, 'success');
      await loadBootstrap();
    });
  }

  async function saveHighlight() {
    const lookup = state.lookup;
    if (!lookup?.paperId || !lookup.term) return;
    const color = container.querySelector('[data-highlight-color]')?.value || 'yellow';
    const note = String(
      container.querySelector('[data-highlight-note]')?.value || ''
    ).trim();
    await withBusy(async () => {
      const highlight = await api(
        `${API_ROOT}/papers/${encodeURIComponent(lookup.paperId)}/highlights`,
        {
          method: 'POST',
          body: JSON.stringify({
            quote: lookup.term,
            start_offset: lookup.startOffset,
            end_offset: lookup.endOffset,
            color,
            note,
          }),
        },
      );
      setNotice('高亮批注已保存。', 'success');
      emit('literature.highlight.created', {
        highlight_id: highlight.highlight_id,
        paper_id: highlight.paper_id,
      });
      state.lookup = null;
      if (state.reading?.paper_id === lookup.paperId) {
        state.reading = await api(
          `${API_ROOT}/papers/${encodeURIComponent(lookup.paperId)}`
        );
      }
    });
  }

  async function deleteHighlight(highlightId) {
    await withBusy(async () => {
      await api(`${API_ROOT}/highlights/${encodeURIComponent(highlightId)}`, {
        method: 'DELETE',
      });
      setNotice('高亮批注已删除。', 'info');
      if (state.reading) {
        state.reading = await api(
          `${API_ROOT}/papers/${encodeURIComponent(state.reading.paper_id)}`
        );
      }
    });
  }

  function restoreReadingPosition(positionPercent) {
    const percent = Number(positionPercent || 0);
    if (!Number.isFinite(percent) || percent <= 0) return;
    global.requestAnimationFrame(() => {
      const readingBody = container?.querySelector('.literature-reading-body');
      if (!readingBody) return;
      const maxScroll = Math.max(
        0,
        readingBody.scrollHeight - readingBody.clientHeight,
      );
      readingBody.scrollTop = maxScroll * Math.min(100, percent) / 100;
    });
  }

  async function saveReadingProgress() {
    const paper = state.reading;
    const readingBody = container?.querySelector('.literature-reading-body');
    if (!paper || !readingBody) return;
    const maxScroll = Math.max(
      1,
      readingBody.scrollHeight - readingBody.clientHeight,
    );
    const positionPercent = Math.min(
      100,
      Math.max(0, readingBody.scrollTop / maxScroll * 100),
    );
    await withBusy(async () => {
      state.reading.reading_progress = await api(
        `${API_ROOT}/papers/${encodeURIComponent(paper.paper_id)}/progress`,
        {
          method: 'PUT',
          body: JSON.stringify({
            position_percent: positionPercent,
            anchor_text: paper.title,
          }),
        },
      );
      setNotice(
        `已记录阅读位置：${positionPercent.toFixed(0)}%。`,
        'success',
      );
    });
    restoreReadingPosition(positionPercent);
  }

  async function exportCitation(paperId, format) {
    try {
      const result = await api(
        `${API_ROOT}/papers/${encodeURIComponent(paperId)}/citation?format=${encodeURIComponent(format)}`,
      );
      const blob = new global.Blob([result.content], {
        type: 'text/plain;charset=utf-8',
      });
      const downloadUrl = global.URL.createObjectURL(blob);
      const anchor = global.document.createElement('a');
      anchor.href = downloadUrl;
      anchor.download = result.filename;
      anchor.click();
      global.URL.revokeObjectURL(downloadUrl);
    } catch (error) {
      setNotice(errorMessage(error), 'error');
      paint();
    }
  }

  /* Retired translation lifecycle kept out of execution during migration.
  function applyTranslationJobLegacy(job, paperId, context) {
    state.translationJob = job;
    state.translationJobContext = context;
    if (job.status === 'completed') {
      if (context === 'reading') {
        state.readingTranslation = job;
      } else {
        state.translation = job;
        state.translationVisible = true;
      }
      state.translationPolling = false;
      setNotice(
        job.from_cache
          ? '已读取相同原文的缓存译文。'
          : '后台翻译已完成并保存。',
        'success',
      );
    } else if (translationJobIsActive(job)) {
      state.translationPolling = true;
      setNotice(
        job.status === 'queued' ? '翻译任务已进入后台队列。' : '正在后台翻译，可切换页面。',
        'info',
      );
    } else if (job.status === 'failed') {
      state.translationPolling = false;
      setNotice(job.error_message || '翻译失败，可重试。', 'error');
    } else if (job.status === 'not_started') {
      state.translationPolling = false;
    }
    paint();
  }

  async function pollTranslationTaskLegacy(jobId, paperId, context, token, startedAt) {
    if (token !== translationPollGeneration || !mounted) return;
    if (Date.now() - startedAt > TRANSLATION_MAX_WAIT_MS) {
      state.translationPolling = false;
      setNotice('前台等待已到上限；后台任务仍会保留，重新进入论文页即可恢复。', 'error');
      paint();
      return;
    }
    let delay = TRANSLATION_POLL_MIN_MS;
    try {
      const job = await api(
        `${API_ROOT}/translation-jobs/${encodeURIComponent(jobId)}`,
      );
      if (token !== translationPollGeneration) return;
      delay = Math.max(
        TRANSLATION_POLL_MIN_MS,
        Math.min(TRANSLATION_POLL_MAX_MS, Number(job.poll_after_ms || delay)),
      );
      applyTranslationJob(job, paperId, context);
      if (!translationJobIsActive(job)) return;
      const elapsed = Date.now() - startedAt;
      delay = Math.min(
        TRANSLATION_POLL_MAX_MS,
        Math.max(delay, Math.round(TRANSLATION_POLL_MIN_MS * (1 + elapsed / 60_000))),
      );
    } catch (error) {
      if (token !== translationPollGeneration) return;
      setNotice(errorMessage(error), 'error');
      delay = Math.min(TRANSLATION_POLL_MAX_MS, TRANSLATION_POLL_MIN_MS * 2);
    }
    if (token !== translationPollGeneration || !mounted) return;
    translationPollTimer = global.setTimeout(
      () => pollTranslationTask(jobId, paperId, context, token, startedAt),
      delay,
    );
  }

  async function startTranslationTaskLegacy(sourceText, paperId, context, force) {
    stopTranslationPolling();
    const token = translationPollGeneration;
    state.translationPolling = true;
    state.translationJob = { status: 'queued', progress: 0, paper_id: paperId };
    paint();
    try {
      let job;
      try {
        job = await api(`${API_ROOT}/translation-jobs`, {
          method: 'POST',
          body: JSON.stringify({
            paper_id: paperId,
            source_text: sourceText,
            scope: 'full_text',
            target_language: 'zh-CN',
            force: Boolean(force),
          }),
        });
      } catch (error) {
        if (![404, 405].includes(Number(error.status))) throw error;
        job = await api(LEGACY_TRANSLATE_ENDPOINT, {
          method: 'POST',
          body: JSON.stringify({
            paper_id: paperId,
            source_text: sourceText,
            scope: 'full_text',
            target_language: 'zh-CN',
            force: Boolean(force),
          }),
        });
        job.status = 'completed';
        job.from_cache = Boolean(job.from_cache);
      }
      applyTranslationJob(job, paperId, context);
      if (translationJobIsActive(job) && job.job_id) {
        translationPollTimer = global.setTimeout(
          () => pollTranslationTask(job.job_id, paperId, context, token, Date.now()),
          TRANSLATION_POLL_MIN_MS,
        );
      }
      return job;
    } catch (error) {
      if (token !== translationPollGeneration) return null;
      state.translationPolling = false;
      setNotice(errorMessage(error), 'error');
      paint();
      return null;
    }
  }

  async function resumeTranslationTaskLegacy(paperId, context) {
    if (!paperId) return;
    try {
      const job = await api(
        `${API_ROOT}/translation-jobs?paper_id=${encodeURIComponent(paperId)}`,
      );
      if (job.status === 'not_started') return;
      stopTranslationPolling();
      const token = translationPollGeneration;
      applyTranslationJob(job, paperId, context);
      if (translationJobIsActive(job) && job.job_id) {
        translationPollTimer = global.setTimeout(
          () => pollTranslationTask(job.job_id, paperId, context, token, Date.now()),
          TRANSLATION_POLL_MIN_MS,
        );
      }
    } catch (error) {
      setNotice(errorMessage(error), 'error');
      paint();
    }
  }

  async function retryTranslationTaskLegacy() {
    const job = state.translationJob;
    if (!job?.job_id || !job.paper_id) return;
    stopTranslationPolling();
    const token = translationPollGeneration;
    try {
      const retried = await api(
        `${API_ROOT}/translation-jobs/${encodeURIComponent(job.job_id)}/retry`,
        { method: 'POST' },
      );
      applyTranslationJob(retried, job.paper_id, state.translationJobContext);
      if (translationJobIsActive(retried) && retried.job_id) {
        translationPollTimer = global.setTimeout(
          () => pollTranslationTask(
            retried.job_id,
            job.paper_id,
            state.translationJobContext,
            token,
            Date.now(),
          ),
          TRANSLATION_POLL_MIN_MS,
        );
      }
    } catch (error) {
      setNotice(errorMessage(error), 'error');
      paint();
    }
  }

  */

  function translationStorageKey(paperId) {
    return `${TRANSLATION_JOB_STORAGE_PREFIX}${paperId}`;
  }

  function readTranslationReference(paperId) {
    try {
      const raw = global.localStorage?.getItem(translationStorageKey(paperId));
      const value = raw ? JSON.parse(raw) : null;
      return value && value.paper_id === paperId ? value : null;
    } catch (_error) {
      return null;
    }
  }

  function saveTranslationReference(job, paperId) {
    if (!job?.job_id) return;
    try {
      global.localStorage?.setItem(
        translationStorageKey(paperId),
        JSON.stringify({
          paper_id: paperId,
          job_id: job.job_id,
          request_key: job.request_key || '',
          updated_at: job.updated_at || new Date().toISOString(),
        }),
      );
    } catch (_error) {
      // Private browsing or a full storage quota must not stop translation.
    }
  }

  function translationHasResult(context) {
    return Boolean(
      context === 'reading'
        ? state.readingTranslation
        : state.translation
    );
  }

  function translationDelay(pollIndex) {
    return TRANSLATION_POLL_DELAYS_MS[
      Math.min(pollIndex, TRANSLATION_POLL_DELAYS_MS.length - 1)
    ];
  }

  function applyTranslationJob(job, paperId, context, token) {
    if (token !== undefined && token !== translationPollGeneration) return false;
    if (!job || !['queued', 'running', 'completed', 'failed', 'cancelled', 'idle'].includes(job.status)) {
      throw new Error('翻译任务返回了未知状态');
    }
    if (job.status === 'idle') return false;
    if (
      state.translationJob?.job_id
      && state.translationJob.job_id === job.job_id
      && state.translationJob.updated_at
      && job.updated_at
      && state.translationJob.updated_at > job.updated_at
    ) {
      return false;
    }
    state.translationJob = job;
    state.translationJobContext = context;
    state.translationConnectionIssue = false;
    saveTranslationReference(job, paperId);
    if (job.status === 'completed') {
      state.translationPolling = false;
      const result = job.translated_text
        ? job
        : translationHasResult(context)
          ? translationHasResult(context)
          : null;
      state.translationResultMissing = !result;
      if (result) {
        if (context === 'reading') {
          state.readingTranslation = result;
        } else {
          state.translation = result;
          state.translationVisible = true;
        }
        setNotice(
          result.from_cache ? '已读取缓存译文。' : '后台翻译已完成并保存。',
          'success',
        );
      }
    } else if (translationJobIsActive(job)) {
      state.translationPolling = true;
      state.translationResultMissing = false;
      setNotice(
        job.status === 'queued'
          ? '翻译任务已进入后台队列。'
          : '正在后台翻译，可切换页面。',
        'info',
      );
    } else if (job.status === 'failed') {
      state.translationPolling = false;
      state.translationResultMissing = false;
      setNotice(job.error_message || '翻译失败，可重试。', 'error');
    } else if (job.status === 'cancelled') {
      state.translationPolling = false;
      state.translationResultMissing = false;
      setNotice('翻译任务已取消。', 'info');
    }
    return true;
  }

  async function readTranslationResult(job, paperId, context, token) {
    if (job.translated_text) return job;
    if (!job.job_id) throw new Error('翻译任务缺少结果引用');
    let lastError = null;
    for (let attempt = 0; attempt < 3; attempt += 1) {
      try {
        const result = await apiWithTimeout(
          `${API_ROOT}/translation-jobs/${encodeURIComponent(job.job_id)}/result`,
          {},
          20_000,
        );
        if (token !== translationPollGeneration) return null;
        return result;
      } catch (error) {
        lastError = error;
        if (attempt < 2) {
          await new Promise((resolve) => {
            global.setTimeout(resolve, 500 * (attempt + 1));
          });
        }
      }
    }
    throw lastError || new Error('无法读取完整译文');
  }

  function scheduleTranslationPoll(
    jobId,
    paperId,
    context,
    token,
    startedAt,
    pollIndex,
    networkFailures,
  ) {
    if (token !== translationPollGeneration || !mounted) return;
    translationPollTimer = global.setTimeout(
      () => pollTranslationTask(
        jobId,
        paperId,
        context,
        token,
        startedAt,
        pollIndex,
        networkFailures,
      ),
      translationDelay(pollIndex),
    );
  }

  async function pollTranslationTask(
    jobId,
    paperId,
    context,
    token,
    startedAt,
    pollIndex = 0,
    networkFailures = 0,
  ) {
    if (token !== translationPollGeneration || !mounted) return;
    if (Date.now() - startedAt > TRANSLATION_MAX_WAIT_MS) {
      state.translationPolling = false;
      state.translationConnectionIssue = true;
      setNotice(
        '当前页面等待已达上限；后台任务仍保留，重新进入论文或点击继续查询即可恢复。',
        'error',
      );
      paint();
      return;
    }
    let job;
    try {
      job = await apiWithTimeout(
        `${API_ROOT}/translation-jobs/${encodeURIComponent(jobId)}`,
        {},
        12_000,
      );
    } catch (error) {
      if (token !== translationPollGeneration) return;
      const failures = networkFailures + 1;
      if (failures > TRANSLATION_MAX_NETWORK_RETRIES) {
        state.translationPolling = false;
        state.translationConnectionIssue = true;
        setNotice(
          `网络暂时不可用，已停止自动查询。后台任务未取消：${errorMessage(error)}`,
          'error',
        );
        paint();
        return;
      }
      state.translationConnectionIssue = true;
      setNotice(`网络波动，正在第 ${failures} 次有限重试。`, 'info');
      paint();
      translationPollTimer = global.setTimeout(
        () => pollTranslationTask(
          jobId,
          paperId,
          context,
          token,
          startedAt,
          pollIndex,
          failures,
        ),
        Math.min(TRANSLATION_POLL_MAX_MS, 1000 * (2 ** failures)),
      );
      return;
    }
    if (token !== translationPollGeneration) return;
    if (!applyTranslationJob(job, paperId, context, token)) return;
    if (job.status === 'queued' || job.status === 'running') {
      paint();
      scheduleTranslationPoll(
        jobId,
        paperId,
        context,
        token,
        startedAt,
        pollIndex + 1,
        0,
      );
      return;
    }
    if (job.status === 'completed') {
      try {
        const result = await readTranslationResult(
          job,
          paperId,
          context,
          token,
        );
        if (!result || token !== translationPollGeneration) return;
        state.translationResultMissing = false;
        if (context === 'reading') {
          state.readingTranslation = result;
        } else {
          state.translation = result;
          state.translationVisible = true;
        }
        setNotice(
          result.from_cache ? '已读取缓存译文。' : '后台翻译已完成并保存。',
          'success',
        );
      } catch (error) {
        state.translationResultMissing = true;
        state.translationConnectionIssue = true;
        setNotice(
          `任务已完成，但译文读取失败：${errorMessage(error)}`,
          'error',
        );
      }
    }
    paint();
  }

  async function runTranslationJob(sourceText, paperId, context, force) {
    stopTranslationPolling();
    translationPollGeneration += 1;
    const token = translationPollGeneration;
    state.translationStarting = true;
    state.translationPolling = false;
    state.translationConnectionIssue = false;
    state.translationResultMissing = false;
    state.translationJob = {
      status: 'queued',
      percent: 0,
      paper_id: paperId,
    };
    paint();
    try {
      let job;
      try {
        job = await apiWithTimeout(`${API_ROOT}/translation-jobs`, {
          method: 'POST',
          body: JSON.stringify({
            paper_id: paperId,
            source_text: sourceText,
            scope: 'full_text',
            target_language: 'zh-CN',
            force: Boolean(force),
          }),
        }, 30_000);
      } catch (error) {
        if (![404, 405].includes(Number(error.status))) throw error;
        job = await api(LEGACY_TRANSLATE_ENDPOINT, {
          method: 'POST',
          body: JSON.stringify({
            paper_id: paperId,
            source_text: sourceText,
            scope: 'full_text',
            target_language: 'zh-CN',
            force: Boolean(force),
          }),
        });
        job.status = 'completed';
      }
      if (token !== translationPollGeneration || !mounted) return null;
      if (!applyTranslationJob(job, paperId, context, token)) return null;
      if (job.status === 'completed') {
        const result = await readTranslationResult(
          job,
          paperId,
          context,
          token,
        );
        if (!result || token !== translationPollGeneration) return null;
        state.translationResultMissing = false;
        if (context === 'reading') {
          state.readingTranslation = result;
        } else {
          state.translation = result;
          state.translationVisible = true;
        }
        setNotice(
          result.from_cache ? '已读取缓存译文。' : '后台翻译已完成并保存。',
          'success',
        );
      } else if (translationJobIsActive(job) && job.job_id) {
        scheduleTranslationPoll(
          job.job_id,
          paperId,
          context,
          token,
          Date.now(),
          1,
          0,
        );
      }
      return job;
    } catch (error) {
      if (token !== translationPollGeneration) return null;
      state.translationPolling = false;
      state.translationConnectionIssue = !error?.status;
      setNotice(errorMessage(error), 'error');
      return null;
    } finally {
      if (token === translationPollGeneration) {
        state.translationStarting = false;
        paint();
      }
    }
  }

  function startTranslationTask(sourceText, paperId, context, force) {
    if (translationStartPromise) return translationStartPromise;
    const promise = runTranslationJob(sourceText, paperId, context, force);
    translationStartPromise = promise;
    promise.finally(() => {
      if (translationStartPromise === promise) {
        translationStartPromise = null;
      }
    });
    return promise;
  }

  async function resumeTranslationTask(paperId, context) {
    if (!paperId) return;
    stopTranslationPolling();
    translationPollGeneration += 1;
    const token = translationPollGeneration;
    const saved = readTranslationReference(paperId);
    const params = new URLSearchParams({
      paper_id: paperId,
      scope: 'full_text',
      target_language: 'zh-CN',
    });
    if (saved?.job_id) params.set('job_id', saved.job_id);
    if (saved?.request_key) params.set('request_key', saved.request_key);
    try {
      const job = await apiWithTimeout(
        `${API_ROOT}/translation-jobs/resume?${params.toString()}`,
        {},
        12_000,
      );
      if (token !== translationPollGeneration || !mounted) return;
      if (!activePaperIdMatches(paperId)) return;
      if (!applyTranslationJob(job, paperId, context, token)) {
        paint();
        return;
      }
      if (job.status === 'completed') {
        try {
          const result = await readTranslationResult(
            job,
            paperId,
            context,
            token,
          );
          if (!result || token !== translationPollGeneration) return;
          state.translationResultMissing = false;
          if (context === 'reading') {
            state.readingTranslation = result;
          } else {
            state.translation = result;
            state.translationVisible = true;
          }
        } catch (error) {
          state.translationResultMissing = true;
          state.translationConnectionIssue = true;
          setNotice(`译文读取失败：${errorMessage(error)}`, 'error');
        }
      } else if (translationJobIsActive(job) && job.job_id) {
        scheduleTranslationPoll(
          job.job_id,
          paperId,
          context,
          token,
          Date.now(),
          1,
          0,
        );
      }
      paint();
    } catch (error) {
      if (token !== translationPollGeneration) return;
      setNotice(errorMessage(error), 'error');
      paint();
    }
  }

  function activePaperIdMatches(paperId) {
    if (state.mode === 'reading') {
      return state.reading?.paper_id === paperId;
    }
    return activePaper()?.paper_id === paperId;
  }

  async function retryTranslationTask() {
    if (translationStartPromise) return translationStartPromise;
    const job = state.translationJob;
    if (!job?.job_id || !job.paper_id || job.status !== 'failed') return;
    stopTranslationPolling();
    translationPollGeneration += 1;
    const token = translationPollGeneration;
    const promise = (async () => {
      try {
        const retried = await apiWithTimeout(
          `${API_ROOT}/translation-jobs/${encodeURIComponent(job.job_id)}/retry`,
          { method: 'POST' },
          15_000,
        );
        if (token !== translationPollGeneration || !mounted) return null;
        applyTranslationJob(
          retried,
          job.paper_id,
          state.translationJobContext,
          token,
        );
        if (translationJobIsActive(retried) && retried.job_id) {
          scheduleTranslationPoll(
            retried.job_id,
            job.paper_id,
            state.translationJobContext,
            token,
            Date.now(),
            1,
            0,
          );
        }
        paint();
        return retried;
      } catch (error) {
        if (token === translationPollGeneration) {
          setNotice(errorMessage(error), 'error');
          paint();
        }
        return null;
      } finally {
        translationStartPromise = null;
      }
    })();
    translationStartPromise = promise;
    return promise;
  }

  async function cancelTranslationTask() {
    const job = state.translationJob;
    if (!job?.job_id || !translationJobIsActive(job)) return;
    const token = translationPollGeneration;
    try {
      const cancelled = await apiWithTimeout(
        `${API_ROOT}/translation-jobs/${encodeURIComponent(job.job_id)}/cancel`,
        { method: 'POST' },
        15_000,
      );
      if (token !== translationPollGeneration || !mounted) return;
      stopTranslationPolling();
      applyTranslationJob(
        cancelled,
        job.paper_id,
        state.translationJobContext,
      );
      paint();
    } catch (error) {
      setNotice(errorMessage(error), 'error');
      paint();
    }
  }

  function handleTranslationOnline() {
    const job = state.translationJob;
    if (
      !state.translationConnectionIssue
      || (
        job?.status
        && translationJobIsActive(job) === false
        && !state.translationResultMissing
      )
    ) {
      return;
    }
    const paperId = job?.paper_id
      || state.reading?.paper_id
      || state.activePaperId;
    if (paperId) {
      resumeTranslationTask(paperId, state.translationJobContext || 'reading');
    }
  }

  function handleViewportResize() {
    scheduleStructuredLayoutValidation();
    scheduleContinuousAnnotationRender();
  }

  async function translateFullText(textarea) {
    if (!textarea) return;
    const sourceText = String(textarea.value || '').trim();
    state.translationSource = textarea.value;
    if (!sourceText) {
      setNotice('请先粘贴或输入需要翻译的、已核对原文。', 'error');
      paint();
      return;
    }
    const paper = activePaper();
    if (!paper) return;
    state.translationJobContext = 'library';
    await startTranslationTask(
      sourceText,
      paper.paper_id,
      'library',
      state.translationForce,
    );
  }

  async function translateFullTextLegacy(textarea) {
    if (!textarea) return;
    const sourceText = String(textarea.value || '').trim();
    state.translationSource = textarea.value;
    if (!sourceText) {
      setNotice('请先粘贴或输入需要翻译的、已核对原文。', 'error');
      paint();
      return;
    }
    const paper = activePaper();
    if (!paper) return;
    await withBusy(async () => {
      state.translation = await api(`${API_ROOT}/translate`, {
        method: 'POST',
        body: JSON.stringify({
          paper_id: paper.paper_id,
          source_text: sourceText,
          scope: 'full_text',
          target_language: 'zh-CN',
        }),
      });
      state.translationVisible = true;
      state.lookup = null;
      setNotice(state.translation.message, 'success');
      toast('全文翻译已完成。', 'success');
    });
  }

  async function lookupSelectedWord(sourceElement) {
    if (state.lookupBusy || !sourceElement) return;
    const selection = global.getSelection();
    if (!selection || selection.rangeCount === 0) return;
    const selectedText = selection.toString().trim();
    if (!selectedText) return;
    const anchorElement = selection.anchorNode?.nodeType === 1
      ? selection.anchorNode
      : selection.anchorNode?.parentElement;
    const focusElement = selection.focusNode?.nodeType === 1
      ? selection.focusNode
      : selection.focusNode?.parentElement;
    if (
      !sourceElement.contains(anchorElement)
      || !sourceElement.contains(focusElement)
    ) {
      return;
    }
    if (selectedText.length > 2000) {
      setNotice('单次高亮最多选择 2,000 个字符，请缩短选区。', 'error');
      paint();
      return;
    }
    const paperId = sourceElement.dataset.paperId
      || activePaper()?.paper_id
      || '';
    if (!paperId) return;
    const elementText = sourceElement.tagName === 'TEXTAREA'
      ? String(sourceElement.value || '')
      : String(sourceElement.innerText || sourceElement.textContent || '');
    const paperSource = state.reading?.paper_id === paperId
      ? String(state.reading.full_text || state.reading.abstract || '')
      : elementText;
    const exactStart = paperSource.indexOf(selectedText);
    const startOffset = exactStart >= 0 ? exactStart : null;
    const endOffset = exactStart >= 0
      ? exactStart + selectedText.length
      : null;
    const normalized = elementText.replace(/\s+/g, ' ').trim();
    const normalizedSelection = selectedText.replace(/\s+/g, ' ').trim();
    const matchIndex = normalized.toLowerCase().indexOf(normalizedSelection.toLowerCase());
    const start = matchIndex >= 0 ? Math.max(0, matchIndex - 600) : 0;
    const end = matchIndex >= 0
      ? Math.min(normalized.length, matchIndex + normalizedSelection.length + 600)
      : 1200;
    const context = normalized.slice(start, end);
    const rect = selection.getRangeAt(0).getBoundingClientRect();
    const width = Math.min(360, Math.max(280, global.innerWidth - 24));
    const left = Math.max(12, Math.min(rect.left, global.innerWidth - width - 12));
    let top = rect.bottom + 10;
    if (top + 330 > global.innerHeight) {
      top = Math.max(12, rect.top - 310);
    }
    state.lookup = {
      status: 'selection',
      term: selectedText,
      paperId,
      startOffset,
      endOffset,
      position: { left, top },
      message: '已记录选区，可保存高亮或批注。',
    };
    if (
      selectedText.length > 160
      || state.capabilities.context_word_lookup?.status !== 'available'
    ) {
      state.lookup.message = selectedText.length > 160
        ? '选区较长，可保存高亮；查词请缩短到 160 个字符以内。'
        : (
          state.capabilities.context_word_lookup?.message
          || 'AI 查词未配置，仍可保存高亮和批注。'
        );
      paint();
      return;
    }
    state.lookup.status = 'loading';
    state.lookupBusy = true;
    paint();
    try {
      const result = await api(`${API_ROOT}/lookup`, {
        method: 'POST',
        body: JSON.stringify({
          paper_id: paperId,
          selected_text: selectedText,
          context,
          target_language: 'zh-CN',
        }),
      });
      state.lookup = {
        status: 'ready',
        term: selectedText,
        paperId,
        startOffset,
        endOffset,
        position: { left, top },
        result,
      };
    } catch (error) {
      state.lookup = {
        status: 'error',
        term: selectedText,
        paperId,
        startOffset,
        endOffset,
        position: { left, top },
        message: errorMessage(error),
      };
    } finally {
      state.lookupBusy = false;
      paint();
    }
  }

  function handleInput(event) {
    if (event.target.matches('[data-translation-source]')) {
      state.translationSource = event.target.value;
    }
    if (event.target.matches('[data-translation-force]')) {
      state.translationForce = Boolean(event.target.checked);
    }
  }

  async function handleAnnotationPointerDown(event) {
    const stage = event.target.closest?.('[data-pdf-annotation-stage]');
    if (!stage) return;
    state.annotationActivePage = Number(stage.dataset.annotationPage || 1);
    if (state.annotationTool === 'marker') {
      beginMarkerStroke(event, stage);
      return;
    }
    if (state.annotationTool === 'eraser') {
      const annotation = event.target.closest?.('[data-annotation-id]');
      if (annotation) {
        event.preventDefault();
        event.stopPropagation();
        try {
          await eraseAnnotationAt(annotation);
        } catch (_error) {
          // The save error is already displayed by removePdfAnnotation.
        }
      }
    }
  }

  function handleAnnotationPointerMove(event) {
    if (annotationDrawing) {
      event.preventDefault();
      moveMarkerStroke(event);
    }
  }

  function handleAnnotationPointerCancel() {
    cancelMarkerStroke();
  }

  function handleDocumentPointerMove(event) {
    if (
      !annotationDrawing
      || container?.contains(event.target)
    ) {
      return;
    }
    event.preventDefault();
    moveMarkerStroke(event);
  }

  async function handleDocumentPointerUp(event) {
    if (container?.contains(event.target) && !annotationDrawing) return;
    if (!annotationDrawing && state.annotationTool !== 'highlighter') return;
    try {
      await handlePointerUp(event);
    } catch (_error) {
      // The visible notice is handled by the annotation operation.
    }
  }

  function handleDocumentPointerCancel() {
    if (annotationDrawing) cancelMarkerStroke();
  }

  async function handleLostPointerCapture(event) {
    if (
      !annotationDrawing
      || event.pointerId !== annotationDrawing.pointerId
    ) {
      return;
    }
    try {
      await finishMarkerStroke(event);
    } catch (_error) {
      // Saving errors are already surfaced by createPdfAnnotation.
    }
  }

  async function handlePointerUp(event) {
    if (annotationDrawing) {
      try {
        await finishMarkerStroke(event);
      } catch (_error) {
        // The save error is already displayed by createPdfAnnotation.
      }
      return;
    }
    if (state.annotationTool === 'highlighter') {
      await createHighlightFromSelection();
      return;
    }
    const translatable = event.target.closest('[data-literature-translatable]');
    if (!translatable) return;
    global.setTimeout(() => lookupSelectedWord(translatable), 0);
  }

  function handleReadingScroll(event) {
    const target = event.target;
    if (!target.matches?.('.literature-reading-body')) return;
    const maxScroll = Math.max(
      1,
      target.scrollHeight - target.clientHeight,
    );
    const progress = Math.min(100, Math.max(0, target.scrollTop / maxScroll * 100));
    const bar = container?.querySelector('.literature-reading-progress');
    if (bar) bar.style.setProperty('--reading-progress', `${progress}%`);
  }

  function handlePdfScroll() {
    if (state.mode !== 'reading') return;
    const stages = [
      ...(container?.querySelectorAll('[data-pdf-annotation-stage]') || []),
    ];
    if (!stages.length) return;
    const targetY = Math.min(global.innerHeight * 0.38, 340);
    let active = stages[0];
    for (const stage of stages) {
      if (stage.getBoundingClientRect().top <= targetY) active = stage;
    }
    const pageNumber = Number(active.dataset.annotationPage || 1);
    if (state.annotationActivePage === pageNumber) return;
    state.annotationActivePage = pageNumber;
    const meta = container?.querySelector('.literature-annotation-meta > span');
    if (meta) {
      meta.textContent = `第 ${pageNumber} 页 · ${annotationsForPage(pageNumber).length} 条批注`;
    }
    const clearButton = container?.querySelector('[data-annotation-clear-page]');
    if (clearButton) {
      clearButton.disabled = annotationsForPage(pageNumber).length === 0;
    }
    const previousButton = container?.querySelector('[data-pdf-page-prev]');
    const nextButton = container?.querySelector('[data-pdf-page-next]');
    if (previousButton) previousButton.disabled = pageNumber <= 1;
    if (nextButton) {
      nextButton.disabled = pageNumber >= Number(
        state.readingDocument?.layout?.page_count || pageNumber
      );
    }
  }

  function handleKeydown(event) {
    const tagName = event.target?.tagName?.toLowerCase();
    const editing = ['input', 'textarea', 'select'].includes(tagName)
      || event.target?.isContentEditable;
    if (
      !editing
      && state.mode === 'reading'
      && (event.ctrlKey || event.metaKey)
      && event.key.toLowerCase() === 'z'
    ) {
      event.preventDefault();
      if (event.shiftKey) redoPdfAnnotation();
      else undoPdfAnnotation();
      return;
    }
    if (event.key === 'Escape') {
      if (state.selectedImage) {
        state.selectedImage = null;
        paint();
        return;
      }
      if (state.lookup) {
        state.lookup = null;
        paint();
        return;
      }
      if (state.notice) {
        state.notice = null;
        paint();
      }
      return;
    }
    if (editing || event.metaKey || event.ctrlKey || event.altKey) return;
    if (event.key === '/') {
      const search = container?.querySelector('[data-literature-search] input[name="q"]');
      if (search) {
        event.preventDefault();
        search.focus();
        search.select();
      }
      return;
    }
    if (event.key.toLowerCase() === 'f' && state.mode === 'reading') {
      event.preventDefault();
      state.immersive = !state.immersive;
      paint();
    }
  }

  function readFileAsBase64(file) {
    return new Promise((resolve, reject) => {
      const reader = new global.FileReader();
      reader.onload = () => {
        const result = String(reader.result || '');
        resolve(result.includes(',') ? result.split(',', 2)[1] : result);
      };
      reader.onerror = () => reject(new Error('无法读取本地论文文件'));
      reader.readAsDataURL(file);
    });
  }

  function splitMetadataList(value) {
    return String(value || '')
      .split(/[,，;；]/)
      .map((item) => item.trim())
      .filter(Boolean);
  }

  async function importLocalPaper(form) {
    const formData = new FormData(form);
    const file = form.querySelector('[type="file"]')?.files?.[0];
    if (!file) {
      setNotice('请选择一个本地论文文件。', 'error');
      paint();
      return;
    }
    if (file.size > 20 * 1024 * 1024) {
      setNotice('论文文件不能超过 20 MB。', 'error');
      paint();
      return;
    }
    await withBusy(async () => {
      const contentBase64 = await readFileAsBase64(file);
      const yearValue = String(formData.get('year') || '').trim();
      const result = await api(`${API_ROOT}/papers/import`, {
        method: 'POST',
        body: JSON.stringify({
          filename: file.name,
          content_base64: contentBase64,
          title: String(formData.get('title') || '').trim(),
          authors: splitMetadataList(formData.get('authors')),
          year: yearValue ? Number(yearValue) : null,
          venue: String(formData.get('venue') || '').trim(),
          tags: splitMetadataList(formData.get('tags')),
          domain: String(formData.get('domain') || '').trim(),
          extension: String(formData.get('extension') || '').trim(),
          source_url: String(formData.get('source_url') || '').trim(),
        }),
      });
      setNotice(result.message, result.duplicate ? 'info' : 'success');
      toast(result.message, result.duplicate ? 'info' : 'success');
      emit('literature.paper.imported', {
        paper_id: result.paper.paper_id,
        duplicate: Boolean(result.duplicate),
      });
      await loadBootstrap();
      state.activePaperId = result.paper.paper_id;
      await openReading(result.paper.paper_id);
    });
  }

  async function refreshRelated() {
    const paper = state.reading;
    if (!paper || state.readingLoading) return;
    state.readingLoading = true;
    paint();
    try {
      state.readingRelated = await api(
        `${API_ROOT}/papers/${encodeURIComponent(paper.paper_id)}/related?limit=5`,
      );
    } catch (error) {
      setNotice(errorMessage(error), 'error');
    } finally {
      state.readingLoading = false;
      paint();
      restoreReadingPosition(
        state.reading?.reading_progress?.position_percent,
      );
    }
  }

  async function retryDocumentOcr() {
    const paper = state.reading;
    if (!paper) return;
    await withBusy(async () => {
      const result = await api(
        `${API_ROOT}/papers/${encodeURIComponent(paper.paper_id)}/ocr/retry`,
        {
          method: 'POST',
          body: JSON.stringify({ page_numbers: [] }),
        },
      );
      state.readingDocument = await api(
        `${API_ROOT}/papers/${encodeURIComponent(paper.paper_id)}/document`,
      );
      state.readingAnalysis = null;
      setNotice(result.message, result.ocr?.available ? 'success' : 'error');
    });
  }

  async function reparseDocumentPage(pageNumber) {
    const paper = state.reading;
    if (!paper || !pageNumber) return;
    await withBusy(async () => {
      const result = await api(
        `${API_ROOT}/papers/${encodeURIComponent(paper.paper_id)}/pages/${Number(pageNumber)}/reparse`,
        {
          method: 'POST',
          body: JSON.stringify({ bbox: null }),
        },
      );
      state.readingDocument = await api(
        `${API_ROOT}/papers/${encodeURIComponent(paper.paper_id)}/document`,
      );
      state.readingAnalysis = null;
      setNotice(
        `第 ${pageNumber} 页已重新解析，质量状态：${result.quality?.status || 'unknown'}。`,
        result.quality?.status === 'good' ? 'success' : 'info',
      );
    });
  }

  async function generatePaperAnalysis() {
    const paper = state.reading;
    if (!paper) return;
    await withBusy(async () => {
      state.readingAnalysis = await api(
        `${API_ROOT}/papers/${encodeURIComponent(paper.paper_id)}/analysis`,
        {
          method: 'POST',
          body: JSON.stringify({ force: true }),
        },
      );
      setNotice('论文总结已生成；所有已报告维度均已通过原文引文校验。', 'success');
    });
  }

  async function analyzeDocumentImages() {
    const paper = state.reading;
    if (!paper) return;
    await withBusy(async () => {
      const result = await api(
        `${API_ROOT}/papers/${encodeURIComponent(paper.paper_id)}/images/analyze`,
        { method: 'POST' },
      );
      setNotice(result.message || '图片视觉分析已排队。', 'info');
      startImageAnalysisPolling(paper.paper_id);
    });
  }

  async function analyzeSingleDocumentImage(imageId) {
    const paper = state.reading;
    if (!paper || !imageId) return;
    await withBusy(async () => {
      const result = await api(
        `${API_ROOT}/papers/${encodeURIComponent(paper.paper_id)}/images/${encodeURIComponent(imageId)}/analyze`,
        {
          method: 'POST',
          body: JSON.stringify({ force: true }),
        },
      );
      setNotice(result.message || '该图片已重新排队分析。', 'info');
      startImageAnalysisPolling(paper.paper_id);
    });
  }

  function startImageAnalysisPolling(paperId) {
    stopImageAnalysisPolling();
    const token = imageAnalysisGeneration;
    state.imageAnalysisPolling = true;
    const startedAt = Date.now();
    const poll = async () => {
      if (token !== imageAnalysisGeneration || !mounted) return;
      if (Date.now() - startedAt > 10 * 60 * 1000) {
        state.imageAnalysisPolling = false;
        setNotice('图片分析仍在后台执行，重新进入论文可继续查看结果。', 'info');
        paint();
        return;
      }
      try {
        const status = await apiWithTimeout(
          `${API_ROOT}/papers/${encodeURIComponent(paperId)}/images`,
          {},
          12_000,
        );
        if (token !== imageAnalysisGeneration) return;
        const active = Number(status.status_counts?.pending || 0)
          + Number(status.status_counts?.running || 0);
        if (!active) {
          const document = await api(
            `${API_ROOT}/papers/${encodeURIComponent(paperId)}/document`,
          );
          if (token !== imageAnalysisGeneration) return;
          state.readingDocument = document;
          state.readingAnalysis = null;
          if (state.selectedImage) {
            state.selectedImage = findDocumentImage(
              state.selectedImage.image_id,
            );
          }
          state.imageAnalysisPolling = false;
          const failed = Number(status.status_counts?.failed || 0);
          const completed = Number(status.status_counts?.completed || 0);
          setNotice(
            failed
              ? `图片分析完成 ${completed} 张，失败 ${failed} 张；不影响原文阅读。`
              : `图片分析已完成 ${completed} 张。`,
            failed ? 'error' : 'success',
          );
          paint();
          return;
        }
        paint();
        imageAnalysisPollTimer = global.setTimeout(poll, 2000);
      } catch (error) {
        if (token !== imageAnalysisGeneration) return;
        setNotice(`图片分析状态查询失败：${errorMessage(error)}`, 'error');
        state.imageAnalysisPolling = false;
        paint();
      }
    };
    imageAnalysisPollTimer = global.setTimeout(poll, 800);
  }

  async function resumeImageAnalysisIfNeeded(document, paperId) {
    const requested = (document?.images || []).filter(
      (image) => image.vision_requested
        && ['pending', 'running'].includes(image.vision_status)
    );
    if (!requested.length) return;
    try {
      const result = await api(
        `${API_ROOT}/papers/${encodeURIComponent(paperId)}/images/resume`,
        { method: 'POST' },
      );
      if (result.queued || result.cached) {
        startImageAnalysisPolling(paperId);
      }
    } catch (_error) {
      // Existing analysis remains optional and must not block paper reading.
    }
  }

  async function openReading(paperId) {
    if (!paperId) return;
    const enteringFromOutside = state.mode !== 'reading';
    state.mode = 'reading';
    state.activePaperId = paperId;
    if (enteringFromOutside) {
      state.immersive = false;
      state.sidebarOpen = true;
      state.annotationTool = 'select';
      cancelMarkerStroke();
    }
    if (state.reading?.paper_id !== paperId) {
      stopImageAnalysisPolling();
      state.reading = null;
      state.readingDocument = null;
      state.readingAnalysis = null;
      state.readingRelated = null;
      state.readingTranslation = null;
      state.citationGraph = null;
      state.verification = null;
      state.selectedImage = null;
      state.readerMode = 'structured';
      state.structuredView = 'flow';
      state.immersive = false;
      state.sidebarOpen = true;
      state.pdfAnnotations = [];
      state.annotationTool = 'select';
      state.annotationHistory = [];
      state.annotationFuture = [];
      annotationDrawing = null;
    }
    state.readingLoading = true;
    paint();
    try {
      const [paper, related, document, analysis, annotations] = await Promise.all([
        api(`${API_ROOT}/papers/${encodeURIComponent(paperId)}`),
        api(`${API_ROOT}/papers/${encodeURIComponent(paperId)}/related?limit=5`),
        api(`${API_ROOT}/papers/${encodeURIComponent(paperId)}/document`)
          .catch(() => null),
        api(`${API_ROOT}/papers/${encodeURIComponent(paperId)}/analysis`)
          .catch(() => null),
        api(`${API_ROOT}/papers/${encodeURIComponent(paperId)}/annotations`)
          .catch(() => ({ items: [] })),
      ]);
      state.reading = paper;
      state.readingRelated = related;
      state.readingDocument = document;
      state.readingAnalysis = analysis;
      state.pdfAnnotations = annotations?.items || [];
      resumeImageAnalysisIfNeeded(document, paperId);
      resumeTranslationTask(paperId, 'reading');
    } catch (error) {
      setNotice(errorMessage(error), 'error');
    } finally {
      state.readingLoading = false;
      paint();
    }
  }

  function annotationRequestPayload(annotation) {
    return {
      annotation_id: annotation.annotation_id,
      annotation_type: annotation.annotation_type,
      page_number: Number(annotation.page_number),
      color: annotation.color,
      stroke_width: Number(annotation.stroke_width || 2),
      rects: annotation.rects || [],
      path: annotation.path || [],
      selected_text: annotation.selected_text || '',
      coordinate_space: annotation.coordinate_space
        || activeAnnotationSpace(),
      anchor: annotation.anchor || {},
    };
  }

  function putPdfAnnotation(annotation) {
    const existingIndex = state.pdfAnnotations.findIndex(
      (item) => item.annotation_id === annotation.annotation_id
    );
    if (existingIndex >= 0) {
      state.pdfAnnotations.splice(existingIndex, 1, annotation);
    } else {
      state.pdfAnnotations.push(annotation);
    }
  }

  function recordAnnotationAction(action) {
    state.annotationHistory.push(action);
    if (state.annotationHistory.length > 100) state.annotationHistory.shift();
    state.annotationFuture = [];
  }

  async function createPdfAnnotation(annotation, { record = true } = {}) {
    const paperId = state.reading?.paper_id;
    if (!paperId) throw new Error('当前论文未打开');
    state.annotationBusy = true;
    paint();
    try {
      const created = await api(
        `${API_ROOT}/papers/${encodeURIComponent(paperId)}/annotations`,
        {
          method: 'POST',
          body: JSON.stringify(annotationRequestPayload(annotation)),
        },
      );
      putPdfAnnotation(created);
      if (record) {
        recordAnnotationAction({ kind: 'create', annotation: created });
      }
      return created;
    } catch (error) {
      setNotice(`批注保存失败：${errorMessage(error)}`, 'error');
      throw error;
    } finally {
      state.annotationBusy = false;
      paint();
    }
  }

  async function removePdfAnnotation(
    annotationId,
    { record = true } = {},
  ) {
    const paperId = state.reading?.paper_id;
    if (!paperId) throw new Error('当前论文未打开');
    const existing = state.pdfAnnotations.find(
      (item) => item.annotation_id === annotationId
    );
    if (!existing) return null;
    state.annotationBusy = true;
    paint();
    try {
      await api(
        `${API_ROOT}/papers/${encodeURIComponent(paperId)}/annotations/` +
          encodeURIComponent(annotationId),
        { method: 'DELETE' },
      );
      state.pdfAnnotations = state.pdfAnnotations.filter(
        (item) => item.annotation_id !== annotationId
      );
      if (record) {
        recordAnnotationAction({ kind: 'delete', annotation: existing });
      }
      return existing;
    } catch (error) {
      setNotice(`批注删除失败：${errorMessage(error)}`, 'error');
      throw error;
    } finally {
      state.annotationBusy = false;
      paint();
    }
  }

  async function undoPdfAnnotation() {
    if (state.annotationBusy || !state.annotationHistory.length) return;
    const action = state.annotationHistory.pop();
    try {
      if (action.kind === 'create') {
        await removePdfAnnotation(
          action.annotation.annotation_id,
          { record: false },
        );
      } else if (action.kind === 'delete') {
        await createPdfAnnotation(
          action.annotation,
          { record: false },
        );
      } else if (action.kind === 'clear') {
        for (const annotation of action.annotations) {
          await createPdfAnnotation(annotation, { record: false });
        }
      }
      state.annotationFuture.push(action);
      setNotice('已撤销上一步 PDF 批注操作。', 'success');
      paint();
    } catch (_error) {
      state.annotationHistory.push(action);
      paint();
    }
  }

  async function redoPdfAnnotation() {
    if (state.annotationBusy || !state.annotationFuture.length) return;
    const action = state.annotationFuture.pop();
    try {
      if (action.kind === 'create') {
        await createPdfAnnotation(
          action.annotation,
          { record: false },
        );
      } else if (action.kind === 'delete') {
        await removePdfAnnotation(
          action.annotation.annotation_id,
          { record: false },
        );
      } else if (action.kind === 'clear') {
        const paperId = state.reading?.paper_id;
        await api(
          `${API_ROOT}/papers/${encodeURIComponent(paperId)}/annotations` +
            `?page_number=${Number(action.page_number)}`,
          { method: 'DELETE' },
        );
        state.pdfAnnotations = state.pdfAnnotations.filter(
          (item) => Number(item.page_number) !== Number(action.page_number)
        );
      }
      state.annotationHistory.push(action);
      setNotice('已重做 PDF 批注操作。', 'success');
      paint();
    } catch (_error) {
      state.annotationFuture.push(action);
      paint();
    }
  }

  async function clearActivePageAnnotations() {
    if (state.annotationBusy) return;
    const pageNumber = Number(state.annotationActivePage || 1);
    const paperId = state.reading?.paper_id;
    const pageAnnotations = annotationsForPage(pageNumber);
    if (!paperId || !pageAnnotations.length) return;
    if (!global.confirm(`清除第 ${pageNumber} 页的全部 PDF 批注？`)) return;
    state.annotationBusy = true;
    paint();
    try {
      await api(
        `${API_ROOT}/papers/${encodeURIComponent(paperId)}/annotations` +
          `?page_number=${pageNumber}`,
        { method: 'DELETE' },
      );
      state.pdfAnnotations = state.pdfAnnotations.filter(
        (item) => Number(item.page_number) !== pageNumber
      );
      recordAnnotationAction({
        kind: 'clear',
        page_number: pageNumber,
        annotations: pageAnnotations,
      });
      setNotice(`已清除第 ${pageNumber} 页的 ${pageAnnotations.length} 条批注。`, 'success');
    } catch (error) {
      setNotice(`清除批注失败：${errorMessage(error)}`, 'error');
    } finally {
      state.annotationBusy = false;
      paint();
    }
  }

  function annotationPointFromEvent(event, stage) {
    const rect = stage.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) {
      return { x: 0, y: 0 };
    }
    return {
      x: Math.max(0, Math.min(1, (event.clientX - rect.left) / rect.width)),
      y: Math.max(0, Math.min(1, (event.clientY - rect.top) / rect.height)),
    };
  }

  function cancelMarkerStroke() {
    if (!annotationDrawing) return;
    const drawing = annotationDrawing;
    annotationDrawing = null;
    drawing.draft?.remove();
    if (drawing.pointerId != null) {
      try {
        drawing.stage.releasePointerCapture?.(drawing.pointerId);
      } catch (_error) {
        // Pointer capture may already be released by the browser.
      }
    }
  }

  function beginMarkerStroke(event, stage) {
    if (event.button !== undefined && event.button !== 0) return;
    if (event.isPrimary === false) return;
    event.preventDefault();
    const pageNumber = Number(stage.dataset.annotationPage || 1);
    const svg = stage.querySelector('[data-annotation-layer]');
    if (!svg) return;
    const draft = global.document.createElementNS(
      'http://www.w3.org/2000/svg',
      'path',
    );
    draft.setAttribute('class', `literature-annotation-marker is-drawing is-${state.markerColor}`);
    draft.setAttribute('stroke', annotationColorHex(state.markerColor));
    draft.setAttribute('stroke-width', String(state.markerWidth));
    draft.setAttribute('fill', 'none');
    draft.setAttribute('stroke-linecap', 'round');
    draft.setAttribute('stroke-linejoin', 'round');
    svg.appendChild(draft);
    annotationDrawing = {
      stage,
      svg,
      draft,
      pageNumber,
      pointerId: event.pointerId,
      points: [annotationPointFromEvent(event, stage)],
    };
    state.annotationActivePage = pageNumber;
    try {
      stage.setPointerCapture?.(event.pointerId);
    } catch (_error) {
      // Document-level fallback below still finishes the stroke safely.
    }
  }

  function continuousMarkerAnchor(stage, firstPoint) {
    if (stage.dataset.annotationSpace !== 'continuous_flow') return {};
    const stageRect = stage.getBoundingClientRect();
    if (!stageRect.width || !stageRect.height) return {};
    const y = stageRect.top + firstPoint.y * stageRect.height;
    const blocks = [
      ...stage.querySelectorAll('[data-continuous-block-id]'),
    ].map((element) => {
      const rect = element.getBoundingClientRect();
      return {
        id: element.dataset.continuousBlockId,
        top: rect.top,
        bottom: rect.bottom,
        left: rect.left,
        width: rect.width,
        height: rect.height,
      };
    });
    if (!blocks.length) return {};
    const containing = blocks.find(
      (block) => block.top <= y && y <= block.bottom
    );
    const selected = containing || blocks.reduce((closest, block) => (
      Math.abs(block.top - y) < Math.abs(closest.top - y) ? block : closest
    ), blocks[0]);
    return {
      version: 1,
      space: 'continuous_flow',
      block_id: selected.id,
      offset_ratio: selected.height
        ? Math.max(0, Math.min(1, (y - selected.top) / selected.height))
        : 0,
      x_ratio: selected.width
        ? Math.max(
          0,
          Math.min(
            1,
            (
              stageRect.left
              + firstPoint.x * stageRect.width
              - selected.left
            ) / selected.width,
          ),
        )
        : 0,
      block_width: Math.round(selected.width),
      block_height: Math.round(selected.height),
      canvas: {
        width: Math.round(stageRect.width),
        height: Math.round(stageRect.height),
      },
    };
  }

  function moveMarkerStroke(event) {
    if (!annotationDrawing) return;
    const point = annotationPointFromEvent(
      event,
      annotationDrawing.stage,
    );
    const previous = annotationDrawing.points.at(-1);
    if (
      previous
      && Math.hypot(point.x - previous.x, point.y - previous.y) < 0.0015
    ) {
      return;
    }
    annotationDrawing.points.push(point);
    annotationDrawing.draft.setAttribute(
      'd',
      normalizedMarkerPath(annotationDrawing.points),
    );
  }

  async function finishMarkerStroke(event) {
    if (!annotationDrawing) return;
    const drawing = annotationDrawing;
    annotationDrawing = null;
    try {
      drawing.stage.releasePointerCapture?.(
        drawing.pointerId ?? event.pointerId
      );
    } catch (_error) {
      // Pointer capture may already be released.
    }
    drawing.draft.remove();
    if (drawing.points.length < 2) return;
    await createPdfAnnotation({
      annotation_id: `pdfann-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`,
      annotation_type: 'marker',
      page_number: drawing.pageNumber,
      color: state.markerColor,
      stroke_width: Number(state.markerWidth),
      rects: [],
      path: drawing.points,
      selected_text: '',
      coordinate_space: drawing.stage.dataset.annotationSpace
        || activeAnnotationSpace(),
      anchor: continuousMarkerAnchor(
        drawing.stage,
        drawing.points[0],
      ),
    });
  }

  function stageForSelectionRect(rect) {
    const x = Math.max(0, Math.min(global.innerWidth - 1, rect.left + rect.width / 2));
    const y = Math.max(0, Math.min(global.innerHeight - 1, rect.top + rect.height / 2));
    return global.document.elementFromPoint(x, y)?.closest?.(
      '[data-pdf-annotation-stage]'
    ) || null;
  }

  function textOffsetWithin(root, container, offset) {
    if (!root.contains(container)) return null;
    const range = global.document.createRange();
    range.selectNodeContents(root);
    range.setEnd(container, offset);
    return range.toString().length;
  }

  function selectionAnchorsForStage(stage, selectionRange) {
    if (stage.dataset.annotationSpace !== 'continuous_flow') return [];
    const anchors = [];
    const startToStart = global.Range?.START_TO_START ?? 0;
    const endToEnd = global.Range?.END_TO_END ?? 2;
    stage.querySelectorAll('[data-continuous-block-id]').forEach((wrapper) => {
      const textRoot = wrapper.matches('.literature-continuous-text-fragment')
        ? wrapper
        : wrapper.querySelector(
          '.literature-document-text p, .literature-document-text h4'
        );
      if (!textRoot || !selectionRange.intersectsNode(textRoot)) return;
      const blockRange = global.document.createRange();
      blockRange.selectNodeContents(textRoot);
      let start = 0;
      let end = textRoot.textContent.length;
      if (selectionRange.compareBoundaryPoints(startToStart, blockRange) > 0) {
        const value = textOffsetWithin(
          textRoot,
          selectionRange.startContainer,
          selectionRange.startOffset,
        );
        if (value !== null) start = value;
      }
      if (selectionRange.compareBoundaryPoints(endToEnd, blockRange) < 0) {
        const value = textOffsetWithin(
          textRoot,
          selectionRange.endContainer,
          selectionRange.endOffset,
        );
        if (value !== null) end = value;
      }
      start = Math.max(0, Math.min(start, textRoot.textContent.length));
      end = Math.max(start, Math.min(end, textRoot.textContent.length));
      if (end <= start) return;
      anchors.push({
        block_id: wrapper.dataset.continuousBlockId,
        start,
        end,
        text: textRoot.textContent.slice(start, end).slice(0, 500),
      });
    });
    return anchors;
  }

  async function createHighlightFromSelection() {
    const selection = global.getSelection();
    if (!selection || selection.rangeCount === 0 || selection.isCollapsed) {
      return;
    }
    const selectedText = selection.toString().trim();
    if (!selectedText) return;
    const range = selection.getRangeAt(0);
    if (!container.contains(range.commonAncestorContainer.nodeType === 1
      ? range.commonAncestorContainer
      : range.commonAncestorContainer.parentElement)) {
      return;
    }
    const grouped = new Map();
    const anchorGroups = new Map();
    for (const stage of container.querySelectorAll('[data-pdf-annotation-stage]')) {
      if (!range.intersectsNode(stage)) continue;
      const anchors = selectionAnchorsForStage(stage, range);
      if (!anchors.length) continue;
      anchorGroups.set(
        Number(stage.dataset.annotationPage || 1),
        anchors,
      );
    }
    for (const rect of range.getClientRects()) {
      if (rect.width < 2 || rect.height < 2) continue;
      const stage = stageForSelectionRect(rect);
      if (!stage) continue;
      const stageRect = stage.getBoundingClientRect();
      const left = Math.max(rect.left, stageRect.left);
      const top = Math.max(rect.top, stageRect.top);
      const right = Math.min(rect.right, stageRect.right);
      const bottom = Math.min(rect.bottom, stageRect.bottom);
      if (right - left < 2 || bottom - top < 2) continue;
      const pageNumber = Number(stage.dataset.annotationPage || 1);
      if (!grouped.has(pageNumber)) grouped.set(pageNumber, []);
      grouped.get(pageNumber).push({
        x: Math.max(0, (left - stageRect.left) / stageRect.width),
        y: Math.max(0, (top - stageRect.top) / stageRect.height),
        width: Math.max(0, (right - left) / stageRect.width),
        height: Math.max(0, (bottom - top) / stageRect.height),
      });
    }
    selection.removeAllRanges();
    if (!grouped.size) return;
    try {
      for (const [pageNumber, rects] of grouped.entries()) {
        await createPdfAnnotation({
          annotation_id: `pdfann-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`,
          annotation_type: 'highlight',
          page_number: pageNumber,
          color: state.highlightColor,
          stroke_width: 2,
          rects,
          path: [],
          selected_text: selectedText.slice(0, 5000),
          coordinate_space: activeAnnotationSpace(),
          anchor: anchorGroups.has(pageNumber)
            ? {
              version: 1,
              space: 'continuous_flow',
              blocks: anchorGroups.get(pageNumber),
            }
            : {},
        });
      }
      state.annotationActivePage = [...grouped.keys()][0];
      setNotice('荧光标记已保存。', 'success');
      paint();
    } catch (_error) {
      // Error notice is set by createPdfAnnotation.
    }
  }

  async function eraseAnnotationAt(target) {
    const annotation = target.closest?.('[data-annotation-id]');
    if (!annotation || state.annotationBusy) return;
    await removePdfAnnotation(annotation.dataset.annotationId);
  }

  function jumpToPdfAnnotation(pageNumber, annotationId) {
    state.annotationActivePage = Number(pageNumber || 1);
    paint();
    global.setTimeout(() => {
      const target = container?.querySelector(
        `[data-pdf-annotation-stage][data-annotation-page="${Number(pageNumber)}"]`
      ) || container?.querySelector(`[data-page="${Number(pageNumber)}"]`);
      target?.scrollIntoView({ behavior: 'smooth', block: 'start' });
      if (!annotationId) return;
      const marks = container?.querySelectorAll(
        `[data-annotation-id="${global.CSS?.escape
          ? global.CSS.escape(annotationId)
          : annotationId}"]`
      ) || [];
      marks.forEach((mark) => mark.classList.add('is-annotation-focus'));
      global.setTimeout(() => {
        marks.forEach((mark) => mark.classList.remove('is-annotation-focus'));
      }, 1800);
    }, 0);
  }

  async function exportPdfAnnotationData() {
    const paperId = state.reading?.paper_id;
    if (!paperId) return;
    try {
      const payload = await api(
        `${API_ROOT}/papers/${encodeURIComponent(paperId)}/annotations/export`,
      );
      downloadText(
        JSON.stringify(payload, null, 2),
        `studyforge-pdf-annotations-${paperId}.json`,
        'application/json;charset=utf-8',
      );
      setNotice('PDF 批注清单已导出。', 'success');
    } catch (error) {
      setNotice(`批注导出失败：${errorMessage(error)}`, 'error');
      paint();
    }
  }

  async function exportAnnotatedPdf() {
    const paperId = state.reading?.paper_id;
    if (!paperId) return;
    try {
      const response = await fetch(
        `${API_ROOT}/papers/${encodeURIComponent(paperId)}/annotations/export.pdf`,
        { credentials: 'same-origin' },
      );
      if (!response.ok) {
        let message = `导出失败 (${response.status})`;
        try {
          const body = await response.json();
          message = body.detail?.message || body.message || message;
        } catch (_error) {
          // Keep HTTP status when response is not JSON.
        }
        throw new Error(message);
      }
      const blob = await response.blob();
      const url = global.URL.createObjectURL(blob);
      const anchor = global.document.createElement('a');
      anchor.href = url;
      anchor.download = `${paperId}-annotated.pdf`;
      anchor.click();
      global.URL.revokeObjectURL(url);
      const excluded = state.pdfAnnotations.filter(
        (item) => String(item.coordinate_space || 'pdf_page') !== 'pdf_page'
      ).length;
      setNotice(
        excluded
          ? `已生成 PDF 副本；${excluded} 条连续阅读批注保留在 JSON 中，未套用到原 PDF 坐标。`
          : '已生成新的带批注 PDF 副本，原始 PDF 未修改。',
        'success',
      );
      paint();
    } catch (error) {
      setNotice(`带批注 PDF 导出失败：${errorMessage(error)}`, 'error');
      paint();
    }
  }

  function currentReadingTranslationSource(paper) {
    const pages = state.readingDocument?.layout?.pages || [];
    const structuredText = pages
      .map((page) => String(page.text || '').trim())
      .filter(Boolean)
      .join('\n\n')
      .trim();
    return structuredText
      || String(paper.full_text || paper.abstract || '').trim();
  }

  async function translateReading(paperId) {
    if (state.translationPolling) return;
    const paper = state.reading?.paper_id === paperId
      ? state.reading
      : await api(`${API_ROOT}/papers/${encodeURIComponent(paperId)}`);
    const sourceText = currentReadingTranslationSource(paper);
    if (!sourceText) {
      setNotice('这篇论文还没有可翻译的正文。', 'error');
      paint();
      return;
    }
    if (sourceText.length > 120000) {
      setNotice('正文超过单次全文翻译上限 120,000 字符，请按章节分段翻译。', 'error');
      paint();
      return;
    }
    state.translationJobContext = 'reading';
    await startTranslationTask(
      sourceText,
      paperId,
      'reading',
      state.translationForce,
    );
  }

  async function translateReadingLegacy(paperId) {
    if (state.busy) return;
    const paper = state.reading?.paper_id === paperId
      ? state.reading
      : await api(`${API_ROOT}/papers/${encodeURIComponent(paperId)}`);
    const sourceText = String(paper.full_text || paper.abstract || '').trim();
    if (!sourceText) {
      setNotice('这篇论文还没有可翻译的正文。', 'error');
      paint();
      return;
    }
    if (sourceText.length > 120000) {
      setNotice(
        '正文超过单次全文翻译上限 120,000 字符，请在文末按章节分段翻译。',
        'error',
      );
      paint();
      return;
    }
    state.busy = true;
    try {
      state.readingTranslation = await api(`${API_ROOT}/translate`, {
        method: 'POST',
        body: JSON.stringify({
          paper_id: paperId,
          source_text: sourceText,
          scope: 'full_text',
          target_language: 'zh-CN',
        }),
      });
      setNotice(
        state.readingTranslation.from_cache
          ? '已读取这篇论文的缓存译文。'
          : '论文全文翻译已完成。',
        'success',
      );
    } catch (error) {
      setNotice(errorMessage(error), 'error');
    } finally {
      state.busy = false;
      paint();
    }
  }

  async function loadReview() {
    await withBusy(async () => {
      const [matrix, health] = await Promise.all([
        api(`${API_ROOT}/review`, { method: 'POST' }),
        api(`${API_ROOT}/data-health`),
      ]);
      state.matrix = matrix;
      state.dataHealth = health;
      setNotice(null);
    });
  }

  async function changeMode(mode) {
    if (state.mode === 'reading' && mode !== 'reading') {
      state.immersive = false;
      state.sidebarOpen = true;
      state.annotationTool = 'select';
      cancelMarkerStroke();
    }
    state.mode = ['explore', 'reading', 'library', 'review'].includes(mode)
      ? mode
      : 'explore';
    state.notice = null;
    state.lookup = null;
    if (state.mode === 'review') {
      paint();
      await loadReview();
    } else if (state.mode === 'reading' && state.activePaperId) {
      await openReading(state.activePaperId);
    } else {
      paint();
    }
  }

  function activatePdfAnnotationTool(tool) {
    if (!['select', 'highlighter', 'marker', 'eraser'].includes(tool)) {
      return;
    }
    cancelMarkerStroke();
    state.annotationTool = tool;
    state.lookup = null;
    if (tool !== 'select' && hasAnnotatablePdf()) {
      state.selectedImage = null;
    }
    paint();
    if (tool !== 'select') {
      const pageNumber = Number(state.annotationActivePage || 1);
      global.setTimeout(() => {
        container
          ?.querySelector(
            `[data-pdf-annotation-stage][data-annotation-page="${pageNumber}"]`
          )
          ?.scrollIntoView({ behavior: 'smooth', block: 'start' });
      }, 0);
    }
  }

  async function handleClick(event) {
    if (event.target.closest('[data-open-model-settings]')) {
      if (typeof core()?.openModelSettings === 'function') {
        try {
          await core().openModelSettings();
        } catch (error) {
          setNotice(`无法打开模型设置：${errorMessage(error)}`, 'error');
        }
      }
      return;
    }
    const assistButton = event.target.closest('[data-reading-assist]');
    if (assistButton) {
      state.readingAssistPanel = assistButton.dataset.readingAssist;
      state.sidebarOpen = true;
      paint();
      global.setTimeout(() => {
        container
          ?.querySelector('.literature-reading-sidebar')
          ?.scrollIntoView({ behavior: 'smooth', block: 'start' });
      }, 0);
      return;
    }
    const analysisTabButton = event.target.closest('[data-analysis-tab]');
    if (analysisTabButton) {
      state.analysisTab = analysisTabButton.dataset.analysisTab;
      paint();
      return;
    }
    const copyAnalysisButton = event.target.closest('[data-copy-analysis]');
    if (copyAnalysisButton) {
      const content = container?.querySelector(
        `#analysis-content-${copyAnalysisButton.dataset.copyAnalysis}`
      );
      const text = content?.innerText?.trim() || '';
      if (text && global.navigator?.clipboard?.writeText) {
        await global.navigator.clipboard.writeText(text);
        setNotice('AI 分析内容已复制。', 'success');
      } else {
        setNotice('当前浏览器无法访问剪贴板。', 'error');
      }
      paint();
      return;
    }
    const regenerateAnalysis = event.target.closest(
      '[data-regenerate-analysis]'
    );
    if (regenerateAnalysis) {
      if (regenerateAnalysis.dataset.regenerateAnalysis === 'recommendations') {
        await refreshRelated();
      } else {
        await generatePaperAnalysis();
      }
      return;
    }
    const tocJump = event.target.closest('[data-toc-jump]');
    if (tocJump) {
      const target = container?.querySelector(
        `#${CSS.escape(tocJump.dataset.tocJump)}`
      );
      target?.scrollIntoView({ behavior: 'smooth', block: 'start' });
      if (target) {
        target.classList.add('is-toc-target');
        global.setTimeout(
          () => target.classList.remove('is-toc-target'),
          1400,
        );
      }
      return;
    }
    const annotationJumpButton = event.target.closest('[data-annotation-jump]');
    if (annotationJumpButton) {
      const targetSpace = annotationJumpButton.dataset.annotationSpace;
      if (targetSpace && targetSpace !== activeAnnotationSpace()) {
        setNotice(
          targetSpace === 'continuous_flow'
            ? '该批注属于连续阅读坐标，请切换到“连续阅读”查看。'
            : '该历史批注属于 PDF 页面坐标，请切换到“原始 PDF”或“PDF 版面辅助”查看。',
          'info',
        );
        jumpToPdfAnnotation(annotationJumpButton.dataset.annotationJump);
        return;
      }
      jumpToPdfAnnotation(
        annotationJumpButton.dataset.annotationJump,
        annotationJumpButton.dataset.annotationFocus,
      );
      return;
    }
    const annotationToolButton = event.target.closest('[data-annotation-tool]');
    if (annotationToolButton) {
      activatePdfAnnotationTool(annotationToolButton.dataset.annotationTool);
      return;
    }
    const highlightColorButton = event.target.closest('[data-highlight-color]');
    if (highlightColorButton) {
      state.highlightColor = highlightColorButton.dataset.highlightColor;
      paint();
      return;
    }
    const markerColorButton = event.target.closest('[data-marker-color]');
    if (markerColorButton) {
      state.markerColor = markerColorButton.dataset.markerColor;
      paint();
      return;
    }
    const markerWidthButton = event.target.closest('[data-marker-width]');
    if (markerWidthButton) {
      state.markerWidth = Number(markerWidthButton.dataset.markerWidth);
      paint();
      return;
    }
    if (event.target.closest('[data-annotation-undo]')) {
      await undoPdfAnnotation();
      return;
    }
    if (event.target.closest('[data-annotation-redo]')) {
      await redoPdfAnnotation();
      return;
    }
    if (event.target.closest('[data-annotation-clear-page]')) {
      await clearActivePageAnnotations();
      return;
    }
    const deletePdfAnnotationButton = event.target.closest(
      '[data-delete-pdf-annotation]'
    );
    if (deletePdfAnnotationButton) {
      try {
        await removePdfAnnotation(
          deletePdfAnnotationButton.dataset.deletePdfAnnotation
        );
      } catch (_error) {
        // The save error is already displayed by removePdfAnnotation.
      }
      return;
    }
    if (event.target.closest('[data-export-annotations]')) {
      await exportPdfAnnotationData();
      return;
    }
    if (event.target.closest('[data-export-annotated-pdf]')) {
      await exportAnnotatedPdf();
      return;
    }
    if (event.target.closest('[data-pdf-zoom-out]')) {
      state.pdfZoom = Math.max(0.6, Number(state.pdfZoom) - 0.1);
      paint();
      return;
    }
    if (event.target.closest('[data-pdf-zoom-in]')) {
      state.pdfZoom = Math.min(2, Number(state.pdfZoom) + 0.1);
      paint();
      return;
    }
    if (event.target.closest('[data-pdf-zoom-fit]')) {
      state.pdfZoom = 1;
      paint();
      return;
    }
    if (event.target.closest('[data-pdf-page-prev]')) {
      jumpToPdfAnnotation(Math.max(1, Number(state.annotationActivePage) - 1));
      return;
    }
    if (event.target.closest('[data-pdf-page-next]')) {
      jumpToPdfAnnotation(
        Math.min(
          Number(state.readingDocument?.layout?.page_count || 1),
          Number(state.annotationActivePage) + 1
        )
      );
      return;
    }
    const structuredViewButton = event.target.closest('[data-structured-view]');
    if (structuredViewButton) {
      state.structuredView = structuredViewButton.dataset.structuredView === 'flow'
        ? 'flow'
        : 'layout';
      if (state.structuredView === 'flow') {
        state.annotationTool = 'select';
      }
      cancelMarkerStroke();
      state.selectedImage = null;
      paint();
      return;
    }
    const readerModeButton = event.target.closest('[data-reader-mode]');
    if (readerModeButton) {
      state.readerMode = readerModeButton.dataset.readerMode === 'original'
        ? 'original'
        : 'structured';
      if (state.readerMode === 'structured') {
        state.annotationTool = 'select';
        annotationDrawing = null;
      }
      state.selectedImage = null;
      paint();
      return;
    }
    const imageButton = event.target.closest('[data-open-image]');
    if (imageButton) {
      const image = findDocumentImage(imageButton.dataset.openImage);
      if (image) {
        state.selectedImage = image;
        paint();
      }
      return;
    }
    if (event.target.closest('[data-close-image]')) {
      state.selectedImage = null;
      paint();
      return;
    }
    if (event.target.matches('[data-image-modal]')) {
      state.selectedImage = null;
      paint();
      return;
    }
    const reanalyzeImageButton = event.target.closest('[data-reanalyze-image]');
    if (reanalyzeImageButton) {
      await analyzeSingleDocumentImage(reanalyzeImageButton.dataset.reanalyzeImage);
      return;
    }
    if (event.target.closest('[data-clear-search]')) {
      state.query = '';
      state.year = '';
      state.tag = '';
      state.searchSource = 'local';
      await searchPapers();
      return;
    }
    if (event.target.closest('[data-quick-import]')) {
      state.mode = 'explore';
      paint();
      const importer = container.querySelector('.literature-import-entry');
      if (importer) {
        importer.open = true;
        importer.scrollIntoView({ behavior: 'smooth', block: 'start' });
        importer.querySelector('input[type="file"]')?.focus();
      }
      return;
    }
    if (event.target.closest('[data-toggle-immersive]')) {
      state.immersive = !state.immersive;
      if (!state.immersive) state.sidebarOpen = true;
      paint();
      restoreReadingPosition(
        state.reading?.reading_progress?.position_percent,
      );
      return;
    }
    const screeningButton = event.target.closest('[data-save-screening]');
    if (screeningButton) {
      await saveScreening(screeningButton.dataset.saveScreening);
      return;
    }
    const addCollectionButton = event.target.closest('[data-add-to-collection]');
    if (addCollectionButton) {
      await addToCollection(addCollectionButton.dataset.addToCollection);
      return;
    }
    const deleteCollectionButton = event.target.closest('[data-delete-collection]');
    if (deleteCollectionButton) {
      await deleteCollection(deleteCollectionButton.dataset.deleteCollection);
      return;
    }
    const filterCollectionButton = event.target.closest('[data-filter-collection]');
    if (filterCollectionButton) {
      state.collectionFilter = (
        state.collectionFilter === filterCollectionButton.dataset.filterCollection
          ? null
          : filterCollectionButton.dataset.filterCollection
      );
      state.mode = 'library';
      paint();
      return;
    }
    if (event.target.closest('[data-export-csl]')) {
      await exportCslJson();
      return;
    }
    if (event.target.closest('[data-export-workspace]')) {
      await exportWorkspace();
      return;
    }
    if (event.target.closest('[data-generate-outline]')) {
      await generateReviewOutline();
      return;
    }
    const verifyButton = event.target.closest('[data-verify-paper]');
    if (verifyButton) {
      await verifyPaper(verifyButton.dataset.verifyPaper);
      return;
    }
    const graphDirection = event.target.closest('[data-citation-graph-direction]');
    if (graphDirection && state.reading) {
      await loadCitationGraph(
        state.reading.paper_id,
        graphDirection.dataset.citationGraphDirection,
      );
      return;
    }
    if (event.target.closest('[data-save-highlight]')) {
      await saveHighlight();
      return;
    }
    if (event.target.closest('[data-close-lookup]')) {
      state.lookup = null;
      paint();
      return;
    }
    if (event.target.closest('[data-toggle-reading-sidebar]')) {
      if (state.immersive) {
        state.immersive = false;
        state.sidebarOpen = true;
      } else {
        state.sidebarOpen = !state.sidebarOpen;
      }
      paint();
      return;
    }
    const tab = event.target.closest('[data-literature-mode]');
    if (tab) {
      await changeMode(tab.dataset.literatureMode);
      return;
    }
    const saveButton = event.target.closest('[data-save-paper]');
    if (saveButton) {
      await togglePaper(saveButton.dataset.savePaper);
      return;
    }
    const externalSaveButton = event.target.closest('[data-save-external]');
    if (externalSaveButton) {
      await saveExternalPaper(externalSaveButton.dataset.saveExternal);
      return;
    }
    const readButton = event.target.closest('[data-open-reading]');
    if (readButton) {
      await openReading(readButton.dataset.openReading);
      return;
    }
    const translationButton = event.target.closest('[data-translate-reading]');
    if (translationButton) {
      await translateReading(translationButton.dataset.translateReading);
      return;
    }
    const selectButton = event.target.closest('[data-select-paper]');
    if (selectButton) {
      if (state.activePaperId !== selectButton.dataset.selectPaper) {
        resetPaperTools();
      }
      state.activePaperId = selectButton.dataset.selectPaper;
      state.mode = 'library';
      paint();
      return;
    }
    const removeButton = event.target.closest('[data-remove-paper]');
    if (removeButton) {
      await removePaper(removeButton.dataset.removePaper);
      return;
    }
    const deleteButton = event.target.closest('[data-delete-note]');
    if (deleteButton) {
      await deleteNote(deleteButton.dataset.deleteNote);
      return;
    }
    const deleteHighlightButton = event.target.closest('[data-delete-highlight]');
    if (deleteHighlightButton) {
      await deleteHighlight(deleteHighlightButton.dataset.deleteHighlight);
      return;
    }
    if (event.target.closest('[data-save-progress]')) {
      await saveReadingProgress();
      return;
    }
    const citationButton = event.target.closest('[data-export-citation]');
    if (citationButton) {
      await exportCitation(
        citationButton.dataset.exportCitation,
        citationButton.dataset.citationFormat,
      );
      return;
    }
    if (event.target.closest('[data-translate-full]')) {
      await translateFullText(container.querySelector('[data-translation-source]'));
      return;
    }
    if (event.target.closest('[data-retry-translation]')) {
      await retryTranslationTask();
      return;
    }
    if (event.target.closest('[data-resume-translation]')) {
      const paperId = state.translationJob?.paper_id
        || state.reading?.paper_id
        || state.activePaperId;
      if (paperId) {
        await resumeTranslationTask(paperId, state.translationJobContext || 'reading');
      }
      return;
    }
    if (event.target.closest('[data-cancel-translation]')) {
      await cancelTranslationTask();
      return;
    }
    if (event.target.closest('[data-retry-ocr]')) {
      await retryDocumentOcr();
      return;
    }
    const reparsePageButton = event.target.closest('[data-reparse-page]');
    if (reparsePageButton) {
      await reparseDocumentPage(reparsePageButton.dataset.reparsePage);
      return;
    }
    if (event.target.closest('[data-generate-paper-analysis]')) {
      await generatePaperAnalysis();
      return;
    }
    if (event.target.closest('[data-analyze-images]')) {
      await analyzeDocumentImages();
      return;
    }
    if (event.target.closest('[data-toggle-translation]')) {
      state.translationVisible = !state.translationVisible;
      paint();
      return;
    }
    if (event.target.closest('[data-refresh-review]')) {
      await loadReview();
      return;
    }
    if (event.target.closest('[data-refresh-related]')) {
      await refreshRelated();
      return;
    }
    if (event.target.closest('[data-dismiss-notice]')) {
      state.notice = null;
      paint();
    }
  }

  async function handleSubmit(event) {
    if (!event.target.matches(
      '[data-literature-search], [data-note-form], [data-local-paper-import], [data-collection-form], [data-csl-import-form]',
    )) return;
    event.preventDefault();
    if (event.target.matches('[data-collection-form]')) {
      await createCollection(event.target);
      return;
    }
    if (event.target.matches('[data-csl-import-form]')) {
      await importCslJson(event.target);
      return;
    }
    if (event.target.matches('[data-local-paper-import]')) {
      await importLocalPaper(event.target);
      return;
    }
    if (event.target.matches('[data-literature-search]')) {
      const formData = new FormData(event.target);
      state.searchSource = String(formData.get('source') || 'local');
      state.query = String(formData.get('q') || '').trim();
      state.year = String(formData.get('year') || '').trim();
      state.tag = String(formData.get('tag') || '').trim();
      await searchPapers();
      return;
    }
    await saveNote(event.target);
  }

  function bindEvents() {
    if (!container || eventsBound) return;
    container.addEventListener('click', handleClick);
    container.addEventListener('submit', handleSubmit);
    container.addEventListener('input', handleInput);
    container.addEventListener('pointerdown', handleAnnotationPointerDown);
    container.addEventListener('pointermove', handleAnnotationPointerMove);
    container.addEventListener('pointercancel', handleAnnotationPointerCancel);
    container.addEventListener('pointerup', handlePointerUp);
    global.document.addEventListener('pointermove', handleDocumentPointerMove);
    global.document.addEventListener('pointerup', handleDocumentPointerUp);
    global.document.addEventListener('pointercancel', handleDocumentPointerCancel);
    global.document.addEventListener('lostpointercapture', handleLostPointerCapture);
    container.addEventListener('scroll', handleReadingScroll, true);
    global.document.addEventListener('keydown', handleKeydown);
    global.addEventListener('online', handleTranslationOnline);
    global.addEventListener('scroll', handlePdfScroll, { passive: true });
    global.addEventListener('resize', handleViewportResize, { passive: true });
    eventsBound = true;
  }

  async function mount(root) {
    const nextContainer = typeof root === 'string' ? document.querySelector(root) : root;
    if (!nextContainer) {
      throw new Error('文献 feature 缺少挂载容器');
    }
    if (container && eventsBound) {
      container.removeEventListener('click', handleClick);
      container.removeEventListener('submit', handleSubmit);
      container.removeEventListener('input', handleInput);
      container.removeEventListener('pointerdown', handleAnnotationPointerDown);
      container.removeEventListener('pointermove', handleAnnotationPointerMove);
      container.removeEventListener('pointercancel', handleAnnotationPointerCancel);
      container.removeEventListener('pointerup', handlePointerUp);
      global.document.removeEventListener('pointermove', handleDocumentPointerMove);
      global.document.removeEventListener('pointerup', handleDocumentPointerUp);
      global.document.removeEventListener('pointercancel', handleDocumentPointerCancel);
      global.document.removeEventListener('lostpointercapture', handleLostPointerCapture);
      container.removeEventListener('scroll', handleReadingScroll, true);
      global.document.removeEventListener('keydown', handleKeydown);
      global.removeEventListener('online', handleTranslationOnline);
      global.removeEventListener('scroll', handlePdfScroll);
      global.removeEventListener('resize', handleViewportResize);
      eventsBound = false;
    }
    container = nextContainer;
    mounted = true;
    state.loading = true;
    paint();
    bindEvents();
    try {
      await loadBootstrap();
    } catch (error) {
      setNotice(errorMessage(error), 'error');
    } finally {
      state.loading = false;
      paint();
    }
  }

  function unmount() {
    stopTranslationPolling();
    stopImageAnalysisPolling();
    if (container && eventsBound) {
      container.removeEventListener('click', handleClick);
      container.removeEventListener('submit', handleSubmit);
      container.removeEventListener('input', handleInput);
      container.removeEventListener('pointerdown', handleAnnotationPointerDown);
      container.removeEventListener('pointermove', handleAnnotationPointerMove);
      container.removeEventListener('pointercancel', handleAnnotationPointerCancel);
      container.removeEventListener('pointerup', handlePointerUp);
      global.document.removeEventListener('pointermove', handleDocumentPointerMove);
      global.document.removeEventListener('pointerup', handleDocumentPointerUp);
      global.document.removeEventListener('pointercancel', handleDocumentPointerCancel);
      global.document.removeEventListener('lostpointercapture', handleLostPointerCapture);
      container.removeEventListener('scroll', handleReadingScroll, true);
      global.document.removeEventListener('keydown', handleKeydown);
      global.removeEventListener('online', handleTranslationOnline);
      global.removeEventListener('scroll', handlePdfScroll);
      global.removeEventListener('resize', handleViewportResize);
    }
    eventsBound = false;
    mounted = false;
    state.loaded = false;
    state.loading = true;
    container = null;
  }

  function register() {
    return {
      id: 'literature',
      render,
      mount,
      unmount,
      openModelSettings: openLiteratureModelSettings,
      get mounted() {
        return mounted;
      },
    };
  }

  const feature = register();
  global.StudyForgeLiterature = feature;
  if (core() && typeof core().registerView === 'function') {
    core().registerView('literature', feature);
  }
})(window);
