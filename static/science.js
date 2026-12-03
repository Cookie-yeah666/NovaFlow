(function () {
  'use strict';

  const SCIENCE_API = '/api/v1/science';
  const SCIENCE_TABS = [
    ['overview', '项目总览'],
    ['data', '数据管理'],
    ['quality', '数据质量'],
    ['plan', 'AI 分析助手'],
    ['compute', '计算工作台'],
    ['figures', '科学绘图'],
    ['runs', '分析记录'],
    ['research', '研究资料'],
    ['reports', '报告与成果'],
    ['recycle', '回收站'],
  ];
  const SCIENCE_SURFACES = [
    ['catalog', '实验库'],
    ['templates', '模板中心'],
  ];
  const SCIENCE_STORAGE_KEY = 'studyforge-science-project';
  const SCIENCE_SURFACE_KEY = 'studyforge-science-surface';
  const PLANCK_WORKSHEET_KEY = 'studyforge-planck-worksheet-v1';
  let planckRowSequence = 0;

  const scienceState = {
    ready: false,
    loading: false,
    busy: '',
    error: '',
    partialWarning: '',
    surface: ['catalog', 'templates'].includes(localStorage.getItem(SCIENCE_SURFACE_KEY))
      ? localStorage.getItem(SCIENCE_SURFACE_KEY)
      : 'catalog',
    account: null,
    catalog: null,
    catalogQuery: '',
    catalogCategory: '',
    catalogLoading: false,
    selectedExperiment: null,
    textbookProjectId: '',
    textbookAsset: null,
    textbookExcerpts: null,
    textbookSummary: null,
    planckLab: {
      slug: '',
      rows: [],
      result: null,
      previewUrl: '',
      error: '',
      notice: '',
      dirty: false,
      loading: false,
    },
    templates: null,
    publicTemplates: null,
    moderationQueue: null,
    moderationStats: null,
    moderationExperiments: null,
    moderationExperimentStats: null,
    templateTab: 'public',
    selectedTemplateId: '',
    selectedTemplate: null,
    generation: null,
    generationSheetOpen: false,
    generationMode: 'free',
    generationSections: ['title', 'principle', 'result', 'discussion'],
    generationMaxTokens: 4096,
    generationTargetCharacters: 3000,
    generationUseAi: true,
    generationPollingId: '',
    projects: [],
    experimentTypes: [],
    projectId: localStorage.getItem(SCIENCE_STORAGE_KEY) || '',
    overview: null,
    tab: 'overview',
    modal: '',
    activeDatasetId: '',
    datasetDetail: null,
    preview: null,
    quality: null,
    unitsDraft: {},
    preprocessType: '',
    plan: null,
    planDrafts: {},
    planSelected: {},
    viewingProtocol: null,
    methods: [],
    methodCategories: [],
    selectedMethodId: '',
    job: null,
    profileJob: null,
    jobs: [],
    runs: [],
    activeRunId: '',
    runResult: null,
    compare: null,
    figures: [],
    activeFigureId: '',
    assets: [],
    assetSearch: null,
    reports: [],
    viewingReport: null,
    reportSelectedRunIds: [],
    reportIncludeAllRuns: false,
    versionDiff: null,
    recycle: [],
    ocrTargetId: '',
    ocrDraft: null,
    capabilities: null,
    bound: false,
    pollingJobId: '',
  };

  const esc = (value) => String(value ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#039;');

  const attr = (value) => esc(value).replaceAll('`', '&#096;');

  function notify(message) {
    if (typeof window.toast === 'function') window.toast(message);
    else console.info(message);
  }

  function rerender() {
    if (typeof window.render === 'function') {
      window.render();
    }
  }

  async function api(path, options = {}) {
    const response = await fetch(`${SCIENCE_API}${path}`, {
      credentials: 'same-origin',
      headers: {
        'Content-Type': 'application/json',
        ...(options.headers || {}),
      },
      ...options,
    });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) {
      const detail = typeof body.detail === 'string'
        ? body.detail
        : body.detail?.message || body.detail?.[0]?.msg || body.message || `请求失败 (${response.status})`;
      throw new Error(detail);
    }
    return body;
  }

  function setBusy(value) {
    scienceState.busy = value || '';
    rerender();
  }

  function errorMessage(error) {
    scienceState.error = error?.message || String(error);
    scienceState.busy = '';
    rerender();
  }

  async function readBase64(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result).split(',', 2)[1] || '');
      reader.onerror = () => reject(new Error('无法读取本地文件'));
      reader.readAsDataURL(file);
    });
  }

  function currentProject() {
    return scienceState.overview?.project || null;
  }

  function currentOwnerId() {
    return scienceState.account?.student_id
      || scienceState.account?.username
      || scienceState.account?.user_id
      || '';
  }

  function currentDataset() {
    return scienceState.datasetDetail
      || scienceState.overview?.datasets?.find((item) => item.id === scienceState.activeDatasetId)
      || null;
  }

  function currentDatasetColumns() {
    return currentDataset()?.columns || [];
  }

  function newPlanckRow(values = {}) {
    planckRowSequence += 1;
    return {
      id: `planck-${Date.now()}-${planckRowSequence}`,
      wavelength_nm: String(values.wavelength_nm ?? ''),
      stopping_voltage_v: String(values.stopping_voltage_v ?? ''),
    };
  }

  function defaultPlanckRows() {
    return Array.from({ length: 3 }, () => newPlanckRow());
  }

  function planckDraftKey(slug) {
    return `${PLANCK_WORKSHEET_KEY}:${slug}`;
  }

  function revokePlanckPreview() {
    if (scienceState.planckLab.previewUrl) {
      URL.revokeObjectURL(scienceState.planckLab.previewUrl);
    }
    scienceState.planckLab.previewUrl = '';
  }

  function loadPlanckWorksheet(slug) {
    revokePlanckPreview();
    scienceState.planckLab = {
      slug: slug === 'planck-constant' ? slug : '',
      rows: [],
      result: null,
      previewUrl: '',
      error: '',
      notice: '',
      dirty: false,
      loading: false,
    };
    if (slug !== 'planck-constant') return;
    try {
      const saved = JSON.parse(localStorage.getItem(planckDraftKey(slug)) || 'null');
      const rows = Array.isArray(saved?.rows)
        ? saved.rows.slice(0, 500).map((row) => newPlanckRow(row))
        : [];
      scienceState.planckLab.rows = rows.length ? rows : defaultPlanckRows();
    } catch (_error) {
      scienceState.planckLab.rows = defaultPlanckRows();
    }
  }

  function savePlanckWorksheet() {
    const lab = scienceState.planckLab;
    if (!lab.slug) return;
    try {
      localStorage.setItem(
        planckDraftKey(lab.slug),
        JSON.stringify({
          version: 1,
          rows: lab.rows.map((row) => ({
            wavelength_nm: row.wavelength_nm,
            stopping_voltage_v: row.stopping_voltage_v,
          })),
        }),
      );
    } catch (_error) {
      // The worksheet remains usable even when browser storage is unavailable.
    }
  }

  function wavelengthToFrequency(value) {
    const wavelength = Number(value);
    if (!Number.isFinite(wavelength) || wavelength <= 0) return '自动计算';
    return (299792458 / (wavelength * 1e-9) / 1e14).toFixed(4);
  }

  function formatPlanckNumber(value, digits = 4) {
    const number = Number(value);
    return Number.isFinite(number) ? number.toFixed(digits) : '—';
  }

  function markPlanckWorksheetDirty() {
    const lab = scienceState.planckLab;
    lab.dirty = true;
    lab.error = '';
    lab.notice = '';
    lab.result = null;
    revokePlanckPreview();
    savePlanckWorksheet();
  }

  function parsePlanckCsv(text) {
    const records = [];
    let record = [];
    let cell = '';
    let quoted = false;
    const source = String(text || '').replace(/^\uFEFF/, '');
    for (let index = 0; index < source.length; index += 1) {
      const char = source[index];
      if (quoted) {
        if (char === '"' && source[index + 1] === '"') {
          cell += '"';
          index += 1;
        } else if (char === '"') {
          quoted = false;
        } else {
          cell += char;
        }
      } else if (char === '"') {
        quoted = true;
      } else if (char === ',') {
        record.push(cell.trim());
        cell = '';
      } else if (char === '\n') {
        record.push(cell.trim());
        if (record.some((value) => value !== '')) records.push(record);
        record = [];
        cell = '';
      } else if (char !== '\r') {
        cell += char;
      }
    }
    record.push(cell.trim());
    if (record.some((value) => value !== '')) records.push(record);
    if (records.length < 2) throw new Error('CSV 至少需要表头和一行数据。');

    const normalized = (value) => String(value || '')
      .toLowerCase()
      .replace(/[\s_\-()/（）]/g, '');
    const headers = records[0].map(normalized);
    const wavelengthIndex = headers.findIndex((header) => (
      header.includes('波长') || header.includes('wavelength') || header === 'λ'
    ));
    const frequencyIndex = headers.findIndex((header) => (
      header.includes('频率') || header.includes('frequency')
    ));
    const voltageIndex = headers.findIndex((header) => (
      header.includes('截止电压')
      || header.includes('stoppingvoltage')
      || header === 'u0'
      || header === '电压'
    ));
    if (voltageIndex < 0 || (wavelengthIndex < 0 && frequencyIndex < 0)) {
      throw new Error('CSV 需要“波长”或“频率”列，以及“截止电压”列。');
    }

    return records.slice(1, 501).map((values, index) => {
      let wavelength = wavelengthIndex >= 0 ? values[wavelengthIndex] : '';
      if (!wavelength && frequencyIndex >= 0) {
        const frequency = Number(values[frequencyIndex]);
        if (Number.isFinite(frequency) && frequency > 0) {
          wavelength = String(299792458 / (frequency * 1e14) * 1e9);
        }
      }
      const voltage = values[voltageIndex] || '';
      if (!wavelength || !voltage) {
        throw new Error(`CSV 第 ${index + 2} 行缺少波长或截止电压。`);
      }
      return newPlanckRow({
        wavelength_nm: wavelength,
        stopping_voltage_v: voltage,
      });
    });
  }

  function experimentTypeLabel(id) {
    return scienceState.experimentTypes.find((item) => item.id === id)?.name
      || scienceState.overview?.experiment_types?.find((item) => item.id === id)?.name
      || id
      || '未设置';
  }

  function statusPill(status) {
    const labels = {
      queued: '排队中',
      running: '计算中',
      succeeded: '已完成',
      failed: '失败',
      cancelled: '已取消',
      timed_out: '已超时',
      complete: '已完成',
      todo: '待补充',
      risk: '有风险',
      not_applicable: '不适用',
    };
    const cls = ['succeeded', 'complete'].includes(status)
      ? 'science-pill--ok'
      : ['failed', 'risk'].includes(status)
      ? 'science-pill--risk'
      : ['queued', 'todo', 'running'].includes(status)
      ? 'science-pill--warn'
      : '';
    return `<span class="science-pill ${cls}">${esc(labels[status] || status)}</span>`;
  }

  function renderProjectModal(project = null) {
    const values = project || {};
    const metadata = values.metadata || {};
    return `
      <div class="science-modal-backdrop" data-science-modal-backdrop>
        <form class="science-modal" id="science-project-form" data-project-id="${attr(values.id || '')}">
          <div class="science-modal-head">
            <div><span class="science-kicker">Research project</span><h2>${values.id ? '编辑科研项目' : '创建科研项目'}</h2></div>
            <button type="button" class="science-button science-button--small" data-science-action="close-modal">关闭</button>
          </div>
          <div class="science-form-grid">
            <label class="science-field science-field--full"><span>项目名称</span><input name="name" required maxlength="120" value="${attr(values.name || '')}" placeholder="例如：金属电阻温度系数测量"></label>
            <label class="science-field"><span>实验类型</span><select name="experiment_type">${scienceState.experimentTypes.map((item) => `<option value="${attr(item.id)}" ${(values.experiment_type || 'other') === item.id ? 'selected' : ''}>${esc(item.name)}</option>`).join('')}</select></label>
            <label class="science-field"><span>学科</span><input name="subject" maxlength="80" value="${attr(values.subject || '')}" placeholder="物理 / 化学 / 数学建模"></label>
            <label class="science-field"><span>实验日期</span><input name="experiment_date" type="date" value="${attr(values.experiment_date || '')}"></label>
            <label class="science-field"><span>实验条件</span><input name="conditions" maxlength="500" value="${attr(metadata.conditions || '')}" placeholder="温度、压力、仪器型号等"></label>
            <label class="science-field science-field--full"><span>研究目的</span><textarea name="objective" maxlength="4000" placeholder="要回答什么科学问题？需要估计哪些参数？">${esc(values.objective || '')}</textarea></label>
            <label class="science-field science-field--full"><span>项目描述</span><textarea name="description" maxlength="4000" placeholder="实验设计、测量方法和已知限制">${esc(values.description || '')}</textarea></label>
          </div>
          <div class="science-actions" style="margin-top:16px;justify-content:flex-end">
            <button type="button" class="science-button" data-science-action="close-modal">取消</button>
            <button type="button" class="science-button science-button--primary" data-science-action="submit-project" ${scienceState.busy ? 'disabled' : ''}>${scienceState.busy === 'project' ? '正在保存…' : '保存项目'}</button>
          </div>
        </form>
      </div>`;
  }

  function renderOCRModal() {
    const asset = scienceState.assets.find((item) => item.id === scienceState.ocrTargetId);
    return `
      <div class="science-modal-backdrop">
        <div class="science-modal">
          <div class="science-modal-head"><div><span class="science-kicker">OCR review</span><h2>${esc(asset?.original_name || '资料 OCR')}</h2><p class="science-help">识别结果默认只是草稿，必须校对后才能保存为新的文本版本。</p></div><button type="button" class="science-button science-button--small" data-science-action="close-ocr">关闭</button></div>
          ${!scienceState.ocrDraft ? `<div class="science-form-grid"><label class="science-field"><span>Tesseract 语言</span><input id="science-ocr-language" value="eng" placeholder="eng 或 chi_sim+eng"></label><label class="science-check"><input id="science-ocr-external" type="checkbox"> 本地 OCR 不可用时，允许把图片发送给当前配置的外部视觉模型（会产生外部传输）</label></div><div class="science-actions" style="margin-top:14px"><button type="button" class="science-button science-button--primary" data-science-action="run-ocr" ${scienceState.busy ? 'disabled' : ''}>${scienceState.busy === 'ocr' ? '正在识别…' : '开始 OCR'}</button></div>` : `
            <div class="${scienceState.ocrDraft.external_transmission ? 'science-error' : 'science-success'}">识别引擎：${esc(scienceState.ocrDraft.engine)}${scienceState.ocrDraft.external_transmission ? '；图片已发送到用户配置的外部视觉模型' : ''}</div>
            <label class="science-field"><span>校对后的文本</span><textarea id="science-ocr-text" rows="18">${esc(scienceState.ocrDraft.text || '')}</textarea></label>
            <div class="science-actions" style="margin-top:14px"><button type="button" class="science-button science-button--primary" data-science-action="save-ocr-text" ${scienceState.busy ? 'disabled' : ''}>保存为独立文本版本</button></div>`}
        </div>
      </div>`;
  }

  function renderReportModal() {
    const report = scienceState.viewingReport;
    return `
      <div class="science-modal-backdrop">
        <div class="science-modal" style="width:min(980px,100%)">
          <div class="science-modal-head"><div><span class="science-kicker">Report detail</span><h2>${esc(report.title)}</h2><p class="science-help">${esc(report.report_type)} · ${esc(report.scope || 'legacy')} · ${esc(report.created_at)}</p></div><button type="button" class="science-button science-button--small" data-science-action="close-report">关闭</button></div>
          <div class="science-success">关联 Analysis Run：${(report.run_ids || []).map(esc).join('、') || '无'}</div>
          <pre class="science-code" style="margin-top:12px;max-height:65vh">${esc(report.markdown || '')}</pre>
        </div>
      </div>`;
  }

  function renderWorkbench() {
    const project = currentProject();
    const surfaces = SCIENCE_SURFACES.map(([id, label]) => `
      <button type="button" class="science-surface-tab ${scienceState.surface === id ? 'is-active' : ''}"
        data-science-action="surface" data-science-surface="${id}">
        ${esc(label)}
      </button>`).join('');
    return `
      <div class="science-workbench">
        <nav class="science-surface-nav science-surface-nav--top" aria-label="科研工作台一级分区">${surfaces}</nav>
        ${scienceState.surface === 'catalog' ? `
          <header class="science-hero science-hero--catalog">
            <div class="science-hero-copy">
              <span class="science-kicker">Experiment-first scientific workspace</span>
              <h1>先找到实验，再做数据处理</h1>
              <p>按实验名称、别名或现象搜索。进入实验后再阅读原理、导入教材并让 AI 基于当前实验上下文继续分析。</p>
            </div>
            <form class="science-catalog-search" id="science-catalog-search" role="search">
              <label>
                <span>搜索实验</span>
                <input id="science-catalog-query" value="${attr(scienceState.catalogQuery)}"
                  placeholder="例如：普朗克常数、落球法、弦振动" autocomplete="off">
              </label>
              <button type="submit" class="science-button science-button--primary">搜索实验</button>
            </form>
          </header>` : scienceState.surface === 'templates' ? `
          <header class="science-hero science-hero--templates">
            <div class="science-hero-copy">
              <span class="science-kicker">Report template ecosystem</span>
              <h1>模板中心</h1>
              <p>公开模板由成员提交、审核后共享；我的常用模板只属于当前账号。原模板不被覆盖。</p>
            </div>
          </header>` : ''}
        ${scienceState.error ? `<div class="science-error"><strong>操作未完成：</strong>${esc(scienceState.error)}</div>` : ''}
        ${scienceState.partialWarning ? `<div class="science-warning">${esc(scienceState.partialWarning)}</div>` : ''}
        ${scienceState.surface === 'catalog'
          ? renderCatalogSurface()
          : scienceState.surface === 'templates'
          ? renderTemplateCenter()
          : renderProjectSurface(project)}
        ${scienceState.modal === 'project' ? renderProjectModal(project && scienceState.modalProjectEdit ? project : null) : ''}
        ${scienceState.ocrTargetId ? renderOCRModal() : ''}
        ${scienceState.viewingReport ? renderReportModal() : ''}
      </div>`;
  }

  function renderProjectSurface(project) {
    const counts = scienceState.overview?.counts || {};
    const tabs = SCIENCE_TABS.map(([id, label]) => {
      const count = id === 'data' ? counts.dataset_count
        : id === 'runs' ? counts.run_count
        : id === 'figures' ? counts.figure_count
        : id === 'research' ? counts.asset_count
        : id === 'reports' ? counts.report_count
        : null;
      return `<button type="button" class="science-tab ${scienceState.tab === id ? 'is-active' : ''}"
        data-science-action="tab" data-science-tab="${id}">${esc(label)}${count !== null && count !== undefined ? `<span class="science-tab-count">${esc(count)}</span>` : ''}</button>`;
    }).join('');
    return `
      <section class="science-project-head">
        <div>
          <span class="science-kicker">My experiments</span>
          <h2>${esc(project?.name || '我的实验项目')}</h2>
          <p>数据、版本、方法、运行和报告沿用可追溯项目链。</p>
        </div>
        <div class="science-project-bar">
          <select class="science-project-select" id="science-project-select" aria-label="选择科研项目">
            <option value="">选择一个科研项目</option>
            ${scienceState.projects.map((item) => `<option value="${attr(item.id)}" ${scienceState.projectId === item.id ? 'selected' : ''}>${esc(item.name)} · ${esc(experimentTypeLabel(item.experiment_type))}</option>`).join('')}
          </select>
          <div class="science-project-actions">
            <button type="button" class="science-button science-button--primary" data-science-action="new-project">新建项目</button>
            ${project ? `<button type="button" class="science-button" data-science-action="edit-project">编辑项目</button>` : ''}
            ${project ? `<button type="button" class="science-button science-button--danger" data-science-action="delete-project">归档项目</button>` : ''}
          </div>
        </div>
      </section>
      ${project ? `<nav class="science-tabs" aria-label="科研项目分区">${tabs}</nav>
        <div class="science-layout">
          <main class="science-main">${renderCurrentTab()}</main>
          <aside class="science-sidebar">${renderSidebar()}</aside>
        </div>` : scienceState.tab === 'recycle'
          ? `<main class="science-main">${renderCurrentTab()}</main>`
          : renderNoProject()}`;
  }

  function renderCatalogSurface() {
    if (scienceState.selectedExperiment) {
      return renderExperimentDetail(scienceState.selectedExperiment);
    }
    const items = scienceState.catalog?.items || [];
    const categories = [...new Set(items.map((item) => item.category).filter(Boolean))];
    return `
      <section class="science-catalog-layout">
        <aside class="science-catalog-index">
          <span class="science-kicker">Curriculum atlas</span>
          <h2>实验目录</h2>
          <p>共 ${esc(scienceState.catalog?.total ?? items.length)} 个已发布实验，按课程实验编号进入。</p>
          <div class="science-catalog-directory">
            ${items.map((item) => `
              <button type="button" data-science-action="open-experiment" data-slug="${attr(item.slug)}">
                <span>${esc(item.source_meta?.code || '未编号')}</span>
                <strong>${esc(item.title)}</strong>
              </button>`).join('')}
          </div>
          <div class="science-catalog-filters">
            <button type="button" class="${scienceState.catalogCategory ? '' : 'is-active'}"
              data-science-action="catalog-category" data-category="">全部实验</button>
            ${categories.map((category) => `<button type="button" class="${scienceState.catalogCategory === category ? 'is-active' : ''}"
              data-science-action="catalog-category" data-category="${attr(category)}">${esc(category)}</button>`).join('')}
          </div>
          <div class="science-catalog-count">
            <strong>${esc(scienceState.catalog?.total ?? items.length)}</strong>
            <span>${scienceState.catalogQuery ? '条匹配结果' : '个已发布实验'}</span>
          </div>
        </aside>
        <main class="science-catalog-results" aria-live="polite">
          <div class="science-catalog-results-head">
            <div><h2>${scienceState.catalogQuery ? `“${esc(scienceState.catalogQuery)}”的实验` : '大学物理实验'}</h2>
              <p>${scienceState.catalogQuery ? '支持标题、别名、关键词与近似拼写，结果会说明命中依据。' : '已发布实验可按编号浏览；搜索后结果会按匹配程度排序。'}</p></div>
            <div class="science-actions">
              <a class="science-button science-button--small" href="/static/science-experiment-pack.schema.json" download>实验包规范</a>
              <a class="science-button science-button--small" href="/static/science-experiment-pack.example.json" download>JSON 示例</a>
              <label class="science-button science-button--small">导入私人实验包<input id="science-experiment-pack-file" type="file" accept=".json" hidden></label>
            </div>
          </div>
          ${scienceState.catalogLoading
            ? '<div class="science-empty"><div><strong>正在检索实验目录</strong><p>匹配标题、别名与关键词。</p></div></div>'
            : items.length
            ? `<div class="science-experiment-list science-scroll-list">${items.map((item, index) => `
              <button type="button" class="science-experiment-row ${index === 0 && scienceState.catalogQuery ? 'is-leading' : ''}"
                data-science-action="open-experiment" data-slug="${attr(item.slug)}">
                <span class="science-experiment-number">${String(index + 1).padStart(2, '0')}</span>
                <span class="science-experiment-copy">
                  <small>${esc(item.source_meta?.code || '未编号')} · ${esc(item.category || item.discipline || '大学实验')}</small>
                  <strong>${esc(item.title)}</strong>
                  <p>${esc(item.summary)}</p>
                  ${item.match_reason ? `<em>${esc(item.match_reason)}</em>` : ''}
                </span>
                <span class="science-experiment-arrow">打开</span>
              </button>`).join('')}</div>`
            : `<div class="science-empty"><div><strong>没有找到匹配实验</strong><p>可以换用实验全名、常见别名，或导入新的实验包。</p></div></div>`}
        </main>
      </section>`;
  }

  function renderExperimentDetail(item) {
    return `
      <article class="science-experiment-detail">
        <nav class="science-detail-topbar" aria-label="实验内容导航">
          <div class="science-detail-anchors">
            ${[
              ['principle', '实验原理'],
              ['formulas', '关键公式'],
              ['apparatus', '实验装置'],
              ['figures', '图像'],
              ['discussion', '问题讨论'],
              ['requirements', '数据要求'],
            ].map(([key, label]) => `<button type="button" data-science-action="detail-anchor" data-anchor="science-${key}">${label}</button>`).join('')}
          </div>
          <button type="button" class="science-button science-button--small" data-science-action="close-experiment">返回实验库</button>
        </nav>
        <div class="science-experiment-body">
          <main class="science-experiment-reading">
            <header class="science-experiment-title">
              <span>${esc(item.source_meta?.code || '未编号')} · ${esc(item.category)} · ${esc(item.discipline)}</span>
              <h2>${esc(item.title)}</h2>
              <p>${esc(item.summary)}</p>
            </header>
            <section id="science-principle" class="science-principle-section">
              <span class="science-kicker">实验原理</span>
              <div class="science-rich-text">${formatScienceMarkdown(item.principles_markdown)}</div>
            </section>
            <section id="science-formulas" class="science-formula-strip">
              ${(item.formulas || []).map((formula) => `
                <article><strong>${esc(formula.label)}</strong>
                  <div class="science-formula">\\[${esc(formula.latex)}\\]</div>
                  <p>${Object.entries(formula.variables || {}).map(([key, value]) => `${esc(key)}：${esc(value)}`).join('；')}</p>
                </article>`).join('')}
            </section>
            <section id="science-apparatus" class="science-diagram-section">
              ${(item.diagrams || []).filter((diagram) => diagram.kind === 'apparatus').map((diagram) => `
                <figure><div class="science-diagram">${renderDiagramVisual(diagram)}</div>
                  <figcaption><strong>${esc(diagram.title)}</strong><span>${esc(diagram.caption)}</span></figcaption>
                </figure>`).join('')}
            </section>
            <section id="science-figures" class="science-diagram-section">
              ${(item.diagrams || []).filter((diagram) => diagram.kind !== 'apparatus').length
                ? (item.diagrams || []).filter((diagram) => diagram.kind !== 'apparatus').map((diagram) => renderExperimentFigure(item, diagram)).join('')
                : '<p class="science-help">该实验暂未配置图像。</p>'}
            </section>
            <section id="science-discussion" class="science-discussion-section">
              <span class="science-kicker">问题讨论</span>
              <h3>用实验证据回答</h3>
              <div class="science-discussion-list">${(item.discussion || []).map((question, index) => `
                <details ${index === 0 ? 'open' : ''}>
                  <summary>${esc(question.question)}</summary>
                  <p>${esc(question.answer)}</p>
                </details>`).join('')}</div>
            </section>
            <section id="science-requirements" class="science-requirements-section">
              <span class="science-kicker">数据要求</span>
              <h3>开始测量前先准备好</h3>
              <ul>${(item.data_requirements || []).map((value) => `<li>${esc(value)}</li>`).join('')}</ul>
              <h4>安全提示</h4>
              <ul>${(item.safety_notes || []).map((value) => `<li>${esc(value)}</li>`).join('')}</ul>
            </section>
          </main>
          <aside class="science-experiment-rail">
            <section class="science-rail-card">
              <span class="science-kicker">AI 实验分析</span>
              <h3>带着实验语境问 AI</h3>
              <p>入口会把当前实验原理、公式、数据要求和讨论题作为上下文传入 AI 对话。</p>
              <button type="button" class="science-button science-button--primary"
                data-science-action="start-experiment-ai" data-slug="${attr(item.slug)}">让 AI 分析这个实验</button>
              ${item.owner_id === currentOwnerId() && !['pending', 'approved'].includes(item.moderation_status) ? `
                <button type="button" class="science-button" data-science-action="submit-experiment" data-slug="${attr(item.slug)}">提交公开实验库</button>` : ''}
              ${item.owner_id === currentOwnerId() ? `<small>私人实验状态：${esc(templateModerationLabel(item.moderation_status))}</small>` : ''}
            </section>
            <section class="science-rail-card">
              <span class="science-kicker">教材导入</span>
              <h3>从教材中找这一节</h3>
              <p>支持 PDF、DOC、DOCX、TXT、Markdown。原始文件只读保存。</p>
              <label class="science-button">选择教材文件
                <input id="science-textbook-file" type="file" accept=".pdf,.doc,.docx,.txt,.md" hidden>
              </label>
              ${scienceState.textbookAsset ? `
                <div class="science-textbook-note">
                  <strong>${esc(scienceState.textbookAsset.filename)}</strong>
                  <span>${esc(scienceState.textbookAsset.characters)} 个可检索字符</span>
                  <button type="button" class="science-button science-button--small" data-science-action="extract-textbook">定位相关章节</button>
                  <button type="button" class="science-button science-button--small" data-science-action="summarize-textbook">AI 压缩</button>
                </div>` : ''}
              ${renderTextbookEvidence()}
            </section>
          </aside>
        </div>
        ${scienceState.generationSheetOpen ? renderGenerationPanel() : ''}
      </article>`;
  }

  function formatScienceMarkdown(value) {
    const escaped = esc(value || '');
    return escaped
      .replace(/^### (.+)$/gm, '<h4>$1</h4>')
      .replace(/^## (.+)$/gm, '<h3>$1</h3>')
      .replace(/^# (.+)$/gm, '<h2>$1</h2>')
      .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
      .replace(/\n\n/g, '</p><p>')
      .replace(/^/, '<p>')
      .replace(/$/, '</p>');
  }

  function renderDiagramVisual(diagram) {
    if (diagram.image_url) {
      return `<img src="${attr(diagram.image_url)}" alt="${attr(diagram.title)}"
        loading="lazy" style="display:block;width:100%;height:auto">`;
    }
    return diagram.svg || '';
  }

  function renderDiagramDataTable(diagram) {
    const table = diagram.data_table;
    return `
      <details class="science-figure-data" open>
        <summary>
          <span>绘图数据表</span>
          <small>${table.rows.length} 组实验条件</small>
        </summary>
        <div class="science-table-wrap">
          <table class="science-table">
            <thead><tr>${table.headers.map((header) => `<th>${esc(header)}</th>`).join('')}</tr></thead>
            <tbody>${table.rows.map((row) => `<tr>${row.map((value) => `<td>${esc(value)}</td>`).join('')}</tr>`).join('')}</tbody>
          </table>
        </div>
        ${diagram.source_note ? `<p>${esc(diagram.source_note)}</p>` : ''}
        ${diagram.data_url ? `<a href="${attr(diagram.data_url)}" download>下载 CSV 源数据</a>` : ''}
      </details>`;
  }

  function renderExperimentFigure(item, diagram) {
    const isPlanckWorksheet = item.slug === 'planck-constant'
      && diagram.kind === 'stopping-voltage-plot';
    return `
      <figure id="science-figure-${attr(diagram.kind)}">
        <div class="science-diagram science-planck-preview">
          ${isPlanckWorksheet
            ? renderPlanckPreview(diagram)
            : renderDiagramVisual(diagram)}
          ${isPlanckWorksheet ? `<span class="science-planck-preview-label">${
            scienceState.planckLab.previewUrl
              ? '你的数据'
              : scienceState.planckLab.dirty
              ? '数据待重新计算'
              : '示例图'
          }</span>` : ''}
        </div>
        <figcaption><strong>${esc(diagram.title)}</strong><span>${esc(diagram.caption)}</span></figcaption>
        ${isPlanckWorksheet
          ? renderPlanckWorksheet(item, diagram)
          : diagram.data_table?.headers?.length
          ? renderDiagramDataTable(diagram)
          : ''}
      </figure>`;
  }

  function renderPlanckPreview(diagram) {
    const lab = scienceState.planckLab;
    const source = lab.previewUrl || diagram.image_url;
    if (!source) return '<div class="science-help">填写数据并计算后显示图表。</div>';
    return `<img src="${attr(source)}" data-static-src="${attr(diagram.image_url || '')}" alt="${attr(diagram.title)}" style="display:block;width:100%;height:auto">`;
  }

  function renderPlanckWorksheet(item) {
    const lab = scienceState.planckLab;
    const rows = lab.rows.length ? lab.rows : defaultPlanckRows();
    return `
      <form id="science-planck-lab-form" class="science-planck-worksheet" data-slug="${attr(item.slug)}">
        <div class="science-planck-worksheet-head">
          <div>
            <span class="science-kicker">Data worksheet</span>
            <h3>输入你的原始测量记录</h3>
            <p>一行代表一次重复测量。相同波长会自动归为一组，并计算均值和样本标准差。</p>
          </div>
          <span class="science-planck-draft-state ${
            lab.previewUrl ? 'is-calculated' : lab.dirty ? 'is-dirty' : ''
          }">${lab.previewUrl ? '已按当前数据计算' : lab.dirty ? '有未计算修改' : '浏览器本地草稿'}</span>
        </div>
        <div class="science-planck-toolbar">
          <button type="button" class="science-button science-button--small" data-science-action="planck-add-row">新增一行</button>
          <button type="button" class="science-button science-button--small" data-science-action="planck-load-example">载入示例数据</button>
          <label class="science-button science-button--small">导入 CSV
            <input id="science-planck-csv-file" type="file" accept=".csv,text/csv" hidden>
          </label>
          <button type="button" class="science-button science-button--small" data-science-action="planck-download">下载 CSV</button>
          <button type="button" class="science-button science-button--small science-button--danger" data-science-action="planck-clear">清空</button>
        </div>
        <div class="science-planck-table-wrap">
          <table class="science-table science-planck-table">
            <thead><tr>
              <th class="science-planck-index">序号</th>
              <th>波长 / nm</th>
              <th>频率 / 10¹⁴ Hz</th>
              <th>截止电压 U₀ / V</th>
              <th class="science-planck-actions">操作</th>
            </tr></thead>
            <tbody>
              ${rows.map((row, index) => `
                <tr data-planck-row-id="${attr(row.id)}">
                  <td class="science-planck-index">${index + 1}</td>
                  <td><input data-planck-field="wavelength_nm" inputmode="decimal" aria-label="第 ${index + 1} 行波长，单位纳米" value="${attr(row.wavelength_nm)}" placeholder="例如 577.0"></td>
                  <td><output data-planck-frequency>${wavelengthToFrequency(row.wavelength_nm)}</output></td>
                  <td><input data-planck-field="stopping_voltage_v" inputmode="decimal" aria-label="第 ${index + 1} 行截止电压，单位伏特" value="${attr(row.stopping_voltage_v)}" placeholder="例如 0.438"></td>
                  <td class="science-planck-actions"><button type="button" class="science-button science-button--small science-button--danger science-planck-row-delete" data-science-action="planck-delete-row" data-row-id="${attr(row.id)}">删除</button></td>
                </tr>`).join('')}
            </tbody>
          </table>
        </div>
        ${lab.error ? `<div class="science-error science-planck-message">${esc(lab.error)}</div>` : ''}
        ${lab.notice ? `<div class="science-warning science-planck-message">${esc(lab.notice)}</div>` : ''}
        <div class="science-planck-actions">
          <span>${rows.length} 行草稿 · 建议每个波长至少重复 3 次</span>
          <button type="submit" class="science-button science-button--primary" ${lab.loading ? 'disabled' : ''}>${lab.loading ? 'Python 正在计算并绘图…' : '计算并重新绘图'}</button>
        </div>
        ${lab.result ? renderPlanckResult(lab.result, lab.previewUrl) : ''}
      </form>`;
  }

  function renderPlanckResult(result, previewUrl) {
    const analysis = result.analysis || {};
    const fit = analysis.fit || {};
    const groups = analysis.groups || [];
    const warnings = analysis.warnings || [];
    const planck = Number(fit.planck_constant_j_s);
    const relative = Number(fit.planck_relative_error_percent);
    return `
      <section class="science-planck-result" aria-live="polite">
        <div class="science-planck-result-head">
          <div><span class="science-kicker">计算结果</span><h4>由当前 ${esc(analysis.measurement_count || 0)} 条记录生成</h4></div>
          ${previewUrl ? `<a class="science-button science-button--small" href="${attr(previewUrl)}" download="普朗克常数实验图.svg">下载 SVG 图</a>` : ''}
        </div>
        <div class="science-planck-stat-grid">
          <article class="science-planck-stat"><span>斜率 K</span><strong>${formatPlanckNumber(fit.slope_v_per_1e14_hz)}</strong><small>V / 10¹⁴ Hz</small></article>
          <article class="science-planck-stat"><span>拟合优度</span><strong>R² = ${formatPlanckNumber(fit.r_squared)}</strong><small>决定系数</small></article>
          <article class="science-planck-stat"><span>普朗克常数</span><strong>${Number.isFinite(planck) ? (planck / 1e-34).toFixed(2) : '—'}</strong><small>× 10⁻³⁴ J·s</small></article>
          <article class="science-planck-stat"><span>相对偏差</span><strong>${Number.isFinite(relative) ? relative.toFixed(2) : '—'}%</strong><small>相对 6.62607015×10⁻³⁴</small></article>
        </div>
        ${warnings.length ? `<div class="science-planck-warnings"><strong>需要注意</strong>${warnings.map((warning) => `<p>${esc(warning)}</p>`).join('')}</div>` : ''}
        <details class="science-planck-grouped-data" open>
          <summary>按波长汇总 <small>${groups.length} 组</small></summary>
          <div class="science-table-wrap">
            <table class="science-table">
              <thead><tr><th>波长 / nm</th><th>频率 / 10¹⁴ Hz</th><th>均值 / V</th><th>样本标准差 / V</th><th>重复次数</th></tr></thead>
              <tbody>${groups.map((group) => `<tr><td>${formatPlanckNumber(group.wavelength_nm, 1)}</td><td>${formatPlanckNumber(group.frequency_1e14_hz)}</td><td>${formatPlanckNumber(group.mean_stopping_voltage_v)}</td><td>${formatPlanckNumber(group.sample_sd_v)}</td><td>${esc(group.repeats)}</td></tr>`).join('')}</tbody>
            </table>
          </div>
        </details>
      </section>`;
  }

  function renderTextbookEvidence() {
    if (scienceState.textbookSummary) {
      return `<div class="science-textbook-summary">
        <div class="science-ai-progress-scroll">
          <p>${formatScienceMarkdown(scienceState.textbookSummary.summary || '')}</p>
          ${(scienceState.textbookSummary.sources || []).map((source) => `<span>${esc(source.locator)} · ${esc(source.excerpt)}</span>`).join('')}
        </div>
        <small>模式：${esc(scienceState.textbookSummary.mode)} · 上限 ${esc(scienceState.textbookSummary.max_tokens)} tokens</small>
      </div>`;
    }
    if (scienceState.textbookExcerpts?.items?.length) {
      return `<div class="science-textbook-excerpts">
        ${scienceState.textbookExcerpts.items.slice(0, 5).map((excerpt) => `
          <details><summary>${esc(excerpt.locator)} · 匹配 ${esc(excerpt.score)}</summary>
            <p>${esc(excerpt.text.slice(0, 900))}</p></details>`).join('')}
      </div>`;
    }
    return '';
  }

  function renderTemplateCenter() {
    const mine = scienceState.templates?.items || [];
    const published = scienceState.publicTemplates?.items || [];
    const isAdmin = Boolean(
      scienceState.capabilities?.moderation_access
      || scienceState.account?.role === 'admin'
    );
    const tabs = [
      ['public', '公开模板库'],
      ['mine', '我的常用模板'],
      ...(isAdmin ? [['moderation', '审核队列']] : []),
    ];
    return `
      <section class="science-template-layout">
        <main class="science-template-library">
          <div class="science-card-head">
            <div><span class="science-kicker">Template ecosystem</span><h2>${scienceState.templateTab === 'public' ? '公开模板库' : scienceState.templateTab === 'moderation' ? '模板审核' : '我的常用模板'}</h2>
              <p>成员可提交 DOCX、DOC、PDF 模板。公开模板必须经过审核；原文件不会被覆盖。</p></div>
            <div class="science-actions">
              <button type="button" class="science-button" data-science-action="open-generation">生成报告</button>
              <label class="science-button science-button--primary">上传模板
                <input id="science-template-file" type="file" accept=".docx,.doc,.pdf" hidden>
              </label>
            </div>
          </div>
          <div class="science-template-tabs">
            ${tabs.map(([key, label]) => {
              const pendingCount = (scienceState.moderationStats?.pending || 0)
                + (scienceState.moderationExperimentStats?.pending || 0);
              return `<button type="button" class="${scienceState.templateTab === key ? 'is-active' : ''}" data-science-action="template-tab" data-template-tab="${key}">${esc(label)}${key === 'moderation' && pendingCount ? `<span>${esc(pendingCount)}</span>` : ''}</button>`;
            }).join('')}
          </div>
          ${scienceState.templateTab === 'moderation'
            ? renderModerationQueue()
            : scienceState.templateTab === 'mine'
            ? renderMyTemplates(mine)
            : renderPublicTemplates(published)}
        </main>
        <aside class="science-template-detail">
          ${scienceState.selectedTemplate ? renderTemplateDetail(scienceState.selectedTemplate) : `
            <div class="science-empty"><div><strong>选择模板查看结构</strong><p>识别结果会列出标题、槽位、表格、表单字段和保真限制。</p></div></div>`}
        </aside>
      </section>
      ${scienceState.generationSheetOpen ? renderGenerationPanel() : ''}`;
  }

  function renderPublicTemplates(items) {
    return `
      <div class="science-template-public-summary">
        <div><strong>${esc(scienceState.publicTemplates?.total || items.length)}</strong><span>个已审核公开模板</span></div>
        <p>可下载原文件，或选用后生成新的报告副本。</p>
      </div>
      ${items.length ? `<div class="science-template-grid">${items.map((item) => `
        <article class="science-template-card ${scienceState.selectedTemplateId === item.id ? 'is-active' : ''}">
          <div class="science-template-format">${esc(item.format.toUpperCase())}</div>
          <div><strong>${esc(item.name)}</strong><small>社区模板 · 下载 ${esc(item.download_count || 0)} 次</small></div>
          <span class="science-fidelity science-fidelity--${esc(item.fidelity)}">${esc(fidelityLabel(item.fidelity))}</span>
          <p>${esc(item.recognized?.instructions || '模板结构已识别。')}</p>
          <div class="science-actions">
            <button type="button" class="science-button science-button--small" data-science-action="select-public-template" data-template-id="${attr(item.id)}">选用</button>
            <a class="science-button science-button--small" href="${SCIENCE_API}/templates/public/${encodeURIComponent(item.id)}/download">下载原文件</a>
          </div>
        </article>`).join('')}</div>` : `
        <div class="science-empty"><div><strong>公开模板库还是空的</strong><p>你上传并提交的模板通过审核后会出现在这里。</p></div></div>`}`;
  }

  function renderMyTemplates(items) {
    return items.length ? `<div class="science-template-grid">${items.map((item) => `
      <article class="science-template-card ${scienceState.selectedTemplateId === item.id ? 'is-active' : ''}">
        <div class="science-template-format">${esc(item.format.toUpperCase())}</div>
        <div><strong>${esc(item.name)}</strong><small>${esc(item.original_filename)} · v${esc(item.version)}</small></div>
        <span class="science-template-moderation status-${esc(item.moderation_status)}">${templateModerationLabel(item.moderation_status)}</span>
        <span class="science-fidelity science-fidelity--${esc(item.fidelity)}">${esc(fidelityLabel(item.fidelity))}</span>
        <p>${esc(item.review_note || item.recognized?.instructions || '尚未识别模板结构。')}</p>
        <div class="science-actions">
          <button type="button" class="science-button science-button--small" data-science-action="select-template" data-template-id="${attr(item.id)}">查看</button>
          <button type="button" class="science-button science-button--small" data-science-action="recognize-template" data-template-id="${attr(item.id)}">重新识别</button>
          ${['private', 'rejected'].includes(item.moderation_status) ? `<button type="button" class="science-button science-button--small" data-science-action="submit-template" data-template-id="${attr(item.id)}">提交公开审核</button>` : ''}
          <a class="science-button science-button--small" href="${SCIENCE_API}/templates/${encodeURIComponent(item.id)}/download">原文件</a>
          <button type="button" class="science-button science-button--small science-button--danger" data-science-action="delete-template" data-template-id="${attr(item.id)}">删除</button>
        </div>
      </article>`).join('')}</div>` : `
      <div class="science-empty"><div><strong>还没有个人模板</strong><p>上传教师提供的 DOCX、DOC 或 PDF 模板开始识别。</p></div></div>`;
  }

  function renderModerationQueue() {
    if (
      !scienceState.capabilities?.moderation_access
      && scienceState.account?.role !== 'admin'
    ) return '';
    const stats = scienceState.moderationStats || {};
    const experimentStats = scienceState.moderationExperimentStats || {};
    const items = scienceState.moderationQueue?.items || [];
    const experimentItems = scienceState.moderationExperiments?.items || [];
    return `
      <div class="science-moderation-stats">
        <div><strong>${esc((stats.pending || 0) + (experimentStats.pending || 0))}</strong><span>待审核</span></div>
        <div><strong>${esc((stats.approved || 0) + (experimentStats.approved || 0))}</strong><span>已通过</span></div>
        <div><strong>${esc((stats.rejected || 0) + (experimentStats.rejected || 0))}</strong><span>已退回</span></div>
        <p>模板和实验包共用审核后台。手机端、平板端和桌面端可查看同一队列；AI 只预审，最终决定由你确认。</p>
      </div>
      ${experimentItems.length ? `<h3>实验包提交</h3><div class="science-moderation-list">${experimentItems.map((item) => `
        <article>
          <div class="science-moderation-card-head">
            <div><span>实验包 · ${esc(item.source_meta?.code || '未编号')}</span><strong>${esc(item.title)}</strong></div>
            <span class="science-template-moderation status-pending">等待审核</span>
          </div>
          <p>提交者：${esc(item.owner_id)} · ${esc(item.category)} · v${esc(item.version)}</p>
          <p>${esc(item.summary)}</p>
          <div class="science-actions">
            <button type="button" class="science-button science-button--small" data-science-action="open-experiment" data-slug="${attr(item.slug)}">查看内容</button>
            <button type="button" class="science-button science-button--small" data-science-action="review-experiment" data-approved="true" data-experiment-id="${attr(item.id)}">通过</button>
            <button type="button" class="science-button science-button--small science-button--danger" data-science-action="review-experiment" data-approved="false" data-experiment-id="${attr(item.id)}">不通过</button>
          </div>
        </article>`).join('')}</div>` : ''}
      ${items.length ? `<h3>模板提交</h3><div class="science-moderation-list">${items.map((item) => `
        <article>
          <div class="science-moderation-card-head">
            <div><span>${esc(item.format.toUpperCase())}</span><strong>${esc(item.name)}</strong></div>
            <span class="science-fidelity science-fidelity--${esc(item.fidelity)}">${esc(fidelityLabel(item.fidelity))}</span>
          </div>
          <p>提交者：${esc(item.owner_id)} · ${esc(item.original_filename)}</p>
          <div class="science-ai-progress-scroll science-review-precheck">
            ${item.ai_review?.summary ? `<p>${esc(item.ai_review.summary)}</p>` : '<p>尚未运行 AI 预审。</p>'}
            ${(item.ai_review?.checks || []).map((check) => `<span>${esc(check.status)} · ${esc(check.message)}</span>`).join('')}
          </div>
          <div class="science-actions">
            <button type="button" class="science-button science-button--small" data-science-action="ai-precheck-template" data-template-id="${attr(item.id)}">AI 预审</button>
            <button type="button" class="science-button science-button--small" data-science-action="review-template" data-approved="true" data-template-id="${attr(item.id)}">通过</button>
            <button type="button" class="science-button science-button--small science-button--danger" data-science-action="review-template" data-approved="false" data-template-id="${attr(item.id)}">不通过</button>
          </div>
        </article>`).join('')}</div>` : ''}
      ${!items.length && !experimentItems.length ? '<div class="science-empty"><div><strong>没有待审核内容</strong><p>新的模板或实验包提交后会进入这个队列。</p></div></div>' : ''}`;
  }

  function templateModerationLabel(value) {
    return {
      private: '仅自己可见',
      pending: '等待审核',
      approved: '已公开',
      rejected: '审核未通过',
    }[value] || value;
  }

  function fidelityLabel(value) {
    return {
      exact_docx: 'DOCX 严格保真',
      exact_pdf_form: 'PDF 表单保真',
      converted_docx: 'DOC 已转换',
      draft_only: '仅生成独立草稿',
      unrecognized: '尚未识别',
    }[value] || value;
  }

  function renderTemplateDetail(template) {
    const recognized = template.recognized || {};
    return `
      <div class="science-card-head"><div><span class="science-kicker">${esc(template.format.toUpperCase())}</span>
        <h2>${esc(template.name)}</h2><p>${esc(recognized.instructions || '尚未识别')}</p></div></div>
      <div class="science-fidelity-panel science-fidelity--${esc(template.fidelity)}">
        <strong>${esc(fidelityLabel(template.fidelity))}</strong>
        ${(recognized.warnings || []).map((warning) => `<p>${esc(warning)}</p>`).join('')}
      </div>
      <h3>识别出的槽位</h3>
      <div class="science-slot-list">${(recognized.slots || []).map((slot) => `
        <div><span>${esc(slot.kind)}</span><strong>${esc(slot.key)}</strong><small>${esc(slot.locator)}</small></div>`).join('') || '<p class="science-help">没有可填充槽位。</p>'}</div>
      <h3>章节结构</h3>
      <div class="science-section-list">${(recognized.sections || []).map((section) => `
        <div><span>L${esc(section.level)}</span><strong>${esc(section.title)}</strong><small>${esc(section.locator)}</small></div>`).join('') || '<p class="science-help">没有识别到标题。</p>'}</div>`;
  }

  function renderGenerationPanel() {
    const generation = scienceState.generation;
    const events = generation?.events || [];
    const stages = [
      ['extracting', '读取证据'],
      ['locating', '定位内容'],
      ['planning', '规划章节'],
      ['generating', '生成正文'],
      ['mapping', '写入模板'],
      ['validating', '校验结果'],
    ];
    return `
      <div class="science-modal-backdrop">
        <div class="science-modal science-generation-modal">
          <div class="science-modal-head">
            <div><span class="science-kicker">Staged AI generation</span><h2>生成实验报告</h2>
              <p>数值只来自真实 Analysis Run；token 上限和模板保真级别都会记录。</p></div>
            <button type="button" class="science-button science-button--small" data-science-action="close-generation">关闭</button>
          </div>
          <div class="science-generation-layout">
            <form id="science-generation-form" class="science-generation-form">
              <label class="science-field"><span>实验</span>
                <select name="experiment_slug">
                  ${(scienceState.catalog?.items || []).map((item) => `<option value="${attr(item.slug)}" ${item.slug === scienceState.selectedExperiment?.slug ? 'selected' : ''}>${esc(item.title)}</option>`).join('')}
                </select>
              </label>
              <label class="science-field"><span>已有项目（可选）</span>
                <select name="project_id"><option value="">不关联项目</option>
                  ${scienceState.projects.map((project) => `<option value="${attr(project.id)}" ${project.id === scienceState.projectId ? 'selected' : ''}>${esc(project.name)}</option>`).join('')}
                </select>
              </label>
              <fieldset>
                <legend>输出模式</legend>
                <label><input type="radio" name="mode" value="free" ${scienceState.generationMode === 'free' ? 'checked' : ''}> 自由报告</label>
                <label><input type="radio" name="mode" value="template" ${scienceState.generationMode === 'template' ? 'checked' : ''}> 固定模板</label>
              </fieldset>
              <label class="science-field"><span>固定模板</span>
                <select name="template_id"><option value="">请选择模板</option>
                  ${(scienceState.templates?.items || []).map((item) => `<option value="${attr(item.id)}" ${item.id === scienceState.selectedTemplateId ? 'selected' : ''}>${esc(item.name)} · ${esc(fidelityLabel(item.fidelity))}</option>`).join('')}
                </select>
              </label>
              <div class="science-form-grid">
                <label class="science-field"><span>最大 token</span><input type="number" name="max_tokens" min="128" max="32768" value="${Number(scienceState.generationMaxTokens)}"></label>
                <label class="science-field"><span>目标字符数</span><input type="number" name="target_characters" min="120" max="20000" value="${Number(scienceState.generationTargetCharacters)}"></label>
              </div>
              <fieldset class="science-generation-sections">
                <legend>生成章节</legend>
                ${[['title','标题'],['principle','实验原理'],['result','数据处理'],['discussion','问题讨论']].map(([key,label]) => `<label><input type="checkbox" name="sections" value="${key}" ${scienceState.generationSections.includes(key) ? 'checked' : ''}> ${label}</label>`).join('')}
              </fieldset>
              <label class="science-check"><input type="checkbox" name="use_ai" ${scienceState.generationUseAi ? 'checked' : ''}> 使用当前全局文本模型；失败时使用确定性草稿</label>
              <div class="science-actions"><button type="submit" class="science-button science-button--primary" ${generation && ['queued','running'].includes(generation.status) ? 'disabled' : ''}>开始生成</button></div>
            </form>
            <section class="science-generation-progress">
              <div class="science-generation-summary">
                <strong>${generation ? statusPill(generation.status) : '<span class="science-pill">尚未开始</span>'}</strong>
                <span>${generation ? `${esc(generation.used_tokens)} / ${esc(generation.max_tokens)} tokens` : 'Token 预算将在生成时扣减'}</span>
              </div>
              <div class="science-stage-track">
                ${stages.map(([id, label], index) => {
                  const complete = generation && (
                    generation.progress >= [8, 22, 36, 54, 72, 92][index]
                    || generation.status === 'succeeded'
                  );
                  return `<div class="${complete ? 'is-complete' : ''} ${generation?.stage === id ? 'is-active' : ''}">
                    <span>${complete ? '✓' : index + 1}</span><strong>${esc(label)}</strong></div>`;
                }).join('')}
              </div>
              <div class="science-progress-window" aria-live="polite">
                ${events.length ? events.map((event) => `<div><span>${esc(event.stage)}</span><strong>${esc(event.message)}</strong><small>${esc(event.progress)}%</small></div>`).join('')
                  : '<p>点击“开始生成”后，这里会持续显示每个 AI 阶段。</p>'}
              </div>
              ${generation ? `<div class="science-generation-actions">
                ${['queued','running'].includes(generation.status) ? `<button type="button" class="science-button science-button--danger" data-science-action="cancel-generation">取消生成</button>` : ''}
                ${generation.status === 'succeeded' ? `<a class="science-button science-button--primary" href="${SCIENCE_API}/generations/${encodeURIComponent(generation.id)}/download">下载结果</a>` : ''}
                ${generation.error ? `<p class="science-error">${esc(generation.error)}</p>` : ''}
              </div>` : ''}
            </section>
          </div>
        </div>
      </div>`;
  }

  function renderNoProject() {
    return `
      <section class="science-empty">
        <div>
          <strong>先建立一个科研项目</strong>
          <p>数据集、处理版本、分析方案、计算记录、科学图表和报告都会归入同一个项目，并只对该账号可见。</p>
          <button type="button" class="science-button science-button--primary" data-science-action="new-project">创建第一个项目</button>
        </div>
      </section>`;
  }

  function renderCurrentTab() {
    switch (scienceState.tab) {
      case 'data': return renderDataTab();
      case 'quality': return renderQualityTab();
      case 'plan': return renderPlanTab();
      case 'compute': return renderComputeTab();
      case 'figures': return renderFiguresTab();
      case 'runs': return renderRunsTab();
      case 'research': return renderResearchTab();
      case 'reports': return renderReportsTab();
      case 'recycle': return renderRecycleTab();
      default: return renderOverviewTab();
    }
  }

  function renderOverviewTab() {
    const overview = scienceState.overview || {};
    const project = overview.project || {};
    const counts = overview.counts || {};
    const recent = overview.recent_runs || [];
    const completeness = overview.completeness || [];
    return `
      <section class="science-card">
        <div class="science-card-head">
          <div><span class="science-kicker">${esc(experimentTypeLabel(project.experiment_type))}</span><h2>${esc(project.name)}</h2><p>${esc(project.objective || project.description || '尚未填写研究目的。')}</p></div>
          ${statusPill(project.experiment_type === 'other' ? 'todo' : 'complete').replace('待补充', '项目已建立')}
        </div>
        <div class="science-stat-grid">
          ${[
            ['数据集', counts.dataset_count || 0],
            ['分析运行', counts.run_count || 0],
            ['科研图表', counts.figure_count || 0],
            ['研究资料', counts.asset_count || 0],
            ['成果报告', counts.report_count || 0],
          ].map(([label, value]) => `<div class="science-stat"><span>${label}</span><strong>${value}</strong></div>`).join('')}
        </div>
      </section>
      <section class="science-card">
        <div class="science-card-head"><div><h3>最近分析</h3><p>每个结果都能回到数据版本、方法、参数与运行记录。</p></div><button type="button" class="science-button science-button--small" data-science-action="tab" data-science-tab="compute">开始计算</button></div>
        ${recent.length ? `<div class="science-list">${recent.map((run) => `
          <div class="science-list-row">
            <div><strong>${esc(scienceMethodName(run.method_id))}</strong><small>${esc(run.dataset_name || '数据集')} · ${esc(run.id)}</small></div>
            ${statusPill(run.status)}
          </div>`).join('')}</div>` : `<div class="science-empty"><div><strong>还没有分析运行</strong><p>先导入数据并确认分析方案，再执行真实 Python 计算。</p><div class="science-actions" style="justify-content:center"><button type="button" class="science-button science-button--primary" data-science-action="tab" data-science-tab="data">导入数据</button><button type="button" class="science-button" data-science-action="tab" data-science-tab="plan">生成方案</button></div></div></div>`}
      </section>
      <section class="science-card">
        <div class="science-card-head"><div><h3>研究完整性清单</h3><p>逐条显示依据，不使用不透明总分。</p></div><button type="button" class="science-button science-button--small" data-science-action="refresh-completeness">重新检查</button></div>
        ${renderCompleteness(completeness)}
      </section>`;
  }

  function renderSidebar() {
    const overview = scienceState.overview || {};
    const project = overview.project || {};
    const datasets = overview.datasets || [];
    const active = currentDataset();
    return `
      <section class="science-card">
        <h3>当前项目</h3>
        <p class="science-help">${esc(project.description || '暂无项目描述')}</p>
        <div class="science-list" style="margin-top:12px">
          <div class="science-list-row"><div><strong>实验日期</strong><small>${esc(project.experiment_date || '未设置')}</small></div></div>
          <div class="science-list-row"><div><strong>当前数据集</strong><small>${esc(active?.name || '尚未选择')}</small></div></div>
          <div class="science-list-row"><div><strong>后台任务</strong><small>${esc(scienceState.capabilities?.worker_mode === 'external' ? '独立 Worker 轮询' : '内联 Worker')}</small></div></div>
        </div>
      </section>
      <section class="science-card">
        <h3>快捷入口</h3>
        <div class="science-list" style="margin-top:12px">
          <button type="button" class="science-button" data-science-action="tab" data-science-tab="data">数据导入与版本</button>
          <button type="button" class="science-button" data-science-action="tab" data-science-tab="plan">AI 方案与参数确认</button>
          <button type="button" class="science-button" data-science-action="tab" data-science-tab="compute">注册方法计算</button>
          <button type="button" class="science-button" data-science-action="tab" data-science-tab="figures">科学绘图</button>
          <button type="button" class="science-button" data-science-action="tab" data-science-tab="reports">生成与导出报告</button>
        </div>
      </section>
      <section class="science-card">
        <h3>运行边界</h3>
        <p class="science-help">当前只调用后端注册的方法，不执行 AI 生成代码，也禁止用户表达式、任意 SQL、网络访问和工作区路径参数。</p>
        <p class="science-help">上传上限 ${esc(scienceState.capabilities?.max_upload_mb || 50)}MB；解压上限 ${esc(scienceState.capabilities?.max_uncompressed_mb || 200)}MB；任务超时 ${esc(scienceState.capabilities?.job_timeout_seconds || 90)} 秒。</p>
        <p class="science-help">Qoder Sites 持久磁盘与常驻 Worker 仍标记为待验证；生产环境建议独立部署 Worker 容器。</p>
      </section>
      ${datasets.length ? `
        <section class="science-card">
          <h3>数据集</h3>
          <div class="science-list" style="margin-top:10px">${datasets.slice(0, 8).map((dataset) => `
            <button type="button" class="science-list-row ${dataset.id === scienceState.activeDatasetId ? 'is-active' : ''}" style="text-align:left" data-science-action="select-dataset" data-dataset-id="${attr(dataset.id)}">
              <div><strong>${esc(dataset.name)}</strong><small>${dataset.row_count} 行 × ${dataset.column_count} 列</small></div>
              <span class="science-pill">v${esc(dataset.version_no)}</span>
            </button>`).join('')}</div>
        </section>` : ''}`;
  }

  function renderCompleteness(items) {
    if (!items?.length) return '<div class="science-empty"><div><strong>尚未检查</strong><p>刷新后会根据真实项目证据生成清单。</p></div></div>';
    const symbols = { complete: '✓', todo: '·', risk: '!', not_applicable: '—' };
    const cls = { todo: 'science-check-icon--todo', risk: 'science-check-icon--risk', not_applicable: 'science-check-icon--na' };
    return `<div class="science-completeness">${items.map((item) => `
      <div class="science-check-row">
        <div class="science-check-icon ${cls[item.status] || ''}">${symbols[item.status] || '·'}</div>
        <div><strong>${esc(item.title)}</strong><p class="science-help">${esc(item.basis)}</p></div>
      </div>`).join('')}</div>`;
  }

  function scienceMethodName(methodId) {
    return scienceState.methods.find((item) => item.id === methodId)?.name || methodId;
  }

  function renderDataTab() {
    const overview = scienceState.overview || {};
    const datasets = overview.datasets || [];
    const dataset = currentDataset();
    return `
      <section class="science-card">
        <div class="science-card-head">
          <div><span class="science-kicker">Data intake</span><h2>数据导入与版本</h2><p>CSV、TSV、XLSX、Parquet；原始文件只读保存，清洗只生成新版本。</p></div>
          <div class="science-actions">
            <input class="science-input" id="science-dataset-source" style="width:180px" placeholder="数据来源" value="用户上传">
            <label class="science-button science-button--primary">${scienceState.busy === 'dataset-upload' ? '正在导入…' : '导入数据'}<input id="science-dataset-file" type="file" accept=".csv,.tsv,.xlsx,.parquet" hidden ${scienceState.busy ? 'disabled' : ''}></label>
          </div>
        </div>
        <details class="science-paste-panel" style="margin-bottom:12px">
          <summary>直接粘贴表格</summary>
          <textarea id="science-paste-text" class="science-input" rows="6" placeholder="I,U&#10;1,2.01&#10;2,4.02"></textarea>
          <div class="science-actions" style="margin-top:8px"><button type="button" class="science-button" data-science-action="import-paste" ${scienceState.busy ? 'disabled' : ''}>粘贴为数据集</button></div>
        </details>
        ${datasets.length >= 2 ? `<details class="science-paste-panel" style="margin-bottom:12px">
          <summary>多文件字段映射与合并</summary>
          <div class="science-form-grid">
            <label class="science-field science-field--full"><span>选择至少两个数据集</span><div class="science-list">${datasets.map((item) => `<label class="science-check"><input type="checkbox" data-merge-dataset="${attr(item.id)}"> ${esc(item.name)} · ${esc(item.columns.join(', '))}</label>`).join('')}</div></label>
            <label class="science-field"><span>输出名称</span><input id="science-merge-name" value="合并数据集"></label>
            <label class="science-field"><span>方式</span><select id="science-merge-mode"><option value="append">按行追加</option><option value="join">按键合并</option></select></label>
            <label class="science-field"><span>左/右连接键（逗号分隔）</span><input id="science-merge-left-on" placeholder="id, time"></label>
            <label class="science-field"><span>右表连接键（逗号分隔）</span><input id="science-merge-right-on" placeholder="sample_id, timestamp"></label>
            <label class="science-field"><span>连接方式</span><select id="science-merge-how"><option value="inner">内连接</option><option value="left">左连接</option><option value="right">右连接</option><option value="outer">外连接</option></select></label>
            <label class="science-field science-field--full"><span>字段映射 JSON（可选；格式：{“数据集ID”:{“目标列”:“源列”}}）</span><textarea id="science-merge-mappings" class="science-json-input" placeholder='{"sci-ds-xxxx":{"目标列":"源列"}}'></textarea></label>
            <label class="science-field science-field--full"><span>目标单位 JSON（可选）</span><textarea id="science-merge-units" class="science-json-input" placeholder='{"温度":"degC"}'></textarea></label>
            <label class="science-check science-field--full"><input id="science-merge-confirm" type="checkbox"> 我已核对列含义、连接键和单位，确认执行合并</label>
          </div>
          <div class="science-actions" style="margin-top:8px"><button type="button" class="science-button" data-science-action="merge-datasets" ${scienceState.busy ? 'disabled' : ''}>生成合并数据集</button></div>
        </details>` : ''}
        ${datasets.length ? `<div class="science-list">${datasets.map((item) => `
          <button type="button" class="science-list-row ${item.id === scienceState.activeDatasetId ? 'is-active' : ''}" style="text-align:left" data-science-action="select-dataset" data-dataset-id="${attr(item.id)}">
            <div><strong>${esc(item.name)}</strong><small>${esc(item.original_filename)} · ${item.row_count} 行 × ${item.column_count} 列 · ${datasetVersionText(item)}</small></div>
            <span class="science-pill">${esc((item.quality?.issues || []).length)} 条质量提示</span>
          </button>`).join('')}</div>` : `<div class="science-empty"><div><strong>还没有数据集</strong><p>上传第一个 CSV/XLSX。Excel 会先读取一个工作表，之后可切换其他工作表并生成新版本。</p></div></div>`}
      </section>
      ${dataset ? `
        <section class="science-card">
          <div class="science-card-head">
            <div><h3>${esc(dataset.name)}</h3><p>数据集 ID：${esc(dataset.id)} · 当前版本 v${esc(dataset.version_no)}</p></div>
            <div class="science-actions">
              <a class="science-button" href="${SCIENCE_API}/projects/${encodeURIComponent(scienceState.projectId)}/datasets/${encodeURIComponent(dataset.id)}/download?original=true">下载原始文件</a>
              <a class="science-button" href="${SCIENCE_API}/projects/${encodeURIComponent(scienceState.projectId)}/datasets/${encodeURIComponent(dataset.id)}/download?version_id=${encodeURIComponent(dataset.current_version_id)}">下载当前版本</a>
              <button type="button" class="science-button" data-science-action="rename-dataset">重命名</button>
              <button type="button" class="science-button science-button--danger" data-science-action="delete-dataset">删除</button>
            </div>
          </div>
          <div class="science-form-grid">
            <label class="science-field"><span>原始文件</span><input value="${attr(dataset.original_filename)}" disabled></label>
            <label class="science-field"><span>格式 / 大小</span><input value="${attr(`${dataset.format.toUpperCase()} · ${formatBytes(dataset.size_bytes)}`)}" disabled></label>
            <label class="science-field"><span>工作表</span><select id="science-sheet-select" ${dataset.sheets?.length > 1 ? '' : 'disabled'}>${(dataset.sheets?.length ? dataset.sheets : [dataset.sheet_name || '不适用']).map((sheet) => `<option value="${attr(sheet)}" ${sheet === dataset.sheet_name ? 'selected' : ''}>${esc(sheet)}</option>`).join('')}</select></label>
            <div class="science-field"><span>切换工作表</span><button type="button" class="science-button" data-science-action="import-sheet" ${dataset.sheets?.length > 1 ? '' : 'disabled'}>生成工作表版本</button></div>
          </div>
        </section>
        <section class="science-card">
          <div class="science-card-head"><div><h3>单位与量纲</h3><p>由 Pint 在后端校验；不确定度、插值和物理公式会阻止量纲不兼容的计算。</p></div><button type="button" class="science-button science-button--primary" data-science-action="save-units" ${scienceState.busy ? 'disabled' : ''}>保存单位</button></div>
          <div class="science-form-grid science-form-grid--wide">
            ${dataset.columns.map((column) => `<label class="science-field"><span>${esc(column)}</span><input data-science-unit-column="${attr(column)}" value="${attr(scienceState.unitsDraft[column] || '')}" placeholder="例如 V、mA、mol/L"></label>`).join('')}
          </div>
        </section>
        ${renderPreview(dataset)}
        ${renderPreprocess(dataset)}
        <section class="science-card">
          <div class="science-card-head"><div><h3>版本历史</h3><p>导入、工作表切换和预处理都生成独立版本；父版本与参数可追溯。</p></div></div>
          <div class="science-version-list">${(dataset.versions || []).map((version) => `
            <div class="science-version"><strong>v${version.version_no} · ${esc(version.operation)}</strong><br>${version.row_count} 行 × ${version.column_count} 列 · ${esc(version.created_at)}${version.diff?.row_delta ? `<br>行数变化：${version.diff.row_delta}` : ''}<div class="science-actions" style="margin-top:7px"><button type="button" class="science-button science-button--small" data-science-action="view-version-diff" data-version-id="${attr(version.id)}">查看差异</button>${version.version_no !== dataset.version_no ? `<button type="button" class="science-button science-button--small" data-science-action="restore-version" data-version-id="${attr(version.id)}">恢复为新版本</button><button type="button" class="science-button science-button--small science-button--danger" data-science-action="delete-version" data-version-id="${attr(version.id)}">归档旧版本</button>` : '<span class="science-pill science-pill--ok">当前版本</span>'}</div></div>`).join('')}</div>
          ${renderVersionDiff()}
        </section>` : ''}`;
  }

  function renderVersionDiff() {
    const item = scienceState.versionDiff;
    if (!item) return '';
    const diff = item.diff || {};
    const rowDifference = diff.row_difference || {};
    return `
      <div class="science-card" style="margin-top:12px;box-shadow:none;background:#f8fbfa">
        <div class="science-card-head"><div><h3>v${esc(item.version_no)} 处理差异</h3><p>${esc(item.operation)} · ${esc(item.created_at)}</p></div><button type="button" class="science-button science-button--small" data-science-action="close-version-diff">关闭</button></div>
        <div class="science-stat-grid">
          ${[
            ['处理前行数', rowDifference.before_rows ?? '—'],
            ['处理后行数', rowDifference.after_rows ?? '—'],
            ['删除行', rowDifference.deleted_count ?? 0],
            ['新增行', rowDifference.added_count ?? 0],
            ['修改单元格', diff.modified_cell_count ?? 0],
          ].map(([label, value]) => `<div class="science-stat"><span>${label}</span><strong>${esc(value)}</strong></div>`).join('')}
        </div>
        ${(diff.unit_changes || []).length ? `<div class="science-success" style="margin-top:12px">单位变化：${diff.unit_changes.map((change) => `${esc(change.column)} ${esc(change.from_unit)} → ${esc(change.to_unit)}`).join('；')}</div>` : ''}
        ${(diff.modified_cells || []).length ? `<h4 style="margin-top:14px">修改单元格</h4><div class="science-table-wrap"><table class="science-table"><thead><tr><th>行</th><th>列</th><th>处理前</th><th>处理后</th><th>原因</th></tr></thead><tbody>${diff.modified_cells.slice(0, 100).map((cell) => `<tr><td>${esc(cell.row)}</td><td>${esc(cell.column)}</td><td>${esc(cell.before)}</td><td>${esc(cell.after)}</td><td>${esc(cell.reason)}</td></tr>`).join('')}</tbody></table></div>` : ''}
        ${diff.difference_truncated ? '<p class="science-help">差异较大，页面只展示部分样本；完整前 250 行预览已保存在数据版本差异记录中。</p>' : ''}
        <details style="margin-top:12px"><summary>查看操作参数和原始差异数据</summary><pre class="science-code">${esc(JSON.stringify(diff, null, 2).slice(0, 30000))}</pre></details>
      </div>`;
  }

  function datasetVersionText(dataset) {
    return `v${dataset.version_no || dataset.version_count || 1} · ${dataset.format}`;
  }

  function formatBytes(value) {
    const number = Number(value || 0);
    if (number < 1024) return `${number} B`;
    if (number < 1024 * 1024) return `${(number / 1024).toFixed(1)} KB`;
    return `${(number / 1024 / 1024).toFixed(1)} MB`;
  }

  function renderPreview(dataset) {
    const preview = scienceState.preview;
    if (!preview) return `<section class="science-card"><div class="science-empty"><div><strong>正在准备数据预览</strong><p>预览按页读取，当前版本不会一次性塞满浏览器。</p></div></div></section>`;
    return `
      <section class="science-card">
        <div class="science-card-head"><div><h3>数据预览</h3><p>第 ${preview.page} / ${preview.total_pages} 页，共 ${preview.row_count} 行；当前查看 v${preview.version_no}。</p></div></div>
        <div class="science-table-wrap"><table class="science-table"><thead><tr>${preview.columns.map((column) => `<th>${esc(column)}</th>`).join('')}</tr></thead><tbody>${preview.rows.map((row) => `<tr>${preview.columns.map((column) => `<td>${esc(row[column] ?? '')}</td>`).join('')}</tr>`).join('')}</tbody></table></div>
        <div class="science-pager"><span>每页 ${preview.page_size} 行 · 版本 ${esc(preview.version_id)}</span><div class="science-actions"><button type="button" class="science-button science-button--small" data-science-action="preview-page" data-page="${preview.page - 1}" ${preview.has_previous ? '' : 'disabled'}>上一页</button><button type="button" class="science-button science-button--small" data-science-action="preview-page" data-page="${preview.page + 1}" ${preview.has_next ? '' : 'disabled'}>下一页</button></div></div>
      </section>`;
  }

  function renderPreprocess(dataset) {
    const type = scienceState.preprocessType;
    const options = [
      ['', '选择预处理操作'],
      ['drop_missing', '删除缺失行'],
      ['fill_missing', '缺失值填充'],
      ['drop_duplicates', '删除重复行'],
      ['flag_iqr', 'IQR 标记异常值'],
      ['remove_iqr', 'IQR 删除异常值'],
      ['flag_zscore', 'Z-score 标记异常值'],
      ['remove_zscore', 'Z-score 删除异常值'],
      ['filter_range', '按范围过滤'],
      ['sort', '排序'],
      ['select_columns', '选择列'],
      ['rename_column', '重命名列'],
      ['convert_type', '数据类型转换'],
      ['convert_unit', '单位转换'],
      ['normalize_minmax', 'Min-Max 归一化'],
    ];
    return `
      <section class="science-card">
        <div class="science-card-head"><div><h3>预处理</h3><p>异常值默认只标记；删除、填充和单位转换都由你明确选择，参数会写入新版本。</p></div></div>
        <div class="science-form-grid">
          <label class="science-field"><span>操作</span><select id="science-preprocess-type">${options.map(([value, label]) => `<option value="${value}" ${type === value ? 'selected' : ''}>${label}</option>`).join('')}</select></label>
          <div class="science-field"><span>执行</span><button type="button" class="science-button science-button--primary" data-science-action="run-preprocess" ${type ? '' : 'disabled'} ${scienceState.busy ? 'disabled' : ''}>生成新版本</button></div>
        </div>
        ${renderPreprocessFields(type, dataset)}
      </section>`;
  }

  function renderPreprocessFields(type, dataset) {
    if (!type) return '';
    const columns = dataset.columns || [];
    const columnOptions = (multiple = false) => columns.map((column) => `<option value="${attr(column)}">${esc(column)}</option>`).join('');
    const columnInput = (id, label) => `<label class="science-field"><span>${label}</span><input id="${id}" placeholder="多个列用逗号分隔"></label>`;
    if (type === 'drop_missing') {
      return `<div class="science-form-grid" style="margin-top:12px">${columnInput('science-op-columns', '限定列（留空表示全部列）')}<label class="science-field"><span>判定方式</span><select id="science-op-how"><option value="any">任一列为空即删除</option><option value="all">所有列都空才删除</option></select></label></div>`;
    }
    if (type === 'fill_missing') {
      return `<div class="science-form-grid science-form-grid--wide" style="margin-top:12px">${columnInput('science-op-columns', '要填充的列')}<label class="science-field"><span>策略</span><select id="science-op-strategy"><option value="mean">均值</option><option value="median">中位数</option><option value="value">指定值</option></select></label><label class="science-field"><span>指定值</span><input id="science-op-value" placeholder="策略为指定值时填写"></label></div>`;
    }
    if (type === 'drop_duplicates') {
      return `<div class="science-form-grid" style="margin-top:12px">${columnInput('science-op-columns', '重复判定列（留空表示全部列）')}</div>`;
    }
    if (['flag_iqr', 'remove_iqr', 'flag_zscore', 'remove_zscore', 'normalize_minmax', 'select_columns'].includes(type)) {
      return `<div class="science-form-grid" style="margin-top:12px">${columnInput('science-op-columns', '参与操作的列')}</div>`;
    }
    if (type === 'filter_range') {
      return `<div class="science-form-grid science-form-grid--wide" style="margin-top:12px"><label class="science-field"><span>列</span><select id="science-op-column">${columnOptions()}</select></label><label class="science-field"><span>最小值</span><input id="science-op-min" type="number" step="any"></label><label class="science-field"><span>最大值</span><input id="science-op-max" type="number" step="any"></label></div>`;
    }
    if (type === 'sort') {
      return `<div class="science-form-grid" style="margin-top:12px"><label class="science-field"><span>排序列</span><select id="science-op-column">${columnOptions()}</select></label><label class="science-field"><span>方向</span><select id="science-op-ascending"><option value="true">升序</option><option value="false">降序</option></select></label></div>`;
    }
    if (type === 'rename_column') {
      return `<div class="science-form-grid" style="margin-top:12px"><label class="science-field"><span>现有列</span><select id="science-op-column">${columnOptions()}</select></label><label class="science-field"><span>新列名</span><input id="science-op-new-name"></label></div>`;
    }
    if (type === 'convert_type') {
      return `<div class="science-form-grid" style="margin-top:12px"><label class="science-field"><span>列</span><select id="science-op-column">${columnOptions()}</select></label><label class="science-field"><span>目标类型</span><select id="science-op-target"><option value="float">浮点数</option><option value="integer">整数</option><option value="string">字符串</option><option value="datetime">日期时间</option><option value="boolean">布尔值</option></select></label></div>`;
    }
    if (type === 'convert_unit') {
      return `<div class="science-form-grid science-form-grid--wide" style="margin-top:12px"><label class="science-field"><span>列</span><select id="science-op-column">${columnOptions()}</select></label><label class="science-field"><span>来源单位</span><input id="science-op-from-unit" placeholder="例如 mV"></label><label class="science-field"><span>目标单位</span><input id="science-op-to-unit" placeholder="例如 V"></label></div>`;
    }
    return '';
  }

  function renderQualityTab() {
    const quality = scienceState.quality?.quality || currentDataset()?.quality;
    if (!currentDataset()) return renderNeedDataset('质量检查');
    if (!quality) return `<section class="science-card"><div class="science-empty"><div><strong>正在检查数据质量</strong><p>包括缺失、重复、非数值混入、常量列、IQR/Z-score 异常候选、范围、相关性、时间异常和单位问题。</p></div></div></section>`;
    return `
      <section class="science-card">
        <div class="science-card-head"><div><span class="science-kicker">Data profile</span><h2>${esc(currentDataset().name)} · 质量检查</h2><p>版本 v${esc(scienceState.quality?.version_no || currentDataset().version_no)}。异常值只识别，不自动删除。</p></div><div class="science-actions"><button type="button" class="science-button" data-science-action="start-profile" ${scienceState.busy ? 'disabled' : ''}>后台分块检查</button><button type="button" class="science-button" data-science-action="reload-quality">重新检查</button></div></div>
        ${scienceState.profileJob ? `<div class="science-list" style="margin-bottom:10px"><div class="science-list-row"><div><strong>数据画像任务</strong><small>${esc(scienceState.profileJob.id)} · ${esc(scienceState.profileJob.error || scienceState.profileJob.status)}</small></div>${statusPill(scienceState.profileJob.status)}</div><div class="science-progress"><i style="--science-progress:${Number(scienceState.profileJob.progress || 0)}%"></i></div></div>` : ''}
        <div class="science-stat-grid">
          ${[
            ['数据行', quality.row_count],
            ['数据列', quality.column_count],
            ['缺失单元格', quality.missing_cells],
            ['重复行', quality.duplicate_rows],
            ['质量提示', (quality.issues || []).length],
          ].map(([label, value]) => `<div class="science-stat"><span>${label}</span><strong>${esc(value)}</strong></div>`).join('')}
        </div>
        ${scienceState.quality?.resource_estimate ? `<p class="science-help" style="margin-top:10px">读取模式：${esc(scienceState.quality.resource_estimate.read_mode)} · 估算内存：${(Number(scienceState.quality.resource_estimate.estimated_in_memory_bytes || 0) / 1024 / 1024).toFixed(1)} MB · 并发建议：${esc(scienceState.quality.resource_estimate.concurrency_recommendation)}</p>` : ''}
      </section>
      <section class="science-card">
        <h3>明确问题与提示</h3>
        <div class="science-issue-list" style="margin-top:12px">${(quality.issues || []).map((issue) => `<div class="science-issue"><span class="science-pill ${issue.severity === 'warning' ? 'science-pill--warn' : ''}">${esc(issue.severity)}</span><div><strong>${esc(issue.column || '数据整体')}</strong><br>${esc(issue.message)}</div></div>`).join('') || '<div class="science-success">本次检查未发现需要提示的问题。</div>'}</div>
      </section>
      <section class="science-card">
        <div class="science-card-head"><div><h3>列画像</h3><p>类型、缺失、范围、统计和异常候选。</p></div></div>
        <div class="science-column-grid">${(quality.columns || []).map((column) => `
          <div class="science-column-card">
            <strong>${esc(column.name)}</strong>
            <p>${esc(column.kind)} · 缺失 ${column.missing} · 唯一值 ${column.unique}${column.unit ? ` · 单位 ${esc(column.unit)}` : ''}</p>
            ${column.summary ? `<p>均值 ${esc(column.summary.mean)} · 中位数 ${esc(column.summary.median)}<br>范围 ${esc(column.summary.min)} – ${esc(column.summary.max)} · 标准差 ${esc(column.summary.std)}</p>` : ''}
            ${column.outliers ? `<p>IQR 候选 ${column.outliers.iqr_count} · Z-score 候选 ${column.outliers.zscore_count}；未自动删除。</p>` : ''}
            ${column.frequencies ? `<p>${column.frequencies.slice(0, 5).map((item) => `${esc(item.value)}: ${item.count}`).join(' · ')}</p>` : ''}
            ${column.time_summary ? `<p>时间范围 ${esc(column.time_summary.start)} – ${esc(column.time_summary.end)}；异常间隔 ${column.time_summary.abnormal_gap_count}。</p>` : ''}
          </div>`).join('')}</div>
      </section>
      <section class="science-card">
        <h3>相关关系</h3>
        <p class="science-help">Pearson 系数只描述线性关联，不代表因果关系。</p>
        <div class="science-list" style="margin-top:10px">${(quality.correlations || []).slice(0, 12).map((item) => `<div class="science-list-row"><div><strong>${esc(item.x)} × ${esc(item.y)}</strong><small>Pearson r = ${esc(item.pearson)} · 成对完整行 ${item.pairwise_rows}</small></div></div>`).join('') || '<div class="science-empty"><div><strong>数值列不足</strong><p>至少需要两个数值列才能计算相关性。</p></div></div>'}</div>
      </section>`;
  }

  function renderNeedDataset(label) {
    return `<section class="science-card"><div class="science-empty"><div><strong>先选择一个数据集</strong><p>${esc(label)}需要绑定具体数据版本。</p><button type="button" class="science-button science-button--primary" data-science-action="tab" data-science-tab="data">去导入或选择数据</button></div></div></section>`;
  }

  function renderPlanTab() {
    const dataset = currentDataset();
    if (!dataset) return renderNeedDataset('AI 分析方案');
    const plan = scienceState.plan;
    return `
      <section class="science-card">
        <div class="science-card-head"><div><span class="science-kicker">AI proposes · rules validate · you confirm</span><h2>AI 实验识别与分析方案</h2><p>模型只读取项目说明、列摘要和少量样本；推荐方法必须经过规则引擎校验，关键参数由你确认。</p></div></div>
        <div class="science-form-grid">
          <label class="science-field science-field--full"><span>补充实验条件 / 目的</span><textarea id="science-plan-context" maxlength="8000" placeholder="例如：同一试样重复测量 5 次，仪器分辨率为 0.01 V，需要合成 A/B 类不确定度"></textarea></label>
          <label class="science-check"><input id="science-plan-use-ai" type="checkbox" checked> 配置可用时使用当前账号模型辅助识别；失败自动回退规则方案</label>
          <div class="science-actions" style="justify-content:flex-end"><button type="button" class="science-button science-button--primary" data-science-action="generate-plan" ${scienceState.busy ? 'disabled' : ''}>${scienceState.busy === 'plan' ? '正在分析…' : '生成候选方案'}</button></div>
        </div>
      </section>
      ${plan ? `
        <section class="science-card">
          <div class="science-card-head"><div><h3>${esc(plan.experiment_type_label)}</h3><p>${esc(plan.summary)}</p></div><span class="science-pill">${esc(plan.model_mode === 'rules+ai' ? '规则 + AI' : '规则引擎')}</span></div>
          ${plan.ai_warning ? `<div class="science-error">${esc(plan.ai_warning)}</div>` : ''}
          <div class="science-success">${esc(plan.research_status || '未检查研究资料')}</div>
          ${(plan.research_sources || []).length ? `<div class="science-list" style="margin-top:12px">${plan.research_sources.map((source) => `<div class="science-list-row"><div><strong>${esc(source.filename)} · ${esc(source.locator)}</strong><small>${esc(source.excerpt)}</small></div><span class="science-pill">资料</span></div>`).join('')}</div>` : ''}
          <div class="science-plan-grid">${(plan.recommendations || []).map((recommendation, index) => renderPlanCard(recommendation, index)).join('')}</div>
        </section>
        ${(plan.questions || []).length ? `<section class="science-card"><h3>需要确认的信息</h3><div class="science-issue-list" style="margin-top:10px">${plan.questions.map((question) => `<div class="science-issue"><span class="science-pill science-pill--warn">待确认</span><div>${esc(question)}</div></div>`).join('')}</div></section>` : ''}
        ${(plan.risks || []).length ? `<section class="science-card"><h3>风险提示</h3><div class="science-issue-list" style="margin-top:10px">${plan.risks.map((risk) => `<div class="science-issue"><span class="science-pill science-pill--risk">限制</span><div>${esc(risk)}</div></div>`).join('')}</div></section>` : ''}
        <section class="science-card">
          <div class="science-card-head"><div><h3>确认并保存结构化方案</h3><p>只保存勾选的方法；参数格式错误或规则校验失败时不会保存。</p></div><button type="button" class="science-button science-button--primary" data-science-action="save-plan" ${scienceState.busy ? 'disabled' : ''}>${scienceState.busy === 'save-plan' ? '正在校验…' : '确认方案'}</button></div>
          <div class="science-success">用户确认前，AI 推荐不会执行任何计算；执行阶段仍会再次校验单位、列和参数。</div>
        </section>` : ''}
      ${renderProtocolHistory()}`;
  }

  function renderProtocolHistory() {
    const protocols = scienceState.overview?.protocols || [];
    return `
      <section class="science-card">
        <div class="science-card-head"><div><h3>分析方案版本历史</h3><p>旧方案不会被覆盖；可以查看内容并基于旧版本生成新方案。</p></div><span class="science-pill">${protocols.length} 个版本</span></div>
        ${protocols.length ? `<div class="science-list">${protocols.map((protocol) => `
          <div class="science-list-row">
            <div><strong>v${esc(protocol.version)} · ${esc(protocol.name)}</strong><small>${esc(protocol.created_at)} · ${esc(protocol.experiment_type || '未设置类型')} · ${protocol.confirmed ? '用户已确认' : '未确认'}</small></div>
            <div class="science-actions"><button type="button" class="science-button science-button--small" data-science-action="view-protocol" data-protocol-id="${attr(protocol.id)}">查看</button><button type="button" class="science-button science-button--small" data-science-action="reuse-protocol" data-protocol-id="${attr(protocol.id)}">基于此版本</button></div>
          </div>`).join('')}</div>` : '<div class="science-empty" style="margin-top:10px"><div><strong>还没有已保存方案</strong><p>确认候选方案后会在这里形成版本历史。</p></div></div>'}
        ${scienceState.viewingProtocol ? `<details open style="margin-top:12px"><summary>方案 v${esc(scienceState.viewingProtocol.version)} 内容</summary><pre class="science-code">${esc(JSON.stringify(scienceState.viewingProtocol, null, 2))}</pre></details>` : ''}
      </section>`;
  }

  function renderPlanCard(recommendation, index) {
    const id = recommendation.method_id;
    const selected = scienceState.planSelected[id] !== false;
    const draft = scienceState.planDrafts[id]
      || JSON.stringify(recommendation.suggested_parameters || {}, null, 2);
    const validation = recommendation.validation || {};
    return `
      <div class="science-plan-card" data-plan-method="${attr(id)}">
        <div class="science-card-head">
          <div><strong>${index + 1}. ${esc(recommendation.name)}</strong><p>${esc(recommendation.rationale)}</p></div>
          <label class="science-check"><input type="checkbox" id="science-plan-selected-${attr(id)}" ${selected ? 'checked' : ''}>采用</label>
        </div>
        <div class="science-actions" style="margin-bottom:8px">
          <span class="science-pill ${validation.valid ? 'science-pill--ok' : 'science-pill--warn'}">${validation.valid ? '参数可执行' : '待补充参数'}</span>
          ${(validation.warnings || []).length ? `<span class="science-pill science-pill--warn">${validation.warnings.length} 条提醒</span>` : ''}
        </div>
        <label class="science-field"><span>确认参数（JSON）</span><textarea class="science-json-input" id="science-plan-params-${attr(id)}">${esc(draft)}</textarea></label>
        ${(validation.errors || []).length ? `<p class="science-help" style="color:#984747">${validation.errors.map(esc).join('；')}</p>` : ''}
      </div>`;
  }

  function renderComputeTab() {
    const dataset = currentDataset();
    if (!dataset) return renderNeedDataset('科学计算');
    const selected = scienceState.methods.find((item) => item.id === scienceState.selectedMethodId);
    const job = scienceState.job;
    return `
      <section class="science-card">
        <div class="science-card-head"><div><span class="science-kicker">Registered methods</span><h2>计算工作台</h2><p>所有计算都从统一 MethodSpec 注册表调用，拒绝任意代码、eval/exec 和用户路径。</p></div><span class="science-pill">${scienceState.methods.length} 个已注册方法</span></div>
        <div class="science-method-grid">${scienceState.methods.map((method) => `
          <button type="button" class="science-method-card ${method.id === scienceState.selectedMethodId ? 'is-active' : ''}" style="text-align:left" data-science-action="select-method" data-method-id="${attr(method.id)}">
            <strong>${esc(method.name)}</strong><p>${esc(method.description)}</p><span class="science-pill">${esc(method.category)} · v${esc(method.version)}</span>
          </button>`).join('')}</div>
      </section>
      ${selected ? `
        <section class="science-card">
          <div class="science-card-head"><div><h3>${esc(selected.name)}</h3><p>${esc(selected.description)}</p></div><span class="science-pill">${esc(selected.category)}</span></div>
          <div class="science-success"><strong>公式：</strong>${esc(selected.formula)}<br><span class="science-help">${Object.entries(selected.formula_variables || {}).map(([key, value]) => `${esc(key)}：${esc(value)}`).join('；')}</span></div>
          <form id="science-method-form" data-method-id="${attr(selected.id)}" style="margin-top:14px">
            <div class="science-form-grid">${renderMethodFields(selected)}</div>
            <div class="science-actions" style="margin-top:14px">
              <button type="button" class="science-button" data-science-action="validate-method" ${scienceState.busy ? 'disabled' : ''}>规则校验</button>
              <button type="submit" class="science-button science-button--primary" ${scienceState.busy ? 'disabled' : ''}>${scienceState.busy === 'run-method' ? '正在提交…' : '执行真实计算'}</button>
            </div>
          </form>
          <div id="science-method-validation" style="margin-top:12px">${scienceState.validation ? renderValidation(scienceState.validation) : ''}</div>
          <details style="margin-top:14px"><summary>方法限制与单位规则</summary><p class="science-help">${esc(selected.limitations)}</p><p class="science-help">${(selected.unit_rules || []).map(esc).join('；')}</p><p class="science-help">依赖：${esc((selected.libraries || []).join(', '))}</p></details>
        </section>` : ''}
      <section class="science-card">
        <div class="science-card-head"><div><h3>任务与结果</h3><p>科学计算通过独立任务队列执行；同一数据版本、方法和参数的并发重复任务会被去重。</p></div></div>
        ${job ? renderJob(job) : '<div class="science-empty"><div><strong>选择方法并提交任务</strong><p>成功后自动生成 Analysis Run，保存数据版本、参数、依赖版本、日志与结果。</p></div></div>'}
      </section>`;
  }

  function renderMethodFields(method) {
    const schema = method.parameters_schema || {};
    const properties = schema.properties || {};
    const required = new Set(schema.required || []);
    return Object.entries(properties).map(([key, field]) => {
      const value = method.defaults?.[key];
      const label = `${key}${required.has(key) ? ' *' : ''}`;
      if (field.type === 'column') {
        return `<label class="science-field"><span>${esc(label)}</span><select data-science-param="${attr(key)}" data-science-param-type="column" ${required.has(key) ? 'required' : ''}><option value="">请选择列</option>${currentDatasetColumns().map((column) => `<option value="${attr(column)}" ${value === column ? 'selected' : ''}>${esc(column)}</option>`).join('')}</select></label>`;
      }
      if (field.type === 'array' && field.items?.type === 'column') {
        const selected = Array.isArray(value) ? value : [];
        return `<label class="science-field"><span>${esc(label)}</span><select data-science-param="${attr(key)}" data-science-param-type="columns" multiple size="5" ${required.has(key) ? 'required' : ''}>${currentDatasetColumns().map((column) => `<option value="${attr(column)}" ${selected.includes(column) ? 'selected' : ''}>${esc(column)}</option>`).join('')}</select><small class="science-help">按 Ctrl / Command 选择多个列</small></label>`;
      }
      if (field.enum) {
        return `<label class="science-field"><span>${esc(label)}</span><select data-science-param="${attr(key)}" data-science-param-type="string">${field.enum.map((item) => `<option value="${attr(item)}" ${value === item ? 'selected' : ''}>${esc(item)}</option>`).join('')}</select></label>`;
      }
      if (field.type === 'number' || field.type === 'integer') {
        return `<label class="science-field"><span>${esc(label)}</span><input data-science-param="${attr(key)}" data-science-param-type="${field.type}" type="number" step="${field.type === 'integer' ? '1' : 'any'}" value="${attr(value ?? '')}" ${field.minimum !== undefined ? `min="${attr(field.minimum)}"` : ''} ${field.maximum !== undefined ? `max="${attr(field.maximum)}"` : ''} ${required.has(key) ? 'required' : ''}></label>`;
      }
      if (field.type === 'boolean') {
        return `<label class="science-field"><span>${esc(label)}</span><span class="science-check"><input data-science-param="${attr(key)}" data-science-param-type="boolean" type="checkbox" ${value ? 'checked' : ''}>启用</span></label>`;
      }
      if (field.type === 'array' || field.type === 'object') {
        return `<label class="science-field science-field--full"><span>${esc(label)}（JSON）</span><textarea class="science-json-input" data-science-param="${attr(key)}" data-science-param-type="json">${esc(JSON.stringify(value ?? (field.type === 'array' ? [] : {}), null, 2))}</textarea></label>`;
      }
      return `<label class="science-field"><span>${esc(label)}</span><input data-science-param="${attr(key)}" data-science-param-type="string" value="${attr(value ?? '')}" ${required.has(key) ? 'required' : ''}></label>`;
    }).join('');
  }

  function renderValidation(validation) {
    return `<div class="${validation.valid ? 'science-success' : 'science-error'}"><strong>${validation.valid ? '规则校验通过' : '规则校验未通过'}</strong>${(validation.errors || []).length ? `<br>${validation.errors.map(esc).join('；')}` : ''}${(validation.warnings || []).length ? `<br><span class="science-help">${validation.warnings.map(esc).join('；')}</span>` : ''}</div>`;
  }

  function renderJob(job) {
    return `<div class="science-list"><div class="science-list-row"><div><strong>${esc(scienceMethodName(job.method_id))}</strong><small>任务 ${esc(job.id)} · Run ${esc(job.run_id || '')}</small></div><div class="science-actions">${statusPill(job.status)}${['queued','running'].includes(job.status) ? `<button type="button" class="science-button science-button--small science-button--danger" data-science-action="cancel-job" data-job-id="${attr(job.id)}">${job.cancel_requested ? '正在终止…' : '取消任务'}</button>` : ''}</div></div><div class="science-progress"><i style="--science-progress:${Number(job.progress || 0)}%"></i></div><p class="science-help">${esc(job.error || job.events?.at(-1)?.message || '任务状态由后台 Worker 更新')}</p></div>`;
  }

  function renderFiguresTab() {
    const dataset = currentDataset();
    if (!dataset) return renderNeedDataset('科学绘图');
    const active = scienceState.figures.find((item) => item.id === scienceState.activeFigureId);
    return `
      <section class="science-card">
        <div class="science-card-head"><div><span class="science-kicker">Plotly + Matplotlib</span><h2>科学绘图工作台</h2><p>网页 Plotly 交互图与 Matplotlib PNG/SVG/PDF 同步保存；误差棒必须说明含义。</p></div></div>
        <div class="science-form-grid science-form-grid--wide">
          <label class="science-field"><span>图表类型</span><select id="science-figure-type">${[['line','折线图'],['scatter','散点图'],['bar','柱状图'],['histogram','直方图'],['box','箱线图'],['pie','饼图'],['heatmap','热力图'],['correlation','相关矩阵图'],['fit','拟合曲线图'],['residual','残差图'],['errorbar','误差棒图'],['calibration','标准曲线图'],['comparison','多组数据对比图']].map(([value,label]) => `<option value="${value}">${label}</option>`).join('')}</select></label>
          <label class="science-field"><span>X 轴 / 分类</span><select id="science-figure-x"><option value="">自动 / 序号</option>${dataset.columns.map((column) => `<option value="${attr(column)}">${esc(column)}</option>`).join('')}</select></label>
          <label class="science-field"><span>Y 轴</span><select id="science-figure-y">${dataset.columns.map((column) => `<option value="${attr(column)}">${esc(column)}</option>`).join('')}</select></label>
          <label class="science-field"><span>分组</span><select id="science-figure-group"><option value="">不分组</option>${dataset.columns.map((column) => `<option value="${attr(column)}">${esc(column)}</option>`).join('')}</select></label>
          <label class="science-field"><span>误差列（误差棒图）</span><select id="science-figure-error-column"><option value="">不使用</option>${dataset.columns.map((column) => `<option value="${attr(column)}">${esc(column)}</option>`).join('')}</select></label>
          <label class="science-field"><span>误差含义</span><select id="science-figure-error-type"><option value="">请选择</option><option value="标准差 SD">标准差 SD</option><option value="标准误 SE">标准误 SE</option><option value="标准不确定度 u">标准不确定度 u</option><option value="扩展不确定度 U">扩展不确定度 U</option></select></label>
          <label class="science-field"><span>图表标题</span><input id="science-figure-title" placeholder="科研图表"></label>
          <label class="science-field"><span>X 轴名称</span><input id="science-figure-x-label" placeholder="继承列名"></label>
          <label class="science-field"><span>Y 轴名称</span><input id="science-figure-y-label" placeholder="继承列名"></label>
          <label class="science-field"><span>颜色</span><input id="science-figure-color" type="color" value="#2f6f78"></label>
          <label class="science-field"><span>点形状</span><select id="science-figure-marker"><option value="circle">圆点</option><option value="square">方块</option><option value="diamond">菱形</option><option value="triangle-up">三角</option></select></label>
          <label class="science-field"><span>线型</span><select id="science-figure-line"><option value="solid">实线</option><option value="dash">虚线</option><option value="dot">点线</option></select></label>
          <label class="science-field"><span>图例位置</span><select id="science-figure-legend"><option value="top">顶部</option><option value="right">右侧</option><option value="bottom">底部</option><option value="left">左侧</option></select></label>
          <label class="science-field"><span>图例显示</span><select id="science-figure-legend-enabled"><option value="true">显示</option><option value="false">隐藏</option></select></label>
          <label class="science-field"><span>关联 Analysis Run（拟合/残差）</span><select id="science-figure-run"><option value="">不关联</option>${scienceState.runs.filter((run) => run.status === 'succeeded').map((run) => `<option value="${attr(run.id)}">${esc(scienceMethodName(run.method_id))} · ${esc(run.id)}</option>`).join('')}</select></label>
          <label class="science-field"><span>图表宽度</span><input id="science-figure-width" type="number" min="480" max="1800" value="900"></label>
          <label class="science-field"><span>图表高度</span><input id="science-figure-height" type="number" min="320" max="1200" value="520"></label>
          <label class="science-field"><span>字体大小</span><input id="science-figure-font-size" type="number" min="9" max="28" value="13"></label>
          <label class="science-field"><span>网格</span><select id="science-figure-grid"><option value="true">显示</option><option value="false">隐藏</option></select></label>
          <label class="science-field"><span>分辨率 DPI</span><input id="science-figure-dpi" type="number" min="72" max="600" value="200"></label>
          <div class="science-field"><span>生成</span><button type="button" class="science-button science-button--primary" data-science-action="generate-figure" ${scienceState.busy ? 'disabled' : ''}>${scienceState.busy === 'figure' ? '正在绘图…' : '生成并保存'}</button></div>
        </div>
      </section>
      <section class="science-card">
        <div class="science-card-head"><div><h3>${esc(active?.name || '交互预览')}</h3><p>${active ? `${esc(active.chart_type)} · ${esc(active.created_at)}` : '生成图表后显示 Plotly 交互预览。'}</p></div>${active ? renderFigureLinks(active) : ''}</div>
        <div id="science-plot" class="science-plot" data-figure-id="${attr(active?.id || '')}"><div class="science-plot-fallback">${active ? '正在加载 Plotly 图表…' : '尚无活动图表'}</div></div>
      </section>
      <section class="science-card">
        <h3>已保存图表</h3>
        ${scienceState.figures.length ? `<div class="science-figure-grid" style="margin-top:10px">${scienceState.figures.map((figure) => `<div class="science-figure-card"><strong>${esc(figure.name)}</strong><p>${esc(figure.chart_type)} · ${esc(figure.created_at)}</p><div class="science-actions"><button type="button" class="science-button science-button--small" data-science-action="select-figure" data-figure-id="${attr(figure.id)}">查看</button><button type="button" class="science-button science-button--small science-button--danger" data-science-action="delete-figure" data-figure-id="${attr(figure.id)}">删除</button></div></div>`).join('')}</div>` : '<div class="science-empty" style="margin-top:10px"><div><strong>还没有图表</strong><p>选择类型和字段后生成第一张科研图。</p></div></div>'}
      </section>`;
  }

  function renderFigureLinks(figure) {
    return `<div class="science-actions">${(figure.artifacts || []).map((artifact) => `<a class="science-button science-button--small" href="${SCIENCE_API}/projects/${encodeURIComponent(scienceState.projectId)}/artifacts/${encodeURIComponent(artifact.id)}/download">${esc((artifact.kind || '').replace('figure_', '').toUpperCase())}</a>`).join('')}</div>`;
  }

  function renderRunsTab() {
    const active = scienceState.runs.find((item) => item.id === scienceState.activeRunId);
    const completed = scienceState.runs.filter((run) => run.status === 'succeeded');
    return `
      <section class="science-card">
        <div class="science-card-head"><div><span class="science-kicker">Reproducible execution</span><h2>Analysis Run 分析记录</h2><p>数据版本、方法版本、参数、单位、依赖、日志、图表和结果均可追溯。</p></div><button type="button" class="science-button" data-science-action="reload-runs">刷新</button></div>
        ${scienceState.runs.length ? `<div class="science-list">${scienceState.runs.map((run) => `
          <button type="button" class="science-list-row ${run.id === scienceState.activeRunId ? 'is-active' : ''}" style="text-align:left" data-science-action="select-run" data-run-id="${attr(run.id)}">
            <div><strong>${esc(scienceMethodName(run.method_id))}</strong><small>${esc(run.id)} · ${esc(run.dataset_name || '数据集')} v${esc(run.version_no || '')} · ${esc(run.created_at)}</small></div>${statusPill(run.status)}
          </button>`).join('')}</div>` : '<div class="science-empty"><div><strong>还没有 Analysis Run</strong><p>每次计算都会自动创建独立运行记录。</p></div></div>'}
      </section>
      ${active ? `
        <section class="science-card">
          <div class="science-card-head"><div><h3>${esc(scienceMethodName(active.method_id))}</h3><p>${esc(active.id)} · ${esc(active.status)}</p></div><div class="science-actions"><button type="button" class="science-button" data-science-action="rerun-run" data-run-id="${attr(active.id)}">按相同口径重跑</button><button type="button" class="science-button" data-science-action="explain-run" data-run-id="${attr(active.id)}">${scienceState.busy === 'explain' ? '正在解释…' : '生成结果解释'}</button><button type="button" class="science-button science-button--primary" data-science-action="use-run-report" data-run-id="${attr(active.id)}">写入报告</button></div></div>
          <div class="science-form-grid">
            <label class="science-field"><span>数据版本</span><input value="${attr(active.dataset_version_id)}" disabled></label>
            <label class="science-field"><span>方法版本</span><input value="${attr(active.method_version)}" disabled></label>
            <label class="science-field"><span>开始时间</span><input value="${attr(active.started_at || '')}" disabled></label>
            <label class="science-field"><span>结束时间</span><input value="${attr(active.finished_at || '')}" disabled></label>
          </div>
          <h4 style="margin-top:16px">参数与单位</h4><pre class="science-code">${esc(JSON.stringify({ parameters: active.parameters, units: active.units, dependencies: active.dependencies }, null, 2))}</pre>
          <h4 style="margin-top:16px">结果解释</h4><div class="science-success">${esc(active.explanation || '尚未生成结果解释。')}</div>
          <h4 style="margin-top:16px">真实计算结果</h4><pre class="science-code">${esc(JSON.stringify(active.results || {}, null, 2))}</pre>
          <details style="margin-top:12px"><summary>执行日志</summary><pre class="science-code">${esc(active.log_text || '暂无日志')}</pre></details>
        </section>
        <section class="science-card">
          <div class="science-card-head"><div><h3>对比两次分析</h3><p>对比方法、数据版本、参数和结果数值差异。</p></div></div>
          <div class="science-form-grid science-form-grid--wide">
            <label class="science-field"><span>左 Run</span><select id="science-compare-left">${completed.map((run) => `<option value="${attr(run.id)}" ${run.id === active.id ? 'selected' : ''}>${esc(run.id)} · ${esc(scienceMethodName(run.method_id))}</option>`).join('')}</select></label>
            <label class="science-field"><span>右 Run</span><select id="science-compare-right">${completed.map((run) => `<option value="${attr(run.id)}">${esc(run.id)} · ${esc(scienceMethodName(run.method_id))}</option>`).join('')}</select></label>
            <div class="science-field"><span>执行</span><button type="button" class="science-button" data-science-action="compare-runs" ${completed.length < 2 ? 'disabled' : ''}>对比</button></div>
          </div>
          ${scienceState.compare ? `<pre class="science-code" style="margin-top:12px">${esc(JSON.stringify(scienceState.compare, null, 2))}</pre>` : ''}
        </section>` : ''}`;
  }

  function renderResearchTab() {
    return `
      <section class="science-card">
        <div class="science-card-head"><div><span class="science-kicker">Project evidence</span><h2>研究资料与证据</h2><p>PDF、DOCX、TXT、Markdown 和图片与项目关联；文字可被 Agent 搜索，图片暂标记待 OCR。</p></div><label class="science-button science-button--primary">上传资料<input id="science-asset-file" type="file" accept=".pdf,.docx,.txt,.md,.png,.jpg,.jpeg,.webp" hidden ${scienceState.busy ? 'disabled' : ''}></label></div>
        <div class="science-form-grid">
          <label class="science-field science-field--full"><span>在项目资料中搜索</span><input id="science-asset-query" placeholder="输入仪器、实验条件或方法关键词"></label>
          <div class="science-field"><span>搜索</span><button type="button" class="science-button" data-science-action="search-assets" ${scienceState.busy ? 'disabled' : ''}>检索证据</button></div>
        </div>
        ${scienceState.assetSearch ? `<div class="science-list" style="margin-top:12px">${scienceState.assetSearch.results.map((item) => `<div class="science-list-row"><div><strong>${esc(item.filename)}</strong><small>${esc(item.excerpt || '没有可检索文字')}</small></div><span class="science-pill">相关度 ${item.score}</span></div>`).join('') || '<div class="science-success">没有匹配片段。</div>'}</div>` : ''}
      </section>
      <section class="science-card">
        <h3>项目资料</h3>
        ${scienceState.assets.length ? `<div class="science-list" style="margin-top:10px">${scienceState.assets.map((asset) => `<div class="science-list-row"><div><strong>${esc(asset.original_name)}</strong><small>${esc(asset.kind)} · ${formatBytes(asset.size_bytes)} · ${esc(asset.extracted_text ? `${asset.extracted_text.length} 个可检索字符` : '暂无可检索文字')}${asset.metadata?.ocr_pending ? ' · OCR 待处理' : ''}</small></div><div class="science-actions"><button type="button" class="science-button science-button--small" data-science-action="open-ocr" data-asset-id="${attr(asset.id)}">OCR / 校对</button><a class="science-button science-button--small" href="${SCIENCE_API}/projects/${encodeURIComponent(scienceState.projectId)}/assets/${encodeURIComponent(asset.id)}/download">下载</a><button type="button" class="science-button science-button--small science-button--danger" data-science-action="delete-asset" data-asset-id="${attr(asset.id)}">删除</button></div></div>`).join('')}</div>` : '<div class="science-empty" style="margin-top:10px"><div><strong>还没有研究资料</strong><p>上传实验指导书、仪器说明、文献或实验记录，供 AI 规划和 Agent 工具引用。</p></div></div>'}
      </section>`;
  }

  function renderReportsTab() {
    const completed = scienceState.runs.filter((run) => run.status === 'succeeded');
    const selected = new Set(scienceState.reportSelectedRunIds || []);
    return `
      <section class="science-card">
        <div class="science-card-head"><div><span class="science-kicker">Report from saved evidence</span><h2>报告与成果导出</h2><p>单次或多次报告只使用明确勾选的 Analysis Run；项目汇总必须由用户显式选择。</p></div></div>
        <div class="science-form-grid science-form-grid--wide">
          <label class="science-field"><span>报告类型</span><select id="science-report-type"><option value="full">实验分析完整报告</option><option value="quality">数据质量报告</option><option value="run">计算结果报告</option><option value="fit">拟合结果报告</option><option value="calibration">化学标准曲线报告</option><option value="uncertainty">不确定度报告</option></select></label>
          <label class="science-field"><span>标题</span><input id="science-report-title" value="${attr(currentProject()?.name || '科研分析')}" maxlength="180"></label>
          <label class="science-field"><span>格式</span><select id="science-report-format"><option value="docx">DOCX</option><option value="pdf">PDF</option><option value="md">Markdown</option></select></label>
          <div class="science-field"><span>生成</span><button type="button" class="science-button science-button--primary" data-science-action="create-report" ${scienceState.busy ? 'disabled' : ''}>${scienceState.busy === 'report' ? '正在生成…' : '生成报告'}</button></div>
        </div>
        <div style="margin-top:14px">
          <label class="science-check"><input id="science-report-all-runs" type="checkbox" ${scienceState.reportIncludeAllRuns ? 'checked' : ''}> 项目汇总报告：显式使用全部成功 Analysis Run</label>
          ${!scienceState.reportIncludeAllRuns ? `<div class="science-list" style="margin-top:10px">${completed.length ? completed.map((run) => `<label class="science-list-row" style="cursor:pointer"><div><strong>${esc(scienceMethodName(run.method_id))}</strong><small>${esc(run.id)} · ${esc(run.dataset_name || '数据集')} v${esc(run.version_no || '')} · ${esc(run.created_at)}</small></div><input type="checkbox" data-report-run="${attr(run.id)}" ${selected.has(run.id) ? 'checked' : ''}></label>`).join('') : '<div class="science-success">当前没有成功 Analysis Run；只能生成数据质量报告。</div>'}</div>` : ''}
        </div>
      </section>
      <section class="science-card">
        <h3>已生成报告</h3>
        ${scienceState.reports.length ? `<div class="science-list" style="margin-top:10px">${scienceState.reports.map((report) => `<div class="science-list-row" data-science-report-id="${attr(report.id)}"><div><strong>${esc(report.title)}</strong><small>${esc(report.report_type)} · ${esc(report.scope || 'legacy')} · ${esc(report.output_format.toUpperCase())} · Runs: ${(report.run_ids || []).map(esc).join(', ') || '无'} · ${esc(report.created_at)}</small></div><div class="science-actions"><button type="button" class="science-button science-button--small" data-science-action="view-report" data-report-id="${attr(report.id)}">查看</button><a class="science-button science-button--small" href="${SCIENCE_API}/projects/${encodeURIComponent(scienceState.projectId)}/reports/${encodeURIComponent(report.id)}/download">下载</a><button type="button" class="science-button science-button--small science-button--danger" data-science-action="delete-report" data-report-id="${attr(report.id)}">删除</button></div></div>`).join('')}</div>` : '<div class="science-empty" style="margin-top:10px"><div><strong>还没有报告</strong><p>至少完成一次数据质量检查后可生成质量报告；计算报告需要成功 Analysis Run。</p></div></div>'}
      </section>`;
  }

  function renderRecycleTab() {
    return `
      <section class="science-card">
        <div class="science-card-head"><div><span class="science-kicker">Recoverable archive</span><h2>科研回收站</h2><p>项目、数据集、报告、图表和研究资料采用可恢复归档；历史 Analysis Run 不随数据集归档而删除。</p></div><button type="button" class="science-button" data-science-action="reload-recycle">刷新</button></div>
        ${scienceState.recycle.length ? `<div class="science-list">${scienceState.recycle.map((item) => `<div class="science-list-row"><div><strong>${esc(item.name)}</strong><small>${esc(item.entity_type)} · 项目：${esc(item.project_name)} · ${esc(item.deleted_at)}${item.reason ? ` · ${esc(item.reason)}` : ''}</small></div><div class="science-actions"><button type="button" class="science-button science-button--small" data-science-action="restore-recycle" data-entity-type="${attr(item.entity_type)}" data-entity-id="${attr(item.entity_id)}" data-project-id="${attr(item.project_id)}">恢复</button><button type="button" class="science-button science-button--small science-button--danger" data-science-action="purge-recycle" data-entity-type="${attr(item.entity_type)}" data-entity-id="${attr(item.entity_id)}" data-project-id="${attr(item.project_id)}">永久清理</button></div></div>`).join('')}</div>` : '<div class="science-empty"><div><strong>回收站为空</strong><p>归档的数据集、报告和项目会显示在这里。</p></div></div>'}
      </section>`;
  }

  async function loadInitial() {
    if (scienceState.loading) return;
    scienceState.loading = true;
    scienceState.error = '';
    try {
      const [projects, methods, capabilities, catalog, templatesResult, publicTemplatesResult, accountResponse] = await Promise.all([
        api('/projects'),
        api('/methods'),
        api('/capabilities'),
        api('/catalog?limit=50'),
        api('/templates?limit=50').catch(() => null),
        api('/templates/public?limit=50').catch(() => null),
        fetch('/api/v1/experience/me', { credentials: 'same-origin' }),
      ]);
      scienceState.projects = projects.items || [];
      scienceState.experimentTypes = projects.experiment_types || [];
      scienceState.methods = methods.items || [];
      scienceState.methodCategories = methods.categories || [];
      scienceState.capabilities = capabilities;
      scienceState.catalog = catalog;
      scienceState.templates = templatesResult || { items: [], total: 0 };
      scienceState.publicTemplates = publicTemplatesResult || { items: [], total: 0 };
      scienceState.account = accountResponse.ok
        ? await accountResponse.json()
        : null;
      if (publicTemplatesResult === null) {
        scienceState.partialWarning = '公开模板库暂时不可用，实验库仍可正常使用。';
      } else {
        scienceState.partialWarning = '';
      }
      const initialTemplate = scienceState.publicTemplates.items?.[0]
        || scienceState.templates.items?.[0];
      if (!scienceState.selectedTemplateId && initialTemplate) {
        scienceState.selectedTemplateId = initialTemplate.id;
        scienceState.selectedTemplate = initialTemplate;
      }
      if (!scienceState.selectedMethodId && scienceState.methods.length) {
        scienceState.selectedMethodId = scienceState.methods[0].id;
      }
      const storedExists = scienceState.projects.some((item) => item.id === scienceState.projectId);
      if (!storedExists) {
        scienceState.projectId = scienceState.projects[0]?.id || '';
      }
      if (scienceState.projectId) await loadProject();
      if (
        scienceState.capabilities?.moderation_access
        || scienceState.account?.role === 'admin'
      ) {
        await loadModerationQueue();
      }
      scienceState.ready = true;
    } catch (error) {
      scienceState.error = error.message;
    } finally {
      scienceState.loading = false;
      rerender();
    }
  }

  async function loadProject() {
    if (!scienceState.projectId) {
      scienceState.overview = null;
      return;
    }
    scienceState.loading = true;
    const overview = await api(`/projects/${encodeURIComponent(scienceState.projectId)}`);
    scienceState.overview = overview;
    scienceState.experimentTypes = overview.experiment_types || scienceState.experimentTypes;
    scienceState.figures = overview.figures || [];
    scienceState.assets = overview.assets || [];
    scienceState.reports = overview.reports || [];
    scienceState.viewingReport = null;
    scienceState.viewingProtocol = null;
    scienceState.jobs = overview.jobs || [];
    if (!scienceState.activeFigureId || !scienceState.figures.some((item) => item.id === scienceState.activeFigureId)) {
      scienceState.activeFigureId = scienceState.figures[0]?.id || '';
    }
    const datasets = overview.datasets || [];
    if (!datasets.some((item) => item.id === scienceState.activeDatasetId)) {
      scienceState.activeDatasetId = datasets[0]?.id || '';
    }
    if (scienceState.activeDatasetId) {
      await loadDataset(scienceState.activeDatasetId, false);
    } else {
      scienceState.datasetDetail = null;
      scienceState.preview = null;
      scienceState.quality = null;
    }
    scienceState.loading = false;
  }

  async function openDeepLink(params) {
    if (!scienceState.ready) {
      await loadInitial();
      for (
        let attempt = 0;
        attempt < 50 && !scienceState.ready && scienceState.loading;
        attempt += 1
      ) {
        await new Promise((resolve) => window.setTimeout(resolve, 100));
      }
    }
    if (params.project) {
      const exists = scienceState.projects.some(
        (item) => item.id === params.project,
      );
      if (!exists) {
        notify("科研项目不存在、已删除或不属于当前用户。");
        return false;
      }
      scienceState.projectId = params.project;
      scienceState.surface = 'projects';
      localStorage.setItem(SCIENCE_STORAGE_KEY, scienceState.projectId);
      localStorage.setItem(SCIENCE_SURFACE_KEY, scienceState.surface);
      await loadProject();
    }
    if (!scienceState.projectId) {
      notify("还没有可打开的科研项目。");
      return false;
    }
    if (params.run) {
      scienceState.tab = "runs";
      await loadRuns();
      if (!scienceState.runs.some((item) => item.id === params.run)) {
        notify("分析记录不存在、已删除或不属于当前用户。");
        return false;
      }
      scienceState.activeRunId = params.run;
      rerender();
      window.requestAnimationFrame(() => {
        document
          .querySelector(`[data-run-id="${CSS.escape(params.run)}"]`)
          ?.scrollIntoView({ behavior: "smooth", block: "center" });
      });
      return true;
    }
    if (params.report) {
      scienceState.tab = "reports";
      rerender();
      window.requestAnimationFrame(() => {
        document
          .querySelector(`[data-science-report-id="${CSS.escape(params.report)}"]`)
          ?.scrollIntoView({ behavior: "smooth", block: "center" });
      });
      return true;
    }
    if (params.tab) {
      await ensureTab(params.tab);
    } else {
      rerender();
    }
    return true;
  }

  async function loadCatalog(query = scienceState.catalogQuery, category = scienceState.catalogCategory) {
    scienceState.catalogLoading = true;
    scienceState.error = '';
    rerender();
    try {
      const params = new URLSearchParams({
        q: query || '',
        category: category || '',
        limit: '50',
      });
      scienceState.catalog = await api(`/catalog?${params}`);
      scienceState.catalogQuery = query || '';
      scienceState.catalogCategory = category || '';
      scienceState.selectedExperiment = null;
    } catch (error) {
      errorMessage(error);
    } finally {
      scienceState.catalogLoading = false;
      rerender();
      window.requestAnimationFrame(renderKaTeX);
    }
  }

  async function openExperiment(slug) {
    scienceState.busy = 'experiment';
    rerender();
    try {
      scienceState.selectedExperiment = await api(`/catalog/${encodeURIComponent(slug)}`);
      loadPlanckWorksheet(scienceState.selectedExperiment.slug);
      scienceState.textbookAsset = null;
      scienceState.textbookExcerpts = null;
      scienceState.textbookSummary = null;
    } catch (error) {
      errorMessage(error);
    } finally {
      scienceState.busy = '';
      rerender();
      window.requestAnimationFrame(renderKaTeX);
    }
  }

  function collectPlanckWorksheetRows() {
    const complete = [];
    const errors = [];
    let ignored = 0;
    (scienceState.planckLab.rows || []).forEach((row, index) => {
      const wavelengthText = String(row.wavelength_nm ?? '').trim();
      const voltageText = String(row.stopping_voltage_v ?? '').trim();
      if (!wavelengthText && !voltageText) {
        ignored += 1;
        return;
      }
      if (!wavelengthText || !voltageText) {
        errors.push(`第 ${index + 1} 行只填写了一部分，请补全或删除该行。`);
        return;
      }
      const wavelength = Number(wavelengthText);
      const voltage = Number(voltageText);
      if (!Number.isFinite(wavelength) || wavelength <= 0) {
        errors.push(`第 ${index + 1} 行的波长必须是大于 0 的数字。`);
        return;
      }
      if (!Number.isFinite(voltage)) {
        errors.push(`第 ${index + 1} 行的截止电压不是有效数字。`);
        return;
      }
      complete.push({
        wavelength_nm: wavelength,
        stopping_voltage_v: voltage,
      });
    });
    return { complete, errors, ignored };
  }

  async function calculatePlanckWorksheet() {
    const lab = scienceState.planckLab;
    if (!lab.slug) return;
    const collected = collectPlanckWorksheetRows();
    if (collected.errors.length) {
      lab.error = collected.errors[0];
      lab.notice = collected.errors.length > 1
        ? `另外还有 ${collected.errors.length - 1} 处格式问题。`
        : '';
      rerender();
      return;
    }
    if (collected.complete.length < 2) {
      lab.error = '至少需要两条完整的原始测量记录。';
      rerender();
      return;
    }
    lab.loading = true;
    lab.error = '';
    lab.notice = collected.ignored
      ? `已忽略 ${collected.ignored} 个完全空白的行。`
      : '';
    rerender();
    try {
      const result = await api(
        `/catalog/${encodeURIComponent(lab.slug)}/plot`,
        {
          method: 'POST',
          body: JSON.stringify({
            rows: collected.complete,
            title: '截止电压与入射光频率呈线性关系',
            data_status: '你的原始测量数据',
          }),
        },
      );
      if (collected.ignored) {
        result.analysis.warnings = [
          `计算时忽略了 ${collected.ignored} 个完全空白的行。`,
          ...(result.analysis.warnings || []),
        ];
      }
      revokePlanckPreview();
      lab.result = result;
      lab.previewUrl = URL.createObjectURL(
        new Blob([result.svg], { type: 'image/svg+xml' }),
      );
      lab.dirty = false;
      savePlanckWorksheet();
      notify('已根据当前数据重新计算并绘图。');
    } catch (error) {
      lab.error = error?.message || String(error);
    } finally {
      lab.loading = false;
      rerender();
    }
  }

  function addPlanckRow() {
    const lab = scienceState.planckLab;
    if (!lab.slug || lab.rows.length >= 500) {
      notify('一次最多录入 500 行。');
      return;
    }
    lab.rows.push(newPlanckRow());
    markPlanckWorksheetDirty();
    rerender();
    window.requestAnimationFrame(() => {
      const inputs = document.querySelectorAll(
        '.science-planck-table tbody tr:last-child [data-planck-field="wavelength_nm"]',
      );
      inputs[0]?.focus();
    });
  }

  function deletePlanckRow(rowId) {
    const lab = scienceState.planckLab;
    lab.rows = lab.rows.filter((row) => row.id !== rowId);
    if (!lab.rows.length) lab.rows = [newPlanckRow()];
    markPlanckWorksheetDirty();
    rerender();
  }

  function clearPlanckWorksheet() {
    if (!window.confirm('清空当前实验数据草稿？这不会删除已下载的文件。')) return;
    scienceState.planckLab.rows = [newPlanckRow(), newPlanckRow(), newPlanckRow()];
    markPlanckWorksheetDirty();
    rerender();
  }

  async function loadPlanckExample() {
    const lab = scienceState.planckLab;
    if (!lab.slug) return;
    lab.loading = true;
    lab.error = '';
    rerender();
    try {
      const response = await fetch(
        '/static/science-assets/planck_demo_measurements.csv',
        { credentials: 'same-origin' },
      );
      if (!response.ok) throw new Error('示例数据加载失败。');
      lab.rows = parsePlanckCsv(await response.text());
      markPlanckWorksheetDirty();
      lab.notice = `已载入 ${lab.rows.length} 条示例记录，点击“计算并重新绘图”生成图表。`;
    } catch (error) {
      lab.error = error?.message || String(error);
    } finally {
      lab.loading = false;
      rerender();
    }
  }

  function planckCsvText() {
    const lines = ['波长 / nm,频率 / 10^14 Hz,截止电压 U0 / V'];
    (scienceState.planckLab.rows || []).forEach((row) => {
      const wavelength = Number(row.wavelength_nm);
      const voltage = Number(row.stopping_voltage_v);
      if (!Number.isFinite(wavelength) || !Number.isFinite(voltage)) return;
      lines.push(
        [
          wavelength.toFixed(4),
          wavelengthToFrequency(wavelength),
          voltage.toFixed(6),
        ].join(','),
      );
    });
    return `${lines.join('\n')}\n`;
  }

  function downloadPlanckCsv() {
    const text = planckCsvText();
    if (text.trim().split('\n').length < 2) {
      notify('当前没有可下载的完整测量记录。');
      return;
    }
    const url = URL.createObjectURL(new Blob([text], { type: 'text/csv;charset=utf-8' }));
    const link = document.createElement('a');
    link.href = url;
    link.download = '普朗克常数_原始测量记录.csv';
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 500);
  }

  async function importPlanckCsv(file) {
    if (!file || !scienceState.planckLab.slug) return;
    try {
      const rows = parsePlanckCsv(await file.text());
      scienceState.planckLab.rows = rows;
      markPlanckWorksheetDirty();
      scienceState.planckLab.notice = `已导入 ${rows.length} 条测量记录。`;
      rerender();
    } catch (error) {
      scienceState.planckLab.error = error?.message || String(error);
      rerender();
    }
  }

  function updatePlanckInput(input) {
    const lab = scienceState.planckLab;
    const rowElement = input.closest('[data-planck-row-id]');
    const row = lab.rows.find((item) => item.id === rowElement?.dataset.planckRowId);
    const field = input.dataset.planckField;
    if (!row || !field) return;
    row[field] = input.value;
    if (field === 'wavelength_nm') {
      const frequency = rowElement.querySelector('[data-planck-frequency]');
      if (frequency) frequency.textContent = wavelengthToFrequency(input.value);
    }
    const hadResult = Boolean(lab.result);
    markPlanckWorksheetDirty();
    if (hadResult) {
      document.querySelector('.science-planck-result')?.remove();
      const preview = document.querySelector('.science-planck-preview img');
      if (preview?.dataset.staticSrc) preview.src = preview.dataset.staticSrc;
    }
    const stateLabel = document.querySelector('.science-planck-draft-state');
    if (stateLabel) {
      stateLabel.textContent = '有未计算修改';
      stateLabel.classList.remove('is-calculated');
      stateLabel.classList.add('is-dirty');
    }
    const previewLabel = document.querySelector('.science-planck-preview-label');
    if (previewLabel) previewLabel.textContent = '数据待重新计算';
  }

  async function loadTemplates() {
    const [mine, publicTemplates] = await Promise.all([
      api('/templates?limit=50'),
      api('/templates/public?limit=50'),
    ]);
    scienceState.templates = mine;
    scienceState.publicTemplates = publicTemplates;
    if (
      scienceState.capabilities?.moderation_access
      || scienceState.account?.role === 'admin'
    ) {
      await loadModerationQueue(false);
    }
    if (
      scienceState.selectedTemplateId
      && ![
        ...(scienceState.templates.items || []),
        ...(scienceState.publicTemplates.items || []),
      ].some((item) => item.id === scienceState.selectedTemplateId)
    ) {
      scienceState.selectedTemplateId = scienceState.templates.items?.[0]?.id || '';
    }
    scienceState.selectedTemplate = [
      ...(scienceState.templates.items || []),
      ...(scienceState.publicTemplates.items || []),
    ]
      .find((item) => item.id === scienceState.selectedTemplateId) || null;
    rerender();
  }

  async function loadModerationQueue(renderAfter = true) {
    if (
      !scienceState.capabilities?.moderation_access
      && scienceState.account?.role !== 'admin'
    ) return;
    const [queue, stats, experiments, experimentStats] = await Promise.all([
      api('/templates/moderation/pending'),
      api('/templates/moderation/stats'),
      api('/catalog/moderation/pending'),
      api('/catalog/moderation/stats'),
    ]);
    scienceState.moderationQueue = queue;
    scienceState.moderationStats = stats;
    scienceState.moderationExperiments = experiments;
    scienceState.moderationExperimentStats = experimentStats;
    if (renderAfter) rerender();
  }

  async function submitTemplateForReview(templateId) {
    try {
      const template = await api(
        `/templates/${encodeURIComponent(templateId)}/submit`,
        { method: 'POST' },
      );
      await loadTemplates();
      scienceState.selectedTemplateId = template.id;
      scienceState.selectedTemplate = template;
      notify('模板已提交公开审核。通过后会进入公开模板库。');
      rerender();
    } catch (error) {
      errorMessage(error);
    }
  }

  async function precheckTemplate(templateId) {
    try {
      const result = await api(
        `/templates/${encodeURIComponent(templateId)}/ai-review`,
        {
          method: 'POST',
          body: JSON.stringify({ use_ai: true }),
        },
      );
      scienceState.selectedTemplate = {
        ...(scienceState.selectedTemplate || {}),
        ai_review: result,
      };
      await loadModerationQueue(false);
      notify('AI/规则预审已完成，请由管理员作最终决定。');
      rerender();
    } catch (error) {
      errorMessage(error);
    }
  }

  async function reviewTemplate(templateId, approved) {
    const note = window.prompt(
      approved ? '通过说明（可选）' : '请填写不通过原因',
      approved ? '模板结构确认无误' : '',
    );
    if (note === null || (!approved && !note.trim())) return;
    try {
      await api(`/templates/${encodeURIComponent(templateId)}/review`, {
        method: 'POST',
        body: JSON.stringify({ approved, note }),
      });
      await loadTemplates();
      await loadModerationQueue(false);
      notify(approved ? '模板已通过并发布。' : '模板已退回提交者。');
      rerender();
    } catch (error) {
      errorMessage(error);
    }
  }

  async function submitExperimentForReview(slug) {
    try {
      const experiment = await api(
        `/catalog/${encodeURIComponent(slug)}/submit`,
        { method: 'POST' },
      );
      scienceState.selectedExperiment = experiment;
      await loadCatalog(scienceState.catalogQuery, scienceState.catalogCategory);
      scienceState.selectedExperiment = experiment;
      notify('实验包已提交公开审核，通过后会进入公共实验库。');
      rerender();
    } catch (error) {
      errorMessage(error);
    }
  }

  async function reviewExperiment(experimentId, approved) {
    const note = window.prompt(
      approved ? '通过说明（可选）' : '请填写不通过原因',
      approved ? '实验包规范与内容确认无误' : '',
    );
    if (note === null || (!approved && !note.trim())) return;
    try {
      await api(`/catalog/${encodeURIComponent(experimentId)}/review`, {
        method: 'POST',
        body: JSON.stringify({ approved, note }),
      });
      await loadCatalog(scienceState.catalogQuery, scienceState.catalogCategory);
      await loadModerationQueue(false);
      notify(approved ? '实验包已发布到公共实验库。' : '实验包已退回提交者。');
      rerender();
    } catch (error) {
      errorMessage(error);
    }
  }

  async function changeSurface(surface) {
    if (!SCIENCE_SURFACES.some(([id]) => id === surface)) return;
    scienceState.surface = surface;
    localStorage.setItem(SCIENCE_SURFACE_KEY, surface);
    scienceState.error = '';
    if (surface === 'templates') {
      try {
        await loadTemplates();
      } catch (error) {
        errorMessage(error);
      }
    }
    rerender();
  }

  async function startExperimentProject(slug, { stayInCatalog = false } = {}) {
    const item = scienceState.selectedExperiment
      || (scienceState.catalog?.items || []).find((entry) => entry.slug === slug);
    if (!item) return;
    const response = await api('/projects', {
      method: 'POST',
      body: JSON.stringify({
        name: item.title,
        description: item.summary,
        subject: item.discipline,
        experiment_type: item.discipline.includes('物理') ? 'physics' : 'other',
        objective: item.summary,
        metadata: { experiment_slug: item.slug },
      }),
    });
    scienceState.projects = [response, ...scienceState.projects];
    scienceState.projectId = response.id;
    scienceState.textbookProjectId = response.id;
    localStorage.setItem(SCIENCE_STORAGE_KEY, response.id);
    await loadProject();
    if (!stayInCatalog) {
      scienceState.surface = 'projects';
      localStorage.setItem(SCIENCE_SURFACE_KEY, scienceState.surface);
    }
    notify(`已创建实验项目“${response.name}”`);
    rerender();
  }

  async function startExperimentAi(slug) {
    const experiment = scienceState.selectedExperiment
      || await api(`/catalog/${encodeURIComponent(slug)}`);
    const context = {
      experiment_slug: experiment.slug,
      title: experiment.title,
      code: experiment.source_meta?.code || '',
      category: experiment.category,
      summary: experiment.summary,
      principles: experiment.principles_markdown,
      formulas: experiment.formulas,
      data_requirements: experiment.data_requirements,
      discussion: experiment.discussion,
    };
    localStorage.setItem(
      'studyforge-science-ai-context',
      JSON.stringify(context),
    );
    window.StudyForgeNavigate?.('#/ai-chat');
    notify('已带入当前实验上下文，可以把具体测量问题继续告诉 AI。');
    window.setTimeout(() => {
      const input = document.getElementById('ai-chat-input');
      if (!input) return;
      const formulaText = (experiment.formulas || [])
        .map((formula) => `${formula.label}：${formula.latex}`)
        .join('；');
      const requirements = (experiment.data_requirements || []).join('；');
      input.value = [
        `我正在做「${experiment.title}」（实验编号 ${experiment.source_meta?.code || '未编号'}）。`,
        `实验摘要：${experiment.summary}`,
        `关键公式：${formulaText}`,
        `数据要求：${requirements}`,
        '请基于以上实验语境，先帮我梳理测量步骤、需要记录的变量，以及最容易出错的环节。不要编造我尚未提供的测量结果。',
      ].join('\n');
      input.dispatchEvent(new Event('input', { bubbles: true }));
      input.focus();
    }, 500);
  }

  async function ensureTextbookProject() {
    if (scienceState.textbookProjectId) return scienceState.textbookProjectId;
    if (scienceState.projectId) {
      scienceState.textbookProjectId = scienceState.projectId;
      return scienceState.projectId;
    }
    await startExperimentProject(
      scienceState.selectedExperiment?.slug || '',
      { stayInCatalog: true },
    );
    return scienceState.textbookProjectId || scienceState.projectId;
  }

  async function uploadTextbook(file) {
    if (!file || !scienceState.selectedExperiment) return;
    scienceState.busy = 'textbook-upload';
    scienceState.error = '';
    rerender();
    try {
      const projectId = await ensureTextbookProject();
      const contentBase64 = await readBase64(file);
      scienceState.textbookAsset = await api('/textbooks', {
        method: 'POST',
        body: JSON.stringify({
          project_id: projectId,
          experiment_slug: scienceState.selectedExperiment.slug,
          filename: file.name,
          content_base64: contentBase64,
        }),
      });
      scienceState.textbookAsset.project_id = projectId;
      scienceState.textbookExcerpts = null;
      scienceState.textbookSummary = null;
      notify('教材已保存，接下来定位相关章节。');
    } catch (error) {
      errorMessage(error);
    } finally {
      scienceState.busy = '';
      rerender();
    }
  }

  async function extractTextbook() {
    const asset = scienceState.textbookAsset;
    if (!asset || !scienceState.selectedExperiment) return;
    scienceState.busy = 'textbook-excerpt';
    rerender();
    try {
      scienceState.textbookExcerpts = await api(
        `/textbooks/${encodeURIComponent(asset.asset_id)}/excerpts?project_id=${encodeURIComponent(asset.project_id)}`,
        {
          method: 'POST',
          body: JSON.stringify({
            experiment_slug: scienceState.selectedExperiment.slug,
            limit: 8,
          }),
        },
      );
      notify(`已定位 ${scienceState.textbookExcerpts.total} 个相关片段。`);
    } catch (error) {
      errorMessage(error);
    } finally {
      scienceState.busy = '';
      rerender();
    }
  }

  async function summarizeTextbook() {
    const asset = scienceState.textbookAsset;
    if (!asset || !scienceState.selectedExperiment) return;
    scienceState.busy = 'textbook-summary';
    rerender();
    try {
      scienceState.textbookSummary = await api(
        `/textbooks/${encodeURIComponent(asset.asset_id)}/summary?project_id=${encodeURIComponent(asset.project_id)}`,
        {
          method: 'POST',
          body: JSON.stringify({
            experiment_slug: scienceState.selectedExperiment.slug,
            target_characters: 1000,
            max_tokens: 1800,
            use_ai: true,
          }),
        },
      );
      notify('教材摘要已生成，并保留来源定位。');
    } catch (error) {
      errorMessage(error);
    } finally {
      scienceState.busy = '';
      rerender();
    }
  }

  async function uploadTemplate(file) {
    if (!file) return;
    scienceState.busy = 'template-upload';
    rerender();
    try {
      const contentBase64 = await readBase64(file);
      const template = await api('/templates', {
        method: 'POST',
        body: JSON.stringify({
          filename: file.name,
          name: file.name.replace(/\.[^.]+$/, ''),
          content_base64: contentBase64,
        }),
      });
      await recognizeTemplate(template.id, false);
      scienceState.templateTab = 'mine';
      notify('模板已保存并识别。');
    } catch (error) {
      errorMessage(error);
    } finally {
      scienceState.busy = '';
      rerender();
    }
  }

  async function recognizeTemplate(templateId, notifyUser = true) {
    scienceState.busy = 'template-recognize';
    rerender();
    try {
      const template = await api(
        `/templates/${encodeURIComponent(templateId)}/recognize`,
        { method: 'POST' },
      );
      await loadTemplates();
      scienceState.selectedTemplateId = template.id;
      scienceState.selectedTemplate = template;
      if (notifyUser) notify('模板结构已更新。');
      return template;
    } catch (error) {
      errorMessage(error);
      throw error;
    } finally {
      scienceState.busy = '';
      rerender();
    }
  }

  async function deleteTemplate(templateId) {
    if (!window.confirm('删除这个本地模板？已生成报告不会受影响。')) return;
    try {
      await api(`/templates/${encodeURIComponent(templateId)}`, { method: 'DELETE' });
      if (scienceState.selectedTemplateId === templateId) {
        scienceState.selectedTemplateId = '';
        scienceState.selectedTemplate = null;
      }
      await loadTemplates();
      notify('模板已删除。');
    } catch (error) {
      errorMessage(error);
    }
  }

  async function startGeneration(form) {
    const values = new FormData(form);
    const mode = String(values.get('mode') || 'free');
    const sections = values.getAll('sections').map(String);
    scienceState.generationMode = mode;
    scienceState.generationSections = sections;
    scienceState.generationMaxTokens = Number(values.get('max_tokens') || 4096);
    scienceState.generationTargetCharacters = Number(values.get('target_characters') || 3000);
    scienceState.generationUseAi = Boolean(values.get('use_ai'));
    scienceState.busy = 'generation';
    rerender();
    try {
      scienceState.generation = await api('/generations', {
        method: 'POST',
        body: JSON.stringify({
          project_id: String(values.get('project_id') || ''),
          experiment_slug: String(values.get('experiment_slug') || ''),
          mode,
          template_id: String(values.get('template_id') || ''),
          max_tokens: scienceState.generationMaxTokens,
          target_characters: scienceState.generationTargetCharacters,
          sections,
          use_ai: scienceState.generationUseAi,
        }),
      });
      notify('报告生成任务已创建。');
      await pollGeneration(scienceState.generation.id);
    } catch (error) {
      errorMessage(error);
    } finally {
      scienceState.busy = '';
      rerender();
    }
  }

  async function pollGeneration(jobId) {
    scienceState.generationPollingId = jobId;
    for (let attempt = 0; attempt < 300; attempt += 1) {
      const job = await api(`/generations/${encodeURIComponent(jobId)}`);
      scienceState.generation = job;
      rerender();
      if (['succeeded', 'failed', 'cancelled'].includes(job.status)) break;
      await new Promise((resolve) => window.setTimeout(resolve, 500));
    }
    scienceState.generationPollingId = '';
    rerender();
  }

  async function cancelGeneration() {
    if (!scienceState.generation) return;
    try {
      scienceState.generation = await api(
        `/generations/${encodeURIComponent(scienceState.generation.id)}/cancel`,
        { method: 'POST' },
      );
      notify('已请求取消生成任务。');
    } catch (error) {
      errorMessage(error);
    }
    rerender();
  }

  function renderKaTeX() {
    if (typeof window.renderMathInElement !== 'function') return;
    document.querySelectorAll('.science-rich-text, .science-formula').forEach((element) => {
      try {
        window.renderMathInElement(element, {
          delimiters: [
            { left: '\\[', right: '\\]', display: true },
            { left: '\\(', right: '\\)', display: false },
          ],
          throwOnError: false,
        });
      } catch (_error) {
        // A malformed textbook formula should not break the experiment page.
      }
    });
  }

  async function loadDataset(datasetId, rerenderAfter = true) {
    const projectId = scienceState.projectId;
    if (!projectId || !datasetId) return;
    scienceState.activeDatasetId = datasetId;
    scienceState.preview = null;
    scienceState.quality = null;
    scienceState.profileJob = null;
    const [detail, preview, quality] = await Promise.all([
      api(`/projects/${encodeURIComponent(projectId)}/datasets/${encodeURIComponent(datasetId)}`),
      api(`/projects/${encodeURIComponent(projectId)}/datasets/${encodeURIComponent(datasetId)}/preview?page=1&page_size=50`),
      api(`/projects/${encodeURIComponent(projectId)}/datasets/${encodeURIComponent(datasetId)}/quality`),
    ]);
    scienceState.datasetDetail = detail;
    scienceState.preview = preview;
    scienceState.quality = quality;
    scienceState.unitsDraft = {
      ...(detail.metadata?.units || {}),
      ...(detail.units || {}),
    };
    scienceState.versionDiff = null;
    scienceState.plan = null;
    scienceState.validation = null;
    if (rerenderAfter) rerender();
  }

  async function loadRuns() {
    if (!scienceState.projectId) return;
    const data = await api(`/projects/${encodeURIComponent(scienceState.projectId)}/runs`);
    scienceState.runs = data.items || [];
    if (!scienceState.runs.some((item) => item.id === scienceState.activeRunId)) {
      scienceState.activeRunId = scienceState.runs[0]?.id || '';
    }
  }

  async function loadRecycle() {
    const data = await api('/recycle');
    scienceState.recycle = data.items || [];
  }

  async function ensureTab(tab) {
    scienceState.tab = tab;
    scienceState.error = '';
    try {
      if (['quality', 'compute', 'figures', 'plan'].includes(tab) && scienceState.activeDatasetId) {
        if (!scienceState.datasetDetail || scienceState.datasetDetail.id !== scienceState.activeDatasetId) {
          await loadDataset(scienceState.activeDatasetId, false);
        }
      }
      if (['runs', 'figures', 'reports'].includes(tab)) await loadRuns();
      if (tab === 'recycle') await loadRecycle();
      rerender();
      if (tab === 'figures') window.requestAnimationFrame(renderActivePlot);
    } catch (error) {
      errorMessage(error);
    }
  }

  async function openModal(mode) {
    scienceState.modal = mode;
    scienceState.error = '';
    rerender();
  }

  function closeModal() {
    scienceState.modal = '';
    scienceState.error = '';
    rerender();
  }

  async function submitProject(form) {
    const projectId = form.dataset.projectId;
    const values = new FormData(form);
    const conditions = String(values.get('conditions') || '').trim();
    const payload = {
      name: String(values.get('name') || '').trim(),
      experiment_type: String(values.get('experiment_type') || 'other'),
      subject: String(values.get('subject') || '').trim(),
      experiment_date: String(values.get('experiment_date') || ''),
      objective: String(values.get('objective') || '').trim(),
      description: String(values.get('description') || '').trim(),
      metadata: { ...(currentProject()?.metadata || {}), conditions },
    };
    setBusy('project');
    try {
      let project;
      if (projectId) {
        project = await api(`/projects/${encodeURIComponent(projectId)}`, {
          method: 'PATCH',
          body: JSON.stringify(payload),
        });
      } else {
        const marker = { createTimedOut: true };
        const request = api('/projects', {
          method: 'POST',
          body: JSON.stringify(payload),
        });
        const first = await Promise.race([
          request,
          new Promise((resolve) => window.setTimeout(() => resolve(marker), 2500)),
        ]);
        if (first === marker) {
          request.catch(() => {});
          for (let attempt = 0; attempt < 16 && !project; attempt += 1) {
            const listing = await api('/projects');
            project = (listing.items || []).find((item) => item.name === payload.name);
            if (!project) await new Promise((resolve) => window.setTimeout(resolve, 400));
          }
          if (!project) throw new Error('项目创建请求未返回，且暂时无法确认保存结果，请刷新后重试。');
        } else {
          project = first;
        }
      }
      scienceState.projectId = project.id;
      localStorage.setItem(SCIENCE_STORAGE_KEY, project.id);
      scienceState.modal = '';
      scienceState.projects = [
        project,
        ...scienceState.projects.filter((item) => item.id !== project.id),
      ];
      scienceState.overview = scienceState.overview
        ? { ...scienceState.overview, project }
        : {
            project,
            counts: {
              dataset_count: 0,
              asset_count: 0,
              run_count: 0,
              figure_count: 0,
              report_count: 0,
            },
            recent_runs: [],
            completeness: [],
            datasets: [],
            assets: [],
            protocols: [],
            jobs: [],
            figures: [],
            reports: [],
            experiment_types: scienceState.experimentTypes,
          };
      notify(projectId ? '项目信息已更新。' : '科研项目已创建。');
      scienceState.busy = '';
      rerender();
      loadProject()
        .then(() => rerender())
        .catch((error) => {
          scienceState.error = `项目已保存，但刷新项目数据失败：${error.message}`;
          rerender();
        });
    } catch (error) {
      errorMessage(error);
      return;
    }
  }

  async function deleteProject() {
    const counts = scienceState.overview?.counts || {};
    const impact = `数据集 ${counts.dataset_count || 0} 个、Analysis Run ${counts.run_count || 0} 次、图表 ${counts.figure_count || 0} 张、资料 ${counts.asset_count || 0} 份、报告 ${counts.report_count || 0} 份`;
    if (!scienceState.projectId || !window.confirm(`归档项目？影响范围：${impact}。项目会从主列表隐藏，历史 Analysis Run 和原始文件保留，可从回收站恢复。`)) return;
    setBusy('delete-project');
    try {
      await api(`/projects/${encodeURIComponent(scienceState.projectId)}?confirm=true`, { method: 'DELETE' });
      localStorage.removeItem(SCIENCE_STORAGE_KEY);
      scienceState.projectId = '';
      scienceState.overview = null;
      scienceState.activeDatasetId = '';
      scienceState.datasetDetail = null;
      await loadInitial();
      scienceState.projectId = scienceState.projects[0]?.id || '';
      if (scienceState.projectId) {
        localStorage.setItem(SCIENCE_STORAGE_KEY, scienceState.projectId);
        await loadProject();
      }
      scienceState.busy = '';
      notify('项目已归档，可在科研回收站恢复。');
      rerender();
    } catch (error) {
      errorMessage(error);
    }
  }

  async function uploadDataset(file) {
    if (!file) return;
    const contentBase64 = await readBase64(file);
    const source = document.getElementById('science-dataset-source')?.value.trim() || '用户上传';
    setBusy('dataset-upload');
    try {
      const dataset = await api(`/projects/${encodeURIComponent(scienceState.projectId)}/datasets`, {
        method: 'POST',
        body: JSON.stringify({
          filename: file.name,
          content_base64: contentBase64,
          name: file.name.replace(/\.[^.]+$/, ''),
          source,
        }),
      });
      await loadProject();
      await loadDataset(dataset.id, false);
      scienceState.busy = '';
      scienceState.tab = 'data';
      notify('数据已保存，原始文件与第一版数据已生成。');
      rerender();
    } catch (error) {
      errorMessage(error);
    }
  }

  async function importPaste() {
    const text = document.getElementById('science-paste-text')?.value.trim();
    if (!text) {
      scienceState.error = '粘贴内容不能为空。';
      rerender();
      return;
    }
    const separator = text.split(/\r?\n/, 1)[0].includes('\t') ? '.tsv' : '.csv';
    const file = new File(
      [text],
      `粘贴数据-${new Date().toISOString().replace(/[:.]/g, '-')}${separator}`,
      { type: separator === '.tsv' ? 'text/tab-separated-values' : 'text/csv' },
    );
    await uploadDataset(file);
  }

  async function mergeDatasets() {
    const datasetIds = [...document.querySelectorAll('[data-merge-dataset]:checked')]
      .map((input) => input.dataset.mergeDataset);
    if (datasetIds.length < 2) {
      scienceState.error = '至少勾选两个数据集。';
      rerender();
      return;
    }
    if (!document.getElementById('science-merge-confirm')?.checked) {
      scienceState.error = '请先核对并勾选合并确认项。';
      rerender();
      return;
    }
    let columnMappings = {};
    let targetUnits = {};
    try {
      columnMappings = JSON.parse(document.getElementById('science-merge-mappings')?.value || '{}');
      targetUnits = JSON.parse(document.getElementById('science-merge-units')?.value || '{}');
    } catch (error) {
      scienceState.error = `字段映射或单位 JSON 无效：${error.message}`;
      rerender();
      return;
    }
    const mode = document.getElementById('science-merge-mode')?.value || 'append';
    setBusy('merge');
    try {
      const dataset = await api(`/projects/${encodeURIComponent(scienceState.projectId)}/datasets/merge`, {
        method: 'POST',
        body: JSON.stringify({
          name: document.getElementById('science-merge-name')?.value.trim() || '合并数据集',
          mode,
          dataset_ids: datasetIds,
          column_mappings: columnMappings,
          target_units: targetUnits,
          left_on: splitColumns(document.getElementById('science-merge-left-on')?.value),
          right_on: splitColumns(document.getElementById('science-merge-right-on')?.value),
          how: document.getElementById('science-merge-how')?.value || 'inner',
          confirmation: true,
        }),
      });
      await loadProject();
      await loadDataset(dataset.id, false);
      scienceState.busy = '';
      notify('合并数据集已生成，并保留源数据集关联。');
      rerender();
    } catch (error) {
      errorMessage(error);
    }
  }

  async function renameDataset() {
    const dataset = currentDataset();
    if (!dataset) return;
    const name = window.prompt('新的数据集名称', dataset.name);
    if (!name?.trim()) return;
    setBusy('dataset-rename');
    try {
      await api(`/projects/${encodeURIComponent(scienceState.projectId)}/datasets/${encodeURIComponent(dataset.id)}`, {
        method: 'PATCH',
        body: JSON.stringify({ name: name.trim() }),
      });
      await loadProject();
      scienceState.busy = '';
      rerender();
    } catch (error) {
      errorMessage(error);
    }
  }

  async function deleteDataset() {
    const dataset = currentDataset();
    const runCount = scienceState.runs.filter((run) => run.dataset_id === dataset?.id).length;
    const figureCount = scienceState.figures.filter((figure) => figure.dataset_id === dataset?.id).length;
    if (!dataset || !window.confirm(`归档数据集“${dataset.name}”？关联 ${runCount} 次 Analysis Run、${figureCount} 张图表。数据集会隐藏，历史运行和文件保留，可从回收站恢复。`)) return;
    setBusy('dataset-delete');
    try {
      await api(`/projects/${encodeURIComponent(scienceState.projectId)}/datasets/${encodeURIComponent(dataset.id)}?confirm=true`, { method: 'DELETE' });
      scienceState.activeDatasetId = '';
      scienceState.datasetDetail = null;
      await loadProject();
      scienceState.busy = '';
      rerender();
    } catch (error) {
      errorMessage(error);
    }
  }

  async function importSheet() {
    const dataset = currentDataset();
    const sheet = document.getElementById('science-sheet-select')?.value;
    if (!dataset || !sheet) return;
    setBusy('sheet');
    try {
      const result = await api(`/projects/${encodeURIComponent(scienceState.projectId)}/datasets/${encodeURIComponent(dataset.id)}/sheet`, {
        method: 'POST',
        body: JSON.stringify({ sheet_name: sheet }),
      });
      await loadProject();
      await loadDataset(dataset.id, false);
      scienceState.busy = '';
      notify(`已从工作表“${sheet}”创建 v${result.version.version_no}。`);
      rerender();
    } catch (error) {
      errorMessage(error);
    }
  }

  async function saveUnits() {
    const dataset = currentDataset();
    if (!dataset) return;
    const units = {};
    document.querySelectorAll('[data-science-unit-column]').forEach((input) => {
      const value = input.value.trim();
      if (value) units[input.dataset.scienceUnitColumn] = value;
    });
    setBusy('units');
    try {
      await api(`/projects/${encodeURIComponent(scienceState.projectId)}/datasets/${encodeURIComponent(dataset.id)}/units`, {
        method: 'PUT',
        body: JSON.stringify({ units }),
      });
      await loadProject();
      await loadDataset(dataset.id, false);
      scienceState.busy = '';
      notify('单位已由后端校验并保存。');
      rerender();
    } catch (error) {
      errorMessage(error);
    }
  }

  async function changePreviewPage(page) {
    const dataset = currentDataset();
    if (!dataset || page < 1) return;
    try {
      scienceState.preview = await api(`/projects/${encodeURIComponent(scienceState.projectId)}/datasets/${encodeURIComponent(dataset.id)}/preview?page=${page}&page_size=50`);
      rerender();
    } catch (error) {
      errorMessage(error);
    }
  }

  async function startProfileJob() {
    const dataset = currentDataset();
    if (!dataset) return;
    setBusy('profile');
    try {
      scienceState.profileJob = await api(
        `/projects/${encodeURIComponent(scienceState.projectId)}/datasets/${encodeURIComponent(dataset.id)}/profile-jobs`,
        {
          method: 'POST',
          body: JSON.stringify({ version_id: dataset.current_version_id }),
        },
      );
      scienceState.busy = '';
      notify(scienceState.profileJob.duplicate ? '已有相同数据版本画像任务。' : '后台数据画像任务已提交。');
      rerender();
      pollProfileJob(scienceState.profileJob.id);
    } catch (error) {
      errorMessage(error);
    }
  }

  function pollProfileJob(jobId) {
    const timer = window.setInterval(async () => {
      try {
        const job = await api(
          `/projects/${encodeURIComponent(scienceState.projectId)}/profile-jobs/${encodeURIComponent(jobId)}`,
        );
        scienceState.profileJob = job;
        if (['succeeded', 'failed'].includes(job.status)) {
          window.clearInterval(timer);
          if (job.status === 'succeeded') {
            scienceState.quality = job.result;
          }
          notify(job.status === 'succeeded' ? '后台质量检查完成。' : `质量检查失败：${job.error}`);
        }
        rerender();
      } catch (error) {
        window.clearInterval(timer);
        errorMessage(error);
      }
    }, 800);
  }

  function splitColumns(value) {
    return String(value || '').split(/[,，]/).map((item) => item.trim()).filter(Boolean);
  }

  function operationPayload(type) {
    if (type === 'drop_missing') return { type, columns: splitColumns(document.getElementById('science-op-columns')?.value), how: document.getElementById('science-op-how')?.value || 'any' };
    if (type === 'fill_missing') {
      const value = document.getElementById('science-op-value')?.value;
      return { type, columns: splitColumns(document.getElementById('science-op-columns')?.value), strategy: document.getElementById('science-op-strategy')?.value, ...(value !== '' && value !== undefined ? { value } : {}) };
    }
    if (type === 'drop_duplicates') return { type, columns: splitColumns(document.getElementById('science-op-columns')?.value) };
    if (['flag_iqr', 'remove_iqr', 'flag_zscore', 'remove_zscore', 'normalize_minmax', 'select_columns'].includes(type)) return { type, columns: splitColumns(document.getElementById('science-op-columns')?.value) };
    if (type === 'filter_range') return { type, column: document.getElementById('science-op-column')?.value, minimum: document.getElementById('science-op-min')?.value || undefined, maximum: document.getElementById('science-op-max')?.value || undefined };
    if (type === 'sort') return { type, column: document.getElementById('science-op-column')?.value, ascending: document.getElementById('science-op-ascending')?.value !== 'false' };
    if (type === 'rename_column') return { type, column: document.getElementById('science-op-column')?.value, new_name: document.getElementById('science-op-new-name')?.value.trim() };
    if (type === 'convert_type') return { type, column: document.getElementById('science-op-column')?.value, target: document.getElementById('science-op-target')?.value };
    if (type === 'convert_unit') return { type, column: document.getElementById('science-op-column')?.value, from_unit: document.getElementById('science-op-from-unit')?.value.trim(), to_unit: document.getElementById('science-op-to-unit')?.value.trim() };
    throw new Error('请选择预处理操作');
  }

  async function runPreprocess() {
    const dataset = currentDataset();
    const type = document.getElementById('science-preprocess-type')?.value;
    if (!dataset || !type) return;
    const operation = operationPayload(type);
    if (operation.minimum === '') delete operation.minimum;
    if (operation.maximum === '') delete operation.maximum;
    setBusy('preprocess');
    try {
      const result = await api(`/projects/${encodeURIComponent(scienceState.projectId)}/datasets/${encodeURIComponent(dataset.id)}/preprocess`, {
        method: 'POST',
        body: JSON.stringify({ operations: [operation] }),
      });
      await loadProject();
      await loadDataset(dataset.id, false);
      scienceState.busy = '';
      notify(`已生成 v${result.version.version_no}，原始数据仍保留。`);
      rerender();
    } catch (error) {
      errorMessage(error);
    }
  }

  async function generatePlan() {
    const dataset = currentDataset();
    if (!dataset) return;
    const context = document.getElementById('science-plan-context')?.value || '';
    const useAi = document.getElementById('science-plan-use-ai')?.checked !== false;
    setBusy('plan');
    try {
      scienceState.plan = await api(`/projects/${encodeURIComponent(scienceState.projectId)}/plan`, {
        method: 'POST',
        body: JSON.stringify({ dataset_id: dataset.id, use_ai: useAi, user_context: context }),
      });
      scienceState.planDrafts = {};
      scienceState.planSelected = {};
      (scienceState.plan.recommendations || []).forEach((recommendation) => {
        scienceState.planSelected[recommendation.method_id] = true;
        scienceState.planDrafts[recommendation.method_id] = JSON.stringify(recommendation.suggested_parameters || {}, null, 2);
      });
      scienceState.busy = '';
      notify('候选方案已生成；请确认参数后再保存。');
      rerender();
    } catch (error) {
      errorMessage(error);
    }
  }

  function capturePlanInputs() {
    (scienceState.plan?.recommendations || []).forEach((recommendation) => {
      const id = recommendation.method_id;
      const selected = document.getElementById(`science-plan-selected-${CSS.escape(id)}`)?.checked;
      const params = document.getElementById(`science-plan-params-${CSS.escape(id)}`)?.value;
      scienceState.planSelected[id] = Boolean(selected);
      if (params !== undefined) scienceState.planDrafts[id] = params;
    });
  }

  async function savePlan() {
    if (!scienceState.plan) return;
    capturePlanInputs();
    const recommendations = [];
    const decisions = {};
    try {
      for (const recommendation of scienceState.plan.recommendations || []) {
        if (!scienceState.planSelected[recommendation.method_id]) continue;
        const parameters = JSON.parse(scienceState.planDrafts[recommendation.method_id] || '{}');
        recommendations.push({ ...recommendation, suggested_parameters: parameters });
        decisions[recommendation.method_id] = parameters;
      }
    } catch (error) {
      scienceState.error = `方案参数不是有效 JSON：${error.message}`;
      rerender();
      return;
    }
    if (!recommendations.length) {
      scienceState.error = '至少采用一个分析方法。';
      rerender();
      return;
    }
    const plan = { ...scienceState.plan, recommendations };
    setBusy('save-plan');
    try {
      await api(`/projects/${encodeURIComponent(scienceState.projectId)}/protocols`, {
        method: 'POST',
        body: JSON.stringify({
          dataset_id: scienceState.activeDatasetId,
          name: `${currentProject().name} · 分析方案`,
          experiment_type: currentProject().experiment_type,
          goal: currentProject().objective || currentProject().description || '',
          ai_plan: plan,
          decisions,
          confirmed: true,
        }),
      });
      await loadProject();
      scienceState.busy = '';
      notify('分析方案已由你确认并保存。');
      rerender();
    } catch (error) {
      errorMessage(error);
    }
  }

  function selectMethod(methodId) {
    scienceState.selectedMethodId = methodId;
    scienceState.validation = null;
    const method = scienceState.methods.find((item) => item.id === methodId);
    if (method) {
      const numeric = (scienceState.quality?.quality || currentDataset()?.quality)?.columns
        ?.filter((column) => column.kind === 'numeric')?.map((column) => column.name) || [];
      if (method.id === 'uncertainty_analysis' && numeric[0] && !method.defaults.value_column) method.defaults.value_column = numeric[0];
      if (method.id === 'linear_regression' && numeric.length >= 2) {
        method.defaults.x_columns = [numeric[0]];
        method.defaults.y_column = numeric.at(-1);
      }
      if (method.id === 'descriptive_statistics' && !method.defaults.columns?.length) method.defaults.columns = numeric;
      if (method.id === 'correlation_analysis' && numeric.length >= 2) method.defaults.columns = numeric;
    }
    rerender();
  }

  function methodParameters() {
    const parameters = {};
    document.querySelectorAll('#science-method-form [data-science-param]').forEach((input) => {
      const key = input.dataset.scienceParam;
      const type = input.dataset.scienceParamType;
      if (type === 'columns') {
        parameters[key] = [...input.selectedOptions].map((option) => option.value);
        return;
      }
      if (type === 'boolean') {
        parameters[key] = Boolean(input.checked);
        return;
      }
      if (input.value === '' && !input.required) return;
      if (type === 'integer') {
        const number = Number.parseInt(input.value, 10);
        if (Number.isFinite(number)) parameters[key] = number;
        return;
      }
      if (type === 'number') {
        const number = Number(input.value);
        if (Number.isFinite(number)) parameters[key] = number;
        return;
      }
      if (type === 'json') {
        parameters[key] = JSON.parse(input.value || 'null');
        return;
      }
      parameters[key] = input.value;
    });
    return parameters;
  }

  async function validateSelectedMethod() {
    if (!currentDataset() || !scienceState.selectedMethodId) return;
    setBusy('validate');
    try {
      scienceState.validation = await api(`/projects/${encodeURIComponent(scienceState.projectId)}/validate`, {
        method: 'POST',
        body: JSON.stringify({
          dataset_id: scienceState.activeDatasetId,
          method_id: scienceState.selectedMethodId,
          parameters: methodParameters(),
        }),
      });
      scienceState.busy = '';
      rerender();
    } catch (error) {
      errorMessage(error);
    }
  }

  async function runSelectedMethod() {
    if (!currentDataset() || !scienceState.selectedMethodId) return;
    let parameters;
    try {
      parameters = methodParameters();
    } catch (error) {
      scienceState.error = `参数 JSON 无法解析：${error.message}`;
      rerender();
      return;
    }
    setBusy('run-method');
    try {
      scienceState.job = await api(`/projects/${encodeURIComponent(scienceState.projectId)}/runs`, {
        method: 'POST',
        body: JSON.stringify({
          dataset_id: scienceState.activeDatasetId,
          method_id: scienceState.selectedMethodId,
          parameters,
        }),
      });
      scienceState.busy = '';
      notify(scienceState.job.duplicate ? '相同任务已在队列中，已复用现有任务。' : '计算任务已提交。');
      rerender();
      pollJob(scienceState.job.id);
    } catch (error) {
      errorMessage(error);
    }
  }

  function pollJob(jobId) {
    if (!jobId || scienceState.pollingJobId === jobId) return;
    scienceState.pollingJobId = jobId;
    const timer = window.setInterval(async () => {
      try {
        const job = await api(`/projects/${encodeURIComponent(scienceState.projectId)}/jobs/${encodeURIComponent(jobId)}`);
        scienceState.job = job;
        if (['succeeded', 'failed', 'cancelled', 'timed_out'].includes(job.status)) {
          window.clearInterval(timer);
          scienceState.pollingJobId = '';
          await loadRuns();
          scienceState.activeRunId = job.run_id || scienceState.activeRunId;
          if (job.run_id) {
            scienceState.runResult = await api(`/projects/${encodeURIComponent(scienceState.projectId)}/runs/${encodeURIComponent(job.run_id)}`);
          }
          await loadProject();
          notify(job.status === 'succeeded'
            ? '计算完成，Analysis Run 已保存。'
            : `任务${job.status === 'cancelled' ? '已取消' : job.status === 'timed_out' ? '已超时' : '失败'}：${job.error || '未知错误'}`);
        }
        rerender();
      } catch (error) {
        window.clearInterval(timer);
        scienceState.pollingJobId = '';
        errorMessage(error);
      }
    }, 800);
  }

  async function loadRunsAndRender() {
    setBusy('runs');
    try {
      await loadRuns();
      scienceState.busy = '';
      rerender();
    } catch (error) {
      errorMessage(error);
    }
  }

  async function selectRun(runId) {
    scienceState.activeRunId = runId;
    scienceState.compare = null;
    try {
      scienceState.runResult = await api(`/projects/${encodeURIComponent(scienceState.projectId)}/runs/${encodeURIComponent(runId)}`);
      const index = scienceState.runs.findIndex((item) => item.id === runId);
      if (index >= 0) scienceState.runs[index] = scienceState.runResult;
      rerender();
    } catch (error) {
      errorMessage(error);
    }
  }

  async function explainRun(runId) {
    setBusy('explain');
    try {
      const result = await api(`/projects/${encodeURIComponent(scienceState.projectId)}/runs/${encodeURIComponent(runId)}/explain`, { method: 'POST' });
      scienceState.activeRunId = runId;
      scienceState.runs = scienceState.runs.map((run) => run.id === runId ? { ...run, explanation: result.explanation } : run);
      scienceState.busy = '';
      if (result.warning) notify(result.warning);
      else notify('结果解释已保存。');
      rerender();
    } catch (error) {
      errorMessage(error);
    }
  }

  async function rerun(runId) {
    setBusy('rerun');
    try {
      scienceState.job = await api(`/projects/${encodeURIComponent(scienceState.projectId)}/runs/${encodeURIComponent(runId)}/rerun`, { method: 'POST' });
      scienceState.busy = '';
      notify('已按原数据版本、方法和参数重新提交。');
      rerender();
      pollJob(scienceState.job.id);
    } catch (error) {
      errorMessage(error);
    }
  }

  async function compareRuns() {
    const left = document.getElementById('science-compare-left')?.value;
    const right = document.getElementById('science-compare-right')?.value;
    if (!left || !right) return;
    setBusy('compare');
    try {
      scienceState.compare = await api(`/projects/${encodeURIComponent(scienceState.projectId)}/run-comparison?left=${encodeURIComponent(left)}&right=${encodeURIComponent(right)}`);
      scienceState.busy = '';
      rerender();
    } catch (error) {
      errorMessage(error);
    }
  }

  function figureConfig() {
    const chartType = document.getElementById('science-figure-type')?.value || 'scatter';
    const config = {
      x: document.getElementById('science-figure-x')?.value || '',
      y: document.getElementById('science-figure-y')?.value || '',
      group: document.getElementById('science-figure-group')?.value || '',
      error_column: document.getElementById('science-figure-error-column')?.value || '',
      error_type: document.getElementById('science-figure-error-type')?.value || '',
      title: document.getElementById('science-figure-title')?.value.trim() || '',
      x_label: document.getElementById('science-figure-x-label')?.value.trim() || '',
      y_label: document.getElementById('science-figure-y-label')?.value.trim() || '',
      color: document.getElementById('science-figure-color')?.value || '#2f6f78',
      marker: document.getElementById('science-figure-marker')?.value || 'circle',
      line_style: document.getElementById('science-figure-line')?.value || 'solid',
      legend_position: document.getElementById('science-figure-legend')?.value || 'top',
      legend: document.getElementById('science-figure-legend-enabled')?.value !== 'false',
      width: Number(document.getElementById('science-figure-width')?.value || 900),
      height: Number(document.getElementById('science-figure-height')?.value || 520),
      font_size: Number(document.getElementById('science-figure-font-size')?.value || 13),
      dpi: Number(document.getElementById('science-figure-dpi')?.value || 200),
      grid: document.getElementById('science-figure-grid')?.value !== 'false',
    };
    const runId = document.getElementById('science-figure-run')?.value || '';
    return { chartType, config, runId };
  }

  async function generateFigure() {
    const dataset = currentDataset();
    if (!dataset) return;
    const { chartType, config, runId } = figureConfig();
    if (chartType === 'errorbar' && !config.error_type) {
      scienceState.error = '误差棒必须选择“标准差 / 标准误 / 标准不确定度 / 扩展不确定度”的含义。';
      rerender();
      return;
    }
    setBusy('figure');
    try {
      const figure = await api(`/projects/${encodeURIComponent(scienceState.projectId)}/figures`, {
        method: 'POST',
        body: JSON.stringify({
          dataset_id: dataset.id,
          chart_type: chartType,
          config,
          run_id: runId || null,
          name: config.title || '科研图表',
          render_static: true,
        }),
      });
      await loadProject();
      scienceState.activeFigureId = figure.id;
      scienceState.figures = [figure, ...scienceState.figures.filter((item) => item.id !== figure.id)];
      scienceState.busy = '';
      notify('Plotly 图表配置以及 PNG/SVG/PDF 已保存。');
      rerender();
      window.requestAnimationFrame(renderActivePlot);
    } catch (error) {
      errorMessage(error);
    }
  }

  function renderActivePlot() {
    const plot = document.getElementById('science-plot');
    if (!plot) return;
    const figure = scienceState.figures.find((item) => item.id === scienceState.activeFigureId);
    if (!figure) return;
    if (!window.Plotly) {
      plot.innerHTML = `<div class="science-plot-fallback">Plotly 前端资源未加载；仍可在下方下载 Matplotlib PNG/SVG/PDF。<pre class="science-code">${esc(JSON.stringify(figure.plotly || {}, null, 2).slice(0, 12000))}</pre></div>`;
      return;
    }
    try {
      window.Plotly.newPlot(plot, figure.plotly?.data || [], figure.plotly?.layout || {}, {
        responsive: true,
        displaylogo: false,
        modeBarButtonsToRemove: ['lasso2d', 'select2d'],
      });
    } catch (error) {
      plot.innerHTML = `<div class="science-plot-fallback">图表渲染失败：${esc(error.message)}。可下载静态文件。</div>`;
    }
  }

  async function deleteFigure(figureId) {
    if (!window.confirm('删除这张图表及其导出文件？文件会移动到可恢复回收目录。')) return;
    setBusy('delete-figure');
    try {
      await api(`/projects/${encodeURIComponent(scienceState.projectId)}/figures/${encodeURIComponent(figureId)}?confirm=true`, { method: 'DELETE' });
      await loadProject();
      scienceState.busy = '';
      rerender();
    } catch (error) {
      errorMessage(error);
    }
  }

  async function uploadAsset(file) {
    if (!file) return;
    const contentBase64 = await readBase64(file);
    setBusy('asset-upload');
    try {
      await api(`/projects/${encodeURIComponent(scienceState.projectId)}/assets`, {
        method: 'POST',
        body: JSON.stringify({ filename: file.name, content_base64: contentBase64 }),
      });
      await loadProject();
      scienceState.busy = '';
      notify('研究资料已保存并建立项目关联。');
      rerender();
    } catch (error) {
      errorMessage(error);
    }
  }

  async function searchAssets() {
    const query = document.getElementById('science-asset-query')?.value.trim();
    if (!query) return;
    setBusy('asset-search');
    try {
      scienceState.assetSearch = await api(`/projects/${encodeURIComponent(scienceState.projectId)}/assets/search`, {
        method: 'POST',
        body: JSON.stringify({ query, limit: 20 }),
      });
      scienceState.busy = '';
      rerender();
    } catch (error) {
      errorMessage(error);
    }
  }

  async function deleteAsset(assetId) {
    if (!window.confirm('删除这份研究资料？文件会移动到可恢复回收目录。')) return;
    setBusy('asset-delete');
    try {
      await api(`/projects/${encodeURIComponent(scienceState.projectId)}/assets/${encodeURIComponent(assetId)}?confirm=true`, { method: 'DELETE' });
      await loadProject();
      scienceState.busy = '';
      rerender();
    } catch (error) {
      errorMessage(error);
    }
  }

  function openOCR(assetId) {
    scienceState.ocrTargetId = assetId;
    scienceState.ocrDraft = null;
    rerender();
  }

  async function runOCR() {
    if (!scienceState.ocrTargetId) return;
    const language = document.getElementById('science-ocr-language')?.value.trim() || 'eng';
    const useExternal = document.getElementById('science-ocr-external')?.checked === true;
    setBusy('ocr');
    try {
      scienceState.ocrDraft = await api(
        `/projects/${encodeURIComponent(scienceState.projectId)}/assets/${encodeURIComponent(scienceState.ocrTargetId)}/ocr`,
        {
          method: 'POST',
          body: JSON.stringify({
            language,
            use_external_model: useExternal,
          }),
        },
      );
      scienceState.busy = '';
      rerender();
    } catch (error) {
      errorMessage(error);
    }
  }

  async function saveOCRText() {
    const text = document.getElementById('science-ocr-text')?.value || '';
    if (!scienceState.ocrTargetId || !text.trim()) return;
    setBusy('ocr-save');
    try {
      await api(
        `/projects/${encodeURIComponent(scienceState.projectId)}/assets/${encodeURIComponent(scienceState.ocrTargetId)}/text`,
        {
          method: 'POST',
          body: JSON.stringify({
            text,
            source: 'ocr_reviewed',
            metadata: {
              engine: scienceState.ocrDraft?.engine || '',
              reviewed: true,
            },
          }),
        },
      );
      await loadProject();
      scienceState.ocrTargetId = '';
      scienceState.ocrDraft = null;
      scienceState.busy = '';
      notify('校对文本已保存为独立资料文本版本。');
      rerender();
    } catch (error) {
      errorMessage(error);
    }
  }

  async function createReport() {
    const reportType = document.getElementById('science-report-type')?.value || 'full';
    const title = document.getElementById('science-report-title')?.value.trim() || currentProject().name;
    const outputFormat = document.getElementById('science-report-format')?.value || 'docx';
    const includeAll = document.getElementById('science-report-all-runs')?.checked === true;
    const selectedRunIds = [...document.querySelectorAll('[data-report-run]:checked')]
      .map((input) => input.dataset.reportRun);
    scienceState.reportIncludeAllRuns = includeAll;
    scienceState.reportSelectedRunIds = selectedRunIds;
    const scope = reportType === 'quality' ? 'quality' : includeAll ? 'all' : 'selected';
    if (scope === 'selected' && !selectedRunIds.length) {
      scienceState.error = '请勾选至少一个 Analysis Run，或明确开启“项目汇总报告”。';
      rerender();
      return;
    }
    setBusy('report');
    try {
      const report = await api(`/projects/${encodeURIComponent(scienceState.projectId)}/reports`, {
        method: 'POST',
        body: JSON.stringify({
          report_type: reportType,
          title,
          output_format: outputFormat,
          run_ids: scope === 'all' || scope === 'quality' ? [] : selectedRunIds,
          scope,
        }),
      });
      await loadProject();
      scienceState.busy = '';
      notify('报告已从真实数据版本与 Analysis Run 生成。');
      rerender();
      const downloadUrl = `${SCIENCE_API}/projects/${encodeURIComponent(scienceState.projectId)}/reports/${encodeURIComponent(report.id)}/download`;
      const anchor = document.createElement('a');
      anchor.href = downloadUrl;
      anchor.download = report.filename || `${title}.${outputFormat}`;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
    } catch (error) {
      errorMessage(error);
    }
  }

  function useRunReport(runId) {
    scienceState.activeRunId = runId;
    scienceState.reportSelectedRunIds = [runId];
    scienceState.reportIncludeAllRuns = false;
    scienceState.tab = 'reports';
    scienceState.error = '';
    rerender();
  }

  async function refreshCompleteness() {
    setBusy('completeness');
    try {
      const result = await api(`/projects/${encodeURIComponent(scienceState.projectId)}/completeness`);
      scienceState.overview.completeness = result.items || [];
      scienceState.busy = '';
      rerender();
    } catch (error) {
      errorMessage(error);
    }
  }

  async function viewVersionDiff(versionId) {
    setBusy('version-diff');
    try {
      scienceState.versionDiff = await api(
        `/projects/${encodeURIComponent(scienceState.projectId)}/datasets/${encodeURIComponent(scienceState.activeDatasetId)}/versions/${encodeURIComponent(versionId)}/diff`,
      );
      scienceState.busy = '';
      rerender();
    } catch (error) {
      errorMessage(error);
    }
  }

  async function restoreVersion(versionId) {
    const reason = window.prompt('恢复原因（可选）', '') ?? '';
    setBusy('version-restore');
    try {
      const result = await api(
        `/projects/${encodeURIComponent(scienceState.projectId)}/datasets/${encodeURIComponent(scienceState.activeDatasetId)}/versions/${encodeURIComponent(versionId)}/restore`,
        {
          method: 'POST',
          body: JSON.stringify({ reason }),
        },
      );
      await loadProject();
      await loadDataset(scienceState.activeDatasetId, false);
      scienceState.busy = '';
      notify(`已从历史版本生成新的 v${result.version.version_no}，旧版本仍保留。`);
      rerender();
    } catch (error) {
      errorMessage(error);
    }
  }

  async function deleteVersion(versionId) {
    if (!window.confirm('归档这个历史版本？若版本被 Analysis Run 引用，系统会拒绝物理删除。')) return;
    setBusy('version-delete');
    try {
      await api(
        `/projects/${encodeURIComponent(scienceState.projectId)}/datasets/${encodeURIComponent(scienceState.activeDatasetId)}/versions/${encodeURIComponent(versionId)}?confirm=true`,
        { method: 'DELETE' },
      );
      await loadDataset(scienceState.activeDatasetId, false);
      scienceState.busy = '';
      rerender();
    } catch (error) {
      errorMessage(error);
    }
  }

  function viewProtocol(protocolId) {
    scienceState.viewingProtocol = (scienceState.overview?.protocols || [])
      .find((item) => item.id === protocolId) || null;
    rerender();
  }

  function reuseProtocol(protocolId) {
    const protocol = (scienceState.overview?.protocols || [])
      .find((item) => item.id === protocolId);
    if (!protocol) return;
    scienceState.plan = JSON.parse(JSON.stringify(protocol.ai_plan || {}));
    scienceState.planDrafts = {};
    scienceState.planSelected = {};
    (scienceState.plan.recommendations || []).forEach((recommendation) => {
      const id = recommendation.method_id;
      const decision = protocol.decisions?.[id];
      scienceState.planSelected[id] = true;
      scienceState.planDrafts[id] = JSON.stringify(
        decision || recommendation.suggested_parameters || {},
        null,
        2,
      );
    });
    scienceState.viewingProtocol = protocol;
    scienceState.tab = 'plan';
    notify(`已载入方案 v${protocol.version}；保存会生成新版本。`);
    rerender();
  }

  async function cancelJob(jobId) {
    if (!window.confirm('取消这个计算任务？Worker 将终止独立计算子进程。')) return;
    setBusy('cancel-job');
    try {
      const result = await api(
        `/projects/${encodeURIComponent(scienceState.projectId)}/jobs/${encodeURIComponent(jobId)}/cancel`,
        { method: 'POST' },
      );
      scienceState.job = result.job;
      scienceState.busy = '';
      notify(result.message);
      rerender();
      if (result.job?.status === 'running') pollJob(jobId);
    } catch (error) {
      errorMessage(error);
    }
  }

  async function deleteReport(reportId) {
    if (!window.confirm('将该报告移入可恢复的科研回收站？')) return;
    setBusy('report-delete');
    try {
      await api(
        `/projects/${encodeURIComponent(scienceState.projectId)}/reports/${encodeURIComponent(reportId)}?confirm=true`,
        { method: 'DELETE' },
      );
      await loadProject();
      scienceState.busy = '';
      rerender();
    } catch (error) {
      errorMessage(error);
    }
  }

  async function restoreRecycleItem(button) {
    const entityType = button.dataset.entityType;
    const entityId = button.dataset.entityId;
    const projectId = button.dataset.projectId || '';
    setBusy('restore');
    try {
      await api(
        `/recycle/${encodeURIComponent(entityType)}/${encodeURIComponent(entityId)}/restore`,
        {
          method: 'POST',
          body: JSON.stringify({ project_id: projectId, reason: '用户从回收站恢复' }),
        },
      );
      if (entityType === 'project' && !scienceState.projectId) {
        scienceState.projectId = entityId;
        localStorage.setItem(SCIENCE_STORAGE_KEY, entityId);
      }
      await loadProject();
      await loadRecycle();
      scienceState.busy = '';
      notify('已恢复归档对象。');
      rerender();
    } catch (error) {
      errorMessage(error);
    }
  }

  async function purgeRecycleItem(button) {
    if (!window.confirm('永久清理会把文件移动到账号隔离的最终回收目录并删除数据库记录。若仍有历史引用，系统会拒绝。继续吗？')) return;
    setBusy('purge');
    try {
      await api(
        `/recycle/${encodeURIComponent(button.dataset.entityType)}/${encodeURIComponent(button.dataset.entityId)}?confirm=true&project_id=${encodeURIComponent(button.dataset.projectId || '')}`,
        { method: 'DELETE' },
      );
      await loadRecycle();
      scienceState.busy = '';
      notify('对象已永久清理；文件仍保留在最终回收目录。');
      rerender();
    } catch (error) {
      errorMessage(error);
    }
  }

  async function handleClick(event) {
    const actionElement = event.target.closest('[data-science-action]');
    if (!actionElement) {
      if (event.target.matches('[data-science-modal-backdrop]')) closeModal();
      return;
    }
    const action = actionElement.dataset.scienceAction;
    if (action !== 'tab') scienceState.error = '';
    if (action === 'surface') {
      await changeSurface(actionElement.dataset.scienceSurface);
    } else if (action === 'open-experiment') {
      await openExperiment(actionElement.dataset.slug);
    } else if (action === 'close-experiment') {
      revokePlanckPreview();
      scienceState.selectedExperiment = null;
      scienceState.generationSheetOpen = false;
      rerender();
      window.requestAnimationFrame(renderKaTeX);
    } else if (action === 'detail-anchor') {
      const target = document.getElementById(actionElement.dataset.anchor);
      const scroller = actionElement.closest('.science-experiment-detail')?.querySelector('.science-experiment-reading');
      if (target && scroller) {
        scroller.scrollTo({
          top: Math.max(0, target.offsetTop - scroller.offsetTop - 12),
          behavior: 'smooth',
        });
      }
    } else if (action === 'catalog-category') {
      await loadCatalog(
        scienceState.catalogQuery,
        actionElement.dataset.category || '',
      );
    } else if (action === 'start-experiment-project') {
      try {
        await startExperimentProject(actionElement.dataset.slug);
      } catch (error) {
        errorMessage(error);
      }
    } else if (action === 'start-experiment-ai') {
      try {
        await startExperimentAi(actionElement.dataset.slug);
      } catch (error) {
        errorMessage(error);
      }
    } else if (action === 'submit-experiment') {
      await submitExperimentForReview(actionElement.dataset.slug);
    } else if (action === 'open-experiment-project') {
      const selected = document.getElementById('science-experiment-project-select')?.value;
      if (selected) {
        scienceState.projectId = selected;
        localStorage.setItem(SCIENCE_STORAGE_KEY, selected);
        await loadProject();
        await changeSurface('projects');
      }
    } else if (action === 'extract-textbook') {
      await extractTextbook();
    } else if (action === 'planck-add-row') {
      addPlanckRow();
    } else if (action === 'planck-delete-row') {
      deletePlanckRow(actionElement.dataset.rowId);
    } else if (action === 'planck-clear') {
      clearPlanckWorksheet();
    } else if (action === 'planck-load-example') {
      await loadPlanckExample();
    } else if (action === 'planck-download') {
      downloadPlanckCsv();
    } else if (action === 'summarize-textbook') {
      await summarizeTextbook();
    } else if (action === 'open-generation') {
      scienceState.generationSheetOpen = true;
      rerender();
    } else if (action === 'close-generation') {
      scienceState.generationSheetOpen = false;
      rerender();
    } else if (action === 'select-template') {
      scienceState.selectedTemplateId = actionElement.dataset.templateId;
      scienceState.selectedTemplate = (scienceState.templates?.items || [])
        .find((item) => item.id === scienceState.selectedTemplateId) || null;
      rerender();
    } else if (action === 'select-public-template') {
      scienceState.selectedTemplateId = actionElement.dataset.templateId;
      scienceState.selectedTemplate = (scienceState.publicTemplates?.items || [])
        .find((item) => item.id === scienceState.selectedTemplateId) || null;
      scienceState.templateTab = 'public';
      rerender();
    } else if (action === 'template-tab') {
      scienceState.templateTab = actionElement.dataset.templateTab || 'public';
      if (scienceState.templateTab === 'moderation') {
        await loadModerationQueue(false);
      }
      rerender();
    } else if (action === 'submit-template') {
      await submitTemplateForReview(actionElement.dataset.templateId);
    } else if (action === 'ai-precheck-template') {
      await precheckTemplate(actionElement.dataset.templateId);
    } else if (action === 'review-template') {
      await reviewTemplate(
        actionElement.dataset.templateId,
        actionElement.dataset.approved === 'true',
      );
    } else if (action === 'review-experiment') {
      await reviewExperiment(
        actionElement.dataset.experimentId,
        actionElement.dataset.approved === 'true',
      );
    } else if (action === 'recognize-template') {
      try {
        await recognizeTemplate(actionElement.dataset.templateId);
      } catch (_error) {
        // errorMessage already rendered the concrete recognition failure.
      }
    } else if (action === 'delete-template') {
      await deleteTemplate(actionElement.dataset.templateId);
    } else if (action === 'cancel-generation') {
      await cancelGeneration();
    } else if (action === 'new-project') {
      scienceState.modalProjectEdit = false;
      await openModal('project');
    } else if (action === 'edit-project') {
      scienceState.modalProjectEdit = true;
      await openModal('project');
    } else if (action === 'close-modal') {
      closeModal();
    } else if (action === 'submit-project') {
      const form = document.getElementById('science-project-form');
      if (form) await submitProject(form);
    } else if (action === 'tab') {
      await ensureTab(actionElement.dataset.scienceTab || 'overview');
    } else if (action === 'select-dataset') {
      setBusy('dataset');
      try {
        await loadDataset(actionElement.dataset.datasetId, false);
        scienceState.busy = '';
        rerender();
      } catch (error) {
        errorMessage(error);
      }
    } else if (action === 'rename-dataset') {
      await renameDataset();
    } else if (action === 'import-paste') {
      await importPaste();
    } else if (action === 'merge-datasets') {
      await mergeDatasets();
    } else if (action === 'delete-dataset') {
      await deleteDataset();
    } else if (action === 'view-version-diff') {
      await viewVersionDiff(actionElement.dataset.versionId);
    } else if (action === 'restore-version') {
      await restoreVersion(actionElement.dataset.versionId);
    } else if (action === 'delete-version') {
      await deleteVersion(actionElement.dataset.versionId);
    } else if (action === 'close-version-diff') {
      scienceState.versionDiff = null;
      rerender();
    } else if (action === 'import-sheet') {
      await importSheet();
    } else if (action === 'save-units') {
      await saveUnits();
    } else if (action === 'preview-page') {
      await changePreviewPage(Number(actionElement.dataset.page));
    } else if (action === 'run-preprocess') {
      await runPreprocess();
    } else if (action === 'reload-quality') {
      await ensureTab('quality');
    } else if (action === 'start-profile') {
      await startProfileJob();
    } else if (action === 'generate-plan') {
      await generatePlan();
    } else if (action === 'save-plan') {
      await savePlan();
    } else if (action === 'view-protocol') {
      viewProtocol(actionElement.dataset.protocolId);
    } else if (action === 'reuse-protocol') {
      reuseProtocol(actionElement.dataset.protocolId);
    } else if (action === 'select-method') {
      selectMethod(actionElement.dataset.methodId);
    } else if (action === 'validate-method') {
      await validateSelectedMethod();
    } else if (action === 'reload-runs') {
      await loadRunsAndRender();
    } else if (action === 'select-run') {
      await selectRun(actionElement.dataset.runId);
    } else if (action === 'explain-run') {
      await explainRun(actionElement.dataset.runId);
    } else if (action === 'rerun-run') {
      await rerun(actionElement.dataset.runId);
    } else if (action === 'compare-runs') {
      await compareRuns();
    } else if (action === 'cancel-job') {
      await cancelJob(actionElement.dataset.jobId);
    } else if (action === 'use-run-report') {
      useRunReport(actionElement.dataset.runId);
    } else if (action === 'select-figure') {
      scienceState.activeFigureId = actionElement.dataset.figureId;
      rerender();
      window.requestAnimationFrame(renderActivePlot);
    } else if (action === 'generate-figure') {
      await generateFigure();
    } else if (action === 'delete-figure') {
      await deleteFigure(actionElement.dataset.figureId);
    } else if (action === 'search-assets') {
      await searchAssets();
    } else if (action === 'delete-asset') {
      await deleteAsset(actionElement.dataset.assetId);
    } else if (action === 'open-ocr') {
      openOCR(actionElement.dataset.assetId);
    } else if (action === 'run-ocr') {
      await runOCR();
    } else if (action === 'save-ocr-text') {
      await saveOCRText();
    } else if (action === 'close-ocr') {
      scienceState.ocrTargetId = '';
      scienceState.ocrDraft = null;
      rerender();
    } else if (action === 'create-report') {
      await createReport();
    } else if (action === 'delete-report') {
      await deleteReport(actionElement.dataset.reportId);
    } else if (action === 'view-report') {
      scienceState.viewingReport = scienceState.reports.find((item) => item.id === actionElement.dataset.reportId) || null;
      rerender();
    } else if (action === 'close-report') {
      scienceState.viewingReport = null;
      rerender();
    } else if (action === 'reload-recycle') {
      await ensureTab('recycle');
    } else if (action === 'restore-recycle') {
      await restoreRecycleItem(actionElement);
    } else if (action === 'purge-recycle') {
      await purgeRecycleItem(actionElement);
    } else if (action === 'refresh-completeness') {
      await refreshCompleteness();
    } else if (action === 'delete-project') {
      await deleteProject();
    }
  }

  async function handleChange(event) {
    if (event.target.id === 'science-project-select') {
      scienceState.projectId = event.target.value;
      if (scienceState.projectId) localStorage.setItem(SCIENCE_STORAGE_KEY, scienceState.projectId);
      scienceState.activeDatasetId = '';
      scienceState.datasetDetail = null;
      scienceState.preview = null;
      scienceState.quality = null;
      scienceState.plan = null;
      scienceState.job = null;
      scienceState.tab = 'overview';
      setBusy('project-load');
      try {
        await loadProject();
        scienceState.busy = '';
        rerender();
      } catch (error) {
        errorMessage(error);
      }
    } else if (event.target.id === 'science-preprocess-type') {
      scienceState.preprocessType = event.target.value;
      rerender();
    } else if (event.target.id === 'science-dataset-file') {
      await uploadDataset(event.target.files[0]);
    } else if (event.target.id === 'science-asset-file') {
      await uploadAsset(event.target.files[0]);
    } else if (event.target.id === 'science-textbook-file') {
      await uploadTextbook(event.target.files[0]);
    } else if (event.target.id === 'science-template-file') {
      await uploadTemplate(event.target.files[0]);
    } else if (event.target.id === 'science-experiment-pack-file') {
      const file = event.target.files[0];
      if (!file) return;
      try {
        const payload = JSON.parse(await file.text());
        const item = await api('/catalog/import', {
          method: 'POST',
          body: JSON.stringify(payload),
        });
        notify(`实验“${item.title}”已导入私人目录。`);
        await loadCatalog(scienceState.catalogQuery, scienceState.catalogCategory);
      } catch (error) {
        errorMessage(error);
      }
    } else if (event.target.id === 'science-planck-csv-file') {
      await importPlanckCsv(event.target.files[0]);
    } else if (event.target.id === 'science-report-all-runs') {
      scienceState.reportIncludeAllRuns = event.target.checked;
      if (event.target.checked) scienceState.reportSelectedRunIds = [];
      rerender();
    } else if (event.target.matches('[data-report-run]')) {
      const runId = event.target.dataset.reportRun;
      const selected = new Set(scienceState.reportSelectedRunIds || []);
      if (event.target.checked) selected.add(runId);
      else selected.delete(runId);
      scienceState.reportSelectedRunIds = [...selected];
    }
  }

  async function handleSubmit(event) {
    if (event.target.id === 'science-catalog-search') {
      event.preventDefault();
      const query = document.getElementById('science-catalog-query')?.value.trim() || '';
      await loadCatalog(query, scienceState.catalogCategory);
    } else if (event.target.id === 'science-generation-form') {
      event.preventDefault();
      await startGeneration(event.target);
    } else if (event.target.id === 'science-project-form') {
      event.preventDefault();
      await submitProject(event.target);
    } else if (event.target.id === 'science-method-form') {
      event.preventDefault();
      await runSelectedMethod();
    } else if (event.target.id === 'science-planck-lab-form') {
      event.preventDefault();
      await calculatePlanckWorksheet();
    }
  }

  function handleInput(event) {
    if (event.target.matches('[data-planck-field]')) {
      updatePlanckInput(event.target);
    }
  }

  function ensureBound() {
    if (scienceState.bound) return;
    scienceState.bound = true;
    document.addEventListener('click', handleClick);
    document.addEventListener('change', handleChange);
    document.addEventListener('input', handleInput);
    document.addEventListener('submit', handleSubmit);
  }

  function render() {
    if (window.StudyForgeDesktop?.isCloud?.()) {
      return window.StudyForgeDesktop.renderScienceDemo();
    }
    ensureBound();
    if (!scienceState.ready && !scienceState.loading) {
      loadInitial();
      return `<div class="science-workbench"><section class="science-empty"><div><strong>正在读取科研项目</strong><p>加载项目、已注册方法和当前 Worker 边界。</p></div></section></div>`;
    }
    if (!scienceState.ready) {
      return `<div class="science-workbench"><section class="science-empty"><div><strong>${scienceState.error ? '加载失败' : '正在读取科研项目'}</strong><p>${esc(scienceState.error || '加载项目、已注册方法和当前 Worker 边界。')}</p></div></section></div>`;
    }
    window.requestAnimationFrame(() => {
      if (scienceState.tab === 'figures') renderActivePlot();
      if (scienceState.surface === 'catalog' && scienceState.selectedExperiment) {
        renderKaTeX();
      }
    });
    return renderWorkbench();
  }

  window.ScienceWorkbench = {
    render,
    openDeepLink,
    state: scienceState,
    reload: loadInitial,
  };
})();
