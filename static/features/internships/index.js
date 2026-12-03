(() => {
  const state = {
    view: 'discover',
    filters: {
      query: '',
      categoryId: 'computer',
      city: '全部城市',
      salaryMin: '',
      remote: false,
    },
    jobs: [],
    total: 0,
    offset: 0,
    hasMore: false,
    loading: false,
    error: '',
    sourceSummary: {},
    lastRefreshedAt: '',
    saved: new Set(),
    rail: 'ai',
    detail: null,
    intent: null,
    intentTags: [],
    preferences: null,
    categories: [],
    aiWarning: '',
    filtersOpen: false,
  };

  let host = null;
  let requestToken = 0;
  let sidebarCategoryHandler = null;

  function escapeHtml(value) {
    return String(value ?? '')
      .replaceAll('&', '&amp;')
      .replaceAll('<', '&lt;')
      .replaceAll('>', '&gt;')
      .replaceAll('"', '&quot;');
  }

  function formatTime(value) {
    if (!value) return '尚未同步';
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return value;
    return date.toLocaleString('zh-CN', {
      month: 'numeric',
      day: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    });
  }

  function firstRunGuideMarkup() {
    if (state.preferences?.updated_at) return '';
    return `
      <section class="internship-first-run" data-first-run-guide>
        <strong>第一次来？按这三步开始</strong>
        <ol>
          <li><span>1</span>左侧选择机会大类</li>
          <li><span>2</span>右侧补充年级、技能与偏好</li>
          <li><span>3</span>说一句需求，让 AI 拆成条件</li>
        </ol>
      </section>`;
  }

  function categoryOptionsMarkup() {
    const categories = state.categories.length
      ? state.categories
      : [{ id: 'computer', label: '计算机', enabled: true, live_jobs: 0 }];
    return categories
      .map((category) => {
        const suffix = category.live_jobs ? ` · ${category.live_jobs}` : '';
        return `<option value="${escapeHtml(category.id)}" ${category.id === state.filters.categoryId ? 'selected' : ''} ${category.enabled ? '' : 'disabled'}>${escapeHtml(category.label + suffix)}</option>`;
      })
      .join('');
  }

  function preferenceFormMarkup() {
    const profile = state.preferences || {};
    const selectedCities = new Set(profile.cities || []);
    const cities = ['上海', '北京', '深圳', '杭州', '广州', '成都'];
    return `
      <form class="internship-preferences" data-preferences-form>
        <div class="internship-rail-section-head">
          <div>
            <strong>我的找岗条件</strong>
            <small>补充一次，下次可以继续使用</small>
          </div>
          <button type="button" class="internship-text-button" data-save-preferences>保存</button>
        </div>
        <div class="internship-profile-grid">
          <label>专业
            <input data-profile-major value="${escapeHtml(profile.major_detail || '')}" placeholder="例如：计算机科学与技术">
          </label>
          <label>年级
            <select data-profile-year>
              ${['未填写', '大一', '大二', '大三', '大四', '研一', '研二', '研三']
                .map((year) => `<option ${((profile.study_year || '未填写') === year) ? 'selected' : ''}>${year}</option>`)
                .join('')}
            </select>
          </label>
          <label class="internship-profile-wide">技能
            <input data-profile-skills value="${escapeHtml((profile.skills || []).join(', '))}" placeholder="Python, SQL, RAG">
          </label>
          <label class="internship-profile-wide">想做什么
            <input data-profile-roles value="${escapeHtml((profile.roles || []).join(', '))}" placeholder="算法, 后端, 数据分析">
          </label>
          <label class="internship-profile-wide">城市
            <select data-profile-cities multiple size="4">
              ${cities.map((city) => `<option ${selectedCities.has(city) ? 'selected' : ''}>${city}</option>`).join('')}
            </select>
          </label>
          <label>远程
            <select data-profile-remote>
              <option value="any" ${(profile.remote_preference || 'any') === 'any' ? 'selected' : ''}>不限</option>
              <option value="accepted" ${profile.remote_preference === 'accepted' ? 'selected' : ''}>接受</option>
              <option value="required" ${profile.remote_preference === 'required' ? 'selected' : ''}>只要远程</option>
            </select>
          </label>
          <label>最低日薪
            <input data-profile-salary type="number" min="0" step="10" value="${escapeHtml(profile.salary_min ?? '')}" placeholder="不限">
          </label>
          <label>至少几个月
            <input data-profile-duration type="number" min="0" max="36" value="${escapeHtml(profile.duration_months_min ?? '')}">
          </label>
          <label>每周最多几天
            <input data-profile-days type="number" min="1" max="7" value="${escapeHtml(profile.days_per_week_max ?? '')}">
          </label>
          <label class="internship-profile-wide">补充说明
            <textarea data-profile-notes placeholder="项目经历、证书或你的特殊要求">${escapeHtml(profile.additional_notes || '')}</textarea>
          </label>
        </div>
      </form>`;
  }

  function activeFilterChips() {
    const chips = [];
    if (state.filters.city !== '全部城市') {
      chips.push(`<button type="button" class="internship-filter-chip" data-clear-filter="city">${escapeHtml(state.filters.city)} ×</button>`);
    }
    if (state.filters.salaryMin) {
      chips.push(`<button type="button" class="internship-filter-chip" data-clear-filter="salary">≥ ${escapeHtml(state.filters.salaryMin)} 元/天 ×</button>`);
    }
    if (state.filters.remote) {
      chips.push('<button type="button" class="internship-filter-chip" data-clear-filter="remote">接受远程 ×</button>');
    }
    if (state.filters.query) {
      chips.push(`<button type="button" class="internship-filter-chip" data-clear-filter="query">${escapeHtml(state.filters.query)} ×</button>`);
    }
    return chips.join('');
  }

  function sourceLabel(job) {
    const link = job.source_links?.[0];
    if (!link) return '来源未说明';
    return link.source_id === 'beisen' ? '北森招聘' : link.source_id;
  }

  function restoreUrlState() {
    const query = (window.location.hash.split('?')[1] || '');
    const params = new URLSearchParams(query);
    state.view = params.get('tab') === 'saved' ? 'saved' : 'discover';
    state.filters.categoryId = params.get('category_id') || 'computer';
    state.filters.city = params.get('city') || '全部城市';
    state.filters.salaryMin = params.get('salary_min') || '';
    state.filters.remote = params.get('remote') === 'true';
    state.filters.query = params.get('q') || '';
  }

  function syncUrlState() {
    if (!window.location.hash.startsWith('#/internships')) return;
    const params = new URLSearchParams();
    params.set('tab', state.view);
    params.set('category_id', state.filters.categoryId);
    if (state.filters.query) params.set('q', state.filters.query);
    if (state.filters.city !== '全部城市') params.set('city', state.filters.city);
    if (state.filters.salaryMin) params.set('salary_min', state.filters.salaryMin);
    if (state.filters.remote) params.set('remote', 'true');
    window.history.replaceState(null, '', `#/internships?${params}`);
  }

  function jobRow(job) {
    const saved = state.saved.has(job.job_id);
    const match = job.match
      ? `<span class="internship-match is-${escapeHtml(job.match.label)}">${job.match.label === 'insufficient' ? '信息不足' : `${job.match.score} 匹配`}</span>`
      : '';
    const salary = job.salary_raw || '薪资未说明';
    const location = job.location_raw || (job.city ? job.city : '地点未说明');
    const duration = job.duration_raw || (job.duration_months ? `${job.duration_months} 个月` : '周期未说明');
    const skills = (job.required_skills || []).slice(0, 4);
    return `
      <article class="internship-job-row" data-job-id="${escapeHtml(job.job_id)}">
        <div class="internship-job-score">${match}</div>
        <div class="internship-job-body">
          <div class="internship-job-title">
            <span class="internship-company-mark">${escapeHtml((job.company || '企').slice(0, 1))}</span>
            <div>
              <h3>${escapeHtml(job.title)}</h3>
              <p>${escapeHtml(job.company)}</p>
            </div>
          </div>
          <div class="internship-job-facts">
            <span>${escapeHtml(location)}</span>
            <strong>${escapeHtml(salary)}</strong>
            <span>${escapeHtml(duration)}</span>
            ${job.days_per_week ? `<span>每周 ${job.days_per_week} 天</span>` : ''}
          </div>
          <p class="internship-job-requirement">${job.requirements_text ? escapeHtml(job.requirements_text).slice(0, 150) : '来源未列出明确要求'}</p>
          <div class="internship-skill-list">${skills.map((skill) => `<span>${escapeHtml(skill)}</span>`).join('')}</div>
        </div>
        <div class="internship-job-actions">
          <small>${escapeHtml(sourceLabel(job))}</small>
          <button type="button" class="internship-text-button" data-save-job="${escapeHtml(job.job_id)}">${saved ? '已收藏' : '收藏'}</button>
          <button type="button" class="internship-primary-button" data-open-job="${escapeHtml(job.job_id)}">查看岗位</button>
        </div>
      </article>`;
  }

  function intentMarkup() {
    if (!state.intentTags.length) return '';
    return `
      <div class="internship-intent">
        <strong>AI 已理解 ${state.intentTags.length} 个条件</strong>
        <div>
          ${state.intentTags.map((tag) => (
            tag.removable
              ? `<button type="button" class="internship-intent-chip" data-clear-intent="${escapeHtml(`${tag.type}:${tag.value}`)}">${escapeHtml(tag.label)} ×</button>`
              : `<span class="internship-intent-chip">${escapeHtml(tag.label)}</span>`
          )).join('')}
        </div>
      </div>`;
  }

  function railMarkup() {
    const selected = state.rail === 'detail' ? 'detail' : 'ai';
    return `
      <aside class="internship-rail" aria-label="AI 与岗位详情">
        <div class="internship-rail-tabs" role="tablist">
          <button type="button" role="tab" data-rail-tab="ai" aria-selected="${selected === 'ai'}">AI 助手</button>
          <button type="button" role="tab" data-rail-tab="detail" aria-selected="${selected === 'detail'}">岗位详情</button>
        </div>
        ${selected === 'detail' ? detailMarkup() : aiMarkup()}
      </aside>`;
  }

  function aiMarkup() {
    return `
      <section class="internship-ai-panel">
        ${preferenceFormMarkup()}
        <div class="internship-ai-divider"></div>
        <h2>告诉我你想找什么</h2>
        <p>我会先把这句话拆成条件，再由程序筛选真实岗位。</p>
        <textarea data-internship-ai-input placeholder="例如：上海或远程，AI 应用，会 Python 和 RAG，日薪 200 以上">${escapeHtml(state.aiPrompt || '')}</textarea>
        <button type="button" class="internship-primary-button internship-full-button" data-internship-ai-submit>让 AI 拆成条件</button>
        ${state.aiWarning ? `<div class="internship-warning">${escapeHtml(state.aiWarning)}</div>` : ''}
        ${intentMarkup()}
        ${state.intent ? '<button type="button" class="internship-text-button internship-full-button" data-apply-intent>按这些条件找岗位</button>' : ''}
      </section>`;
  }

  function detailMarkup() {
    if (!state.detail) {
      return '<section class="internship-detail internship-detail-empty"><h2>选择一个岗位</h2><p>查看薪资、地点、要求、来源和投递链接。</p></section>';
    }
    const job = state.detail;
    const link = job.source_links?.[0];
    return `
      <section class="internship-detail">
        <button type="button" class="internship-detail-close" data-close-detail aria-label="关闭岗位详情">×</button>
        <p>${escapeHtml(job.company)}</p>
        <h2>${escapeHtml(job.title)}</h2>
        <div class="internship-detail-facts">
          <span>${escapeHtml(job.location_raw || '地点未说明')}</span>
          <strong>${escapeHtml(job.salary_raw || '薪资未说明')}</strong>
          <span>${escapeHtml(job.duration_raw || '周期未说明')}</span>
        </div>
        <section>
          <h3>对我们的要求</h3>
          <p>${escapeHtml(job.requirements_text || '来源未列出明确要求')}</p>
          <div class="internship-skill-list">${(job.required_skills || []).map((skill) => `<span>${escapeHtml(skill)}</span>`).join('')}</div>
        </section>
        <section>
          <h3>岗位内容</h3>
          <p>${escapeHtml(job.description_excerpt || '请查看官方岗位页面。')}</p>
        </section>
        <dl>
          <div><dt>来源</dt><dd>${escapeHtml(sourceLabel(job))}</dd></div>
          <div><dt>最后核验</dt><dd>${escapeHtml(formatTime(link?.last_seen_at))}</dd></div>
          <div><dt>状态</dt><dd>${escapeHtml(job.status || 'unknown')}</dd></div>
        </dl>
        <div class="internship-detail-actions">
          <button type="button" class="internship-text-button" data-save-job="${escapeHtml(job.job_id)}">${state.saved.has(job.job_id) ? '已收藏' : '收藏岗位'}</button>
          ${link?.apply_url ? `<a class="internship-primary-button" href="${escapeHtml(link.apply_url)}" target="_blank" rel="noopener noreferrer">前往官方岗位</a>` : ''}
        </div>
      </section>`;
  }

  function jobsMarkup() {
    if (state.loading) {
      return '<div class="internship-empty"><strong>正在筛选岗位</strong><p>优先显示最近同步的真实岗位。</p></div>';
    }
    if (state.error) {
      return `<div class="internship-empty"><strong>岗位暂时无法加载</strong><p>${escapeHtml(state.error)}</p><button type="button" class="internship-text-button" data-retry>重试</button></div>`;
    }
    if (!state.jobs.length) {
      return '<div class="internship-empty"><strong>没有符合条件的岗位</strong><p>试试移除城市、薪资或远程限制。</p><button type="button" class="internship-text-button" data-clear-all>清除全部筛选</button></div>';
    }
    return state.jobs.map(jobRow).join('');
  }

  function render() {
    return `
      <section class="internship-hub" aria-labelledby="internship-hub-title">
        <header class="internship-hub-head">
          <div>
            <p>计算机机会</p>
            <h1 id="internship-hub-title">把适合你的实习，放到可以行动的位置。</h1>
          </div>
          <div class="internship-head-controls">
            <label class="internship-category" for="internship-opportunity-category">
              <span>机会大类</span>
              <select id="internship-opportunity-category">
                ${categoryOptionsMarkup()}
              </select>
            </label>
            <nav class="internship-tabs" aria-label="实习机会">
              <button type="button" data-internship-tab="discover" aria-selected="${state.view === 'discover'}">发现</button>
              <button type="button" data-internship-tab="saved" aria-selected="${state.view === 'saved'}">收藏</button>
            </nav>
          </div>
        </header>
        ${firstRunGuideMarkup()}
        ${state.view === 'discover' ? `
          <form class="internship-search" data-internship-search-form>
            <input data-internship-search value="${escapeHtml(state.filters.query)}" placeholder="搜索岗位、公司或技能">
            <button type="button" class="internship-text-button internship-mobile-filter" data-filter-toggle aria-expanded="${state.filtersOpen}" aria-controls="internship-filter-panel">筛选</button>
            <button type="submit" class="internship-text-button">搜索</button>
            <button type="button" class="internship-primary-button" data-internship-ai-toggle>AI 帮我找</button>
          </form>
          <div class="internship-filter-chips">${activeFilterChips()}</div>
          <div class="internship-grid">
            ${state.filtersOpen ? '<button type="button" class="internship-filter-backdrop" data-close-filters aria-label="关闭筛选"></button>' : ''}
            <aside id="internship-filter-panel" class="internship-filters ${state.filtersOpen ? 'is-open' : ''}" aria-label="岗位筛选">
              <div class="internship-filters-head">
                <strong>筛选岗位</strong>
                <button type="button" class="internship-filters-close" data-close-filters aria-label="关闭筛选">×</button>
              </div>
              <label>城市
                <select data-filter-city>
                  ${['全部城市', '上海', '北京', '深圳', '杭州', '广州', '成都'].map((city) => `<option ${state.filters.city === city ? 'selected' : ''}>${city}</option>`).join('')}
                </select>
              </label>
              <label>最低日薪
                <input data-filter-salary type="number" min="0" step="10" value="${escapeHtml(state.filters.salaryMin)}" placeholder="不限">
              </label>
              <label class="internship-check"><input data-filter-remote type="checkbox" ${state.filters.remote ? 'checked' : ''}> 接受远程</label>
              <button type="button" class="internship-text-button" data-clear-all>清除全部</button>
            </aside>
            <section class="internship-results">
              <div class="internship-results-head">
                <h2>${state.view === 'saved' ? '收藏岗位' : '岗位索引'}</h2>
                <span>${state.loading ? '正在同步' : `${state.total} 个结果`} · ${escapeHtml(formatTime(state.lastRefreshedAt))}</span>
              </div>
              <div class="internship-source-state">
                <span class="internship-health-dot"></span>
                ${Object.keys(state.sourceSummary).length ? Object.entries(state.sourceSummary).map(([key, value]) => `${escapeHtml(key)} ${escapeHtml(value)}`).join(' · ') : '等待来源状态'}
              </div>
              <div class="internship-list">${jobsMarkup()}</div>
              ${state.hasMore ? '<button type="button" class="internship-text-button internship-load-more" data-load-more>加载更多岗位</button>' : ''}
            </section>
            ${railMarkup()}
          </div>` : `
          <div class="internship-saved-view">
            <div class="internship-list">${jobsMarkup()}</div>
          </div>`}
      </section>`;
  }

  function params() {
    const query = new URLSearchParams({
      limit: '20',
      offset: String(state.offset),
      category_id: state.filters.categoryId,
    });
    if (state.filters.query) query.set('q', state.filters.query);
    if (state.filters.city !== '全部城市') query.set('city', state.filters.city);
    if (state.filters.salaryMin) query.set('salary_min', state.filters.salaryMin);
    if (state.filters.remote) query.set('remote', 'true');
    return query;
  }

  async function loadJobs(append = false) {
    if (!window.StudyForge?.api) return;
    const token = ++requestToken;
    syncUrlState();
    if (!append) state.offset = 0;
    state.loading = true;
    state.error = '';
    renderIntoHost();
    try {
      const response = state.view === 'saved'
        ? await window.StudyForge.api('/api/v1/internships/saved')
        : await window.StudyForge.api(`/api/v1/internships/jobs?${params()}`);
      if (token !== requestToken) return;
      const items = response.items || [];
      state.jobs = append ? [...state.jobs, ...items] : items;
      state.offset = Number(response.offset || 0) + Number(response.limit || 20);
      state.total = response.total ?? state.jobs.length;
      state.hasMore = state.jobs.length < state.total;
      state.lastRefreshedAt = response.last_refreshed_at || '';
      state.sourceSummary = response.source_summary || {};
      for (const job of state.jobs) if (job.saved) state.saved.add(job.job_id);
    } catch (error) {
      if (token === requestToken) state.error = error.message || '请求失败';
    } finally {
      if (token === requestToken) {
        state.loading = false;
        renderIntoHost();
      }
    }
  }

  async function openJob(jobId) {
    state.rail = 'detail';
    state.detail = null;
    renderIntoHost();
    try {
      state.detail = await window.StudyForge.api(`/api/v1/internships/jobs/${encodeURIComponent(jobId)}`);
    } catch (error) {
      state.detail = { job_id: jobId, company: '', title: error.message, source_links: [] };
    }
    renderIntoHost();
  }

  async function runAiSearch() {
    const input = host?.querySelector('[data-internship-ai-input]');
    const query = input?.value.trim();
    if (!query) return;
    state.aiPrompt = query;
    state.rail = 'ai';
    state.aiWarning = '';
    renderIntoHost();
    try {
      const response = await window.StudyForge.api('/api/v1/internships/intent/parse', {
        method: 'POST',
        body: { query },
      });
      state.intent = response.intent || null;
      state.intentTags = response.tags || [];
      state.aiWarning = response.warning || '';
      if (state.intent?.cities?.length) {
        state.filters.city = state.intent.cities[0];
      }
      if (state.intent?.salary_min) {
        state.filters.salaryMin = state.intent.salary_min;
      }
      if (state.intent?.remote) {
        state.preferences = {
          ...(state.preferences || {}),
          remote_preference: state.intent.remote_preference || 'accepted',
        };
      }
      state.preferences = {
        ...(state.preferences || {}),
        category_id: state.intent?.major_family_id || 'computer',
        major_detail: state.intent?.major_detail || state.preferences?.major_detail || '',
        study_year: state.intent?.study_year || state.preferences?.study_year || '',
        skills: state.intent?.skills || state.preferences?.skills || [],
        roles: state.intent?.roles || state.preferences?.roles || [],
        cities: state.intent?.cities || state.preferences?.cities || [],
        salary_min: state.intent?.salary_min ?? state.preferences?.salary_min ?? null,
        duration_months_min: state.intent?.duration_months_min ?? state.preferences?.duration_months_min ?? null,
        days_per_week_max: state.intent?.days_per_week_max ?? state.preferences?.days_per_week_max ?? null,
        last_query: query,
      };
      syncUrlState();
      await searchStructuredIntent();
    } catch (error) {
      state.aiWarning = `AI 暂不可用，已保留规则筛选：${error.message}`;
    }
    renderIntoHost();
  }

  async function searchStructuredIntent() {
    if (!state.intent) return;
    const response = await window.StudyForge.api('/api/v1/internships/ai/jobs', {
      method: 'POST',
      body: state.intent,
    });
    state.intent = response.intent || state.intent;
    state.intentTags = response.tags?.length ? response.tags : state.intentTags;
    state.jobs = response.jobs || [];
    state.total = state.jobs.length;
    state.hasMore = false;
    state.aiWarning = response.warning || state.aiWarning;
  }

  async function removeIntentTag(spec) {
    if (!state.intent) return;
    const separator = spec.indexOf(':');
    if (separator < 0) return;
    const type = spec.slice(0, separator);
    const value = spec.slice(separator + 1);
    const intent = { ...state.intent };
    const listFields = {
      role: 'roles',
      city: 'cities',
      skill: 'skills',
      preferred_skill: 'preferred_skills',
      excluded_role: 'excluded_roles',
    };
    if (listFields[type]) {
      intent[listFields[type]] = (intent[listFields[type]] || []).filter((item) => item !== value);
    } else if (type === 'salary') {
      intent.salary_min = null;
    } else if (type === 'duration') {
      intent.duration_months_min = null;
    } else if (type === 'days_per_week') {
      intent.days_per_week_max = null;
    } else if (type === 'study_year') {
      intent.study_year = '';
    } else if (type === 'major_detail') {
      intent.major_detail = '';
    } else if (type === 'remote') {
      intent.remote = false;
      intent.remote_preference = 'any';
    }
    state.intent = intent;
    state.intentTags = state.intentTags.filter(
      (tag) => !(tag.type === type && String(tag.value) === value)
    );
    state.preferences = {
      ...(state.preferences || {}),
      roles: intent.roles,
      skills: intent.skills,
      cities: intent.cities,
      salary_min: intent.salary_min,
      duration_months_min: intent.duration_months_min,
      days_per_week_max: intent.days_per_week_max,
      remote_preference: intent.remote_preference,
      study_year: intent.study_year,
      major_detail: intent.major_detail,
    };
    if (type === 'city') {
      state.filters.city = intent.cities[0] || '全部城市';
    } else if (type === 'salary') {
      state.filters.salaryMin = '';
    } else if (type === 'remote') {
      state.filters.remote = false;
    }
    syncUrlState();
    await searchStructuredIntent();
    renderIntoHost();
  }

  function readListInput(selector) {
    const input = host?.querySelector(selector);
    return (input?.value || '')
      .split(',')
      .map((value) => value.trim())
      .filter(Boolean);
  }

  function collectPreferences() {
    const profile = state.preferences || {};
    const cities = Array.from(
      host?.querySelector('[data-profile-cities]')?.selectedOptions || []
    ).map((option) => option.value);
    return {
      category_id: profile.category_id || 'computer',
      major_detail: host?.querySelector('[data-profile-major]')?.value.trim() || '',
      study_year: host?.querySelector('[data-profile-year]')?.value || '',
      skills: readListInput('[data-profile-skills]'),
      roles: readListInput('[data-profile-roles]'),
      cities,
      remote_preference: host?.querySelector('[data-profile-remote]')?.value || 'any',
      salary_min: Number(host?.querySelector('[data-profile-salary]')?.value) || null,
      salary_period: profile.salary_period || 'DAY',
      duration_months_min: Number(host?.querySelector('[data-profile-duration]')?.value) || null,
      days_per_week_max: Number(host?.querySelector('[data-profile-days]')?.value) || null,
      additional_notes: host?.querySelector('[data-profile-notes]')?.value.trim() || '',
      last_query: state.aiPrompt || '',
    };
  }

  async function savePreferences() {
    try {
      const response = await window.StudyForge.api('/api/v1/internships/preferences', {
        method: 'PUT',
        body: collectPreferences(),
      });
      state.preferences = response;
      window.StudyForge?.toast?.('已保存找岗条件');
      renderIntoHost();
    } catch (error) {
      window.StudyForge?.toast?.(`保存失败：${error.message}`);
    }
  }

  async function loadPreferences() {
    if (!window.StudyForge?.api) return;
    try {
      state.preferences = await window.StudyForge.api('/api/v1/internships/preferences');
      if (!state.aiPrompt && state.preferences?.last_query) {
        state.aiPrompt = state.preferences.last_query;
      }
    } catch {
      state.preferences = null;
    }
  }

  function syncCategoryControls() {
    const options = categoryOptionsMarkup();
    for (const selector of [
      '#internship-opportunity-category',
      '#opportunity-category',
    ]) {
      const select = document.querySelector(selector);
      if (select) select.innerHTML = options;
    }
  }

  async function loadCategories() {
    if (!window.StudyForge?.api) return;
    try {
      const response = await window.StudyForge.api('/api/v1/internships/categories');
      state.categories = response.items || [];
      const current = state.categories.find(
        (category) => category.id === state.filters.categoryId
      );
      if (!current || !current.enabled) state.filters.categoryId = 'computer';
      syncCategoryControls();
    } catch {
      state.categories = [];
    }
  }

  function applySavedPreferences() {
    if (!state.preferences) return;
    const urlParams = new URLSearchParams(
      window.location.hash.split('?')[1] || ''
    );
    const enabledCategories = new Set(
      state.categories
        .filter((category) => category.enabled)
        .map((category) => category.id)
    );
    if (
      !urlParams.has('category_id')
      && enabledCategories.has(state.preferences.category_id)
    ) {
      state.filters.categoryId = state.preferences.category_id;
    }
    if (!urlParams.has('city')) {
      state.filters.city = state.preferences.cities?.[0] || '全部城市';
    }
    if (!urlParams.has('salary_min')) {
      state.filters.salaryMin = state.preferences.salary_min ?? '';
    }
    if (!urlParams.has('remote')) {
      state.filters.remote =
        state.preferences.remote_preference === 'required';
    }
  }

  async function toggleSave(jobId) {
    const wasSaved = state.saved.has(jobId);
    try {
      await window.StudyForge.api(`/api/v1/internships/jobs/${encodeURIComponent(jobId)}/save`, {
        method: wasSaved ? 'DELETE' : 'POST',
      });
      if (wasSaved) state.saved.delete(jobId);
      else state.saved.add(jobId);
      renderIntoHost();
    } catch (error) {
      window.StudyForge?.toast?.(error.message);
    }
  }

  function renderIntoHost() {
    if (!host) return;
    host.innerHTML = render();
    requestAnimationFrame(() => {
      host.querySelector('[data-internship-search]')?.focus({ preventScroll: true });
    });
  }

  function clearFilter(key) {
    if (key === 'city') state.filters.city = '全部城市';
    if (key === 'salary') state.filters.salaryMin = '';
    if (key === 'remote') state.filters.remote = false;
    if (key === 'query') state.filters.query = '';
    if (key === 'ai') {
      state.intent = null;
      state.aiWarning = '';
    }
    loadJobs();
  }

  function handleClick(event) {
    if (event.target.closest('[data-filter-toggle]')) {
      state.filtersOpen = true;
      renderIntoHost();
      return;
    }
    if (event.target.closest('[data-close-filters]')) {
      state.filtersOpen = false;
      renderIntoHost();
      return;
    }
    if (event.target.closest('[data-load-more]')) {
      loadJobs(true);
      return;
    }
    const clearIntent = event.target.closest('[data-clear-intent]');
    if (clearIntent) {
      removeIntentTag(clearIntent.dataset.clearIntent);
      return;
    }
    if (event.target.closest('[data-apply-intent]')) {
      searchStructuredIntent().then(renderIntoHost);
      return;
    }
    if (event.target.closest('[data-save-preferences]')) {
      savePreferences();
      return;
    }
    const tab = event.target.closest('[data-internship-tab]');
    if (tab) {
      state.view = tab.dataset.internshipTab;
      renderIntoHost();
      loadJobs();
      return;
    }
    const rail = event.target.closest('[data-rail-tab]');
    if (rail) {
      state.rail = rail.dataset.railTab;
      renderIntoHost();
      return;
    }
    const open = event.target.closest('[data-open-job]');
    if (open) {
      openJob(open.dataset.openJob);
      return;
    }
    const save = event.target.closest('[data-save-job]');
    if (save) {
      toggleSave(save.dataset.saveJob);
      return;
    }
    if (event.target.closest('[data-close-detail]')) {
      state.detail = null;
      state.rail = 'ai';
      renderIntoHost();
      return;
    }
    const clear = event.target.closest('[data-clear-filter]');
    if (clear) {
      clearFilter(clear.dataset.clearFilter);
      return;
    }
    if (event.target.closest('[data-clear-all]')) {
      state.filters = {
        query: '',
        categoryId: state.filters.categoryId,
        city: '全部城市',
        salaryMin: '',
        remote: false,
      };
      state.intent = null;
      state.intentTags = [];
      state.aiWarning = '';
      loadJobs();
      return;
    }
    if (event.target.closest('[data-retry]')) loadJobs();
  }

  function handleChange(event) {
    if (event.target.matches('#internship-opportunity-category')) {
      const category = state.categories.find(
        (item) => item.id === event.target.value
      );
      if (!category || !category.enabled) return;
      state.filters.categoryId = category.id;
      state.preferences = {
        ...(state.preferences || {}),
        category_id: category.id,
      };
      syncCategoryControls();
      loadJobs();
      return;
    }
    if (event.target.matches('[data-filter-city]')) {
      state.filters.city = event.target.value;
      loadJobs();
    }
    if (event.target.matches('[data-filter-salary]')) {
      state.filters.salaryMin = event.target.value;
      loadJobs();
    }
    if (event.target.matches('[data-filter-remote]')) {
      state.filters.remote = event.target.checked;
      loadJobs();
    }
  }

  function handleSubmit(event) {
    if (event.target.matches('[data-internship-search-form]')) {
      event.preventDefault();
      state.filters.query = event.target.querySelector('[data-internship-search]').value.trim();
      loadJobs();
    }
  }

  function mount(element) {
    host = element;
    restoreUrlState();
    sidebarCategoryHandler = (event) => {
      const category = state.categories.find(
        (item) => item.id === event.target.value
      );
      if (!category || !category.enabled || !host) return;
      state.filters.categoryId = category.id;
      state.preferences = {
        ...(state.preferences || {}),
        category_id: category.id,
      };
      syncCategoryControls();
      loadJobs();
    };
    document
      .querySelector('#opportunity-category')
      ?.addEventListener('change', sidebarCategoryHandler);
    element.addEventListener('click', (event) => {
      if (event.target.closest('[data-internship-ai-toggle]')) {
        state.rail = 'ai';
        renderIntoHost();
        return;
      }
      if (event.target.closest('[data-internship-ai-submit]')) {
        runAiSearch();
        return;
      }
      handleClick(event);
    });
    element.addEventListener('change', handleChange);
    element.addEventListener('submit', handleSubmit);
    window.addEventListener('popstate', restoreUrlFromHistory);
    Promise.all([loadPreferences(), loadCategories()]).then(() => {
      applySavedPreferences();
      syncCategoryControls();
      renderIntoHost();
      loadJobs();
    });
  }

  function restoreUrlFromHistory() {
    restoreUrlState();
    state.filtersOpen = false;
    renderIntoHost();
    loadJobs();
  }

  function unmount() {
    document
      .querySelector('#opportunity-category')
      ?.removeEventListener('change', sidebarCategoryHandler);
    sidebarCategoryHandler = null;
    window.removeEventListener('popstate', restoreUrlFromHistory);
    host = null;
  }

  window.StudyForgeInternships = { render, mount, unmount };
  window.StudyForge?.registerView?.('internships', { render, mount, unmount });
})();
