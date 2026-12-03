const sampleJobs = [
  {
    id: 'job-1',
    title: 'AI 应用开发实习生',
    company: '星河智算',
    initials: '星',
    location: '上海',
    remote: true,
    salary: '260–350 元/天',
    salaryMin: 260,
    period: '3–6 个月',
    days: '每周 4 天',
    start: '尽快到岗',
    education: '本科及以上',
    graduation: '2027 届优先',
    required: ['Python', 'RAG', 'FastAPI'],
    preferred: ['Agent', '向量数据库'],
    source: '企业官方',
    updated: '12 分钟前',
    freshness: 0.98,
    match: 94,
    accent: '#3978f6',
    description: '参与企业知识库智能问答产品，负责 RAG 检索链路、Agent 工具调用和评测集建设。',
    requirementText: '熟悉 Python，理解向量检索与 RAG；使用过 FastAPI 或类似框架；每周至少到岗 4 天。'
  },
  {
    id: 'job-2',
    title: '多模态算法实习生',
    company: '云帆科技',
    initials: '云',
    location: '北京',
    remote: false,
    salary: '320–450 元/天',
    salaryMin: 320,
    period: '4–6 个月',
    days: '每周 5 天',
    start: '12 月可入职',
    education: '硕士优先',
    graduation: '2027 届',
    required: ['PyTorch', 'Python', '深度学习'],
    preferred: ['多模态', '论文复现'],
    source: '官方 ATS',
    updated: '28 分钟前',
    freshness: 0.92,
    match: 91,
    accent: '#7656e8',
    description: '参与图文理解模型的数据构建、训练调优和离线评测，支持真实业务场景落地。',
    requirementText: '掌握 PyTorch 和 Python；有多模态或视觉模型训练经验；能阅读英文论文并完成复现。'
  },
  {
    id: 'job-3',
    title: '后端开发实习生',
    company: '北岸网络',
    initials: '北',
    location: '深圳',
    remote: true,
    salary: '300–420 元/天',
    salaryMin: 300,
    period: '3 个月以上',
    days: '每周 4 天',
    start: '寒假',
    education: '本科及以上',
    graduation: '2027/2028 届',
    required: ['FastAPI', 'PostgreSQL', 'Docker'],
    preferred: ['Redis', '可观测性'],
    source: '官方 ATS',
    updated: '1 小时前',
    freshness: 0.84,
    match: 89,
    accent: '#0d8c76',
    description: '参与内部效率平台后端开发，负责 API、任务队列和基础性能优化。',
    requirementText: '熟悉 Python Web 框架与关系型数据库；理解 Docker；能独立定位常见接口性能问题。'
  },
  {
    id: 'job-4',
    title: '数据工程实习生',
    company: '澄明数据',
    initials: '澄',
    location: '杭州',
    remote: false,
    salary: '200–260 元/天',
    salaryMin: 200,
    period: '3–6 个月',
    days: '每周 4 天',
    start: '尽快到岗',
    education: '本科及以上',
    graduation: '2027 届优先',
    required: ['SQL', 'Python', '数据清洗'],
    preferred: ['Spark', 'Airflow'],
    source: '公开网页',
    updated: '2 小时前',
    freshness: 0.7,
    match: 86,
    accent: '#cf6d32',
    description: '建设业务指标数据链路，维护数据质量规则，并支持分析和算法团队取数。',
    requirementText: 'SQL 熟练，会 Python 数据处理；了解任务调度；对数据质量有基本工程意识。'
  },
  {
    id: 'job-5',
    title: '前端开发实习生',
    company: '拾光协作',
    initials: '拾',
    location: '广州',
    remote: true,
    salary: '180–240 元/天',
    salaryMin: 180,
    period: '2–4 个月',
    days: '每周 3 天',
    start: '时间可协商',
    education: '不限',
    graduation: '2027/2028 届',
    required: ['JavaScript', 'CSS', '可访问性'],
    preferred: ['Canvas', '性能优化'],
    source: '公开网页',
    updated: '3 小时前',
    freshness: 0.62,
    match: 82,
    accent: '#b84b7b',
    description: '参与协作白板前端开发，关注复杂交互、性能和键盘可访问性。',
    requirementText: '掌握原生 JavaScript 和 CSS；理解浏览器渲染与事件机制；重视可访问性。'
  },
  {
    id: 'job-6',
    title: '测试开发实习生',
    company: '矩阵云',
    initials: '矩',
    location: '成都',
    remote: false,
    salary: '170–230 元/天',
    salaryMin: 170,
    period: '3 个月',
    days: '每周 5 天',
    start: '尽快到岗',
    education: '本科及以上',
    graduation: '2027 届',
    required: ['Python', '自动化测试', '接口测试'],
    preferred: ['性能测试', 'CI/CD'],
    source: '官方 ATS',
    updated: '5 小时前',
    freshness: 0.45,
    match: 76,
    accent: '#55708a',
    description: '维护自动化测试与质量平台，补齐核心业务流程的接口回归和稳定性监控。',
    requirementText: '会 Python 或 Java；理解接口测试；有自动化测试项目经验优先。'
  }
];

const skillPool = ['Python', 'FastAPI', 'RAG', 'PyTorch', 'SQL', 'JavaScript', 'Docker', 'Agent'];

const initialParams = new URLSearchParams(location.search);

const state = {
  scheme: initialParams.get('scheme') || 'a',
  query: '',
  city: '全部城市',
  remoteOnly: false,
  salaryMin: 0,
  skill: '全部技能',
  saved: new Set(['job-3']),
  aiIntent: null,
  aiPrompt: '我在上海或远程，想做 AI 应用，会 Python、FastAPI 和 RAG，日薪至少 200，实习 3 个月以上',
  detailId: ''
};

const root = document.querySelector('#preview-root');
const detailRoot = document.querySelector('#detail-root');

function escapeHtml(value) {
  return String(value)
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;');
}

function filteredJobs() {
  const query = state.query.trim().toLowerCase();
  let rows = sampleJobs.filter((job) => {
    const text = [
      job.title,
      job.company,
      job.location,
      job.description,
      job.requirementText,
      ...job.required,
      ...job.preferred
    ].join(' ').toLowerCase();
    if (query && !text.includes(query)) return false;
    if (state.city !== '全部城市' && job.location !== state.city) return false;
    if (state.remoteOnly && !job.remote) return false;
    if (job.salaryMin < state.salaryMin) return false;
    if (state.skill !== '全部技能' && ![...job.required, ...job.preferred].includes(state.skill)) return false;
    if (state.aiIntent?.cities?.length && !job.remote && !state.aiIntent.cities.includes(job.location)) return false;
    if (state.aiIntent?.salaryMin && job.salaryMin < state.aiIntent.salaryMin) return false;
    if (state.aiIntent?.skills?.length && !state.aiIntent.skills.some((skill) => [...job.required, ...job.preferred].includes(skill))) return false;
    if (state.aiIntent?.excludeTest && /测试/.test(job.title)) return false;
    return true;
  });
  if (state.aiIntent) {
    rows = [...rows].sort((a, b) => b.match - a.match);
  }
  return rows;
}

function skillTags(job, className = 'tag') {
  return job.required.map((skill) => `<span class="${className}">${escapeHtml(skill)}</span>`).join('');
}

function aiIntentMarkup(compact = false) {
  if (!state.aiIntent) return '';
  const chips = [
    state.aiIntent.cities.length ? state.aiIntent.cities.join(' / ') : '',
    state.aiIntent.remote ? '接受远程' : '',
    state.aiIntent.salaryMin ? `≥ ${state.aiIntent.salaryMin} 元/天` : '',
    state.aiIntent.durationMin ? `≥ ${state.aiIntent.durationMin} 个月` : '',
    ...state.aiIntent.skills,
    state.aiIntent.excludeTest ? '排除纯测试岗' : ''
  ].filter(Boolean);
  return `
    <div class="intent-block ${compact ? 'is-compact' : ''}">
      <div class="intent-head">
        <span class="ai-dot" aria-hidden="true"></span>
        <strong>AI 已理解 ${chips.length} 个条件</strong>
        <button type="button" class="text-button" data-action="clear-ai">清除</button>
      </div>
      <div class="intent-chips">${chips.map((chip) => `<span>${escapeHtml(chip)}</span>`).join('')}</div>
    </div>`;
}

function aiComposer(className = '') {
  return `
    <form class="ai-composer ${className}" data-ai-form>
      <div class="ai-composer-head">
        <span class="ai-icon" aria-hidden="true">✦</span>
        <div><strong>告诉 AI 你想找什么</strong><small>先用硬条件筛选，再解释匹配原因</small></div>
      </div>
      <textarea name="prompt" aria-label="AI 找岗需求">${escapeHtml(state.aiPrompt)}</textarea>
      <div class="ai-composer-foot">
        <span>城市、薪资、时长会先由程序筛选</span>
        <button class="primary action-button" type="submit">帮我找岗位</button>
      </div>
    </form>`;
}

function filtersMarkup(mode) {
  const compact = mode === 'compact';
  return `
    <form class="filters ${compact ? 'filters-compact' : ''}" data-filter-form>
      ${compact ? '' : '<div class="filter-title"><strong>缩小范围</strong><button type="button" class="text-button" data-action="reset">全部清除</button></div>'}
      <label>岗位关键词
        <input name="query" value="${escapeHtml(state.query)}" placeholder="岗位、公司或技能">
      </label>
      <div class="filter-pair">
        <label>城市
          <select name="city">
            ${['全部城市', '上海', '北京', '深圳', '杭州', '广州', '成都'].map((city) => `<option ${state.city === city ? 'selected' : ''}>${city}</option>`).join('')}
          </select>
        </label>
        <label>技能
          <select name="skill">
            ${['全部技能', ...skillPool].map((skill) => `<option ${state.skill === skill ? 'selected' : ''}>${skill}</option>`).join('')}
          </select>
        </label>
      </div>
      <label>最低日薪
        <div class="range-row">
          <input name="salary" type="range" min="0" max="350" step="10" value="${state.salaryMin}">
          <output>${state.salaryMin ? `≥ ${state.salaryMin}` : '不限'}</output>
        </div>
      </label>
      <label class="check-row">
        <input name="remote" type="checkbox" ${state.remoteOnly ? 'checked' : ''}>
        <span>只看接受远程</span>
      </label>
      <div class="source-health">
        <span class="health-dot"></span>
        <p><strong>4 个来源正常</strong><small>最近同步 12 分钟前</small></p>
      </div>
    </form>`;
}

function sourceBar() {
  return `
    <div class="source-bar">
      <span class="health-dot"></span>
      <span>企业官方 3 个来源 · 公开网页 1 个来源</span>
      <span class="source-time">最近同步 12 分钟前</span>
    </div>`;
}

function jobRow(job, index) {
  const saved = state.saved.has(job.id);
  return `
    <article class="job-row" data-job-id="${job.id}" style="--job-accent:${job.accent}">
      <div class="match-score"><strong>${job.match}</strong><span>匹配</span></div>
      <div class="job-main">
        <div class="job-title-line">
          <span class="company-mark">${escapeHtml(job.initials)}</span>
          <div>
            <h3>${escapeHtml(job.title)}</h3>
            <p>${escapeHtml(job.company)} <span>${escapeHtml(job.source)}</span></p>
          </div>
        </div>
        <div class="job-facts">
          <span>${escapeHtml(job.location)}${job.remote ? ' / 远程' : ''}</span>
          <strong>${escapeHtml(job.salary)}</strong>
          <span>${escapeHtml(job.period)}</span>
          <span>${escapeHtml(job.days)}</span>
        </div>
        <p class="job-requirement">要求：${escapeHtml(job.required.join(' · '))}${job.preferred.length ? `；加分：${escapeHtml(job.preferred.join(' · '))}` : ''}</p>
        <div class="job-tags">${skillTags(job)}</div>
      </div>
      <div class="job-actions">
        <span class="updated">${escapeHtml(job.updated)}</span>
        <button type="button" class="save-button ${saved ? 'is-saved' : ''}" data-action="save">${saved ? '已收藏' : '收藏'}</button>
        <button type="button" class="detail-button" data-action="detail">查看岗位</button>
      </div>
    </article>`;
}

function jobCard(job) {
  const saved = state.saved.has(job.id);
  return `
    <article class="job-card-visual" data-job-id="${job.id}" style="--job-accent:${job.accent}">
      <div class="card-topline">
        <span class="company-pill"><i>${escapeHtml(job.initials)}</i>${escapeHtml(job.company)}</span>
        <span class="card-score">${job.match}% 匹配</span>
      </div>
      <h3>${escapeHtml(job.title)}</h3>
      <div class="card-salary">${escapeHtml(job.salary)}</div>
      <p class="card-meta">${escapeHtml(job.location)}${job.remote ? ' · 远程' : ''} · ${escapeHtml(job.period)}</p>
      <div class="card-skills">${job.required.map((skill) => `<span>${escapeHtml(skill)}</span>`).join('')}</div>
      <div class="card-reason"><span>AI 匹配</span>${job.required.slice(0, 2).join('、')} 明确命中</div>
      <div class="card-bottom">
        <span>${escapeHtml(job.source)} · ${escapeHtml(job.updated)}</span>
        <div>
          <button type="button" class="icon-action ${saved ? 'is-saved' : ''}" data-action="save" aria-label="收藏">${saved ? '★' : '☆'}</button>
          <button type="button" class="card-open" data-action="detail">查看</button>
        </div>
      </div>
    </article>`;
}

function emptyState() {
  return `
    <div class="empty-state">
      <strong>当前条件下没有岗位</strong>
      <p>放宽城市、薪资或技能条件后再试。也可以清除 AI 条件。</p>
      <button type="button" class="action-button" data-action="reset">清除全部筛选</button>
    </div>`;
}

function renderSchemeA(jobs) {
  return `
    <section class="scheme scheme-a">
      <header class="scheme-a-head">
        <div>
          <p class="context-line">计算机 · 实习机会</p>
          <h1>把可投的岗位，排成一张清楚的决策表。</h1>
          <p>来源、薪资、地点和要求放在同一条记录里。先筛硬条件，再由 AI 解释匹配。</p>
        </div>
        <div class="head-stats">
          <span><strong>${jobs.length}</strong> 当前结果</span>
          <span><strong>${state.saved.size}</strong> 已收藏</span>
        </div>
      </header>
      <div class="scheme-a-grid">
        <aside class="filter-panel">${filtersMarkup('full')}</aside>
        <section class="results-panel">
          ${aiComposer('composer-inline')}
          ${aiIntentMarkup()}
          ${sourceBar()}
          <div class="result-head"><h2>岗位索引</h2><span>按匹配度排序</span></div>
          <div class="job-list">${jobs.length ? jobs.map(jobRow).join('') : emptyState()}</div>
        </section>
        <aside class="ai-rail">
          <p class="rail-label">快速条件</p>
          <button type="button" class="preset" data-preset="ai">上海或远程 · AI · ≥200/天</button>
          <button type="button" class="preset" data-preset="backend">后端 · FastAPI · 4 天/周</button>
          <button type="button" class="preset" data-preset="new">只看 1 小时内更新</button>
          <div class="rail-note">
            <strong>为什么不是普通搜索？</strong>
            <p>薪资和城市先过滤，AI 只解释库内岗位。不会补写缺失条件。</p>
          </div>
          <div class="rail-source">
            <div><span class="health-dot"></span> 企业官方</div>
            <div><span class="health-dot is-cached"></span> 公开网页</div>
            <small>6 个来源，1 个使用缓存</small>
          </div>
        </aside>
      </div>
    </section>`;
}

function renderSchemeB(jobs) {
  return `
    <section class="scheme scheme-b">
      <nav class="visual-nav">
        <strong><span>SF</span> Opportunities</strong>
        <div><span>岗位发现</span><span>我的投递</span><span>AI 建议</span></div>
        <span class="visual-avatar">林</span>
      </nav>
      <header class="visual-hero">
        <div class="visual-hero-copy">
          <p>计算机实习 · 6 个来源</p>
          <h1>下一段经历，<br>从更合适的机会开始。</h1>
          <div class="hero-facts"><span>${jobs.length} 个匹配岗位</span><span>32 个今日新增</span><span>最快 12 分钟前更新</span></div>
        </div>
        <div class="hero-ai">
          ${aiComposer('composer-hero')}
        </div>
      </header>
      <div class="visual-body">
        <div class="visual-toolbar">
          <form class="visual-filters" data-filter-form>
            <label class="visual-search"><span>⌕</span><input name="query" value="${escapeHtml(state.query)}" placeholder="搜索岗位、公司或技能"></label>
            <select name="city" aria-label="城市">${['全部城市', '上海', '北京', '深圳', '杭州', '广州', '成都'].map((city) => `<option ${state.city === city ? 'selected' : ''}>${city}</option>`).join('')}</select>
            <select name="skill" aria-label="技能">${['全部技能', ...skillPool].map((skill) => `<option ${state.skill === skill ? 'selected' : ''}>${skill}</option>`).join('')}</select>
            <label class="pill-check"><input name="remote" type="checkbox" ${state.remoteOnly ? 'checked' : ''}> 远程</label>
            <label class="pill-check">日薪 ≥ <input name="salary" type="number" min="0" step="10" value="${state.salaryMin || ''}" placeholder="不限"></label>
          </form>
          <span class="visual-sort">最匹配⌄</span>
        </div>
        ${aiIntentMarkup(true)}
        <div class="visual-grid-head">
          <div><h2>为你筛出的机会</h2><p>卡片里的匹配理由只引用岗位已有字段</p></div>
          <div class="visual-health"><span class="health-dot"></span>全部来源状态正常</div>
        </div>
        <div class="visual-job-grid">${jobs.length ? jobs.map(jobCard).join('') : emptyState()}</div>
        <footer class="visual-footnote">页面为独立前端调研预览，岗位内容均为“设计示例数据”。</footer>
      </div>
    </section>`;
}

function renderSchemeC(jobs) {
  return `
    <section class="scheme scheme-c">
      <aside class="sf-rail">
        <div class="sf-brand"><span>✧</span><strong>StudyForge<small>学研闭环 Copilot</small></strong></div>
        <label class="category-select">机会大类<select aria-label="机会大类"><option>计算机</option><option disabled>金融（后续开放）</option><option disabled>设计（后续开放）</option></select></label>
        <nav>
          <span>今天</span><span>AI 对话</span><span>计划日历</span><span>资料知识库</span><span>练习与错题</span><span>文献研究</span><span>实验与数据处理</span><span class="active">实习机会</span><span>成长档案</span>
        </nav>
        <div class="sf-account">S&nbsp;&nbsp; 账号与设置</div>
      </aside>
      <div class="sf-main">
        <header class="sf-head">
          <div><p>计算机实习</p><h1>找到值得投的岗位，<br>也看清它为什么适合你。</h1></div>
          <div class="sf-head-status"><span class="health-dot"></span><strong>数据已更新</strong><small>12 分钟前</small></div>
        </header>
        <div class="sf-workbench">
          <section class="sf-list-panel">
            <div class="sf-toolbar">
              <label class="sf-search"><span>⌕</span><input name="query" form="sf-filter-form" value="${escapeHtml(state.query)}" placeholder="搜索岗位、公司或技能"></label>
              <button type="button" class="sf-filter-button" data-action="focus-filters">筛选 <b>${Number(state.salaryMin > 0) + Number(state.remoteOnly) + Number(state.city !== '全部城市') + Number(state.skill !== '全部技能')}</b></button>
              <span class="sf-sort">综合匹配⌄</span>
            </div>
            ${aiComposer('composer-studyforge')}
            ${aiIntentMarkup(true)}
            ${sourceBar()}
            <div class="job-list sf-list">${jobs.length ? jobs.map(jobRow).join('') : emptyState()}</div>
          </section>
          <aside class="sf-filter-panel" id="sf-filter-panel">${filtersMarkup('full')}</aside>
        </div>
      </div>
    </section>`;
}

function render() {
  const jobs = filteredJobs();
  const renderer = state.scheme === 'b' ? renderSchemeB : state.scheme === 'c' ? renderSchemeC : renderSchemeA;
  root.innerHTML = renderer(jobs);
  document.body.dataset.scheme = state.scheme;
  document.querySelectorAll('[data-scheme]').forEach((button) => {
    button.setAttribute('aria-selected', String(button.dataset.scheme === state.scheme));
  });
  renderDetail();
}

function openDetail(jobId) {
  state.detailId = jobId;
  renderDetail();
}

function renderDetail() {
  const job = sampleJobs.find((item) => item.id === state.detailId);
  if (!job) {
    detailRoot.innerHTML = '';
    return;
  }
  detailRoot.innerHTML = `
    <div class="detail-backdrop" data-action="close-detail"></div>
    <aside class="detail-drawer" role="dialog" aria-modal="true" aria-label="${escapeHtml(job.title)}详情">
      <button type="button" class="detail-close" data-action="close-detail" aria-label="关闭详情">×</button>
      <div class="detail-company"><span class="company-mark" style="--job-accent:${job.accent}">${escapeHtml(job.initials)}</span><div><strong>${escapeHtml(job.company)}</strong><span>${escapeHtml(job.source)} · ${escapeHtml(job.updated)}</span></div></div>
      <h2>${escapeHtml(job.title)}</h2>
      <div class="detail-facts"><span>${escapeHtml(job.location)}${job.remote ? ' / 远程' : ''}</span><strong>${escapeHtml(job.salary)}</strong><span>${escapeHtml(job.period)}</span><span>${escapeHtml(job.days)}</span><span>${escapeHtml(job.start)}</span></div>
      <div class="match-explainer"><strong>${job.match}% 匹配</strong><p>${escapeHtml(job.required.join('、'))} 与你的 AI 条件明确重合；${job.remote ? '岗位接受远程。' : '岗位仅列出线下地点，需确认是否可远程。'}</p></div>
      <section><h3>岗位内容</h3><p>${escapeHtml(job.description)}</p></section>
      <section><h3>对我们的要求</h3><p>${escapeHtml(job.requirementText)}</p><div class="job-tags">${job.required.map((skill) => `<span class="tag">${escapeHtml(skill)}</span>`).join('')}</div></section>
      <dl><div><dt>学历</dt><dd>${escapeHtml(job.education)}</dd></div><div><dt>届别</dt><dd>${escapeHtml(job.graduation)}</dd></div><div><dt>来源</dt><dd>${escapeHtml(job.source)}</dd></div><div><dt>最后核验</dt><dd>${escapeHtml(job.updated)}</dd></div></dl>
      <div class="detail-actions"><button type="button" class="action-button" data-action="save">${state.saved.has(job.id) ? '已收藏' : '收藏岗位'}</button><button type="button" class="primary action-button">前往官方岗位</button></div>
      <p class="detail-disclaimer">设计示例数据，不包含真实申请链接。</p>
    </aside>`;
}

function parseIntent(prompt) {
  const cities = ['上海', '北京', '深圳', '杭州', '广州', '成都'].filter((city) => prompt.includes(city));
  const skills = ['Python', 'FastAPI', 'RAG', 'PyTorch', 'SQL', 'JavaScript', 'Docker', 'Agent', '后端', 'AI']
    .filter((skill) => prompt.toLowerCase().includes(skill.toLowerCase()))
    .map((skill) => skill === 'AI' ? 'RAG' : skill === '后端' ? 'FastAPI' : skill);
  const salaryMatch = prompt.match(/(?:日薪|每天|\/天)?[^\d]{0,5}(\d{2,4})\s*(?:元)?(?:\/天|一天|每天)?/);
  const durationMatch = prompt.match(/(\d+)\s*个月/);
  return {
    cities,
    remote: /远程/.test(prompt),
    salaryMin: salaryMatch ? Number(salaryMatch[1]) : 0,
    durationMin: durationMatch ? Number(durationMatch[1]) : 0,
    skills: [...new Set(skills)],
    excludeTest: /不要.{0,4}测试|排除.{0,4}测试/.test(prompt)
  };
}

function applyPreset(kind) {
  if (kind === 'ai') {
    state.aiPrompt = '我在上海或远程，想做 AI 应用，会 Python、FastAPI 和 RAG，日薪至少 200，实习 3 个月以上';
  } else if (kind === 'backend') {
    state.aiPrompt = '我想找后端开发实习，会 Python 和 FastAPI，每周最多 4 天，3 个月以上';
  } else {
    state.query = '';
    state.aiPrompt = '只看最近 1 小时更新的计算机实习';
  }
  state.aiIntent = parseIntent(state.aiPrompt);
  render();
}

function resetFilters() {
  Object.assign(state, {
    query: '',
    city: '全部城市',
    remoteOnly: false,
    salaryMin: 0,
    skill: '全部技能',
    aiIntent: null
  });
  render();
}

document.addEventListener('click', (event) => {
  const schemeButton = event.target.closest('[data-scheme]');
  if (schemeButton) {
    state.scheme = schemeButton.dataset.scheme;
    state.detailId = '';
    const url = new URL(location.href);
    url.searchParams.set('scheme', state.scheme);
    history.replaceState(null, '', url);
    render();
    window.scrollTo({ top: 0, behavior: 'smooth' });
    return;
  }

  const preset = event.target.closest('[data-preset]');
  if (preset) {
    applyPreset(preset.dataset.preset);
    return;
  }

  const action = event.target.closest('[data-action]')?.dataset.action;
  if (action === 'reset' || action === 'clear-ai') {
    resetFilters();
    return;
  }
  if (action === 'save') {
    const jobId = event.target.closest('[data-job-id]')?.dataset.jobId || state.detailId;
    if (state.saved.has(jobId)) state.saved.delete(jobId);
    else state.saved.add(jobId);
    render();
    return;
  }
  if (action === 'detail') {
    const jobId = event.target.closest('[data-job-id]')?.dataset.jobId;
    if (jobId) openDetail(jobId);
    return;
  }
  if (action === 'close-detail') {
    state.detailId = '';
    renderDetail();
    return;
  }
  if (action === 'focus-filters') {
    document.querySelector('#sf-filter-panel')?.classList.toggle('is-open');
  }
});

document.addEventListener('submit', (event) => {
  const aiForm = event.target.closest('[data-ai-form]');
  const filterForm = event.target.closest('[data-filter-form]');
  if (aiForm) {
    event.preventDefault();
    state.aiPrompt = new FormData(aiForm).get('prompt') || '';
    state.aiIntent = parseIntent(state.aiPrompt);
    render();
    return;
  }
  if (filterForm) event.preventDefault();
});

document.addEventListener('input', (event) => {
  const form = event.target.closest('[data-filter-form]');
  const standalone = event.target.closest('.sf-toolbar');
  if (!form && !standalone) return;
  const name = event.target.name;
  if (name === 'query') state.query = event.target.value;
  if (name === 'salary') {
    state.salaryMin = Number(event.target.value) || 0;
    const output = form?.querySelector('output');
    if (output) output.textContent = state.salaryMin ? `≥ ${state.salaryMin}` : '不限';
  }
  if (name === 'query' || (name === 'salary' && event.target.type === 'range')) {
    const selectionStart = event.target.selectionStart;
    render();
    const nextInput = document.querySelector(`[name="${name}"]`);
    if (nextInput && name === 'query') {
      nextInput.focus();
      nextInput.setSelectionRange(selectionStart, selectionStart);
    }
  }
});

document.addEventListener('change', (event) => {
  if (!event.target.closest('[data-filter-form], .sf-toolbar')) return;
  const name = event.target.name;
  if (name === 'city') state.city = event.target.value;
  if (name === 'skill') state.skill = event.target.value;
  if (name === 'remote') state.remoteOnly = event.target.checked;
  if (name === 'salary' && event.target.type === 'number') state.salaryMin = Number(event.target.value) || 0;
  render();
});

if (initialParams.get('intent') === '1') {
  state.aiIntent = parseIntent(state.aiPrompt);
}

render();
