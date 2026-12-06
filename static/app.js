const state = {
  view: 'today',
  data: null,
  calendarMonth: new Date(),
  calendarRange: 'month',
  calendarWeekStart: null,
  calendarFilters: { courses: true, tasks: true, exams: true, academic: true },
  calendarStyle: { cellHeight: 114, radius: 14, opacity: 1 },
  calendarShowGridLines: true,
  todayShowCompleted: false,
  activeQuestion: 'q-1',
  selectedAnswer: '',
  answers: {},
  messages: [],
  citations: [],
  literatureItems: [],
  literatureQuery: '',
  literatureMode: 'explore',
  activePaperId: '',
  literatureMatrix: null,
  practiceMode: 'bank',
  knowledgeSourceIds: new Set(),
  knowledgeMode: 'reader',
  libraryDocs: [],
  activeLibraryId: '',
  activeLibraryDoc: null,
  libraryAnnotations: [],
  activeLibraryPage: 1,
  libraryViewMode: 'text',
  selectedQuote: '',
  activeCitation: null,
  dataMode: 'quality',
  workflowMode: 'project',
  modelProfiles: [],
  modelSettingsShowForm: false,
  modelSettingsSelectedId: '',
  careerProject: null,
  focusSession: null,
  focusPlannerTaskId: '',
  focusPlannerTaskTitle: '',
  focusPlannerTaskLegacy: false,
  focusWarningAccepted: false,
  dataset: null,
  legacyCourses: [],
  legacyTasks: [],
  legacyExamRoom: null,
  academicEvents: [],
  calendarSettings: { semester_start: '', semester_end: '', period_times: [] },
  achievements: null,
  focusStats: null,
  preferences: null,
  workspaceSettingsTab: 'workspace',
  accountSettingsSection: 'profile',
  parsedTasks: [],
  courseImportDrafts: [],
  courseImportMode: 'text',
  courseImportBusy: false,
  courseImportImage: '',
  courseEditSessions: [],
  courseEditWeeks: [],
  academicImportDrafts: [],
  academicImportImage: '',
  taskImportImage: '',
  examImportDrafts: [],
  examImportImage: '',
  readerRailCollapsed: false,
  immersiveReader: false,
  libraryShowPageFigure: true,
  libraryImportProgress: null,
  documentAnswer: null,
  documentQuestion: '',
  readingTrackedPages: new Set(),
  annotationQuote: '',
  annotationNote: '',
  selectionAnchor: null,
  readerPanelTab: 'notes',
  readerMarkColor: '#fbeaa8',
  libraryKeepFormatting: true,
  qaDocumentId: '',
  qaThread: [],
  qaCitations: [],
  qaExternal: [],
  qaBusy: false,
  readerHistory: [],
  aiPanelMode: 'explain',
  aiProgress: [],
  aiBusy: false,
  workflow: null,
  learningLibraries: [],
  aiConversations: [],
  aiConversationId: '',
  aiMessages: [],
  aiBusy: false,
  aiHistoryOpen: true,
  aiProjects: [],
  aiProjectId: '',
  aiProjectFilesOpen: false,
  aiPendingProjectFiles: [],
  aiArchivedConversationIds: new Set(),
  aiConversationMenuId: '',
  aiDirectoryHandles: {},
  aiPendingDirectoryHandle: null,
  aiVisibleProjectIds: [],
  voiceRecognition: null,
  experimentDataset: null,
  experimentDocumentText: '',
  experimentTemplateText: '',
  experimentRequirements: '',
  experimentMode: 'table',
  experimentChartType: 'bar',
  experimentXColumn: '',
  experimentYColumn: '',
  experimentGroupColumn: '',
  experimentUncertainty: null,
  experimentFit: null,
  experimentReport: '',
  experimentReportBusy: false,
  experimentProtocol: {
    confirmed: false,
    version: '',
    confirmedAt: '',
    experiment_type: '',
    sample_unit: '',
    unit_note: '',
    replicate_unit: '',
    missing_strategy: '',
    outlier_strategy: '',
    duplicate_strategy: '',
    uncertainty_mode: '',
    analysis_method: '',
    normalization: 'none',
    chart_type: 'bar',
    chart_x: '',
    chart_y: '',
    report_template: 'general',
  },
  hiddenExampleCourses: new Set(),
};

const API = '/api/v1';
const LEGACY_DEMO_COPILOT_ENDPOINT = '/api/v1/demo/copilot';
const GUEST_PREFERENCES_KEY = 'studyforge-guest-preferences';

const WORKSPACE_LABELS = {
  today: '今天',
  'ai-chat': 'AI 对话',
  calendar: '计划日历',
  knowledge: '资料知识库',
  practice: '练习与错题',
  literature: '文献研究',
  data: '实验与数据处理',
  internships: '实习机会',
  career: '成长档案',
  office: '校园',
  life: '生活',
};

const TODAY_WIDGET_LABELS = {
  focus_action: '开启专注',
  focus_metric: '今日专注统计',
  schedule: '今天的学习节奏',
  wrong_books: '错题本快捷入口',
  documents: '资料续读',
  tasks: '今日任务',
};

const PAGE_COPY_DEFAULTS = {
  today: {
    title: '今天，先把最重要的一步走稳。',
    subtitle: '只看今天真正要推进的任务、课程和资料。',
  },
  'ai-chat': {
    title: '一个专注于问答的 AI 对话。',
    subtitle: '对话会保存在当前账号，可从左侧历史记录继续。',
  },
  calendar: {
    title: '课程、作业和复习放在同一张时间表上。',
    subtitle: '课表支持截图、口述、周视图和月视图；点击课程可编辑或删除。',
  },
  knowledge: {
    title: '读资料，也读依据。',
    subtitle: '导入教材与讲义，阅读原文、写批注并追问。',
  },
  practice: {
    title: '练习与错题',
    subtitle: '从导入、错题本到复习记录，保留完整学习轨迹。',
  },
  literature: {
    title: '从一篇论文，走向一张研究地图。',
    subtitle: '搜索、收藏和笔记先形成证据库，再整理研究结构。',
  },
  data: {
    title: '从原始读数，到可追溯的处理结果。',
    subtitle: '在同一个项目中完成数据版本、质量检查、AI 方案、真实计算、图表与报告。',
  },
  internships: {
    title: '把适合你的实习，放到可以行动的位置。',
    subtitle: '先筛选真实岗位，再用 AI 理解匹配并继续追问。',
  },
  career: {
    title: '把真实学习记录，整理成可核验的学习成果总结。',
    subtitle: '只整理已有证据，不替学生虚构项目。',
  },
};

const DEFAULT_WORKSPACE_ORDER = [
  'today',
  'calendar',
  'practice',
  'knowledge',
  'literature',
  'data',
  'internships',
  'career',
  'ai-chat',
];

const PREVIOUS_WORKSPACE_ORDER = [
  'today', 'ai-chat', 'calendar', 'knowledge', 'practice',
  'literature', 'data', 'internships', 'career',
];

const HIDDEN_WORKSPACES = new Set(['internships']);

const LEGACY_WORKSPACE_ORDER = [
  'today',
  'ai-chat',
  'calendar',
  'knowledge',
  'practice',
  'literature',
  'data',
  'workflow',
  'career',
];

const LEGACY_WORKSPACE_ORDER_FILTERED = [
  'today',
  'ai-chat',
  'calendar',
  'knowledge',
  'practice',
  'literature',
  'data',
  'career',
];

const DEFAULT_PREFERENCES = {
  visible_workspaces: [...DEFAULT_WORKSPACE_ORDER],
  workspace_order: [...DEFAULT_WORKSPACE_ORDER],
  today_layout: {
    focus_action: { visible: true, order: 1, width: 2, height: 1 },
    focus_metric: { visible: true, order: 2, width: 1, height: 1 },
    schedule: { visible: true, order: 3, width: 1, height: 1 },
    tasks: { visible: true, order: 4, width: 3, height: 1 },
    wrong_books: { visible: true, order: 5, width: 1, height: 1 },
    documents: { visible: true, order: 6, width: 1, height: 1 },
  },
  view_copy: {},
  hidden_example_courses: [],
  exam_countdown_mode: 'next',
};

const DEFAULT_PERIOD_TIMES = [
  ['08:00', '08:45'], ['08:55', '09:40'], ['10:00', '10:45'],
  ['10:55', '11:40'], ['14:00', '14:45'], ['14:55', '15:40'],
  ['16:00', '16:45'], ['16:55', '17:40'], ['19:00', '19:45'],
  ['19:55', '20:40'],
].map(([start, end], index) => ({ index: index + 1, start, end }));

function timeToMinutes(value) {
  const match = String(value || '').match(/^(\d{1,2}):(\d{2})$/);
  if (!match) return null;
  const hour = Number(match[1]);
  const minute = Number(match[2]);
  if (hour > 23 || minute > 59) return null;
  return hour * 60 + minute;
}

function minutesToTime(value) {
  const normalized = ((Math.round(value) % 1440) + 1440) % 1440;
  return `${String(Math.floor(normalized / 60)).padStart(2, '0')}:${String(normalized % 60).padStart(2, '0')}`;
}

function inferPeriodDuration(periods) {
  const first = periods?.[0];
  const start = timeToMinutes(first?.start);
  const end = timeToMinutes(first?.end);
  return start !== null && end !== null && end > start ? end - start : 45;
}

function inferPeriodBreak(periods) {
  const firstEnd = timeToMinutes(periods?.[0]?.end);
  const secondStart = timeToMinutes(periods?.[1]?.start);
  return firstEnd !== null && secondStart !== null && secondStart >= firstEnd
    ? secondStart - firstEnd
    : 10;
}

const MODEL_PRESETS = {
  deepseek: {
    label: 'DeepSeek Flash',
    model: 'deepseek-flash',
    base: 'https://api.deepseek.com',
    api_key_url: 'https://platform.deepseek.com/api_keys',
    note: 'DeepSeek 官方当前模型 ID。Flash 支持文字、推理和视觉图片输入。',
  },
  deepseek_pro: {
    label: 'DeepSeek V4 Pro',
    model: 'deepseek-v4-pro',
    base: 'https://api.deepseek.com',
    api_key_url: 'https://platform.deepseek.com/api_keys',
    note: 'DeepSeek V4 Pro 适合复杂推理和长上下文，但官方定价表标注不支持图片输入。',
  },
  qwen: {
    label: '通义千问 / 阿里云百炼',
    model: 'qwen-vl-max',
    base: 'https://dashscope.aliyuncs.com/compatible-mode/v1',
    api_key_url: 'https://bailian.console.aliyun.com/',
    note: 'qwen-vl 系列支持文字和图片，国内访问较方便。',
  },
  openai: {
    label: 'OpenAI',
    model: 'gpt-4.1-mini',
    base: 'https://api.openai.com/v1',
    api_key_url: 'https://platform.openai.com/api-keys',
    note: '支持文字和视觉输入，需要可访问 OpenAI 的网络环境。',
  },
  moonshot: {
    label: '月之暗面 Kimi',
    model: 'moonshot-v1-8k-vision-preview',
    base: 'https://api.moonshot.cn/v1',
    api_key_url: 'https://platform.moonshot.cn/console/api-keys',
    note: '可选用 Kimi 的文字或视觉模型，模型名称可在保存前修改。',
  },
  zhipu: {
    label: '智谱 GLM',
    model: 'glm-4.1v-thinking-flash',
    base: 'https://open.bigmodel.cn/api/paas/v4',
    api_key_url: 'https://open.bigmodel.cn/usercenter/apikeys',
    note: 'GLM 视觉模型适合图片表格、课表和题目识别。',
  },
  siliconflow: {
    label: '硅基流动 SiliconFlow',
    model: 'Qwen/Qwen2.5-VL-72B-Instruct',
    base: 'https://api.siliconflow.cn/v1',
    api_key_url: 'https://cloud.siliconflow.cn/account/ak',
    note: '聚合多种开源模型，可选择 Qwen-VL 等视觉模型。',
  },
  openrouter: {
    label: 'OpenRouter',
    model: 'openai/gpt-4.1-mini',
    base: 'https://openrouter.ai/api/v1',
    api_key_url: 'https://openrouter.ai/settings/keys',
    note: '一个 Key 可切换多家模型供应商，模型名称需使用 OpenRouter ID。',
  },
  volcengine: {
    label: '火山方舟 / 豆包',
    model: 'doubao-1-5-vision-pro-32k',
    base: 'https://ark.cn-beijing.volces.com/api/v3',
    api_key_url: 'https://console.volcengine.com/ark',
    note: '豆包视觉模型支持图片理解，具体推理接入点以控制台为准。',
  },
  groq: {
    label: 'Groq',
    model: 'meta-llama/llama-4-scout-17b-16e-instruct',
    base: 'https://api.groq.com/openai/v1',
    api_key_url: 'https://console.groq.com/keys',
    note: '响应速度快，可用模型和视觉能力以控制台当前列表为准。',
  },
  together: {
    label: 'Together AI',
    model: 'Qwen/Qwen2.5-VL-72B-Instruct',
    base: 'https://api.together.xyz/v1',
    api_key_url: 'https://api.together.ai/settings/api-keys',
    note: '提供多种开源视觉和文本模型。',
  },
  mistral: {
    label: 'Mistral AI',
    model: 'pixtral-large-latest',
    base: 'https://api.mistral.ai/v1',
    api_key_url: 'https://console.mistral.ai/api-keys',
    note: 'Pixtral 系列支持图片理解。',
  },
  custom: {
    label: '自定义 OpenAI 兼容接口',
    model: 'your-model-name',
    base: 'https://api.example.com/v1',
    api_key_url: '',
    note: '适用于任何兼容 /chat/completions 的服务，请自行填写接口地址。',
  },
};

const titles = {
  today: '今天',
  'ai-chat': 'AI 对话',
  calendar: '计划日历',
  knowledge: '资料知识库',
  practice: '练习与错题',
  literature: '文献研究',
  data: '实验与数据处理',
  internships: '实习机会',
  career: '成长档案',
  office: '校园',
  life: '生活',
};

const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];

function icon(name) {
  return `<svg aria-hidden="true"><use href="#icon-${name}"></use></svg>`;
}

function escapeHtml(value) {
  return String(value ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#039;');
}

function escapeAttr(value) {
  return escapeHtml(value).replaceAll('`', '&#096;');
}

function localDateString(value = new Date()) {
  const year = value.getFullYear();
  const month = String(value.getMonth() + 1).padStart(2, '0');
  const day = String(value.getDate()).padStart(2, '0');
  return `${year}-${month}-${day}`;
}

function startOfWeek(value = new Date()) {
  const date = new Date(value.getFullYear(), value.getMonth(), value.getDate(), 9);
  date.setDate(date.getDate() - ((date.getDay() + 6) % 7));
  return date;
}

function addDays(value, days) {
  const date = new Date(value.getFullYear(), value.getMonth(), value.getDate(), 9);
  date.setDate(date.getDate() + days);
  return date;
}

function monthDayLabel(value) {
  return `${value.getMonth() + 1}月${value.getDate()}日`;
}

function datesInRange(startDate, endDate, limit = 90) {
  const start = new Date(`${startDate}T09:00:00`);
  const end = new Date(`${(endDate || startDate)}T09:00:00`);
  if (Number.isNaN(start.getTime()) || Number.isNaN(end.getTime())) return [];
  const dates = [];
  for (let cursor = start, count = 0; cursor <= end && count < limit; cursor = addDays(cursor, 1), count += 1) {
    dates.push(localDateString(cursor));
  }
  return dates;
}

function safeJson(value, fallback) {
  if (Array.isArray(value) || (value && typeof value === 'object')) return value;
  try {
    return JSON.parse(value || '');
  } catch {
    return fallback;
  }
}

function courseSessions(course) {
  const sessions = safeJson(course.sessions_json, []);
  if (Array.isArray(sessions) && sessions.length) return sessions;
  return [{
    weekday: Number(course.weekday || 1),
    start_time: course.start_time || '08:00',
    end_time: course.end_time || '09:40',
    location: course.location || '',
    period_start: null,
    period_end: null,
  }];
}

function calendarWeekCount() {
  const start = state.calendarSettings.semester_start;
  const end = state.calendarSettings.semester_end;
  if (!start || !end) return 18;
  const days = Math.floor((new Date(`${end}T09:00:00`) - new Date(`${start}T09:00:00`)) / 86400000);
  return Math.max(1, Math.ceil((days + 1) / 7));
}

function courseWeekNumbers(course) {
  const stored = safeJson(course.week_numbers_json, []);
  if (Array.isArray(stored) && stored.length) return stored.map(Number);
  const weeks = String(course.weeks || '').trim();
  const numbers = [];
  weeks.split(',').map((part) => part.trim()).filter(Boolean).forEach((part) => {
    const range = part.match(/^(\d+)-(\d+)$/);
    if (range) {
      for (let value = Number(range[1]); value <= Number(range[2]); value += 1) numbers.push(value);
    } else if (/^\d+$/.test(part)) {
      numbers.push(Number(part));
    }
  });
  const count = calendarWeekCount();
  const source = numbers.length ? numbers : Array.from({ length: count }, (_, index) => index + 1);
  if (course.week_parity === 'odd') return source.filter((value) => value % 2 === 1);
  if (course.week_parity === 'even') return source.filter((value) => value % 2 === 0);
  return source;
}

function dateCourseWeek(date) {
  const start = state.calendarSettings.semester_start;
  if (!start) return null;
  const diff = Math.floor((new Date(`${date}T09:00:00`) - new Date(`${start}T09:00:00`)) / 86400000);
  if (diff < 0) return 0;
  return Math.floor(diff / 7) + 1;
}

function courseMatchesDate(course, date) {
  if (!state.calendarSettings.semester_start) return true;
  const week = dateCourseWeek(date);
  return week !== null && courseWeekNumbers(course).includes(week);
}

function applyCleanInstallLocalReset() {
  const marker = 'sf-clean-install-v1';
  if (localStorage.getItem(marker)) return;
  for (const key of Object.keys(localStorage)) {
    if (key.startsWith('studyforge-')) localStorage.removeItem(key);
  }
  localStorage.setItem(marker, '1');
  try {
    indexedDB.deleteDatabase('studyforge-ai-workspaces');
  } catch {
    // Browser privacy modes may reject IndexedDB cleanup.
  }
}

function loadUiPreferences() {
  try {
    const calendar = JSON.parse(localStorage.getItem('studyforge-calendar-preferences') || '{}');
    state.calendarRange = calendar.range === 'week' || (!calendar.range && window.matchMedia('(max-width: 760px)').matches)
      ? 'week' : 'month';
    state.calendarFilters = {
      courses: calendar.filters?.courses !== false,
      tasks: calendar.filters?.tasks !== false,
      exams: calendar.filters?.exams !== false,
      academic: calendar.filters?.academic !== false,
    };
    state.calendarStyle = {
      cellHeight: Number(calendar.style?.cellHeight) || 114,
      radius: Number.isFinite(Number(calendar.style?.radius)) ? Number(calendar.style.radius) : 14,
      opacity: Number(calendar.style?.opacity) || 1,
    };
    state.calendarShowGridLines = calendar.showGridLines !== false;
  } catch {
    // Use defaults when local preferences are unavailable or invalid.
  }
  state.calendarWeekStart = localDateString(startOfWeek(new Date()));
  state.aiHistoryOpen = !window.matchMedia('(max-width: 760px)').matches;
}

function saveUiPreferences() {
  localStorage.setItem('studyforge-calendar-preferences', JSON.stringify({
    range: state.calendarRange,
    filters: state.calendarFilters,
    style: state.calendarStyle,
    showGridLines: state.calendarShowGridLines,
  }));
}

async function api(path, options = {}) {
  const requestPath = path.startsWith('/api/')
    ? path
    : `${API}${path.startsWith('/') ? '' : '/'}${path}`;
  const body = options.body !== undefined
    && options.body !== null
    && typeof options.body !== 'string'
    && !(options.body instanceof FormData)
    && !(options.body instanceof Blob)
    ? JSON.stringify(options.body)
    : options.body;
  const requestOptions = {
    credentials: 'same-origin',
    headers: {
      ...(typeof body === 'string' ? { 'Content-Type': 'application/json' } : {}),
      ...(options.headers || {}),
    },
    ...options,
    body,
  };
  try {
    const auth = window.StudyForgeAuth;
    if (auth?.request) return await auth.request(requestPath, requestOptions);
    const response = await fetch(requestPath, requestOptions);
    if (!response.ok) throw new Error(`请求失败 (${response.status})`);
    return response.json();
  } catch (error) {
    // 405 只有一个原因：服务端进程还是旧代码，这个接口还没加载
    if (error.status === 405) {
      error.message = '服务端还在跑旧版本（接口未加载），请关闭正在运行的服务窗口并重新启动 NovaFlow，再试一次。';
    }
    if (
      error.status === 401
      && window.StudyForgeAuth?.state?.enabled
      && !requestPath.startsWith('/api/v1/auth/')
    ) {
      window.location.replace(window.StudyForgeAuth.loginUrl(
        `${window.location.pathname}${window.location.search}${window.location.hash}`,
      ));
    }
    throw error;
  }
}

function toast(message) {
  const element = $('#toast');
  element.textContent = message;
  element.classList.add('is-visible');
  window.clearTimeout(toast.timer);
  toast.timer = window.setTimeout(() => element.classList.remove('is-visible'), 2600);
}

function setView(view, { updateHash = true, resetPractice = true } = {}) {
  if (view === 'internships' && !window.__studyForgeInternshipsEnabled) {
    view = 'today';
  }
  if (!titles[view]) view = 'today';
  if (view === 'practice' && resetPractice) {
    state.practiceMode = 'bank';
    if (typeof examBankState !== 'undefined') {
      examBankState.pageMode = 'import';
      examBankState.captureMode = '';
    }
  }
  // 离开资料库时同步退出沉浸，避免下次进来莫名进入全屏
  if (state.immersiveReader && view !== 'knowledge') {
    state.immersiveReader = false;
    if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
  }
  if (state.view === 'literature' && view !== 'literature') {
    window.StudyForgeLiterature?.unmount?.();
  }
  if (view !== state.view) stopVoiceInput();
  state.view = view;
  if (updateHash) {
    history.pushState(null, '', `#/${view}`);
  }
  $('#current-title').textContent = titles[view];
  syncLearningNav(view);
  window.StudyForgeOffice?.setActive?.(
    view === 'office' || view === 'life' ? view : 'study',
  );
  document.body.classList.remove('menu-open');
  render();
  requestAnimationFrame(() => window.scrollTo({ top: 0, left: 0, behavior: 'auto' }));
}

function parseLocationRoute() {
  const raw = location.hash.replace(/^#\/?/, '');
  const [viewRaw, queryRaw = ''] = raw.split('?', 2);
  return {
    view: titles[viewRaw] ? viewRaw : 'today',
    params: Object.fromEntries(new URLSearchParams(queryRaw)),
  };
}

async function openFocusRecordDetail(focusId) {
  try {
    const result = await api(`/api/v1/learning/focus/${encodeURIComponent(focusId)}`);
    const item = result.item;
    openOverlay(`
      <div class="overlay-head"><div><span class="tag">专注记录</span><h2>${Number(item.actual_min || 0)} 分钟有效专注</h2><p>${item.completed ? '已完成' : '未完成'} · ${escapeHtml(item.started_at)} → ${escapeHtml(item.ended_at || '')}</p></div><button type="button" class="icon-close" data-close-overlay>${icon('close')}</button></div>
      <div class="course-detail-sheet">
        <section><span>计划时长</span><p>${Number(item.planned_min || 0)} 分钟</p></section>
        <section><span>实际时长</span><p>${Number(item.actual_min || 0)} 分钟</p></section>
        <section><span>关联任务</span><p>${escapeHtml(item.task_id || '未关联任务')}</p></section>
        <section><span>记录编号</span><p>${escapeHtml(item.id)}</p></section>
      </div>
      <div class="overlay-actions"><button type="button" class="button-primary" data-close-overlay>关闭</button></div>
    `, 'focus-detail-overlay');
  } catch (error) {
    toast(error.message);
  }
}

async function openCourseMaterialDetail(courseId, materialId) {
  try {
    const result = await api(`/api/v1/learning/courses/${encodeURIComponent(courseId)}/materials`);
    const item = (result.items || []).find((entry) => String(entry.id) === String(materialId));
    if (!item) {
      toast('课程笔记不存在或已经被删除。');
      return;
    }
    openOverlay(`
      <div class="overlay-head"><div><span class="tag">课程笔记</span><h2>${escapeHtml(item.title)}</h2><p>来源课程 ${escapeHtml(courseId)} · ${escapeHtml(item.created_at)}</p></div><button type="button" class="icon-close" data-close-overlay>${icon('close')}</button></div>
      <article class="rich-answer course-material-deep-link">${renderRichText(item.content || '')}</article>
      <div class="overlay-actions"><button type="button" class="button-primary" data-close-overlay>关闭</button></div>
    `, 'course-material-overlay');
  } catch (error) {
    toast(error.message);
  }
}

async function applyDeepLink(route) {
  const params = route.params;
  if (route.view === 'today' && params.task) {
    openTaskDetail(params.task);
    return;
  }
  if (route.view === 'today' && params.focus) {
    await openFocusRecordDetail(params.focus);
    return;
  }
  if (route.view === 'knowledge' && params.doc) {
    state.knowledgeMode = 'reader';
    try {
      await openLibraryDoc(params.doc, false);
      const pageCount = state.activeLibraryDoc?.page_count || 0;
      state.activeLibraryPage = Math.max(
        1,
        Math.min(Number(params.page) || 1, pageCount || Number(params.page) || 1),
      );
      state.libraryViewMode = 'text';
      render();
      if (params.annotation) {
        requestAnimationFrame(() => {
          const card = document.querySelector(
            `[data-annotation-card="${CSS.escape(params.annotation)}"]`,
          );
          if (!card) {
            toast('笔记记录不存在或已经被删除。');
            return;
          }
          card.classList.add('is-deep-linked');
          card.scrollIntoView({ behavior: 'smooth', block: 'center' });
        });
      }
    } catch (error) {
      toast('资料不存在或已经被删除。');
    }
    return;
  }
  if (route.view === 'calendar' && params.course) {
    if (params.material) {
      await openCourseMaterialDetail(params.course, params.material);
    } else {
      openCourseDetail(params.course);
      if (!state.legacyCourses.some((item) => String(item.id) === String(params.course))) {
        toast('课程不存在或已经被删除。');
      }
    }
    return;
  }
  if (route.view === 'practice') {
    state.practiceMode = params.mode || 'practice';
    if (state.practiceMode === 'questionBank' && params.question) {
      await window.ExamBankFeature?.openQuestion?.(params.question);
    } else if (params.library && params.question) {
      await window.StudyForgePracticeFeature?.openDeepLink?.(
        params.library,
        params.question,
      );
    }
    return;
  }
  if (route.view === 'data' && (params.project || params.run || params.report)) {
    await window.ScienceWorkbench?.openDeepLink?.(params);
  }
}

function navigateFromLocation() {
  const route = parseLocationRoute();
  if (route.view !== state.view) {
    setView(route.view, { updateHash: false, resetPractice: false });
  } else {
    $('#current-title').textContent = titles[route.view];
    syncLearningNav(route.view);
    render();
  }
  requestAnimationFrame(() => {
    applyDeepLink(route).catch((error) => toast(error.message));
  });
}

function navigateToLocation(url, { replace = false } = {}) {
  const target = String(url || '#/today');
  if (replace) history.replaceState(null, '', target);
  else history.pushState(null, '', target);
  navigateFromLocation();
}

window.StudyForgeNavigate = navigateToLocation;
window.StudyForgeSetView = setView;

function render() {
  if (!state.data) return;
  document.body.classList.toggle('ai-workspace-open', state.view === 'ai-chat');
  const root = $('#view-root');
  const renderers = {
    today: renderToday,
    'ai-chat': () => window.StudyForgeAgentWorkspace?.render?.() || renderAiChat(),
    calendar: renderCalendar,
    knowledge: renderKnowledge,
    practice: renderPractice,
    literature: () => (
      window.StudyForgeLiterature?.render
        ? '<div id="literature-feature-host" class="literature-feature-host"></div>'
        : renderLiterature()
    ),
    data: () => window.ScienceWorkbench?.render?.() || '<section class="empty-state-large"><strong>正在加载实验工作台</strong><p>请刷新页面重新载入实验目录。</p></section>',
    internships: () => window.StudyForgeInternships?.render?.() || '<section class="empty-state-large"><strong>正在加载实习机会</strong><p>请刷新页面重新载入实习模块。</p></section>',
    career: renderCareer,
    office: () => window.StudyForgeOffice?.render?.() || '<section class="empty-state-large"><strong>正在加载校园事务</strong><p>请刷新页面重新载入校园模块。</p></section>',
    life: () => window.StudyForgeLife?.render?.() || '<section class="empty-state-large"><strong>正在加载生活工作台</strong><p>请刷新页面重新载入生活模块。</p></section>',
  };
  root.innerHTML = `<section class="view-page view-page-${escapeAttr(state.view)}">${renderers[state.view]()}</section>`;
  if (state.view === 'literature' && window.StudyForgeLiterature?.mount) {
    const host = $('#literature-feature-host');
    if (host) {
      window.setTimeout(() => {
        window.StudyForgeLiterature.mount(host).catch((error) => {
          toast(error.message);
        });
      }, 0);
    }
  }
  if (state.view === 'internships' && window.StudyForgeInternships?.mount) {
    const feature = $('.internship-hub');
    if (feature) {
      window.setTimeout(() => window.StudyForgeInternships.mount(feature), 0);
    }
  }
  if (state.view === 'office') {
    const officeRoot = $('#office-root');
    if (officeRoot) {
      window.setTimeout(() => window.StudyForgeOffice?.mount?.(officeRoot), 0);
    }
  }
  if (state.view === 'life') {
    window.setTimeout(() => window.StudyForgeLife?.mount?.(), 0);
  }
  requestAnimationFrame(() => typesetMath(root));
  scheduleAdaptiveScroll();
  if (state.view === 'calendar') scheduleCalendarRenderScale();
  if (state.view === 'knowledge') {
    requestAnimationFrame(() => $('#knowledge-question')?.focus());
    if (state.knowledgeMode === 'reader') {
      window.setTimeout(recordReaderPageView, 0);
    }
  }
  if (
    state.view === 'practice'
    && ['bank', 'questionBank', 'trash'].includes(state.practiceMode)
    && typeof loadExamBank === 'function'
  ) {
    window.setTimeout(() => loadExamBank(), 0);
  }
  syncImmersiveChrome();
  syncVoiceButtons();
}

function typesetMath(root = document) {
  if (typeof window.renderMathInElement !== 'function') return;
  try {
    window.renderMathInElement(root, {
      delimiters: [
        { left: '$$', right: '$$', display: true },
        { left: '\\[', right: '\\]', display: true },
        { left: '$', right: '$', display: false },
        { left: '\\(', right: '\\)', display: false },
      ],
      throwOnError: false,
      strict: false,
      ignoredTags: ['script', 'noscript', 'style', 'textarea', 'pre', 'code', 'option'],
    });
  } catch {
    // Keep the source text readable if a formula cannot be parsed.
  }
}

let adaptiveScrollFrame = 0;
let calendarScaleFrame = 0;

function updateAdaptiveScroll() {
  adaptiveScrollFrame = 0;
  $$('[data-adaptive-scroll]').forEach((element) => {
    const hasOverflow = element.scrollHeight > element.clientHeight + 2;
    element.classList.toggle('has-overflow', hasOverflow);
    if (!hasOverflow) element.scrollTop = 0;
  });
}

function updateCalendarRenderScale() {
  calendarScaleFrame = 0;
  const sheet = document.querySelector('.view-page-calendar .calendar-sheet');
  const grid = sheet?.querySelector('.calendar-grid');
  const weekdays = sheet?.querySelector('.calendar-weekdays');
  const head = sheet?.querySelector('.calendar-head');
  if (!sheet || !grid || !weekdays || !head) return;
  const weeks = Math.max(5, Math.ceil(grid.children.length / 7));
  const available = sheet.clientHeight - head.offsetHeight - weekdays.offsetHeight;
  const scale = Math.min(1, Math.max(0.62, available / (weeks * 114)));
  sheet.style.setProperty('--calendar-render-scale', scale.toFixed(3));
}

function scheduleCalendarRenderScale() {
  window.cancelAnimationFrame(calendarScaleFrame);
  calendarScaleFrame = window.requestAnimationFrame(() => {
    calendarScaleFrame = window.requestAnimationFrame(updateCalendarRenderScale);
  });
}

function scheduleAdaptiveScroll() {
  window.cancelAnimationFrame(adaptiveScrollFrame);
  adaptiveScrollFrame = window.requestAnimationFrame(() => {
    adaptiveScrollFrame = window.requestAnimationFrame(updateAdaptiveScroll);
  });
}

function pageHead(title, subtitle, date = '', options = {}) {
  const copy = mergedPreferences(state.preferences).view_copy?.[state.view] || {};
  const visibleTitle = copy.title_visible === true;
  const visibleSubtitle = copy.subtitle_visible === true;
  const inlineDate = options.inlineDate === true;
  const finalTitle = copy.title?.trim() || title;
  const finalSubtitle = copy.subtitle?.trim() || subtitle;
  if (!visibleTitle && !visibleSubtitle) {
    if (!date) return '';
    return `
      <header class="page-head is-copy-hidden ${inlineDate ? 'is-inline-date' : ''}">
        <div class="page-date ${inlineDate ? 'is-inline' : ''}">${escapeHtml(date)}</div>
      </header>`;
  }
  const titleMarkup = visibleTitle ? `<h1>${escapeHtml(finalTitle)}</h1>` : '';
  const dateMarkup = date
    ? `<div class="page-date ${inlineDate ? 'is-inline' : ''}">${escapeHtml(date)}</div>`
    : '';
  return `
    <header class="page-head ${inlineDate ? 'is-inline-date' : ''}">
      <div class="page-heading">
        ${inlineDate
          ? `<div class="page-heading-title-row">${titleMarkup}${dateMarkup}</div>`
          : titleMarkup}
        ${visibleSubtitle ? `<p>${escapeHtml(finalSubtitle)}</p>` : ''}
      </div>
      ${inlineDate ? '' : dateMarkup}
    </header>`;
}

function sectionTabs(items, current, attribute) {
  return `
    <nav class="section-tabs" aria-label="页面分区">
      ${items.map(([value, label]) => `
        <button type="button" class="section-tab ${value === current ? 'is-active' : ''}" ${attribute}="${escapeAttr(value)}">
          ${escapeHtml(label)}
        </button>`).join('')}
    </nav>`;
}

function openOverlay(content, className = '') {
  $$('#page-overlay').forEach((element) => element.remove());
  const overlay = document.createElement('div');
  overlay.className = `overlay ${className}`.trim();
  overlay.id = 'page-overlay';
  overlay.innerHTML = `<div class="overlay-panel">${content}</div>`;
  document.body.appendChild(overlay);
  requestAnimationFrame(() => overlay.classList.add('is-open'));
}

function closeOverlay() {
  const overlay = $('#page-overlay');
  if (!overlay) return;
  overlay.classList.remove('is-open');
  window.setTimeout(() => overlay.remove(), 160);
}

function openDrawer(html) {
  openOverlay(`<div class="compat-drawer">${html}</div>`, 'compat-overlay');
}

function closeDrawer() {
  closeOverlay();
}

function mergedPreferences(value) {
  const visible = Array.isArray(value?.visible_workspaces)
    ? value.visible_workspaces.filter(
        (key) => WORKSPACE_LABELS[key] && !HIDDEN_WORKSPACES.has(key)
      )
    : [...DEFAULT_PREFERENCES.visible_workspaces];
  let order = Array.isArray(value?.workspace_order)
    ? value.workspace_order.filter(
        (key) => WORKSPACE_LABELS[key] && !HIDDEN_WORKSPACES.has(key)
      )
    : [...DEFAULT_PREFERENCES.workspace_order];
  if ((
    order.length === PREVIOUS_WORKSPACE_ORDER.length
    && order.every((key, index) => key === PREVIOUS_WORKSPACE_ORDER[index])
  ) || (
    order.length === PREVIOUS_WORKSPACE_ORDER.filter((key) => !HIDDEN_WORKSPACES.has(key)).length
    && order.every((key, index) => key === PREVIOUS_WORKSPACE_ORDER.filter((item) => !HIDDEN_WORKSPACES.has(item))[index])
  ) || (
    order.length === LEGACY_WORKSPACE_ORDER.length
    && order.every((key, index) => key === LEGACY_WORKSPACE_ORDER[index])
  ) || (
    order.length === LEGACY_WORKSPACE_ORDER_FILTERED.length
    && order.every((key, index) => key === LEGACY_WORKSPACE_ORDER_FILTERED[index])
  )) {
    order = [...DEFAULT_WORKSPACE_ORDER];
  }
  Object.keys(WORKSPACE_LABELS).forEach((key) => {
    if (!order.includes(key)) order.push(key);
  });
  return {
    visible_workspaces: visible,
    workspace_order: order,
    view_copy: value?.view_copy && typeof value.view_copy === 'object'
      ? value.view_copy
      : {},
    hidden_example_courses: Array.isArray(value?.hidden_example_courses)
      ? value.hidden_example_courses
      : [],
    exam_countdown_mode: value?.exam_countdown_mode === 'all' ? 'all' : 'next',
    today_layout: {
      ...DEFAULT_PREFERENCES.today_layout,
      ...(value?.today_layout || {}),
    },
  };
}

function syncLearningNav(view = state.view) {
  $$('#learning-nav .nav-item').forEach((item) => {
    const active = item.dataset.view === view;
    item.classList.toggle('is-active', active);
    if (active) item.setAttribute('aria-current', 'page');
    else item.removeAttribute('aria-current');
  });
  $$('#learning-nav .workspace-nav-group').forEach((group) => {
    const active = Boolean(group.querySelector(`.nav-item[data-view="${view}"]`));
    group.classList.toggle('is-current', active);
    if (active) group.open = true;
  });
}

function applyWorkspacePreferences() {
  const preferences = mergedPreferences(state.preferences);
  state.preferences = preferences;
  const nav = $('#learning-nav');
  preferences.workspace_order.forEach((view) => {
    const item = nav?.querySelector(`.nav-item[data-view="${view}"]`);
    if (item && item.parentElement?.classList.contains('workspace-nav-group')) {
      item.parentElement.appendChild(item);
    }
  });
  $$('#learning-nav .nav-item').forEach((item) => {
    item.hidden = HIDDEN_WORKSPACES.has(item.dataset.view)
      || !preferences.visible_workspaces.includes(item.dataset.view);
  });
  $$('#learning-nav .workspace-nav-group').forEach((group) => {
    group.hidden = !Array.from(group.querySelectorAll('.nav-item')).some((item) => !item.hidden);
  });
  syncLearningNav();
  const accountButton = $('#account-settings-button');
  if (accountButton) {
    const displayName = state.user?.anonymous
      ? '登录'
      : (state.user?.display_name || state.user?.name || '我的账号');
    const avatar = $('.sidebar-account-avatar', accountButton);
    const label = $('#account-settings-label');
    if (avatar) avatar.textContent = state.user?.anonymous ? '→' : displayName.slice(0, 1);
    if (label) label.textContent = state.user?.anonymous ? '登录 / 注册' : '账号与设置';
    accountButton.setAttribute('aria-label', state.user?.anonymous ? '登录' : '账号与设置');
    accountButton.classList.toggle('is-authenticated', Boolean(state.user && !state.user.anonymous));
  }
}

function visibleExampleCourses() {
  if (state.user && !state.user.anonymous) return [];
  return (state.data?.courses || []).filter(
    (course) => !state.hiddenExampleCourses.has(String(course.id)),
  );
}

async function persistWorkspacePreferences(patch = {}) {
  const preferences = mergedPreferences(state.preferences);
  const payload = {
    visible_workspaces: preferences.visible_workspaces,
    workspace_order: preferences.workspace_order,
    today_layout: preferences.today_layout,
    view_copy: preferences.view_copy,
    hidden_example_courses: [...state.hiddenExampleCourses],
    exam_countdown_mode: preferences.exam_countdown_mode,
    ...patch,
  };
  if (state.user?.anonymous) {
    state.preferences = mergedPreferences(payload);
    localStorage.setItem(GUEST_PREFERENCES_KEY, JSON.stringify(state.preferences));
  } else if (state.user?.auth_source === 'cloud') {
    state.preferences = mergedPreferences(payload);
    localStorage.setItem(
      `studyforge-cloud-preferences:${state.user.user_id}`,
      JSON.stringify(state.preferences),
    );
  } else {
    state.preferences = await api('/api/v1/experience/preferences', {
      method: 'PUT',
      body: JSON.stringify(payload),
    });
  }
  state.preferences = mergedPreferences(state.preferences);
  applyWorkspacePreferences();
  return state.preferences;
}

function loadGuestPreferences() {
  try {
    return JSON.parse(localStorage.getItem(GUEST_PREFERENCES_KEY) || '{}');
  } catch {
    return {};
  }
}

let localSetupRequired = false;

async function loadLocalSetupStatus() {
  try {
    const status = await api('/api/v1/experience/setup-status');
    localSetupRequired = Boolean(status.required);
  } catch {
    localSetupRequired = false;
  }
}

function showLoginGate(message = '') {
  const setup = localSetupRequired;
  openOverlay(`
    <div class="login-screen">
      <section class="login-story">
        <span class="brand-wordmark">NovaFlow</span>
        <p>${setup ? '这是当前 Windows 用户的第一次启动。先建立一个只属于本机的 NovaFlow 账号。' : '把课程、任务、错题、阅读和复习保存在同一份学习档案里。'}</p>
        <div class="login-principles">
          <span>资料不会因刷新消失</span>
          <span>错题和题库跟随账号保存</span>
          <span>工作台可以按自己的习惯配置</span>
        </div>
      </section>
      <form id="login-form" class="login-card">
        <span class="action-kicker">${setup ? '首次使用' : '学生登录'}</span>
        <h2>${setup ? '创建本机学习账号' : '回到你的学习现场'}</h2>
        <p>${setup ? '账号、密码和初始化数据只写入当前 Windows 用户的数据目录，不会打包或上传。' : '课程、任务、错题和资料只保存到当前账号对应的独立空间。'}</p>
        <label><span>本机账号</span><input id="login-student-id" autocomplete="username" maxlength="40" required></label>
        ${setup ? '<label><span>显示名称</span><input id="login-display-name" autocomplete="name" maxlength="40" required></label>' : ''}
        <label><span>密码</span><input id="login-password" type="password" autocomplete="${setup ? 'new-password' : 'current-password'}" minlength="${setup ? '8' : '1'}" maxlength="256" required></label>
        ${setup ? '<label><span>确认密码</span><input id="login-password-confirm" type="password" autocomplete="new-password" minlength="8" maxlength="256" required></label>' : ''}
        <div id="login-error" class="login-error">${escapeHtml(message)}</div>
        <div class="login-demo-note"><strong>${setup ? '仅保存在本机' : '评委演示账号'}</strong><span>${setup ? '没有预置账号、开发密码或共享密钥。' : '账号 admin123 · 密码 88888888'}</span></div>
        <button type="submit" class="button-primary">${setup ? '创建并进入工作台' : '登录并进入工作台'}</button>
      </form>
    </div>
  `, 'login-overlay');
}

async function submitLogin(form) {
  const studentId = $('#login-student-id')?.value.trim();
  const password = $('#login-password')?.value || '';
  const displayName = $('#login-display-name')?.value.trim() || studentId;
  const confirmation = $('#login-password-confirm')?.value || '';
  if (localSetupRequired && password !== confirmation) {
    $('#login-error').textContent = '两次输入的密码不一致';
    return;
  }
  const button = form.querySelector('[type="submit"]');
  if (button) button.disabled = true;
  try {
    await api(localSetupRequired ? '/api/v1/experience/setup' : '/api/v1/experience/login', {
      method: 'POST',
      body: JSON.stringify(localSetupRequired
        ? { student_id: studentId, password, display_name: displayName }
        : { student_id: studentId, password }),
    });
    window.location.reload();
  } catch (error) {
    const target = $('#login-error');
    if (target) target.textContent = error.message;
    if (button) button.disabled = false;
  }
}

function openProfilePanel() {
  if (state.user?.anonymous) {
    showLoginGate();
    return;
  }
  openOverlay(`
    <div class="profile-sheet">
      <div class="profile-identity">
        <span class="profile-avatar">${escapeHtml((state.user.display_name || state.user.name || 'S').slice(0, 1))}</span>
        <div><h2>${escapeHtml(state.user.display_name || state.user.name)}</h2><p>${escapeHtml(state.user.student_id || state.user.username)} · 学生</p></div>
      </div>
      <form id="profile-form" class="profile-form">
        <label><span>昵称</span><input id="profile-display-name" value="${escapeAttr(state.user.display_name || '')}" maxlength="40"></label>
        <label><span>姓名</span><input id="profile-name" value="${escapeAttr(state.user.name || '')}" maxlength="40"></label>
        <label><span>学院</span><input id="profile-college" value="${escapeAttr(state.user.college || '')}" maxlength="80"></label>
        <label><span>专业</span><input id="profile-major" value="${escapeAttr(state.user.major || '')}" maxlength="80"></label>
        <label><span>邮箱</span><input id="profile-email" type="email" value="${escapeAttr(state.user.email || '')}" maxlength="120"></label>
        <div class="profile-actions"><button type="submit" class="button-primary">保存个人信息</button></div>
      </form>
      <div class="account-actions">
        <button type="button" class="button-secondary" data-logout-account>切换账号 / 退出登录</button>
        <button type="button" class="button-text" data-close-overlay>关闭</button>
      </div>
    </div>
  `, 'profile-overlay');
}

async function saveProfile(form) {
  try {
    const user = await api('/api/v1/experience/me', {
      method: 'PATCH',
      body: JSON.stringify({
        display_name: $('#profile-display-name').value.trim(),
        name: $('#profile-name').value.trim(),
        college: $('#profile-college').value.trim(),
        major: $('#profile-major').value.trim(),
        email: $('#profile-email').value.trim(),
      }),
    });
    state.user = { ...state.user, ...user };
    state.data.user = state.user;
    applyWorkspacePreferences();
    closeOverlay();
    toast('个人信息已保存。');
  } catch (error) {
    toast(error.message);
  }
}

function renderWorkspaceOrderRows(preferences) {
  const groups = [
    ['首页', ['today']],
    ['学习', ['calendar', 'practice', 'knowledge']],
    ['研究', ['literature', 'data']],
    ['成长', ['internships', 'career']],
    ['辅助入口', ['ai-chat']],
  ];
  return groups.map(([label, keys]) => {
    const sorted = preferences.workspace_order.filter((key) => keys.includes(key));
    return `<div class="workspace-order-group-label">${label}</div>${sorted.map((key) => `
      <div class="workspace-order-row" data-workspace-order-row="${key}">
        <label class="workspace-visibility-row"><input type="checkbox" data-workspace-visible="${key}" ${preferences.visible_workspaces.includes(key) ? 'checked' : ''}><span>${WORKSPACE_LABELS[key]}</span></label>
        <div class="workspace-order-actions">
          <button type="button" class="icon-button" data-move-workspace="${key}" data-direction="-1" aria-label="上移 ${WORKSPACE_LABELS[key]}">↑</button>
          <button type="button" class="icon-button" data-move-workspace="${key}" data-direction="1" aria-label="下移 ${WORKSPACE_LABELS[key]}">↓</button>
        </div>
      </div>`).join('')}`;
  }).join('');
}

function renderAccountWorkspaceSettings() {
  const preferences = mergedPreferences(state.preferences);
  const activeTab = ['workspace', 'today-layout', 'copy'].includes(state.workspaceSettingsTab)
    ? state.workspaceSettingsTab
    : 'workspace';
  const workspaceRows = renderWorkspaceOrderRows(preferences);
  const layoutRows = Object.entries(TODAY_WIDGET_LABELS).map(([key, label]) => {
    const item = preferences.today_layout[key] || { visible: true, order: 1, width: 1, height: 1 };
    return `<div class="today-layout-row" data-today-layout-row="${key}">
      <label class="workspace-visibility-row"><input type="checkbox" data-widget-visible ${item.visible !== false ? 'checked' : ''}><span>${label}</span></label>
      <label><span>顺序</span><input data-widget-order type="number" min="1" max="20" value="${Number(item.order) || 1}"></label>
      <label><span>横向格</span><select data-widget-width>${[1, 2, 3].map((value) => `<option value="${value}" ${Number(item.width) === value ? 'selected' : ''}>${value} 格</option>`).join('')}</select></label>
      <label><span>纵向格</span><select data-widget-height>${[1, 2].map((value) => `<option value="${value}" ${Number(item.height) === value ? 'selected' : ''}>${value} 格</option>`).join('')}</select></label>
    </div>`;
  }).join('');
  const copyRows = Object.entries(WORKSPACE_LABELS).map(([key, label]) => {
    const item = preferences.view_copy?.[key] || {};
    const fallback = PAGE_COPY_DEFAULTS[key] || { title: label, subtitle: '' };
    return `<article class="view-copy-row" data-view-copy-row="${key}">
      <div class="view-copy-head"><strong>${escapeHtml(label)}</strong><div>
        <label><input type="checkbox" data-view-title-visible ${item.title_visible === true ? 'checked' : ''}><span>显示大字</span></label>
        <label><input type="checkbox" data-view-subtitle-visible ${item.subtitle_visible === true ? 'checked' : ''}><span>显示小字</span></label>
      </div></div>
      <label><span>大字</span><input data-view-copy-title value="${escapeAttr(item.title || '')}" placeholder="${escapeAttr(fallback.title)}" maxlength="120"></label>
      <label><span>小字</span><input data-view-copy-subtitle value="${escapeAttr(item.subtitle || '')}" placeholder="${escapeAttr(fallback.subtitle)}" maxlength="200"></label>
    </article>`;
  }).join('');
  return `
    <form id="workspace-settings-form" class="workspace-settings-form account-settings-form">
      <div class="workspace-settings-layout">
        <nav class="workspace-settings-nav" role="tablist" aria-label="工作台设置分类">
          <button type="button" role="tab" aria-selected="${activeTab === 'workspace'}" data-workspace-settings-tab="workspace" class="${activeTab === 'workspace' ? 'is-active' : ''}">${icon('menu')}<span>左侧工作台</span></button>
          <button type="button" role="tab" aria-selected="${activeTab === 'today-layout'}" data-workspace-settings-tab="today-layout" class="${activeTab === 'today-layout' ? 'is-active' : ''}">${icon('home')}<span>今天页模块布局</span></button>
          <button type="button" role="tab" aria-selected="${activeTab === 'copy'}" data-workspace-settings-tab="copy" class="${activeTab === 'copy' ? 'is-active' : ''}">${icon('pen')}<span>页面标题与说明</span></button>
        </nav>
        <div class="workspace-settings-content">
          <section role="tabpanel" data-workspace-settings-panel="workspace" class="${activeTab === 'workspace' ? 'is-active' : ''}"><h3>左侧工作台</h3><p>取消勾选后入口隐藏；用 ↑ ↓ 调整同一分组内的顺序。</p><div class="workspace-visibility-grid workspace-order-grid">${workspaceRows}</div></section>
          <section role="tabpanel" data-workspace-settings-panel="today-layout" class="${activeTab === 'today-layout' ? 'is-active' : ''}"><h3>今天页模块布局</h3><p>横向按 3 格计算，可设置显示、顺序、宽度和高度。</p><div class="today-layout-editor">${layoutRows}</div></section>
          <section role="tabpanel" data-workspace-settings-panel="copy" class="${activeTab === 'copy' ? 'is-active' : ''}"><h3>页面标题与说明</h3><p>大字和小字默认隐藏，也可以按模块开启并修改文案。</p><div class="view-copy-editor">${copyRows}</div></section>
        </div>
      </div>
      <div class="overlay-actions"><button type="button" class="button-secondary" data-reset-workspace-settings>恢复默认</button><button type="submit" class="button-primary">保存工作台设置</button></div>
    </form>`;
}

function renderAccountModels() {
  if (!state.modelProfiles.length) {
    return `<div class="account-model-empty"><strong>还没有模型配置</strong><p>配置并测试模型后，普通 AI 对话才能返回真实回答。</p></div>`;
  }
  return `<div class="account-model-list">${state.modelProfiles.map((profile) => `
    <article class="${profile.is_active ? 'is-active' : ''}">
      <div><strong>${escapeHtml(profile.name || profile.model)}</strong><small>${escapeHtml(profile.provider)} · ${escapeHtml(profile.model)}</small></div>
      <span>${profile.is_active && profile.status === 'ok' ? '当前使用' : profile.status === 'ok' ? '已测试' : '未就绪'}</span>
    </article>`).join('')}</div>`;
}

function switchAccountSettingsSection(section) {
  if (!['profile', 'workspace', 'model'].includes(section)) return;
  state.accountSettingsSection = section;
  $$('[data-account-section]').forEach((button) => {
    const active = button.dataset.accountSection === section;
    button.classList.toggle('is-active', active);
    button.setAttribute('aria-selected', String(active));
  });
  $$('[data-account-panel]').forEach((panel) => {
    panel.classList.toggle('is-active', panel.dataset.accountPanel === section);
  });
}

function openAccountSettings(section = state.accountSettingsSection) {
  if (state.user?.anonymous) {
    showLoginGate();
    return;
  }
  const active = ['profile', 'workspace', 'model'].includes(section) ? section : 'profile';
  state.accountSettingsSection = active;
  const cloudIdentity = state.user.auth_source === 'cloud';
  const identityLabel = state.user.external_student_id || state.user.student_id || state.user.username;
  const profilePanel = cloudIdentity
    ? `
      <section data-account-panel="profile" class="${active === 'profile' ? 'is-active' : ''}">
        <div class="profile-identity">
          <span class="profile-avatar">${escapeHtml((state.user.display_name || state.user.name || 'S').slice(0, 1))}</span>
          <div><h3>${escapeHtml(state.user.display_name || state.user.name)}</h3><p>${escapeHtml(identityLabel || 'NovaFlow 账号')} · Cloud 身份</p></div>
        </div>
        <div class="profile-form account-profile-form">
          <label><span>显示名称</span><input value="${escapeAttr(state.user.display_name || '')}" disabled></label>
          <label><span>学校代码</span><input value="${escapeAttr(state.user.school_code || '未填写')}" disabled></label>
          <label><span>学号</span><input value="${escapeAttr(state.user.external_student_id || '未填写')}" disabled></label>
          <p class="account-identity-note">账号资料编辑、换绑邮箱和设备管理将在后续账号中心开放。</p>
          <div class="profile-actions"><button type="button" class="button-secondary" data-logout-account>退出登录</button><button type="button" class="button-text" data-close-overlay>关闭</button></div>
        </div>
      </section>`
    : `
      <section data-account-panel="profile" class="${active === 'profile' ? 'is-active' : ''}">
        <div class="profile-identity">
          <span class="profile-avatar">${escapeHtml((state.user.display_name || state.user.name || 'S').slice(0, 1))}</span>
          <div><h3>${escapeHtml(state.user.display_name || state.user.name)}</h3><p>${escapeHtml(state.user.student_id || state.user.username)} · 学生</p></div>
        </div>
        <form id="profile-form" class="profile-form account-profile-form">
          <label><span>昵称</span><input id="profile-display-name" value="${escapeAttr(state.user.display_name || '')}" maxlength="40"></label>
          <label><span>姓名</span><input id="profile-name" value="${escapeAttr(state.user.name || '')}" maxlength="40"></label>
          <label><span>学院</span><input id="profile-college" value="${escapeAttr(state.user.college || '')}" maxlength="80"></label>
          <label><span>专业</span><input id="profile-major" value="${escapeAttr(state.user.major || '')}" maxlength="80"></label>
          <label><span>邮箱</span><input id="profile-email" type="email" value="${escapeAttr(state.user.email || '')}" maxlength="120"></label>
          <div class="profile-actions"><button type="submit" class="button-primary">保存个人信息</button><button type="button" class="button-secondary" data-logout-account>切换账号 / 退出登录</button></div>
        </form>
      </section>`;
  openOverlay(`
    <div class="account-settings-shell">
      <header class="account-settings-head">
        <div><span class="tag">个人中心</span><h2>账号与设置</h2><p>账号资料、工作台习惯和模型连接集中在这里。</p></div>
        <button type="button" class="icon-close" data-close-overlay>${icon('close')}</button>
      </header>
      <div class="account-settings-layout">
        <nav class="account-settings-nav" role="tablist" aria-label="账号与设置分类">
          <button type="button" role="tab" data-account-section="profile" class="${active === 'profile' ? 'is-active' : ''}">${icon('portfolio')}<span><strong>个人信息</strong><small>昵称、学院与账号</small></span></button>
          <button type="button" role="tab" data-account-section="workspace" class="${active === 'workspace' ? 'is-active' : ''}">${icon('menu')}<span><strong>工作台设置</strong><small>入口、布局与页面文案</small></span></button>
          <button type="button" role="tab" data-account-section="model" class="${active === 'model' ? 'is-active' : ''}">${icon('spark')}<span><strong>模型设置</strong><small>API 连接与默认模型</small></span></button>
        </nav>
        <div class="account-settings-content">
          ${profilePanel}
          <section data-account-panel="workspace" class="${active === 'workspace' ? 'is-active' : ''}">${renderAccountWorkspaceSettings()}</section>
          <section data-account-panel="model" class="${active === 'model' ? 'is-active' : ''}">
            <div class="account-model-head"><div><h3>模型连接</h3><p>普通 AI 对话使用当前启用且测试通过的模型。</p></div><button type="button" class="button-primary" data-account-open-model>管理模型</button></div>
            ${renderAccountModels()}
          </section>
        </div>
      </div>
    </div>
  `, 'account-settings-overlay');
  document.querySelector('.account-settings-overlay .overlay-panel')?.setAttribute('tabindex', '0');
}

function openWorkspaceSettings() {
  const preferences = mergedPreferences(state.preferences);
  const activeTab = ['workspace', 'today-layout', 'copy'].includes(state.workspaceSettingsTab)
    ? state.workspaceSettingsTab
    : 'workspace';
  state.workspaceSettingsTab = activeTab;
  const workspaceRows = renderWorkspaceOrderRows(preferences);
  const layoutRows = Object.entries(TODAY_WIDGET_LABELS).map(([key, label]) => {
    const item = preferences.today_layout[key] || { visible: true, order: 1, width: 1, height: 1 };
    return `<div class="today-layout-row" data-today-layout-row="${key}">
      <label class="workspace-visibility-row"><input type="checkbox" data-widget-visible ${item.visible !== false ? 'checked' : ''}><span>${label}</span></label>
      <label><span>顺序</span><input data-widget-order type="number" min="1" max="20" value="${Number(item.order) || 1}"></label>
      <label><span>横向格</span><select data-widget-width>${[1,2,3].map((value) => `<option value="${value}" ${Number(item.width)===value?'selected':''}>${value} 格</option>`).join('')}</select></label>
      <label><span>纵向格</span><select data-widget-height>${[1,2].map((value) => `<option value="${value}" ${Number(item.height)===value?'selected':''}>${value} 格</option>`).join('')}</select></label>
    </div>`;
  }).join('');
  const copyRows = Object.entries(WORKSPACE_LABELS).map(([key, label]) => {
    const item = preferences.view_copy?.[key] || {};
    const fallback = PAGE_COPY_DEFAULTS[key] || { title: label, subtitle: '' };
    return `<article class="view-copy-row" data-view-copy-row="${key}">
      <div class="view-copy-head"><strong>${escapeHtml(label)}</strong><div>
        <label><input type="checkbox" data-view-title-visible ${item.title_visible === true ? 'checked' : ''}><span>显示大字</span></label>
        <label><input type="checkbox" data-view-subtitle-visible ${item.subtitle_visible === true ? 'checked' : ''}><span>显示小字</span></label>
      </div></div>
      <label><span>大字</span><input data-view-copy-title value="${escapeAttr(item.title || '')}" placeholder="${escapeAttr(fallback.title)}" maxlength="120"></label>
      <label><span>小字</span><input data-view-copy-subtitle value="${escapeAttr(item.subtitle || '')}" placeholder="${escapeAttr(fallback.subtitle)}" maxlength="200"></label>
    </article>`;
  }).join('');
  openOverlay(`
    <div class="workspace-settings-head"><div><h2>把工作台改成你习惯的样子</h2><p>导航顺序、页面标题说明和今天页布局会保存到${state.user?.anonymous ? '当前浏览器' : '你的账号'}。</p></div><button type="button" class="icon-close" data-close-overlay>${icon('close')}</button></div>
    <div class="workspace-settings-rule"></div>
    <form id="workspace-settings-form" class="workspace-settings-form">
      <div class="workspace-settings-layout">
        <nav class="workspace-settings-nav" role="tablist" aria-label="设置分类">
          <button type="button" role="tab" aria-selected="${activeTab === 'workspace'}" data-workspace-settings-tab="workspace" class="${activeTab === 'workspace' ? 'is-active' : ''}">${icon('menu')}<span>左侧工作台</span></button>
          <button type="button" role="tab" aria-selected="${activeTab === 'today-layout'}" data-workspace-settings-tab="today-layout" class="${activeTab === 'today-layout' ? 'is-active' : ''}">${icon('home')}<span>今天页模块布局</span></button>
          <button type="button" role="tab" aria-selected="${activeTab === 'copy'}" data-workspace-settings-tab="copy" class="${activeTab === 'copy' ? 'is-active' : ''}">${icon('pen')}<span>页面标题与说明</span></button>
        </nav>
        <div class="workspace-settings-content">
          <section role="tabpanel" data-workspace-settings-panel="workspace" class="${activeTab === 'workspace' ? 'is-active' : ''}"><h3>左侧工作台</h3><p>取消勾选后入口隐藏；用 ↑ ↓ 调整同一分组内的顺序。今天始终保留。</p><div class="workspace-visibility-grid workspace-order-grid">${workspaceRows}</div></section>
          <section role="tabpanel" data-workspace-settings-panel="today-layout" class="${activeTab === 'today-layout' ? 'is-active' : ''}"><h3>今天页模块布局</h3><p>页面横向按 3 格计算。可以调整显示、顺序、宽度和高度。</p><div class="today-layout-editor">${layoutRows}</div></section>
          <section role="tabpanel" data-workspace-settings-panel="copy" class="${activeTab === 'copy' ? 'is-active' : ''}"><h3>页面标题与说明</h3><p>每个板块的大字和小字都可以修改，也可以单独隐藏。输入框留空时使用默认文案。</p><div class="view-copy-editor">${copyRows}</div></section>
        </div>
      </div>
      <div class="overlay-actions"><button type="button" class="button-secondary" data-reset-workspace-settings>恢复默认</button><button type="submit" class="button-primary">保存工作台设置</button></div>
    </form>
  `, 'workspace-settings-overlay');
}

function switchWorkspaceSettingsTab(tab) {
  if (!['workspace', 'today-layout', 'copy'].includes(tab)) return;
  state.workspaceSettingsTab = tab;
  $$('[data-workspace-settings-tab]').forEach((button) => {
    const active = button.dataset.workspaceSettingsTab === tab;
    button.classList.toggle('is-active', active);
    button.setAttribute('aria-selected', String(active));
  });
  $$('[data-workspace-settings-panel]').forEach((panel) => {
    panel.classList.toggle('is-active', panel.dataset.workspaceSettingsPanel === tab);
  });
}

async function saveWorkspaceSettings(form) {
  const visible = $$('[data-workspace-visible]:checked').map((input) => input.dataset.workspaceVisible);
  if (!visible.includes('today')) visible.unshift('today');
  const workspaceOrder = $$('[data-workspace-order-row]')
    .map((row) => row.dataset.workspaceOrderRow);
  const viewCopy = {};
  $$('[data-view-copy-row]').forEach((row) => {
    viewCopy[row.dataset.viewCopyRow] = {
      title: row.querySelector('[data-view-copy-title]')?.value.trim() || '',
      subtitle: row.querySelector('[data-view-copy-subtitle]')?.value.trim() || '',
      title_visible: Boolean(row.querySelector('[data-view-title-visible]')?.checked),
      subtitle_visible: Boolean(row.querySelector('[data-view-subtitle-visible]')?.checked),
    };
  });
  const todayLayout = {};
  $$('[data-today-layout-row]').forEach((row) => {
    todayLayout[row.dataset.todayLayoutRow] = {
      visible: Boolean(row.querySelector('[data-widget-visible]')?.checked),
      order: Number(row.querySelector('[data-widget-order]')?.value) || 1,
      width: Number(row.querySelector('[data-widget-width]')?.value) || 1,
      height: Number(row.querySelector('[data-widget-height]')?.value) || 1,
    };
  });
  try {
    await persistWorkspacePreferences({
      visible_workspaces: visible,
      workspace_order: workspaceOrder,
      today_layout: todayLayout,
      view_copy: viewCopy,
    });
    closeOverlay();
    render();
    toast('工作台设置已保存。');
  } catch (error) {
    toast(error.message);
  }
}

async function logoutAccount() {
  try {
    const auth = window.StudyForgeAuth;
    if (auth?.state?.enabled) {
      await auth.logout();
      window.location.replace('/');
      return;
    }
    await api('/api/v1/experience/logout', { method: 'POST' });
    window.location.reload();
  } catch (error) {
    toast(error.message);
  }
}

function renderToday() {
  const today = state.data.today;
  const practice = state.data.practice;
  const courses = visibleExampleCourses();
  const authenticated = Boolean(state.user && !state.user.anonymous);
  const todayIso = localDateString();
  const weekday = (new Date(`${todayIso}T09:00:00`).getDay() + 6) % 7 + 1;
  const legacySchedule = state.legacyCourses
    .flatMap((course) => courseSessions(course)
      .filter((session) => Number(session.weekday) === weekday && courseMatchesDate(course, todayIso))
      .map((session) => ({
        time: session.start_time || '',
        endTime: session.end_time || '',
        title: course.name,
        place: session.location || course.location || '地点待定',
        teacher: course.teacher || '教师待定',
        note: course.note || '',
        courseId: course.id,
        color: course.color || '#2f6f78',
        sample: false,
      })));
  const scheduleSource = authenticated
    ? legacySchedule
    : today.schedule.map((item) => ({ ...item, sample: true }));
  const todaySchedule = [...scheduleSource].sort((left, right) => (
    String(left.time).localeCompare(String(right.time), 'zh-CN')
  ));
  const allCourseCards = state.legacyCourses.length
    ? state.legacyCourses.map((course) => ({
        ...course,
        code: course.subject || '我的课程',
        sample: false,
        next: course.assignment || courseSessions(course).map((session) => `周${'一二三四五六日'[Number(session.weekday || 1) - 1]} ${session.start_time || ''}–${session.end_time || ''} · ${session.location || '地点待定'}`).join('；'),
        documents: 0,
        progress: null,
      }))
    : authenticated
      ? []
      : courses.map((course) => ({ ...course, sample: true }));
  const courseCards = allCourseCards.slice(0, 6);
  const learningTasks = state.legacyTasks
    .filter((task) => !task.due_date || task.due_date <= todayIso)
    .sort((left, right) => Number(left.status === 'completed') - Number(right.status === 'completed'));
  const taskItems = authenticated
    ? learningTasks.map((task) => ({ ...task, __legacy: true }))
    : [...state.data.tasks, ...learningTasks.map((task) => ({ ...task, __legacy: true }))];
  const openTasks = taskItems.filter((task) => task.status !== 'completed').length;
  const visibleTaskItems = state.todayShowCompleted
    ? taskItems
    : taskItems.filter((task) => task.status !== 'completed');
  const focusMinutes = authenticated ? Number(state.focusStats?.today_min || 0) : today.stats.focus_min;
  const focusGoal = authenticated ? 120 : today.stats.focus_goal;
  const streakDays = authenticated
    ? Number(state.achievements?.metrics?.streak_days || 0)
    : today.stats.streak_days;
  const displayDate = new Intl.DateTimeFormat('zh-CN', {
    month: 'long',
    day: 'numeric',
    weekday: 'long',
  }).format(new Date(`${today.date}T09:00:00`));
  const focusPercent = Math.min(100, Math.round((focusMinutes / focusGoal) * 100));
  const layout = mergedPreferences(state.preferences).today_layout;
  const widget = (key, content) => {
    const config = layout[key] || DEFAULT_PREFERENCES.today_layout[key];
    if (config?.visible === false) return '';
    const width = Math.max(1, Math.min(3, Number(config?.width) || 1));
    const height = Math.max(1, Math.min(2, Number(config?.height) || 1));
    return `<div class="today-widget today-widget-${key}" style="order:${Number(config?.order) || 1};grid-column:span ${width};grid-row:span ${height}">${content}</div>`;
  };
  const scheduleContent = todaySchedule.length
    ? todaySchedule.map((item) => `
        <button type="button" class="today-course-card" ${item.courseId ? `data-course-detail="${escapeAttr(item.courseId)}"` : 'data-view-jump="calendar"'}>
          <span class="today-course-time">${escapeHtml(item.time)}${item.endTime ? `–${escapeHtml(item.endTime)}` : ''}</span>
          <span class="today-course-main">
            <strong>${escapeHtml(item.title)}</strong>
            <small>${escapeHtml(item.place)} · ${escapeHtml(item.teacher || '教师待定')}</small>
            ${item.note ? `<em>${escapeHtml(item.note)}</em>` : ''}
          </span>
          <span class="today-course-arrow">›</span>
        </button>`).join('')
    : `<div class="today-empty-state"><strong>今天没有课程安排</strong><p>从计划日历添加课程后，这里会显示真实课表。</p><button type="button" class="button-text" data-view-jump="calendar">打开计划日历</button></div>`;
  const wrongBookContent = state.learningLibraries.length
    ? `<div class="today-shortcut-list">${state.learningLibraries.slice(0, 4).map((book) => `
        <button type="button" class="today-shortcut-row" data-view-jump="practice">
          <span><strong>${escapeHtml(book.name)}</strong><small>${escapeHtml(book.subject || '未设置科目')} · ${Number(book.question_count || 0)} 道题</small></span>
          <b>去练习</b>
        </button>`).join('')}</div>
        <button type="button" class="button-secondary today-shortcut-footer" data-view-jump="practice">打开全部错题本</button>`
    : `<div class="today-empty-state"><strong>还没有错题本</strong><p>导入一道错题后，这里会成为每天最直接的复习入口。</p><button type="button" class="button-text" data-view-jump="practice">新建错题本</button></div>`;
  const documentsContent = state.libraryDocs.length
    ? `<div class="today-document-list">${state.libraryDocs.slice(0, 4).map((doc) => `
        <button type="button" class="today-document-row" data-open-today-doc="${escapeAttr(doc.document_id)}">
          <span class="document-kind">${escapeHtml((doc.filename || '资料').split('.').pop()?.toUpperCase() || 'DOC')}</span>
          <span><strong>${escapeHtml(doc.filename || '未命名资料')}</strong><small>${doc.page_count ? `${doc.page_count} 页` : '已解析'} · 打开继续阅读</small></span>
        </button>`).join('')}</div>
        <button type="button" class="button-secondary today-shortcut-footer" data-view-jump="knowledge">进入资料知识库</button>`
    : `<div class="today-empty-state"><strong>还没有导入资料</strong><p>教材、讲义、论文和课堂笔记导入后，可以在这里直接续读。</p><button type="button" class="button-text" data-view-jump="knowledge">导入第一份资料</button></div>`;
  const focusAction = `
    <article class="next-action-panel today-focus-start">
      <div class="today-focus-copy">
        <h2 class="action-title">开启一段专注</h2>
        <p class="action-detail">先选一件今天真正要做的事，再决定这段专注的长度。</p>
      </div>
      <div class="action-bar">
        <button type="button" class="button-primary" data-action="start-focus">${icon('play')}选择任务与时间</button>
        ${state.libraryDocs.length ? `<button type="button" class="button-secondary" data-view-jump="knowledge">${icon('book')}打开资料</button>` : ''}
      </div>
    </article>`;
  const focusMetric = `
    <article class="focus-orbit ${authenticated ? 'is-live-focus' : ''}">
      <div class="orbit-copy">
        <span>今日专注</span>
        <strong class="orbit-value">${focusMinutes}<small> / ${focusGoal} 分钟</small></strong>
        <p>${focusPercent}% 完成${authenticated ? ` · 连续学习 ${streakDays} 天` : ' · 示例数据'}</p>
        <button type="button" class="button-secondary focus-mode-button" data-action="start-focus">进入沉浸专注</button>
      </div>
    </article>`;
  const coursesContent = courseCards.length
    ? `<div class="course-ribbon-head"><span>我的课程${allCourseCards.length > courseCards.length ? ` · 显示 ${courseCards.length}/${allCourseCards.length}` : ''}</span><button type="button" class="button-text" data-view-jump="calendar">管理课程</button></div><div class="course-ribbon">${courseCards.map((course) => `
        <article class="course-slip ${course.accent === 'sage' ? 'is-sage' : ''}">
          <div><span class="tag">${escapeHtml(course.code)}</span><h3>${escapeHtml(course.name)}</h3><p>${course.sample ? '示例课程 · ' : ''}${escapeHtml(course.next)}${course.documents ? ` · ${course.documents} 份资料` : ''}</p></div>
          <div class="course-card-side">${course.progress === null ? '' : `<div class="course-slip-progress" style="--progress:${course.progress}">${course.progress}%</div>`}<button type="button" class="button-text" ${course.sample ? 'data-view-jump="calendar"' : `data-course-detail="${escapeAttr(course.id)}"`}>${course.sample ? '添加课程' : '查看 / 编辑'}</button><button type="button" class="button-text" data-view-jump="knowledge">学习资料</button></div>
        </article>`).join('')}</div>`
    : `<div class="course-ribbon-head"><span>我的课程</span><button type="button" class="button-text" data-view-jump="calendar">添加课程</button></div><div class="today-empty-state"><strong>还没有课程</strong><p>从计划日历添加课程后，今天页会按星期自动显示。</p></div>`;
  const taskContent = `
    <section class="today-task-strip">
      <div class="panel-heading today-task-head">
        <div><h2>今天要推进的事</h2><p>${openTasks} 项未完成 · 与日历使用同一份学习任务</p></div>
        <div class="today-task-actions">
          <label class="today-completed-filter">
            <input type="checkbox" data-toggle-today-completed ${state.todayShowCompleted ? 'checked' : ''}>
            <span class="today-completed-check" aria-hidden="true">${state.todayShowCompleted ? icon('check') : ''}</span>
            <span>显示已完成</span>
          </label>
          <button type="button" class="button-secondary" data-focus-quick-task>${icon('pen')}添加任务</button>
        </div>
      </div>
      <form class="quick-task-form" id="quick-task-form"><input id="quick-task-title" maxlength="80" placeholder="添加一项具体任务，例如：完成第 2 讲课后题"><button type="submit" class="button-secondary">加入今天</button></form>
      <div class="today-task-list">${visibleTaskItems.length ? visibleTaskItems.map((task) => {
        const risk = task.status === 'completed' ? 'done' : task.risk_level || 'safe';
        const riskLabel = task.status === 'completed' ? '已完成' : task.risk_label || '时间充裕';
        const attrs = task.__legacy
          ? `data-task-detail="${escapeAttr(task.id)}"`
          : `data-task-toggle="${escapeAttr(task.id)}"`;
        return `<button type="button" class="today-task risk-${escapeAttr(risk)} ${task.status === 'completed' ? 'is-complete' : ''}" ${attrs}>
          <span class="task-check">${task.status === 'completed' ? icon('check') : ''}</span>
          <span class="today-task-copy"><strong>${escapeHtml(task.title)}</strong><small>${escapeHtml(task.due_date || task.source || '今日任务')}</small></span>
          <span class="task-risk-label">${escapeHtml(riskLabel)}</span>
        </button>`;
      }).join('') : '<p class="empty-row">今天还没有要显示的任务。</p>'}</div>
    </section>`;
  return `
    ${pageHead('今天，先把最重要的一步走稳。', today.greeting, `今天 · ${displayDate}`, { inlineDate: true })}
    <div class="today-dashboard-grid">
      ${widget('focus_action', focusAction)}
      ${widget('focus_metric', focusMetric)}
      ${widget('schedule', `<section class="panel paper-surface today-widget-panel"><div class="panel-heading"><div><h2>今日课程</h2><p>按学期周次和单双周规则筛出的真实安排</p></div><button class="button-text" type="button" data-view-jump="calendar">管理</button></div><div class="agenda-list">${scheduleContent}</div></section>`)}
      ${widget('wrong_books', `<section class="panel paper-surface today-widget-panel"><div class="panel-heading"><div><h2>错题本</h2><p>${state.learningLibraries.reduce((total, book) => total + Number(book.question_count || 0), 0)} 道已收题目</p></div><button class="button-text" type="button" data-view-jump="practice">管理</button></div>${wrongBookContent}</section>`)}
      ${widget('documents', `<section class="panel paper-surface today-widget-panel"><div class="panel-heading"><div><h2>资料续读</h2><p>${state.libraryDocs.length} 份已导入资料</p></div><button class="button-text" type="button" data-view-jump="knowledge">资料库</button></div>${documentsContent}</section>`)}
      ${widget('tasks', taskContent)}
    </div>`;
}

function projectConversationRows(project) {
  const ids = new Set(project.conversationIds || []);
  return state.aiConversations
    .filter((conversation) => (
      ids.has(conversation.id)
      && !state.aiArchivedConversationIds.has(conversation.id)
    ))
    .sort((left, right) => String(right.updated_at || '').localeCompare(String(left.updated_at || '')));
}

function renderAiProjectGroup(project) {
  const conversations = projectConversationRows(project);
  return `
    <section class="ai-project-group ${project.id === state.aiProjectId ? 'is-active' : ''}" data-ai-project-context="${escapeAttr(project.id)}">
      <div class="ai-project-row">
        <button type="button" class="ai-project-main" data-ai-select-project="${escapeAttr(project.id)}">
          <span class="ai-project-folder">${icon('folder')}</span>
          <span><strong>${escapeHtml(project.name)}</strong><small>${conversations.length} 个对话 · ${project.permission === 'full' ? '完整访问' : project.permission === 'approval' ? '需审批' : '项目内'}</small></span>
        </button>
        <button type="button" class="ai-project-tool" data-ai-project-new-chat="${escapeAttr(project.id)}" title="在这个项目中新建对话">＋</button>
        <button type="button" class="ai-project-tool" data-ai-rename-project="${escapeAttr(project.id)}" title="重命名项目">${icon('edit')}</button>
        <button type="button" class="ai-project-tool" data-ai-project-menu="${escapeAttr(project.id)}" title="项目操作">⋯</button>
      </div>
      <div class="ai-project-conversations">
        ${conversations.length ? conversations.map((conversation) => `
          <div class="ai-conversation-row ${conversation.id === state.aiConversationId ? 'is-active' : ''}" data-ai-conversation-context="${escapeAttr(conversation.id)}">
            <button type="button" class="ai-conversation-open" data-ai-conversation="${escapeAttr(conversation.id)}">
              <span>${escapeHtml(conversation.title || '新对话')}</span>
              <small>${escapeHtml(String(conversation.preview || '还没有消息').slice(0, 64))}</small>
            </button>
            <button type="button" class="ai-conversation-more" data-ai-conversation-menu="${escapeAttr(conversation.id)}" aria-label="对话操作">⋯</button>
          </div>`).join('') : '<p class="ai-project-empty">还没有对话，点＋开始。</p>'}
      </div>
    </section>`;
}

function renderAiSidebarProjects() {
  const recent = visibleAiProjects();
  const visibleIds = new Set(recent.map((project) => project.id));
  const older = sortedAiProjects().filter((project) => !visibleIds.has(project.id));
  const archivedProjects = state.aiProjects.filter((project) => project.archived);
  const archivedConversations = state.aiConversations.filter(
    (conversation) => state.aiArchivedConversationIds.has(conversation.id),
  );
  return `
    <div class="ai-project-list">
      ${recent.map(renderAiProjectGroup).join('')}
      ${older.length ? `<details class="ai-project-overflow"><summary>显示其余 ${older.length} 个工作项目</summary>${older.map(renderAiProjectGroup).join('')}</details>` : ''}
    </div>
    <div class="ai-archived-projects">
      ${archivedProjects.length ? `<details class="ai-archive-list" open><summary>已归档项目 ${archivedProjects.length}</summary>${archivedProjects.map((project) => `<div><span>${escapeHtml(project.name)}</span><button type="button" data-ai-restore-project="${escapeAttr(project.id)}">恢复</button><button type="button" data-ai-delete-project="${escapeAttr(project.id)}">删除</button></div>`).join('')}</details>` : ''}
      ${archivedConversations.length ? `<details class="ai-archive-list"><summary>已归档对话 ${archivedConversations.length}</summary>${archivedConversations.map((conversation) => `<div><button type="button" data-ai-conversation="${escapeAttr(conversation.id)}">${escapeHtml(conversation.title || '新对话')}</button><button type="button" data-ai-unarchive-conversation="${escapeAttr(conversation.id)}">恢复</button></div>`).join('')}</details>` : ''}
    </div>`;
}

function normalChatHistoryRows() {
  return state.aiConversations
    .filter((conversation) => (
      !conversation.archived_at
      && !state.aiArchivedConversationIds.has(conversation.id)
    ))
    .sort((left, right) => (
      String(right.updated_at || '').localeCompare(String(left.updated_at || ''))
    ));
}

function renderAiHistoryList() {
  const conversations = normalChatHistoryRows();
  const archived = state.aiConversations.filter(
    (conversation) => state.aiArchivedConversationIds.has(conversation.id),
  );
  return `
    <section class="ai-history-section">
      <div class="ai-history-section-title"><strong>历史对话</strong><span>${conversations.length}</span></div>
      <div class="ai-history-conversations">
        ${conversations.length ? conversations.map((conversation) => `
          <div class="ai-conversation-row ${conversation.id === state.aiConversationId ? 'is-active' : ''}" data-ai-conversation-context="${escapeAttr(conversation.id)}">
            <button type="button" class="ai-conversation-open" data-ai-conversation="${escapeAttr(conversation.id)}">
              <span>${escapeHtml(conversation.title || '新对话')}</span>
              <small>${escapeHtml(String(conversation.preview || '还没有消息').slice(0, 88))}</small>
            </button>
            <button type="button" class="ai-conversation-more" data-ai-conversation-menu="${escapeAttr(conversation.id)}" aria-label="对话操作">⋯</button>
          </div>`).join('') : '<p class="ai-history-empty">还没有历史对话</p>'}
      </div>
    </section>
    ${archived.length ? `<details class="ai-history-archived"><summary>已归档对话 ${archived.length}</summary>${archived.map((conversation) => `<div><button type="button" data-ai-conversation="${escapeAttr(conversation.id)}">${escapeHtml(conversation.title || '新对话')}</button><button type="button" data-ai-unarchive-conversation="${escapeAttr(conversation.id)}">恢复</button></div>`).join('')}</details>` : ''}`;
}

function renderAiWorkspacePanel(project) {
  if (!project) return '';
  return `
    <details class="ai-workspace-panel" ${state.aiProjectFilesOpen ? 'open' : ''}>
      <summary>
        <span class="ai-workspace-icon">${icon('folder')}</span>
        <span><strong>${escapeHtml(project.name)}</strong><small>${project.directoryName ? `${escapeHtml(project.directoryName)} · ${project.files.length} 份资料` : project.files.length ? `${project.files.length} 份资料已加入上下文` : '尚未加入项目资料'}</small></span>
      </summary>
      <div class="ai-workspace-body">
        <textarea id="ai-project-instructions" data-ai-project-id="${escapeAttr(project.id)}" rows="3" maxlength="12000" placeholder="项目说明：目标、技术栈、文件结构或回答规范">${escapeHtml(project.instructions)}</textarea>
        <div class="ai-workspace-actions">
          <button type="button" class="button-secondary" data-ai-project-folder>${icon('folder')}${project.directoryName ? '更换可写文件夹' : '选择可写文件夹'}</button>
          <button type="button" class="button-text" data-ai-project-files>补充文件</button>
          ${project.files.length ? '<button type="button" class="button-text" data-ai-clear-project-files>清空资料</button>' : ''}
        </div>
        ${project.files.length ? `<div class="ai-project-file-list">${project.files.map((file, index) => `<div><span><strong>${escapeHtml(file.name)}</strong><small>${Math.max(1, Math.round(file.size / 1024))} KB</small></span><button type="button" data-ai-remove-project-file="${index}" aria-label="移除 ${escapeAttr(file.name)}">×</button></div>`).join('')}</div>` : '<p class="ai-project-hint">可选择一个课程项目文件夹。当前版本会把文件内容作为对话上下文读取，不会在后台直接执行电脑命令。</p>'}
      </div>
    </details>`;
}

function renderAiChat(options = {}) {
  const cloudWorkspace = Boolean(
    options.cloudWorkspaceNotice
    || window.StudyForgeDesktop?.isCloud?.(),
  );
  const active = state.aiConversations.find((item) => item.id === state.aiConversationId);
  const readyModels = state.modelProfiles.filter((item) => item.status === 'ok');
  const activeModel = activeModelProfile();
  const modelReady = Boolean(activeModel);
  const messages = state.aiMessages.length
    ? state.aiMessages.map((message) => `
        <article class="ai-chat-message is-${message.role}">
          <span class="ai-message-avatar">${message.role === 'user' ? '你' : icon('spark')}</span>
          <div class="ai-message-body">
            <span class="ai-message-author">${message.role === 'user' ? '你' : 'NovaFlow'}</span>
            <div class="rich-answer">${renderRichText(message.content)}</div>
          </div>
        </article>`).join('')
    : `<div class="ai-chat-empty">
        <span class="ai-chat-orb">${icon('spark')}</span>
        <h2>从一个具体问题开始</h2>
        <p>像使用常见 AI 助手一样直接提问，回答会保留 Markdown、公式和可复制的代码块。</p>
        <div class="ai-prompt-grid">
          <button type="button" data-ai-suggest="请用我能检查的方式解释梯度下降，并给一个反例。">解释一个概念</button>
          <button type="button" data-ai-suggest="我这周要交课程论文，请帮我把任务拆成可执行的清单。">拆解课程任务</button>
          <button type="button" data-ai-suggest="我做完实验后应该怎样检查数据、画图和写不确定度？">规划实验报告</button>
        </div>
      </div>`;
  return `
    ${pageHead('一个专注于问答的 AI 对话。', '每次对话都会保存在当前账号，可从左侧历史记录继续。')}
    <div class="ai-view-mode-bar">
      <div class="ai-view-mode-switch" role="tablist" aria-label="AI 使用模式">
        <button type="button" role="tab" aria-selected="true" data-ai-mode="chat" class="is-active">普通对话</button>
        <button type="button" role="tab" aria-selected="false" data-ai-mode="agent">Coding Agent</button>
      </div>
      <span>普通对话与 Coding Agent 分开记录</span>
    </div>
    ${cloudWorkspace ? `
      <section class="ai-cloud-workspace-notice" aria-label="服务端工作区说明">
        <div>
          <strong>服务端工作区暂不在网页端开放</strong>
          <p>当前云服务器资源约为 2 核 CPU、2GB 内存。文件读写、终端和重任务会占用较多资源，因此网页端只保留轻量对话；需要执行项目时请使用 NovaFlow Desktop。</p>
        </div>
        <button type="button" class="button-secondary" data-open-desktop>获取 Desktop</button>
      </section>` : ''}
    <div class="ai-chat-shell ${state.aiHistoryOpen ? '' : 'is-history-collapsed'}">
      <aside class="ai-chat-history">
        <div class="ai-history-head">
          <button type="button" class="ai-new-chat-button" data-ai-new>${icon('spark')}<span>新建对话</span></button>
          <button type="button" class="ai-mobile-history-close" data-toggle-ai-history aria-label="关闭历史记录">${icon('close')}</button>
        </div>
        ${renderAiHistoryList()}
      </aside>
      <section class="ai-chat-main">
        <header class="ai-chat-head">
          <div class="ai-chat-title">
            <span class="ai-chat-mode-icon">${icon('spark')}</span>
            <div><h2>${escapeHtml(active?.title || '新对话 · 提问后自动命名')}</h2><p>普通对话 · 历史自动保存</p></div>
            ${active ? `<button type="button" class="ai-title-edit" data-ai-rename-conversation="${escapeAttr(active.id)}" aria-label="重命名对话">${icon('edit')}</button>` : ''}
          </div>
          <div class="ai-chat-head-actions">
            ${readyModels.length ? `
              <label class="ai-model-picker">
                <span>可用模型</span>
                <select id="ai-model-select" aria-label="当前使用的模型">
                  ${readyModels.map((item) => `<option value="${escapeAttr(item.id)}" ${item.id === activeModel?.id ? 'selected' : ''}>${escapeHtml(item.name)}</option>`).join('')}
                </select>
              </label>` : '<span class="ai-model-state">模型未连接</span>'}
            <button type="button" class="button-text ai-model-settings-button" data-open-ai-model-settings aria-label="管理模型设置" title="管理模型设置">${icon('settings')}</button>
            <button type="button" class="button-text ai-history-toggle" data-toggle-ai-history>${state.aiHistoryOpen ? '收起历史' : '展开历史'}</button>
          </div>
        </header>
        ${modelReady ? '' : '<div class="ai-model-callout"><strong>先连接模型再开始对话</strong><p>打开左下角「模型设置」录入兼容接口并测试连接。未连接时不会伪造回答。</p><button type="button" class="button-secondary" id="open-model-from-chat">打开模型设置</button></div>'}
        <div class="ai-chat-scroll" id="ai-chat-scroll" data-adaptive-scroll>
          ${messages}
          ${state.aiBusy ? '<div class="ai-chat-thinking"><span class="inline-loader"></span>正在组织回答…</div>' : ''}
        </div>
        <form class="ai-chat-composer" id="ai-chat-form">
          <textarea id="ai-chat-input" rows="3" maxlength="12000" placeholder="输入你的问题，或粘贴一段需要解释、整理、改写的内容。"></textarea>
          <div class="ai-composer-actions">
            <button type="button" class="button-secondary voice-button" data-voice-target="ai-chat-input">${icon('mic')}语音输入</button>
            <span class="ai-send-hint">Enter 发送 · Shift + Enter 换行</span>
            <button type="submit" class="button-primary" ${state.aiBusy ? 'disabled' : ''}>发送</button>
          </div>
          <p class="ai-permission-note">普通对话只调用当前模型，不读取文件、不执行终端或 Agent 任务。</p>
        </form>
      </section>
    </div>
  `;
}

window.renderStudyForgeChat = renderAiChat;

function timetableBasePeriods() {
  const configured = state.calendarSettings.period_times?.length
    ? state.calendarSettings.period_times
    : DEFAULT_PERIOD_TIMES;
  return configured
    .map((period, index) => {
      const startMin = timeToMinutes(period.start);
      const endMin = timeToMinutes(period.end);
      if (startMin === null || endMin === null || endMin <= startMin) return null;
      return {
        kind: 'period',
        index: Number(period.index) || index + 1,
        start: period.start,
        end: period.end,
        startMin,
        endMin,
        label: `第 ${Number(period.index) || index + 1} 节`,
      };
    })
    .filter(Boolean)
    .sort((left, right) => left.startMin - right.startMin || left.endMin - right.endMin);
}

function timetableRowsForWeek(courseMap) {
  const rows = timetableBasePeriods();
  const hasOverlap = (startMin, endMin) => rows.some(
    (row) => startMin < row.endMin && endMin > row.startMin,
  );
  for (const courses of courseMap.values()) {
    courses.forEach((course) => {
      const startMin = timeToMinutes(course.start_time);
      const endMin = timeToMinutes(course.end_time);
      if (startMin === null || endMin === null || endMin <= startMin) return;
      if (hasOverlap(startMin, endMin)) return;
      rows.push({
        kind: 'custom',
        start: minutesToTime(startMin),
        end: minutesToTime(endMin),
        startMin,
        endMin,
        label: `${minutesToTime(startMin)}–${minutesToTime(endMin)}`,
      });
    });
  }
  const unique = [...new Map(rows.map((row) => [
    `${row.startMin}-${row.endMin}`,
    row,
  ])).values()].sort((left, right) => left.startMin - right.startMin);
  const withLunch = [];
  for (const row of unique) {
    const previous = withLunch.at(-1);
    if (
      previous
      && !withLunch.some((item) => item.kind === 'lunch')
      && previous.endMin >= 10 * 60 + 30
      && row.startMin <= 15 * 60
      && row.startMin - previous.endMin >= 30
    ) {
      withLunch.push({
        kind: 'lunch',
        start: previous.end,
        end: row.start,
        startMin: previous.endMin,
        endMin: row.startMin,
        label: '午休',
      });
    }
    withLunch.push(row);
  }
  return withLunch;
}

function timetablePlacement(rows, course) {
  const startMin = timeToMinutes(course.start_time);
  const endMin = timeToMinutes(course.end_time);
  if (startMin === null || endMin === null || endMin <= startMin) return null;
  const periodStart = Number(course.period_start);
  const periodEnd = Number(course.period_end);
  if (periodStart) {
    const startIndex = rows.findIndex(
      (row) => row.kind === 'period' && Number(row.index) === periodStart,
    );
    const endIndex = rows.findIndex(
      (row) => row.kind === 'period'
        && Number(row.index) === (periodEnd || periodStart),
    );
    if (startIndex >= 0) {
      return {
        startIndex,
        span: Math.max(1, (endIndex >= startIndex ? endIndex : startIndex) - startIndex + 1),
      };
    }
  }
  let startIndex = rows.findIndex(
    (row) => row.kind !== 'lunch' && startMin < row.endMin && endMin > row.startMin,
  );
  if (startIndex < 0) {
    startIndex = rows.findIndex(
      (row) => row.kind !== 'lunch' && row.startMin >= startMin,
    );
  }
  if (startIndex < 0) startIndex = rows.length - 1;
  let endIndex = startIndex;
  rows.forEach((row, index) => {
    if (
      row.kind !== 'lunch'
      && index >= startIndex
      && startMin < row.endMin
      && endMin > row.startMin
    ) {
      endIndex = Math.max(endIndex, index);
    }
  });
  return { startIndex, span: Math.max(1, endIndex - startIndex + 1) };
}

function renderWeekTimetable(courseMap, weekDays, taskMap, showGridLines) {
  const rows = timetableRowsForWeek(courseMap);
  const placements = [];
  weekDays.forEach((date, dayIndex) => {
    const dateIso = localDateString(date);
    const weekday = (date.getDay() + 6) % 7 + 1;
    const courses = (courseMap.get(weekday) || [])
      .filter((course) => courseMatchesDate(course, dateIso));
    courses.forEach((course) => {
      const placement = timetablePlacement(rows, course);
      if (!placement) return;
      placements.push({
        course,
        dayIndex,
        ...placement,
      });
    });
  });
  const grouped = new Map();
  placements.forEach((placement) => {
    const key = `${placement.dayIndex}-${placement.startIndex}`;
    const group = grouped.get(key) || {
      ...placement,
      span: placement.span,
      courses: [],
    };
    group.span = Math.max(group.span, placement.span);
    group.courses.push(placement.course);
    grouped.set(key, group);
  });
  const agendaCells = weekDays.map((date, dayIndex) => {
    const dateIso = localDateString(date);
    const items = taskMap.get(dateIso) || [];
    const academic = items.filter((item) => item.isAcademic);
    const regular = items.filter((item) => !item.isAcademic);
    return `
      <div class="timetable-agenda-cell is-note-row" data-calendar-date="${dateIso}" title="双击查看当天详情" style="grid-column:${dayIndex + 2};grid-row:${rows.length + 2}">
        ${academic.map((task) => `<button type="button" class="calendar-event is-academic is-${escapeAttr(task.academicKind)}" data-academic-detail="${escapeAttr(task.id)}">${task.start_time ? `${escapeHtml(task.start_time)} ` : ''}${escapeHtml(task.title)}</button>`).join('')}
        ${regular.map((task) => task.isExam
          ? `<button type="button" class="calendar-event is-task is-exam" data-exam-detail="${escapeAttr(task.examId)}">${escapeHtml(task.start_time || '')} 考试 · ${escapeHtml(task.title.replace(/^考试：/, ''))}</button>`
          : `<button type="button" class="calendar-event is-task ${task.status === 'completed' ? 'is-done' : ''}" data-task-detail="${escapeAttr(task.id)}">${escapeHtml(task.title)}</button>`).join('')}
      </div>`;
  }).join('');
  return `
    <div class="timetable-scroll">
      <div class="timetable-grid ${showGridLines ? '' : 'hide-grid-lines'}" style="grid-template-rows:42px repeat(${rows.length},auto) minmax(72px,auto)">
        <div class="timetable-corner">节次 / 时间</div>
        ${weekDays.map((date, index) => `<div class="timetable-day-head ${localDateString(date) === localDateString() ? 'is-today' : ''}" data-calendar-date="${localDateString(date)}" title="双击查看当天详情" style="grid-column:${index + 2};grid-row:1"><span>周${'一二三四五六日'[(date.getDay() + 6) % 7]}</span><strong>${date.getDate()}</strong></div>`).join('')}
        ${rows.map((row, rowIndex) => `
          <div class="timetable-time ${row.kind === 'lunch' ? 'is-lunch' : ''}" style="grid-column:1;grid-row:${rowIndex + 2}"><strong>${escapeHtml(row.label)}</strong><span>${escapeHtml(row.start)}–${escapeHtml(row.end)}</span></div>
          ${weekDays.map((date, dayIndex) => `<div class="timetable-cell ${row.kind === 'lunch' ? 'is-lunch' : ''} ${localDateString(date) === localDateString() ? 'is-today' : ''}" data-calendar-date="${localDateString(date)}" title="双击查看当天详情" style="grid-column:${dayIndex + 2};grid-row:${rowIndex + 2}">${row.kind === 'lunch' ? '<span>午休</span>' : ''}</div>`).join('')}
        `).join('')}
        ${[...grouped.values()].map((group) => `<div class="timetable-course-group" style="grid-column:${group.dayIndex + 2};grid-row:${group.startIndex + 2} / span ${group.span}">${group.courses.map((course) => `
          <button type="button" class="timetable-course-block" style="--course-color:${escapeAttr(course.color || '#2f6f78')}" data-course-detail="${escapeAttr(course.id || course.name)}">
            <time>${escapeHtml(course.start_time || '')}–${escapeHtml(course.end_time || '')}</time>
            <strong>${escapeHtml(course.name)}</strong>
            <span>${escapeHtml(course.location || '地点待定')}</span>
          </button>`).join('')}</div>`).join('')}
        <div class="timetable-notes-label" style="grid-column:1;grid-row:${rows.length + 2}"><strong>备注</strong><span>额外事项</span></div>
        ${agendaCells}
      </div>
    </div>`;
}

function renderCalendar() {
  const authenticated = Boolean(state.user && !state.user.anonymous);
  const cursor = state.calendarMonth;
  const year = cursor.getFullYear();
  const month = cursor.getMonth();
  const first = new Date(year, month, 1);
  const daysInMonth = new Date(year, month + 1, 0).getDate();
  const leading = (first.getDay() + 6) % 7;
  const taskMap = new Map();
  const addTask = (task) => {
    const date = task.due_date || task.due || localDateString();
    taskMap.set(date, [...(taskMap.get(date) || []), task]);
  };
  if (state.calendarFilters.tasks) {
    if (!authenticated) state.data.tasks.forEach(addTask);
    state.legacyTasks.forEach(addTask);
  }
  const courseMap = new Map();
  const addCourse = (course) => {
    courseSessions(course).forEach((session) => {
      const weekday = Number(session.weekday || 1);
      const items = courseMap.get(weekday) || [];
      const candidate = { ...course, ...session };
      const signature = [
        candidate.name,
        candidate.start_time,
        candidate.end_time,
        candidate.location,
        courseWeekNumbers(course).join(','),
        candidate.week_parity,
      ].join('|');
      const duplicate = items.some((item) => [
        item.name,
        item.start_time,
        item.end_time,
        item.location,
        courseWeekNumbers(item).join(','),
        item.week_parity,
      ].join('|') === signature);
      if (!duplicate) items.push(candidate);
      courseMap.set(weekday, items);
    });
  };
  if (state.calendarFilters.courses) {
    visibleExampleCourses().forEach(addCourse);
    state.legacyCourses.forEach(addCourse);
  }
  for (const items of courseMap.values()) {
    items.sort((left, right) => String(right.created_at || '').localeCompare(String(left.created_at || '')));
  }
  if (state.calendarFilters.exams) {
    (state.legacyExamRoom?.exams || []).forEach((exam) => {
      if (!exam?.exam_date) return;
      taskMap.set(exam.exam_date, [
        ...(taskMap.get(exam.exam_date) || []),
        {
          id: `exam-${exam.id}`,
          examId: exam.id,
          title: `考试：${exam.course_name}`,
          due_date: exam.exam_date,
          start_time: exam.start_time,
          end_time: exam.end_time,
          location: exam.location,
          status: 'exam',
          isExam: true,
        },
      ]);
    });
  }
  if (state.calendarFilters.academic) {
    state.academicEvents.forEach((event) => {
      datesInRange(event.start_date, event.end_date).forEach((eventDate) => {
        taskMap.set(eventDate, [
          ...(taskMap.get(eventDate) || []),
          {
            ...event,
            title: event.title,
            due_date: eventDate,
            isAcademic: true,
            academicKind: event.kind,
          },
        ]);
      });
    });
  }
  const cells = [];
  const gridStart = addDays(first, -leading);
  const totalCells = Math.ceil((leading + daysInMonth) / 7) * 7;
  for (let index = 0; index < totalCells; index += 1) {
    const dateValue = addDays(gridStart, index);
    const date = localDateString(dateValue);
    const inMonth = dateValue.getMonth() === month;
    const weekday = (dateValue.getDay() + 6) % 7 + 1;
    const tasks = taskMap.get(date) || [];
    const courses = (courseMap.get(weekday) || []).filter((course) => courseMatchesDate(course, date));
    const academicItems = tasks
      .filter((item) => item.isAcademic)
      .sort((left, right) => String(right.created_at || '').localeCompare(String(left.created_at || '')));
    const regularTasks = tasks.filter((item) => !item.isAcademic);
    const today = date === localDateString();
    cells.push(`
      <div class="calendar-day ${inMonth ? '' : 'is-muted'} ${today ? 'is-today' : ''}" data-calendar-date="${date}" title="双击查看当天详情">
        <strong>${dateValue.getDate()}</strong>
        <div class="calendar-events">
          ${academicItems.slice(0, 2).map((task) =>
            `<button type="button" class="calendar-event is-academic is-${escapeAttr(task.academicKind)}" data-academic-detail="${escapeAttr(task.id)}">${task.start_time ? `${escapeHtml(task.start_time)} ` : ''}${escapeHtml(task.title)}<em class="calendar-edit-mark">详情</em></button>`).join('')}
          ${courses.slice(0, 2).map((course) => `<button type="button" class="calendar-event is-course" style="--course-color:${escapeAttr(course.color || '#2f6f78')}" data-course-detail="${escapeAttr(course.id || course.name)}">${escapeHtml(course.start_time || '')} ${escapeHtml(course.name)}</button>`).join('')}
          ${regularTasks.slice(0, 3).map((task) => task.isExam
            ? `<button type="button" class="calendar-event is-task is-exam" data-exam-detail="${escapeAttr(task.examId)}">${escapeHtml(task.start_time || '')}${task.end_time ? `–${escapeHtml(task.end_time)}` : ''} 考试 · ${escapeHtml(task.title.replace(/^考试：/, ''))}</button>`
            : `<button type="button" class="calendar-event is-task ${task.status === 'completed' ? 'is-done' : ''}" data-task-detail="${escapeAttr(task.id)}">${escapeHtml(task.title)}</button>`).join('')}
          ${courses.length + tasks.length > 5 ? `<small>+${courses.length + tasks.length - 5} 更多</small>` : ''}
        </div>
      </div>`);
  }
  const weekStart = startOfWeek(state.calendarWeekStart ? new Date(`${state.calendarWeekStart}T09:00:00`) : new Date());
  const weekEnd = addDays(weekStart, 6);
  const rangeLabel = state.calendarRange === 'week'
    ? `${monthDayLabel(weekStart)} - ${monthDayLabel(weekEnd)}`
    : `${year} 年 ${month + 1} 月`;
  const calendarStyle = `--calendar-cell-height:${state.calendarStyle.cellHeight}px;--calendar-radius:${state.calendarStyle.radius}px;--calendar-opacity:${state.calendarStyle.opacity}`;
  const showWeek = state.calendarRange === 'week';
  const weekDays = Array.from({ length: 7 }, (_, index) => addDays(weekStart, index));
  const agendaDates = showWeek
    ? weekDays
    : Array.from({ length: daysInMonth }, (_, index) => new Date(year, month, index + 1));
  const mobileAgenda = agendaDates.map((day) => {
    const date = localDateString(day);
    const weekday = (day.getDay() + 6) % 7 + 1;
    const courses = (courseMap.get(weekday) || []).filter((course) => courseMatchesDate(course, date));
    const tasks = taskMap.get(date) || [];
    const events = [
      ...courses.map((course) => `<button type="button" class="calendar-agenda-event is-course" data-course-detail="${escapeAttr(course.id || course.name)}"><span>${escapeHtml(course.start_time || '课程')}</span><strong>${escapeHtml(course.name)}</strong></button>`),
      ...tasks.map((task) => task.isAcademic
        ? `<button type="button" class="calendar-agenda-event is-academic" data-academic-detail="${escapeAttr(task.id)}"><span>${escapeHtml(task.start_time || '校历')}</span><strong>${escapeHtml(task.title)}</strong></button>`
        : task.isExam
          ? `<button type="button" class="calendar-agenda-event is-exam" data-exam-detail="${escapeAttr(task.examId)}"><span>${escapeHtml(task.start_time || '考试')}</span><strong>${escapeHtml(task.title.replace(/^考试：/, ''))}</strong></button>`
          : `<button type="button" class="calendar-agenda-event is-task ${task.status === 'completed' ? 'is-done' : ''}" data-task-detail="${escapeAttr(task.id)}"><span>任务</span><strong>${escapeHtml(task.title)}</strong></button>`),
    ];
    return `<section class="calendar-agenda-day ${date === localDateString() ? 'is-today' : ''}">
      <button type="button" class="calendar-agenda-date" data-calendar-open-day="${date}" aria-label="查看 ${date} 全部安排"><strong>${day.getDate()}</strong><span>周${'一二三四五六日'[weekday - 1]} · ${events.length ? `${events.length} 项安排` : '暂无安排'}</span>${icon('arrow')}</button>
      ${events.length ? `<div class="calendar-agenda-events">${events.slice(0, 4).join('')}${events.length > 4 ? `<button type="button" class="calendar-agenda-more" data-calendar-open-day="${date}">还有 ${events.length - 4} 项，查看全部</button>` : ''}</div>` : ''}
    </section>`;
  }).join('');
  const countdownMode = mergedPreferences(state.preferences).exam_countdown_mode;
  const upcomingExams = (state.legacyExamRoom?.exams || [])
    .filter((exam) => exam.days_left >= 0)
    .sort((left, right) => (
      `${left.exam_date} ${left.start_time || '99:99'}`.localeCompare(
        `${right.exam_date} ${right.start_time || '99:99'}`,
      )
    ));
  const visibleCountdownExams = countdownMode === 'all'
    ? upcomingExams
    : upcomingExams.slice(0, 1);
  const primaryExam = visibleCountdownExams[0] || null;
  const followupExams = visibleCountdownExams.slice(1);
  return `
    ${pageHead('课程、作业和复习放在同一张时间表上。', '课表支持截图、口述、周视图和月视图；点击课程可查看老师习惯与课堂提醒。')}
    <div class="calendar-layout">
      <section class="calendar-sheet" style="${calendarStyle}" data-adaptive-scroll>
        <header class="calendar-head">
          <div><strong>${rangeLabel}</strong><span>${showWeek ? '一周节奏适合看今天和明天' : `${taskMap.size} 个日期有安排`}</span></div>
          <div>
            <button type="button" data-open-calendar-settings>学期设置</button>
            <button type="button" data-calendar-move="-1">${showWeek ? '上一周' : '上个月'}</button>
            <button type="button" data-calendar-today>${showWeek ? '本周' : '本月'}</button>
            <button type="button" data-calendar-move="1">${showWeek ? '下一周' : '下个月'}</button>
          </div>
        </header>
        <div class="calendar-mobile-controls">
          <div class="calendar-mobile-range" role="group" aria-label="日历视图">
            <button type="button" class="${showWeek ? 'is-active' : ''}" data-calendar-range="week" aria-pressed="${showWeek}">本周</button>
            <button type="button" class="${showWeek ? '' : 'is-active'}" data-calendar-range="month" aria-pressed="${!showWeek}">整月</button>
          </div>
          <button type="button" class="calendar-mobile-add" data-open-smart-add>${icon('plus')}添加安排</button>
        </div>
        <div class="calendar-mobile-agenda">${mobileAgenda}</div>
        ${showWeek ? renderWeekTimetable(
          courseMap,
          weekDays,
          taskMap,
          state.calendarShowGridLines,
        ) : `
          <div class="calendar-month-body">
            <div class="calendar-weekdays">${['一', '二', '三', '四', '五', '六', '日'].map((day) => `<span>周${day}</span>`).join('')}</div>
            <div class="calendar-grid">${cells.join('')}</div>
          </div>`}
      </section>
      <aside class="calendar-side">
        <section class="calendar-tools calendar-control-deck">
          <header class="calendar-control-head"><div><span class="action-kicker">显示与筛选</span></div><details class="calendar-display-settings">
            <summary>${icon('settings')} 显示设置</summary>
            <div>
              <label class="calendar-display-settings-label">格子高度 <input type="range" min="82" max="210" step="4" value="${state.calendarStyle.cellHeight}" data-calendar-style="cellHeight"><output>${state.calendarStyle.cellHeight}px</output></label>
              <label class="calendar-display-settings-label">圆角 <input type="range" min="0" max="24" step="1" value="${state.calendarStyle.radius}" data-calendar-style="radius"><output>${state.calendarStyle.radius}px</output></label>
              <label class="calendar-display-settings-label">不透明度 <input type="range" min="0.55" max="1" step="0.05" value="${state.calendarStyle.opacity}" data-calendar-style="opacity"><output>${Math.round(state.calendarStyle.opacity * 100)}%</output></label>
              <label class="calendar-grid-line-toggle"><input type="checkbox" data-calendar-grid-lines ${state.calendarShowGridLines ? 'checked' : ''}> 显示课表分格虚线</label>
              <button type="button" class="button-text" data-calendar-reset>恢复默认</button>
            </div>
          </details></header>
          <div class="section-tabs calendar-range-tabs">
            <button type="button" class="section-tab ${showWeek ? 'is-active' : ''}" data-calendar-range="week">周视图</button>
            <button type="button" class="section-tab ${showWeek ? '' : 'is-active'}" data-calendar-range="month">月视图</button>
          </div>
          <div class="calendar-filter-row" aria-label="日历显示内容">
            <label><input type="checkbox" data-calendar-filter="courses" ${state.calendarFilters.courses ? 'checked' : ''}>课程</label>
            <label><input type="checkbox" data-calendar-filter="tasks" ${state.calendarFilters.tasks ? 'checked' : ''}>作业任务</label>
            <label><input type="checkbox" data-calendar-filter="exams" ${state.calendarFilters.exams ? 'checked' : ''}>考试</label>
            <label><input type="checkbox" data-calendar-filter="academic" ${state.calendarFilters.academic ? 'checked' : ''}>校历</label>
          </div>
        </section>
        <section class="calendar-tools exam-countdown-card">
          <div class="exam-countdown-head"><div><span class="action-kicker">考试倒计时</span><h2>${countdownMode === 'all' ? '考试安排' : '下一场考试'}</h2></div><div class="exam-countdown-mode"><button type="button" class="${countdownMode === 'next' ? 'is-active' : ''}" data-exam-countdown-mode="next">下一场</button><button type="button" class="${countdownMode === 'all' ? 'is-active' : ''}" data-exam-countdown-mode="all">全部</button></div></div>
          ${primaryExam ? `
            <article class="exam-countdown exam-countdown-primary">
              <header><div><strong>${escapeHtml(primaryExam.course_name)}</strong><span>${primaryExam.days_left === 0 ? '今天' : `${primaryExam.days_left} 天后`}</span></div><b>${escapeHtml(primaryExam.exam_date)}</b></header>
              <div class="exam-countdown-facts">
                <span><small>地点</small>${escapeHtml(primaryExam.location || '地点待定')}</span>
                <span><small>时间</small>${escapeHtml(primaryExam.start_time || '时间待定')}${primaryExam.end_time ? `–${escapeHtml(primaryExam.end_time)}` : ''}</span>
                <span><small>座位号</small>${escapeHtml(primaryExam.seat_number || '待公布')}</span>
              </div>
              <div class="exam-countdown-actions"><button type="button" class="button-secondary" data-exam-detail="${escapeAttr(primaryExam.id)}">查看 / 编辑</button></div>
            </article>
            ${followupExams.length ? `<div class="exam-countdown-compact-list">${followupExams.map((exam) => `
              <button type="button" class="exam-countdown-compact" data-exam-detail="${escapeAttr(exam.id)}">
                <span><strong>${escapeHtml(exam.course_name)}</strong><small>${escapeHtml(exam.exam_date)} · ${escapeHtml(exam.start_time || '时间待定')}${exam.end_time ? `–${escapeHtml(exam.end_time)}` : ''} · ${escapeHtml(exam.location || '地点待定')}</small></span>
                <b>${exam.days_left === 0 ? '今天' : `${exam.days_left} 天后`}</b>
              </button>`).join('')}</div>` : ''}
          ` : '<p class="empty-row">还没有后续考试。</p>'}
        </section>
        <section class="calendar-tools">
          <span class="action-kicker">统一入口</span>
          <h2>添加与智能导入</h2>
          <p class="calendar-tool-note">课程、作业任务、考试和校历都在这里。可以选择手工填写，也可以上传图片、粘贴文字或用麦克风口述，让 AI 提取后校对。</p>
          <button type="button" class="button-primary calendar-add-button" data-open-smart-add>添加课程 / 任务 / 考试 / 校历</button>
        </section>
      </aside>
    </div>`;
}

const academicKindLabels = {
  semester_start: '开学',
  semester_end: '学期结束',
  holiday: '假期',
  exam: '考试',
  makeup: '调休/补课',
  event: '校历事项',
};

function openCalendarSettings() {
  const settings = {
    semester_start: state.calendarSettings.semester_start || '',
    semester_end: state.calendarSettings.semester_end || '',
    period_times: state.calendarSettings.period_times?.length
      ? state.calendarSettings.period_times
      : DEFAULT_PERIOD_TIMES,
  };
  const periodDuration = inferPeriodDuration(settings.period_times);
  const periodBreak = inferPeriodBreak(settings.period_times);
  const firstStart = settings.period_times[0]?.start || '08:00';
  openOverlay(`
    <div class="overlay-head"><div><span class="tag">学期与节次</span><h2>先把学校时间规则设置好</h2><p>课程按这些节次自动换算上课时间，也可以为单个课程改成自定义时间。</p></div><button type="button" class="icon-close" data-close-overlay>${icon('close')}</button></div>
    <form id="calendar-settings-form" class="calendar-settings-form">
      <section class="calendar-semester-settings"><label><span>学期开始</span><input id="semester-start" type="date" value="${escapeAttr(settings.semester_start)}"></label><label><span>学期结束</span><input id="semester-end" type="date" value="${escapeAttr(settings.semester_end)}"></label><strong id="semester-week-count">共 ${calendarWeekCount()} 周</strong></section>
      <section>
        <div class="panel-heading"><div><h3>每日节次时间</h3><p>先设置每天节数、固定课堂时长和课间休息，再按模板生成；生成后仍可逐节单独修改。</p></div><button type="button" class="button-secondary" data-add-period>增加一节</button></div>
        <div class="period-template-controls">
          <label><span>每天节数</span><input id="period-count" type="number" min="1" max="16" step="1" value="${settings.period_times.length}"></label>
          <label><span>每节课时长</span><div class="inline-number-unit"><input id="period-duration" type="number" min="20" max="180" step="1" value="${periodDuration}"><em>分钟</em></div></label>
          <label><span>课间休息</span><div class="inline-number-unit"><input id="period-break" type="number" min="0" max="60" step="1" value="${periodBreak}"><em>分钟</em></div></label>
          <label><span>第 1 节开始</span><input id="period-first-start" type="time" value="${escapeAttr(firstStart)}"></label>
          <button type="button" class="button-primary" data-generate-period-times>按设置生成节次</button>
        </div>
        <p class="period-template-hint">修改任意一节的开始或结束时间，系统会按固定课堂时长自动补出另一端时间。</p>
        <div id="period-time-editor" class="period-time-editor">${renderPeriodEditor(settings.period_times)}</div>
      </section>
      <div class="overlay-actions"><button type="button" class="button-secondary" data-close-overlay>取消</button><button type="submit" class="button-primary">保存学期设置</button></div>
    </form>
  `, 'calendar-settings-overlay');
}

function renderPeriodEditor(periods) {
  return periods.map((period,index)=>`<div class="period-time-row" data-period-row="${index}"><strong>第 ${index+1} 节</strong><input type="time" data-period-start value="${escapeAttr(period.start || '08:00')}"><span>到</span><input type="time" data-period-end value="${escapeAttr(period.end || '08:45')}"><button type="button" class="button-text" data-remove-period="${index}">删除</button></div>`).join('');
}

function nextPeriodAfter(periods) {
  const duration = Math.max(20, Math.min(180, Number($('#period-duration')?.value) || 45));
  const rest = Math.max(0, Math.min(60, Number($('#period-break')?.value) || 0));
  const previous = periods.at(-1);
  const previousEnd = timeToMinutes(previous?.end);
  const startMin = previousEnd === null || previousEnd === undefined
    ? 8 * 60
    : previousEnd + rest;
  return {
    index: periods.length + 1,
    start: minutesToTime(startMin),
    end: minutesToTime(startMin + duration),
  };
}

function generatePeriodTemplate() {
  const count = Math.max(1, Math.min(16, Number($('#period-count')?.value) || 10));
  const duration = Math.max(20, Math.min(180, Number($('#period-duration')?.value) || 45));
  const rest = Math.max(0, Math.min(60, Number($('#period-break')?.value) || 0));
  let cursor = timeToMinutes($('#period-first-start')?.value) ?? 8 * 60;
  const periods = Array.from({ length: count }, (_, index) => {
    const start = minutesToTime(cursor);
    const end = minutesToTime(cursor + duration);
    cursor += duration + rest;
    return { index: index + 1, start, end };
  });
  $('#period-time-editor').innerHTML = renderPeriodEditor(periods);
  $('#period-count').value = String(count);
}

function syncPeriodRowCount(addOnly = false) {
  const countInput = $('#period-count');
  if (!countInput) return;
  const current = collectPeriodTimes();
  if (addOnly) {
    const periods = current.length >= 16 ? current : [...current, nextPeriodAfter(current)];
    countInput.value = String(periods.length);
    $('#period-time-editor').innerHTML = renderPeriodEditor(periods);
    return;
  }
  const nextCount = Math.max(1, Math.min(16, Number(countInput.value) || current.length || 1));
  const periods = current.slice(0, nextCount);
  while (periods.length < nextCount) periods.push(nextPeriodAfter(periods));
  countInput.value = String(periods.length);
  $('#period-time-editor').innerHTML = renderPeriodEditor(periods);
}

let periodCountTimer = null;

function schedulePeriodCountSync() {
  window.clearTimeout(periodCountTimer);
  periodCountTimer = window.setTimeout(() => syncPeriodRowCount(), 260);
}

function applyFixedPeriodDuration(row, changedField) {
  const duration = Math.max(20, Math.min(180, Number($('#period-duration')?.value) || 45));
  const startInput = row?.querySelector('[data-period-start]');
  const endInput = row?.querySelector('[data-period-end]');
  if (!startInput || !endInput) return;
  if (changedField === 'end') {
    const end = timeToMinutes(endInput.value);
    if (end !== null) startInput.value = minutesToTime(end - duration);
  } else {
    const start = timeToMinutes(startInput.value);
    if (start !== null) endInput.value = minutesToTime(start + duration);
  }
  if (row === $('[data-period-row="0"]') && startInput.value) {
    const firstStart = $('#period-first-start');
    if (firstStart) firstStart.value = startInput.value;
  }
}

function collectPeriodTimes() {
  return $$('[data-period-row]').map((row,index)=>({
    index: index + 1,
    start: row.querySelector('[data-period-start]')?.value || '08:00',
    end: row.querySelector('[data-period-end]')?.value || '08:45',
  }));
}

async function saveCalendarSettings(form) {
  try {
    state.calendarSettings = await api('/api/v1/learning/calendar/settings', {
      method: 'PUT',
      body: JSON.stringify({
        semester_start: $('#semester-start').value,
        semester_end: $('#semester-end').value,
        period_times: collectPeriodTimes(),
      }),
    });
    closeOverlay();
    toast(`学期设置已保存，共 ${calendarWeekCount()} 周。`);
    render();
  } catch (error) {
    toast(error.message);
  }
}

function smartInputWorkbench({
  kind,
  textId,
  textPlaceholder,
  imageInputId,
}) {
  return `
    <div class="smart-input-workbench">
      <section class="smart-text-input">
        <header><div><strong>文字输入</strong><small>可直接输入，也可以 Ctrl+V 粘贴</small></div><button type="button" class="smart-voice-button" data-voice-target="${escapeAttr(textId)}" aria-label="语音输入">${icon('mic')}</button></header>
        <textarea id="${escapeAttr(textId)}" rows="7" maxlength="12000" placeholder="${escapeAttr(textPlaceholder)}"></textarea>
      </section>
      <section class="smart-image-input">
        <header><div><strong>图片输入</strong><small>截图后直接粘贴，也可以从电脑导入</small></div></header>
        <label class="smart-image-dropzone" data-smart-image-kind="${escapeAttr(kind)}">
          <span class="smart-image-icon">${icon('image')}</span>
          <strong>粘贴截图或点击选择图片</strong>
          <small>支持 Ctrl+V、拖拽图片和本地文件</small>
          <input id="${escapeAttr(imageInputId)}" data-smart-image-input data-smart-image-kind="${escapeAttr(kind)}" type="file" accept=".png,.jpg,.jpeg,.webp" hidden>
        </label>
        <div class="smart-image-preview" data-smart-image-preview="${escapeAttr(kind)}"></div>
        <button type="button" class="smart-image-clear" data-clear-smart-image="${escapeAttr(kind)}" hidden>移除图片</button>
      </section>
    </div>`;
}

function smartImageStateKey(kind) {
  return {
    course: 'courseImportImage',
    task: 'taskImportImage',
    exam: 'examImportImage',
    academic: 'academicImportImage',
  }[kind] || '';
}

async function setSmartImage(kind, file) {
  const stateKey = smartImageStateKey(kind);
  if (!stateKey || !file) return;
  if (!file.type.startsWith('image/')) {
    toast('请选择 PNG、JPG 或 WebP 图片。');
    return;
  }
  if (file.size > 12 * 1024 * 1024) {
    toast('图片不能超过 12MB。');
    return;
  }
  const base64 = await readFileBase64(file);
  state[stateKey] = base64;
  const preview = $(`[data-smart-image-preview="${kind}"]`);
  if (preview) {
    preview.innerHTML = `<img src="data:${escapeAttr(file.type)};base64,${base64}" alt="${escapeAttr(file.name)}"><span>${escapeHtml(file.name)}</span>`;
  }
  const zone = $(`[data-smart-image-kind="${kind}"]`);
  if (zone) zone.classList.add('has-image');
  const clear = $(`[data-clear-smart-image="${kind}"]`);
  if (clear) clear.hidden = false;
}

function clearSmartImage(kind) {
  const stateKey = smartImageStateKey(kind);
  if (stateKey) state[stateKey] = '';
  const preview = $(`[data-smart-image-preview="${kind}"]`);
  if (preview) preview.innerHTML = '';
  const zone = $(`[data-smart-image-kind="${kind}"]`);
  if (zone) zone.classList.remove('has-image');
  const input = $(`[data-smart-image-input][data-smart-image-kind="${kind}"]`);
  if (input) input.value = '';
  const clear = $(`[data-clear-smart-image="${kind}"]`);
  if (clear) clear.hidden = true;
}

function openAcademicCalendarImporter() {
  state.academicImportDrafts = [];
  state.academicImportImage = '';
  openOverlay(`
    <div class="overlay-head">
      <div><span class="tag">校历导入</span><h2>把学校校历变成可编辑安排</h2><p>上传图片或直接口述日期、假期、调休和考试周；AI 提取后再校对写入。</p></div>
      <button type="button" class="icon-close" data-close-overlay>${icon('close')}</button>
    </div>
    <div class="course-import-sheet">
      ${smartInputWorkbench({
        kind: 'academic',
        textId: 'academic-extract-text',
        textPlaceholder: '例如：9月1日开学报到；10月1日至7日国庆放假；10月11日补课；1月18日至22日期末考试',
        imageInputId: 'academic-import-image',
      })}
      <label class="check-line"><input id="academic-use-model" type="checkbox" checked> 使用当前模型理解图片和口述（关闭时只做本地文字拆解）</label>
      <div id="academic-extract-status" class="course-extract-status"></div>
      <div class="overlay-actions"><button type="button" class="button-secondary" data-close-overlay>取消</button><button type="button" class="button-primary" data-extract-academic>提取校历</button></div>
    </div>
    <div id="academic-import-preview"></div>
  `, 'academic-import-overlay');
}

function renderAcademicImportPreview(result = {}) {
  const target = $('#academic-import-preview');
  if (!target) return;
  if (!state.academicImportDrafts.length) {
    target.innerHTML = '<p class="empty-row">还没有校历草稿。</p>';
    return;
  }
  target.innerHTML = `
    <div class="parsed-task-summary"><strong>提取到 ${state.academicImportDrafts.length} 条校历事项</strong><span>${result.mode === 'model' ? 'AI 已整理图中的日期与含义' : '本地规则提取'}。请检查起止日期和类型后导入。</span>${result.warning ? `<small>${escapeHtml(result.warning)}</small>` : ''}</div>
    <div class="course-draft-list">
      ${state.academicImportDrafts.map((event, index) => `
        <article class="course-draft" data-academic-draft="${index}">
          <label class="course-draft-select"><input type="checkbox" checked data-academic-check><span>导入</span></label>
          <div class="course-draft-fields">
            <label><span>事项</span><input data-academic-field="title" value="${escapeAttr(event.title)}" maxlength="120"></label>
            <div class="course-draft-row">
              <label><span>开始日期</span><input data-academic-field="start_date" type="date" value="${escapeAttr(event.start_date)}"></label>
              <label><span>结束日期</span><input data-academic-field="end_date" type="date" value="${escapeAttr(event.end_date || event.start_date)}"></label>
              <label><span>类型</span><select data-academic-field="kind">${Object.entries(academicKindLabels).map(([value,label]) => `<option value="${value}" ${event.kind===value?'selected':''}>${label}</option>`).join('')}</select></label>
            </div>
            <label><span>备注</span><textarea data-academic-field="note" rows="2" maxlength="500">${escapeHtml(event.note || '')}</textarea></label>
          </div>
        </article>`).join('')}
    </div>
    <div class="overlay-actions"><button type="button" class="button-secondary" data-close-overlay>取消</button><button type="button" class="button-primary" data-import-academic>导入选中校历</button></div>`;
}

async function extractAcademicCalendarDrafts() {
  const text = $('#academic-extract-text')?.value.trim() || '';
  if (!text && !state.academicImportImage) {
    toast('先描述校历，或上传一张校历图片。');
    return;
  }
  const button = $('[data-extract-academic]');
  if (button) {
    button.disabled = true;
    button.textContent = '正在理解校历…';
  }
  const status = $('#academic-extract-status');
  if (status) status.innerHTML = '<span class="inline-loader"></span> 正在整理日期、假期和考试周';
  try {
    const result = await api('/api/v1/learning/academic-calendar/extract', {
      method: 'POST',
      body: JSON.stringify({
        text,
        image_base64: state.academicImportImage,
        use_model: Boolean($('#academic-use-model')?.checked),
      }),
    });
    state.academicImportDrafts = result.items || [];
    if (status) status.textContent = `提取到 ${state.academicImportDrafts.length} 条事项，请校对。`;
    renderAcademicImportPreview(result);
  } catch (error) {
    if (status) status.innerHTML = `<span class="is-error">${escapeHtml(error.message)}</span>`;
    toast(error.message);
  } finally {
    if (button) {
      button.disabled = false;
      button.textContent = '重新提取';
    }
  }
}

async function importAcademicCalendarDrafts() {
  const items = $$('[data-academic-draft]')
    .filter((row) => row.querySelector('[data-academic-check]')?.checked)
    .map((row) => {
      const value = (field) => row.querySelector(`[data-academic-field="${field}"]`)?.value.trim() || '';
      const start = value('start_date');
      return {
        title: value('title'),
        start_date: start,
        end_date: value('end_date') || start,
        kind: value('kind') || 'event',
        note: value('note'),
        source: 'import',
      };
    })
    .filter((item) => item.title && item.start_date);
  if (!items.length) {
    toast('至少选择一条有效的校历事项。');
    return;
  }
  try {
    await api('/api/v1/learning/academic-calendar', {
      method: 'POST',
      body: JSON.stringify({ items }),
    });
    await refreshLearningPlan();
    closeOverlay();
    toast(`已导入 ${items.length} 条校历事项。`);
    render();
  } catch (error) {
    toast(error.message);
  }
}

function openTaskDetail(taskId) {
  const task = state.legacyTasks.find((item) => item.id === taskId);
  if (!task) {
    toast('任务不存在或已经被删除。');
    return;
  }
  const statusLabel = task.status === 'completed' ? '已完成' : '待完成';
  openOverlay(`
    <div class="overlay-head"><div><span class="tag">作业任务</span><h2>${escapeHtml(task.title)}</h2><p>${statusLabel} · ${escapeHtml(task.priority_label || task.priority || '无优先级')}</p></div><button type="button" class="icon-close" data-close-overlay>${icon('close')}</button></div>
    <div class="course-detail-sheet">
      <section><span>时间范围</span><p>${escapeHtml(task.start_date || '未设置开始日期')} → ${escapeHtml(task.due_date || '未设置截止日期')}</p></section>
      <section><span>预计用时</span><p>${Number(task.duration_min || 0)} 分钟${task.remind_at ? ` · 提醒 ${escapeHtml(task.remind_at)}` : ''}</p></section>
      <section><span>任务说明</span><p>${escapeHtml(task.detail || '还没有填写具体要求。')}</p></section>
      <section><span>当前状态</span><p>${statusLabel}</p></section>
    </div>
    <div class="overlay-actions course-detail-actions">
      <button type="button" class="button-danger-text" data-delete-task="${escapeAttr(task.id)}">删除</button>
      <button type="button" class="button-secondary" data-toggle-task-detail="${escapeAttr(task.id)}">${task.status === 'completed' ? '恢复待完成' : '标记完成'}</button>
      <button type="button" class="button-secondary" data-edit-task="${escapeAttr(task.id)}">编辑</button>
      <button type="button" class="button-primary" data-close-overlay>关闭</button>
    </div>
  `, 'task-detail-overlay');
}

function openTaskEditor(taskId) {
  const task = state.legacyTasks.find((item) => item.id === taskId);
  if (!task) return;
  openOverlay(`
    <div class="overlay-head"><div><span class="tag">编辑任务</span><h2>${escapeHtml(task.title)}</h2><p>修改标题、时间、优先级和完成状态。</p></div><button type="button" class="icon-close" data-close-overlay>${icon('close')}</button></div>
    <form id="task-edit-form" class="course-import-sheet" data-task-id="${escapeAttr(task.id)}">
      <label><span>任务名称</span><input id="edit-task-title" value="${escapeAttr(task.title)}" maxlength="80" required></label>
      <label><span>具体要求</span><textarea id="edit-task-detail" rows="4" maxlength="2000">${escapeHtml(task.detail || '')}</textarea></label>
      <div class="course-draft-row">
        <label><span>开始日期</span><input id="edit-task-start" type="date" value="${escapeAttr(task.start_date || '')}"></label>
        <label><span>截止日期</span><input id="edit-task-due" type="date" value="${escapeAttr(task.due_date || '')}"></label>
        <label><span>预计用时</span><input id="edit-task-duration" type="number" min="5" max="600" step="5" value="${Number(task.duration_min || 60)}"></label>
      </div>
      <div class="course-draft-row">
        <label><span>优先级</span><select id="edit-task-priority">${Object.entries({ high: '高', medium: '中', low: '低', none: '无' }).map(([value, label]) => `<option value="${value}" ${task.priority === value ? 'selected' : ''}>${label}</option>`).join('')}</select></label>
        <label><span>状态</span><select id="edit-task-status"><option value="pending" ${task.status !== 'completed' ? 'selected' : ''}>待完成</option><option value="completed" ${task.status === 'completed' ? 'selected' : ''}>已完成</option></select></label>
        <label><span>提醒时间</span><input id="edit-task-remind" type="datetime-local" value="${escapeAttr(String(task.remind_at || '').slice(0, 16))}"></label>
      </div>
      <div class="overlay-actions"><button type="button" class="button-danger-text" data-delete-task="${escapeAttr(task.id)}">删除任务</button><button type="button" class="button-secondary" data-close-overlay>取消</button><button type="submit" class="button-primary">保存修改</button></div>
    </form>
  `, 'task-edit-overlay');
}

async function saveTaskEdit(form) {
  try {
    await api(`/api/v1/learning/tasks/${encodeURIComponent(form.dataset.taskId)}`, {
      method: 'PATCH',
      body: JSON.stringify({
        title: $('#edit-task-title').value.trim(),
        detail: $('#edit-task-detail').value.trim(),
        start_date: $('#edit-task-start').value || null,
        due_date: $('#edit-task-due').value || null,
        duration_min: Number($('#edit-task-duration').value) || 60,
        priority: $('#edit-task-priority').value,
        status: $('#edit-task-status').value,
        remind_at: $('#edit-task-remind').value || null,
      }),
    });
    await refreshLearningPlan();
    closeOverlay();
    toast('任务已更新。');
    render();
  } catch (error) {
    toast(error.message);
  }
}

async function deleteLearningTask(taskId) {
  if (!window.confirm('删除这项任务？')) return;
  try {
    await api(`/api/v1/learning/tasks/${encodeURIComponent(taskId)}`, { method: 'DELETE' });
    await refreshLearningPlan();
    closeOverlay();
    toast('任务已删除。');
    render();
  } catch (error) {
    toast(error.message);
  }
}

function openExamDetail(examId) {
  const exam = (state.legacyExamRoom?.exams || []).find((item) => item.id === examId);
  if (!exam) return;
  const examTime = exam.start_time
    ? `${exam.start_time}${exam.end_time ? `–${exam.end_time}` : ''}`
    : '时间待定';
  openOverlay(`
    <div class="overlay-head"><div><span class="tag">考试详情</span><h2>${escapeHtml(exam.course_name)}</h2><p>${escapeHtml(exam.exam_date)} · ${escapeHtml(examTime)}${exam.location ? ` · ${escapeHtml(exam.location)}` : ''}</p></div><button type="button" class="icon-close" data-close-overlay>${icon('close')}</button></div>
    <div class="course-detail-sheet">
      <section><span>考试时间</span><p>${escapeHtml(exam.exam_date)} ${escapeHtml(examTime)}</p></section>
      <section><span>考场</span><p>${escapeHtml(exam.location || '地点待定')}</p></section>
      <section><span>座位号</span><p>${escapeHtml(exam.seat_number || '待公布')}</p></section>
      <section><span>考试要求</span><p>${escapeHtml(exam.note || '还没有填写考试要求。')}</p></section>
      <section><span>倒计时</span><p>${exam.days_left >= 0 ? `还有 ${exam.days_left} 天` : `已结束 ${Math.abs(exam.days_left)} 天`}</p></section>
    </div>
    <div class="overlay-actions course-detail-actions">
      <button type="button" class="button-danger-text" data-delete-exam="${escapeAttr(exam.id)}">删除</button>
      <button type="button" class="button-secondary" data-edit-exam="${escapeAttr(exam.id)}">编辑</button>
      <button type="button" class="button-primary" data-close-overlay>关闭</button>
    </div>
  `, 'exam-detail-overlay');
}

function openExamEditor(examId) {
  const exam = (state.legacyExamRoom?.exams || []).find((item) => item.id === examId);
  if (!exam) return;
  openOverlay(`
    <div class="overlay-head"><div><span class="tag">编辑考试</span><h2>${escapeHtml(exam.course_name)}</h2><p>修改后日历、倒计时和已有复习任务会同步刷新。</p></div><button type="button" class="icon-close" data-close-overlay>${icon('close')}</button></div>
    <form id="exam-edit-form" class="course-import-sheet" data-exam-id="${escapeAttr(exam.id)}">
      <label><span>课程名称</span><input id="edit-exam-course" value="${escapeAttr(exam.course_name)}" maxlength="60" required></label>
      <div class="exam-time-fields">
        <label><span>考试日期</span><input id="edit-exam-date" type="date" value="${escapeAttr(exam.exam_date)}" required></label>
        <label><span>开始时间</span><input id="edit-exam-start-time" type="time" value="${escapeAttr(exam.start_time || '')}"></label>
        <label><span>结束时间</span><input id="edit-exam-end-time" type="time" value="${escapeAttr(exam.end_time || '')}"></label>
        <label><span>考场</span><input id="edit-exam-location" value="${escapeAttr(exam.location || '')}" maxlength="80"></label>
        <label><span>座位号</span><input id="edit-exam-seat" value="${escapeAttr(exam.seat_number || '')}" maxlength="40"></label>
      </div>
      <label><span>考试要求 / 备注</span><textarea id="edit-exam-note" rows="3" maxlength="300">${escapeHtml(exam.note || '')}</textarea></label>
      <div class="overlay-actions"><button type="button" class="button-danger-text" data-delete-exam="${escapeAttr(exam.id)}">删除考试</button><button type="button" class="button-secondary" data-close-overlay>取消</button><button type="submit" class="button-primary">保存修改</button></div>
    </form>
  `, 'exam-edit-overlay');
}

async function saveExamEdit(form) {
  try {
    await api(`/api/v1/learning/exams/${encodeURIComponent(form.dataset.examId)}`, {
      method: 'PATCH',
      body: JSON.stringify({
        course_name: $('#edit-exam-course').value.trim(),
        exam_date: $('#edit-exam-date').value,
        start_time: $('#edit-exam-start-time').value,
        end_time: $('#edit-exam-end-time').value,
        location: $('#edit-exam-location').value.trim(),
        seat_number: $('#edit-exam-seat').value.trim(),
        note: $('#edit-exam-note').value.trim(),
      }),
    });
    await refreshLearningPlan();
    closeOverlay();
    toast('考试已更新。');
    render();
  } catch (error) {
    toast(error.message);
  }
}

async function deleteLearningExam(examId) {
  if (!window.confirm('删除这场考试？由它生成的待完成复习任务也会删除。')) return;
  try {
    await api(`/api/v1/learning/exams/${encodeURIComponent(examId)}`, { method: 'DELETE' });
    await refreshLearningPlan();
    closeOverlay();
    toast('考试已删除。');
    render();
  } catch (error) {
    toast(error.message);
  }
}

function openCalendarDayDetail(dateValue) {
  const date = String(dateValue || '').trim();
  if (!/^\d{4}-\d{2}-\d{2}$/.test(date)) return;
  const weekday = (new Date(`${date}T09:00:00`).getDay() + 6) % 7 + 1;
  const courses = [...visibleExampleCourses(), ...state.legacyCourses]
    .filter((course) => (
      courseMatchesDate(course, date)
      && courseSessions(course).some((session) => Number(session.weekday) === weekday)
    ))
    .filter((course, index, items) => (
      items.findIndex((item) => String(item.id || item.name) === String(course.id || course.name)) === index
    ));
  const tasks = [...state.legacyTasks, ...(state.user?.anonymous ? state.data.tasks : [])]
    .filter((task) => task.due_date === date || task.due === date);
  const exams = (state.legacyExamRoom?.exams || []).filter((exam) => exam.exam_date === date);
  const academic = state.academicEvents.filter((event) => (
    datesInRange(event.start_date, event.end_date).includes(date)
  ));
  const rows = [
    ...academic.map((item) => `
      <button type="button" class="calendar-day-detail-row is-note" data-academic-detail="${escapeAttr(item.id)}">
        <span>${item.start_time ? escapeHtml(item.start_time) : '全天'}</span>
        <strong>${escapeHtml(item.title)}</strong>
        <small>${escapeHtml(item.note || '日期备注')}</small>
      </button>`),
    ...courses.map((item) => `
      <button type="button" class="calendar-day-detail-row is-course" data-course-detail="${escapeAttr(item.id || item.name)}">
        <span>${courseSessions(item).filter((session) => Number(session.weekday) === weekday).map((session) => `${escapeHtml(session.start_time)}–${escapeHtml(session.end_time)}`).join(' / ')}</span>
        <strong>${escapeHtml(item.name)}</strong>
        <small>${escapeHtml(item.location || '地点待定')}</small>
      </button>`),
    ...tasks.map((item) => `
      <button type="button" class="calendar-day-detail-row is-task" ${item.__legacy ? `data-task-detail="${escapeAttr(item.id)}"` : `data-task-detail="${escapeAttr(item.id)}"`}>
        <span>${escapeHtml(item.status || 'pending')}</span>
        <strong>${escapeHtml(item.title)}</strong>
        <small>${escapeHtml(item.detail || '学习任务')}</small>
      </button>`),
    ...exams.map((item) => `
      <button type="button" class="calendar-day-detail-row is-exam" data-exam-detail="${escapeAttr(item.id)}">
        <span>${escapeHtml(item.start_time || '时间待定')}${item.end_time ? `–${escapeHtml(item.end_time)}` : ''}</span>
        <strong>${escapeHtml(item.course_name)}考试</strong>
        <small>${escapeHtml(item.location || '考场待定')} · ${escapeHtml(item.seat_number || '座位待公布')}</small>
      </button>`),
  ].join('');
  openOverlay(`
    <div class="overlay-head">
      <div><span class="tag">当天详情</span><h2>${escapeHtml(date)}</h2><p>双击日期块进入这里；课程、任务、考试和备注都可以打开详情继续编辑。</p></div>
      <button type="button" class="icon-close" data-close-overlay>${icon('close')}</button>
    </div>
    <div class="calendar-day-detail-list">
      ${rows || '<div class="calendar-day-detail-empty"><strong>这一天还没有安排</strong><p>可以从下方进入编辑，添加该日期的相关事项。</p></div>'}
    </div>
    <div class="overlay-actions"><button type="button" class="button-secondary" data-edit-calendar-day="${escapeAttr(date)}">编辑该日期相关事项</button><button type="button" class="button-primary" data-close-overlay>关闭</button></div>
  `, 'calendar-day-detail-overlay');
}

function openCalendarDayEditMenu(dateValue) {
  openOverlay(`
    <div class="overlay-head"><div><span class="tag">编辑日期</span><h2>${escapeHtml(dateValue)} 要添加什么？</h2><p>四类事项都使用手工表单，日期会自动带入；原有事项仍可在当天详情中打开编辑。</p></div><button type="button" class="icon-close" data-close-overlay>${icon('close')}</button></div>
    <div class="smart-add-grid calendar-day-edit-grid">
      <button type="button" data-calendar-day-edit-mode="course" data-calendar-date="${escapeAttr(dateValue)}"><span>课程</span><strong>课程名称、教师、地点、节次和上课周次</strong></button>
      <button type="button" data-calendar-day-edit-mode="task" data-calendar-date="${escapeAttr(dateValue)}"><span>作业任务</span><strong>任务内容、截止日期、优先级和预计用时</strong></button>
      <button type="button" data-calendar-day-edit-mode="exam" data-calendar-date="${escapeAttr(dateValue)}"><span>考试</span><strong>考试课程、开始结束时间、考场和座位号</strong></button>
      <button type="button" data-calendar-day-edit-mode="academic" data-calendar-date="${escapeAttr(dateValue)}"><span>日期备注 / 校历</span><strong>其他安排、假期、调休或当天提醒</strong></button>
    </div>
  `, 'calendar-day-edit-overlay');
}

function openCalendarDayTaskEditor(dateValue) {
  openOverlay(`
    <div class="overlay-head"><div><span class="tag">作业任务</span><h2>${escapeHtml(dateValue)} 添加任务</h2><p>保存后任务会出现在当天日历和今日任务中。</p></div><button type="button" class="icon-close" data-close-overlay>${icon('close')}</button></div>
    <form id="calendar-day-task-form" class="course-import-sheet calendar-day-form" data-date="${escapeAttr(dateValue)}">
      <label><span>任务名称</span><input id="calendar-day-task-title" maxlength="80" required placeholder="例如：完成数据结构实验报告"></label>
      <label><span>具体要求</span><textarea id="calendar-day-task-detail" rows="3" maxlength="1000"></textarea></label>
      <div class="course-draft-row">
        <label><span>开始日期</span><input id="calendar-day-task-start" type="date" value="${escapeAttr(dateValue)}"></label>
        <label><span>截止日期</span><input id="calendar-day-task-due" type="date" value="${escapeAttr(dateValue)}"></label>
        <label><span>预计用时</span><input id="calendar-day-task-duration" type="number" min="5" max="600" step="5" value="30"></label>
      </div>
      <label><span>优先级</span><select id="calendar-day-task-priority"><option value="high">高</option><option value="medium" selected>中</option><option value="low">低</option><option value="none">无</option></select></label>
      <div class="overlay-actions"><button type="button" class="button-secondary" data-close-overlay>取消</button><button type="submit" class="button-primary">保存任务</button></div>
    </form>
  `, 'calendar-day-task-overlay calendar-day-editor-overlay');
}

function openCalendarDayExamEditor(dateValue) {
  openOverlay(`
    <div class="overlay-head"><div><span class="tag">考试</span><h2>${escapeHtml(dateValue)} 添加考试</h2><p>保存后会同步到日历、考试倒计时和考试详情。</p></div><button type="button" class="icon-close" data-close-overlay>${icon('close')}</button></div>
    <form id="calendar-day-exam-form" class="course-import-sheet calendar-day-form" data-date="${escapeAttr(dateValue)}">
      <label><span>考试课程</span><input id="calendar-day-exam-course" maxlength="60" required></label>
      <div class="exam-time-fields">
        <label><span>考试日期</span><input id="calendar-day-exam-date" type="date" value="${escapeAttr(dateValue)}" required></label>
        <label><span>开始时间</span><input id="calendar-day-exam-start" type="time"></label>
        <label><span>结束时间</span><input id="calendar-day-exam-end" type="time"></label>
        <label><span>考场</span><input id="calendar-day-exam-location" maxlength="80"></label>
        <label><span>座位号</span><input id="calendar-day-exam-seat" maxlength="40"></label>
      </div>
      <label><span>考试要求 / 备注</span><textarea id="calendar-day-exam-note" rows="3" maxlength="300"></textarea></label>
      <div class="overlay-actions"><button type="button" class="button-secondary" data-close-overlay>取消</button><button type="submit" class="button-primary">保存考试</button></div>
    </form>
  `, 'calendar-day-exam-overlay calendar-day-editor-overlay');
}

async function saveCalendarDayTask(form) {
  try {
    await api('/api/v1/learning/tasks', {
      method: 'POST',
      body: JSON.stringify({
        tasks: [{
          title: $('#calendar-day-task-title').value.trim(),
          detail: $('#calendar-day-task-detail').value.trim(),
          duration_min: Number($('#calendar-day-task-duration').value) || 30,
          priority: $('#calendar-day-task-priority').value,
          start_date: $('#calendar-day-task-start').value || form.dataset.date,
          due_date: $('#calendar-day-task-due').value || form.dataset.date,
        }],
      }),
    });
    await refreshLearningPlan();
    closeOverlay();
    toast('任务已添加到该日期。');
    render();
  } catch (error) {
    toast(error.message);
  }
}

async function saveCalendarDayExam(form) {
  const startTime = $('#calendar-day-exam-start').value;
  const endTime = $('#calendar-day-exam-end').value;
  if (startTime && endTime && endTime <= startTime) {
    toast('考试结束时间必须晚于开始时间。');
    return;
  }
  try {
    await api('/api/v1/learning/exams', {
      method: 'POST',
      body: JSON.stringify({
        course_name: $('#calendar-day-exam-course').value.trim(),
        exam_date: $('#calendar-day-exam-date').value || form.dataset.date,
        start_time: startTime,
        end_time: endTime,
        location: $('#calendar-day-exam-location').value.trim(),
        seat_number: $('#calendar-day-exam-seat').value.trim(),
        note: $('#calendar-day-exam-note').value.trim(),
      }),
    });
    await refreshLearningPlan();
    closeOverlay();
    toast('考试已添加到该日期。');
    render();
  } catch (error) {
    toast(error.message);
  }
}

function openAcademicNoteEditor(dateValue = localDateString()) {
  openOverlay(`
    <div class="overlay-head"><div><span class="tag">日期备注</span><h2>在这天补一条安排</h2><p>备注会立即出现在月视图和日期下方，可再次点击编辑或删除。</p></div><button type="button" class="icon-close" data-close-overlay>${icon('close')}</button></div>
    <form id="academic-note-create-form" class="course-import-sheet calendar-day-form">
      <label><span>备注 / 事项</span><input id="academic-note-title" maxlength="120" required value="其他安排"></label>
      <div class="course-draft-row">
        <label><span>日期</span><input id="academic-note-date" type="date" value="${escapeAttr(dateValue)}" required></label>
        <label><span>开始时间（可选）</span><input id="academic-note-start-time" type="time"></label>
        <label><span>结束时间（可选）</span><input id="academic-note-end-time" type="time"></label>
      </div>
      <label><span>详细说明（可选）</span><textarea id="academic-note-detail" rows="3" maxlength="500"></textarea></label>
      <div class="overlay-actions"><button type="button" class="button-secondary" data-close-overlay>取消</button><button type="submit" class="button-primary">保存备注</button></div>
    </form>
  `, 'academic-note-overlay calendar-day-editor-overlay');
}

async function saveAcademicNote(form) {
  const dateValue = $('#academic-note-date')?.value || localDateString();
  const startTime = $('#academic-note-start-time')?.value || '';
  const endTime = $('#academic-note-end-time')?.value || '';
  if (startTime && endTime && endTime <= startTime) {
    toast('结束时间必须晚于开始时间。');
    return;
  }
  try {
    await api('/api/v1/learning/academic-calendar', {
      method: 'POST',
      body: JSON.stringify({
        items: [{
          title: $('#academic-note-title')?.value.trim() || '其他安排',
          start_date: dateValue,
          end_date: dateValue,
          start_time: startTime,
          end_time: endTime,
          kind: 'event',
          note: $('#academic-note-detail')?.value.trim() || '',
          source: 'manual-note',
        }],
      }),
    });
    await refreshLearningPlan();
    closeOverlay();
    toast('日期备注已保存。');
    render();
  } catch (error) {
    toast(error.message);
  }
}

function openAcademicEventDetail(eventId) {
  const event = state.academicEvents.find((item) => item.id === eventId);
  if (!event) return;
  openOverlay(`
    <div class="overlay-head"><div><span class="tag">${escapeHtml(academicKindLabels[event.kind] || '校历事项')}</span><h2>${escapeHtml(event.title)}</h2><p>${escapeHtml(event.start_date)}${event.end_date !== event.start_date ? ` → ${escapeHtml(event.end_date)}` : ''}</p></div><button type="button" class="icon-close" data-close-overlay>${icon('close')}</button></div>
    <div class="course-detail-sheet">
      <section><span>日期范围</span><p>${escapeHtml(event.start_date)} 至 ${escapeHtml(event.end_date)}</p></section>
      <section><span>类型</span><p>${escapeHtml(academicKindLabels[event.kind] || '校历事项')}</p></section>
      <section><span>备注</span><p>${escapeHtml(event.note || '还没有填写备注。')}</p></section>
    </div>
    <div class="overlay-actions course-detail-actions">
      <button type="button" class="button-danger-text" data-delete-academic="${escapeAttr(event.id)}">删除</button>
      <button type="button" class="button-secondary" data-edit-academic="${escapeAttr(event.id)}">编辑</button>
      <button type="button" class="button-primary" data-close-overlay>关闭</button>
    </div>
  `, 'academic-detail-overlay');
}

function openAcademicEventEditor(eventId) {
  const event = state.academicEvents.find((item) => item.id === eventId);
  if (!event) return;
  openOverlay(`
    <div class="overlay-head"><div><span class="tag">${escapeHtml(academicKindLabels[event.kind] || '校历事项')}</span><h2>编辑校历</h2><p>修改后会立即同步到月视图和周视图。</p></div><button type="button" class="icon-close" data-close-overlay>${icon('close')}</button></div>
    <form id="academic-event-edit-form" class="course-import-sheet" data-event-id="${escapeAttr(event.id)}">
      <label><span>事项</span><input id="academic-edit-title" value="${escapeAttr(event.title)}" maxlength="120"></label>
      <div class="course-draft-row"><label><span>开始日期</span><input id="academic-edit-start" type="date" value="${escapeAttr(event.start_date)}"></label><label><span>结束日期</span><input id="academic-edit-end" type="date" value="${escapeAttr(event.end_date)}"></label><label><span>开始时间</span><input id="academic-edit-start-time" type="time" value="${escapeAttr(event.start_time || '')}"></label><label><span>结束时间</span><input id="academic-edit-end-time" type="time" value="${escapeAttr(event.end_time || '')}"></label><label><span>类型</span><select id="academic-edit-kind">${Object.entries(academicKindLabels).map(([value,label]) => `<option value="${value}" ${event.kind===value?'selected':''}>${label}</option>`).join('')}</select></label></div>
      <label><span>备注</span><textarea id="academic-edit-note" rows="3" maxlength="500">${escapeHtml(event.note || '')}</textarea></label>
      <div class="overlay-actions"><button type="button" class="button-danger-text" data-delete-academic="${escapeAttr(event.id)}">删除事项</button><button type="button" class="button-secondary" data-close-overlay>取消</button><button type="submit" class="button-primary">保存修改</button></div>
    </form>
  `, 'academic-edit-overlay');
}

async function saveAcademicEvent(form) {
  try {
    await api(`/api/v1/learning/academic-calendar/${encodeURIComponent(form.dataset.eventId)}`, {
      method: 'PATCH',
      body: JSON.stringify({
        title: $('#academic-edit-title').value.trim(),
        start_date: $('#academic-edit-start').value,
        end_date: $('#academic-edit-end').value,
        start_time: $('#academic-edit-start-time').value,
        end_time: $('#academic-edit-end-time').value,
        kind: $('#academic-edit-kind').value,
        note: $('#academic-edit-note').value.trim(),
      }),
    });
    await refreshLearningPlan();
    closeOverlay();
    toast('校历事项已更新。');
    render();
  } catch (error) {
    toast(error.message);
  }
}

async function deleteAcademicEvent(eventId) {
  if (!window.confirm('删除这条校历事项？')) return;
  try {
    await api(`/api/v1/learning/academic-calendar/${encodeURIComponent(eventId)}`, { method: 'DELETE' });
    await refreshLearningPlan();
    closeOverlay();
    toast('校历事项已删除。');
    render();
  } catch (error) {
    toast(error.message);
  }
}

function openSmartAddHub() {
  openOverlay(`
    <div class="overlay-head"><div><span class="tag">添加与导入</span><h2>这次要添加什么？</h2><p>四种类型都支持手工填写、图片识别、文字分析和语音输入。</p></div><button type="button" class="icon-close" data-close-overlay>${icon('close')}</button></div>
    <div class="smart-add-grid">
      <button type="button" data-smart-add-mode="course"><span>课程</span><strong>名称、老师、多个时段、周次和地点</strong></button>
      <button type="button" data-smart-add-mode="task"><span>作业任务</span><strong>截止日期、耗时和具体动作</strong></button>
      <button type="button" data-smart-add-mode="exam"><span>考试</span><strong>考试日期、时间、考场和要求</strong></button>
      <button type="button" data-smart-add-mode="academic"><span>校历</span><strong>开学、假期、调休和考试周</strong></button>
    </div>
  `, 'smart-add-overlay');
}

function openExamImporter() {
  state.examImportDrafts = [];
  state.examImportImage = '';
  openOverlay(`
    <div class="overlay-head"><div><span class="tag">考试添加</span><h2>从考试通知生成考试安排</h2><p>可以上传教务通知截图，也可以直接粘贴考试安排或语音描述。</p></div><button type="button" class="icon-close" data-close-overlay>${icon('close')}</button></div>
    <div class="course-import-sheet">
      ${smartInputWorkbench({
        kind: 'exam',
        textId: 'exam-extract-text',
        textPlaceholder: '例如：高等数学期末考试，2026年12月20日9:00-11:00，博学楼A201，座位号18，闭卷，可带计算器',
        imageInputId: 'exam-import-image',
      })}
      <label class="check-line"><input id="exam-use-model" type="checkbox" checked> 使用当前模型理解图片和文字</label>
      <div id="exam-extract-status" class="course-extract-status"></div>
      <div class="overlay-actions"><button type="button" class="button-secondary" data-close-overlay>取消</button><button type="button" class="button-primary" data-extract-exams>提取考试</button></div>
    </div>
    <div id="exam-import-preview"></div>
  `, 'exam-import-overlay');
}

function renderExamImportPreview(result = {}) {
  const target = $('#exam-import-preview');
  if (!target) return;
  if (!state.examImportDrafts.length) {
    target.innerHTML = '<p class="empty-row">还没有考试草稿。</p>';
    return;
  }
  target.innerHTML = `
    <div class="parsed-task-summary"><strong>提取到 ${state.examImportDrafts.length} 场考试</strong><span>${result.mode === 'model' ? 'AI 已识别考试通知' : '本地规则提取'}。请检查日期、时间和考场。</span>${result.warning ? `<small>${escapeHtml(result.warning)}</small>` : ''}</div>
    <div class="course-draft-list">${state.examImportDrafts.map((exam, index) => `
      <article class="course-draft" data-exam-draft="${index}">
        <label class="course-draft-select"><input type="checkbox" checked data-exam-check><span>导入</span></label>
        <div class="course-draft-fields">
          <label><span>课程</span><input data-exam-field="course_name" value="${escapeAttr(exam.course_name)}" maxlength="60"></label>
          <div class="exam-time-fields"><label><span>日期</span><input data-exam-field="exam_date" type="date" value="${escapeAttr(exam.exam_date)}"></label><label><span>开始时间</span><input data-exam-field="start_time" type="time" value="${escapeAttr(exam.start_time || '')}"></label><label><span>结束时间</span><input data-exam-field="end_time" type="time" value="${escapeAttr(exam.end_time || '')}"></label><label><span>地点</span><input data-exam-field="location" value="${escapeAttr(exam.location || '')}" maxlength="80"></label><label><span>座位号</span><input data-exam-field="seat_number" value="${escapeAttr(exam.seat_number || '')}" maxlength="40"></label></div>
          <label><span>考试要求 / 备注</span><textarea data-exam-field="note" rows="2" maxlength="300">${escapeHtml(exam.note || '')}</textarea></label>
        </div>
      </article>`).join('')}</div>
    <div class="overlay-actions"><button type="button" class="button-secondary" data-close-overlay>取消</button><button type="button" class="button-primary" data-import-exams>导入选中考试</button></div>`;
}

async function extractExamDrafts() {
  const text = $('#exam-extract-text')?.value.trim() || '';
  if (!text && !state.examImportImage) {
    toast('先上传考试通知或输入考试安排。');
    return;
  }
  const button = $('[data-extract-exams]');
  if (button) {
    button.disabled = true;
    button.textContent = '正在分析考试通知…';
  }
  try {
    const result = await api('/api/v1/learning/exams/extract', {
      method: 'POST',
      body: JSON.stringify({
        text,
        image_base64: state.examImportImage,
        use_model: Boolean($('#exam-use-model')?.checked),
      }),
    });
    state.examImportDrafts = result.items || [];
    renderExamImportPreview(result);
  } catch (error) {
    toast(error.message);
  } finally {
    if (button) {
      button.disabled = false;
      button.textContent = '重新提取';
    }
  }
}

async function importExamDrafts() {
  const drafts = $$('[data-exam-draft]')
    .filter((row) => row.querySelector('[data-exam-check]')?.checked)
    .map((row) => {
      const value = (field) => row.querySelector(`[data-exam-field="${field}"]`)?.value.trim() || '';
      return {
        course_name: value('course_name'),
        exam_date: value('exam_date'),
        start_time: value('start_time'),
        end_time: value('end_time'),
        location: value('location'),
        seat_number: value('seat_number'),
        note: value('note'),
      };
    })
    .filter((item) => item.course_name && item.exam_date);
  if (!drafts.length) {
    toast('至少选择一场有效考试。');
    return;
  }
  try {
    for (const exam of drafts) {
      await api('/api/v1/learning/exams', {
        method: 'POST',
        body: JSON.stringify(exam),
      });
    }
    await refreshLearningPlan();
    closeOverlay();
    toast(`已导入 ${drafts.length} 场考试。`);
    render();
  } catch (error) {
    toast(error.message);
  }
}

function openCourseDetail(courseId) {
  const storedCourse = state.legacyCourses.find((item) => String(item.id) === String(courseId));
  const exampleCourse = state.data.courses.find((item) => String(item.id || item.name) === String(courseId));
  const course = storedCourse || exampleCourse;
  if (!course) return;
  const isExample = !storedCourse;
  const sessions = courseSessions(course);
  const weeks = courseWeekNumbers(course);
  openOverlay(`
    <div class="overlay-head"><div><span class="tag">${isExample ? '示例课程' : '课程详情'}</span><h2>${escapeHtml(course.name)}</h2><p>${escapeHtml(course.teacher || '教师待定')} · ${course.credits ? `${course.credits} 学分` : '学分未填写'}</p></div><button type="button" class="icon-close" data-close-overlay>${icon('close')}</button></div>
    <div class="course-detail-sheet">
      <section><span>上课时段</span>${sessions.map((session) => `<p>周${'一二三四五六日'[Number(session.weekday || 1) - 1]} ${escapeHtml(session.start_time)}–${escapeHtml(session.end_time)} · ${escapeHtml(session.location || course.location || '地点待定')}</p>`).join('')}</section>
      <section><span>周次</span><p>${weeks.length === calendarWeekCount() ? '每周' : weeks.join('、')} · ${course.week_parity === 'odd' ? '单周' : course.week_parity === 'even' ? '双周' : '正常周次'}</p></section>
      <section><span>课堂提醒</span><p>${escapeHtml(course.note || '还没有记录老师习惯或课堂提醒。')}</p></section>
      <section><span>作业 / 考核</span><p>${escapeHtml(course.assignment || '暂无作业记录')}</p></section>
    </div>
    <div class="overlay-actions course-detail-actions">
      <button type="button" class="button-danger-text" data-delete-course="${escapeAttr(course.id)}">删除</button>
      <button type="button" class="button-secondary" data-duplicate-course="${escapeAttr(course.id)}">复制课程</button>
      <button type="button" class="button-secondary" data-edit-course="${escapeAttr(course.id)}">编辑</button>
      <button type="button" class="button-primary" data-close-overlay>关闭</button>
    </div>
  `, 'course-detail-overlay');
}

function defaultCourseSession() {
  return {
    weekday: 1,
    mode: 'period',
    period_start: 1,
    period_end: 2,
    start_time: '08:00',
    end_time: '09:40',
    location: '',
  };
}

function renderCourseSessionEditor() {
  return state.courseEditSessions.map((session, index) => {
    const startPeriod = Number(session.period_start) || 1;
    const endPeriod = Number(session.period_end) || startPeriod;
    return `<article class="course-session-row" data-course-session="${index}">
      <header><strong>时段 ${index + 1}</strong><button type="button" class="button-text" data-remove-course-session="${index}">删除时段</button></header>
      <div class="course-session-fields">
        <label><span>星期</span><select data-session-field="weekday">${['一','二','三','四','五','六','日'].map((day, dayIndex) => `<option value="${dayIndex+1}" ${Number(session.weekday)===dayIndex+1?'selected':''}>周${day}</option>`).join('')}</select></label>
        <label><span>时间方式</span><select data-session-field="mode"><option value="period" ${session.mode!=='custom'?'selected':''}>按节次</option><option value="custom" ${session.mode==='custom'?'selected':''}>自定义时间</option></select></label>
        ${session.mode === 'custom'
          ? `<label><span>开始</span><input data-session-field="start_time" type="time" value="${escapeAttr(session.start_time)}"></label><label><span>结束</span><input data-session-field="end_time" type="time" value="${escapeAttr(session.end_time)}"></label>`
          : `<label><span>开始节次</span><select data-session-field="period_start">${Array.from({length:10},(_,i)=>i+1).map((value)=>`<option value="${value}" ${startPeriod===value?'selected':''}>第 ${value} 节</option>`).join('')}</select></label><label><span>结束节次</span><select data-session-field="period_end">${Array.from({length:10},(_,i)=>i+1).map((value)=>`<option value="${value}" ${endPeriod===value?'selected':''}>第 ${value} 节</option>`).join('')}</select></label>`}
        <label class="course-session-location"><span>地点</span><input data-session-field="location" value="${escapeAttr(session.location || '')}" maxlength="80"></label>
      </div>
    </article>`;
  }).join('');
}

function renderCourseWeekEditor() {
  const count = calendarWeekCount();
  return `<div class="course-week-grid">${Array.from({length:count},(_,index)=>index+1).map((week)=>`<label class="${state.courseEditWeeks.includes(week)?'is-active':''}"><input type="checkbox" data-course-week="${week}" ${state.courseEditWeeks.includes(week)?'checked':''}><span>${week}</span></label>`).join('')}</div>`;
}

function openCourseEditor(courseId = '', defaultDate = '') {
  const storedCourse = courseId
    ? state.legacyCourses.find((item) => String(item.id) === String(courseId))
    : null;
  const exampleCourse = courseId
    ? state.data.courses.find((item) => String(item.id || item.name) === String(courseId))
    : null;
  const course = storedCourse || exampleCourse;
  if (courseId && !course) {
    toast('找不到这门课程，可能已经被删除。');
    return;
  }
  const exampleCourseId = exampleCourse ? String(exampleCourse.id) : '';
  const defaultWeekday = defaultDate
    ? (new Date(`${defaultDate}T09:00:00`).getDay() + 6) % 7 + 1
    : 1;
  state.courseEditSessions = course
    ? courseSessions(course).map((session) => ({...session, mode: session.period_start ? 'period' : 'custom'}))
    : [{ ...defaultCourseSession(), weekday: defaultWeekday }];
  state.courseEditWeeks = course ? courseWeekNumbers(course) : Array.from({length:calendarWeekCount()},(_,index)=>index+1);
  openOverlay(`
    <div class="overlay-head"><div><span class="tag">${course ? '编辑课程' : '新增课程'}</span><h2>${escapeHtml(course?.name || '新建一门课')}</h2><p>可设置多个上课时段、周次、节次或自定义时间。周数由学期起止日期自动计算。</p></div><button type="button" class="icon-close" data-close-overlay>${icon('close')}</button></div>
    <form id="course-edit-form" class="course-import-sheet ${defaultDate ? 'calendar-day-form calendar-course-day-form' : ''}" data-course-id="${escapeAttr(storedCourse?.id || '')}" data-example-course-id="${escapeAttr(exampleCourseId)}">
      <div class="course-editor-top"><label><span>课程名</span><input id="edit-course-name" value="${escapeAttr(course?.name || '')}" maxlength="60" required></label><label><span>课程编号（可选）</span><input id="edit-course-code" value="${escapeAttr(course?.course_code || '')}" maxlength="40"></label><label><span>教学班（可选）</span><input id="edit-course-class" value="${escapeAttr(course?.teaching_class || '')}" maxlength="40"></label><label><span>课程颜色</span><input id="edit-course-color" type="color" value="${escapeAttr(course?.color || '#2f6f78')}"></label><label><span>学分（可选）</span><input id="edit-course-credits" type="number" min="0" max="20" step="0.5" value="${course?.credits ?? ''}"></label></div>
      <div class="course-editor-top"><label><span>教师</span><input id="edit-course-teacher" value="${escapeAttr(course?.teacher || '')}" maxlength="40"></label><label><span>作业 / 考核</span><input id="edit-course-assignment" value="${escapeAttr(course?.assignment || '')}" maxlength="200"></label></div>
      <label><span>课堂提醒</span><textarea id="edit-course-note" rows="3" maxlength="400">${escapeHtml(course?.note || '')}</textarea></label>
      <section class="course-session-section"><div class="panel-heading"><div><h3>上课时段</h3><p>一门课可以有多个星期和时段。</p></div><button type="button" class="button-secondary" data-add-course-session>增加时段</button></div><div id="course-session-editor">${renderCourseSessionEditor()}</div></section>
      <section class="course-week-section"><div class="panel-heading"><div><h3>上课周次 · 共 ${calendarWeekCount()} 周</h3><p>单周、双周只是快捷选择，之后仍可自由修改。</p></div><div class="course-week-actions"><button type="button" class="button-text" data-week-preset="all">全选</button><button type="button" class="button-text" data-week-preset="odd">单周</button><button type="button" class="button-text" data-week-preset="even">双周</button></div></div><div id="course-week-editor">${renderCourseWeekEditor()}</div></section>
      <div class="overlay-actions"><button type="button" class="button-secondary" data-close-overlay>取消</button><button type="submit" class="button-primary">保存课程</button></div>
    </form>
  `, defaultDate ? 'course-edit-overlay calendar-day-editor-overlay' : 'course-edit-overlay');
}

function collectCourseSessionsFromForm() {
  return $$('[data-course-session]').map((row) => {
    const session = {};
    row.querySelectorAll('[data-session-field]').forEach((field) => {
      session[field.dataset.sessionField] = field.value;
    });
    session.weekday = Number(session.weekday) || 1;
    if (session.mode === 'period') {
      const start = Number(session.period_start) || 1;
      const end = Math.max(start, Number(session.period_end) || start);
      const periods = state.calendarSettings.period_times?.length ? state.calendarSettings.period_times : DEFAULT_PERIOD_TIMES;
      session.period_start = start;
      session.period_end = end;
      session.start_time = periods[start - 1]?.start || '08:00';
      session.end_time = periods[end - 1]?.end || session.start_time;
    } else {
      session.period_start = null;
      session.period_end = null;
    }
    return session;
  });
}

async function saveCourseEdit(form) {
  const sessions = collectCourseSessionsFromForm();
  if (!sessions.length) {
    toast('至少保留一个上课时段。');
    return;
  }
  const payload = {
    name: $('#edit-course-name').value.trim(),
    teacher: $('#edit-course-teacher').value.trim(),
    course_code: $('#edit-course-code').value.trim(),
    teaching_class: $('#edit-course-class').value.trim(),
    color: $('#edit-course-color').value,
    credits: $('#edit-course-credits').value ? Number($('#edit-course-credits').value) : null,
    assignment: $('#edit-course-assignment').value.trim(),
    note: $('#edit-course-note').value.trim(),
    sessions,
    week_numbers: $$('[data-course-week]:checked').map((input) => Number(input.dataset.courseWeek)),
  };
  try {
    const courseId = form.dataset.courseId;
    const exampleCourseId = form.dataset.exampleCourseId;
    if (courseId) {
      await api(`/api/v1/learning/courses/${encodeURIComponent(courseId)}`, { method: 'PATCH', body: JSON.stringify(payload) });
    } else {
      await api('/api/v1/learning/courses', { method: 'POST', body: JSON.stringify(payload) });
    }
    if (exampleCourseId) {
      state.hiddenExampleCourses.add(exampleCourseId);
      await persistWorkspacePreferences();
    }
    await refreshLearningPlan();
    closeOverlay();
    toast(courseId ? '课程已更新。' : '课程已创建。');
    render();
  } catch (error) {
    toast(error.message);
  }
}

async function deleteCourse(courseId) {
  if (!window.confirm('删除这门课程？')) return;
  const storedCourse = state.legacyCourses.find((item) => String(item.id) === String(courseId));
  const exampleCourse = state.data.courses.find((item) => String(item.id) === String(courseId));
  if (!storedCourse && exampleCourse) {
    state.hiddenExampleCourses.add(String(courseId));
    await persistWorkspacePreferences();
    closeOverlay();
    toast('示例课程已删除。');
    render();
    return;
  }
  try {
    await api(`/api/v1/learning/courses/${encodeURIComponent(courseId)}`, { method: 'DELETE' });
    await refreshLearningPlan();
    closeOverlay();
    toast('课程已删除。');
    render();
  } catch (error) {
    toast(error.message);
  }
}

async function duplicateCourse(courseId) {
  const course = state.legacyCourses.find((item) => String(item.id) === String(courseId))
    || state.data.courses.find((item) => String(item.id) === String(courseId));
  if (!course) return;
  try {
    await api('/api/v1/learning/courses', {
      method: 'POST',
      body: JSON.stringify({
        name: `${course.name} 副本`,
        teacher: course.teacher,
        color: course.color,
        credits: course.credits,
        assignment: course.assignment,
        note: course.note,
        sessions: courseSessions(course),
        week_numbers: courseWeekNumbers(course),
      }),
    });
    await refreshLearningPlan();
    closeOverlay();
    toast('课程已复制。');
    render();
  } catch (error) {
    toast(error.message);
  }
}

function openCourseImporter() {
  state.courseImportDrafts = [];
  state.courseImportImage = '';
  openOverlay(`
    <div class="overlay-head">
      <div>
        <span class="tag">智能课表</span>
        <h2>把截图或一段话变成课表</h2>
        <p>AI 会区分课程、时间和“老师爱点名、可选、课堂小测”等提醒；导入前可以逐门修改。</p>
      </div>
      <button type="button" class="icon-close" data-close-overlay aria-label="关闭">${icon('close')}</button>
    </div>
    <div class="course-import-sheet">
      ${smartInputWorkbench({
        kind: 'course',
        textId: 'course-extract-text',
        textPlaceholder: '例如：周一一早八点上《数据结构》，在计算机楼302，老师爱点名；第二节接着上《离散数学》，同一个楼换到205……',
        imageInputId: 'course-import-image',
      })}
      <label class="check-line"><input id="course-extract-use-model" type="checkbox" checked> 使用当前模型理解口述和截图（关闭时仅做本地文字拆解）</label>
      <div id="course-extract-status" class="course-extract-status"></div>
      <div class="overlay-actions">
        <button type="button" class="button-secondary" data-open-course-editor>手工新建课程</button>
        <button type="button" class="button-secondary" data-close-overlay>取消</button>
        <button type="button" class="button-primary" data-extract-courses>智能提取课程</button>
      </div>
    </div>
    <div id="course-import-preview"></div>
  `, 'course-import-overlay');
}

function activeCoursePeriods() {
  return state.calendarSettings.period_times?.length
    ? state.calendarSettings.period_times
    : DEFAULT_PERIOD_TIMES;
}

function normaliseCourseImportDraft(course) {
  const periods = activeCoursePeriods();
  let periodStart = Number(course.period_start) || null;
  let periodEnd = Number(course.period_end) || null;
  if (!periodStart) {
    const match = periods.findIndex((period) => period.start === course.start_time);
    if (match >= 0) periodStart = match + 1;
  }
  if (!periodEnd && periodStart) {
    const match = periods.findIndex((period) => period.end === course.end_time);
    periodEnd = match >= 0 ? match + 1 : periodStart;
  }
  if (periodStart) {
    periodStart = Math.max(1, Math.min(periods.length, periodStart));
    periodEnd = Math.max(periodStart, Math.min(periods.length, periodEnd || periodStart));
  }
  return {
    ...course,
    period_start: periodStart,
    period_end: periodEnd,
    time_mode: periodStart ? 'period' : 'custom',
  };
}

function periodRangeLabel(startPeriod, endPeriod) {
  const periods = activeCoursePeriods();
  const start = periods[Math.max(0, startPeriod - 1)]?.start || '08:00';
  const end = periods[Math.max(0, endPeriod - 1)]?.end || start;
  return `${start}–${end}`;
}

function syncCourseImportDraftTime(row) {
  if (!row) return;
  const mode = row.querySelector('[data-course-field="time_mode"]')?.value || 'period';
  const periods = activeCoursePeriods();
  const periodFields = row.querySelector('[data-course-period-fields]');
  const customFields = row.querySelector('[data-course-custom-time-fields]');
  const preview = row.querySelector('[data-course-time-preview]');
  const startPeriodField = row.querySelector('[data-course-field="period_start"]');
  const endPeriodField = row.querySelector('[data-course-field="period_end"]');
  let startPeriod = Number(startPeriodField?.value) || 1;
  let endPeriod = Math.max(startPeriod, Number(endPeriodField?.value) || startPeriod);
  if (endPeriodField) endPeriodField.value = String(endPeriod);
  periodFields?.classList.toggle('is-hidden', mode === 'custom');
  customFields?.classList.toggle('is-hidden', mode !== 'custom');
  const startInput = row.querySelector('[data-course-field="start_time"]');
  const endInput = row.querySelector('[data-course-field="end_time"]');
  if (mode === 'period') {
    const start = periods[startPeriod - 1]?.start || '08:00';
    const end = periods[endPeriod - 1]?.end || start;
    if (startInput) startInput.value = start;
    if (endInput) endInput.value = end;
    if (preview) preview.textContent = `按你的节次设置：第 ${startPeriod}–${endPeriod} 节 = ${start}–${end}`;
  } else {
    const start = startInput?.value || '08:00';
    const end = endInput?.value || '09:40';
    if (preview) preview.textContent = `自定义时间：${start}–${end}`;
  }
}

function renderCourseImportPreview(result = {}) {
  const target = $('#course-import-preview');
  if (!target) return;
  if (!state.courseImportDrafts.length) {
    target.innerHTML = '<p class="empty-row">还没有课程草稿。</p>';
    return;
  }
  target.innerHTML = `
    <div class="parsed-task-summary">
      <strong>提取到 ${state.courseImportDrafts.length} 门课程</strong>
      <span>${result.mode === 'model' ? '已使用当前模型理解课表' : '使用本地规则提取'}。请检查时间、地点和备注后再导入。</span>
      ${result.warning ? `<small>${escapeHtml(result.warning)}</small>` : ''}
    </div>
    <div class="course-draft-list">
      ${state.courseImportDrafts.map((course, index) => {
        const periods = activeCoursePeriods();
        const periodStart = Number(course.period_start) || 1;
        const periodEnd = Math.max(periodStart, Number(course.period_end) || periodStart);
        const periodOptions = (selected) => periods.map((period, periodIndex) => `<option value="${periodIndex + 1}" ${periodIndex + 1 === selected ? 'selected' : ''}>第 ${periodIndex + 1} 节</option>`).join('');
        const mode = course.time_mode === 'custom' ? 'custom' : 'period';
        return `
        <article class="course-draft" data-course-draft="${index}">
          <label class="course-draft-select"><input type="checkbox" checked data-course-draft-check><span>导入</span></label>
          <div class="course-draft-fields">
            <label><span>课程名</span><input data-course-field="name" value="${escapeAttr(course.name)}" maxlength="60"></label>
            <label><span>课程编号（可选）</span><input data-course-field="course_code" value="${escapeAttr(course.course_code || '')}" maxlength="40"></label>
            <label><span>教学班（可选）</span><input data-course-field="teaching_class" value="${escapeAttr(course.teaching_class || '')}" maxlength="40"></label>
            <label><span>教师</span><input data-course-field="teacher" value="${escapeAttr(course.teacher || '')}" maxlength="40"></label>
            <div class="course-draft-schedule-row">
              <label><span>星期</span><select data-course-field="weekday">${['一','二','三','四','五','六','日'].map((day, dayIndex) => `<option value="${dayIndex + 1}" ${Number(course.weekday) === dayIndex + 1 ? 'selected' : ''}>周${day}</option>`).join('')}</select></label>
              <label><span>时间方式</span><select data-course-field="time_mode"><option value="period" ${mode === 'period' ? 'selected' : ''}>按节次</option><option value="custom" ${mode === 'custom' ? 'selected' : ''}>自定义时间</option></select></label>
              <div class="course-period-fields ${mode === 'custom' ? 'is-hidden' : ''}" data-course-period-fields>
                <label><span>开始节次</span><select data-course-field="period_start">${periodOptions(periodStart)}</select></label>
                <label><span>结束节次</span><select data-course-field="period_end">${periodOptions(periodEnd)}</select></label>
              </div>
              <div class="course-custom-time-fields ${mode === 'period' ? 'is-hidden' : ''}" data-course-custom-time-fields>
                <label><span>开始时间</span><input data-course-field="start_time" type="time" value="${escapeAttr(course.start_time || '08:00')}"></label>
                <label><span>结束时间</span><input data-course-field="end_time" type="time" value="${escapeAttr(course.end_time || '09:40')}"></label>
              </div>
              <label><span>地点</span><input data-course-field="location" value="${escapeAttr(course.location || '')}" maxlength="80"></label>
            </div>
            <small class="course-time-preview" data-course-time-preview>${mode === 'period' ? `按你的节次设置：${periodRangeLabel(periodStart, periodEnd)}` : `自定义：${escapeHtml(course.start_time || '08:00')}–${escapeHtml(course.end_time || '09:40')}`}</small>
            <label><span>老师 / 课堂提醒</span><textarea data-course-field="note" rows="2" maxlength="400">${escapeHtml(course.note || '')}</textarea></label>
            <label><span>作业 / 考核</span><input data-course-field="assignment" value="${escapeAttr(course.assignment || '')}" maxlength="200"></label>
          </div>
        </article>`;
      }).join('')}
    </div>
    <div class="overlay-actions">
      <button type="button" class="button-secondary" data-close-overlay>取消</button>
      <button type="button" class="button-primary" data-import-course-drafts>导入选中课程</button>
    </div>`;
}

async function extractCourseDrafts() {
  if (state.courseImportBusy) return;
  const text = $('#course-extract-text')?.value.trim() || '';
  if (!text && !state.courseImportImage) {
    toast('先粘贴一段课表，或上传一张课表截图。');
    return;
  }
  state.courseImportBusy = true;
  const status = $('#course-extract-status');
  const button = $('[data-extract-courses]');
  if (button) {
    button.disabled = true;
    button.textContent = '正在理解课表…';
  }
  if (status) status.innerHTML = '<span class="inline-loader"></span> 正在识别课程、时间和课堂提醒';
  try {
    const result = await api('/api/v1/learning/courses/extract', {
      method: 'POST',
      body: JSON.stringify({
        text,
        image_base64: state.courseImportImage,
        use_model: Boolean($('#course-extract-use-model')?.checked),
      }),
    });
    state.courseImportDrafts = (result.items || []).map(normaliseCourseImportDraft);
    if (status) status.innerHTML = `识别完成：${state.courseImportDrafts.length} 门课程。请校对后导入。`;
    renderCourseImportPreview(result);
  } catch (error) {
    if (status) status.innerHTML = `<span class="is-error">${escapeHtml(error.message)}</span>`;
    toast(error.message);
  } finally {
    state.courseImportBusy = false;
    if (button) {
      button.disabled = false;
      button.textContent = '重新提取';
    }
  }
}

async function importCourseDrafts() {
  const rows = $$('[data-course-draft]').filter((row) => row.querySelector('[data-course-draft-check]')?.checked);
  const drafts = rows.map((row) => {
    const read = (field) => row.querySelector(`[data-course-field="${field}"]`)?.value.trim() || '';
    const mode = read('time_mode') || 'period';
    const periods = activeCoursePeriods();
    const periodStart = Number(read('period_start')) || 1;
    const periodEnd = Math.max(periodStart, Number(read('period_end')) || periodStart);
    const startTime = mode === 'period'
      ? periods[periodStart - 1]?.start || '08:00'
      : read('start_time') || '08:00';
    const endTime = mode === 'period'
      ? periods[periodEnd - 1]?.end || startTime
      : read('end_time') || '09:40';
    return {
      name: read('name'),
      course_code: read('course_code'),
      teaching_class: read('teaching_class'),
      weekday: Number(read('weekday')) || 1,
      start_time: startTime,
      end_time: endTime,
      period_start: mode === 'period' ? periodStart : null,
      period_end: mode === 'period' ? periodEnd : null,
      location: read('location'),
      teacher: read('teacher'),
      weeks: '',
      week_parity: 'all',
      assignment: read('assignment'),
      note: read('note'),
      sessions: [{
        weekday: Number(read('weekday')) || 1,
        start_time: startTime,
        end_time: endTime,
        period_start: mode === 'period' ? periodStart : null,
        period_end: mode === 'period' ? periodEnd : null,
        location: read('location'),
      }],
    };
  }).filter((course) => course.name);
  if (!drafts.length) {
    toast('至少选择一门有名称的课程。');
    return;
  }
  const button = $('[data-import-course-drafts]');
  if (button) {
    button.disabled = true;
    button.textContent = '正在写入课表…';
  }
  try {
    for (const course of drafts) {
      await api('/api/v1/learning/courses', {
        method: 'POST',
        body: JSON.stringify(course),
      });
    }
    await refreshLearningPlan();
    closeOverlay();
    toast(`已导入 ${drafts.length} 门课程，课表和今日课程已同步。`);
    render();
  } catch (error) {
    toast(error.message);
  } finally {
    if (button) {
      button.disabled = false;
      button.textContent = '导入选中课程';
    }
  }
}

let voiceSession = null;

/** 停止当前语音输入并恢复按钮状态。 */
function stopVoiceInput(message = '') {
  if (!voiceSession) {
    if (message) toast(message);
    return;
  }
  const session = voiceSession;
  voiceSession = null;
  try {
    session.recognition.stop();
  } catch {
    // 已经停止时忽略
  }
  if (session.button) {
    session.button.classList.remove('is-listening');
    session.button.removeAttribute('aria-pressed');
  }
  // 面板重绘后按钮可能已经是新节点，统一清一遍收音态
  document.querySelectorAll('[data-voice-target].is-listening').forEach((node) => {
    node.classList.remove('is-listening');
    node.removeAttribute('aria-pressed');
  });
  if (message) toast(message);
}

/**
 * 语音输入：点一次开始、再点一次停止。
 * 结果写回输入框时会补发 input 事件，保证 state 同步（否则切页签就丢字）。
 */
function startVoiceInput(targetId, button = null) {
  if (voiceSession && voiceSession.targetId === targetId) {
    stopVoiceInput('已停止语音输入。');
    return;
  }
  stopVoiceInput();

  const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  const target = document.getElementById(targetId);
  if (!Recognition) {
    toast('当前浏览器不支持语音输入，可以继续用键盘输入。');
    return;
  }
  if (!target) {
    toast('没有找到输入框，页面可能已经刷新。');
    return;
  }
  if (!window.isSecureContext) {
    toast('语音输入需要 https 或 localhost 环境，换成 http://127.0.0.1 访问即可。');
    return;
  }

  const recognition = new Recognition();
  const session = { recognition, targetId, button, base: target.value };
  voiceSession = session;
  recognition.lang = 'zh-CN';
  recognition.continuous = false;
  recognition.interimResults = true;
  recognition.onstart = () => {
    if (session.button) {
      session.button.classList.add('is-listening');
      session.button.setAttribute('aria-pressed', 'true');
    }
  };
  recognition.onresult = (event) => {
    let finalText = '';
    let interimText = '';
    for (let index = event.resultIndex; index < event.results.length; index += 1) {
      const result = event.results[index];
      if (result.isFinal) finalText += result[0].transcript;
      else interimText += result[0].transcript;
    }
    if (finalText) session.base = `${session.base}${finalText}`;
    // 面板可能已经重绘过，按 id 重新取一次现场元素
    const field = document.getElementById(session.targetId);
    if (!field) return;
    field.value = `${session.base}${interimText}`;
    field.dispatchEvent(new Event('input', { bubbles: true }));
  };
  recognition.onerror = (event) => {
    let message = '语音识别出错，请重试。';
    if (event.error === 'not-allowed' || event.error === 'service-not-allowed') {
      message = '麦克风权限被拒绝，请在地址栏左侧允许麦克风后重试。';
    } else if (event.error === 'no-speech') {
      message = '没有听到声音，靠近麦克风再试一次。';
    } else if (event.error === 'audio-capture') {
      message = '没有检测到麦克风设备。';
    } else if (event.error === 'network') {
      message = '语音识别需要联网，请检查网络。';
    }
    stopVoiceInput(message);
  };
  recognition.onend = () => {
    if (voiceSession === session) stopVoiceInput('语音输入已结束。');
  };

  try {
    recognition.start();
    toast(targetId === 'document-question' ? '开始语音提问，说完再点一次停止。' : '开始语音记笔记，说完再点一次停止。');
  } catch (error) {
    stopVoiceInput('无法启动语音输入，请稍后重试。');
  }
}

function renderKnowledge() {
  const modeTabs = sectionTabs(
    [
      ['reader', '教材阅读'],
      ['chat', '知识问答'],
    ],
    state.knowledgeMode,
    'data-knowledge-mode',
  );
  const content = state.knowledgeMode === 'chat'
    ? renderKnowledgeChat()
    : renderKnowledgeReader();
  return `${modeTabs}${content}`;
}

function renderReaderBlock(block, blockIndex, anchors = []) {
  const kind = block.kind || 'paragraph';
  const segments = blockSegments(block, anchors);
  const attrs = `data-block-index="${blockIndex}"`;
  const inlineStyle = blockStyleAttribute(block);
  const extra = inlineStyle ? ` style="${escapeAttr(inlineStyle)}"` : '';
  const hasImage = segments.some((segment) => segment.type === 'image');

  if (hasImage) {
    // <p> 里不能放 <figure>，浏览器会把段落拆开、图片掉出块外
    const hasText = segments.some((segment) => segment.type === 'text');
    const inner = segments.map((segment) => (
      segment.type === 'image'
        ? renderInlineFigure(segment.run, hasText)
        : `<span class="reader-media-text">${segment.html}</span>`
    )).join('');
    const headingClass = kind.startsWith('heading') ? ' is-heading' : '';
    return `<div class="reader-media-block${headingClass}" ${attrs}${extra}>${inner}</div>`;
  }

  const inner = segments.map((segment) => segment.html).join('');
  if (kind === 'heading1') return `<h2 ${attrs}${extra}>${inner}</h2>`;
  if (kind === 'heading2') return `<h3 ${attrs}${extra}>${inner}</h3>`;
  if (kind === 'heading3') return `<h4 ${attrs}${extra}>${inner}</h4>`;
  if (kind === 'quote') return `<blockquote ${attrs}${extra}>${inner}</blockquote>`;
  if (kind === 'list') return `<p ${attrs} class="reader-list-item"${extra}>${inner}</p>`;
  return `<p ${attrs}${extra}>${inner}</p>`;
}

/**
 * 图片有两种情形：
 *  - 段落里有文字（如 "a）" 后面跟公式）→ 行内图，必须和文字同一行，否则会"错位"；
 *  - 整段只有图（插图/示意图）→ 块级 figure，居中显示。
 */
function renderInlineFigure(run, inline = false) {
  const docId = state.activeLibraryDoc?.document_id || state.activeLibraryId;
  if (run.image_unavailable) {
    return `<span class="reader-inline-missing">（矢量图，请用「整页原图」查看）</span>`;
  }
  const src = run.image_url
    || `/api/v1/library/documents/${encodeURIComponent(docId)}/assets/${encodeURIComponent(run.image)}`;
  const sizeStyle = Number.isFinite(run.width) && run.width > 0
    ? ` style="width:${Math.min(720, Math.max(24, run.width))}px"`
    : '';
  if (inline) {
    return `<img class="reader-inline-img" src="${src}" alt="文档插图"${sizeStyle} loading="lazy">`;
  }
  return `<figure class="reader-inline-figure"><img src="${src}" alt="文档插图"${sizeStyle} loading="lazy"></figure>`;
}

function libraryPageUrl(document, page) {
  const signed = document?.page_urls?.find((item) => Number(item.page) === Number(page));
  return signed?.url
    || `/api/v1/library/documents/${encodeURIComponent(document?.document_id || state.activeLibraryId)}/pages/${page}`;
}

/** 依据标题太长会把卡片撑爆：文件名截断，只保留"· 第 N 段 / p.N"。 */
function shortCitation(label) {
  const text = String(label || '');
  const parts = text.split(' · ');
  if (parts.length < 2) return text;
  const name = parts[0];
  const short = name.length > 12 ? `${name.slice(0, 12)}…` : name;
  return `${short} · ${parts.slice(1).join(' · ')}`;
}

/** 把一段按 run 切成"文字片段 / 图片"序列，保证图片留在原来的位置。 */
function blockSegments(block, anchors = []) {
  const keep = state.libraryKeepFormatting !== false;
  const runs = keep && Array.isArray(block.runs) && block.runs.length
    ? block.runs
    : [{ text: block.text || '' }];

  const segments = [];
  let buffer = '';
  let base = 0;
  runs.forEach((run) => {
    if (run.image) {
      if (buffer) {
        segments.push({ type: 'text', html: buffer });
        buffer = '';
      }
      segments.push({ type: 'image', run });
      return;
    }
    const text = run.text || '';
    if (!text) return;
    buffer += renderRunSegments(text, base, anchors, run);
    base += text.length;
  });
  if (buffer) segments.push({ type: 'text', html: buffer });
  if (!segments.length) segments.push({ type: 'text', html: escapeHtml(block.text || '') });
  return segments;
}

/** 段落级原始版式：对齐、首行缩进、左缩进。 */
function blockStyleAttribute(block) {
  if (state.libraryKeepFormatting === false) return '';
  const styles = [];
  if (block.align && ['center', 'right', 'justify'].includes(block.align)) {
    styles.push(`text-align:${block.align}`);
  }
  if (block.indent) styles.push(`text-indent:${Number(block.indent)}em`);
  if (block.indent_left) styles.push(`margin-left:${Number(block.indent_left)}em`);
  if (block.hanging_indent) styles.push(`text-indent:-${Number(block.hanging_indent)}em`);
  if (block.line_height) styles.push(`line-height:${Math.max(1, Number(block.line_height))}`);
  return styles.join(';');
}

/** 单个 run 的原始样式（加粗、斜体、字号、字体）。 */
function wrapRunStyle(chunk, run) {
  if (!chunk) return '';
  let output = chunk;
  const styles = [];
  if (run.font) {
    styles.push(`font-family:'${String(run.font).replace(/'/g, '')}', var(--serif)`);
  }
  if (Number.isFinite(run.size)) {
    const size = Math.min(30, Math.max(8, Number(run.size)));
    styles.push(`font-size:${size}pt`);
  }
  if (styles.length) output = `<span style="${escapeAttr(styles.join(';'))}">${output}</span>`;
  if (run.italic) output = `<em>${output}</em>`;
  if (run.bold) output = `<strong>${output}</strong>`;
  return output;
}

function renderRunSegments(text, base, anchors, run) {
  const end = base + text.length;
  if (!anchors.length) return wrapRunStyle(escapeHtml(text), run);

  const bounds = new Set([base, end]);
  anchors.forEach((anchor) => {
    if (anchor.start > base && anchor.start < end) bounds.add(anchor.start);
    if (anchor.end > base && anchor.end < end) bounds.add(anchor.end);
  });
  const points = [...bounds].sort((a, b) => a - b);
  let html = '';
  for (let index = 0; index < points.length - 1; index += 1) {
    const start = points[index];
    const stop = points[index + 1];
    const active = anchors.filter((anchor) => anchor.start <= start && anchor.end >= stop);
    let chunk = escapeHtml(text.slice(start - base, stop - base));

    if (active.length) {
      const bold = active.find((anchor) => anchor.style === 'bold');
      const highlight = active.find((anchor) => anchor.style === 'highlight');
      const mark = bold || highlight;
      const classes = ['reader-mark'];
      if (highlight) classes.push('is-highlight');
      if (bold) classes.push('is-bold');
      if (mark) {
        const colorStyle = highlight?.color ? ` style="--mark-color:${escapeAttr(highlight.color)}"` : '';
        chunk = `<span class="${classes.join(' ')}"${colorStyle} data-mark-id="${escapeAttr(mark.id)}" title="点击可移除这个标注">${chunk}</span>`;
      }
      const note = active.find((anchor) => anchor.style === 'note' && anchor.end === stop);
      if (note) {
        chunk = `<span class="reader-anchor" data-note-jump="${escapeAttr(note.id)}" title="第 ${note.number} 条笔记">${chunk}</span>`
          + `<sup class="reader-anchor-badge" data-note-jump="${escapeAttr(note.id)}">${note.number}</sup>`;
      }
    }
    html += wrapRunStyle(chunk, run);
  }
  return html;
}

function resolveAnnotationAnchor(document, item) {
  const blocks = document?.blocks || [];
  if (!blocks.length) return null;
  if (
    Number.isInteger(item.block_index)
    && Number.isInteger(item.start_offset)
    && Number.isInteger(item.end_offset)
  ) {
    const block = blocks[item.block_index];
    if (!block) return null;
    const length = (block.text || '').length;
    const start = Math.max(0, Math.min(item.start_offset, length));
    const end = Math.max(start, Math.min(item.end_offset, length));
    return end > start
      ? { blockIndex: item.block_index, start, end }
      : null;
  }
  // 早期数据只存了引文：在段落里找一次，尽量也能定位
  const quote = (item.quote || '').trim();
  if (!quote) return null;
  for (let index = 0; index < blocks.length; index += 1) {
    const position = (blocks[index].text || '').indexOf(quote);
    if (position >= 0) {
      return { blockIndex: index, start: position, end: position + quote.length };
    }
  }
  return null;
}

function matchQuoteAcrossBlocks(blocks, quote) {
  const needle = String(quote || '').replace(/\s+/g, '');
  if (!needle) return [];
  for (let start = 0; start < blocks.length; start += 1) {
    let cursor = 0;
    const ranges = [];
    for (let index = start; index < blocks.length && cursor < needle.length; index += 1) {
      const raw = String(blocks[index]?.text || '');
      const compact = raw.replace(/\s+/g, '');
      const probe = needle.slice(cursor, cursor + Math.min(32, needle.length - cursor));
      const position = compact.indexOf(probe);
      if (position < 0) {
        if (ranges.length) break;
        ranges.length = 0;
        break;
      }
      const take = Math.min(compact.length - position, needle.length - cursor);
      let rawStart = 0;
      let compactPosition = 0;
      while (rawStart < raw.length && compactPosition < position) {
        if (!/\s/.test(raw[rawStart])) compactPosition += 1;
        rawStart += 1;
      }
      let rawEnd = rawStart;
      let consumed = 0;
      while (rawEnd < raw.length && consumed < take) {
        if (!/\s/.test(raw[rawEnd])) consumed += 1;
        rawEnd += 1;
      }
      ranges.push({ blockIndex: index, start: rawStart, end: rawEnd });
      cursor += take;
    }
    if (ranges.length && cursor >= needle.length) return ranges;
  }
  return [];
}

function resolveAnnotationRanges(document, item) {
  const blocks = document?.blocks || [];
  if (Array.isArray(item.ranges) && item.ranges.length) {
    return item.ranges.map((range) => {
      const blockIndex = Number(range.block_index);
      const block = blocks[blockIndex];
      if (!block) return null;
      const length = String(block.text || '').length;
      const start = Math.max(0, Math.min(Number(range.start_offset) || 0, length));
      const end = Math.max(start, Math.min(Number(range.end_offset) || 0, length));
      return end > start ? { blockIndex, start, end } : null;
    }).filter(Boolean);
  }
  const single = resolveAnnotationAnchor(document, item);
  if (single) return [single];
  return matchQuoteAcrossBlocks(blocks, item.quote || '');
}

/** 收集当前资料的原文锚点，并给"有定位的笔记"编号。 */
function buildReaderAnchors(document, annotations) {
  const byBlock = new Map();
  const numbers = new Map();
  if (!document) return { byBlock, numbers };

  const resolved = [];
  annotations.forEach((item) => {
    const ranges = resolveAnnotationRanges(document, item);
    if (ranges.length) resolved.push({ item, ranges });
  });

  let counter = 0;
  resolved.forEach(({ item, ranges }) => {
    const style = item.style || 'note';
    if (style === 'note') {
      counter += 1;
      numbers.set(item.annotation_id, counter);
    }
    ranges.forEach((anchor) => {
      const entry = {
        ...anchor,
        style,
        color: item.color || null,
        id: item.annotation_id,
        number: numbers.get(item.annotation_id) || 0,
      };
      const list = byBlock.get(anchor.blockIndex) || [];
      list.push(entry);
      byBlock.set(anchor.blockIndex, list);
    });
  });
  return { byBlock, numbers };
}

/** 用"正文文本流"计算选区偏移，跳过上标编号，保证偏移和段落文字对齐。 */
function readerTextOffset(blockElement, node, offset) {
  const walker = document.createTreeWalker(blockElement, NodeFilter.SHOW_TEXT);
  let total = 0;
  while (walker.nextNode()) {
    const current = walker.currentNode;
    if (current.parentElement?.closest('.reader-anchor-badge')) continue;
    if (current === node) return total + offset;
    total += current.nodeValue.length;
  }
  return total;
}

function readerBlockTextLength(blockElement) {
  const walker = document.createTreeWalker(blockElement, NodeFilter.SHOW_TEXT);
  let total = 0;
  while (walker.nextNode()) {
    if (walker.currentNode.parentElement?.closest('.reader-anchor-badge')) continue;
    total += walker.currentNode.nodeValue?.length || 0;
  }
  return total;
}

/** 读取当前选区在原文中的位置，支持跨两段或更多段落。 */
function captureReaderSelection() {
  const selection = window.getSelection();
  if (!selection || selection.isCollapsed || !selection.rangeCount) return null;
  const range = selection.getRangeAt(0);
  const startElement = range.startContainer.parentElement?.closest('[data-block-index]');
  const endElement = range.endContainer.parentElement?.closest('[data-block-index]');
  if (!startElement || !endElement) return null;
  const startIndex = Number(startElement.dataset.blockIndex);
  const endIndex = Number(endElement.dataset.blockIndex);
  if (!Number.isInteger(startIndex) || !Number.isInteger(endIndex) || endIndex < startIndex) return null;
  const ranges = [];
  for (let index = startIndex; index <= endIndex; index += 1) {
    const block = document.querySelector(`[data-reader-text] [data-block-index="${index}"]`);
    if (!block) continue;
    const start = index === startIndex
      ? readerTextOffset(block, range.startContainer, range.startOffset)
      : 0;
    const end = index === endIndex
      ? readerTextOffset(block, range.endContainer, range.endOffset)
      : readerBlockTextLength(block);
    if (end > start) ranges.push({ blockIndex: index, start, end });
  }
  if (!ranges.length) return null;
  const first = ranges[0];
  return {
    blockIndex: first.blockIndex,
    start: first.start,
    end: first.end,
    ranges,
    text: range.toString().slice(0, 5000),
  };
}

function renderAiProgress(label = '正在处理') {
  return `
    <div class="ai-progress" aria-live="polite">
      <div class="ai-progress-head"><span class="inline-loader"></span><strong>${escapeHtml(label)}</strong></div>
      <div class="ai-progress-steps">
        <span class="is-active">检索相关内容</span>
        <span>组织回答结构</span>
        <span>核对原文依据</span>
      </div>
    </div>`;
}

function renderRichText(value) {
  const codeBlocks = [];
  let text = String(value || '').replace(
    /```([A-Za-z0-9_-]*)\n?([\s\S]*?)```/g,
    (_match, language, code) => {
      const token = `@@STUDYFORGE_CODE_${codeBlocks.length}@@`;
      codeBlocks.push({ language, code });
      return token;
    },
  );
  text = escapeHtml(text);
  text = text.replace(/`([^`\n]+)`/g, '<code class="inline-code">$1</code>');
  text = text.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
  text = text.replace(/(^|[^*])\*([^*\n]+)\*(?!\*)/g, '$1<em>$2</em>');
  text = text.replace(/\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/g, '<a href="$2" target="_blank" rel="noreferrer">$1</a>');
  const lines = text.split(/\n/);
  const output = [];
  let paragraph = [];
  let list = [];
  let listTag = 'ul';
  const flushParagraph = () => {
    if (paragraph.length) {
      output.push(`<p>${paragraph.join('<br>')}</p>`);
      paragraph = [];
    }
  };
  const flushList = () => {
    if (list.length) {
      output.push(`<${listTag}>${list.map((item) => `<li>${item}</li>`).join('')}</${listTag}>`);
      list = [];
      listTag = 'ul';
    }
  };
  for (let lineIndex = 0; lineIndex < lines.length; lineIndex += 1) {
    const rawLine = lines[lineIndex];
    const line = rawLine.trim();
    if (/^@@STUDYFORGE_CODE_\d+@@$/.test(line)) {
      flushParagraph();
      flushList();
      const index = Number(line.match(/\d+/)?.[0] || 0);
      const block = codeBlocks[index];
      if (block) {
        output.push(`<div class="code-block"><div><span>${escapeHtml(block.language || 'text')}</span><button type="button" data-copy-code>复制代码</button></div><pre><code>${escapeHtml(block.code.trim())}</code></pre></div>`);
      }
      continue;
    }
    if (!line) {
      flushParagraph();
      flushList();
      continue;
    }
    if (
      line.includes('|')
      && /^\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)+\|?$/.test(lines[lineIndex + 1]?.trim() || '')
    ) {
      flushParagraph();
      flushList();
      const cells = (row) => row.replace(/^\||\|$/g, '').split('|').map((cell) => cell.trim());
      const headers = cells(line);
      const rows = [];
      lineIndex += 2;
      while (lineIndex < lines.length && lines[lineIndex].includes('|') && lines[lineIndex].trim()) {
        rows.push(cells(lines[lineIndex].trim()));
        lineIndex += 1;
      }
      lineIndex -= 1;
      output.push(`<div class="rich-table-wrap"><table><thead><tr>${headers.map((cell) => `<th>${cell}</th>`).join('')}</tr></thead><tbody>${rows.map((row) => `<tr>${headers.map((_, index) => `<td>${row[index] || ''}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`);
      continue;
    }
    if (/^>\s+/.test(line)) {
      flushParagraph();
      flushList();
      output.push(`<blockquote>${line.replace(/^>\s+/, '')}</blockquote>`);
      continue;
    }
    if (/^---+$/.test(line)) {
      flushParagraph();
      flushList();
      output.push('<hr>');
      continue;
    }
    const heading = line.match(/^(#{1,4})\s+(.+)$/);
    if (heading) {
      flushParagraph();
      flushList();
      const level = Math.min(4, heading[1].length + 2);
      output.push(`<h${level}>${heading[2]}</h${level}>`);
      continue;
    }
    if (/^[-*]\s+/.test(line)) {
      flushParagraph();
      if (listTag !== 'ul') flushList();
      listTag = 'ul';
      list.push(line.replace(/^[-*]\s+/, ''));
      continue;
    }
    if (/^\d+[.)]\s+/.test(line)) {
      flushParagraph();
      if (listTag !== 'ol') flushList();
      listTag = 'ol';
      list.push(line.replace(/^\d+[.)]\s+/, ''));
      continue;
    }
    flushList();
    paragraph.push(line);
  }
  flushParagraph();
  flushList();
  return output.join('');
}

let immersiveClockTimer = null;

function clockText(now) {
  return `${String(now.getHours()).padStart(2, '0')}:${String(now.getMinutes()).padStart(2, '0')}`;
}

function clockDateText(now) {
  return `${now.getMonth() + 1}月${now.getDate()}日 周${'日一二三四五六'[now.getDay()]}`;
}

function tickImmersiveClock() {
  const clock = $('[data-immersive-clock]');
  const day = $('[data-immersive-date]');
  if (!clock && !day) return;
  const now = new Date();
  if (clock) {
    const text = clockText(now);
    if (clock.textContent !== text) clock.textContent = text;
  }
  if (day) {
    const text = clockDateText(now);
    if (day.textContent !== text) day.textContent = text;
  }
}

function stopImmersiveClock() {
  if (immersiveClockTimer) {
    window.clearInterval(immersiveClockTimer);
    immersiveClockTimer = null;
  }
}

function startImmersiveClock() {
  stopImmersiveClock();
  tickImmersiveClock();
  immersiveClockTimer = window.setInterval(tickImmersiveClock, 1000);
}

/** 沉浸态的 DOM 收尾：锁页面滚动 + 启动时钟。每次 render 后都要跑一次。 */
function syncImmersiveChrome() {
  const active = state.view === 'knowledge' && state.immersiveReader;
  document.body.classList.toggle('is-immersive-open', active);
  if (active) startImmersiveClock();
  else stopImmersiveClock();
}

function immersiveBarMarkup() {
  return `
    <div class="reader-immersive-bar">
      <div class="immersive-clock"><strong data-immersive-clock>${clockText(new Date())}</strong><span data-immersive-date>${clockDateText(new Date())}</span></div>
      <span class="immersive-mode">沉浸阅读</span>
      <span class="immersive-hint">Esc 退出全屏与沉浸</span>
      <button type="button" class="immersive-exit" data-exit-immersive>退出沉浸</button>
    </div>`;
}

async function enterImmersive() {
  if (state.immersiveReader) return;
  state.immersiveReader = true;
  render();
  if (typeof document.documentElement.requestFullscreen === 'function' && !document.fullscreenElement) {
    try {
      await document.documentElement.requestFullscreen({ navigationUI: 'hide' });
    } catch {
      // 浏览器拒绝全屏时，固定层仍然铺满窗口，阅读功能不受影响
    }
  }
}

async function exitImmersive({ quiet = false } = {}) {
  const wasImmersive = state.immersiveReader;
  state.immersiveReader = false;
  if (document.fullscreenElement) {
    try {
      await document.exitFullscreen();
    } catch {
      // 已经不在全屏时忽略
    }
  }
  if (wasImmersive) {
    render();
    if (!quiet) toast('已退出沉浸阅读。');
  }
}

function handleFullscreenChange() {
  // 用户在浏览器层面退出全屏（Esc 或地址栏按钮）：同步退出沉浸，避免"半截状态"
  if (state.immersiveReader && !document.fullscreenElement) {
    state.immersiveReader = false;
    render();
  }
}

/** 进度条：文字百分比与条宽共用同一个数；无法量化的阶段显示不确定态。 */
function importProgressMarkup(progress) {
  if (!progress) return '';
  const hasValue = Number.isFinite(progress.percent);
  const percent = hasValue ? Math.max(0, Math.min(100, progress.percent)) : 0;
  const classes = ['library-import-progress'];
  if (progress.error) classes.push('is-error');
  if (!hasValue && !progress.error) classes.push('is-indeterminate');
  return `
    <div class="${classes.join(' ')}" role="status" aria-live="polite">
      <div class="library-progress-meta">
        <strong class="library-progress-stage">${escapeHtml(progress.stage)}</strong>
        <span class="library-progress-note">${escapeHtml(progress.detail || '')}</span>
      </div>
      <div class="library-progress-track"><i${hasValue ? ` style="width:${percent}%"` : ''}></i></div>
      <b class="library-progress-value">${hasValue ? `${Math.round(percent)}%` : '处理中'}</b>
    </div>`;
}

const MARK_COLORS = ['#fbeaa8', '#cdeccd', '#cfe4fb', '#fbd6dc'];

function renderMarkRows(marks) {
  if (!marks.length) {
    return '<p class="empty-row">还没有标注。选中原文后点上面的「高亮」或「加粗」。</p>';
  }
  return marks.map((item) => `
      <div class="mark-row">
        <i class="mark-dot ${item.style === 'bold' ? 'is-bold' : ''}" style="--swatch:${item.color || '#fbeaa8'}">${item.style === 'bold' ? 'B' : ''}</i>
        <span class="mark-text">${escapeHtml(item.quote || '（未覆盖原文）')}</span>
        <button type="button" class="mark-remove" data-remove-mark="${escapeAttr(item.annotation_id)}">移除</button>
      </div>`).join('');
}

function renderReaderNotesPanel(notes, numbers, marks = []) {
  const cards = notes.length
    ? notes.map((item) => {
      const number = numbers.get(item.annotation_id);
      return `<article class="annotation-card" data-annotation-card="${escapeAttr(item.annotation_id)}"><div><span class="tag">${item.kind === 'ai_explain' ? 'AI 讲解' : '我的笔记'}</span><span class="annotation-meta">${number ? `<b class="note-number">${number}</b>` : ''}${item.page ? `<small>p.${item.page}</small>` : ''}<button type="button" class="note-delete" data-delete-annotation="${escapeAttr(item.annotation_id)}" title="删除这条笔记">删除</button></span></div>${item.quote ? `<blockquote>${escapeHtml(item.quote)}</blockquote>` : ''}<div class="rich-answer">${renderRichText(item.note)}</div>${number ? `<button type="button" class="note-locate" data-note-locate="${escapeAttr(item.annotation_id)}">回原文 ${number}</button>` : item.quote ? '<span class="note-unlocated">未定位到原文</span>' : ''}</article>`;
    }).join('')
    : '<p class="empty-row">还没有笔记。</p>';
  const markRows = renderMarkRows(marks);
  return `
    <section class="panel-block">
      <div class="panel-heading"><div><h3>写一条笔记</h3><p>挂到选中的原文上，正文里会显示编号</p></div></div>
      <label class="rail-label" for="annotation-quote">引用原文</label>
      <textarea id="annotation-quote" rows="2" placeholder="选中原文后自动填入，也可以自己写">${escapeHtml(state.annotationQuote || '')}</textarea>
      <textarea id="annotation-note" rows="4" placeholder="用自己的话记下来">${escapeHtml(state.annotationNote || '')}</textarea>
      <div class="panel-actions">
        <button type="button" class="button-primary" data-library-annotation="note">保存笔记</button>
        <button type="button" class="button-text" data-voice-target="annotation-note">${icon('mic')} 语音</button>
      </div>
    </section>
    <section class="panel-block">
      <div class="panel-heading"><div><h3>标注</h3><p>高亮和加粗会随资料一起保存</p></div><span class="tag">${marks.length}</span></div>
      <div class="mark-list">${markRows}</div>
    </section>
    <div class="annotation-list">${cards}</div>`;
}

function renderReaderAiPanel() {
  const answer = state.documentAnswer;
  const citations = [];
  const seen = new Set();
  (answer?.citations || []).forEach((item) => {
    if (!seen.has(item.citation)) {
      seen.add(item.citation);
      citations.push(item);
    }
  });
  const dock = answer ? `
    <section class="document-answer-dock">
      <header><div><span class="tag">${answer.mode === 'live' ? '模型回答' : '原文检索'}</span><strong>${escapeHtml(answer.question)}</strong></div><div class="dock-actions"><button type="button" class="dock-import" data-ai-to-note>${icon('pen')}<span>存为笔记</span></button><button type="button" class="dock-close" data-close-document-answer aria-label="关闭">×</button></div></header>
      <div class="rich-answer">${renderRichText(answer.answer)}</div>
      ${answer.warning ? `<p class="reader-warning">${escapeHtml(answer.warning)}</p>` : ''}
      <div class="reader-citations">${citations.map((item) => `<button type="button" class="citation-chip" data-citation-page="${item.page || ''}">${escapeHtml(item.citation)}</button>`).join('')}</div>
    </section>` : '';
  return `
    <section class="panel-block">
      <div class="panel-heading"><div><h3>解释选中的原文</h3><p>结果同时存成一条「AI 讲解」笔记</p></div></div>
      <button type="button" class="button-primary panel-wide" data-library-annotation="explain" data-needs-selection ${state.annotationQuote && !state.aiBusy ? '' : 'disabled'}>解释这段</button>
      ${state.aiBusy ? renderAiProgress('正在结合原文生成讲解') : ''}
      ${dock}
    </section>
    <form class="panel-block document-ask" id="document-ask-form">
      <label class="rail-label" for="document-question">继续问这份资料</label>
      <textarea id="document-question" rows="3" placeholder="例如：这一节的结论依赖哪些假设？" ${state.aiBusy ? 'disabled' : ''}>${escapeHtml(state.documentQuestion || '')}</textarea>
      <div class="document-ask-actions">
        <button type="button" class="button-secondary" data-voice-target="document-question">${icon('mic')} 语音提问</button>
        <button type="submit" class="button-primary" ${state.aiBusy ? 'disabled' : ''}>检索并回答</button>
      </div>
    </form>`;
}

function renderKnowledgeReader() {
  const document = state.activeLibraryDoc;
  const docs = state.libraryDocs;
  const pageCount = document?.page_count || 0;
  const page = Math.min(state.activeLibraryPage, Math.max(1, pageCount || 1));
  const pageImages = document?.page_images || [];
  const blockEntries = document
    ? document.blocks
      .map((block, index) => ({ block, index }))
      .filter(({ block }) => (
        !document.page_count
        || block.page === page
        || (!block.page && page === 1)
      ))
    : [];
  const anchored = buildReaderAnchors(document, state.libraryAnnotations);
  const notes = state.libraryAnnotations.filter(
    (item) => (item.style || 'note') === 'note',
  ).filter(
    (item) => !item.page || !document?.page_count || item.page === page,
  );
  const marks = state.libraryAnnotations.filter(
    (item) => item.style === 'highlight' || item.style === 'bold',
  );
  const importProgress = state.libraryImportProgress;
  const layoutClass = [
    'reader-layout',
    state.readerRailCollapsed ? 'is-rail-collapsed' : '',
    state.immersiveReader ? 'is-immersive' : '',
  ].filter(Boolean).join(' ');
  return `
    ${pageHead('左边读原文，右边带着问题理解。', '拖动选中原文后写笔记或问 AI；切换原页、沉浸模式和资料轨都不会打乱阅读位置。')}
    <div class="reader-toolbar">
      <button type="button" class="button-secondary" data-toggle-reader-rail>${state.readerRailCollapsed ? '显示资料列表' : '隐藏资料列表'}</button>
      <button type="button" class="button-secondary" data-toggle-immersive>${state.immersiveReader ? '退出沉浸阅读' : '沉浸阅读'}</button>
      <button type="button" class="button-secondary" data-toggle-formatting>${state.libraryKeepFormatting === false ? '原文格式：关' : '原文格式：开'}</button>
      <span>${state.immersiveReader ? 'Esc 退出沉浸模式' : '文字和原始页面共用当前页码'}</span>
    </div>
    ${importProgressMarkup(importProgress)}
    <div class="${layoutClass}">
      ${state.immersiveReader ? immersiveBarMarkup() : ''}
      <aside class="reader-library">
        <div class="reader-library-head">
          <div><p class="rail-label">教材与资料</p><span>${docs.length} 份</span></div>
          <label class="mini-upload" title="导入 PDF、DOC、DOCX、TXT、MD、HTML 或图片">
            ${icon('upload')}导入
            <input id="library-file" type="file" accept=".pdf,.doc,.docx,.txt,.md,.markdown,.html,.htm,.png,.jpg,.jpeg,.webp" hidden>
          </label>
        </div>
        <div class="reader-doc-list">
          ${docs.length ? docs.map((doc) => `
            <div class="reader-doc-row">
              <button type="button" class="reader-doc-item ${doc.document_id === document?.document_id ? 'is-active' : ''}" data-library-doc="${escapeAttr(doc.document_id)}">
                <span class="file-badge">${escapeHtml(doc.format.toUpperCase())}</span>
                <span><strong>${escapeHtml(doc.filename)}</strong><small>${doc.page_count ? `${doc.page_count} 页` : '文本资料'} · ${doc.block_count} 段</small></span>
              </button>
              <button type="button" class="doc-delete" data-delete-doc="${escapeAttr(doc.document_id)}" title="删除这本教材">${icon('trash')}</button>
            </div>`).join('') : `<div class="reader-empty-list"><p>还没有导入资料。</p><button type="button" class="button-secondary" data-load-sample>加载示例讲义</button></div>`}
        </div>
        <div class="reader-model-note"><strong>想让 AI 解释？</strong><p>先在右上角“模型设置”中配置并启用模型。没有模型时仍可阅读原文和保存笔记。</p></div>
      </aside>
      <section class="reader-paper">
        ${document ? `
          <header class="reader-paper-head">
            <div><span class="tag">${escapeHtml(document.format.toUpperCase())}</span><h2>${escapeHtml(document.filename)}</h2><p>${document.page_count ? `共 ${document.page_count} 页` : '无固定页码'} · 正在阅读第 ${page} 页</p></div>
            <div class="reader-view-switch">
              <button type="button" class="${state.libraryViewMode === 'text' ? 'is-active' : ''}" data-library-view="text">文字精读</button>
              ${pageImages.length ? `<button type="button" class="${state.libraryViewMode === 'image' ? 'is-active' : ''}" data-library-view="image">整页原图</button>` : ''}
              ${pageImages.length ? `<button type="button" class="${state.libraryShowPageFigure ? 'is-active' : ''}" data-toggle-page-figure>${state.libraryShowPageFigure ? '收起原页' : '对照原页'}</button>` : ''}
            </div>
          </header>
          ${pageCount ? `<div class="reader-page-nav"><button type="button" data-reader-page="${page - 1}" ${page <= 1 ? 'disabled' : ''}>上一页</button><span>第 ${page} / ${pageCount} 页</span><button type="button" data-reader-page="${page + 1}" ${page >= pageCount ? 'disabled' : ''}>下一页</button></div>` : ''}
          ${document.warnings.length ? `<div class="reader-warning">${document.warnings.map((item) => `<p>${escapeHtml(item)}</p>`).join('')}</div>` : ''}
          <div class="reader-content ${state.libraryViewMode === 'image' ? 'is-image' : ''}" id="reader-content">
            ${state.libraryViewMode === 'image' && pageImages.length
              ? `<img src="${escapeAttr(libraryPageUrl(document, page))}" alt="${escapeAttr(document.filename)} 第 ${page} 页">`
              : `<article class="reader-text" data-reader-text>${blockEntries.map(({ block, index }) => renderReaderBlock(block, index, anchored.byBlock.get(index) || [])).join('') || '<p class="empty-row">当前页没有提取到文字。</p>'}</article>
                ${pageImages.length && state.libraryShowPageFigure ? `<figure class="reader-page-figure"><figcaption><span>本页原始排版</span><small>公式、几何图和表格以原页为准</small></figcaption><img src="${escapeAttr(libraryPageUrl(document, page))}" alt="${escapeAttr(document.filename)} 第 ${page} 页原图" loading="lazy"></figure>` : ''}`}
          </div>` : `<div class="reader-welcome">${icon('book')}<strong>先导入一份教材或文章</strong><p>支持 PDF、DOC、DOCX、TXT、MD、HTML 和常见图片。扫描页与公式图会保留原页对照。</p><div><label class="button-primary" for="library-file">选择文件</label><button type="button" class="button-secondary" data-load-sample>加载示例讲义</button></div></div>`}
      </section>
      <aside class="annotation-panel">
        <div class="annotation-head">
          <div><p class="rail-label">AI 阅读工作台</p><span>${notes.length} 条笔记 · ${marks.length} 个标注</span></div>
          <div class="annotation-head-actions">
            <span class="tag">${document ? `p.${page}` : '等待资料'}</span>
            <button type="button" class="panel-undo" data-reader-undo ${state.readerHistory.length ? '' : 'disabled'} title="撤销上一步（Ctrl+Z）">撤销</button>
          </div>
        </div>
        ${document ? `
          <div class="panel-tabs" role="tablist">
            <button type="button" role="tab" class="${state.readerPanelTab === 'notes' ? 'is-active' : ''}" data-reader-panel="notes">笔记与标注</button>
            <button type="button" role="tab" class="${state.readerPanelTab === 'ai' ? 'is-active' : ''}" data-reader-panel="ai">AI 解释</button>
          </div>
          <div class="selection-banner ${state.annotationQuote ? 'has-selection' : ''}" id="selection-banner">
            <div class="selection-banner-head">
              <span>当前选中</span>
              <small id="selection-hint">${state.annotationQuote ? '高亮、加粗、保存笔记都会作用在这段' : '在左侧拖选一段原文'}</small>
            </div>
            <p id="selected-quote">${escapeHtml(state.annotationQuote || '还没有选中内容。')}</p>
            <div class="selection-actions">
              <div class="mark-colors" role="group" aria-label="高亮颜色">
                ${MARK_COLORS.map((color) => `<button type="button" class="mark-color ${state.readerMarkColor === color ? 'is-active' : ''}" data-mark-color="${color}" style="--swatch:${color}" title="选一个高亮颜色"></button>`).join('')}
              </div>
              <button type="button" class="mark-apply" data-mark-action="highlight" data-needs-selection style="--swatch:${state.readerMarkColor}" ${state.annotationQuote ? '' : 'disabled'}>高亮</button>
              <button type="button" class="mark-apply" data-mark-action="bold" data-needs-selection ${state.annotationQuote ? '' : 'disabled'}>加粗</button>
            </div>
          </div>
          <div class="ai-workspace-scroll">
            ${state.readerPanelTab === 'notes'
              ? renderReaderNotesPanel(notes, anchored.numbers, marks)
              : renderReaderAiPanel()}
          </div>` : '<div class="empty-state-large">导入资料后开始批注。</div>'}
      </aside>
    </div>`;
}

const QA_MODE_LABEL = {
  grounded: '教材已覆盖',
  mixed: '教材 + 外部补充',
  degraded: '仅教材原文',
  empty: '教材未覆盖',
  live: '模型回答',
};

function renderKnowledgeChat() {
  const docs = state.libraryDocs;
  const activeId = state.qaDocumentId || docs[0]?.document_id || '';
  const activeDoc = docs.find((item) => item.document_id === activeId) || null;
  const suggestions = [
    '这一章最重要的结论是什么？',
    '这个定义和上面的定理有什么关系？',
    '教材里有没有讲它的适用条件？',
  ];
  const thread = state.qaThread.length
    ? state.qaThread
    : [{
        role: 'assistant',
        intro: true,
        text: activeDoc
          ? `已锁定《${activeDoc.filename}》。我会先查这本教材的原文，教材覆盖不到的地方再补充，所有依据都放在右侧抽屉。`
          : '先导入并选中一本教材，然后在这里提问。',
      }];
  return `
    ${pageHead('先看依据，再相信答案。', '选中一本教材后提问：先查教材原文，教材讲不到的地方再补充，依据统一放在右侧抽屉。')}
    <div class="knowledge-layout">
      <aside class="course-rail">
        <div class="rail-heading">
          <p class="rail-label">课程工作区</p>
          <span class="status-dot">${docs.length} 本教材</span>
        </div>
        <div class="qa-doc-list">
          ${docs.length ? docs.map((doc) => `
            <div class="qa-doc-row">
              <button type="button" class="course-choice ${doc.document_id === activeId ? 'is-active' : ''}" data-qa-doc="${escapeAttr(doc.document_id)}">
                <strong>${escapeHtml(doc.filename)}</strong>
                <span>${doc.page_count ? `${doc.page_count} 页` : '文本资料'} · ${doc.block_count} 段</span>
              </button>
              <button type="button" class="doc-delete" data-delete-doc="${escapeAttr(doc.document_id)}" title="删除这本教材">${icon('trash')}</button>
            </div>`).join('') : `
            <div class="qa-empty">
              <p>还没有导入教材。</p>
              <label class="button-secondary" for="library-file">导入一本</label>
            </div>`}
        </div>
        <input id="library-file" type="file" accept=".pdf,.doc,.docx,.txt,.md,.markdown,.html,.htm,.png,.jpg,.jpeg,.webp" hidden>
        <button type="button" class="button-text" data-load-sample>加载示例讲义</button>
      </aside>

      <section class="study-chat">
        <header class="chat-head">
          <div>
            <span class="tag">教材优先</span>
            <strong>${activeDoc ? escapeHtml(activeDoc.filename) : '未选择教材'}</strong>
          </div>
          <div class="chat-head-actions">
            <span>${activeDoc ? '回答先引用这本教材' : '先选一本教材'}</span>
          </div>
        </header>
        <div class="chat-thread" id="chat-thread">
          ${thread.map((message, index) => renderQaMessage(message, index === thread.length - 1)).join('')}
          ${state.qaBusy ? '<div class="message answer"><p class="qa-typing">正在查教材…</p></div>' : ''}
        </div>
        <div class="question-chips">
          ${suggestions.map((question) => `<button type="button" class="question-chip" data-ask-suggestion="${escapeAttr(question)}">${escapeHtml(question)}</button>`).join('')}
        </div>
        <form class="ask-box" id="knowledge-form">
          <textarea id="knowledge-question" rows="2" maxlength="500" placeholder="${activeDoc ? `就《${escapeAttr(activeDoc.filename)}》提问` : '先选中一本教材'}"></textarea>
          <button class="ask-button" type="submit" ${activeDoc ? '' : 'disabled'}>提问</button>
        </form>
      </section>

      <aside class="evidence-rail">
        <div class="rail-heading">
          <p class="rail-label">依据抽屉</p>
          <span class="tag">${state.qaCitations.length} 条教材依据</span>
        </div>
        <details class="qa-drawer" open>
          <summary>教材原文 ${state.qaCitations.length ? `<span>${state.qaCitations.length}</span>` : ''}</summary>
          ${state.qaCitations.length
            ? state.qaCitations.map((citation) => `
              <button type="button" class="evidence-card evidence-button" data-qa-page="${citation.page || ''}">
                <strong>${escapeHtml(shortCitation(citation.citation))}</strong>
                ${citation.page ? `<span>第 ${citation.page} 页</span>` : ''}
                <blockquote>${escapeHtml(citation.quote)}</blockquote>
                <em>${citation.page ? '跳到这一页' : '在教材里查看'}</em>
              </button>`).join('')
            : `<div class="evidence-empty">${icon('book')}<span>提问后，这里会列出回答用到的教材原文。</span></div>`}
        </details>
        <details class="qa-drawer" ${state.qaExternal.length ? 'open' : ''}>
          <summary>外部依据（模型补充） ${state.qaExternal.length ? `<span>${state.qaExternal.length}</span>` : ''}</summary>
          ${state.qaExternal.length
            ? state.qaExternal.map((source) => `
              <a class="qa-external" href="${escapeAttr(source.url)}" target="_blank" rel="noreferrer">
                <strong>${escapeHtml(source.title || source.url)}</strong>
                <span>${escapeHtml(source.url)}</span>
              </a>`).join('')
            : '<div class="evidence-empty"><span>教材讲不到的地方，会在这里列出模型给出的补充来源。外部链接未经核验，使用前请自己确认。</span></div>'}
        </details>
      </aside>
    </div>`;
}

function renderQaMessage(message, isLatest = false) {
  if (message.role === 'user') {
    return `<div class="message user"><p>${escapeHtml(message.text)}</p></div>`;
  }
  const modeTag = message.mode
    ? `<span class="tag qa-mode is-${escapeAttr(message.mode)}">${escapeHtml(QA_MODE_LABEL[message.mode] || '回答')}</span>`
    : '';
  const citations = message.citations?.length
    ? `<div class="message-citations">${message.citations.slice(0, 4).map((citation) => `<button type="button" class="citation-chip" data-qa-page="${citation.page || ''}">${escapeHtml(shortCitation(citation.citation))}</button>`).join('')}${message.citations.length > 4 ? `<span class="citation-more">另有 ${message.citations.length - 4} 条在右侧依据抽屉</span>` : ''}</div>`
    : '';
  const external = message.external?.length
    ? `<div class="qa-external-inline"><span>补充来源</span>${message.external.map((source) => `<a href="${escapeAttr(source.url)}" target="_blank" rel="noreferrer">${escapeHtml(source.title || source.url)}</a>`).join('')}</div>`
    : '';
  const actions = isLatest && message.role === 'assistant' && !message.intro
    ? `<div class="message-actions"><button type="button" data-qa-to-note>存为笔记</button></div>`
    : '';
  void isLatest;
  return `
    <div class="message answer">
      ${modeTag}${message.intro ? '' : ''}
      ${renderRichText(message.text || '')}
      ${message.warning ? `<p class="reader-warning">${escapeHtml(message.warning)}</p>` : ''}
      ${citations}
      ${external}
      ${actions}
    </div>`;
}

function renderMessage(message, isLatest = false) {
  const citations = message.citations?.length
    ? `<div class="message-citations">${message.citations.map((citation) => `<span class="citation-chip">${escapeHtml(citation.citation)}</span>`).join('')}</div>`
    : '';
  const actions = isLatest && message.role === 'assistant' && message.citations?.length
    ? `<div class="message-actions">
        <button type="button" data-answer-action="study-pack">生成学习包</button>
        <button type="button" data-answer-action="note">保存笔记</button>
        <button type="button" data-answer-action="task">加入今日任务</button>
        <button type="button" data-answer-action="practice">去练习</button>
      </div>`
    : '';
  const evidenceStatus = message.role === 'assistant' && message.supportLevel
    ? `<div class="evidence-status ${message.supportLevel === 'single_source' ? 'is-limited' : ''}">
        <strong>${message.supportLevel === 'multiple_sources' ? '多个来源' : message.supportLevel === 'insufficient' ? '证据不足' : '单一来源'}</strong>
        <span>${escapeHtml(message.warnings?.[0] || (message.sourceCount ? `${message.sourceCount} 份资料共同支持当前表述` : '当前资料不足'))}</span>
      </div>`
    : '';
  return `
    <div class="message ${message.role === 'user' ? 'user' : 'answer'}">
      <span class="message-label">${message.role === 'user' ? '你' : `NovaFlow · 示例模式${message.sourceCount ? ` · ${message.sourceCount} 个来源` : ''}`}</span>
      ${message.pending ? renderAiProgress('正在检索课程资料') : `<div class="rich-answer">${renderRichText(message.text)}</div>`}
      ${evidenceStatus}
      ${citations}
      ${actions}
    </div>`;
}

function renderPractice() {
  if (window.StudyForgePracticeFeature?.render) {
    return window.StudyForgePracticeFeature.render();
  }
  const practice = state.data.practice;
  const tabs = sectionTabs(
    [
      ['practice', '练习'],
      ['review', `复习队列 ${practice.review_queue.length}`],
      ['history', `作答记录 ${practice.attempt_history.length}`],
      ['bank', '题库导入'],
    ],
    state.practiceMode,
    'data-practice-mode',
  );
  if (state.practiceMode === 'review') {
    return `
      ${pageHead('今天要复习什么，由过去的作答决定。', '错题与原题保持关联；复习完成后会更新下一次到期时间。')}
      ${tabs}
      <div class="review-board">
        ${practice.review_queue.length ? practice.review_queue.map((item) => `
          <article class="review-card">
            <div>
              <span class="tag is-warm">到期 ${escapeHtml(item.due_date)}</span>
              <h2>${escapeHtml(item.prompt)}</h2>
              <p>${escapeHtml(item.reason)}</p>
              <small>${escapeHtml(item.citation)}</small>
            </div>
            <button type="button" class="button-primary" data-review-question="${escapeAttr(item.question_id)}">再练一次</button>
          </article>`).join('') : `<div class="empty-state-large">${icon('check')}<strong>当前没有到期错题</strong><p>完成一次诊断练习后，相关题目会按作答结果进入这里。</p><button class="button-secondary" type="button" data-practice-mode="practice">去做诊断题</button></div>`}
      </div>`;
  }
  if (state.practiceMode === 'history') {
    return `
      ${pageHead('不是只看对错，要看见学习轨迹。', '每次作答都保留时间、结果、依据和下一次复习日期。')}
      ${tabs}
      <section class="history-sheet">
        <div class="history-row history-head"><span>题目</span><span>结果</span><span>作答日期</span><span>下次复习</span></div>
        ${practice.attempt_history.length ? practice.attempt_history.map((item) => `
          <div class="history-row">
            <span><strong>${escapeHtml(item.topic)}</strong><small>${escapeHtml(item.question_id)}</small></span>
            <span class="${item.correct ? 'result-good' : 'result-bad'}">${item.correct ? '答对' : '答错'}</span>
            <span>${escapeHtml(item.attempted_at)}</span>
            <span>${escapeHtml(item.next_review_date)}</span>
          </div>`).join('') : '<p class="empty-row">还没有作答记录。</p>'}
      </section>`;
  }
  if (state.practiceMode === 'bank') {
    return `
      ${pageHead('图片、PDF、Word 和表格都能导入成可练习题。', 'AI 只负责提取；识别完成后逐题校对，再提交到题库。')}
      ${tabs}
      <div id="exam-bank-mount">
        ${typeof examBankShellHTML === 'function'
          ? examBankShellHTML()
          : '<div class="empty-state-large">题库模块加载中…</div>'}
      </div>`;
  }
  const question = practice.questions.find((item) => item.id === state.activeQuestion) || practice.questions[0];
  const result = state.answers[question.id];
  return `
    ${pageHead('练习不是判分，是找到下一步。', '答错会自动进入复习队列；答对也会安排在 3 天后再确认一次。')}
    ${tabs}
    <div class="practice-layout">
      <aside class="question-list">
        <p class="rail-label">诊断题 · ${practice.questions.length}</p>
        ${practice.questions.map((item, index) => `
          <button type="button" class="q-pill ${item.id === question.id ? 'is-active' : ''} ${state.answers[item.id] ? 'is-done' : ''}" data-question-id="${item.id}">
            <span class="q-index">${index + 1}</span>
            <span><strong>${escapeHtml(item.topic)}</strong><span>${escapeHtml(item.difficulty)}</span></span>
            <i class="q-status"></i>
          </button>`).join('')}
      </aside>

      <article class="question-sheet">
        <div class="question-meta">
          <span class="tag">${escapeHtml(question.topic)}</span>
          <span class="tag is-warm">${escapeHtml(question.difficulty)}</span>
          <span class="tag">来源可回看</span>
        </div>
        <h2>${escapeHtml(question.prompt)}</h2>
        <div class="option-list">
          ${question.options.map((option, index) => {
            const letter = String.fromCharCode(65 + index);
            const selected = state.selectedAnswer === letter;
            const correct = result && letter === question.correct;
            const wrong = result && selected && !result.correct;
            return `<button type="button" class="option ${selected ? 'is-selected' : ''} ${correct ? 'is-correct' : ''} ${wrong ? 'is-wrong' : ''}" data-answer="${letter}" ${result ? 'disabled' : ''}>
              <span class="option-letter">${letter}</span><span>${escapeHtml(option)}</span>
            </button>`;
          }).join('')}
        </div>
        <div class="question-actions">
          <button type="button" class="button-primary" data-action="submit-answer" ${!state.selectedAnswer || result ? 'disabled' : ''}>检查答案</button>
          <button type="button" class="button-secondary" data-action="next-question">下一题</button>
        </div>
        ${result ? `
          <div class="answer-status ${result.correct ? '' : 'is-wrong'}">
            <strong>${result.correct ? '答对了，3 天后再确认。' : '这里还没稳，已加入明天复习。'}</strong>
            <p>${escapeHtml(result.explanation)}</p>
            <small>依据：${escapeHtml(result.citation)}</small>
          </div>` : ''}
      </article>

      <aside class="mastery-panel">
        <p class="rail-label">本轮表现</p>
        <div class="mastery-ring" style="--value:${practice.accuracy}">
          <div><strong>${practice.accuracy}%</strong><span>当前正确率</span></div>
        </div>
        <div class="quality-line"><span>待复习错题</span><strong>${practice.mistake_count} 道</strong></div>
        <div class="quality-line"><span>最薄弱</span><strong>过拟合</strong></div>
        <div class="review-note">
          <strong>下次复习会做什么？</strong>
          <p>先重做原题，再换一道同知识点题，避免只记住答案。</p>
        </div>
      </aside>
    </div>`;
}

function renderLiterature() {
  if (state.user && !state.user.anonymous) {
    return `
      ${pageHead('把真实论文整理成可回查的研究资产。', '当前还没有真实文献数据。导入或检索到论文后，再开始整理。')}
      <div class="empty-state-large">
        ${icon('paper')}
        <strong>文献库还是空的</strong>
        <p>这里不会展示演示论文。接入真实检索或导入真实论文后，内容才会出现在这里。</p>
      </div>`;
  }
  const items = state.literatureItems.length
    ? state.literatureItems
    : state.data.literature.items;
  const saved = state.data.literature.items.filter((item) => item.saved);
  const tabs = sectionTabs(
    [
      ['explore', '探索'],
      ['library', `文献库 ${saved.length}`],
      ['review', '综述证据表'],
    ],
    state.literatureMode,
    'data-literature-mode',
  );
  const activePaper = saved.find((item) => item.paper_id === state.activePaperId) || saved[0];
  const activeNotes = activePaper
    ? state.data.literature.notes.filter((note) => note.paper_id === activePaper.paper_id)
    : [];

  if (state.literatureMode === 'library') {
    return `
      ${pageHead('搜索结果只是入口，文献库才是研究资产。', '收藏论文、记录阅读笔记，再把共同维度带进综述证据表。')}
      ${tabs}
      <div class="library-layout">
        <aside class="library-list">
          <p class="rail-label">已收藏 ${saved.length} 篇</p>
          ${saved.length ? saved.map((paper) => `
            <button type="button" class="library-paper ${paper.paper_id === activePaper?.paper_id ? 'is-active' : ''}" data-select-paper="${escapeAttr(paper.paper_id)}">
              <span>${paper.year}</span>
              <strong>${escapeHtml(paper.title)}</strong>
              <small>${escapeHtml(paper.venue)} · ${state.data.literature.notes.filter((note) => note.paper_id === paper.paper_id).length} 条笔记</small>
            </button>`).join('') : '<p class="empty-row">先去探索页收藏论文。</p>'}
        </aside>
        <section class="library-detail">
          ${activePaper ? `
            <div class="paper-detail-head">
              <div>
                <div class="paper-tags">${activePaper.tags.map((tag) => `<span class="tag">${escapeHtml(tag)}</span>`).join('')}</div>
                <h2>${escapeHtml(activePaper.title)}</h2>
                <p>${escapeHtml(activePaper.authors.join(', '))} · ${activePaper.year} · ${escapeHtml(activePaper.venue)}</p>
              </div>
              <a class="button-secondary" href="${escapeAttr(activePaper.url)}" target="_blank" rel="noreferrer">打开来源</a>
            </div>
            <div class="paper-evidence-grid">
              <div><span>方法</span><strong>${escapeHtml(activePaper.method || '待补充')}</strong></div>
              <div><span>证据</span><strong>${escapeHtml(activePaper.evidence || '待补充')}</strong></div>
              <div><span>局限</span><strong>${escapeHtml(activePaper.limitation || '待补充')}</strong></div>
            </div>
            <div class="notes-panel">
              <div class="panel-heading"><div><h3>阅读笔记</h3><p>笔记按论文和章节独立保存</p></div><span class="tag">${activeNotes.length} 条</span></div>
              <form id="paper-note-form" class="note-form">
                <select id="note-section">
                  <option value="question">研究问题</option>
                  <option value="method">方法</option>
                  <option value="evidence">证据</option>
                  <option value="limitation">局限</option>
                </select>
                <textarea id="note-content" rows="3" maxlength="2000" placeholder="只记录自己真正核对过的内容"></textarea>
                <button class="button-primary" type="submit">保存笔记</button>
              </form>
              <div class="note-list">
                ${activeNotes.length ? activeNotes.map((note) => `<article class="note-card"><span class="tag">${escapeHtml(note.section)}</span><p>${escapeHtml(note.content)}</p><small>${escapeHtml(note.created_at)}</small></article>`).join('') : '<p class="empty-row">还没有笔记。</p>'}
              </div>
            </div>` : '<div class="empty-state-large">收藏一篇论文后开始做笔记。</div>'}
        </section>
      </div>`;
  }

  if (state.literatureMode === 'review') {
    const matrix = state.literatureMatrix;
    return `
      ${pageHead('先把证据放在同一张表上，再写综述。', '每一列都来自已收藏论文，观点仍可回到论文来源。')}
      ${tabs}
      ${matrix ? `
        <section class="evidence-matrix">
          <div class="panel-heading">
            <div><h2>${escapeHtml(matrix.title)}</h2><p>${matrix.rows.length} 篇论文 · 三列核心证据</p></div>
            <button type="button" class="button-secondary" data-generate-review>重新整理</button>
          </div>
          <div class="matrix-scroll">
            <table>
              <thead><tr><th>论文</th><th>方法</th><th>证据</th><th>局限</th><th>我的笔记</th></tr></thead>
              <tbody>
                ${matrix.rows.map((row) => `<tr><td><strong>${escapeHtml(row.title)}</strong><span>${row.year}</span></td><td>${escapeHtml(row.method)}</td><td>${escapeHtml(row.evidence)}</td><td>${escapeHtml(row.limitation)}</td><td>${row.notes.length}</td></tr>`).join('')}
              </tbody>
            </table>
          </div>
          <div class="gap-strip">
            <strong>还缺什么</strong>
            ${matrix.gaps.map((gap) => `<span>${escapeHtml(gap)}</span>`).join('')}
          </div>
        </section>` : `<div class="empty-state-large">${icon('paper')}<strong>先把论文加入文献库</strong><p>至少收藏两篇论文，才能生成可比较的证据矩阵。</p><button class="button-primary" type="button" data-generate-review>生成证据表</button></div>`}
      `;
  }

  return `
    ${pageHead('从一篇论文，走向一张研究地图。', '搜索、收藏和笔记先形成证据库，再把共同主题整理成综述结构。')}
    ${tabs}
    <form class="search-band" id="literature-form">
      <label class="search-input-wrap">
        ${icon('search')}
        <input class="search-input" id="literature-query" value="${escapeAttr(state.literatureQuery)}" placeholder="搜索标题、摘要或标签，例如 multimodal">
      </label>
      <button type="submit" class="button-primary">检索文献</button>
    </form>
    <div class="literature-layout">
      <section class="paper-list">
        ${items.length ? items.map((paper, index) => `
          <article class="paper-item">
            <div class="paper-index">${String(index + 1).padStart(2, '0')}</div>
            <div>
              <h2 class="paper-title">${escapeHtml(paper.title)}</h2>
              <p class="paper-meta">${escapeHtml(paper.authors.join(', '))} · ${paper.year} · ${escapeHtml(paper.venue)} · ${Number(paper.citations).toLocaleString('zh-CN')} 次引用</p>
              <p class="paper-abstract">${escapeHtml(paper.abstract)}</p>
              <div class="paper-tags">${paper.tags.map((tag) => `<span class="tag">${escapeHtml(tag)}</span>`).join('')}</div>
            </div>
            <div class="paper-actions">
              <button type="button" class="save-button ${paper.saved ? 'is-saved' : ''}" data-save-paper="${paper.paper_id}">${paper.saved ? '已收藏' : '加入文献库'}</button>
              <a class="button-text" href="${escapeAttr(paper.url)}" target="_blank" rel="noreferrer">查看来源</a>
            </div>
          </article>`).join('') : '<p class="empty-row">没有找到匹配论文，试试 transformer、multimodal 或 RAG。</p>'}
      </section>
      <aside class="literature-side">
        <section class="saved-stack">
          <h2>文献库 · ${saved.length}</h2>
          ${saved.length ? saved.map((paper) => `<div class="saved-paper"><strong>${escapeHtml(paper.title)}</strong><span>${paper.year} · ${escapeHtml(paper.venue)}</span></div>`).join('') : '<p class="empty-row">先收藏一篇论文。</p>'}
          <button type="button" class="button-secondary" data-literature-mode="library">打开文献库</button>
        </section>
        <section class="review-project">
          <span class="tag is-warm">综述草稿</span>
          <h2>多模态学习中的教育应用</h2>
          <p>当前有 ${saved.length} 篇文献，可以进入研究 Agent 生成“问题—方法—证据—局限”结构。</p>
          <button type="button" class="button-secondary" data-literature-mode="review">查看证据表</button>
        </section>
      </aside>
    </div>`;
}

function renderLegacyData() {
  const dataset = state.dataset || state.data.dataset;
  const numericNames = Object.keys(dataset.numeric_columns || {});
  const scoreColumn = numericNames.includes('score') ? 'score' : numericNames.at(-1);
  const score = scoreColumn ? dataset.numeric_columns[scoreColumn] : null;
  const correlation = dataset.correlation?.value;
  const tabs = sectionTabs(
    [
      ['quality', '质量与清洗'],
      ['analysis', '分析与图表'],
      ['history', '数据版本'],
    ],
    state.dataMode,
    'data-data-mode',
  );
  const warnings = [];
  if (dataset.quality?.duplicate_rows) warnings.push(`${dataset.quality.duplicate_rows} 行完全重复`);
  if (dataset.quality?.missing_cells) warnings.push(`${dataset.quality.missing_cells} 个单元格缺失`);
  if (!warnings.length) warnings.push('未发现明显质量问题，仍需检查测量方式');
  return `
    ${pageHead('先看数据质量，再谈漂亮结论。', '上传 CSV，先检查缺失与重复，再做可追踪的清洗、统计和图表。')}
    <div class="feature-purpose"><strong>这页解决什么</strong><p>给做课程实验、竞赛数据或论文数据的学生使用：先检查数据是否可靠，再生成可追溯的清洗版本和图表。没有实验 CSV 时，不需要使用这一页。</p></div>
    ${tabs}
    <div class="data-banner">
      <div class="dataset-title">
        <span class="tag">当前数据集</span>
        <h2>${escapeHtml(dataset.name || '上传的数据')}</h2>
        <p>${escapeHtml(dataset.filename || 'data.csv')} · 匿名示例</p>
      </div>
      <div class="metric-tile"><strong>${dataset.row_count}</strong><span>数据行</span></div>
      <div class="metric-tile"><strong>${dataset.column_count}</strong><span>字段</span></div>
      <div class="metric-tile"><strong>${dataset.quality?.score ?? '—'}</strong><span>质量分</span></div>
    </div>
    ${state.dataMode === 'quality' ? `
      <div class="data-layout">
        <section class="quality-workbench">
          <div class="panel-heading"><div><h2>自动数据体检</h2><p>先处理会影响结论的问题，再进入分析</p></div><span class="tag">版本 ${dataset.version || 1}</span></div>
          <div class="warning-list">
            ${warnings.map((warning) => `<div class="warning-item"><span>!</span><p>${escapeHtml(warning)}</p></div>`).join('')}
          </div>
          <div class="column-table">
            <div class="column-row column-head"><span>字段</span><span>类型</span><span>均值 / 示例</span><span>范围</span></div>
            ${dataset.columns.map((column) => {
              const stats = dataset.numeric_columns[column];
              return `<div class="column-row"><strong>${escapeHtml(column)}</strong><span>${stats ? '数值' : '分类'}</span><span>${stats ? stats.mean : '文本'}</span><span>${stats ? `${stats.min} – ${stats.max}` : '—'}</span></div>`;
            }).join('')}
          </div>
          <div class="clean-actions">
            <div><strong>生成清洗版本</strong><p>原数据保留，清洗结果成为新版本。</p></div>
            <button type="button" class="button-secondary" data-clean-data="remove_duplicates">去重</button>
            <button type="button" class="button-primary" data-clean-data="all">去重并填充缺失</button>
          </div>
        </section>
        <aside class="literature-side">
          <section class="quality-panel">
            <h2>数据入口</h2>
            <div class="quality-line"><span>当前文件</span><strong>${escapeHtml(dataset.filename || 'data.csv')}</strong></div>
            <div class="quality-line"><span>样本量</span><strong>${dataset.row_count} 行</strong></div>
            <div class="upload-zone">
              <input type="file" id="csv-file" accept=".csv,text/csv">
              <label for="csv-file">${icon('upload')}换一份 CSV 试试</label>
              <p>第一行是字段名；不会上传真实个人数据。</p>
            </div>
          </section>
          <section class="correlation-panel">
            <h2>分析约定</h2>
            <p class="body-copy">缺失值处理、样本量和聚合方式都会影响结论。NovaFlow 会把这些假设与图表一起保存。</p>
          </section>
        </aside>
      </div>` : state.dataMode === 'history' ? `
      <section class="history-sheet">
        <div class="panel-heading"><div><h2>数据版本</h2><p>每次清洗生成新版本，不覆盖原始数据</p></div></div>
        <div class="version-timeline">
          <article class="version-card is-current"><span>V${dataset.version || 1}</span><div><strong>${escapeHtml(dataset.filename || '当前数据')}</strong><p>${dataset.row_count} 行 · 质量分 ${dataset.quality?.score ?? '—'}</p></div></article>
          ${(dataset.transform_log || []).map((item, index) => `<article class="version-card"><span>步骤 ${index + 1}</span><div><strong>${escapeHtml(item.operation)}</strong><p>影响 ${item.affected_rows} 行</p></div></article>`).join('')}
        </div>
        <div class="assumption-box">
          <strong>当前清洗假设</strong>
          ${(dataset.assumptions || ['原始数据未修改', '分析只基于当前版本']).map((item) => `<p>${escapeHtml(item)}</p>`).join('')}
        </div>
      </section>` : `
      <div class="data-layout">
      <section class="chart-panel">
        <div class="chart-header">
          <div><h2>${escapeHtml(dataset.chart?.title || '分组均值')}</h2><p>较大的柱表示该组均值更高，不表示因果关系。</p></div>
          <button type="button" class="button-secondary" data-download-csv>导出数据</button>
        </div>
        <div class="bar-chart">
          ${(dataset.chart?.labels || []).map((label, index) => {
            const value = dataset.chart.values[index];
            const max = Math.max(...dataset.chart.values, 1);
            const height = Math.round((value / max) * 82);
            return `<div class="bar-column" style="--bar-height:${height}"><b>${value}</b><i style="height:${height}%"></i><span>${escapeHtml(label)}</span></div>`;
          }).join('')}
        </div>
      </section>
      <aside class="literature-side">
        <section class="correlation-panel">
          <h2>变量关系</h2>
          <div class="correlation-value">
            <strong>${correlation ?? '—'}</strong>
            <span>${dataset.correlation?.columns?.join(' × ') || '等待数值列'}</span>
          </div>
          <div class="insight-card">
            <p>相关不等于因果。这里只说明样本中两个变量同步变化的程度。</p>
            <span>方法说明会随数据更新。</span>
          </div>
          <div class="quality-line"><span>${escapeHtml(scoreColumn || '数值字段')} 均值</span><strong>${score?.mean ?? '—'}</strong></div>
          <div class="quality-line"><span>均值中位数</span><strong>${score?.median ?? '—'}</strong></div>
        </section>
      </aside>
    </div>`}`;
}

function resetExperimentProtocolForDataset(dataset) {
  const numericNames = Object.keys(dataset?.numeric_columns || {});
  state.experimentProtocol = {
    ...state.experimentProtocol,
    confirmed: false,
    version: '',
    confirmedAt: '',
    chart_x: dataset?.columns?.[0] || '',
    chart_y: numericNames.at(-1) || '',
  };
}

function experimentProtocolReady() {
  if (state.experimentProtocol.confirmed) return true;
  toast('请先确认实验类型、重复单位、缺失/异常处理和分析方法。');
  const card = $('#experiment-protocol-form');
  card?.scrollIntoView({ behavior: 'smooth', block: 'center' });
  card?.classList.remove('is-attention');
  requestAnimationFrame(() => card?.classList.add('is-attention'));
  return false;
}

function renderExperimentProtocolCard(dataset, columns, numericNames) {
  if (!dataset) {
    return `<section class="experiment-protocol-card"><div><span class="action-kicker">分析口径</span><h2>先导入数据，再确认分析口径</h2><p>清洗、计算和报告必须建立在明确的实验设计上。</p></div></section>`;
  }
  const protocol = state.experimentProtocol;
  const option = (value, label, current) => `<option value="${escapeAttr(value)}" ${current === value ? 'selected' : ''}>${escapeHtml(label)}</option>`;
  return `
    <section class="experiment-protocol-card ${protocol.confirmed ? 'is-confirmed' : 'is-pending'}">
      <header>
        <div><span class="action-kicker">分析口径</span><h2>${protocol.confirmed ? `已确认 · ${escapeHtml(protocol.version)}` : '先确认这次实验怎么分析'}</h2><p>${protocol.confirmed ? `确认于 ${escapeHtml(protocol.confirmedAt)}。未重新确认前，数据版本和计算参数保持锁定。` : '确认前只能查看原始数据；清洗、拟合、不确定度和报告生成会被阻止。'}</p></div>
        <span class="tag ${protocol.confirmed ? '' : 'is-warm'}">${protocol.confirmed ? '可计算' : '待确认'}</span>
      </header>
      <form id="experiment-protocol-form" class="experiment-protocol-form">
        <label><span>1. 实验类型</span><select id="protocol-experiment-type" required><option value="">请选择</option>${[
          ['physics', '物理实验'], ['chemistry', '化学实验'], ['biology', '生物/医学实验'],
          ['engineering', '工程/计算机实验'], ['math_modeling', '数学建模'], ['other', '其他实验'],
        ].map(([value, label]) => option(value, label, protocol.experiment_type)).join('')}</select></label>
        <label><span>2. 样本单位</span><input id="protocol-sample-unit" required maxlength="80" value="${escapeAttr(protocol.sample_unit)}" placeholder="例如：同一试样 / 每位受试者 / 每次独立实验"></label>
        <label><span>单位 / 量纲</span><input id="protocol-unit-note" required maxlength="120" value="${escapeAttr(protocol.unit_note)}" placeholder="例如：时间 s，长度 cm，成绩 分"></label>
        <label><span>重复单位</span><select id="protocol-replicate-unit" required><option value="">请选择</option>${[
          ['same_sample', '同一样本重复测量'], ['biological', '生物学独立重复'],
          ['technical', '技术重复'], ['single', '不设重复'],
        ].map(([value, label]) => option(value, label, protocol.replicate_unit)).join('')}</select></label>
        <label><span>3. 缺失值处理</span><select id="protocol-missing-strategy" required><option value="">请选择</option>${[
          ['stop', '保留缺失并停止计算'], ['drop_rows', '删除含缺失的行'],
          ['mean', '数值列用均值填补'], ['median', '数值列用中位数填补'],
        ].map(([value, label]) => option(value, label, protocol.missing_strategy)).join('')}</select></label>
        <label><span>异常值处理</span><select id="protocol-outlier-strategy" required><option value="">请选择</option>${[
          ['none', '不处理，只报告'], ['flag_iqr', 'IQR 标记，不删除'],
          ['remove_iqr_rows', 'IQR 识别后删除整行'],
        ].map(([value, label]) => option(value, label, protocol.outlier_strategy)).join('')}</select></label>
        <label><span>重复行</span><select id="protocol-duplicate-strategy" required><option value="">请选择</option>${[
          ['keep_first', '完全重复只保留第一条'], ['stop', '检测到重复就停止'],
        ].map(([value, label]) => option(value, label, protocol.duplicate_strategy || '')).join('')}</select></label>
        <label><span>4. 不确定度口径</span><select id="protocol-uncertainty-mode" required><option value="">请选择</option>${[
          ['a', '仅 A 类'], ['b', '仅 B 类'], ['combined', 'A、B 类合成'],
          ['not_applicable', '本实验不计算不确定度'],
        ].map(([value, label]) => option(value, label, protocol.uncertainty_mode)).join('')}</select></label>
        <label><span>5. 分析方法</span><select id="protocol-analysis-method" required><option value="">请选择</option>${[
          ['descriptive', '描述统计'], ['linear_fit', '线性拟合'],
          ['uncertainty', '不确定度分析'], ['combined', '拟合 + 不确定度'],
        ].map(([value, label]) => option(value, label, protocol.analysis_method)).join('')}</select></label>
        <label><span>数值归一化</span><select id="protocol-normalization"><option value="none" ${protocol.normalization === 'none' ? 'selected' : ''}>不归一化</option><option value="minmax" ${protocol.normalization === 'minmax' ? 'selected' : ''}>Min–Max 归一化</option></select></label>
        <label><span>6. 图表类型</span><select id="protocol-chart-type">${[
          ['bar', '柱状图'], ['line', '折线图'], ['scatter', '散点图'], ['pie', '饼图'],
        ].map(([value, label]) => option(value, label, protocol.chart_type)).join('')}</select></label>
        <label><span>图表横轴</span><select id="protocol-chart-x">${columns.map((name) => option(name, name, protocol.chart_x)).join('')}</select></label>
        <label><span>图表纵轴</span><select id="protocol-chart-y">${numericNames.map((name) => option(name, name, protocol.chart_y)).join('')}</select></label>
        <label><span>报告模板</span><select id="protocol-report-template">${option('general', '通用实验报告结构', protocol.report_template)}${option('teacher', '使用已导入的教师模板', protocol.report_template)}</select></label>
        <label class="protocol-confirm-line"><input id="protocol-ack" type="checkbox" ${protocol.confirmed ? 'checked' : ''} required><span>我已核对上述口径与数据列，确认这些选择适用于本次实验。</span></label>
        <div class="protocol-actions"><button type="submit" class="button-primary">${protocol.confirmed ? '重新确认并生成新口径版本' : '确认分析口径'}</button>${protocol.confirmed ? '<span class="tag">数据版本已绑定</span>' : ''}</div>
      </form>
    </section>`;
}

function confirmExperimentProtocol(form) {
  const protocol = {
    confirmed: true,
    version: `P-${Date.now().toString(36).toUpperCase()}`,
    confirmedAt: new Date().toLocaleString('zh-CN', { hour12: false }),
    experiment_type: $('#protocol-experiment-type')?.value || '',
    sample_unit: $('#protocol-sample-unit')?.value.trim() || '',
    unit_note: $('#protocol-unit-note')?.value.trim() || '',
    replicate_unit: $('#protocol-replicate-unit')?.value || '',
    missing_strategy: $('#protocol-missing-strategy')?.value || '',
    outlier_strategy: $('#protocol-outlier-strategy')?.value || '',
    duplicate_strategy: $('#protocol-duplicate-strategy')?.value || '',
    uncertainty_mode: $('#protocol-uncertainty-mode')?.value || '',
    analysis_method: $('#protocol-analysis-method')?.value || '',
    normalization: $('#protocol-normalization')?.value || 'none',
    chart_type: $('#protocol-chart-type')?.value || 'bar',
    chart_x: $('#protocol-chart-x')?.value || '',
    chart_y: $('#protocol-chart-y')?.value || '',
    report_template: $('#protocol-report-template')?.value || 'general',
  };
  const required = [
    'experiment_type', 'sample_unit', 'unit_note', 'replicate_unit', 'missing_strategy',
    'outlier_strategy', 'duplicate_strategy', 'uncertainty_mode', 'analysis_method',
  ];
  if (required.some((key) => !protocol[key])) {
    toast('还有未确认的分析口径，请补全后再提交。');
    return;
  }
  if (protocol.report_template === 'teacher' && !state.experimentTemplateText.trim()) {
    toast('还没有导入教师模板，请先导入模板，或改用通用报告结构。');
    return;
  }
  if (!$('#protocol-ack')?.checked) {
    toast('请勾选确认项。');
    return;
  }
  state.experimentProtocol = protocol;
  state.experimentChartType = protocol.chart_type;
  state.experimentXColumn = protocol.chart_x;
  state.experimentYColumn = protocol.chart_y;
  state.experimentUncertainty = null;
  state.experimentFit = null;
  state.experimentReport = '';
  if (state.experimentDataset) {
    state.experimentDataset = {
      ...state.experimentDataset,
      protocol_version: protocol.version,
      protocol_snapshot: { ...protocol },
      history: [
        ...(state.experimentDataset.history || []),
        {
          version: protocol.version,
          confirmed_at: protocol.confirmedAt,
          operations: ['protocol_confirmed'],
          protocol: { ...protocol },
        },
      ],
    };
  }
  render();
  toast(`分析口径已确认，版本 ${protocol.version}。`);
}

function renderProject() {
  const project = state.data.project;
  const counts = project.evidence.reduce((result, item) => {
    result[item.kind] = (result[item.kind] || 0) + 1;
    return result;
  }, {});
  return `
    ${pageHead('把分散的学习行为，收束成一个可核验项目。', '课程笔记、论文证据、作答记录与数据版本都汇入同一条证据链。')}
    ${sectionTabs(
      [['project', '材料总览'], ['agent', '整理步骤']],
      state.workflowMode,
      'data-workflow-mode',
    )}
    <section class="project-hero">
      <div>
        <span class="tag">当前项目</span>
        <h2>${escapeHtml(project.title)}</h2>
        <p>${escapeHtml(project.goal)}</p>
        <div class="project-actions">
          <button type="button" class="button-primary" data-workflow-mode="agent">${icon('spark')}整理研究材料</button>
          <button type="button" class="button-secondary" data-download-report>下载项目报告</button>
        </div>
      </div>
      <div class="project-metrics">
        <div><strong>${project.evidence_count}</strong><span>证据节点</span></div>
        <div><strong>${counts.paper || 0}</strong><span>论文</span></div>
        <div><strong>${counts.attempt || 0}</strong><span>作答</span></div>
        <div><strong>${project.artifacts.length}</strong><span>产物</span></div>
      </div>
    </section>
    <div class="project-layout">
      <section class="evidence-chain">
        <div class="panel-heading"><div><h2>证据链</h2><p>每个节点都保留来源与产生时间</p></div><span class="tag">${project.evidence.length} 个节点</span></div>
        <div class="chain-list">
          ${project.evidence.slice(0, 10).map((item, index) => `
            <article class="chain-node">
              <span class="chain-index">${String(index + 1).padStart(2, '0')}</span>
              <div>
                <span class="tag">${escapeHtml(chainLabel(item.kind))}</span>
                <h3>${escapeHtml(item.title)}</h3>
                <p>${escapeHtml(item.source)}</p>
              </div>
              <small>${escapeHtml(item.created_at)}</small>
            </article>`).join('')}
        </div>
      </section>
      <aside class="project-side">
        <section class="project-gaps">
          <h2>研究缺口</h2>
          ${project.gaps.map((gap) => `<p>${escapeHtml(gap)}</p>`).join('')}
        </section>
        <section class="project-artifacts">
          <h2>项目产物</h2>
          ${project.artifacts.length ? project.artifacts.map((item) => `<div><span class="tag">${escapeHtml(chainLabel(item.kind))}</span><strong>${escapeHtml(item.title)}</strong><small>${escapeHtml(item.source)}</small></div>`).join('') : '<p class="empty-row">运行学习包或 Agent 后，这里会出现产物。</p>'}
        </section>
      </aside>
    </div>`;
}

function chainLabel(kind) {
  return {
    course_note: '课程笔记',
    paper: '论文',
    paper_note: '阅读笔记',
    attempt: '作答',
    review: '复习',
    data: '实验数据',
    study_pack: '学习包',
    workflow_task: 'Agent 任务',
    career_project: '学习成果摘要',
  }[kind] || kind;
}

function renderWorkflow() {
  if (state.workflowMode === 'project') return renderProject();
  const workflow = state.workflow;
  const copy = mergedPreferences(state.preferences).view_copy?.workflow || {};
  const heroTitle = copy.title?.trim() || '先检查材料，再开始写。';
  const heroSubtitle = copy.subtitle?.trim()
    || '选择论文综述或课程复习，系统只基于当前文献库、笔记、作答和数据记录生成来源清单、缺口和下一步任务。';
  const steps = workflow?.steps || [
    { label: '读取文献库与阅读笔记', status: 'pending', detail: '等待开始' },
    { label: '检查来源可核验性', status: 'pending', detail: '等待开始' },
    { label: '生成可执行整理清单', status: 'pending', detail: '等待开始' },
  ];
  return `
    <div class="feature-purpose"><strong>这页解决什么</strong><p>课程小组作业最耗时间的常常不是“写”，而是确认资料够不够、来源能不能回查、下一步谁做什么。这里把已有文献、笔记、作答和数据版本整理成可核验的材料清单；没有来源时明确标缺口。</p></div>
    ${sectionTabs(
      [['project', '材料总览'], ['agent', '整理步骤']],
      state.workflowMode,
      'data-workflow-mode',
    )}
    <div class="workflow-hero">
      <div>
        <span class="action-kicker">研究材料整理</span>
        ${copy.title_visible === true ? `<h1>${escapeHtml(heroTitle)}</h1>` : ''}
        ${copy.subtitle_visible === true ? `<p>${escapeHtml(heroSubtitle)}</p>` : ''}
      </div>
      <form class="workflow-controls" id="workflow-form">
        <label for="workflow-kind">任务类型</label>
        <select id="workflow-kind">
          <option value="review">文献综述整理</option>
          <option value="course">课程复习规划</option>
        </select>
        <label for="workflow-topic">研究主题或课程</label>
        <input id="workflow-topic" value="多模态学习中的教育应用" maxlength="120">
        <button type="submit" class="button-primary">${icon('spark')}生成材料清单</button>
      </form>
    </div>
    <div class="workflow-board">
      <section class="workflow-steps">
        <div class="panel-heading"><div><h2>整理步骤</h2><p>每一步都对应当前真实数据，不使用固定示例结论</p></div></div>
        ${steps.map((step, index) => `
          <div class="workflow-step ${step.status === 'completed' ? 'is-complete' : ''}">
            <span class="step-number">${step.status === 'completed' ? '✓' : index + 1}</span>
            <div><strong>${escapeHtml(step.label)}</strong><p>${escapeHtml(step.detail)}</p></div>
          </div>`).join('')}
      </section>
      <section class="workflow-artifact">
        <h2>${workflow ? '已创建的核对任务' : '会得到什么'}</h2>
        ${workflow ? workflow.created_tasks.map((task) => `<div class="task-note">${escapeHtml(task)}</div>`).join('') : '<p class="empty-row">运行后生成阅读、比较和写作任务。</p>'}
        <div class="artifact-document">
          <h3>${escapeHtml(workflow?.artifact?.title || '研究草稿结构')}</h3>
          <span class="tag">可继续编辑</span>
          <ol>${(workflow?.artifact?.sections || ['研究问题', '方法比较', '证据与结论', '局限与下一步']).map((section) => `<li>${escapeHtml(section)}</li>`).join('')}</ol>
        </div>
      </section>
    </div>`;
}

function renderCareer() {
  if (window.GrowthArchive?.render) return window.GrowthArchive.render();
  const career = state.data.career;
  return `
    ${pageHead('把真实学习记录，整理成可核验的学习成果总结。', '用于课程汇报、作品集、奖学金材料或实习申请；只整理已有证据，不替学生虚构项目。')}
    <div class="feature-purpose"><strong>这个模块到底解决什么</strong><p>学生做完课设、复习或实验后，往往找不到“我到底做了什么”的可回查材料。这里把笔记、作答、任务和数据操作整理成带来源的成果摘要，可导出后继续改写，不会自动包装成不存在的经历。</p></div>
    ${renderAchievementDashboard(state.achievements)}
    <div class="career-layout is-single">
      <section class="career-project-panel">
        <div class="panel-heading"><div><h2>学习成果总结与导出</h2><p>输入这次整理的主题，系统从真实记录中找来源并生成摘要。导出前请核对“来源”一栏。</p></div></div>
        <form id="career-form" class="career-form">
          <input id="career-title" value="课程学习成果总结" maxlength="120" placeholder="例如：数据结构课程设计学习成果">
          <button class="button-primary" type="submit">生成成果摘要</button>
        </form>
        ${career.projects.length ? career.projects.map((project) => `
          <article class="career-project">
            <div class="panel-heading"><div><h3>${escapeHtml(project.title)}</h3><p>${project.evidence_count} 条来源证据</p></div><div class="career-project-actions"><span class="tag">待核对</span><button type="button" class="button-text" data-export-career="${escapeAttr(project.project_id)}">导出摘要</button></div></div>
            <ul>${project.bullets.map((bullet) => `<li>${escapeHtml(bullet)}</li>`).join('')}</ul>
            <details><summary>查看来源</summary>${project.evidence.map((item) => `<p><strong>${escapeHtml(item.title)}</strong><span>${escapeHtml(item.source)}</span></p>`).join('')}</details>
          </article>`).join('') : `<div class="empty-state-large">${icon('portfolio')}<strong>还没有学习成果摘要</strong><p>先在资料页保存一条笔记，再回来生成。</p></div>`}
      </section>
    </div>`;
}

function renderAchievementDashboard(summary) {
  if (!summary?.metrics) {
    return '<section class="achievement-empty"><p>正在整理你的学习记录…</p></section>';
  }
  const metrics = summary.metrics;
  return `
    <section class="achievement-dashboard">
      <div class="panel-heading">
        <div><h2>学习成就</h2><p>只记录真实使用：阅读、专注、任务、作答和连续学习</p></div>
        <span class="tag">${metrics.streak_days} 天连续</span>
      </div>
      <div class="achievement-metrics">
        <div><strong>${Number(metrics.reading_chars || 0).toLocaleString('zh-CN')}</strong><span>实际浏览页字数</span></div>
        <div><strong>${metrics.reading_documents}</strong><span>实际阅读资料</span></div>
        <div><strong>${metrics.usage_minutes}</strong><span>站内使用分钟</span></div>
        <div><strong>${metrics.focus_minutes}</strong><span>专注分钟</span></div>
        <div><strong>${metrics.tasks_completed}</strong><span>完成任务</span></div>
        <div><strong>${metrics.attempts_total}</strong><span>练习作答</span></div>
      </div>
      <div class="achievement-grid">
        ${summary.achievements.map((item, index) => `
          <article class="achievement-card" data-level="${item.level}">
            <div><span class="achievement-order">${String(index + 1).padStart(2, '0')}</span><strong>${escapeHtml(item.name)}</strong><span>Lv.${item.level}</span></div>
            <div class="achievement-stars" aria-label="等级 ${item.level} 星">${Array.from({ length: 5 }, (_, starIndex) => `<span class="${starIndex < item.level ? 'is-filled' : ''}">★</span>`).join('')}</div>
            <div class="achievement-progress"><i style="width:${item.progress}%"></i></div>
            <p>${Number(item.value).toLocaleString('zh-CN')} / ${Number(item.target).toLocaleString('zh-CN')} ${escapeHtml(item.unit)}</p>
          </article>`).join('')}
      </div>
    </section>`;
}

async function askQuestion(question) {
  const text = (question || '').trim();
  if (!text) return;
  const docId = state.qaDocumentId || state.libraryDocs[0]?.document_id;
  if (!docId) {
    toast('先导入并选中一本教材。');
    return;
  }
  state.qaThread.push({ role: 'user', text });
  state.qaBusy = true;
  state.qaCitations = [];
  state.qaExternal = [];
  render();
  const thread = $('#chat-thread');
  if (thread) thread.scrollTop = thread.scrollHeight;
  try {
    const result = await api(
      `/api/v1/library/documents/${encodeURIComponent(docId)}/qa`,
      { method: 'POST', body: JSON.stringify({ question: text }) },
    );
    state.qaThread.push({
      role: 'assistant',
      text: result.answer || '',
      citations: result.citations || [],
      external: result.external || [],
      mode: result.mode,
      warning: result.warning,
    });
    state.qaCitations = result.citations || [];
    state.qaExternal = result.external || [];
  } catch (error) {
    state.qaThread.push({
      role: 'assistant',
      text: `检索失败：${error.message}`,
    });
  } finally {
    state.qaBusy = false;
    render();
    const scrolled = $('#chat-thread');
    if (scrolled) scrolled.scrollTop = scrolled.scrollHeight;
  }
}

async function handleAnswerAction(kind) {
  const answer = [...state.messages].reverse().find((message) => message.role === 'assistant' && message.citations?.length);
  if (!answer) {
    toast('先完成一次带引用的提问。');
    return;
  }
  if (kind === 'practice') {
    setView('practice');
    return;
  }
  if (kind === 'study-pack') {
    closeOverlay();
    await createStudyPack();
    return;
  }
  const source = answer.citations[0]?.citation || '';
  const title = kind === 'note' ? '课程问答笔记' : '完成一次资料复习';
  try {
    await api('/api/v1/demo/actions', {
      method: 'POST',
      body: JSON.stringify({
        kind,
        title,
        content: answer.text,
        source,
      }),
    });
    await loadBootstrap({ preserveView: true });
    toast(kind === 'note' ? '笔记已保存，并保留来源。' : '已加入今日任务。');
  } catch (error) {
    toast(error.message);
  }
}

async function createStudyPack() {
  const documentId = state.citations[0]?.document_id || [...state.knowledgeSourceIds][0];
  if (!documentId) {
    toast('先选择至少一份课程资料。');
    return;
  }
  try {
    const pack = await api('/api/v1/demo/study-packs', {
      method: 'POST',
      body: JSON.stringify({ document_id: documentId }),
    });
    state.data.practice.questions.push(...pack.questions);
    state.data.flashcards.push(...pack.flashcards);
    pack.tasks.forEach((title, index) => {
      if (!state.data.tasks.some((task) => task.title === title)) {
        state.data.tasks.unshift({
          id: `pack-task-${Date.now()}-${index}`,
          title,
          source: '学习包',
          status: 'open',
        });
      }
    });
    state.data.today.stats.due_tasks = state.data.tasks.filter(
      (task) => task.status === 'open',
    ).length;
    state.data.project.artifacts.unshift({
      kind: 'study_pack',
      title: pack.title,
      source: pack.citations[0].citation,
    });
    openOverlay(`
      <div class="overlay-head">
        <div><span class="tag">已加入学习空间</span><h2>${escapeHtml(pack.title)}</h2><p>3 道题 · ${pack.flashcards.length} 张卡片 · ${pack.tasks.length} 个任务 · 1 条来源</p></div>
        <button type="button" class="icon-close" data-close-overlay aria-label="关闭">${icon('close')}</button>
      </div>
      <div class="study-pack-preview">
        <div>
          <strong>核心概念</strong>
          <div class="paper-tags">${pack.concepts.map((item) => `<span class="tag">${escapeHtml(item)}</span>`).join('')}</div>
        </div>
        <blockquote>${escapeHtml(pack.summary)}</blockquote>
        <p>依据：${escapeHtml(pack.citations[0].citation)}</p>
      </div>
      <div class="overlay-actions">
        <button type="button" class="button-secondary" data-view-jump="workflow" data-close-overlay>查看项目证据</button>
        <button type="button" class="button-primary" data-view-jump="practice" data-close-overlay>开始第一道题</button>
      </div>
    `, 'study-pack-overlay');
    toast('学习包已生成并加入练习与今日任务。');
  } catch (error) {
    toast(error.message);
  }
}

function openCitation(chunkId) {
  const citation = state.citations.find((item) => item.chunk_id === chunkId);
  if (!citation) return;
  openOverlay(`
    <div class="overlay-head">
      <div><span class="tag">原文依据</span><h2>${escapeHtml(citation.filename)}</h2><p>第 ${citation.page ?? '—'} 页 · ${escapeHtml(citation.citation)}</p></div>
      <button type="button" class="icon-close" data-close-overlay aria-label="关闭">${icon('close')}</button>
    </div>
    <div class="source-reader">
      <p>${escapeHtml(citation.quote)}</p>
    </div>
    <div class="overlay-actions">
      <button type="button" class="button-secondary" data-answer-action="note">保存为笔记</button>
      <button type="button" class="button-primary" data-close-overlay>返回对话</button>
    </div>
  `, 'source-overlay');
}

async function generateLiteratureReview() {
  try {
    state.literatureMatrix = await api('/api/v1/demo/literature/review', {
      method: 'POST',
    });
    state.literatureMode = 'review';
    render();
  } catch (error) {
    toast(error.message);
  }
}

async function savePaperNote() {
  const paper = state.data.literature.items.find((item) => item.paper_id === state.activePaperId);
  const content = $('#note-content')?.value.trim();
  if (!paper || !content) {
    toast('先写下一条经过核对的笔记。');
    return;
  }
  try {
    const note = await api('/api/v1/demo/literature/notes', {
      method: 'POST',
      body: JSON.stringify({
        paper_id: paper.paper_id,
        content,
        section: $('#note-section').value,
      }),
    });
    state.data.literature.notes.unshift(note);
    toast('阅读笔记已保存。');
    render();
  } catch (error) {
    toast(error.message);
  }
}

async function cleanCurrentData(mode) {
  if (!experimentProtocolReady()) return;
  const dataset = state.experimentDataset || state.dataset || state.data.dataset;
  const csvText = dataset.csv_text || [
    dataset.columns.join(','),
    ...(dataset.rows || []).map((row) => dataset.columns.map((column) => {
      const value = String(row[column] ?? '');
      return /[",\n]/.test(value) ? `"${value.replaceAll('"', '""')}"` : value;
    }).join(',')),
  ].join('\n');
  try {
    const cleaned = await api('/api/v1/learning/experiments/process', {
      method: 'POST',
      body: JSON.stringify({
        csv_text: csvText,
        filename: dataset.filename || '实验数据处理.csv',
        protocol: { ...state.experimentProtocol },
      }),
    });
    state.dataset = {
      ...cleaned.dataset,
      name: '按确认口径处理后的实验数据',
      filename: dataset.filename,
      protocol_version: cleaned.version,
      protocol_snapshot: { ...state.experimentProtocol },
      history: [
        ...(dataset.history || []),
        {
          version: cleaned.version,
          operations: cleaned.transform_log,
          protocol: { ...state.experimentProtocol },
        },
      ],
    };
    state.experimentDataset = { ...state.dataset };
    state.experimentUncertainty = null;
    state.experimentFit = null;
    state.experimentMode = 'chart';
    toast(`已按口径 ${cleaned.version} 处理，原始数据仍保留。`);
    render();
  } catch (error) {
    toast(error.message);
  }
}

async function createCareerProject() {
  const title = $('#career-title')?.value.trim();
  if (!title) return;
  try {
    const result = await api('/api/v1/demo/career/project', {
      method: 'POST',
      body: JSON.stringify({ title }),
    });
    state.data.career.projects.unshift(result.project);
    toast('学习成果摘要已从真实学习证据生成。');
    render();
  } catch (error) {
    toast(error.message);
  }
}

function exportCareerProject(projectId) {
  const project = state.data.career.projects.find((item) => item.project_id === projectId);
  if (!project) return;
  const lines = [
    `# ${project.title}`,
    "",
    "> 本摘要只整理当前账号中可回查的学习记录。提交到简历或申请材料前，请逐条核对。",
    "",
    "## 已做的事情",
    "",
    ...project.bullets.map((item) => `- ${item}`),
    "",
    "## 来源证据",
    "",
    ...project.evidence.map((item) => `- **${item.title}** · ${item.source}`),
    "",
    "## 下一步可补充",
    "",
    "- 补充一段能说明个人贡献的过程记录",
    "- 为关键结论附上原始作业、实验数据或论文链接",
  ];
  const blob = new Blob([lines.join("\n")], { type: 'text/markdown;charset=utf-8' });
  const anchor = document.createElement('a');
  anchor.href = URL.createObjectURL(blob);
  anchor.download = `${project.title || '学习成果摘要'}.md`;
  anchor.click();
  URL.revokeObjectURL(anchor.href);
}

async function toggleTask(taskId) {
  try {
    const task = await api(`/api/v1/demo/tasks/${encodeURIComponent(taskId)}/toggle`, {
      method: 'POST',
    });
    state.data.tasks = state.data.tasks.map((item) => (
      item.id === task.id ? task : item
    ));
    state.data.today.stats.due_tasks = state.data.tasks.filter(
      (item) => item.status === 'open',
    ).length;
    render();
  } catch (error) {
    toast(error.message);
  }
}

async function toggleLearningTask(taskId) {
  const task = state.legacyTasks.find((item) => item.id === taskId);
  if (!task) return;
  try {
    await api(`/api/v1/learning/tasks/${encodeURIComponent(taskId)}`, {
      method: 'PATCH',
      body: JSON.stringify({
        status: task.status === 'completed' ? 'pending' : 'completed',
      }),
    });
    await refreshLearningPlan();
    toast(task.status === 'completed' ? '任务已恢复。' : '任务已完成，日历状态已同步。');
    render();
  } catch (error) {
    toast(error.message);
  }
}

async function quickAddTask(title) {
  if (!title.trim()) return;
  try {
    const todayIso = localDateString();
    await api('/api/v1/learning/tasks', {
      method: 'POST',
      body: JSON.stringify({
        tasks: [{
          title: title.trim().slice(0, 80),
          detail: '从今日页创建',
          duration_min: 30,
          priority: 'medium',
          start_date: todayIso,
          due_date: todayIso,
          remind_at: null,
        }],
      }),
    });
    await refreshLearningPlan();
    toast('任务已加入今天，也会出现在日历中。');
    render();
  } catch (error) {
    toast(error.message);
  }
}

async function downloadProjectReport() {
  try {
    const response = await fetch('/api/v1/demo/project/report', {
      credentials: 'same-origin',
    });
    if (!response.ok) throw new Error('项目报告生成失败');
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement('a');
    anchor.href = url;
    anchor.download = 'novaflow-project.md';
    anchor.click();
    URL.revokeObjectURL(url);
    toast('项目报告已下载。');
  } catch (error) {
    toast(error.message);
  }
}

async function refreshModelProfiles() {
  try {
    const data = await api('/api/v1/learning/model-profiles');
    state.modelProfiles = data.items || [];
    const active = state.modelProfiles.find((item) => item.is_active);
    document.querySelector('#account-settings-button')?.classList.toggle('has-model', Boolean(active));
  } catch (error) {
    state.modelProfiles = [];
  }
}

function activeModelProfile() {
  return state.modelProfiles.find((item) => item.is_active && item.status === 'ok') || null;
}

async function activateModelProfile(profileId, { quiet = false } = {}) {
  const profile = state.modelProfiles.find((item) => item.id === profileId);
  if (!profile) throw new Error('模型配置不存在');
  if (profile.status !== 'ok') {
    throw new Error('这个模型还没有测试成功，请先测试连接');
  }
  await api(`/api/v1/learning/model-profiles/${encodeURIComponent(profileId)}/activate`, {
    method: 'POST',
  });
  await refreshModelProfiles();
  if (state.data) render();
  if (!quiet) toast(`已切换到 ${profile.name}。`);
  return state.modelProfiles.find((item) => item.id === profileId) || profile;
}

function aiProjectStorageKey() {
  const owner = state.user?.student_id || state.user?.user_id || 'guest';
  return `studyforge-ai-projects:${owner}`;
}

function aiArchiveStorageKey() {
  const owner = state.user?.student_id || state.user?.user_id || 'guest';
  return `studyforge-ai-archived:${owner}`;
}

function aiVisibleProjectsKey() {
  const owner = state.user?.student_id || state.user?.user_id || 'guest';
  return `studyforge-ai-visible-projects:${owner}`;
}

function openAiHandleDatabase() {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open('studyforge-ai-workspaces', 1);
    request.onerror = () => reject(request.error);
    request.onupgradeneeded = () => {
      const database = request.result;
      if (!database.objectStoreNames.contains('handles')) {
        database.createObjectStore('handles');
      }
    };
    request.onsuccess = () => resolve(request.result);
  });
}

async function saveAiDirectoryHandle(projectId, handle) {
  const database = await openAiHandleDatabase();
  await new Promise((resolve, reject) => {
    const transaction = database.transaction('handles', 'readwrite');
    transaction.objectStore('handles').put(handle, projectId);
    transaction.oncomplete = resolve;
    transaction.onerror = () => reject(transaction.error);
  });
  database.close();
}

async function restoreAiDirectoryHandles() {
  if (!('indexedDB' in window)) return;
  try {
    const database = await openAiHandleDatabase();
    await Promise.all(state.aiProjects.map((project) => new Promise((resolve) => {
      const request = database.transaction('handles').objectStore('handles').get(project.id);
      request.onsuccess = () => {
        if (request.result) state.aiDirectoryHandles[project.id] = request.result;
        resolve();
      };
      request.onerror = resolve;
    })));
    database.close();
  } catch {
    // File handles are optional and may be unavailable outside Chromium.
  }
}

function makeAiProject(name = '课程学习') {
  return {
    id: `project-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
    name: String(name || '未命名项目').trim().slice(0, 60) || '未命名项目',
    instructions: '',
    files: [],
    conversationIds: [],
    lastUsedAt: Date.now(),
    environment: 'cloud',
    permission: 'project',
    directoryName: '',
    archived: false,
  };
}

function loadAiProjects() {
  let projects = [];
  try {
    const parsed = JSON.parse(localStorage.getItem(aiProjectStorageKey()) || '[]');
    if (Array.isArray(parsed)) {
      projects = parsed
        .filter((project) => project && typeof project === 'object')
        .map((project) => ({
          id: String(project.id || makeAiProject().id),
          name: String(project.name || '未命名项目').slice(0, 60),
          instructions: String(project.instructions || '').slice(0, 12000),
          conversationIds: Array.isArray(project.conversationIds)
            ? [...new Set(project.conversationIds.map(String))]
            : [],
          lastUsedAt: Number(project.lastUsedAt) || Date.now(),
          environment: project.environment === 'device' ? 'device' : 'cloud',
          permission: ['project', 'approval', 'full'].includes(project.permission)
            ? project.permission
            : 'project',
          directoryName: String(project.directoryName || '').slice(0, 160),
          archived: project.archived === true,
          files: Array.isArray(project.files)
            ? project.files
              .filter((file) => file && file.name && typeof file.content === 'string')
              .map((file) => ({
                name: String(file.name).slice(0, 240),
                content: String(file.content).slice(0, 120000),
                size: Number(file.size) || String(file.content).length,
              }))
            : [],
        }));
    }
  } catch {
    projects = [];
  }
  state.aiProjects = projects.length ? projects : [makeAiProject()];
  if (!state.aiProjects.some((project) => project.id === state.aiProjectId && !project.archived)) {
    state.aiProjectId = state.aiProjects.find((project) => !project.archived)?.id || '';
  }
  try {
    const archived = JSON.parse(localStorage.getItem(aiArchiveStorageKey()) || '[]');
    state.aiArchivedConversationIds = new Set(
      Array.isArray(archived) ? archived.map(String) : [],
    );
  } catch {
    state.aiArchivedConversationIds = new Set();
  }
  try {
    const visibleIds = JSON.parse(localStorage.getItem(aiVisibleProjectsKey()) || '[]');
    const activeIds = new Set(
      state.aiProjects.filter((project) => !project.archived).map((project) => project.id),
    );
    state.aiVisibleProjectIds = Array.isArray(visibleIds)
      ? visibleIds.filter((id) => activeIds.has(id)).slice(0, 5)
      : [];
  } catch {
    state.aiVisibleProjectIds = [];
  }
  state.aiProjects
    .filter((project) => !project.archived)
    .forEach((project) => {
      if (
        state.aiVisibleProjectIds.length < 5
        && !state.aiVisibleProjectIds.includes(project.id)
      ) {
        state.aiVisibleProjectIds.push(project.id);
      }
    });
  persistVisibleAiProjects();
  persistAiProjects();
}

function persistVisibleAiProjects() {
  localStorage.setItem(
    aiVisibleProjectsKey(),
    JSON.stringify(state.aiVisibleProjectIds.slice(0, 5)),
  );
}

function promoteAiProjectToVisible(projectId) {
  state.aiVisibleProjectIds = [
    projectId,
    ...state.aiVisibleProjectIds.filter((id) => id !== projectId),
  ].slice(0, 5);
  persistVisibleAiProjects();
}

function visibleAiProjects() {
  const active = new Map(
    state.aiProjects
      .filter((project) => !project.archived)
      .map((project) => [project.id, project]),
  );
  const visible = state.aiVisibleProjectIds
    .map((id) => active.get(id))
    .filter(Boolean);
  if (visible.length < 5) {
    sortedAiProjects().forEach((project) => {
      if (visible.length < 5 && !visible.some((item) => item.id === project.id)) {
        visible.push(project);
      }
    });
  }
  state.aiVisibleProjectIds = visible.slice(0, 5).map((project) => project.id);
  persistVisibleAiProjects();
  return visible.slice(0, 5);
}

function persistAiProjects() {
  try {
    localStorage.setItem(aiProjectStorageKey(), JSON.stringify(state.aiProjects));
    return true;
  } catch {
    state.aiProjects = state.aiProjects.map((project) => ({
      ...project,
      files: project.files.slice(-8).map((file) => ({
        ...file,
        content: file.content.slice(0, 60000),
      })),
    }));
    try {
      localStorage.setItem(aiProjectStorageKey(), JSON.stringify(state.aiProjects));
      return true;
    } catch {
      return false;
    }
  }
}

function activeAiProject() {
  return state.aiProjects.find((project) => project.id === state.aiProjectId && !project.archived)
    || state.aiProjects.find((project) => !project.archived)
    || null;
}

function sortedAiProjects() {
  return [...state.aiProjects].filter((project) => !project.archived).sort(
    (left, right) => Number(right.lastUsedAt || 0) - Number(left.lastUsedAt || 0),
  );
}

function touchAiProject(projectId) {
  const project = state.aiProjects.find((item) => item.id === projectId);
  if (!project) return;
  project.lastUsedAt = Date.now();
  persistAiProjects();
}

function projectForConversation(conversationId) {
  return state.aiProjects.find(
    (project) => project.conversationIds?.includes(conversationId),
  ) || null;
}

function associateConversation(conversationId, projectId = state.aiProjectId) {
  if (!conversationId) return;
  const project = state.aiProjects.find((item) => item.id === projectId);
  if (!project) return;
  state.aiProjects.forEach((item) => {
    item.conversationIds = (item.conversationIds || []).filter(
      (id) => id !== conversationId,
    );
  });
  project.conversationIds = [
    conversationId,
    ...(project.conversationIds || []).filter((id) => id !== conversationId),
  ];
  touchAiProject(project.id);
}

function persistArchivedConversations() {
  localStorage.setItem(
    aiArchiveStorageKey(),
    JSON.stringify([...state.aiArchivedConversationIds]),
  );
}

function syncConversationProjects() {
  const liveIds = new Set(state.aiConversations.map((conversation) => conversation.id));
  const assigned = new Set();
  state.aiProjects.forEach((project) => {
    project.conversationIds = (project.conversationIds || []).filter((id) => (
      liveIds.has(id) && !assigned.has(id)
    ));
    project.conversationIds.forEach((id) => assigned.add(id));
  });
  const active = activeAiProject();
  state.aiConversations
    .filter((conversation) => !assigned.has(conversation.id))
    .sort((left, right) => String(left.updated_at || '').localeCompare(String(right.updated_at || '')))
    .forEach((conversation) => {
      if (!active) return;
      active.conversationIds.push(conversation.id);
    });
  persistAiProjects();
}

function aiProjectContext() {
  const project = activeAiProject();
  if (!project) return '';
  const chunks = [
    `项目名称：${project.name}`,
    `对话环境：${project.environment === 'device' ? '此计算机项目资料' : '云端对话'}`,
    `工作区权限：${project.permission === 'full' ? '完整工作区' : project.permission === 'approval' ? '每次读取前确认' : '仅当前项目资料'}`,
    project.instructions.trim()
      ? `项目说明：\n${project.instructions.trim()}`
      : '',
    ...project.files.map((file) => (
      `文件：${file.name}\n${file.content}`
    )),
  ].filter(Boolean);
  return chunks.join('\n\n---\n\n').slice(0, 29500);
}

function renderAiProjectPanel() {
  const project = activeAiProject();
  if (!project) return '';
  return `
    <section class="ai-project-panel">
      <div class="ai-project-select-row">
        <label><span class="action-kicker">工作项目</span><select id="ai-project-select" aria-label="选择项目">${state.aiProjects.map((item) => `<option value="${escapeAttr(item.id)}" ${item.id === project.id ? 'selected' : ''}>${escapeHtml(item.name)}</option>`).join('')}</select></label>
        <button type="button" class="icon-button" data-ai-project-new aria-label="新建项目">＋</button>
      </div>
      <details class="ai-project-context" ${state.aiProjectFilesOpen ? 'open' : ''}>
        <summary><span>${project.files.length ? `${project.files.length} 份项目资料` : '导入项目资料'}</span><small>可选择桌面文件或整个文件夹</small></summary>
        <textarea id="ai-project-instructions" data-ai-project-id="${escapeAttr(project.id)}" rows="3" maxlength="12000" placeholder="项目说明：技术栈、目标、代码规范或本次任务背景">${escapeHtml(project.instructions)}</textarea>
        <div class="ai-project-actions">
          <button type="button" class="button-secondary" data-ai-project-files>选择文件</button>
          <button type="button" class="button-text" data-ai-project-folder>导入文件夹</button>
          ${project.files.length ? '<button type="button" class="button-text" data-ai-clear-project-files>清空资料</button>' : ''}
        </div>
        <input id="ai-project-files" type="file" multiple hidden accept=".txt,.md,.markdown,.csv,.tsv,.json,.yaml,.yml,.xml,.html,.css,.js,.jsx,.ts,.tsx,.py,.java,.c,.h,.cpp,.hpp,.cs,.go,.rs,.sql,.sh,.ps1,.tex,.r,.m">
        <input id="ai-project-folder" type="file" webkitdirectory directory multiple hidden>
        ${project.files.length ? `<div class="ai-project-file-list">${project.files.map((file, index) => `<div><span><strong>${escapeHtml(file.name)}</strong><small>${Math.max(1, Math.round(file.size / 1024))} KB</small></span><button type="button" data-ai-remove-project-file="${index}" aria-label="移除 ${escapeAttr(file.name)}">×</button></div>`).join('')}</div>` : '<p class="ai-project-hint">建议导入源码、Markdown、CSV 和纯文本。PDF/Word 可先在资料知识库解析，避免把二进制文件误当源码。</p>'}
      </details>
    </section>`;
}

async function importAiProjectFiles(fileList, fromFolder = false) {
  const project = activeAiProject();
  if (!project || !fileList?.length) return;
  const supported = /\.(txt|md|markdown|csv|tsv|json|ya?ml|xml|html|css|m?js|jsx|tsx?|py|java|c|h|cpp|hpp|cs|go|rs|sql|sh|ps1|tex|r)$/i;
  const maxFiles = fromFolder ? 80 : 30;
  const maxSingleBytes = 400 * 1024;
  const maxProjectChars = 650000;
  let imported = 0;
  let skipped = 0;
  let projectChars = project.files.reduce(
    (total, file) => total + String(file.content || '').length,
    0,
  );
  for (const file of [...fileList].slice(0, maxFiles)) {
    if (!supported.test(file.name) || file.size > maxSingleBytes) {
      skipped += 1;
      continue;
    }
    const content = await file.text();
    if (projectChars + content.length > maxProjectChars) {
      skipped += 1;
      continue;
    }
    const name = String(file.webkitRelativePath || file.name).slice(0, 240);
    const next = {
      name,
      content: content.slice(0, 120000),
      size: file.size,
    };
    const existingIndex = project.files.findIndex((item) => item.name === name);
    if (existingIndex >= 0) {
      projectChars -= String(project.files[existingIndex].content || '').length;
    }
    if (existingIndex >= 0) project.files[existingIndex] = next;
    else project.files.push(next);
    projectChars += content.length;
    imported += 1;
  }
  const persisted = persistAiProjects();
  state.aiProjectFilesOpen = true;
  render();
  toast(imported
    ? `已导入 ${imported} 份项目资料${skipped ? `，跳过 ${skipped} 个不支持、过大或超出项目上限的文件` : ''}。${persisted ? '' : '浏览器存储空间不足，已压缩为部分资料。'}`
    : '没有可导入的文本或源码文件。PDF/Word 请先在资料知识库中解析。');
}

async function importAiDirectoryHandle(directoryHandle, project = activeAiProject()) {
  if (!directoryHandle || !project) return;
  const supported = /\.(txt|md|markdown|csv|tsv|json|ya?ml|xml|html|css|m?js|jsx|tsx?|py|java|c|h|cpp|hpp|cs|go|rs|sql|sh|ps1|tex|r)$/i;
  const entries = [];
  const walk = async (handle, prefix = '') => {
    for await (const [name, child] of handle.entries()) {
      if (entries.length >= 80) return;
      const path = prefix ? `${prefix}/${name}` : name;
      if (child.kind === 'directory') {
        if (!name.startsWith('.')) await walk(child, path);
      } else if (supported.test(name)) {
        entries.push({ name: path, handle: child });
      }
    }
  };
  await walk(directoryHandle);
  let imported = 0;
  let totalChars = project.files.reduce((sum, file) => sum + String(file.content || '').length, 0);
  for (const entry of entries) {
    try {
      const file = await entry.handle.getFile();
      if (file.size > 400 * 1024) continue;
      const content = (await file.text()).slice(0, 120000);
      if (totalChars + content.length > 650000) break;
      const next = { name: entry.name.slice(0, 240), content, size: file.size };
      const index = project.files.findIndex((item) => item.name === next.name);
      if (index >= 0) project.files[index] = next;
      else project.files.push(next);
      totalChars += content.length;
      imported += 1;
    } catch {
      // A single unreadable file should not block the workspace.
    }
  }
  project.directoryName = directoryHandle.name;
  project.environment = 'device';
  persistAiProjects();
  render();
  toast(`已连接「${directoryHandle.name}」${imported ? `，读取 ${imported} 份文本资料` : ''}。`);
}

async function connectAiWorkspaceDirectory() {
  const project = activeAiProject();
  if (!project) return;
  if (typeof window.showDirectoryPicker !== 'function') {
    toast('当前浏览器不支持可写文件夹，请使用最新版 Chrome 或 Edge。');
    return;
  }
  try {
    const directoryHandle = await window.showDirectoryPicker({ mode: 'readwrite' });
    state.aiDirectoryHandles[project.id] = directoryHandle;
    await saveAiDirectoryHandle(project.id, directoryHandle);
    await importAiDirectoryHandle(directoryHandle, project);
  } catch (error) {
    if (error?.name !== 'AbortError') toast(`连接文件夹失败：${error.message}`);
  }
}

function openAiConversationMenu(conversationId, x, y) {
  $('.ai-conversation-menu')?.remove();
  state.aiConversationMenuId = conversationId;
  const menu = document.createElement('div');
  menu.className = 'ai-conversation-menu';
  menu.style.left = `${Math.min(window.innerWidth - 180, Math.max(8, x))}px`;
  menu.style.top = `${Math.min(window.innerHeight - 130, Math.max(8, y))}px`;
  menu.innerHTML = `
    <button type="button" data-ai-rename-conversation="${escapeAttr(conversationId)}">${icon('edit')}重命名</button>
    <button type="button" data-ai-archive-conversation="${escapeAttr(conversationId)}">${icon('folder')}归档</button>
    <button type="button" class="is-danger" data-ai-delete-conversation="${escapeAttr(conversationId)}">${icon('trash')}删除</button>`;
  document.body.appendChild(menu);
}

function openAiProjectMenu(projectId, x, y) {
  $('.ai-conversation-menu')?.remove();
  const menu = document.createElement('div');
  menu.className = 'ai-conversation-menu';
  menu.style.left = `${Math.min(window.innerWidth - 180, Math.max(8, x))}px`;
  menu.style.top = `${Math.min(window.innerHeight - 130, Math.max(8, y))}px`;
  menu.innerHTML = `
    <button type="button" data-ai-rename-project="${escapeAttr(projectId)}">${icon('edit')}重命名</button>
    <button type="button" data-ai-archive-project="${escapeAttr(projectId)}">${icon('folder')}归档项目</button>
    <button type="button" class="is-danger" data-ai-delete-project="${escapeAttr(projectId)}">${icon('trash')}删除项目</button>`;
  document.body.appendChild(menu);
}

function archiveAiConversation(conversationId) {
  state.aiArchivedConversationIds.add(conversationId);
  if (state.aiConversationId === conversationId) {
    state.aiConversationId = '';
    state.aiMessages = [];
  }
  persistArchivedConversations();
  render();
  toast('对话已归档。');
}

function archiveAiProject(projectId) {
  const project = state.aiProjects.find((item) => item.id === projectId);
  if (!project) return;
  project.archived = true;
  state.aiVisibleProjectIds = state.aiVisibleProjectIds.filter((id) => id !== projectId);
  visibleAiProjects();
  if (state.aiProjectId === projectId) {
    const fallback = sortedAiProjects()[0];
    state.aiProjectId = fallback?.id || '';
    state.aiConversationId = '';
    state.aiMessages = [];
  }
  persistAiProjects();
  persistVisibleAiProjects();
  render();
  toast(`项目「${project.name}」已归档。`);
}

async function deleteAiProject(projectId) {
  const project = state.aiProjects.find((item) => item.id === projectId);
  if (!project || !window.confirm(`删除项目「${project.name}」及其中的全部对话？`)) return;
  try {
    for (const conversationId of project.conversationIds || []) {
      await api(`/api/v1/learning/ai/conversations/${encodeURIComponent(conversationId)}`, {
        method: 'DELETE',
      }).catch(() => {});
    }
    state.aiConversations = state.aiConversations.filter(
      (conversation) => !(project.conversationIds || []).includes(conversation.id),
    );
    state.aiProjects = state.aiProjects.filter((item) => item.id !== projectId);
    state.aiVisibleProjectIds = state.aiVisibleProjectIds.filter((id) => id !== projectId);
    if (!state.aiProjects.length) state.aiProjects = [makeAiProject()];
    if (state.aiProjectId === projectId) {
      state.aiProjectId = sortedAiProjects()[0]?.id || state.aiProjects[0]?.id || '';
      state.aiConversationId = '';
      state.aiMessages = [];
    }
    persistAiProjects();
    persistVisibleAiProjects();
    render();
    toast('项目已删除。');
  } catch (error) {
    toast(error.message);
  }
}

function openAiRenameDialog(kind, id) {
  const isProject = kind === 'project';
  const item = isProject
    ? state.aiProjects.find((project) => project.id === id)
    : state.aiConversations.find((conversation) => conversation.id === id);
  if (!item) return;
  openOverlay(`
    <div class="overlay-head"><div><span class="tag">${isProject ? '工作项目' : '对话标题'}</span><h2>重命名</h2><p>只修改显示名称，不会移动已有内容。</p></div><button type="button" class="icon-close" data-close-overlay>${icon('close')}</button></div>
    <form id="ai-rename-form" class="ai-project-form" data-ai-rename-kind="${kind}" data-ai-rename-id="${escapeAttr(id)}">
      <label><span>名称</span><input id="ai-rename-value" maxlength="80" value="${escapeAttr(isProject ? item.name : item.title)}" required></label>
      <div class="overlay-actions"><button type="button" class="button-secondary" data-close-overlay>取消</button><button type="submit" class="button-primary">保存名称</button></div>
    </form>
  `, 'ai-rename-overlay');
  $('#ai-rename-value')?.select();
}

function openAiProjectDialog() {
  state.aiPendingProjectFiles = [];
  state.aiPendingDirectoryHandle = null;
  openOverlay(`
    <div class="overlay-head"><div><span class="tag">AI 工作项目</span><h2>选择工作文件夹</h2><p>项目资料会作为对话上下文发送。当前版本不会在后台执行电脑命令。</p></div><button type="button" class="icon-close" data-close-overlay>${icon('close')}</button></div>
    <form id="ai-project-form" class="ai-project-form">
      <label><span>项目名称</span><input id="ai-project-name" maxlength="60" placeholder="例如：数据结构课程设计" required></label>
      <label class="ai-project-folder-picker"><span>工作文件夹</span><button type="button" class="button-secondary" data-ai-pending-folder>${icon('folder')}选择文件夹</button><small id="ai-pending-folder-label">可先命名项目，也可以直接选择文件夹。</small></label>
      <input id="ai-pending-project-folder" type="file" webkitdirectory directory multiple hidden>
      <div class="overlay-actions"><button type="button" class="button-secondary" data-close-overlay>取消</button><button type="submit" class="button-primary">创建项目</button></div>
    </form>
  `, 'ai-project-overlay');
}

async function refreshAiConversations() {
  try {
    const data = await api('/api/v1/learning/ai/conversations');
    state.aiConversations = data.items || [];
  } catch {
    state.aiConversations = [];
  }
}

async function openAiConversation(conversationId) {
  if (!conversationId) {
    state.aiConversationId = '';
    state.aiMessages = [];
    render();
    return;
  }
  try {
    const conversation = await api(`/api/v1/learning/ai/conversations/${encodeURIComponent(conversationId)}`);
    state.aiConversationId = conversation.id;
    state.aiMessages = conversation.messages || [];
    render();
    requestAnimationFrame(() => {
      const scroller = $('#ai-chat-scroll');
      if (scroller) scroller.scrollTop = scroller.scrollHeight;
    });
  } catch (error) {
    toast(error.message);
  }
}

async function deleteAiConversation(conversationId) {
  if (!window.confirm('删除这段对话？')) return;
  try {
    await api(`/api/v1/learning/ai/conversations/${encodeURIComponent(conversationId)}`, { method: 'DELETE' });
    if (state.aiConversationId === conversationId) {
      state.aiConversationId = '';
      state.aiMessages = [];
    }
    state.aiProjects.forEach((project) => {
      project.conversationIds = (project.conversationIds || []).filter(
        (id) => id !== conversationId,
      );
    });
    state.aiArchivedConversationIds.delete(conversationId);
    persistArchivedConversations();
    persistAiProjects();
    await refreshAiConversations();
    render();
    toast('对话已删除。');
  } catch (error) {
    toast(error.message);
  }
}

function compactConversationTitle(messages) {
  const questions = messages
    .filter((message) => message.role === 'user')
    .map((message) => String(message.content || '')
      .replace(/\s+/g, ' ')
      .replace(/^(请|帮我|能不能|可以|我想|如何|怎么)/, '')
      .trim())
    .filter(Boolean)
    .slice(0, 2);
  if (!questions.length) return '新对话';
  const joined = questions.map((question) => question.slice(0, 28)).join('｜');
  return joined.slice(0, 64);
}

async function maybeAutoNameConversation(conversation) {
  const messages = conversation?.messages || [];
  if (messages.filter((message) => message.role === 'user').length !== 2) return;
  const firstQuestion = String(messages.find((message) => message.role === 'user')?.content || '')
    .slice(0, 64);
  if (conversation.title !== firstQuestion) return;
  const title = compactConversationTitle(messages);
  if (!title || title === conversation.title) return;
  try {
    const updated = await api(`/api/v1/learning/ai/conversations/${encodeURIComponent(conversation.id)}`, {
      method: 'PATCH',
      body: JSON.stringify({ title }),
    });
    state.aiConversations = state.aiConversations.map((item) => (
      item.id === updated.id ? { ...item, ...updated } : item
    ));
  } catch {
    // Title generation is supplementary; the conversation remains usable.
  }
}

function parseLocalFileCreationCommand(message) {
  const text = String(message || '').trim();
  if (!/(?:创建|新建).*(?:文件|txt|md|csv|json)/i.test(text)) return null;
  const extensionMatch = text.match(/(?:点\s*)?(txt|md|csv|json)\b/i);
  const extension = (extensionMatch?.[1] || 'txt').toLowerCase();
  const namedMatch = text.match(
    /(?:文件名(?:是|为)?|名为|叫做?)\s*["“]?([^"”\n，,。]+?\.(?:txt|md|csv|json))/i,
  );
  const contentMatch = text.match(
    /(?:里面的?内容(?:是|为)?|内容(?:是|为)?|写入)[：:，,\s]*([\s\S]+)$/i,
  );
  const content = (contentMatch?.[1] || '').trim().replace(/[。]\s*$/, '');
  if (!content) return null;
  const requestedName = namedMatch?.[1]
    || `novaflow-${new Date().toISOString().slice(0, 19).replaceAll(/[:T]/g, '-')}.${extension}`;
  const filename = requestedName.replace(/[\\/:*?"<>|]/g, '-').replace(/^\.+/, '').slice(0, 120);
  return { filename, content };
}

async function executeLocalFileCreationCommand(message) {
  const project = activeAiProject();
  if (!project || project.environment !== 'device') return null;
  const command = parseLocalFileCreationCommand(message);
  if (!command) return null;
  const directoryHandle = state.aiDirectoryHandles[project.id];
  if (!directoryHandle) {
    toast('请先在“工作项目”中选择一个已授权的本机文件夹。');
    return { blocked: true };
  }
  if (project.permission === 'project') {
    toast('当前权限为“仅当前项目”，请在输入框下方切换为“每次读取前确认”或“完整工作区”。');
    return { blocked: true };
  }
  if (
    project.permission === 'approval'
    && !window.confirm(`将在「${directoryHandle.name}/${command.filename}」写入内容，是否继续？`)
  ) {
    return { blocked: true };
  }
  const fileHandle = await directoryHandle.getFileHandle(command.filename, { create: true });
  const writable = await fileHandle.createWritable();
  await writable.write(command.content);
  await writable.close();
  return {
    filename: command.filename,
    directory: directoryHandle.name,
    response: `已在工作文件夹「${directoryHandle.name}」创建 **${command.filename}**。\n\n内容：\n\n> ${command.content.replaceAll('\n', '\n> ')}`,
  };
}

async function sendAiMessage() {
  const input = $('#ai-chat-input');
  const message = input?.value.trim() || '';
  if (!message || state.aiBusy) return;
  await refreshModelProfiles();
  const selectedModelProfileId = activeModelProfile()?.id || '';
  state.aiBusy = true;
  state.aiMessages = [
    ...state.aiMessages,
    { id: `local-${Date.now()}`, role: 'user', content: message },
  ];
  render();
  requestAnimationFrame(() => {
    const scroller = $('#ai-chat-scroll');
    if (scroller) scroller.scrollTop = scroller.scrollHeight;
  });
  try {
    const result = await api('/api/v1/learning/ai/chat', {
      method: 'POST',
      body: JSON.stringify({
        conversation_id: state.aiConversationId,
        message,
        context: '',
        model_profile_id: selectedModelProfileId,
      }),
    });
    state.aiConversationId = result.conversation.id;
    state.aiMessages = result.conversation.messages || [];
    await maybeAutoNameConversation(result.conversation);
    await refreshAiConversations();
  } catch (error) {
    state.aiMessages = state.aiMessages.filter((item) => !String(item.id).startsWith('local-'));
    toast(error.message);
  } finally {
    state.aiBusy = false;
    render();
    requestAnimationFrame(() => {
      const scroller = $('#ai-chat-scroll');
      if (scroller) scroller.scrollTop = scroller.scrollHeight;
    });
  }
}

async function refreshLearningPlan() {
  const results = await Promise.allSettled([
    api('/api/v1/learning/courses'),
    api('/api/v1/learning/tasks'),
    api('/api/v1/learning/exam-room'),
    api('/api/v1/learning/achievements'),
    api('/api/v1/learning/academic-calendar'),
    api('/api/v1/learning/focus/stats'),
    api('/api/v1/learning/calendar/settings'),
    api('/api/v1/learning/libraries'),
  ]);
  state.legacyCourses = results[0].status === 'fulfilled' ? results[0].value.items || [] : [];
  state.legacyTasks = results[1].status === 'fulfilled' ? results[1].value.items || [] : [];
  state.legacyExamRoom = results[2].status === 'fulfilled' ? results[2].value : null;
  state.achievements = results[3].status === 'fulfilled' ? results[3].value : null;
  state.academicEvents = results[4].status === 'fulfilled' ? results[4].value.items || [] : [];
  state.focusStats = results[5].status === 'fulfilled' ? results[5].value : null;
  state.calendarSettings = results[6].status === 'fulfilled'
    ? {
        semester_start: results[6].value.semester_start || '',
        semester_end: results[6].value.semester_end || '',
        period_times: results[6].value.period_times?.length
          ? results[6].value.period_times
          : DEFAULT_PERIOD_TIMES,
      }
    : { semester_start: '', semester_end: '', period_times: DEFAULT_PERIOD_TIMES };
  state.learningLibraries = results[7].status === 'fulfilled'
    ? results[7].value.items || []
    : [];
}

async function refreshAchievements() {
  try {
    state.achievements = await api('/api/v1/learning/achievements');
  } catch {
    // Achievement refresh is supplementary and must not break the current page.
  }
}

async function recordReaderPageView() {
  const document = state.activeLibraryDoc;
  if (!document) return;
  const page = document.page_count ? state.activeLibraryPage : 1;
  const key = `${document.document_id}:${page}`;
  if (state.readingTrackedPages.has(key)) return;
  const charCount = (document.blocks || [])
    .filter((block) => !document.page_count || block.page === page || (!block.page && page === 1))
    .reduce((total, block) => total + String(block.text || '').length, 0);
  state.readingTrackedPages.add(key);
  try {
    await api('/api/v1/learning/activity/reading', {
      method: 'POST',
      body: JSON.stringify({
        document_id: document.document_id,
        page,
        char_count: charCount,
      }),
    });
    await refreshAchievements();
  } catch {
    state.readingTrackedPages.delete(key);
  }
}

function startActivityHeartbeat() {
  let lastTick = Date.now();
  const ping = (force = false) => {
    const now = Date.now();
    const seconds = Math.max(1, Math.min(600, Math.round((now - lastTick) / 1000)));
    if (!force && seconds < 45) return;
    lastTick = now;
    api('/api/v1/learning/activity/ping', {
      method: 'POST',
      body: JSON.stringify({ seconds }),
    }).catch(() => {});
  };
  window.setInterval(() => {
    if (document.visibilityState === 'visible') ping();
    else lastTick = Date.now();
  }, 60_000);
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'hidden') ping(true);
    else lastTick = Date.now();
  });
}

async function addCalendarTask(title, dueDate) {
  if (!title.trim() || !dueDate) return;
  try {
    await api('/api/v1/learning/tasks', {
      method: 'POST',
      body: JSON.stringify({
        tasks: [{
          title: title.trim().slice(0, 80),
          detail: '从计划日历创建',
          duration_min: 30,
          priority: 'medium',
          start_date: localDateString(),
          due_date: dueDate,
          remind_at: null,
        }],
      }),
    });
    await refreshLearningPlan();
    toast('任务已加入日历；如果今天截止，也会出现在今日任务里。');
    render();
  } catch (error) {
    toast(error.message);
  }
}

function openTaskParser() {
  state.parsedTasks = [];
  state.taskImportImage = '';
  openOverlay(`
    <div class="overlay-head">
      <div><span class="tag">任务拆解</span><h2>把一段计划拆成可执行任务</h2><p>可以直接说出所有要做的事，不需要先整理成列表。</p></div>
      <button type="button" class="icon-close" data-close-overlay aria-label="关闭">${icon('close')}</button>
    </div>
    <form id="task-parse-form" class="task-parse-form">
      ${smartInputWorkbench({
        kind: 'task',
        textId: 'task-parse-text',
        textPlaceholder: '例如：今天复习高数两小时，重点看极限，背单词30分钟，明天交英语作业',
        imageInputId: 'task-import-image',
      })}
      <label class="check-line"><input id="task-use-model" type="checkbox"> 使用已配置模型分析文字或图片</label>
      <button type="submit" class="button-primary">拆解任务</button>
    </form>
    <div id="task-parse-preview"></div>
  `, 'task-parse-overlay');
  $('#task-parse-text')?.focus();
}

async function parseTaskPlan() {
  const text = $('#task-parse-text')?.value.trim();
  if (!text && !state.taskImportImage) {
    toast('先写下计划，或上传一张作业通知截图。');
    return;
  }
  const submit = $('#task-parse-form button[type="submit"]');
  if (submit) {
    submit.disabled = true;
    submit.textContent = '正在拆解…';
  }
  try {
    const path = state.taskImportImage
      ? '/api/v1/learning/assignments/extract'
      : '/api/v1/learning/tasks/parse';
    const result = await api(path, {
      method: 'POST',
      body: JSON.stringify({
        text,
        image_base64: state.taskImportImage,
        use_model: Boolean($('#task-use-model')?.checked),
      }),
    });
    state.parsedTasks = (result.items || []).map((item) => ({
      ...item,
      title: item.title || item.task_title || '',
      duration_min: item.duration_min || 60,
      due_date: item.due_date || localDateString(),
      detail: item.detail || item.content || '',
    }));
    const target = $('#task-parse-preview');
    if (target) {
      if (!state.parsedTasks.length) {
        target.innerHTML = '<p class="empty-row">没有提取到任务。补充时间、科目或具体动作后再试。</p>';
        return;
      }
      const modeLabel = result.mode === 'model' ? '已用当前模型理解语义' : '本地规则拆解，不消耗模型额度';
      target.innerHTML = `
        <div class="parsed-task-summary">
          <strong>找到 ${state.parsedTasks.length} 项任务</strong>
          <span>${modeLabel}。导入前可以直接修改名称、截止日期和预计用时。</span>
        </div>
        <div class="parsed-task-list">
          ${state.parsedTasks.map((item, index) => `
            <article class="parsed-task-row" data-parsed-task-row="${index}">
              <label class="parsed-task-select">
                <input type="checkbox" checked data-parsed-task-check aria-label="导入这项任务">
                <span>导入</span>
              </label>
              <div class="parsed-task-fields">
                <label><span>任务</span><input data-parsed-title value="${escapeAttr(item.title)}" maxlength="80"></label>
                <div class="parsed-task-meta">
                  <label><span>截止日期</span><input data-parsed-date type="date" value="${escapeAttr(item.due_date || localDateString())}"></label>
                  <label><span>预计用时</span><span class="parsed-duration"><input data-parsed-duration type="number" min="5" max="600" step="5" value="${Number(item.duration_min) || 60}"><em>分钟</em></span></label>
                </div>
                ${item.detail ? `<small>${escapeHtml(item.detail)}</small>` : ''}
              </div>
            </article>`).join('')}
        </div>
        <div class="overlay-actions">
          <button type="button" class="button-secondary" data-close-overlay>取消</button>
          <button type="button" class="button-primary" data-import-parsed-tasks>导入 ${state.parsedTasks.length} 项任务</button>
        </div>`;
    }
  } catch (error) {
    toast(error.message);
  } finally {
    if (submit) {
      submit.disabled = false;
      submit.textContent = '拆解任务';
    }
  }
}

async function importParsedTasks() {
  const selected = $$('[data-parsed-task-row]')
    .filter((row) => row.querySelector('[data-parsed-task-check]')?.checked)
    .map((row) => {
      const original = state.parsedTasks[Number(row.dataset.parsedTaskRow)] || {};
      return {
        ...original,
        title: row.querySelector('[data-parsed-title]')?.value.trim() || '',
        due_date: row.querySelector('[data-parsed-date]')?.value || null,
        duration_min: Number(row.querySelector('[data-parsed-duration]')?.value) || 60,
      };
    })
    .filter((item) => item.title);
  if (!selected.length) {
    toast('至少选择一项带名称的任务。');
    return;
  }
  const importButton = $('[data-import-parsed-tasks]');
  if (importButton) {
    importButton.disabled = true;
    importButton.textContent = '正在写回日历…';
  }
  try {
    await api('/api/v1/learning/tasks', {
      method: 'POST',
      body: JSON.stringify({ tasks: selected }),
    });
    await refreshLearningPlan();
    closeOverlay();
    toast(`已导入 ${selected.length} 项任务。`);
    render();
  } catch (error) {
    toast(error.message);
  }
}

async function addCalendarCourse() {
  const name = $('#course-name')?.value.trim();
  if (!name) {
    toast('先填写课程名。');
    return;
  }
  try {
    await api('/api/v1/learning/courses', {
      method: 'POST',
      body: JSON.stringify({
        name,
        weekday: Number($('#course-weekday').value),
        start_time: $('#course-start').value,
        end_time: $('#course-end').value,
        location: $('#course-location').value.trim(),
        teacher: '',
        weeks: '',
        week_parity: 'all',
        assignment: '',
        note: $('#course-note')?.value.trim() || '',
      }),
    });
    await refreshLearningPlan();
    toast('课程已加入课表。');
    render();
  } catch (error) {
    toast(error.message);
  }
}

async function importCalendarCourses() {
  const text = $('#course-import-text')?.value.trim();
  if (!text) return;
  try {
    const result = await api('/api/v1/learning/courses/import', {
      method: 'POST',
      body: JSON.stringify({ text }),
    });
    await refreshLearningPlan();
    toast(`已导入 ${result.count} 门课程。`);
    render();
  } catch (error) {
    toast(error.message);
  }
}

async function addExam() {
  const courseName = $('#exam-course-name')?.value.trim();
  const examDate = $('#exam-date-new')?.value;
  if (!courseName || !examDate) {
    toast('先填写考试课程和日期。');
    return;
  }
  try {
    await api('/api/v1/learning/exams', {
      method: 'POST',
      body: JSON.stringify({
        course_name: courseName,
        exam_date: examDate,
        start_time: '',
        end_time: '',
        location: $('#exam-location-new').value.trim(),
        seat_number: '',
        note: '',
      }),
    });
    await refreshLearningPlan();
    toast('考试已添加到计划日历。');
    render();
  } catch (error) {
    toast(error.message);
  }
}

async function createExamPlan(examId) {
  try {
    const result = await api(`/api/v1/learning/exams/${encodeURIComponent(examId)}/plan`, {
      method: 'POST',
    });
    await refreshLearningPlan();
    closeOverlay();
    toast(`已生成 ${result.generated_days} 天复习计划。`);
    render();
  } catch (error) {
    toast(error.message);
  }
}

async function openModelSettingsLegacy(showForm = state.modelSettingsShowForm) {
  await refreshModelProfiles();
  state.modelSettingsShowForm = Boolean(showForm);
  const active = state.modelProfiles.find((item) => item.is_active && item.status === 'ok');
  const hasProfiles = state.modelProfiles.length > 0;
  const defaultPreset = MODEL_PRESETS.deepseek;
  openOverlay(`
    <div class="overlay-head">
      <div>
        <span class="tag">模型配置</span>
        <h2>管理你的 AI 模型</h2>
        <p>可以保存多个模型，随时切换当前使用项。API Key 只在服务端加密保存，不会回传到浏览器。</p>
      </div>
      <button type="button" class="icon-close" data-close-overlay aria-label="关闭">${icon('close')}</button>
    </div>
    <div class="model-status-card ${active ? 'is-ready' : ''}">
      <strong>${active ? `当前正在使用：${escapeHtml(active.name)}` : hasProfiles ? '尚未启动任何可用模型' : '还没有模型配置'}</strong>
      <span>${active ? `${escapeHtml(active.provider)} · ${escapeHtml(active.model)} · 已验证` : hasProfiles ? '请先测试一个模型，再点击它的卡片启用。' : '添加模型后才能使用 AI 讲解、图片识别和智能分析。'}</span>
    </div>
    ${hasProfiles ? `<div class="model-profile-list">
      ${state.modelProfiles.map((profile) => `
        <article class="model-profile ${profile.is_active && profile.status === 'ok' ? 'is-active' : ''}" data-model-select="${escapeAttr(profile.id)}" tabindex="0" role="button" aria-label="选择模型 ${escapeAttr(profile.name)}">
          <span class="model-choice-ring" aria-hidden="true">${profile.is_active && profile.status === 'ok' ? icon('check') : ''}</span>
          <div><strong>${escapeHtml(profile.name)}</strong><span>${escapeHtml(profile.provider)} · ${escapeHtml(profile.model)}</span><small>${escapeHtml(profile.base_url)} · ${escapeHtml(profile.key_masked || profile.key_mask || '')}</small></div>
          <div class="model-profile-actions">
            <span class="model-profile-state ${profile.status === 'ok' ? 'is-ok' : ''}">${profile.status === 'ok' ? '可启用' : '待测试'}</span>
            <button type="button" data-model-action="test" data-profile-id="${escapeAttr(profile.id)}">测试</button>
            <button type="button" data-model-action="delete" data-profile-id="${escapeAttr(profile.id)}">删除</button>
          </div>
        </article>`).join('')}
    </div>` : '<div class="model-empty-state"><strong>还没有模型配置</strong><p>添加一个模型，测试连接成功后即可选择使用。</p></div>'}
    ${state.modelSettingsShowForm ? `<form id="model-profile-form" class="model-form">
      <div class="learning-form-row">
        <label><span>供应商</span><select id="model-provider">${Object.entries(MODEL_PRESETS).map(([key, value]) => `<option value="${key}">${escapeHtml(value.label)}</option>`).join('')}</select></label>
        <label><span>配置名称</span><input id="model-name" placeholder="例如：DeepSeek 主模型"></label>
      </div>
      <div class="model-provider-guide"><strong>当前供应商怎么获取 Key</strong><p id="model-provider-note">${escapeHtml(defaultPreset.note)}</p><code id="model-provider-url">${escapeHtml(defaultPreset.api_key_url || '自定义接口无需官方 Key 页面')}</code><div><button type="button" class="button-secondary" data-open-provider-key>打开获取页面</button><button type="button" class="button-text" data-copy-provider-key>复制网址</button></div></div>
          <label><span>模型名称</span><input id="model-id" value="${escapeAttr(defaultPreset.model)}" placeholder="模型 ID" list="model-id-options"></label>
      <label><span>Base URL</span><input id="model-base-url" value="${escapeAttr(defaultPreset.base)}" placeholder="https://.../v1"></label>
      <div class="model-api-key-field"><div><span>API Key</span><div class="model-key-actions"><button type="button" data-open-provider-key>获取 Key</button><button type="button" data-copy-provider-key>复制网址</button></div></div><input id="model-api-key" type="password" autocomplete="new-password" placeholder="只提交到服务端"></div>
          <datalist id="model-id-options"></datalist>
      <div class="overlay-actions">
        <button type="button" class="button-secondary" data-cancel-model-form>收起</button>
        <button type="submit" class="button-primary">保存并测试</button>
      </div>
    </form>` : `<button type="button" class="button-primary model-add-button" data-add-model>${icon('spark')}添加模型</button>`}
  `, 'model-overlay');
}

async function openModelSettings(showForm = state.modelSettingsShowForm) {
  await refreshModelProfiles();
  state.modelSettingsShowForm = Boolean(showForm);
  const active = state.modelProfiles.find((item) => item.is_active && item.status === 'ok');
  const hasProfiles = state.modelProfiles.length > 0;
  const defaultPreset = MODEL_PRESETS.deepseek;
  if (
    !state.modelSettingsSelectedId
    || !state.modelProfiles.some((item) => item.id === state.modelSettingsSelectedId)
  ) {
    state.modelSettingsSelectedId = active?.id || state.modelProfiles[0]?.id || '';
  }
  const selected = state.modelProfiles.find(
    (item) => item.id === state.modelSettingsSelectedId,
  );
  openOverlay(`
    <div class="overlay-head">
      <div><span class="tag">模型配置</span><h2>管理你的 AI 模型</h2><p>左侧保存的模型可以查看详情，右侧用于添加和切换。API Key 只在服务端加密保存。</p></div>
      <button type="button" class="icon-close" data-close-overlay aria-label="关闭">${icon('close')}</button>
    </div>
    <div class="model-status-card ${active ? 'is-ready' : ''}">
      <strong>${active ? `当前正在使用：${escapeHtml(active.name)}` : hasProfiles ? '尚未启动任何可用模型' : '还没有模型配置'}</strong>
      <span>${active ? `${escapeHtml(active.provider)} · ${escapeHtml(active.model)} · 已验证` : hasProfiles ? '测试成功后，可在右侧把模型设为当前使用项。' : '添加模型后才能使用 AI 讲解、图片识别和智能分析。'}</span>
    </div>
    <div class="model-settings-workbench model-settings-layout">
      <aside class="model-settings-rail">
        <div class="model-settings-sidebar">
          <div class="model-settings-sidebar-head"><strong>已添加的模型</strong><span>${state.modelProfiles.length} 个</span></div>
          <div class="model-profile-list">
            ${state.modelProfiles.map((profile) => `
              <button type="button" class="model-profile ${profile.is_active && profile.status === 'ok' ? 'is-active' : ''} ${profile.id === state.modelSettingsSelectedId && !state.modelSettingsShowForm ? 'is-selected' : ''}" data-model-detail="${escapeAttr(profile.id)}">
                <span class="model-choice-ring" aria-hidden="true">${profile.is_active && profile.status === 'ok' ? icon('check') : ''}</span>
                <span class="model-profile-summary"><strong>${escapeHtml(profile.name)}</strong><small>${escapeHtml(profile.model)}</small></span>
                <span class="model-profile-state ${profile.status === 'ok' ? 'is-ok' : ''}">${profile.status === 'ok' ? (profile.is_active ? '使用中' : '可用') : '待测试'}</span>
              </button>`).join('') || '<div class="model-sidebar-empty">还没有模型配置</div>'}
          </div>
        </div>
        <button type="button" class="button-primary model-add-button" data-add-model>${icon('spark')}添加模型</button>
      </aside>
      <section class="model-settings-main">
        ${state.modelSettingsShowForm ? `<form id="model-profile-form" class="model-form">
          <div class="model-name-explainer"><span><strong>配置名称</strong>由你自己命名，用于区分“主模型”“备用模型”。</span><span><strong>官方模型 ID</strong>是真正发给服务商的参数，必须与服务商文档完全一致。</span></div>
          <div class="learning-form-row">
            <label><span>供应商</span><select id="model-provider">${Object.entries(MODEL_PRESETS).map(([key, value]) => `<option value="${key}">${escapeHtml(value.label)}</option>`).join('')}</select></label>
            <label><span>配置名称（自己起名）</span><input id="model-name" placeholder="例如：我的 DeepSeek 文本模型"></label>
          </div>
          <div class="model-provider-guide"><strong>怎么获取 API Key</strong><p id="model-provider-note">${escapeHtml(defaultPreset.note)}</p><code id="model-provider-url">${escapeHtml(defaultPreset.api_key_url || '自定义接口无需官方 Key 页面')}</code><div><button type="button" class="button-secondary" data-open-provider-key>打开获取页面</button><button type="button" class="button-text" data-copy-provider-key>复制网址</button></div></div>
          <label><span>官方模型 ID（必须与服务商文档一致）</span><input id="model-id" value="${escapeAttr(defaultPreset.model)}" placeholder="例如：deepseek-chat" list="model-id-options"></label>
          <label><span>Base URL</span><input id="model-base-url" value="${escapeAttr(defaultPreset.base)}" placeholder="https://.../v1"></label>
          <div class="model-api-key-field"><div><span>API Key</span><div class="model-key-actions"><button type="button" data-open-provider-key>获取 Key</button><button type="button" data-copy-provider-key>复制网址</button><button type="button" data-discover-models>发现可用模型</button></div></div><input id="model-api-key" type="password" autocomplete="new-password" placeholder="只提交到服务端"></div>
          <datalist id="model-id-options"></datalist>
          <div id="model-discovery-results" class="model-discovery-results" aria-live="polite" hidden></div>
          <div class="overlay-actions"><button type="button" class="button-secondary" data-cancel-model-form>取消添加</button><button type="submit" class="button-primary">保存并测试</button></div>
        </form>` : selected ? `
          <div class="model-detail">
            <header><div><span class="tag">${selected.is_active && selected.status === 'ok' ? '当前模型' : selected.status === 'ok' ? '可用模型' : '待测试'}</span><h3>${escapeHtml(selected.name)}</h3><p>${escapeHtml(selected.provider)} · ${escapeHtml(selected.model)}</p></div><span class="model-choice-ring ${selected.is_active && selected.status === 'ok' ? 'is-filled' : ''}">${selected.is_active && selected.status === 'ok' ? icon('check') : ''}</span></header>
            <dl><div><dt>配置名称</dt><dd>${escapeHtml(selected.name)}</dd></div><div><dt>官方模型 ID</dt><dd><code>${escapeHtml(selected.model)}</code></dd></div><div><dt>Base URL</dt><dd><code>${escapeHtml(selected.base_url)}</code></dd></div><div><dt>API Key</dt><dd>${escapeHtml(selected.key_masked || selected.key_mask || '已加密保存')}</dd></div><div><dt>连接状态</dt><dd>${selected.status === 'ok' ? '已验证' : '尚未测试成功'}</dd></div></dl>
            ${selected.note ? `<p class="model-detail-note">${escapeHtml(selected.note)}</p>` : ''}
            <div class="model-detail-actions"><button type="button" class="button-secondary" data-model-action="test" data-profile-id="${escapeAttr(selected.id)}">测试连接</button><button type="button" class="button-primary" data-model-action="activate" data-profile-id="${escapeAttr(selected.id)}" ${selected.status !== 'ok' || selected.is_active ? 'disabled' : ''}>${selected.status !== 'ok' ? '测试通过后可启用' : selected.is_active ? '正在使用' : '设为当前模型'}</button><button type="button" class="button-danger-text" data-model-action="delete" data-profile-id="${escapeAttr(selected.id)}">删除</button></div>
          </div>` : '<div class="model-empty-state"><strong>还没有模型配置</strong><p>点击左侧“添加模型”，选择供应商并填写参数。</p></div>'}
      </section>
    </div>
  `, 'model-overlay');
}

async function saveModelProfile() {
  const provider = $('#model-provider').value;
  const preset = MODEL_PRESETS[provider] || MODEL_PRESETS.custom;
  const profile = await api('/api/v1/learning/model-profiles', {
    method: 'POST',
    body: JSON.stringify({
      name: $('#model-name').value.trim() || preset.label,
      provider,
      model: $('#model-id').value.trim(),
      base_url: $('#model-base-url').value.trim(),
      official_url: preset.api_key_url || '',
      note: preset.note,
      api_key: $('#model-api-key').value.trim(),
    }),
  });
  toast('配置已保存，正在测试连接…');
  await api(`/api/v1/learning/model-profiles/${encodeURIComponent(profile.id)}/test`, {
    method: 'POST',
  });
  await api(`/api/v1/learning/model-profiles/${encodeURIComponent(profile.id)}/activate`, {
    method: 'POST',
  });
  await refreshModelProfiles();
  state.modelSettingsShowForm = false;
  state.modelSettingsSelectedId = profile.id;
  toast('模型连接正常，已设为当前模型。');
  await openModelSettings();
}

async function handleModelProfileAction(action, profileId) {
  try {
    if (action === 'test') {
      toast('正在测试模型连接…');
      const result = await api(`/api/v1/learning/model-profiles/${encodeURIComponent(profileId)}/test`, {
        method: 'POST',
      });
      toast(`连接正常 · ${result.latency_ms}ms`);
    } else if (action === 'activate') {
      await activateModelProfile(profileId);
    } else if (action === 'delete') {
      if (!window.confirm('删除这个模型配置？API Key 也会一起删除。')) return;
      await api(`/api/v1/learning/model-profiles/${encodeURIComponent(profileId)}`, {
        method: 'DELETE',
      });
      toast('模型配置已删除。');
    }
    await refreshModelProfiles();
    await openModelSettings();
  } catch (error) {
    toast(error.message);
  }
}

function selectedModelPreset() {
  return MODEL_PRESETS[$('#model-provider')?.value] || MODEL_PRESETS.custom;
}

function modelProviderKeyUrl() {
  return selectedModelPreset().api_key_url || '';
}

async function invokeDesktopCommand(command, args = {}) {
  const invoke = window.__TAURI__?.core?.invoke || window.__TAURI__?.invoke;
  if (typeof invoke !== 'function') return null;
  return invoke(command, args);
}

async function openExternalUrl(url) {
  const external = String(url || '').trim();
  if (!/^https?:\/\//i.test(external)) {
    throw new Error('外部链接格式不正确。');
  }
  try {
    const result = await invokeDesktopCommand('open_external', { url: external });
    if (result !== null) return true;
  } catch (error) {
    if (!window.__TAURI__) throw error;
  }
  const opened = window.open(external, '_blank', 'noopener,noreferrer');
  return Boolean(opened);
}

async function copyTextWithFeedback(text, successMessage) {
  const value = String(text || '');
  if (!value) return false;
  try {
    await navigator.clipboard.writeText(value);
    toast(successMessage);
    return true;
  } catch {
    // WebView2 may deny the Clipboard API; keep a visible compatibility path.
  }
  const area = document.createElement('textarea');
  area.value = value;
  area.setAttribute('readonly', '');
  area.style.position = 'fixed';
  area.style.left = '-9999px';
  document.body.appendChild(area);
  area.select();
  area.setSelectionRange(0, value.length);
  let copied = false;
  try {
    copied = document.execCommand('copy');
  } finally {
    area.remove();
  }
  if (copied) {
    toast(successMessage);
    return true;
  }
  window.prompt('自动复制失败，请手动复制下面的网址：', value);
  toast('请在弹窗中手动复制网址。');
  return false;
}

async function openModelProviderPage() {
  const url = modelProviderKeyUrl();
  if (!url) {
    toast('自定义接口没有统一 Key 页面，请填写你的服务商地址。');
    return;
  }
  try {
    const opened = await openExternalUrl(url);
    if (!opened) {
      await copyTextWithFeedback(url, '浏览器未能自动打开页面，网址已复制，请粘贴到浏览器。');
    }
  } catch (error) {
    const copied = await copyTextWithFeedback(
      url,
      '无法自动打开浏览器，网址已复制，请手动访问。',
    );
    if (!copied) toast(error.message || '无法打开 API Key 页面。');
  }
}

async function copyModelProviderPage() {
  const url = modelProviderKeyUrl();
  if (!url) {
    toast('当前供应商没有可复制的 Key 页面。');
    return;
  }
  await copyTextWithFeedback(url, 'API Key 获取网址已复制。');
}

function renderDiscoveredModels(models) {
  const container = $('#model-discovery-results');
  const datalist = $('#model-id-options');
  if (datalist) {
    datalist.replaceChildren(
      ...models.map((item) => {
        const option = document.createElement('option');
        option.value = item.id;
        return option;
      }),
    );
  }
  if (!container) return;
  container.hidden = false;
  container.innerHTML = `
    <strong>发现 ${models.length} 个可用模型</strong>
    <p>选择一项会填入“官方模型 ID”，保存前仍会测试连接。</p>
    <div>${models.map((item) => `<button type="button" data-use-discovered-model="${escapeAttr(item.id)}">${escapeHtml(item.id)}</button>`).join('')}</div>
  `;
}

async function discoverModelOptions(button) {
  const baseUrl = $('#model-base-url')?.value.trim() || '';
  const apiKey = $('#model-api-key')?.value.trim() || '';
  if (!baseUrl) {
    toast('请先填写 Base URL。');
    return;
  }
  if (!apiKey) {
    toast('请先填写 API Key，再发现可用模型。');
    return;
  }
  const label = button?.querySelector('span') || button;
  const previous = label?.textContent || '发现可用模型';
  if (button) button.disabled = true;
  if (label) label.textContent = '正在请求模型列表…';
  try {
    const result = await api('/api/v1/learning/model-profiles/discover', {
      method: 'POST',
      body: JSON.stringify({ base_url: baseUrl, api_key: apiKey }),
    });
    const models = Array.isArray(result.models) ? result.models : [];
    if (!models.length) throw new Error('服务商没有返回可用模型。');
    renderDiscoveredModels(models);
    if (label) label.textContent = `已发现 ${models.length} 个模型`;
    toast(`模型列表读取成功，共 ${models.length} 个。`);
  } catch (error) {
    if (label) label.textContent = '重新发现模型';
    const container = $('#model-discovery-results');
    if (container) {
      container.hidden = false;
      container.innerHTML = `<strong>没有读取到模型列表</strong><p>${escapeHtml(error.message)}</p>`;
    }
    toast(error.message);
  } finally {
    if (button) {
      button.disabled = false;
      button.dataset.previousLabel = previous;
    }
  }
}

function requestCloseModelSettings() {
  const active = state.modelProfiles.find((item) => item.is_active && item.status === 'ok');
  if (!state.modelProfiles.length || active) {
    closeOverlay();
    return;
  }
  openOverlay(`
    <div class="model-exit-warning">
      <span class="model-warning-icon">!</span>
      <h2>尚未启动任何可用模型</h2>
      <p>你已经添加了模型配置，但当前没有已测试并启用的模型。离开后，AI 讲解、图片识别和智能分析暂时不能使用。</p>
      <div class="overlay-actions"><button type="button" class="button-secondary" data-confirm-leave-model>仍然离开</button><button type="button" class="button-primary" data-return-model-settings>返回启用模型</button></div>
    </div>
  `, 'model-exit-warning-overlay');
}

function focusTaskOptions() {
  const authenticated = Boolean(state.user && !state.user.anonymous);
  const learned = state.legacyTasks
    .filter((task) => task.status !== 'completed')
    .map((task) => ({
      id: String(task.id),
      title: task.title,
      legacy: true,
      detail: task.due_date ? `截止 ${task.due_date}` : '学习任务',
    }));
  if (authenticated) return learned;
  const demo = state.data.tasks
    .filter((task) => !['completed', 'done'].includes(task.status))
    .map((task) => ({
      id: String(task.id),
      title: task.title,
      legacy: false,
      detail: task.source || '今日任务',
    }));
  return [...learned, ...demo];
}

function openFocusPlanner(taskId = '', taskTitle = '') {
  const tasks = focusTaskOptions();
  const selected = tasks.find((task) => task.id === taskId)
    || tasks.find((task) => task.title === taskTitle)
    || null;
  const preset = state.data.focus_presets[0];
  state.focusPlannerTaskId = selected?.id || '';
  state.focusPlannerTaskTitle = selected?.title || '自由专注';
  state.focusPlannerTaskLegacy = Boolean(selected?.legacy);
  state.focusWarningAccepted = false;
  openOverlay(`
    <div class="focus-planner">
      <button type="button" class="icon-close" data-close-overlay aria-label="关闭">${icon('close')}</button>
      <span class="action-kicker">一次只做一件事</span>
      <h2>选择这次要推进的任务</h2>
      <p>选好任务、学习时长和休息时长。计时结束后会询问任务是否完成，未完成可以休息后继续。</p>
      <div class="focus-task-picker" role="listbox" aria-label="选择专注任务">
        <button type="button" class="focus-task-choice ${selected ? '' : 'is-active'}" data-focus-task-choice="" data-focus-task-legacy="false"><span>自由专注</span><small>没有绑定具体任务，只记录专注时长</small></button>
        ${tasks.map((task) => `<button type="button" class="focus-task-choice ${selected?.id === task.id ? 'is-active' : ''}" data-focus-task-choice="${escapeAttr(task.id)}" data-focus-task-legacy="${task.legacy}"><span>${escapeHtml(task.title)}</span><small>${escapeHtml(task.detail)}</small></button>`).join('')}
      </div>
      <div class="focus-plan-durations">
        <label><span>学习时长</span><div><input id="focus-study-minutes" type="number" min="1" max="180" value="${Number(preset.focus) || 25}"><em>分钟</em></div></label>
        <label><span>休息时长</span><div><input id="focus-break-minutes" type="number" min="1" max="60" value="${Number(preset.break) || 5}"><em>分钟</em></div></label>
      </div>
      <div class="focus-plan-presets">
        ${state.data.focus_presets.map((item) => `<button type="button" data-focus-plan-preset="${item.focus}:${item.break}">${escapeHtml(item.label)}</button>`).join('')}
        <button type="button" data-focus-plan-preset="custom">自定义</button>
      </div>
      <div class="focus-duration-warning" id="focus-duration-warning" hidden>休息时间相对过长。建议学习时长至少是休息时长的 3 倍；你仍然可以确认后继续。</div>
      <div class="overlay-actions"><button type="button" class="button-secondary" data-close-overlay>取消</button><button type="button" class="button-primary" id="start-focus-plan">进入专注模式</button></div>
    </div>
  `, 'focus-planner-overlay');
}

function startFocusSession({
  taskId = '',
  task = '自由专注',
  taskLegacy = false,
  focusMinutes = 25,
  breakMinutes = 5,
} = {}) {
  const preset = {
    focus: Math.max(1, Math.min(180, Number(focusMinutes) || 25)),
    break: Math.max(1, Math.min(60, Number(breakMinutes) || 5)),
  };
  state.focusSession = {
    taskId,
    task,
    taskLegacy,
    taskCompleted: false,
    phase: 'focus',
    preset,
    remaining: preset.focus * 60,
    total: preset.focus * 60,
    running: false,
    startedAt: null,
    elapsedSeconds: 0,
    serverStarted: false,
    serverFocusId: '',
    interval: null,
    returnToTask: false,
  };
  document.body.classList.add('focus-immersive-open');
  openOverlay(`
    <div class="focus-modal">
      <button type="button" class="icon-close focus-close" data-close-overlay aria-label="结束并关闭">${icon('close')}</button>
      <span class="action-kicker">专注模式</span>
      <h2>${escapeHtml(task)}</h2>
      <p>计时结束后会先判断任务是否完成，再进入休息。</p>
      <div class="focus-presets">
        ${state.data.focus_presets.map((item) => `<button type="button" class="${item.focus === preset.focus && item.break === preset.break ? 'is-active' : ''}" data-focus-preset="${item.focus}:${item.break}">${escapeHtml(item.label)}</button>`).join('')}
      </div>
      <div class="focus-phase-label" id="focus-phase-label">专注</div>
      <div class="focus-timer" id="focus-timer">${formatFocusTime(preset.focus * 60)}</div>
      <div class="focus-controls">
        <button type="button" class="button-primary" data-action="toggle-focus">开始专注</button>
        <button type="button" class="button-secondary" data-action="reset-focus">重置</button>
        <button type="button" class="button-secondary" data-action="skip-focus">跳过</button>
      </div>
      <p class="focus-shortcuts">空格开始/暂停 · R 重置 · S 跳过</p>
    </div>
  `, 'focus-overlay');
}

function updateFocusPlanWarning() {
  const study = Number($('#focus-study-minutes')?.value) || 0;
  const rest = Number($('#focus-break-minutes')?.value) || 0;
  const warning = $('#focus-duration-warning');
  const button = $('#start-focus-plan');
  const needsWarning = study > 0 && rest > 0 && study < rest * 3;
  if (!needsWarning) state.focusWarningAccepted = false;
  if (warning) {
    warning.hidden = !needsWarning;
    warning.textContent = state.focusWarningAccepted
      ? '已理解这个比例。再次点击“确认并开始专注”即可按当前设置计时。'
      : '休息时间相对过长。建议学习时长至少是休息时长的 3 倍；你仍然可以确认后继续。';
  }
  if (button) {
    button.textContent = needsWarning && state.focusWarningAccepted
      ? '确认并开始专注'
      : '进入专注模式';
  }
  return needsWarning;
}

function startPlannedFocus() {
  const study = Math.max(1, Math.min(180, Number($('#focus-study-minutes')?.value) || 25));
  const rest = Math.max(1, Math.min(60, Number($('#focus-break-minutes')?.value) || 5));
  const needsWarning = study < rest * 3;
  if (needsWarning && !state.focusWarningAccepted) {
    state.focusWarningAccepted = true;
    updateFocusPlanWarning();
    $('#focus-duration-warning')?.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
    return;
  }
  closeOverlay();
  startFocusSession({
    taskId: state.focusPlannerTaskId,
    task: state.focusPlannerTaskTitle,
    taskLegacy: state.focusPlannerTaskLegacy,
    focusMinutes: study,
    breakMinutes: rest,
  });
}

function formatFocusTime(seconds) {
  const safe = Math.max(0, Math.floor(seconds));
  return `${String(Math.floor(safe / 60)).padStart(2, '0')}:${String(safe % 60).padStart(2, '0')}`;
}

function updateFocusDisplay() {
  const session = state.focusSession;
  if (!session) return;
  const timer = $('#focus-timer');
  const phase = $('#focus-phase-label');
  const toggle = $('[data-action="toggle-focus"]');
  if (timer) timer.textContent = formatFocusTime(session.remaining);
  if (phase) {
    phase.textContent = session.phase === 'review'
      ? '这段专注完成了吗？'
      : session.phase === 'focus'
        ? `专注 · ${formatFocusTime(session.preset.focus * 60)}${!session.running && session.elapsedSeconds > 0 ? ' · 已暂停' : ''}`
        : `休息 · ${session.preset.break} 分钟`;
  }
  if (toggle) {
    toggle.hidden = session.phase === 'review';
    if (!toggle.hidden) {
      toggle.textContent = session.running
        ? '暂停'
        : session.phase === 'break'
          ? '开始休息'
          : session.elapsedSeconds > 0
            ? '继续专注'
            : '开始专注';
    }
  }
}

async function ensureFocusRecord(session) {
  if (session.serverStarted) return;
  if (state.user && !state.user.anonymous) {
    const result = await api('/api/v1/learning/focus/start', {
      method: 'POST',
      body: JSON.stringify({
        task_id: session.taskId || null,
        planned_min: session.preset.focus,
      }),
    });
    session.serverFocusId = result.item?.id || '';
  } else {
    await api('/api/v1/demo/focus/start', {
      method: 'POST',
      body: JSON.stringify({
        task_title: session.task,
        planned_minutes: session.preset.focus,
      }),
    });
  }
  session.serverStarted = true;
  session.startedAt = Date.now();
}

async function stopFocusRecord(session, completed) {
  if (!session.serverStarted) return;
  const elapsed = completed
    ? session.preset.focus * 60
    : Math.max(1, session.elapsedSeconds);
  if (state.user && !state.user.anonymous) {
    if (session.serverFocusId) {
      await api(`/api/v1/learning/focus/${encodeURIComponent(session.serverFocusId)}/stop`, {
        method: 'POST',
        body: JSON.stringify({
          completed,
          elapsed_seconds: elapsed,
        }),
      });
    }
    state.focusStats = await api('/api/v1/learning/focus/stats');
  } else {
    const result = await api('/api/v1/demo/focus/stop', {
      method: 'POST',
      body: JSON.stringify({ elapsed_seconds: elapsed }),
    });
    state.data.today.stats.focus_min = result.focus_minutes;
    state.data.focus_history.unshift(result.session);
  }
  session.serverStarted = false;
}

async function toggleFocusTimer() {
  const session = state.focusSession;
  if (!session) return;
  if (session.running) {
    session.running = false;
    window.clearInterval(session.interval);
    session.interval = null;
    updateFocusDisplay();
    return;
  }
  if (session.phase === 'focus' && !session.serverStarted) {
    try {
      await ensureFocusRecord(session);
    } catch (error) {
      toast(error.message);
      return;
    }
  }
  session.running = true;
  session.interval = window.setInterval(() => {
    if (!session.running) return;
    session.remaining -= 1;
    if (session.phase === 'focus') session.elapsedSeconds += 1;
    updateFocusDisplay();
    if (session.remaining <= 0) completeFocusPhase();
  }, 1000);
  updateFocusDisplay();
}

async function markFocusTaskCompleted(session) {
  if (!session.taskId) return;
  if (state.user && !state.user.anonymous) {
    await api(`/api/v1/learning/tasks/${encodeURIComponent(session.taskId)}`, {
      method: 'PATCH',
      body: JSON.stringify({ status: 'completed' }),
    });
    await refreshLearningPlan();
    return;
  }
  const task = state.data.tasks.find((item) => String(item.id) === String(session.taskId));
  if (task && !['completed', 'done'].includes(task.status)) {
    await api(`/api/v1/demo/tasks/${encodeURIComponent(session.taskId)}/toggle`, {
      method: 'POST',
    });
    await loadBootstrap();
  }
}

function showFocusReviewPrompt() {
  const modal = $('.focus-modal');
  if (!modal || $('.focus-review-prompt', modal)) return;
  modal.classList.add('is-awaiting-review');
  modal.insertAdjacentHTML('beforeend', `
    <div class="focus-review-prompt">
      <span class="action-kicker">专注时间到</span>
      <h3>「${escapeHtml(state.focusSession?.task || '这次专注')}」完成了吗？</h3>
      <p>没完成就休息一下继续同一任务；完成后会同步标记任务并移出未完成清单。</p>
      <div><button type="button" class="button-secondary" data-focus-task-review="unfinished">还没完成，休息后继续</button><button type="button" class="button-primary" data-focus-task-review="done">完成了</button></div>
    </div>
  `);
  updateFocusDisplay();
}

function beginFocusBreak(returnToTask = false) {
  const session = state.focusSession;
  if (!session) return;
  $('.focus-review-prompt')?.remove();
  $('.focus-modal')?.classList.remove('is-awaiting-review');
  state.focusSession = {
    ...session,
    phase: 'break',
    total: session.preset.break * 60,
    remaining: session.preset.break * 60,
    elapsedSeconds: 0,
    running: false,
    serverStarted: false,
    serverFocusId: '',
    returnToTask,
  };
  updateFocusDisplay();
  toast(returnToTask
    ? `先休息 ${session.preset.break} 分钟，结束后继续同一任务。`
    : `专注已记录，休息 ${session.preset.break} 分钟后可以结束。`);
}

async function handleFocusTaskReview(done) {
  const session = state.focusSession;
  if (!session || session.phase !== 'review') return;
  if (done) {
    try {
      await markFocusTaskCompleted(session);
      session.taskCompleted = true;
      toast('任务已完成，并从今日未完成清单中移除。');
    } catch (error) {
      toast(error.message);
      return;
    }
  }
  beginFocusBreak(!done && Boolean(session.taskId));
}

async function finishFocusPhase({ completed = false } = {}) {
  if (!state.focusSession) return;
  const session = state.focusSession;
  window.clearInterval(session.interval);
  session.interval = null;
  session.running = false;
  if (session.phase === 'focus' && session.serverStarted) {
    try {
      await stopFocusRecord(session, completed);
    } catch (error) {
      toast(error.message);
    }
  }
  if (session.phase === 'focus') {
    session.phase = 'review';
    session.remaining = 0;
    updateFocusDisplay();
    if (session.taskId) {
      showFocusReviewPrompt();
    } else {
      beginFocusBreak(false);
    }
    return;
  }
  if (session.phase === 'break') {
    if (session.returnToTask) {
      state.focusSession = {
        ...session,
        phase: 'focus',
        remaining: session.preset.focus * 60,
        total: session.preset.focus * 60,
        elapsedSeconds: 0,
        returnToTask: false,
      };
      updateFocusDisplay();
      toast('休息结束。同一任务的下一段专注已准备好。');
      return;
    }
    state.focusSession = null;
    document.body.classList.remove('focus-immersive-open');
    closeOverlay();
    toast('休息结束，可以继续下一段学习。');
    render();
  }
}

async function completeFocusPhase() {
  await finishFocusPhase({ completed: true });
}

function resetFocusTimer() {
  const session = state.focusSession;
  if (!session) return;
  window.clearInterval(session.interval);
  session.interval = null;
  session.running = false;
  session.remaining = session.total;
  session.elapsedSeconds = 0;
  updateFocusDisplay();
}

function chooseFocusPreset(value) {
  if (!state.focusSession || state.focusSession.running || state.focusSession.serverStarted) return;
  const [focusMinutes, breakMinutes] = value.split(':').map(Number);
  state.focusSession.preset = { focus: focusMinutes, break: breakMinutes };
  state.focusSession.phase = 'focus';
  state.focusSession.total = focusMinutes * 60;
  state.focusSession.remaining = focusMinutes * 60;
  state.focusSession.serverStarted = false;
  $$('.focus-presets button').forEach((button) => {
    button.classList.toggle('is-active', button.dataset.focusPreset === value);
  });
  updateFocusDisplay();
}

async function closeFocusMode() {
  document.body.classList.remove('focus-immersive-open');
  const session = state.focusSession;
  if (!session) {
    closeOverlay();
    return;
  }
  window.clearInterval(session.interval);
  session.running = false;
  if (session.phase === 'focus' && session.serverStarted) {
    try {
      await stopFocusRecord(session, false);
    } catch (error) {
      toast(error.message);
    }
  }
  state.focusSession = null;
  closeOverlay();
  render();
}

async function submitAnswer() {
  if (!state.selectedAnswer) return;
  const result = await api('/api/v1/demo/practice/answer', {
    method: 'POST',
    body: JSON.stringify({
      question_id: state.activeQuestion,
      answer: state.selectedAnswer,
    }),
  });
  state.answers[state.activeQuestion] = result;
  state.data.practice.mistake_count = result.mistake_count;
  state.data.practice.answered[state.activeQuestion] = state.selectedAnswer;
  state.data.practice.attempt_history.unshift({
    attempt_id: `attempt-${state.data.practice.attempt_history.length + 1}`,
    question_id: result.question_id,
    topic: state.data.practice.questions.find((item) => item.id === result.question_id)?.topic || '',
    correct: result.correct,
    attempted_at: localDateString(),
    next_review_date: result.next_review_date,
  });
  state.data.practice.review_queue = [
    {
      question_id: result.question_id,
      topic: state.data.practice.questions.find((item) => item.id === result.question_id)?.topic || '',
      prompt: state.data.practice.questions.find((item) => item.id === result.question_id)?.prompt || '',
      due_date: result.next_review_date,
      reason: result.correct ? '答案正确，延迟确认' : '答案错误，先重返原题',
      citation: result.citation,
    },
    ...state.data.practice.review_queue.filter((item) => item.question_id !== result.question_id),
  ];
  toast(result.correct ? '这部分已经稳定，3 天后再确认。' : '已加入明天复习。');
  render();
}

async function searchLiterature(query) {
  state.literatureQuery = query;
  try {
    const result = await api(`/api/v1/demo/literature/search?q=${encodeURIComponent(query)}`);
    state.literatureItems = result.items;
    render();
  } catch (error) {
    toast(error.message);
  }
}

async function togglePaper(paperId) {
  const result = await api('/api/v1/demo/literature/save', {
    method: 'POST',
    body: JSON.stringify({ paper_id: paperId }),
  });
  const update = (items) => items.map((paper) => (
    paper.paper_id === paperId ? { ...paper, saved: result.saved } : paper
  ));
  state.data.literature.items = update(state.data.literature.items);
  state.literatureItems = update(state.literatureItems);
  state.literatureMatrix = null;
  if (!state.data.literature.items.some((paper) => paper.saved)) {
    state.literatureMode = 'explore';
  }
  toast(result.saved ? '已加入文献库。' : '已从文献库移除。');
  render();
}

async function runWorkflow(kind, topic) {
  try {
    state.workflow = await api('/api/v1/demo/workflow', {
      method: 'POST',
      body: JSON.stringify({ kind, topic }),
    });
    state.data.workflow_tasks = state.workflow.created_tasks;
    const known = new Set(state.data.tasks.map((task) => task.title));
    const created = state.workflow.created_tasks
      .filter((title) => !known.has(title))
      .map((title, index) => ({
        id: `agent-${Date.now()}-${index}`,
        title,
        content: `由「${topic}」研究流程创建`,
        source: '研究 Agent',
        status: 'open',
      }));
    state.data.tasks = [...created, ...state.data.tasks];
    state.data.today.stats.due_tasks = state.data.tasks.filter((task) => task.status === 'open').length;
    state.data.project.artifacts.unshift({
      kind: 'workflow_task',
      title: `${topic} · Agent 运行结果`,
      source: `${created.length} 个新任务`,
    });
    toast('Agent 已完成编排。');
    render();
  } catch (error) {
    toast(error.message);
  }
}

async function profileCsv(text, filename) {
  const result = await api('/api/v1/demo/data/profile', {
    method: 'POST',
    body: JSON.stringify({ csv_text: text }),
  });
  state.dataset = {
    ...result,
    csv_text: text,
    version: 1,
    transform_log: [],
    name: '新上传的实验数据',
    filename,
  };
  state.experimentDataset = { ...state.dataset };
  state.experimentXColumn = state.experimentDataset.columns?.[0] || '';
  state.experimentYColumn = Object.keys(state.experimentDataset.numeric_columns || {}).at(-1) || '';
  state.dataMode = 'quality';
  toast('数据画像已更新。');
  render();
}

async function handleExperimentFile(file, asTemplate = false) {
  if (!file) return;
  if (file.size > 20 * 1024 * 1024) {
    toast('实验文件不能超过 20MB。');
    return;
  }
  try {
    toast(asTemplate ? '正在读取教师模板…' : '正在分析实验文件…');
    const content = await readFileBase64(file);
    const result = await api('/api/v1/learning/experiments/analyze', {
      method: 'POST',
      body: JSON.stringify({
        filename: file.name,
        content_base64: content,
        use_model: true,
      }),
    });
    const extracted = String(result.extracted_text || '');
    if (asTemplate) {
      state.experimentTemplateText = extracted;
      state.experimentMode = 'report';
    } else if (result.kind === 'table' && result.dataset) {
      state.experimentDataset = result.dataset;
      state.experimentXColumn = result.dataset.columns?.[0] || '';
      state.experimentYColumn = Object.keys(result.dataset.numeric_columns || {}).at(-1) || '';
      state.experimentGroupColumn = result.dataset.columns?.find((column) => !(column in (result.dataset.numeric_columns || {}))) || '';
      resetExperimentProtocolForDataset(result.dataset);
      state.experimentMode = 'table';
    } else {
      state.experimentDocumentText = extracted;
      state.experimentRequirements = extracted;
      const firstTable = result.tables?.[0];
      if (firstTable?.rows?.length) {
        state.experimentDataset = firstTable;
        state.experimentXColumn = firstTable.columns?.[0] || '';
        state.experimentYColumn = Object.keys(firstTable.numeric_columns || {}).at(-1) || '';
        resetExperimentProtocolForDataset(firstTable);
      }
      state.experimentMode = 'table';
    }
    toast(result.kind === 'table' ? '数据已导入，可以开始检查、画图和计算。' : '文件文字已提取，可作为报告要求或模板。');
    render();
  } catch (error) {
    toast(error.message);
  }
}

async function analyzeExperimentPaste() {
  const text = $('#experiment-paste-text')?.value.trim() || '';
  if (!text) {
    toast('先粘贴带表头的 CSV 或从 Excel 复制的表格。');
    return;
  }
  try {
    const result = await api('/api/v1/learning/experiments/analyze-text', {
      method: 'POST',
      body: JSON.stringify({ csv_text: text }),
    });
    state.experimentDataset = result.dataset;
    state.experimentXColumn = result.dataset.columns?.[0] || '';
    state.experimentYColumn = Object.keys(result.dataset.numeric_columns || {}).at(-1) || '';
    state.experimentGroupColumn = '';
    resetExperimentProtocolForDataset(result.dataset);
    state.experimentMode = 'table';
    toast(`已识别 ${result.dataset.row_count} 行数据。`);
    render();
  } catch (error) {
    toast(error.message);
  }
}

async function runExperimentUncertainty() {
  if (!experimentProtocolReady()) return;
  const dataset = state.experimentDataset || state.dataset || state.data.dataset;
  const column = $('#uncertainty-column')?.value;
  const values = (dataset?.rows || [])
    .map((row) => Number(row[column]))
    .filter((value) => Number.isFinite(value));
  if (!column || !values.length) {
    toast('选择一列带数值的测量数据。');
    return;
  }
  try {
    state.experimentUncertainty = await api('/api/v1/learning/experiments/uncertainty', {
      method: 'POST',
      body: JSON.stringify({
        values,
        instrument_error: Number($('#uncertainty-error')?.value || 0),
        distribution: $('#uncertainty-distribution')?.value || 'rectangular',
        coverage_factor: Number($('#uncertainty-k')?.value || 2),
      }),
    });
    render();
  } catch (error) {
    toast(error.message);
  }
}

async function runExperimentFit() {
  if (!experimentProtocolReady()) return;
  const dataset = state.experimentDataset || state.dataset || state.data.dataset;
  const xColumn = $('#fit-x-column')?.value;
  const yColumn = $('#fit-y-column')?.value;
  const points = (dataset?.rows || [])
    .map((row) => ({ x: Number(row[xColumn]), y: Number(row[yColumn]) }))
    .filter((point) => Number.isFinite(point.x) && Number.isFinite(point.y));
  if (points.length < 2) {
    toast('至少需要两组同时有效的 X/Y 数据。');
    return;
  }
  try {
    state.experimentFit = await api('/api/v1/learning/experiments/fit', {
      method: 'POST',
      body: JSON.stringify({
        xs: points.map((point) => point.x),
        ys: points.map((point) => point.y),
      }),
    });
    render();
  } catch (error) {
    toast(error.message);
  }
}

async function generateExperimentReport() {
  if (!experimentProtocolReady()) return;
  if (state.experimentReportBusy) return;
  const dataset = state.experimentDataset || state.dataset || state.data.dataset;
  const title = $('#experiment-report-title')?.value.trim() || '大学实验报告';
  state.experimentRequirements = $('#experiment-requirements')?.value || state.experimentRequirements;
  state.experimentTemplateText = $('#experiment-template-text')?.value || state.experimentTemplateText;
  state.experimentReportBusy = true;
  render();
  try {
    const result = await api('/api/v1/learning/experiments/report', {
      method: 'POST',
      body: JSON.stringify({
        title,
        template_text: state.experimentTemplateText,
        requirements: state.experimentRequirements,
        analysis: {
          dataset: dataset ? {
            filename: dataset.filename,
            row_count: dataset.row_count,
            column_count: dataset.column_count,
            numeric_columns: dataset.numeric_columns,
            quality: dataset.quality,
            correlation: dataset.correlation,
          } : {},
          uncertainty: state.experimentUncertainty,
          fit: state.experimentFit,
          protocol: { ...state.experimentProtocol },
          extracted_document_text: state.experimentDocumentText.slice(0, 10000),
        },
        use_model: true,
      }),
    });
    state.experimentReport = result.markdown || '';
    if (result.warning) toast(result.warning);
  } catch (error) {
    toast(error.message);
  } finally {
    state.experimentReportBusy = false;
    render();
  }
}

async function exportExperimentReport(format) {
  if (!state.experimentReport) {
    toast('先生成一份报告草稿。');
    return;
  }
  try {
    const result = await api('/api/v1/learning/experiments/report/export', {
      method: 'POST',
      body: JSON.stringify({
        title: $('#experiment-report-title')?.value.trim() || '大学实验报告',
        markdown: state.experimentReport,
        format,
      }),
    });
    const binary = atob(result.content_base64);
    const bytes = Uint8Array.from(binary, (character) => character.charCodeAt(0));
    const blob = new Blob([bytes], { type: result.media_type });
    const anchor = document.createElement('a');
    anchor.href = URL.createObjectURL(blob);
    anchor.download = result.filename;
    anchor.click();
    URL.revokeObjectURL(anchor.href);
    toast(`已导出 ${format.toUpperCase()}。`);
  } catch (error) {
    toast(error.message);
  }
}

function downloadExperimentMatlab() {
  if (!experimentProtocolReady()) return;
  const dataset = state.experimentDataset || state.dataset || state.data.dataset;
  if (!dataset?.columns?.length) {
    toast('先导入实验数据。');
    return;
  }
  const protocol = state.experimentProtocol;
  const xIndex = Math.max(1, dataset.columns.indexOf(protocol.chart_x) + 1);
  const yIndex = Math.max(1, dataset.columns.indexOf(protocol.chart_y) + 1);
  const dataFile = `${dataset.filename || 'experiment-data'}.csv`.replaceAll("'", "''");
  const lines = [
    '% NovaFlow 生成的 MATLAB 脚本',
    `% 口径版本：${protocol.version}`,
    `% 实验类型：${protocol.experiment_type}`,
    `% 样本单位：${protocol.sample_unit}`,
    `% 单位 / 量纲：${protocol.unit_note}`,
    `% 重复单位：${protocol.replicate_unit}`,
    `% 缺失值：${protocol.missing_strategy}`,
    `% 异常值：${protocol.outlier_strategy}`,
    `% 不确定度：${protocol.uncertainty_mode}`,
    `% 分析方法：${protocol.analysis_method}`,
    `% 请先把当前数据导出为 ${dataFile}，并与本脚本放在同一目录。`,
    `sourceTable = readtable('${dataFile}', 'VariableNamingRule', 'preserve');`,
    `x = sourceTable{:, ${xIndex}};`,
    `y = sourceTable{:, ${yIndex}};`,
    'valid = isfinite(x) & isfinite(y);',
    'x = x(valid);',
    'y = y(valid);',
    '',
    'figure;',
  ];
  if (protocol.chart_type === 'line') {
    lines.push('plot(x, y, "-o", "LineWidth", 1.5);');
  } else if (protocol.chart_type === 'bar') {
    lines.push('bar(y);');
  } else {
    lines.push('scatter(x, y, 36, "filled");');
  }
  lines.push(
    `xlabel('${String(protocol.chart_x).replaceAll("'", "''")}');`,
    `ylabel('${String(protocol.chart_y).replaceAll("'", "''")}');`,
    `title('${String(dataset.filename || '实验数据').replaceAll("'", "''")}');`,
    'grid on;',
  );
  if (['linear_fit', 'combined'].includes(protocol.analysis_method)) {
    lines.push(
      '',
      '% 线性拟合',
      'coefficients = polyfit(x, y, 1);',
      'fitted = polyval(coefficients, x);',
      'hold on; plot(x, fitted, "-", "LineWidth", 1.8); hold off;',
      'fprintf("拟合式: y = %.6g*x + %.6g\\n", coefficients(1), coefficients(2));',
    );
  }
  if (['uncertainty', 'combined'].includes(protocol.analysis_method)) {
    lines.push(
      '',
      '% 重复测量不确定度；仪器误差请按实验实际值修改',
      `measurements = sourceTable{:, ${yIndex}};`,
      'measurements = measurements(isfinite(measurements));',
      'instrumentError = 0.01;',
      'uA = std(measurements) / sqrt(numel(measurements));',
      'uB = instrumentError / sqrt(3);',
      'uCombined = sqrt(uA^2 + uB^2);',
      'fprintf("uA=%.6g, uB=%.6g, uc=%.6g\\n", uA, uB, uCombined);',
    );
  }
  const blob = new Blob([lines.join('\n')], { type: 'text/plain;charset=utf-8' });
  const anchor = document.createElement('a');
  anchor.href = URL.createObjectURL(blob);
  anchor.download = `${protocol.version || 'studyforge'}-experiment.m`;
  anchor.click();
  URL.revokeObjectURL(anchor.href);
  toast('MATLAB 脚本已生成；公网页面本身仍使用 Python 计算。');
}

function exportExperimentDataCsv() {
  const dataset = state.experimentDataset || state.dataset || state.data.dataset;
  if (!dataset?.columns?.length) return;
  const escape = (value) => {
    const text = String(value ?? '');
    return /[",\n]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text;
  };
  const lines = [
    dataset.columns.map(escape).join(','),
    ...(dataset.rows || []).map((row) => dataset.columns.map((column) => escape(row[column])).join(',')),
  ];
  const blob = new Blob([lines.join('\n')], { type: 'text/csv;charset=utf-8' });
  const anchor = document.createElement('a');
  anchor.href = URL.createObjectURL(blob);
  anchor.download = `${dataset.filename || 'experiment'}-clean.csv`;
  anchor.click();
  URL.revokeObjectURL(anchor.href);
}

function downloadCsv() {
  const dataset = state.dataset || state.data.dataset;
  const numeric = Object.keys(dataset.numeric_columns || {});
  const csv = [
    `分组,${numeric.at(-1) || 'value'}`,
    ...dataset.chart.labels.map((label, index) => `${label},${dataset.chart.values[index]}`),
  ].join('\n');
  const blob = new Blob([csv], { type: 'text/csv;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = 'novaflow-analysis.csv';
  anchor.click();
  URL.revokeObjectURL(url);
}

function bindEvents() {
  // 点已有标注时弹出「移除」小菜单：用 pointerdown 触发，避免 mousedown 改变选区
  document.addEventListener('pointerdown', (event) => {
    const removeMark = event.target.closest('[data-remove-mark]');
    if (!removeMark) return;
    event.preventDefault();
    event.stopPropagation();
    $('.reader-selection-menu')?.remove();
    deleteReaderMark(removeMark.dataset.removeMark);
  }, true);

  document.addEventListener('click', async (event) => {
    const workspaceMode = event.target.closest('[data-workspace-mode]');
    if (workspaceMode) {
      event.preventDefault();
      const mode = workspaceMode.dataset.workspaceMode;
      const nextMode = ['office', 'life'].includes(mode) ? mode : 'study';
      localStorage.setItem('studyforge-workspace-mode', nextMode);
      setView(nextMode === 'study' ? 'today' : nextMode);
      return;
    }
    const aiMode = event.target.closest('[data-ai-mode]');
    if (aiMode) {
      if (aiMode.dataset.aiMode === 'agent' && window.StudyForgeDesktop?.isCloud?.()) {
        window.StudyForgeDesktop.openDownloadCenter?.();
        return;
      }
      window.StudyForgeAgentWorkspace?.setMode?.(aiMode.dataset.aiMode);
      return;
    }
    if (event.target.closest('[data-focus-quick-task]')) {
      const input = $('#quick-task-title');
      input?.scrollIntoView({ block: 'center', behavior: 'smooth' });
      input?.focus();
      return;
    }
    const accountSection = event.target.closest('[data-account-section]');
    if (accountSection) {
      switchAccountSettingsSection(accountSection.dataset.accountSection);
      return;
    }
    if (event.target.closest('[data-account-open-model]')) {
      closeOverlay();
      window.setTimeout(() => openModelSettings(false), 180);
      return;
    }
    const dayNote = event.target.closest('[data-calendar-day-add-note]');
    if (dayNote) {
      openAcademicNoteEditor(dayNote.dataset.calendarDayAddNote);
      return;
    }
    const editCalendarDay = event.target.closest('[data-edit-calendar-day]');
    if (editCalendarDay) {
      openCalendarDayEditMenu(editCalendarDay.dataset.editCalendarDay);
      return;
    }
    const dayEditMode = event.target.closest('[data-calendar-day-edit-mode]');
    if (dayEditMode) {
      const dateValue = dayEditMode.dataset.calendarDate || '';
      const mode = dayEditMode.dataset.calendarDayEditMode;
      if (mode === 'course') openCourseEditor('', dateValue);
      else if (mode === 'task') openCalendarDayTaskEditor(dateValue);
      else if (mode === 'exam') openCalendarDayExamEditor(dateValue);
      else if (mode === 'academic') openAcademicNoteEditor(dateValue);
      return;
    }
    const addAcademicNote = event.target.closest('[data-add-academic-note]');
    if (addAcademicNote) {
      openAcademicNoteEditor(addAcademicNote.dataset.addAcademicNote);
      return;
    }
    const removeMark = event.target.closest('[data-remove-mark]');
    if (removeMark) {
      $('.reader-selection-menu')?.remove();
      return;
    }
    if (!event.target.closest('.reader-selection-menu')) $('.reader-selection-menu')?.remove();
    const noteJump = event.target.closest('[data-note-jump]');
    if (noteJump) {
      focusAnnotationCard(noteJump.dataset.noteJump);
      return;
    }
    const noteLocate = event.target.closest('[data-note-locate]');
    if (noteLocate) {
      locateReaderAnchor(noteLocate.dataset.noteLocate);
      return;
    }
    const markHit = event.target.closest('[data-mark-id]');
    if (markHit) {
      if (!window.getSelection()?.toString().trim()) {
        showMarkMenu(markHit.dataset.markId, event.clientX, event.clientY);
      }
      return;
    }
    const panelTab = event.target.closest('[data-reader-panel]');
    if (panelTab) {
      state.readerPanelTab = panelTab.dataset.readerPanel;
      render();
      return;
    }
    const colorSwatch = event.target.closest('[data-mark-color]');
    if (colorSwatch) {
      state.readerMarkColor = colorSwatch.dataset.markColor;
      syncMarkColorSwatches();
      if (state.annotationQuote && state.selectionAnchor) {
        await applyReaderMark('highlight');
      } else {
        toast('已选好颜色，拖选原文后点「高亮」。');
      }
      return;
    }
    const markAction = event.target.closest('[data-mark-action]');
    if (markAction) {
      await applyReaderMark(markAction.dataset.markAction);
      return;
    }
    if (event.target.closest('[data-reader-undo]')) {
      await undoReaderAction();
      return;
    }
    if (event.target.closest('[data-ai-to-note]')) {
      importAnswerToNote();
      return;
    }
    const nav = event.target.closest('[data-view]');
    if (nav) {
      setView(nav.dataset.view);
      return;
    }
    const jump = event.target.closest('[data-view-jump]');
    if (jump) {
      closeOverlay();
      setView(jump.dataset.viewJump);
      return;
    }
    if (!event.target.closest('.ai-conversation-menu')) {
      $('.ai-conversation-menu')?.remove();
    }
    if (event.target.closest('[data-ai-new]')) {
      await openAiConversation('');
      requestAnimationFrame(() => $('#ai-chat-input')?.focus());
      return;
    }
    const aiConversation = event.target.closest('[data-ai-conversation]');
    if (aiConversation) {
      await openAiConversation(aiConversation.dataset.aiConversation);
      return;
    }
    const aiDelete = event.target.closest('[data-delete-ai-conversation]');
    if (aiDelete) {
      await deleteAiConversation(aiDelete.dataset.deleteAiConversation);
      return;
    }
    if (event.target.closest('[data-toggle-ai-history]')) {
      state.aiHistoryOpen = !state.aiHistoryOpen;
      render();
      return;
    }
    const selectProject = event.target.closest('[data-ai-select-project]');
    if (selectProject) {
      state.aiProjectId = selectProject.dataset.aiSelectProject;
      state.aiConversationId = '';
      state.aiMessages = [];
      touchAiProject(state.aiProjectId);
      render();
      return;
    }
    const projectNewChat = event.target.closest('[data-ai-project-new-chat]');
    if (projectNewChat) {
      state.aiProjectId = projectNewChat.dataset.aiProjectNewChat;
      state.aiConversationId = '';
      state.aiMessages = [];
      touchAiProject(state.aiProjectId);
      render();
      requestAnimationFrame(() => $('#ai-chat-input')?.focus());
      return;
    }
    const projectRename = event.target.closest('[data-ai-rename-project]');
    if (projectRename) {
      openAiRenameDialog('project', projectRename.dataset.aiRenameProject);
      return;
    }
    const projectMenu = event.target.closest('[data-ai-project-menu]');
    if (projectMenu) {
      const box = projectMenu.getBoundingClientRect();
      openAiProjectMenu(projectMenu.dataset.aiProjectMenu, box.right - 170, box.bottom + 5);
      return;
    }
    const archiveProject = event.target.closest('[data-ai-archive-project]');
    if (archiveProject) {
      $('.ai-conversation-menu')?.remove();
      archiveAiProject(archiveProject.dataset.aiArchiveProject);
      return;
    }
    const deleteProject = event.target.closest('[data-ai-delete-project]');
    if (deleteProject) {
      $('.ai-conversation-menu')?.remove();
      await deleteAiProject(deleteProject.dataset.aiDeleteProject);
      return;
    }
    const restoreProject = event.target.closest('[data-ai-restore-project]');
    if (restoreProject) {
      const project = state.aiProjects.find((item) => item.id === restoreProject.dataset.aiRestoreProject);
      if (project) {
        project.archived = false;
        project.lastUsedAt = Date.now();
        state.aiProjectId = project.id;
        persistAiProjects();
        render();
        toast(`项目「${project.name}」已恢复。`);
      }
      return;
    }
    const conversationMenu = event.target.closest('[data-ai-conversation-menu]');
    if (conversationMenu) {
      const box = conversationMenu.getBoundingClientRect();
      openAiConversationMenu(conversationMenu.dataset.aiConversationMenu, box.right - 170, box.bottom + 5);
      return;
    }
    const renameConversation = event.target.closest('[data-ai-rename-conversation]');
    if (renameConversation) {
      $('.ai-conversation-menu')?.remove();
      openAiRenameDialog('conversation', renameConversation.dataset.aiRenameConversation);
      return;
    }
    const archiveConversation = event.target.closest('[data-ai-archive-conversation]');
    if (archiveConversation) {
      $('.ai-conversation-menu')?.remove();
      archiveAiConversation(archiveConversation.dataset.aiArchiveConversation);
      return;
    }
    const unarchiveConversation = event.target.closest('[data-ai-unarchive-conversation]');
    if (unarchiveConversation) {
      state.aiArchivedConversationIds.delete(unarchiveConversation.dataset.aiUnarchiveConversation);
      persistArchivedConversations();
      render();
      toast('对话已恢复到历史记录。');
      return;
    }
    const deleteConversationFromMenu = event.target.closest('[data-ai-delete-conversation]');
    if (deleteConversationFromMenu) {
      $('.ai-conversation-menu')?.remove();
      await deleteAiConversation(deleteConversationFromMenu.dataset.aiDeleteConversation);
      return;
    }
    if (event.target.closest('[data-ai-project-new]')) {
      openAiProjectDialog();
      return;
    }
    if (event.target.closest('[data-ai-pending-folder]')) {
      if (typeof window.showDirectoryPicker === 'function') {
        try {
          const handle = await window.showDirectoryPicker({ mode: 'readwrite' });
          state.aiPendingDirectoryHandle = handle;
          const label = $('#ai-pending-folder-label');
          if (label) label.textContent = `${handle.name} · 已授权读取与写入`;
          const nameInput = $('#ai-project-name');
          if (nameInput && !nameInput.value.trim()) nameInput.value = handle.name;
        } catch (error) {
          if (error?.name !== 'AbortError') toast(`选择文件夹失败：${error.message}`);
        }
      } else {
        $('#ai-pending-project-folder')?.click();
      }
      return;
    }
    if (event.target.closest('[data-ai-project-files]')) {
      $('#ai-project-files')?.click();
      return;
    }
    if (event.target.closest('[data-ai-project-folder]')) {
      await connectAiWorkspaceDirectory();
      return;
    }
    if (event.target.closest('[data-ai-clear-project-files]')) {
      const project = activeAiProject();
      if (project) {
        project.files = [];
        persistAiProjects();
        render();
        toast('已清空当前项目的资料。');
      }
      return;
    }
    const removeProjectFile = event.target.closest('[data-ai-remove-project-file]');
    if (removeProjectFile) {
      const project = activeAiProject();
      const index = Number(removeProjectFile.dataset.aiRemoveProjectFile);
      if (project && Number.isInteger(index) && project.files[index]) {
        project.files.splice(index, 1);
        persistAiProjects();
        render();
      }
      return;
    }
    const aiSuggest = event.target.closest('[data-ai-suggest]');
    if (aiSuggest) {
      const input = $('#ai-chat-input');
      if (input) {
        input.value = aiSuggest.dataset.aiSuggest;
        input.focus();
      }
      return;
    }
    if (event.target.closest('#open-model-from-chat, [data-open-ai-model-settings]')) {
      openModelSettings();
      return;
    }
    const knowledgeMode = event.target.closest('[data-knowledge-mode]');
    if (knowledgeMode) {
      state.knowledgeMode = knowledgeMode.dataset.knowledgeMode;
      render();
      return;
    }
    const calendarMove = event.target.closest('[data-calendar-move]');
    if (calendarMove) {
      const amount = Number(calendarMove.dataset.calendarMove);
      if (state.calendarRange === 'week') {
        state.calendarWeekStart = localDateString(addDays(new Date(`${state.calendarWeekStart}T09:00:00`), amount * 7));
      } else {
        state.calendarMonth = new Date(
          state.calendarMonth.getFullYear(),
          state.calendarMonth.getMonth() + amount,
          1,
        );
      }
      render();
      return;
    }
    if (event.target.closest('[data-calendar-today]')) {
      state.calendarMonth = new Date();
      state.calendarWeekStart = localDateString(startOfWeek(new Date()));
      render();
      return;
    }
    const calendarRange = event.target.closest('[data-calendar-range]');
    if (calendarRange) {
      const nextRange = calendarRange.dataset.calendarRange === 'week' ? 'week' : 'month';
      if (nextRange !== state.calendarRange) {
        if (nextRange === 'month') {
          const weekDate = new Date(`${state.calendarWeekStart}T09:00:00`);
          state.calendarMonth = new Date(weekDate.getFullYear(), weekDate.getMonth(), 1);
        } else {
          const now = new Date();
          const displayedMonth = state.calendarMonth;
          const anchor = displayedMonth.getFullYear() === now.getFullYear() && displayedMonth.getMonth() === now.getMonth()
            ? now : new Date(displayedMonth.getFullYear(), displayedMonth.getMonth(), 1);
          state.calendarWeekStart = localDateString(startOfWeek(anchor));
        }
      }
      state.calendarRange = nextRange;
      saveUiPreferences();
      render();
      return;
    }
    const calendarOpenDay = event.target.closest('[data-calendar-open-day]');
    if (calendarOpenDay) {
      openCalendarDayDetail(calendarOpenDay.dataset.calendarOpenDay);
      return;
    }
    if (event.target.closest('[data-calendar-reset]')) {
      state.calendarStyle = { cellHeight: 114, radius: 14, opacity: 1 };
      state.calendarFilters = { courses: true, tasks: true, exams: true, academic: true };
      state.calendarShowGridLines = true;
      saveUiPreferences();
      render();
      return;
    }
    const examCountdownMode = event.target.closest('[data-exam-countdown-mode]');
    if (examCountdownMode) {
      try {
        await persistWorkspacePreferences({
          exam_countdown_mode: examCountdownMode.dataset.examCountdownMode,
        });
        render();
      } catch (error) {
        toast(error.message);
      }
      return;
    }
    const courseDetail = event.target.closest('[data-course-detail]');
    if (courseDetail) {
      openCourseDetail(courseDetail.dataset.courseDetail);
      return;
    }
    const taskDetail = event.target.closest('[data-task-detail]');
    if (taskDetail) {
      openTaskDetail(taskDetail.dataset.taskDetail);
      return;
    }
    const editTask = event.target.closest('[data-edit-task]');
    if (editTask) {
      openTaskEditor(editTask.dataset.editTask);
      return;
    }
    const deleteTaskButton = event.target.closest('[data-delete-task]');
    if (deleteTaskButton) {
      await deleteLearningTask(deleteTaskButton.dataset.deleteTask);
      return;
    }
    const detailTaskToggle = event.target.closest('[data-toggle-task-detail]');
    if (detailTaskToggle) {
      await toggleLearningTask(detailTaskToggle.dataset.toggleTaskDetail);
      openTaskDetail(detailTaskToggle.dataset.toggleTaskDetail);
      return;
    }
    const examDetail = event.target.closest('[data-exam-detail]');
    if (examDetail) {
      openExamDetail(examDetail.dataset.examDetail);
      return;
    }
    const editExam = event.target.closest('[data-edit-exam]');
    if (editExam) {
      openExamEditor(editExam.dataset.editExam);
      return;
    }
    const deleteExamButton = event.target.closest('[data-delete-exam]');
    if (deleteExamButton) {
      await deleteLearningExam(deleteExamButton.dataset.deleteExam);
      return;
    }
    const editCourse = event.target.closest('[data-edit-course]');
    if (editCourse) {
      openCourseEditor(editCourse.dataset.editCourse);
      return;
    }
    const deleteCourseButton = event.target.closest('[data-delete-course]');
    if (deleteCourseButton) {
      await deleteCourse(deleteCourseButton.dataset.deleteCourse);
      return;
    }
    const duplicateCourseButton = event.target.closest('[data-duplicate-course]');
    if (duplicateCourseButton) {
      await duplicateCourse(duplicateCourseButton.dataset.duplicateCourse);
      return;
    }
    if (event.target.closest('[data-add-course-session]')) {
      state.courseEditSessions = collectCourseSessionsFromForm();
      state.courseEditSessions.push(defaultCourseSession());
      $('#course-session-editor').innerHTML = renderCourseSessionEditor();
      return;
    }
    const removeSession = event.target.closest('[data-remove-course-session]');
    if (removeSession) {
      state.courseEditSessions = collectCourseSessionsFromForm();
      state.courseEditSessions.splice(Number(removeSession.dataset.removeCourseSession), 1);
      $('#course-session-editor').innerHTML = renderCourseSessionEditor();
      return;
    }
    const weekPreset = event.target.closest('[data-week-preset]');
    if (weekPreset) {
      const type = weekPreset.dataset.weekPreset;
      $$('[data-course-week]').forEach((input) => {
        const week = Number(input.dataset.courseWeek);
        input.checked = type === 'all' || (type === 'odd' && week % 2 === 1) || (type === 'even' && week % 2 === 0);
        input.closest('label')?.classList.toggle('is-active', input.checked);
      });
      return;
    }
    const academicDetail = event.target.closest('[data-academic-detail]');
    if (academicDetail) {
      openAcademicEventDetail(academicDetail.dataset.academicDetail);
      return;
    }
    const academicEvent = event.target.closest('[data-edit-academic]');
    if (academicEvent) {
      openAcademicEventEditor(academicEvent.dataset.editAcademic);
      return;
    }
    if (event.target.closest('[data-open-academic-import]')) {
      openAcademicCalendarImporter();
      return;
    }
    if (event.target.closest('[data-extract-academic]')) {
      await extractAcademicCalendarDrafts();
      return;
    }
    if (event.target.closest('[data-import-academic]')) {
      await importAcademicCalendarDrafts();
      return;
    }
    const deleteAcademic = event.target.closest('[data-delete-academic]');
    if (deleteAcademic) {
      await deleteAcademicEvent(deleteAcademic.dataset.deleteAcademic);
      return;
    }
    if (event.target.closest('[data-open-course-import]')) {
      openCourseImporter();
      return;
    }
    if (event.target.closest('[data-open-course-editor]')) {
      openCourseEditor();
      return;
    }
    if (event.target.closest('[data-open-smart-add]')) {
      openSmartAddHub();
      return;
    }
    if (event.target.closest('[data-open-calendar-settings]')) {
      openCalendarSettings();
      return;
    }
    if (event.target.closest('[data-generate-period-times]')) {
      generatePeriodTemplate();
      return;
    }
    if (event.target.closest('[data-add-period]')) {
      const countInput = $('#period-count');
      if (countInput) countInput.value = String(Math.min(16, (Number(countInput.value) || 0) + 1));
      syncPeriodRowCount(true);
      return;
    }
    const removePeriod = event.target.closest('[data-remove-period]');
    if (removePeriod) {
      const periods = collectPeriodTimes();
      periods.splice(Number(removePeriod.dataset.removePeriod), 1);
      $('#period-time-editor').innerHTML = renderPeriodEditor(periods);
      const countInput = $('#period-count');
      if (countInput) countInput.value = String(periods.length);
      return;
    }
    const smartAddMode = event.target.closest('[data-smart-add-mode]');
    if (smartAddMode) {
      const mode = smartAddMode.dataset.smartAddMode;
      closeOverlay();
      window.setTimeout(() => {
        if (mode === 'course') openCourseImporter();
        else if (mode === 'task') openTaskParser();
        else if (mode === 'exam') openExamImporter();
        else if (mode === 'academic') openAcademicCalendarImporter();
      }, 80);
      return;
    }
    const clearSmartImageButton = event.target.closest('[data-clear-smart-image]');
    if (clearSmartImageButton) {
      clearSmartImage(clearSmartImageButton.dataset.clearSmartImage);
      return;
    }
    if (event.target.closest('[data-open-exam-import]')) {
      openExamImporter();
      return;
    }
    if (event.target.closest('[data-extract-exams]')) {
      await extractExamDrafts();
      return;
    }
    if (event.target.closest('[data-import-exams]')) {
      await importExamDrafts();
      return;
    }
    const voiceTarget = event.target.closest('[data-voice-target]');
    if (voiceTarget) {
      startVoiceInput(voiceTarget.dataset.voiceTarget, voiceTarget);
      return;
    }
    if (event.target.closest('[data-extract-courses]')) {
      await extractCourseDrafts();
      return;
    }
    if (event.target.closest('[data-import-course-drafts]')) {
      await importCourseDrafts();
      return;
    }
    if (event.target.closest('[data-task-parse]')) {
      openTaskParser();
      return;
    }
    if (event.target.closest('[data-import-parsed-tasks]')) {
      await importParsedTasks();
      return;
    }
    const literatureMode = event.target.closest('[data-literature-mode]');
    if (literatureMode) {
      state.literatureMode = literatureMode.dataset.literatureMode;
      if (state.literatureMode === 'review' && !state.literatureMatrix) {
        await generateLiteratureReview();
      } else {
        render();
      }
      return;
    }
    const practiceMode = event.target.closest('[data-practice-mode]');
    if (practiceMode) {
      state.practiceMode = practiceMode.dataset.practiceMode;
      render();
      return;
    }
    const dataMode = event.target.closest('[data-data-mode]');
    if (dataMode) {
      state.dataMode = dataMode.dataset.dataMode;
      render();
      return;
    }
    const experimentMode = event.target.closest('[data-experiment-mode]');
    if (experimentMode) {
      state.experimentMode = experimentMode.dataset.experimentMode;
      render();
      return;
    }
    if (event.target.closest('[data-analyze-experiment-paste]')) {
      await analyzeExperimentPaste();
      return;
    }
    if (event.target.closest('[data-run-uncertainty]')) {
      await runExperimentUncertainty();
      return;
    }
    if (event.target.closest('[data-run-fit]')) {
      await runExperimentFit();
      return;
    }
    if (event.target.closest('[data-generate-experiment-report]')) {
      await generateExperimentReport();
      return;
    }
    const exportReport = event.target.closest('[data-export-experiment-report]');
    if (exportReport) {
      await exportExperimentReport(exportReport.dataset.exportExperimentReport);
      return;
    }
    if (event.target.closest('[data-download-matlab]')) {
      downloadExperimentMatlab();
      return;
    }
    if (event.target.closest('[data-export-experiment-data]')) {
      exportExperimentDataCsv();
      return;
    }
    const experimentClean = event.target.closest('[data-experiment-clean]');
    if (experimentClean) {
      await cleanCurrentData(experimentClean.dataset.experimentClean);
      return;
    }
    const workflowMode = event.target.closest('[data-workflow-mode]');
    if (workflowMode) {
      state.workflowMode = workflowMode.dataset.workflowMode;
      render();
      return;
    }
    const libraryDoc = event.target.closest('[data-library-doc]');
    if (libraryDoc) {
      await openLibraryDoc(libraryDoc.dataset.libraryDoc);
      return;
    }
    const todayDoc = event.target.closest('[data-open-today-doc]');
    if (todayDoc) {
      state.view = 'knowledge';
      history.pushState(null, '', '#/knowledge');
      $('#current-title').textContent = titles.knowledge;
      await openLibraryDoc(todayDoc.dataset.openTodayDoc, false);
      render();
      return;
    }
    const libraryView = event.target.closest('[data-library-view]');
    if (libraryView) {
      state.libraryViewMode = libraryView.dataset.libraryView;
      render();
      return;
    }
    if (event.target.closest('[data-toggle-reader-rail]')) {
      state.readerRailCollapsed = !state.readerRailCollapsed;
      render();
      return;
    }
    if (event.target.closest('[data-toggle-immersive]')) {
      enterImmersive();
      return;
    }
    if (event.target.closest('[data-exit-immersive]')) {
      exitImmersive();
      return;
    }
    if (event.target.closest('[data-toggle-page-figure]')) {
      state.libraryShowPageFigure = !state.libraryShowPageFigure;
      render();
      return;
    }
    const formattingButton = event.target.closest('[data-toggle-formatting]');
    if (formattingButton) {
      state.libraryKeepFormatting = state.libraryKeepFormatting === false;
      formattingButton.textContent = state.libraryKeepFormatting ? '原文格式：开' : '原文格式：关';
      refreshReaderText();
      toast(state.libraryKeepFormatting ? '已按原文样式显示。' : '已切换为统一阅读样式。');
      return;
    }
    if (event.target.closest('[data-close-document-answer]')) {
      state.documentAnswer = null;
      render();
      return;
    }
    const moveWorkspace = event.target.closest('[data-move-workspace]');
    if (moveWorkspace) {
      const row = moveWorkspace.closest('[data-workspace-order-row]');
      const direction = Number(moveWorkspace.dataset.direction);
      const sibling = direction < 0 ? row?.previousElementSibling : row?.nextElementSibling;
      if (row && sibling && sibling.matches('[data-workspace-order-row]')) {
        if (direction < 0) row.parentElement.insertBefore(row, sibling);
        else row.parentElement.insertBefore(sibling, row);
      }
      return;
    }
    if (event.target.closest('[data-logout-account]')) {
      await logoutAccount();
      return;
    }
    const workspaceSettingsTab = event.target.closest('[data-workspace-settings-tab]');
    if (workspaceSettingsTab) {
      switchWorkspaceSettingsTab(workspaceSettingsTab.dataset.workspaceSettingsTab);
      return;
    }
    if (event.target.closest('[data-reset-workspace-settings]')) {
      state.hiddenExampleCourses.clear();
      $$('[data-workspace-visible]').forEach((input) => { input.checked = true; });
      const orderGrid = $('.workspace-order-grid');
      if (orderGrid) orderGrid.innerHTML = renderWorkspaceOrderRows({
        workspace_order: DEFAULT_PREFERENCES.workspace_order,
        visible_workspaces: DEFAULT_PREFERENCES.visible_workspaces,
      });
      $$('[data-view-copy-row]').forEach((row) => {
        const title = row.querySelector('[data-view-copy-title]');
        const subtitle = row.querySelector('[data-view-copy-subtitle]');
        const titleVisible = row.querySelector('[data-view-title-visible]');
        const subtitleVisible = row.querySelector('[data-view-subtitle-visible]');
        if (title) title.value = '';
        if (subtitle) subtitle.value = '';
        if (titleVisible) titleVisible.checked = false;
        if (subtitleVisible) subtitleVisible.checked = false;
      });
      $$('[data-today-layout-row]').forEach((row, index) => {
        const widget = row.dataset.todayLayoutRow;
        const preset = DEFAULT_PREFERENCES.today_layout[widget];
        row.querySelector('[data-widget-visible]').checked = true;
        row.querySelector('[data-widget-order]').value = String(preset?.order || index + 1);
        row.querySelector('[data-widget-width]').value = String(preset?.width || 1);
        row.querySelector('[data-widget-height]').value = String(preset?.height || 1);
      });
      return;
    }
    if (event.target.closest('[data-copy-code]')) {
      const code = event.target.closest('.code-block')?.querySelector('code')?.textContent || '';
      navigator.clipboard?.writeText(code);
      toast('代码已复制。');
      return;
    }
    const readerPage = event.target.closest('[data-reader-page]');
    if (readerPage) {
      const page = Number(readerPage.dataset.readerPage);
      if (page >= 1 && page <= (state.activeLibraryDoc?.page_count || 1)) {
        state.activeLibraryPage = page;
        state.selectedQuote = '';
        render();
      }
      return;
    }
    const annotationButton = event.target.closest('[data-library-annotation]');
    if (annotationButton) {
      await createLibraryAnnotation(annotationButton.dataset.libraryAnnotation);
      return;
    }
    if (event.target.closest('[data-load-sample]')) {
      await loadSampleLibraryDoc();
      return;
    }
    const citationPage = event.target.closest('[data-citation-page]');
    if (citationPage?.dataset.citationPage) {
      closeOverlay();
      state.activeLibraryPage = Number(citationPage.dataset.citationPage);
      render();
      return;
    }
    const modelAction = event.target.closest('[data-model-action]');
    if (modelAction) {
      await handleModelProfileAction(
        modelAction.dataset.modelAction,
        modelAction.dataset.profileId,
      );
      return;
    }
    if (event.target.closest('[data-add-model]')) {
      state.modelSettingsShowForm = true;
      await openModelSettings(true);
      return;
    }
    if (event.target.closest('[data-cancel-model-form]')) {
      state.modelSettingsShowForm = false;
      await openModelSettings(false);
      return;
    }
    if (event.target.closest('[data-open-provider-key]')) {
      await openModelProviderPage();
      return;
    }
    if (event.target.closest('[data-copy-provider-key]')) {
      await copyModelProviderPage();
      return;
    }
    if (event.target.closest('[data-discover-models]')) {
      await discoverModelOptions(event.target.closest('[data-discover-models]'));
      return;
    }
    if (event.target.closest('[data-use-discovered-model]')) {
      const choice = event.target.closest('[data-use-discovered-model]').dataset.useDiscoveredModel;
      const input = $('#model-id');
      if (input) input.value = choice;
      toast(`已选择模型 ${choice}。`);
      return;
    }
    const modelDetailButton = event.target.closest('[data-model-detail]');
    if (modelDetailButton) {
      state.modelSettingsSelectedId = modelDetailButton.dataset.modelDetail;
      state.modelSettingsShowForm = false;
      const profile = state.modelProfiles.find((item) => item.id === state.modelSettingsSelectedId);
      if (profile?.status === 'ok' && !profile.is_active) {
        await activateModelProfile(profile.id);
      }
      await openModelSettings(false);
      return;
    }
    const modelSelect = event.target.closest('[data-model-select]');
    if (modelSelect) {
      const profile = state.modelProfiles.find((item) => item.id === modelSelect.dataset.modelSelect);
      if (!profile) return;
      if (profile.status !== 'ok') {
        toast('这个模型还没有测试成功，请先点击“测试”。');
        return;
      }
      try {
        await activateModelProfile(profile.id);
        await openModelSettings(false);
      } catch (error) {
        toast(error.message);
      }
      return;
    }
    if (event.target.closest('[data-return-model-settings]')) {
      await openModelSettings(false);
      return;
    }
    if (event.target.closest('[data-confirm-leave-model]')) {
      closeOverlay();
      return;
    }
    const focusTaskChoice = event.target.closest('[data-focus-task-choice]');
    if (focusTaskChoice) {
      state.focusPlannerTaskId = focusTaskChoice.dataset.focusTaskChoice;
      state.focusPlannerTaskTitle = focusTaskChoice.dataset.focusTaskChoice
        ? focusTaskChoice.querySelector('span')?.textContent.trim() || '专注任务'
        : '自由专注';
      state.focusPlannerTaskLegacy = focusTaskChoice.dataset.focusTaskLegacy === 'true';
      state.focusWarningAccepted = false;
      $$('.focus-task-choice').forEach((button) => {
        button.classList.toggle('is-active', button === focusTaskChoice);
      });
      updateFocusPlanWarning();
      return;
    }
    const focusPlanPreset = event.target.closest('[data-focus-plan-preset]');
    if (focusPlanPreset) {
      const value = focusPlanPreset.dataset.focusPlanPreset;
      if (value !== 'custom') {
        const [study, rest] = value.split(':').map(Number);
        if ($('#focus-study-minutes')) $('#focus-study-minutes').value = study;
        if ($('#focus-break-minutes')) $('#focus-break-minutes').value = rest;
      } else {
        $('#focus-study-minutes')?.focus();
      }
      state.focusWarningAccepted = false;
      updateFocusPlanWarning();
      return;
    }
    if (event.target.closest('#start-focus-plan')) {
      startPlannedFocus();
      return;
    }
    const focusReview = event.target.closest('[data-focus-task-review]');
    if (focusReview) {
      await handleFocusTaskReview(focusReview.dataset.focusTaskReview === 'done');
      return;
    }
    const focusPreset = event.target.closest('[data-focus-preset]');
    if (focusPreset) {
      chooseFocusPreset(focusPreset.dataset.focusPreset);
      return;
    }
    const questionButton = event.target.closest('[data-question-id]');
    if (questionButton) {
      state.activeQuestion = questionButton.dataset.questionId;
      state.selectedAnswer = '';
      render();
      return;
    }
    const reviewQuestion = event.target.closest('[data-review-question]');
    if (reviewQuestion) {
      state.activeQuestion = reviewQuestion.dataset.reviewQuestion;
      state.practiceMode = 'practice';
      state.selectedAnswer = '';
      render();
      return;
    }
    const taskToggle = event.target.closest('[data-task-toggle]');
    if (taskToggle) {
      await toggleTask(taskToggle.dataset.taskToggle);
      return;
    }
    const learningTaskToggle = event.target.closest('[data-learning-task-toggle]');
    if (learningTaskToggle) {
      await toggleLearningTask(learningTaskToggle.dataset.learningTaskToggle);
      return;
    }
    const option = event.target.closest('[data-answer]');
    if (option) {
      state.selectedAnswer = option.dataset.answer;
      render();
      return;
    }
    const savePaper = event.target.closest('[data-save-paper]');
    if (savePaper) {
      await togglePaper(savePaper.dataset.savePaper);
      return;
    }
    const suggestion = event.target.closest('[data-ask-suggestion]');
    if (suggestion) {
      await askQuestion(suggestion.dataset.askSuggestion);
      return;
    }
    const answerAction = event.target.closest('[data-answer-action]');
    if (answerAction) {
      closeOverlay();
      await handleAnswerAction(answerAction.dataset.answerAction);
      return;
    }
    if (event.target.closest('[data-create-study-pack]')) {
      await createStudyPack();
      return;
    }
    const citationButton = event.target.closest('[data-open-citation]');
    if (citationButton) {
      openCitation(citationButton.dataset.openCitation);
      return;
    }
    const deleteDoc = event.target.closest('[data-delete-doc]');
    if (deleteDoc) {
      event.stopPropagation();
      await deleteDocument(deleteDoc.dataset.deleteDoc);
      return;
    }
    const deleteNoteButton = event.target.closest('[data-delete-annotation]');
    if (deleteNoteButton) {
      await deleteAnnotation(deleteNoteButton.dataset.deleteAnnotation);
      return;
    }
    const qaDoc = event.target.closest('[data-qa-doc]');
    if (qaDoc) {
      state.qaDocumentId = qaDoc.dataset.qaDoc;
      state.qaThread = [];
      state.qaCitations = [];
      state.qaExternal = [];
      render();
      return;
    }
    const qaPage = event.target.closest('[data-qa-page]');
    if (qaPage) {
      const targetPage = Math.max(1, Number(qaPage.dataset.qaPage) || 1);
      const docId = state.qaDocumentId || state.libraryDocs[0]?.document_id;
      if (docId) {
        state.knowledgeMode = 'reader';
        state.qaDocumentId = docId;
        openLibraryDoc(docId).then(() => {
          state.activeLibraryPage = targetPage;
          render();
        }).catch(() => {});
      }
      return;
    }
    if (event.target.closest('[data-qa-to-note]')) {
      const lastAnswer = [...state.qaThread].reverse().find(
        (message) => message.role === 'assistant' && message.text,
      );
      if (lastAnswer) {
        state.annotationNote = lastAnswer.text;
        state.knowledgeMode = 'reader';
        state.readerPanelTab = 'notes';
        render();
        toast('已放进笔记框，确认后点保存笔记。');
      }
      return;
    }
    const selectPaper = event.target.closest('[data-select-paper]');
    if (selectPaper) {
      state.activePaperId = selectPaper.dataset.selectPaper;
      render();
      return;
    }
    if (event.target.closest('[data-generate-review]')) {
      await generateLiteratureReview();
      return;
    }
    const cleanButton = event.target.closest('[data-clean-data]');
    if (cleanButton) {
      await cleanCurrentData(cleanButton.dataset.cleanData);
      return;
    }
    const closeOverlayButton = event.target.closest('[data-close-overlay]');
    if (
      closeOverlayButton
      && $('#page-overlay')?.classList.contains('model-overlay')
    ) {
      requestCloseModelSettings();
      return;
    }
    if (closeOverlayButton) {
      if (state.focusSession) {
        await closeFocusMode();
      } else {
        closeOverlay();
      }
      return;
    }
    if (event.target.closest('[data-close-drawer]')) {
      closeOverlay();
      return;
    }
    const action = event.target.closest('[data-action]');
    if (action?.dataset.action === 'submit-answer') {
      await submitAnswer();
      return;
    }
    if (action?.dataset.action === 'next-question') {
      const questions = state.data.practice.questions;
      const index = questions.findIndex((item) => item.id === state.activeQuestion);
      state.activeQuestion = questions[(index + 1) % questions.length].id;
      state.selectedAnswer = '';
      render();
      return;
    }
    if (action?.dataset.action === 'start-focus') {
      openFocusPlanner(
        action.dataset.focusTaskId || '',
        action.dataset.focusTaskTitle || '',
      );
      return;
    }
    if (action?.dataset.action === 'toggle-focus') {
      await toggleFocusTimer();
      return;
    }
    if (action?.dataset.action === 'reset-focus') {
      resetFocusTimer();
      return;
    }
    if (action?.dataset.action === 'skip-focus') {
      await finishFocusPhase();
      return;
    }
    if (event.target.closest('[data-download-csv]')) {
      downloadCsv();
      return;
    }
    if (event.target.closest('[data-download-report]')) {
      await downloadProjectReport();
      return;
    }
    const exportCareer = event.target.closest('[data-export-career]');
    if (exportCareer) {
      exportCareerProject(exportCareer.dataset.exportCareer);
    }
  });

  document.addEventListener('submit', async (event) => {
    if (event.target.id === 'experiment-protocol-form') {
      event.preventDefault();
      confirmExperimentProtocol(event.target);
      return;
    }
    if (event.target.id === 'knowledge-form') {
      event.preventDefault();
      const input = $('#knowledge-question');
      await askQuestion(input.value);
      return;
    }
    if (event.target.id === 'ai-chat-form') {
      event.preventDefault();
      await sendAiMessage();
      return;
    }
    if (event.target.id === 'ai-project-form') {
      event.preventDefault();
      const name = $('#ai-project-name')?.value.trim();
      if (!name) return;
      if (state.aiProjects.some((project) => project.name.trim().toLocaleLowerCase('zh-CN') === name.toLocaleLowerCase('zh-CN'))) {
        toast('已经有同名工作项目，请换一个名称。');
        return;
      }
      const project = makeAiProject(name);
      const pendingFiles = [...state.aiPendingProjectFiles];
      const pendingDirectory = state.aiPendingDirectoryHandle;
      state.aiProjects.push(project);
      state.aiProjectId = project.id;
      promoteAiProjectToVisible(project.id);
      state.aiProjectFilesOpen = false;
      if (pendingDirectory) {
        state.aiDirectoryHandles[project.id] = pendingDirectory;
        project.directoryName = pendingDirectory.name;
        project.environment = 'device';
      }
      persistAiProjects();
      closeOverlay();
      render();
      toast(`已创建项目「${project.name}」。`);
      state.aiPendingProjectFiles = [];
      state.aiPendingDirectoryHandle = null;
      if (pendingDirectory) {
        try {
          await saveAiDirectoryHandle(project.id, pendingDirectory);
        } catch {
          // Mocked or non-cloneable handles can still be used for this session.
        }
        await importAiDirectoryHandle(pendingDirectory, project);
      } else if (pendingFiles.length) {
        await importAiProjectFiles(pendingFiles, true);
      }
      return;
    }
    if (event.target.id === 'ai-rename-form') {
      event.preventDefault();
      const kind = event.target.dataset.aiRenameKind;
      const id = event.target.dataset.aiRenameId;
      const value = $('#ai-rename-value')?.value.trim();
      if (!value) return;
      try {
        if (kind === 'project') {
          const project = state.aiProjects.find((item) => item.id === id);
          if (project) {
            if (state.aiProjects.some((item) => (
              item.id !== id
              && item.name.trim().toLocaleLowerCase('zh-CN') === value.toLocaleLowerCase('zh-CN')
            ))) {
              toast('已经有同名工作项目，请换一个名称。');
              return;
            }
            project.name = value.slice(0, 60);
            touchAiProject(project.id);
            persistAiProjects();
          }
        } else {
          const updated = await api(`/api/v1/learning/ai/conversations/${encodeURIComponent(id)}`, {
            method: 'PATCH',
            body: JSON.stringify({ title: value.slice(0, 80) }),
          });
          state.aiConversations = state.aiConversations.map((item) => (
            item.id === id ? { ...item, ...updated } : item
          ));
        }
        closeOverlay();
        render();
        toast('名称已保存。');
      } catch (error) {
        toast(error.message);
      }
      return;
    }
    if (event.target.id === 'literature-form') {
      event.preventDefault();
      await searchLiterature($('#literature-query').value.trim());
      return;
    }
    if (event.target.id === 'workflow-form') {
      event.preventDefault();
      await runWorkflow($('#workflow-kind').value, $('#workflow-topic').value.trim());
      return;
    }
    if (event.target.id === 'paper-note-form') {
      event.preventDefault();
      await savePaperNote();
      return;
    }
    if (event.target.id === 'career-form') {
      event.preventDefault();
      await createCareerProject();
      return;
    }
    if (event.target.id === 'document-ask-form') {
      event.preventDefault();
      await askCurrentDocument();
      return;
    }
    if (event.target.id === 'calendar-task-form') {
      event.preventDefault();
      await addCalendarTask(
        $('#calendar-task-title').value,
        $('#calendar-task-date').value,
      );
      return;
    }
    if (event.target.id === 'calendar-course-form') {
      event.preventDefault();
      await addCalendarCourse();
      return;
    }
    if (event.target.id === 'course-edit-form') {
      event.preventDefault();
      await saveCourseEdit(event.target);
      return;
    }
    if (event.target.id === 'task-edit-form') {
      event.preventDefault();
      await saveTaskEdit(event.target);
      return;
    }
    if (event.target.id === 'exam-edit-form') {
      event.preventDefault();
      await saveExamEdit(event.target);
      return;
    }
    if (event.target.id === 'academic-event-edit-form') {
      event.preventDefault();
      await saveAcademicEvent(event.target);
      return;
    }
    if (event.target.id === 'academic-note-create-form') {
      event.preventDefault();
      await saveAcademicNote(event.target);
      return;
    }
    if (event.target.id === 'calendar-day-task-form') {
      event.preventDefault();
      await saveCalendarDayTask(event.target);
      return;
    }
    if (event.target.id === 'calendar-day-exam-form') {
      event.preventDefault();
      await saveCalendarDayExam(event.target);
      return;
    }
    if (event.target.id === 'calendar-settings-form') {
      event.preventDefault();
      await saveCalendarSettings(event.target);
      return;
    }
    if (event.target.id === 'course-import-form') {
      event.preventDefault();
      await importCalendarCourses();
      return;
    }
    if (event.target.id === 'exam-create-form') {
      event.preventDefault();
      await addExam();
      return;
    }
    if (event.target.id === 'model-profile-form') {
      event.preventDefault();
      try {
        await saveModelProfile();
      } catch (error) {
        toast(error.message);
      }
      return;
    }
    if (event.target.id === 'login-form') {
      event.preventDefault();
      await submitLogin(event.target);
      return;
    }
    if (event.target.id === 'profile-form') {
      event.preventDefault();
      await saveProfile(event.target);
      return;
    }
    if (event.target.id === 'workspace-settings-form') {
      event.preventDefault();
      await saveWorkspaceSettings(event.target);
      return;
    }
    if (event.target.id === 'task-parse-form') {
      event.preventDefault();
      await parseTaskPlan();
      return;
    }
    if (event.target.id === 'quick-task-form') {
      event.preventDefault();
      await quickAddTask($('#quick-task-title').value);
    }
  });

  document.addEventListener('dblclick', (event) => {
    if (state.view !== 'calendar') return;
    if (event.target.closest('button, a, input, textarea, select')) return;
    const dateCell = event.target.closest('[data-calendar-date]');
    if (!dateCell) return;
    openCalendarDayDetail(dateCell.dataset.calendarDate);
  });

  document.addEventListener('change', async (event) => {
    if (event.target.matches('[data-toggle-today-completed]')) {
      state.todayShowCompleted = event.target.checked;
      render();
      return;
    }
    if (event.target.id === 'ai-model-select') {
      const select = event.target;
      select.disabled = true;
      try {
        await activateModelProfile(select.value);
      } catch (error) {
        toast(error.message);
        await refreshModelProfiles();
      }
      render();
      return;
    }
    if (event.target.id === 'ai-project-select') {
      state.aiProjectId = event.target.value;
      state.aiConversationId = '';
      state.aiMessages = [];
      touchAiProject(state.aiProjectId);
      persistAiProjects();
      render();
      return;
    }
    if (event.target.id === 'ai-environment-select') {
      const project = activeAiProject();
      if (project) {
        project.environment = event.target.value === 'device' ? 'device' : 'cloud';
        persistAiProjects();
      }
      return;
    }
    if (event.target.id === 'ai-permission-select') {
      const project = activeAiProject();
      if (project) {
        project.permission = ['project', 'approval', 'full'].includes(event.target.value)
          ? event.target.value
          : 'project';
        persistAiProjects();
      }
      return;
    }
    if (event.target.id === 'ai-project-instructions') {
      const project = state.aiProjects.find(
        (item) => item.id === event.target.dataset.aiProjectId,
      );
      if (project) {
        project.instructions = event.target.value.slice(0, 12000);
        persistAiProjects();
      }
      return;
    }
    if (event.target.id === 'ai-project-files') {
      const files = event.target.files;
      if (files?.length) await importAiProjectFiles(files, false);
      event.target.value = '';
      return;
    }
    if (event.target.id === 'ai-project-folder') {
      const files = event.target.files;
      if (files?.length) await importAiProjectFiles(files, true);
      event.target.value = '';
      return;
    }
    if (event.target.id === 'ai-pending-project-folder') {
      state.aiPendingProjectFiles = [...(event.target.files || [])];
      const label = $('#ai-pending-folder-label');
      const folderName = state.aiPendingProjectFiles[0]?.webkitRelativePath?.split('/')[0]
        || state.aiPendingProjectFiles[0]?.name
        || '';
      if (label) {
        label.textContent = state.aiPendingProjectFiles.length
          ? `${folderName} · 已选择 ${state.aiPendingProjectFiles.length} 个文件`
          : '可先命名项目，也可以直接选择文件夹。';
      }
      const nameInput = $('#ai-project-name');
      if (nameInput && !nameInput.value.trim() && folderName) nameInput.value = folderName;
      return;
    }
    if (event.target.id === 'model-provider') {
      const preset = MODEL_PRESETS[event.target.value] || MODEL_PRESETS.custom;
      $('#model-id').value = preset.model;
      $('#model-base-url').value = preset.base;
      $('#model-name').value = preset.label;
      const note = $('#model-provider-note');
      const url = $('#model-provider-url');
      if (note) note.textContent = preset.note;
      if (url) url.textContent = preset.api_key_url || '自定义接口无需官方 Key 页面';
      return;
    }
    if (event.target.matches('[data-calendar-filter]')) {
      state.calendarFilters[event.target.dataset.calendarFilter] = event.target.checked;
      saveUiPreferences();
      render();
      return;
    }
    if (event.target.matches('[data-calendar-grid-lines]')) {
      state.calendarShowGridLines = event.target.checked;
      saveUiPreferences();
      render();
      return;
    }
    if (event.target.matches('[data-calendar-style]')) {
      const key = event.target.dataset.calendarStyle;
      state.calendarStyle[key] = Number(event.target.value);
      saveUiPreferences();
      render();
      return;
    }
    if (event.target.matches('[data-smart-image-input]')) {
      const file = event.target.files?.[0];
      if (file) await setSmartImage(event.target.dataset.smartImageKind, file);
      return;
    }
    if (event.target.id === 'experiment-file') {
      const file = event.target.files?.[0];
      if (file) await handleExperimentFile(file, false);
      return;
    }
    if (event.target.id === 'experiment-template-file') {
      const file = event.target.files?.[0];
      if (file) await handleExperimentFile(file, true);
      return;
    }
    if (event.target.matches('[data-experiment-chart]')) {
      const key = event.target.dataset.experimentChart;
      if (key === 'type') state.experimentChartType = event.target.value;
      else if (key === 'x') state.experimentXColumn = event.target.value;
      else if (key === 'y') state.experimentYColumn = event.target.value;
      else if (key === 'group') state.experimentGroupColumn = event.target.value;
      if (state.experimentProtocol.confirmed) {
        state.experimentProtocol = {
          ...state.experimentProtocol,
          confirmed: false,
          version: '',
          confirmedAt: '',
          chart_type: state.experimentChartType,
          chart_x: state.experimentXColumn,
          chart_y: state.experimentYColumn,
        };
        toast('图表字段已修改，请重新确认分析口径。');
      }
      render();
      return;
    }
    if (
      event.target.matches('[data-course-field="time_mode"]')
      || event.target.matches('[data-course-field="period_start"]')
      || event.target.matches('[data-course-field="period_end"]')
      || event.target.matches('[data-course-field="start_time"]')
      || event.target.matches('[data-course-field="end_time"]')
    ) {
      syncCourseImportDraftTime(event.target.closest('[data-course-draft]'));
      return;
    }
    if (event.target.id === 'period-count') {
      syncPeriodRowCount();
      return;
    }
    if (event.target.matches('[data-period-start]') || event.target.matches('[data-period-end]')) {
      applyFixedPeriodDuration(
        event.target.closest('[data-period-row]'),
        event.target.matches('[data-period-end]') ? 'end' : 'start',
      );
      return;
    }
    if (event.target.matches('[data-session-field="mode"]')) {
      state.courseEditSessions = collectCourseSessionsFromForm();
      $('#course-session-editor').innerHTML = renderCourseSessionEditor();
      return;
    }
    if (event.target.matches('[data-course-week]')) {
      event.target.closest('label')?.classList.toggle('is-active', event.target.checked);
      return;
    }
    if (event.target.id === 'semester-start' || event.target.id === 'semester-end') {
      const start = $('#semester-start')?.value;
      const end = $('#semester-end')?.value;
      if (start && end) {
        const days = Math.floor((new Date(`${end}T09:00:00`) - new Date(`${start}T09:00:00`)) / 86400000);
        const label = $('#semester-week-count');
        if (label) label.textContent = `共 ${Math.max(1, Math.ceil((days + 1) / 7))} 周`;
      }
      return;
    }
    if (event.target.matches('[data-source-toggle]')) {
      const sourceId = event.target.dataset.sourceToggle;
      if (event.target.checked) state.knowledgeSourceIds.add(sourceId);
      else state.knowledgeSourceIds.delete(sourceId);
      render();
      return;
    }
    if (event.target.matches('[data-parsed-task-check]')) {
      const checked = $$('[data-parsed-task-check]:checked').length;
      const button = $('[data-import-parsed-tasks]');
      if (button) button.textContent = checked ? `导入 ${checked} 项任务` : '请选择任务';
      return;
    }
    if (event.target.id === 'library-file') {
      const file = event.target.files?.[0];
      if (file) await uploadLibraryFile(file);
      return;
    }
    if (event.target.id !== 'csv-file') return;
    const file = event.target.files?.[0];
    if (!file) return;
    try {
      const text = await file.text();
      await profileCsv(text, file.name);
    } catch (error) {
      toast(error.message);
    }
  });

  document.addEventListener('input', (event) => {
    if (event.target.matches('[data-calendar-style]')) {
      const key = event.target.dataset.calendarStyle;
      const value = Number(event.target.value);
      state.calendarStyle[key] = value;
      const sheet = $('.calendar-sheet');
      if (sheet) {
        if (key === 'cellHeight') sheet.style.setProperty('--calendar-cell-height', `${value}px`);
        else if (key === 'radius') sheet.style.setProperty('--calendar-radius', `${value}px`);
        else if (key === 'opacity') sheet.style.setProperty('--calendar-opacity', String(value));
        if (key === 'cellHeight') scheduleCalendarRenderScale();
      }
      const output = event.target.closest('label')?.querySelector('output');
      if (output) output.textContent = key === 'opacity' ? `${Math.round(value * 100)}%` : `${value}px`;
      return;
    }
    if (event.target.id === 'focus-study-minutes' || event.target.id === 'focus-break-minutes') {
      state.focusWarningAccepted = false;
      updateFocusPlanWarning();
      return;
    }
    if (event.target.id === 'period-count') {
      schedulePeriodCountSync();
      return;
    }
    if (
      event.target.matches('[data-period-start]')
      || event.target.matches('[data-period-end]')
    ) {
      applyFixedPeriodDuration(
        event.target.closest('[data-period-row]'),
        event.target.matches('[data-period-end]') ? 'end' : 'start',
      );
    }
  });

  document.addEventListener('keydown', (event) => {
    if (
      event.target.id === 'ai-chat-input'
      && event.key === 'Enter'
      && !event.shiftKey
      && !event.isComposing
    ) {
      event.preventDefault();
      $('form#ai-chat-form')?.requestSubmit();
      return;
    }
    if ((event.ctrlKey || event.metaKey) && event.key === 'Enter' && event.target.id === 'knowledge-question') {
      event.preventDefault();
      askQuestion(event.target.value);
    }
    if (state.focusSession && $('#page-overlay')) {
      if (event.key === ' ' && !['INPUT', 'TEXTAREA', 'SELECT'].includes(event.target.tagName)) {
        event.preventDefault();
        toggleFocusTimer();
        return;
      }
      if (event.key.toLowerCase() === 'r') {
        event.preventDefault();
        resetFocusTimer();
        return;
      }
      if (event.key.toLowerCase() === 's') {
        event.preventDefault();
        finishFocusPhase();
        return;
      }
    }
    if (event.key === 'Escape') {
      if (state.user?.anonymous && $('#page-overlay')?.classList.contains('login-overlay')) {
        event.preventDefault();
        return;
      }
      document.body.classList.remove('menu-open');
      if (state.immersiveReader) {
        exitImmersive();
      } else if (state.focusSession) closeFocusMode();
      else closeOverlay();
    }
    if (
      (event.ctrlKey || event.metaKey)
      && event.key.toLowerCase() === 'z'
      && !['INPUT', 'TEXTAREA'].includes(event.target.tagName)
      && state.view === 'knowledge'
      && state.knowledgeMode === 'reader'
    ) {
      event.preventDefault();
      undoReaderAction();
    }
  });

  document.addEventListener('fullscreenchange', handleFullscreenChange);

  // 输入即入 state：上传完成后的延迟 render()、切换页码等重建不会吞掉用户刚写的内容
  document.addEventListener('input', (event) => {
    const target = event.target;
    if (!target || !target.id) return;
    if (target.id === 'annotation-quote') state.annotationQuote = target.value;
    else if (target.id === 'annotation-note') state.annotationNote = target.value;
    else if (target.id === 'document-question') state.documentQuestion = target.value;
  });

  document.addEventListener('mouseup', () => {
    if (state.knowledgeMode !== 'reader' || state.libraryViewMode !== 'text') return;
    const selection = window.getSelection();
    const selected = selection?.toString().trim() || '';
    if (!selected || !selection.anchorNode) return;
    const target = selection.anchorNode.parentElement;
    if (!target?.closest('[data-reader-text]')) return;
    state.selectedQuote = selected.slice(0, 5000);
    state.annotationQuote = state.selectedQuote;
    state.selectionAnchor = captureReaderSelection();
    const quote = $('#annotation-quote');
    if (quote) quote.value = state.selectedQuote;
    const label = $('#selected-quote');
    if (label) label.textContent = state.selectedQuote;
    syncSelectionBanner();
  });

  document.addEventListener('contextmenu', (event) => {
    const aiConversation = event.target.closest('[data-ai-conversation-context]');
    if (aiConversation) {
      event.preventDefault();
      openAiConversationMenu(
        aiConversation.dataset.aiConversationContext,
        event.clientX,
        event.clientY,
      );
      return;
    }
    const aiProject = event.target.closest('[data-ai-project-context]');
    if (aiProject) {
      event.preventDefault();
      openAiProjectMenu(
        aiProject.dataset.aiProjectContext,
        event.clientX,
        event.clientY,
      );
      return;
    }
    if (state.view !== 'knowledge' || state.knowledgeMode !== 'reader') return;
    const target = event.target.closest('[data-reader-text]');
    if (!target) return;
    const selected = window.getSelection()?.toString().trim() || '';
    if (!selected) return;
    event.preventDefault();
    state.selectedQuote = selected.slice(0, 5000);
    state.annotationQuote = state.selectedQuote;
    showReaderSelectionMenu(state.annotationQuote, event.clientX, event.clientY);
  });

  document.addEventListener('paste', async (event) => {
    const zone = $('.smart-image-dropzone[data-smart-image-kind]');
    if (!zone) return;
    const imageItem = [...(event.clipboardData?.items || [])]
      .find((item) => item.type.startsWith('image/'));
    const file = imageItem?.getAsFile();
    if (!file) return;
    event.preventDefault();
    await setSmartImage(zone.dataset.smartImageKind, file);
    toast('截图已粘贴，可以直接智能识别。');
  });

  document.addEventListener('dragover', (event) => {
    const zone = event.target.closest?.('.smart-image-dropzone');
    if (!zone) return;
    event.preventDefault();
    zone.classList.add('is-dragging');
  });

  document.addEventListener('dragleave', (event) => {
    const zone = event.target.closest?.('.smart-image-dropzone');
    if (zone) zone.classList.remove('is-dragging');
  });

  document.addEventListener('drop', async (event) => {
    const zone = event.target.closest?.('.smart-image-dropzone');
    if (!zone) return;
    event.preventDefault();
    zone.classList.remove('is-dragging');
    const file = [...(event.dataTransfer?.files || [])]
      .find((item) => item.type.startsWith('image/'));
    if (file) await setSmartImage(zone.dataset.smartImageKind, file);
  });

  $('#mobile-menu').addEventListener('click', () => document.body.classList.add('menu-open'));
  $('#mobile-scrim').addEventListener('click', () => document.body.classList.remove('menu-open'));
  $('#account-settings-button').addEventListener('click', () => openAccountSettings());
  window.addEventListener('resize', scheduleAdaptiveScroll);
  window.addEventListener('resize', scheduleCalendarRenderScale);
}

async function loadBootstrap() {
  const data = await api('/api/v1/demo/bootstrap');
  const account = await api('/api/v1/experience/me');
  state.data = data;
  state.user = account;
  state.data.user = account;
  const cloudPreferences = account.auth_source === 'cloud'
    ? localStorage.getItem(`studyforge-cloud-preferences:${account.user_id}`)
    : null;
  state.preferences = mergedPreferences(
    account.anonymous
      ? loadGuestPreferences()
      : account.auth_source === 'cloud'
        ? safeJson(cloudPreferences, account.preferences)
        : account.preferences,
  );
  state.hiddenExampleCourses = new Set(state.preferences.hidden_example_courses || []);
  state.dataset = data.dataset;
  if (!state.knowledgeSourceIds.size) {
    state.knowledgeSourceIds = new Set(
      data.knowledge.sources.map((source) => source.document_id),
    );
  }
  $('#loading-state').hidden = true;
  await refreshLibraryDocs();
  await refreshModelProfiles();
  await refreshAiConversations();
  await refreshLearningPlan();
  await window.StudyForgePracticeFeature?.loadBooks?.();
  if (account.anonymous && !window.StudyForgeAuth?.state?.enabled) {
    await loadLocalSetupStatus();
  }
  if (
    !['office', 'life'].includes(state.view)
    && !state.preferences.visible_workspaces.includes(state.view)
  ) {
    state.view = 'today';
    history.replaceState(null, '', '#/today');
    $('#current-title').textContent = titles.today;
  }
  render();
  applyWorkspacePreferences();
  if (account.anonymous && !window.StudyForgeAuth?.state?.enabled) showLoginGate();
}

async function refreshLibraryDocs(preferredId = '') {
  try {
    const data = await api('/api/v1/library/documents');
    state.libraryDocs = data.items || [];
    const targetId = preferredId
      || (state.libraryDocs.some((item) => item.document_id === state.activeLibraryId)
        ? state.activeLibraryId
        : state.libraryDocs[0]?.document_id);
    if (targetId) {
      await openLibraryDoc(targetId, false);
    } else {
      state.activeLibraryId = '';
      state.activeLibraryDoc = null;
      state.libraryAnnotations = [];
    }
  } catch (error) {
    state.libraryDocs = [];
  }
}

async function openLibraryDoc(documentId, shouldRender = true) {
  const changedDocument = state.activeLibraryId !== documentId;
  if (!changedDocument && state.activeLibraryDoc) return;
  const [document, annotations] = await Promise.all([
    api(`/api/v1/library/documents/${encodeURIComponent(documentId)}`),
    api(`/api/v1/library/documents/${encodeURIComponent(documentId)}/annotations`),
  ]);
  state.activeLibraryId = documentId;
  state.activeLibraryDoc = document;
  state.libraryAnnotations = annotations.items || [];
  state.activeLibraryPage = 1;
  if (changedDocument) state.libraryViewMode = 'text';
  if (changedDocument) {
    // 只有真正切换教材时才清空草稿，避免重复打开同一本把刚写的内容冲掉
    state.selectedQuote = '';
    state.annotationQuote = '';
    state.annotationNote = '';
    state.selectionAnchor = null;
    state.readerHistory = [];
    state.documentAnswer = null;
    state.documentQuestion = '';
  }
  if (shouldRender) render();
}

function readFileBase64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const value = String(reader.result || '');
      resolve(value.includes(',') ? value.split(',', 2)[1] : value);
    };
    reader.onerror = () => reject(new Error('文件读取失败'));
    reader.readAsDataURL(file);
  });
}

function uploadJsonWithProgress(path, payload, onProgress) {
  return new Promise((resolve, reject) => {
    const request = new XMLHttpRequest();
    request.open('POST', path);
    request.withCredentials = true;
    request.setRequestHeader('Content-Type', 'application/json');
    request.upload.addEventListener('progress', (event) => {
      if (event.lengthComputable) onProgress?.(event.loaded / event.total, event.loaded, event.total);
    });
    request.addEventListener('load', () => {
      let body = {};
      try {
        body = JSON.parse(request.responseText || '{}');
      } catch {
        body = {};
      }
      if (request.status >= 200 && request.status < 300) resolve(body);
      else reject(new Error(body.detail?.message || body.detail || `上传失败 (${request.status})`));
    });
    request.addEventListener('error', () => reject(new Error('上传中断，请检查服务是否运行')));
    request.send(JSON.stringify(payload));
  });
}

function renderLibraryProgress(stage, detail, percent, error = false) {
  const hasValue = Number.isFinite(percent);
  const value = hasValue ? Math.max(0, Math.min(100, percent)) : null;
  state.libraryImportProgress = { stage, detail, percent: value, error };
  if (state.view !== 'knowledge' || !$('#view-root')) return;
  let element = $('.library-import-progress');
  if (!element) {
    render();
    element = $('.library-import-progress');
  }
  if (!element) return;
  element.classList.toggle('is-error', error);
  element.classList.toggle('is-indeterminate', value === null && !error);
  const stageElement = $('.library-progress-stage', element);
  const noteElement = $('.library-progress-note', element);
  const valueElement = $('.library-progress-value', element);
  const bar = $('.library-progress-track i', element);
  if (stageElement) stageElement.textContent = stage;
  if (noteElement) noteElement.textContent = detail || '';
  if (valueElement) valueElement.textContent = value === null ? '处理中' : `${Math.round(value)}%`;
  if (bar) bar.style.width = value === null ? '' : `${value}%`;
}

function formatBytes(bytes) {
  if (!Number.isFinite(bytes) || bytes <= 0) return '0 B';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

async function uploadLibraryFile(file) {
  try {
    renderLibraryProgress('读取文件', file.name, 4);
    const content_base64 = await readFileBase64(file);
    renderLibraryProgress('上传资料', '正在发送到本地服务', 8);
    const document = await uploadJsonWithProgress('/api/v1/library/documents', {
      filename: file.name,
      kind: 'course',
      content_base64,
    }, (ratio, loaded, total) => {
      if (ratio >= 0.995) {
        renderLibraryProgress('文件解析中', '上传完成，正在提取文字与原始页面', 64);
      } else {
        renderLibraryProgress(
          '上传中',
          `已发送 ${formatBytes(loaded)} / ${formatBytes(total)}`,
          8 + ratio * 54,
        );
      }
    });
    renderLibraryProgress('内容处理中', '正在整理段落、表格、公式与插图', 76);
    await refreshLibraryDocs(document.document_id);
    renderLibraryProgress('知识库写入中', '正在更新资料目录和阅读索引', 94);
    await new Promise((resolve) => window.setTimeout(resolve, 120));
    renderLibraryProgress('导入完成', document.filename || file.name, 100);
    window.setTimeout(() => {
      state.libraryImportProgress = null;
      const progress = $('.library-import-progress');
      if (progress) progress.remove();
    }, 800);
    toast('资料已导入，可以开始阅读和批注。');
    render();
  } catch (error) {
    renderLibraryProgress('导入失败', error.message, null, true);
    toast(error.message);
  }
}

async function loadSampleLibraryDoc() {
  const text = `# 深度学习导论 · 自注意力

自注意力把序列中的每个位置映射为 Query、Key 和 Value。任意两个位置可以直接计算相关性，因此不必像循环网络那样按时间步串行。

## 为什么能并行

循环网络需要先计算前一个隐藏状态，再计算下一个时间步。自注意力可以一次性计算所有位置之间的关系矩阵，所以时间步之间没有串行依赖。

## 需要注意的成本

并行不等于零成本。注意力矩阵会随序列长度增长而显著增大，处理长文本时需要关注计算和显存开销。

## 复习问题

1. Query、Key、Value 分别承担什么作用？
2. 自注意力为什么可以减少时间步依赖？
3. 长序列下需要额外关注什么成本？`;
  try {
    const encoded = btoa(unescape(encodeURIComponent(text)));
    const document = await api('/api/v1/library/documents', {
      method: 'POST',
      body: JSON.stringify({
        filename: '示例讲义-自注意力.md',
        kind: 'course',
        content_base64: encoded,
      }),
    });
    await refreshLibraryDocs(document.document_id);
    toast('示例讲义已导入。');
    render();
  } catch (error) {
    toast(error.message);
  }
}

async function createLibraryAnnotation(mode) {
  if (!state.activeLibraryDoc) return;
  const quote = $('#annotation-quote')?.value.trim() || state.annotationQuote || state.selectedQuote;
  // 面板重绘后输入框可能已经被替换，这里回落到 state，避免把刚写的内容判成空
  const note = $('#annotation-note')?.value.trim() || state.annotationNote || '';
  if (!quote && !note) {
    toast('先选中一段原文，或写下自己的笔记。');
    return;
  }
  if (mode === 'explain') {
    state.aiBusy = true;
    refreshReaderPanel();
  }
  const anchor = state.selectionAnchor;
  try {
    const result = await api(
      `/api/v1/library/documents/${encodeURIComponent(state.activeLibraryId)}/annotations`,
      {
        method: 'POST',
        body: JSON.stringify({
          page: state.activeLibraryDoc.page_count ? state.activeLibraryPage : null,
          quote,
          note,
          mode,
          style: 'note',
          ...(anchor ? {
            ranges: (anchor.ranges || [anchor]).map((range) => ({
              block_index: range.blockIndex,
              start_offset: range.start,
              end_offset: range.end,
            })),
            block_index: anchor.blockIndex,
            start_offset: anchor.start,
            end_offset: anchor.end,
          } : {}),
        }),
      },
    );
    state.libraryAnnotations.push(result);
    recordReaderHistory(result, mode === 'explain' ? 'AI 讲解' : '笔记');
    if (mode === 'explain') {
      // 讲解结果同时进「AI 解释」页的回答区，用户不用切到笔记页才看得到
      state.documentAnswer = {
        question: result.quote || quote,
        answer: result.note,
        citations: result.page
          ? [{ page: result.page, citation: `${state.activeLibraryDoc.filename} p.${result.page}` }]
          : [],
        mode: 'live',
      };
    }
    state.selectedQuote = '';
    state.annotationQuote = '';
    state.annotationNote = '';
    state.selectionAnchor = null;
    toast(mode === 'explain' ? 'AI 讲解已保存。' : '笔记已保存。');
  } catch (error) {
    toast(error.message);
  } finally {
    state.aiBusy = false;
    refreshReaderText();
    refreshReaderPanel();
    requestAnimationFrame(() => {
      const workspace = $('.ai-workspace-scroll');
      if (workspace) workspace.scrollTop = workspace.scrollHeight;
    });
  }
}

/** 面板重绘或整页渲染后，把"正在收音"的按钮状态补回去。 */
function syncVoiceButtons() {
  if (!voiceSession) return;
  const button = document.querySelector(`[data-voice-target="${CSS.escape(voiceSession.targetId)}"]`);
  if (!button) return;
  button.classList.add('is-listening');
  button.setAttribute('aria-pressed', 'true');
}

/** 选中变化后只更新右侧"当前选中"条，不重建页面（否则会丢选区）。 */
function syncSelectionBanner() {
  const banner = $('#selection-banner');
  if (!banner) return;
  const quote = state.annotationQuote;
  banner.classList.toggle('has-selection', Boolean(quote));
  const label = $('#selected-quote', banner);
  if (label) label.textContent = quote || '还没有选中内容。';
  const hint = $('#selection-hint', banner);
  if (hint) hint.textContent = quote ? '高亮、加粗、保存笔记都会作用在这段' : '在左侧拖选一段原文';
  document.querySelectorAll('[data-needs-selection]').forEach((button) => {
    button.disabled = !quote;
  });
  const quoteField = $('#annotation-quote');
  if (quoteField && document.activeElement !== quoteField) quoteField.value = quote || '';
  syncMarkColorSwatches();
}

/** 色点的选中态必须跟着 state 走，不能只在整页渲染时才更新。 */
function syncMarkColorSwatches() {
  document.querySelectorAll('[data-mark-color]').forEach((button) => {
    button.classList.toggle('is-active', button.dataset.markColor === state.readerMarkColor);
  });
  const applyButton = $('.mark-apply[data-mark-action="highlight"]');
  if (applyButton) applyButton.style.setProperty('--swatch', state.readerMarkColor);
}

function showMarkMenu(annotationId, x, y) {
  $('.reader-selection-menu')?.remove();
  const menu = document.createElement('div');
  menu.className = 'reader-selection-menu';
  menu.innerHTML = `<button type="button" data-remove-mark="${escapeAttr(annotationId)}">移除这个标注</button>`;
  document.body.appendChild(menu);
  const rect = menu.getBoundingClientRect();
  menu.style.left = `${Math.max(8, Math.min(window.innerWidth - rect.width - 8, x - 30))}px`;
  menu.style.top = `${Math.max(8, y - rect.height - 10)}px`;
}

/** 只重绘正文，不重建整页：没有入场动画、不闪、不跳滚动。 */
function refreshReaderText() {
  const article = $('[data-reader-text]');
  const doc = state.activeLibraryDoc;
  if (!article || !doc) return;
  const page = Math.min(state.activeLibraryPage, Math.max(1, doc.page_count || 1));
  const anchored = buildReaderAnchors(doc, state.libraryAnnotations);
  const entries = doc.blocks
    .map((block, index) => ({ block, index }))
    .filter(({ block }) => !doc.page_count || block.page === page || (!block.page && page === 1));
  const container = $('#reader-content');
  const scrollTop = container ? container.scrollTop : 0;
  article.innerHTML = entries
    .map(({ block, index }) => renderReaderBlock(block, index, anchored.byBlock.get(index) || []))
    .join('') || '<p class="empty-row">当前页没有提取到文字。</p>';
  if (container) container.scrollTop = scrollTop;
}

/** 只重绘右侧工作台内容（保留输入框里的内容，因为都同步在 state 上）。 */
function refreshReaderPanel() {
  const doc = state.activeLibraryDoc;
  const body = $('.ai-workspace-scroll');
  if (!doc || !body) return;
  const page = Math.min(state.activeLibraryPage, Math.max(1, doc.page_count || 1));
  const anchored = buildReaderAnchors(doc, state.libraryAnnotations);
  const notes = state.libraryAnnotations
    .filter((item) => (item.style || 'note') === 'note')
    .filter((item) => !item.page || !doc.page_count || item.page === page);
  const marks = state.libraryAnnotations.filter(
    (item) => item.style === 'highlight' || item.style === 'bold',
  );
  const scrollTop = body.scrollTop;
  body.innerHTML = state.readerPanelTab === 'notes'
    ? renderReaderNotesPanel(notes, anchored.numbers, marks)
    : renderReaderAiPanel();
  body.scrollTop = scrollTop;
  const counts = $('.annotation-head span');
  if (counts) counts.textContent = `${notes.length} 条笔记 · ${marks.length} 个标注`;
  const undo = $('[data-reader-undo]');
  if (undo) undo.disabled = state.readerHistory.length === 0;
  syncVoiceButtons();
  syncSelectionBanner();
}

async function createReaderMark(style, color, anchor) {
  return api(
    `/api/v1/library/documents/${encodeURIComponent(state.activeLibraryId)}/annotations`,
    {
      method: 'POST',
      body: JSON.stringify({
        page: state.activeLibraryDoc.page_count ? state.activeLibraryPage : null,
        quote: anchor.text,
        note: '',
        style,
        color: color || null,
        ranges: (anchor.ranges || [anchor]).map((range) => ({
          block_index: range.blockIndex,
          start_offset: range.start,
          end_offset: range.end,
        })),
        block_index: anchor.blockIndex,
        start_offset: anchor.start,
        end_offset: anchor.end,
      }),
    },
  );
}

/**
 * 点「高亮 / 加粗」：
 * - 这段已经加过同样样式 → 再点一次取消（这也是你说的撤销）
 * - 已加过高亮但换了颜色 → 直接换色
 * - 否则新建
 */
async function applyReaderMark(style) {
  const anchor = state.selectionAnchor;
  if (!state.activeLibraryDoc) return;
  if (!anchor) {
    toast('先选中一段原文再加标注。');
    return;
  }
  const color = style === 'highlight' ? state.readerMarkColor : null;
  const overlapping = findOverlappingMarks(style, anchor);

  try {
    if (overlapping.length) {
      const sameColor = style !== 'highlight'
        || overlapping.every((item) => (item.color || MARK_COLORS[0]) === state.readerMarkColor);

      for (const item of overlapping) {
        await api(
          `/api/v1/library/documents/${encodeURIComponent(state.activeLibraryId)}/annotations/${encodeURIComponent(item.annotation_id)}`,
          { method: 'DELETE' },
        );
      }
      const removedIds = new Set(overlapping.map((item) => item.annotation_id));
      state.libraryAnnotations = state.libraryAnnotations.filter(
        (item) => !removedIds.has(item.annotation_id),
      );
      state.readerHistory = state.readerHistory.filter((item) => !removedIds.has(item.id));
      window.getSelection()?.removeAllRanges();

      if (sameColor) {
        refreshReaderText();
        refreshReaderPanel();
        toast(style === 'highlight' ? '已取消高亮。' : '已取消加粗。');
        return;
      }

      // 原本是高亮但换了颜色：删掉旧的，用当前颜色重新覆盖选区
      const created = await createReaderMark(style, color, anchor);
      state.libraryAnnotations.push(created);
      recordReaderHistory(created, '高亮');
      refreshReaderText();
      refreshReaderPanel();
      toast('已换成这个颜色。');
      return;
    }

    const created = await createReaderMark(style, color, anchor);
    state.libraryAnnotations.push(created);
    recordReaderHistory(created, style === 'highlight' ? '高亮' : '加粗');
    window.getSelection()?.removeAllRanges();
    refreshReaderText();
    refreshReaderPanel();
    toast(style === 'highlight' ? '已加上高亮。' : '已加粗这段原文。');
  } catch (error) {
    toast(error.message);
  }
}

/**
 * 找出与当前选区"属于同一段标注"的已有标注：
 * 区间有重叠，或者引文完全一致（老数据可能没有准确偏移）。
 */
function findOverlappingMarks(style, anchor) {
  const needle = (anchor.text || '').trim();
  const currentRanges = anchor.ranges || [anchor];
  return state.libraryAnnotations.filter((item) => {
    if (item.style !== style) return false;
    if (Array.isArray(item.ranges) && item.ranges.length) {
      return item.ranges.some((raw) => {
        const itemStart = Number(raw.start_offset);
        const itemEnd = Number(raw.end_offset);
        return currentRanges.some((range) => (
          Number(raw.block_index) === range.blockIndex
          && itemStart < range.end
          && range.start < itemEnd
        ));
      }) || (needle && (item.quote || '').trim() === needle);
    }
    const itemStart = Number.isInteger(item.start_offset) ? item.start_offset : null;
    const itemEnd = Number.isInteger(item.end_offset) ? item.end_offset : null;
    const sameQuote = needle.length > 0 && (item.quote || '').trim() === needle;
    if (Number.isInteger(item.block_index) && itemStart !== null && itemEnd !== null) {
      if (item.block_index !== anchor.blockIndex) {
        return sameQuote && item.block_index === anchor.blockIndex;
      }
      const overlaps = itemStart < anchor.end && anchor.start < itemEnd;
      return overlaps || sameQuote;
    }
    return sameQuote;
  });
}

async function deleteReaderMark(annotationId) {
  if (!window.confirm('删除这条标注？删除后无法恢复。')) return;
  await deleteAnnotation(annotationId, { confirm: false, label: '标注' });
}

/** 删除一条笔记/标注（列表里的删除按钮也走这里）。 */
async function deleteAnnotation(annotationId, { confirm = true, label = '笔记' } = {}) {
  if (confirm && !window.confirm(`删除这条${label}？删除后无法恢复。`)) return;
  const target = state.libraryAnnotations.find((item) => item.annotation_id === annotationId);
  const removedIds = new Set(target?.annotation_ids || [annotationId]);
  try {
    await api(
      `/api/v1/library/documents/${encodeURIComponent(state.activeLibraryId)}/annotations/${encodeURIComponent(annotationId)}`,
      { method: 'DELETE' },
    );
  } catch (error) {
    toast(error.message);
    return;
  }
  state.libraryAnnotations = state.libraryAnnotations.filter(
    (item) => !removedIds.has(item.annotation_id),
  );
  state.readerHistory = state.readerHistory.filter((item) => item.id !== annotationId);
  refreshReaderText();
  refreshReaderPanel();
  toast(`${label}已删除。`);
}

/** 删除一本教材：连同它的笔记、标注和磁盘上的页面图。 */
async function deleteDocument(documentId) {
  const target = state.libraryDocs.find((item) => item.document_id === documentId);
  const label = target ? `《${target.filename}》` : '这本教材';
  if (!window.confirm(`删除${label}？它的笔记、标注和页面图会一起删除，无法恢复。`)) return;
  try {
    await api(`/api/v1/library/documents/${encodeURIComponent(documentId)}`, { method: 'DELETE' });
  } catch (error) {
    toast(error.message);
    return;
  }
  state.libraryDocs = state.libraryDocs.filter((item) => item.document_id !== documentId);
  if (state.qaDocumentId === documentId) {
    state.qaDocumentId = '';
    state.qaThread = [];
    state.qaCitations = [];
    state.qaExternal = [];
  }
  if (state.activeLibraryId === documentId) {
    state.activeLibraryId = '';
    state.activeLibraryDoc = null;
    state.libraryAnnotations = [];
    state.libraryImportProgress = null;
    const next = state.libraryDocs[0];
    if (next) {
      await refreshLibraryDocs(next.document_id);
    } else {
      render();
    }
  } else {
    render();
  }
  toast('教材已删除。');
}

/** 记一步可撤销的操作（目前支持撤销"新建标注/笔记"）。 */
function recordReaderHistory(result, label) {
  if (!result?.annotation_id) return;
  state.readerHistory.push({ id: result.annotation_id, label });
  if (state.readerHistory.length > 30) state.readerHistory.shift();
}

async function undoReaderAction() {
  const last = state.readerHistory.pop();
  if (!last) {
    toast('没有可撤销的操作。');
    return;
  }
  try {
    await api(
      `/api/v1/library/documents/${encodeURIComponent(state.activeLibraryId)}/annotations/${encodeURIComponent(last.id)}`,
      { method: 'DELETE' },
    );
  } catch (error) {
    state.readerHistory.push(last);
    toast(error.message);
    return;
  }
  state.libraryAnnotations = state.libraryAnnotations.filter(
    (item) => item.annotation_id !== last.id,
  );
  refreshReaderText();
  refreshReaderPanel();
  toast(`已撤销：${last.label}`);
}

/** 把 AI 回答一键填进笔记编辑框。 */
function importAnswerToNote() {
  const answer = state.documentAnswer;
  if (!answer) return;
  state.annotationNote = String(answer.answer || '').trim();
  if (answer.question) state.annotationQuote = answer.question;
  state.readerPanelTab = 'notes';
  refreshReaderPanel();
  const tabs = $$('[data-reader-panel]');
  tabs.forEach((button) => {
    button.classList.toggle('is-active', button.dataset.readerPanel === 'notes');
  });
  toast('已填入笔记，确认后点「保存笔记」。');
}

/** 从正文编号跳到右侧对应笔记卡片。 */
function focusAnnotationCard(annotationId) {
  const card = document.querySelector(`[data-annotation-card="${CSS.escape(annotationId)}"]`);
  if (!card) {
    toast('这条笔记不在当前页。');
    return;
  }
  card.scrollIntoView({ block: 'center', behavior: 'smooth' });
  card.classList.add('is-flash');
  window.setTimeout(() => card.classList.remove('is-flash'), 1400);
}

/** 从右侧笔记跳回正文位置。 */
function locateReaderAnchor(annotationId) {
  const node = document.querySelector(`.reader-anchor[data-note-jump="${CSS.escape(annotationId)}"]`);
  if (!node) {
    toast('原文位置不在当前页，先翻到对应页。');
    return;
  }
  node.scrollIntoView({ block: 'center', behavior: 'smooth' });
  node.classList.add('is-flash');
  window.setTimeout(() => node.classList.remove('is-flash'), 1400);
}

async function askCurrentDocument() {
  const question = $('#document-question')?.value.trim();
  if (!question || !state.activeLibraryDoc) return;
  state.documentQuestion = question;
  state.aiBusy = true;
  refreshReaderPanel();
  try {
    const result = await api(
      `/api/v1/library/documents/${encodeURIComponent(state.activeLibraryId)}/ask`,
      {
        method: 'POST',
        body: JSON.stringify({ question }),
      },
    );
    state.documentAnswer = { ...result, question };
  } catch (error) {
    toast(error.message);
  } finally {
    state.aiBusy = false;
    state.documentQuestion = '';
    refreshReaderPanel();
    requestAnimationFrame(() => {
      const workspace = $('.ai-workspace-scroll');
      if (workspace) workspace.scrollTop = 0;
    });
  }
}

/** 检查服务端是否已经加载了新接口（旧进程会出现 405）。 */
async function checkServerFeatures() {
  const required = ['library.delete', 'library.qa'];
  try {
    const response = await fetch('/api/v1/health');
    const data = await response.json();
    const features = Array.isArray(data.features) ? data.features : [];
    const internshipEnabled = features.includes('internships.hub');
    window.__studyForgeInternshipsEnabled = internshipEnabled;
    if (internshipEnabled) HIDDEN_WORKSPACES.delete('internships');
    else HIDDEN_WORKSPACES.add('internships');
    const internshipNav = $('.nav-item[data-view="internships"]');
    if (internshipNav) internshipNav.hidden = !internshipEnabled;
    applyWorkspacePreferences();
    if (
      !internshipEnabled
      && window.location.hash.startsWith('#/internships')
    ) {
      window.history.replaceState(null, '', '#/today');
    }
    if (!required.every((item) => features.includes(item))) {
      toast('服务端是旧版本：删除教材、教材问答等功能需要重启服务后再用。');
    }
  } catch {
    // 网络异常交给后续请求自己报错
  }
}

async function init() {
  if (window.StudyForgeAuth?.ready) {
    try {
      await window.StudyForgeAuth.ready;
    } catch (error) {
      console.warn('Cloud auth capability check failed; continuing with local mode', error);
    }
  }
  const authState = window.StudyForgeAuth?.state;
  if (authState?.enabled && !authState.user) {
    window.location.replace(window.StudyForgeAuth.loginUrl(
      `${window.location.pathname}${window.location.search}${window.location.hash}`,
    ));
    return;
  }
  if (window.StudyForgeDesktop?.ready) {
    await window.StudyForgeDesktop.ready;
  }
  applyCleanInstallLocalReset();
  bindEvents();
  loadUiPreferences();
  startActivityHeartbeat();
  let initialRoute = parseLocationRoute();
  await checkServerFeatures();
  if (
    initialRoute.view === 'internships'
    && !window.__studyForgeInternshipsEnabled
  ) {
    initialRoute = { view: 'today', params: {} };
  }
  state.view = initialRoute.view;
  $('#current-title').textContent = titles[state.view];
  syncLearningNav(state.view);
  try {
    await loadBootstrap();
  } catch (error) {
    const loading = $('#loading-state');
    loading.hidden = false;
    loading.innerHTML = `<p>页面加载失败：${escapeHtml(error.message)}</p>`;
  }
  window.StudyForgeOffice?.initialize?.(initialRoute);
  await applyDeepLink(initialRoute).catch((error) => toast(error.message));
  window.addEventListener('popstate', () => {
    navigateFromLocation();
  });
}

const studyForgeEventHandlers = new Map();
window.StudyForge = {
  api,
  toast,
  openOverlay,
  closeOverlay,
  openModelSettings,
  renderRichText,
  emit(name, payload) {
    const handlers = studyForgeEventHandlers.get(name);
    if (!handlers) return;
    [...handlers].forEach((handler) => {
      try {
        handler(payload);
      } catch (error) {
        console.error(`NovaFlow event handler failed: ${name}`, error);
      }
    });
  },
  on(name, handler) {
    if (typeof handler !== 'function') return () => {};
    const handlers = studyForgeEventHandlers.get(name) || new Set();
    handlers.add(handler);
    studyForgeEventHandlers.set(name, handlers);
    return () => handlers.delete(handler);
  },
  registerView(viewId, feature) {
    window.StudyForgeViews ||= {};
    window.StudyForgeViews[viewId] = feature;
  },
};

init();
