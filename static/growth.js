(function () {
  'use strict';

  const TABS = [
    ['overview', '成长总览'],
    ['footprint', '学习足迹'],
    ['achievements', '我的成就'],
    ['reports', '阶段报告'],
  ];

  const EVENT_TYPES = [
    ['', '全部活动'],
    ['resource_read', '阅读'],
    ['note_created', '笔记'],
    ['task_completed', '任务'],
    ['exercise_submitted', '练习'],
    ['mistake_reviewed', '错题修复'],
    ['focus_session_completed', '专注'],
    ['analysis_completed', '实验分析'],
    ['project_completed', '成果'],
  ];

  const CATEGORY_LABELS = {
    exploration: '探索成就',
    persistence: '坚持成就',
    task: '任务成就',
    ability: '能力成就',
  };

  const SOURCE_LABELS = {
    learning: '计划日历',
    learning_course_materials: '课程笔记',
    library: '资料知识库',
    exams: '练习与错题',
    science: '科研工作台',
  };

  const now = new Date();
  const savedTab = localStorage.getItem('studyforge-growth-tab') || 'overview';
  const initialTab = TABS.some(([key]) => key === savedTab) ? savedTab : 'overview';
  if (initialTab !== savedTab) {
    localStorage.setItem('studyforge-growth-tab', initialTab);
  }
  const G = {
    activeTab: initialTab,
    dashboard: null,
    recommendations: null,
    actions: null,
    events: null,
    calendar: null,
    capabilities: null,
    achievements: null,
    goals: null,
    portfolio: null,
    reports: null,
    dashboardRange: '30',
    trendMetric: 'focus_minutes',
    calendarYear: now.getFullYear(),
    selectedDate: '',
    calendarEvents: null,
    eventFilters: { preset: '30d', type: '', query: '', start: '', end: '' },
    eventDetail: null,
    metricDetail: null,
    metricFilter: { preset: 'all', start: '', end: '' },
    capabilityTrend: null,
    capabilityTrendRange: '30',
    capabilitySelectedPoint: null,
    capabilityTrendDay: '',
    selfEditingPoint: '',
    goalEditId: '',
    goalHistoryId: '',
    goalHistory: {},
    portfolioEditId: '',
    portfolioFilter: { query: '', type: '', preset: 'all', start: '', end: '' },
    reportEditId: '',
    loading: false,
    loadedTabs: new Set(),
    error: '',
    notifiedUnlocks: new Set(),
  };

  const DASHBOARD_CACHE_KEY = 'studyforge-growth-dashboard-cache-v1';
  function cacheDashboard(data) {
    try {
      localStorage.setItem(DASHBOARD_CACHE_KEY, JSON.stringify({
        range: G.dashboardRange,
        saved_at: new Date().toISOString(),
        data,
      }));
    } catch {
      // Cache failure must not block the page.
    }
  }
  try {
    const cached = JSON.parse(localStorage.getItem(DASHBOARD_CACHE_KEY) || 'null');
    if (cached?.range === G.dashboardRange && cached?.data) {
      G.dashboard = cached.data;
    }
  } catch {
    localStorage.removeItem(DASHBOARD_CACHE_KEY);
  }

  function esc(value) {
    return String(value ?? '')
      .replaceAll('&', '&amp;')
      .replaceAll('<', '&lt;')
      .replaceAll('>', '&gt;')
      .replaceAll('"', '&quot;')
      .replaceAll("'", '&#039;');
  }

  function attr(value) {
    return esc(value);
  }

  function api(path, options = {}) {
    return window.api(`/api/v1${path}`, options);
  }

  function toast(message) {
    window.toast?.(message);
  }

  function fmtNumber(value) {
    return Number(value || 0).toLocaleString('zh-CN');
  }

  function fmtDate(value, withTime = false) {
    if (!value) return '暂无记录';
    const parsed = new Date(value);
    if (Number.isNaN(parsed.getTime())) return String(value);
    return withTime
      ? parsed.toLocaleString('zh-CN', { month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' })
      : parsed.toLocaleDateString('zh-CN');
  }

  function todayIso() {
    const current = new Date();
    const offset = new Date(current.getTime() - current.getTimezoneOffset() * 60000);
    return offset.toISOString().slice(0, 10);
  }

  function previousMonthRange() {
    const first = new Date(now.getFullYear(), now.getMonth() - 1, 1);
    const end = new Date(now.getFullYear(), now.getMonth(), 0);
    return { start: isoDay(first), end: isoDay(end) };
  }

  function isoDay(value) {
    const offset = new Date(value.getTime() - value.getTimezoneOffset() * 60000);
    return offset.toISOString().slice(0, 10);
  }

  function metricValue(value) {
    return Number(value || 0) ? fmtNumber(value) : '暂无记录';
  }

  function reportTypeLabel(type) {
    return {
      last_7_days: '最近 7 天阶段回顾',
      last_30_days: '最近 30 天阶段回顾',
      last_90_days: '最近 90 天阶段回顾',
      weekly: '上一周学习报告',
      monthly: '上一月学习报告',
      custom: '自定义范围回顾',
    }[type] || '阶段回顾';
  }

  function recommendationStateLabel(status) {
    return {
      new: '待查看',
      viewed: '已查看',
      accepted: '行动进行中',
      deferred: '暂不处理',
      ignored: '已忽略',
      completed: '行动已完成',
    }[status] || status;
  }

  function emptyState(iconName, title, body) {
    return `
      <div class="growth-empty">
        <span class="growth-empty-mark">${window.icon?.(iconName) || '◇'}</span>
        <strong>${esc(title)}</strong>
        <p>${esc(body)}</p>
      </div>`;
  }

  function tabButton([key, label]) {
    return `
      <button type="button" class="growth-tab ${G.activeTab === key ? 'is-active' : ''}"
        data-growth-tab="${key}" aria-selected="${G.activeTab === key}">
        ${esc(label)}
      </button>`;
  }

  function renderShell() {
    return `
      <div class="growth-archive" id="growth-archive">
        <header class="growth-hero">
          <div>
            <span class="action-kicker">个人成长中心</span>
            <h1>看见真实发生的学习，也看见每一次积累。</h1>
            <p>每个数字都来自你的阅读、任务、练习、专注与成果记录；没有证据的内容不会被写成“已掌握”。</p>
          </div>
          <div class="growth-hero-seal" aria-hidden="true">
            <span>学习证据</span>
            <strong>可回查</strong>
          </div>
        </header>
        <nav class="growth-tabs" role="tablist" aria-label="成长档案功能">
          ${TABS.map(tabButton).join('')}
        </nav>
        <div id="growth-content" class="growth-content" aria-live="polite">
          ${renderContent()}
        </div>
      </div>`;
  }

  function renderContent() {
    if (G.loading && !hasData(G.activeTab)) return renderLoading();
    if (G.error) return renderError();
    if (G.activeTab === 'overview' && G.metricDetail) {
      return renderMetricDrilldown();
    }
    const renderers = {
      overview: renderOverview,
      footprint: renderFootprint,
      achievements: renderAchievements,
      reports: renderReports,
    };
    return renderers[G.activeTab]?.() || renderOverview();
  }

  function hasData(tab) {
    return Boolean(G[tab === 'overview' ? 'dashboard' : tab]);
  }

  function renderLoading() {
    return `
      <section class="growth-loading">
        <span></span><span></span><span></span>
        <p>正在从真实学习记录中整理成长档案…</p>
      </section>`;
  }

  function renderError() {
    return `
      <section class="growth-error" role="alert">
        <strong>成长档案暂时没有加载成功</strong>
        <p>${esc(G.error)}</p>
        <button type="button" class="button-primary" data-growth-retry>重新加载</button>
      </section>`;
  }

  function pageToolbar(title, subtitle, action = '') {
    return `
      <div class="growth-section-head">
        <div><h2>${esc(title)}</h2><p>${esc(subtitle)}</p></div>
        ${action}
      </div>`;
  }

  function renderOverview() {
    if (!G.dashboard) return renderLoading();
    const data = G.dashboard;
    const metrics = data.metrics || {};
    const level = data.level || {};
    const cards = [
      ['active_days', 'calendar', '有效学习天数', metrics.active_days, '产生至少一次有效学习行为的自然日'],
      ['focus_minutes', 'play', '有效专注时长', metrics.focus_minutes ? `${fmtNumber(metrics.focus_minutes)} 分钟` : 0, '仅统计已完成且达到有效时长的专注'],
      ['tasks_completed', 'check', '完成任务', metrics.tasks_completed, '来自计划日历中的已完成任务'],
      ['reading_documents', 'book', '阅读资料', metrics.reading_documents, '来自实际页面阅读记录'],
      ['exercises_completed', 'pen', '完成练习', metrics.exercises_completed, '来自真实练习作答记录'],
      ['achievements_count', 'spark', '获得成就', metrics.achievements_count, '来自已持久化的成就解锁记录'],
    ];
    return `
      <div class="growth-overview-grid">
        <section class="growth-level-card">
          <div class="growth-level-copy">
            <span>Level ${level.level || 1}</span>
            <h2>${esc(level.name || '学习萌芽')}</h2>
            <p>${fmtNumber(level.xp)} XP${level.next_threshold ? ` · 距离下一等级还差 ${fmtNumber(level.xp_to_next)} XP` : ' · 已达到当前最高等级'}</p>
          </div>
          <div class="growth-level-ring" style="--progress:${Number(level.progress || 0)}">
            <strong>${Number(level.progress || 0)}%</strong>
            <span>本级进度</span>
          </div>
          <div class="growth-level-track"><i style="width:${Number(level.progress || 0)}%"></i></div>
          <small>${level.next_name ? `下一等级 · ${esc(level.next_name)}` : '经验值由后端按来源记录幂等发放'}</small>
        </section>

        <section class="growth-feedback-card">
          <div class="growth-feedback-label">本周成长反馈 <span>基于真实统计</span></div>
          <p>${esc(data.feedback)}</p>
          <div class="growth-feedback-meta">
            <span>${data.range_start} 至 ${data.range_end}</span>
          </div>
        </section>
      </div>

      <section class="growth-metric-grid">
        ${cards.map(([metric, iconName, label, value, note]) => `
          <button type="button" class="growth-metric-card" data-growth-metric="${metric}">
            <span class="growth-metric-icon">${window.icon?.(iconName) || '·'}</span>
            <div><small>${esc(label)}</small><strong>${metricValue(value)}</strong><p>${esc(note)}</p><span class="growth-metric-drill">查看明细 →</span></div>
          </button>`).join('')}
      </section>

      <section class="growth-active-breakdown" aria-label="活跃天数统计口径">
        <div><span>本周活跃</span><strong>${fmtNumber(metrics.week_active_days)}</strong><small>天</small></div>
        <div><span>本月活跃</span><strong>${fmtNumber(metrics.month_active_days)}</strong><small>天</small></div>
        <div><span>本年度活跃</span><strong>${fmtNumber(metrics.year_active_days)}</strong><small>天</small></div>
        <div><span>当前连续</span><strong>${fmtNumber(metrics.current_streak)}</strong><small>天</small></div>
        <div><span>历史最长</span><strong>${fmtNumber(metrics.longest_streak)}</strong><small>天</small></div>
      </section>

      <div class="growth-overview-lower">
        <section class="growth-panel growth-trend-panel">
          <div class="growth-section-head">
            <div><h2>近期学习趋势</h2><p>按本地自然日聚合，切换指标不会改变原始记录。</p></div>
            <div class="growth-segmented" aria-label="趋势时间范围">
              ${[['7', '7 天'], ['30', '30 天'], ['90', '90 天'], ['all', '全部']].map(([key, label]) => `
                <button type="button" class="${G.dashboardRange === key ? 'is-active' : ''}"
                  data-growth-range="${key}">${label}</button>`).join('')}
            </div>
          </div>
          <div class="growth-trend-metrics">
            ${[['focus_minutes', '专注分钟'], ['active', '活跃日']].map(([key, label]) => `
              <button type="button" class="${G.trendMetric === key ? 'is-active' : ''}"
                data-growth-trend-metric="${key}">${label}</button>`).join('')}
          </div>
          ${renderTrend(data.trend || [])}
        </section>

        <section class="growth-panel growth-recent-panel">
          ${pageToolbar('网站使用历史记录', '这里只记录你在 NovaFlow 中打开过的页面，与学习足迹分开。', '<button type="button" class="button-text" data-growth-tab="footprint">学习足迹 →</button>')}
          ${renderSiteHistory(data.site_history || [])}
        </section>
      </div>
      `;
  }

  function renderSiteHistory(items) {
    if (!items.length) {
      return emptyState('clock', '还没有页面使用记录', '在左侧打开任意学习页面后，这里会记录真实访问历史。');
    }
    return `<div class="growth-site-history">${items.map((item) => `
      <div>
        <span>${esc(item.label)}</span>
        <small>${esc(fmtDate(item.occurred_at, true))}</small>
      </div>`).join('')}</div>`;
  }

  function renderRecommendationCard(item) {
    const action = item.action;
    const evidence = item.evidence || {};
    return `
      <article class="growth-recommendation-card ${attr(item.status)}">
        <div class="growth-recommendation-head">
          <span>${esc(recommendationStateLabel(item.status))}</span>
          <b>${Math.round(Number(item.priority_score || 0))}</b>
        </div>
        <h3>${esc(item.title)}</h3>
        <p>${esc(item.reason)}</p>
        <dl>
          <div><dt>证据</dt><dd>${esc(item.evidence_summary)}</dd></div>
          <div><dt>建议行动</dt><dd>${esc(item.action_title)}</dd></div>
          <div><dt>完成条件</dt><dd>${esc(item.completion_condition)}</dd></div>
        </dl>
        ${action && action.status === 'in_progress' ? `
          <div class="growth-action-live">
            <span>行动已开始</span>
            <a href="${attr(action.target_url)}" data-growth-open-locator="${attr(action.target_url)}">继续执行 →</a>
            <button type="button" class="button-text" data-growth-action-self-report="${attr(action.id)}">记录自述完成</button>
          </div>` : action && action.status === 'completed' ? `
          <div class="growth-action-live is-completed">
            <span>系统证据已完成</span>
            <a href="${attr(action.completion_evidence?.source_url || item.target_url)}" data-growth-open-locator="${attr(action.completion_evidence?.source_url || item.target_url)}">查看证据 →</a>
          </div>` : action && action.status === 'self_reported' ? `
          <div class="growth-action-live is-self-reported">
            <span>用户自述已完成</span>
            <small>${esc(action.completion_evidence?.note || '')}</small>
          </div>` : `
          <div class="growth-recommendation-actions">
            <button type="button" class="button-primary" data-growth-recommendation-accept="${attr(item.id)}">开始行动</button>
            <button type="button" class="button-text" data-growth-recommendation-state="${attr(item.id)}" data-state="viewed">标记已查看</button>
            <button type="button" class="button-text" data-growth-recommendation-state="${attr(item.id)}" data-state="deferred">暂不处理</button>
            <button type="button" class="button-text" data-growth-recommendation-state="${attr(item.id)}" data-state="ignored">忽略</button>
          </div>`}
        <small>${action?.status === 'self_reported' ? '用户已自述完成；该状态不产生系统能力证据。' : `规则：${esc(item.rule_type)} · 证据样本 ${fmtNumber(evidence.sample_size || 0)}`}</small>
      </article>`;
  }

  function renderMetricDrilldown() {
    const data = G.metricDetail;
    const definition = data.definition || {};
    const filter = G.metricFilter;
    const summary = data.detail_kind === 'days'
      ? `${fmtNumber(data.filtered_total)} 个活跃日`
      : data.metric === 'focus_minutes'
        ? `${fmtNumber(data.total_value)} 分钟 · ${fmtNumber(data.filtered_total)} 次专注`
        : `${fmtNumber(data.filtered_total)} 条明细`;
    return `
      ${pageToolbar(
        definition.title || '统计明细',
        definition.definition || '',
        '<button type="button" class="button-secondary" data-growth-metric-back>← 返回成长总览</button>',
      )}
      <section class="growth-panel growth-metric-definition">
        <div><span>统计定义</span><strong>${esc(definition.definition)}</strong></div>
        <div><span>数据来源</span><strong>${esc(definition.source)}</strong></div>
        <div><span>去重规则</span><strong>${esc(definition.deduplication)}</strong></div>
        <div><span>累计卡片值</span><strong>${fmtNumber(data.card_total)} ${esc(definition.unit)}</strong></div>
      </section>
      <section class="growth-panel growth-filter-panel">
        <form id="growth-metric-filter" class="growth-filter-form">
          <label>时间范围
            <select name="preset">
              ${[
                ['all', '全部时间'], ['today', '今天'], ['yesterday', '昨天'],
                ['7d', '最近 7 天'], ['30d', '最近 30 天'], ['year', '今年'], ['custom', '自定义'],
              ].map(([key, label]) => `<option value="${key}" ${filter.preset === key ? 'selected' : ''}>${label}</option>`).join('')}
            </select>
          </label>
          <label class="growth-custom-date ${filter.preset === 'custom' ? 'is-visible' : ''}">开始
            <input type="date" name="start" value="${attr(filter.start)}">
          </label>
          <label class="growth-custom-date ${filter.preset === 'custom' ? 'is-visible' : ''}">结束
            <input type="date" name="end" value="${attr(filter.end)}">
          </label>
          <button type="submit" class="button-primary">应用筛选</button>
        </form>
      </section>
      <section class="growth-panel growth-metric-results">
        <div class="growth-section-head">
          <div><h2>筛选结果</h2><p>${esc(data.range_start)} 至 ${esc(data.range_end)} · ${esc(summary)}</p></div>
          <span class="growth-count-badge">${fmtNumber(data.filtered_total)} 项</span>
        </div>
        ${data.detail_kind === 'events'
          ? renderRecentEvents(data.items || [])
          : data.detail_kind === 'days'
            ? renderMetricDays(data.items || [])
            : renderMetricAchievements(data.items || [])}
        ${(data.items || []).length + data.offset < data.filtered_total ? `
          <button type="button" class="growth-load-more" data-growth-metric-more>
            加载更多 · 还有 ${fmtNumber(data.filtered_total - data.offset - data.items.length)} 项
          </button>` : ''}
      </section>`;
  }

  function renderMetricDays(items) {
    if (!items.length) {
      return emptyState('calendar', '筛选范围内没有活跃日', '只有至少一次有效学习行为的自然日会进入统计。');
    }
    return `
      <div class="growth-metric-day-grid">
        ${items.map((item) => `
          <article>
            <strong>${esc(item.date)}</strong>
            <span>${item.activities} 次有效活动</span>
            <p>任务 ${item.tasks_completed} · 阅读 ${item.reading_documents} · 练习 ${item.exercises_completed} · 专注 ${item.focus_minutes} 分钟</p>
          </article>`).join('')}
      </div>`;
  }

  function renderMetricAchievements(items) {
    if (!items.length) {
      return emptyState('spark', '筛选范围内没有新成就', '成就只在真实条件满足时解锁一次。');
    }
    return `
      <div class="growth-metric-achievement-list">
        ${items.map((item) => `
          <article>
            <div><span>${esc(item.category)}</span><strong>${esc(item.name)}</strong></div>
            <p>${esc(item.description || item.reason || '')}</p>
            <small>解锁于 ${esc(fmtDate(item.unlocked_at, true))} · +${item.xp_awarded} XP</small>
          </article>`).join('')}
      </div>`;
  }

  function renderTrend(points) {
    if (!points.some((item) => Number(item[G.trendMetric] || 0) > 0)) {
      return emptyState('chart', '这个时间段还没有趋势数据', '完成阅读、任务或练习后，趋势会从真实学习事件开始形成。');
    }
    const values = points.map((item) => Number(item[G.trendMetric] || 0));
    const width = 760;
    const height = 230;
    const padding = 28;
    const max = Math.max(1, ...values);
    const step = values.length > 1 ? (width - padding * 2) / (values.length - 1) : width;
    const coordinates = values.map((value, index) => {
      const x = padding + index * step;
      const y = height - padding - (value / max) * (height - padding * 2);
      return [x, y];
    });
    const line = coordinates.map(([x, y]) => `${x},${y}`).join(' ');
    const area = `${padding},${height - padding} ${line} ${width - padding},${height - padding}`;
    const bars = points.length <= 45
      ? points.map((item, index) => {
          const value = Number(item[G.trendMetric] || 0);
          const barHeight = value / max * (height - padding * 2);
          const barWidth = Math.max(3, Math.min(10, step * 0.58));
          const x = padding + index * step - barWidth / 2;
          return `<rect x="${x}" y="${height - padding - barHeight}" width="${barWidth}"
            height="${barHeight}" rx="2" class="growth-chart-bar"><title>${esc(item.date)}：${value}</title></rect>`;
        }).join('')
      : '';
    return `
      <div class="growth-chart-wrap">
        <svg class="growth-trend-chart" viewBox="0 0 ${width} ${height}" role="img"
          aria-label="${esc(trendMetricLabel())}趋势，共 ${points.length} 个自然日，最高 ${max}">
          <line x1="${padding}" y1="${height - padding}" x2="${width - padding}" y2="${height - padding}" class="growth-chart-axis"></line>
          <line x1="${padding}" y1="${padding}" x2="${width - padding}" y2="${padding}" class="growth-chart-grid"></line>
          ${bars}
          <polygon points="${area}" class="growth-chart-area"></polygon>
          <polyline points="${line}" class="growth-chart-line"></polyline>
          ${coordinates.map(([x, y], index) => values[index]
            ? `<circle cx="${x}" cy="${y}" r="2.8" class="growth-chart-dot"><title>${esc(points[index].date)}：${values[index]}</title></circle>`
            : '').join('')}
        </svg>
        <div class="growth-chart-axis-labels">
          <span>${esc(points[0]?.date || '')}</span>
          <strong>${esc(trendMetricLabel())} · 峰值 ${fmtNumber(max)}</strong>
          <span>${esc(points.at(-1)?.date || '')}</span>
        </div>
      </div>`;
  }

  function trendMetricLabel() {
    return {
      activities: '每日有效学习活动',
      active: '每日学习活跃状态',
      focus_minutes: '每日有效专注分钟',
      tasks_completed: '每日完成任务',
    }[G.trendMetric] || '学习活动';
  }

  function eventTypeIcon(type) {
    return {
      resource_read: 'book',
      note_created: 'pen',
      task_completed: 'check',
      exercise_submitted: 'pen',
      mistake_reviewed: 'refresh',
      focus_session_completed: 'play',
      analysis_completed: 'chart',
      project_completed: 'folder',
    }[type] || 'calendar';
  }

  function renderRecentEvents(items) {
    if (!items.length) {
      return emptyState('calendar', '还没有学习动态', '完成第一次学习活动，这里就会开始记录你的成长足迹。');
    }
    return `
      <div class="growth-activity-list">
        ${items.map(renderActivityItem).join('')}
      </div>`;
  }

  function renderActivityItem(item) {
    return `
      <button type="button" class="growth-activity-item ${item.source_deleted ? 'is-stale' : ''}"
        data-growth-event="${attr(item.id)}">
        <span class="growth-activity-icon">${window.icon?.(eventTypeIcon(item.event_type)) || '·'}</span>
        <span class="growth-activity-copy">
          <span><b>${esc(item.title)}</b>${item.source_deleted ? '<em>来源已删除</em>' : ''}</span>
          <small>${esc(item.event_label || item.event_type)} · ${esc(fmtDate(item.occurred_at, true))}</small>
        </span>
        <span class="growth-activity-source">${esc(SOURCE_LABELS[item.source_module] || item.source_module)}</span>
      </button>`;
  }

  function renderFootprint() {
    if (!G.events) return renderLoading();
    const filters = G.eventFilters;
    return `
      ${pageToolbar(
        '学习足迹',
        '只有有效阅读、完成、作答、专注与成果才会进入这条时间线。',
        `<span class="growth-count-badge">${fmtNumber(G.events.total)} 条记录</span>`,
      )}
      <section class="growth-panel growth-filter-panel">
        <form id="growth-event-filter" class="growth-filter-form">
          <label>时间
            <select name="preset">
              ${[
                ['today', '今天'], ['yesterday', '昨天'], ['7d', '最近 7 天'],
                ['30d', '最近 30 天'], ['year', '今年'], ['all', '全部时间'], ['custom', '自定义'],
              ].map(([key, label]) => `<option value="${key}" ${filters.preset === key ? 'selected' : ''}>${label}</option>`).join('')}
            </select>
          </label>
          <label>活动类型
            <select name="type">
              ${EVENT_TYPES.map(([key, label]) => `<option value="${key}" ${filters.type === key ? 'selected' : ''}>${label}</option>`).join('')}
            </select>
          </label>
          <label class="growth-filter-search">关键词
            <input name="query" value="${attr(filters.query)}" placeholder="搜索活动名称或说明">
          </label>
          <label class="growth-custom-date ${filters.preset === 'custom' ? 'is-visible' : ''}">开始
            <input type="date" name="start" value="${attr(filters.start)}">
          </label>
          <label class="growth-custom-date ${filters.preset === 'custom' ? 'is-visible' : ''}">结束
            <input type="date" name="end" value="${attr(filters.end)}">
          </label>
          <button type="submit" class="button-primary">筛选</button>
        </form>
      </section>
      <div class="growth-footprint-layout">
        <section class="growth-panel">
          ${renderRecentEvents(G.events.items || [])}
          ${(G.events.items || []).length < G.events.total ? `
            <button type="button" class="growth-load-more" data-growth-load-more>
              加载更多 · 还有 ${fmtNumber(G.events.total - (G.events.items || []).length)} 条
            </button>` : ''}
        </section>
        <aside class="growth-panel growth-day-facts">
          <span class="action-kicker">统计口径</span>
          <h3>什么会进入足迹？</h3>
          <ul>
            <li>实际查看的资料页面，按资料聚合成一条阅读活动。</li>
            <li>已完成任务、达到有效时长的专注记录。</li>
            <li>真实练习作答，以及有先前错误证据的错题修复。</li>
            <li>保存的笔记、已完成分析与已生成的实验成果。</li>
          </ul>
          <p>页面刷新、鼠标移动、普通导航和未完成的后台请求不会被当作学习成就。</p>
        </aside>
      </div>
      ${G.eventDetail ? renderEventDetail(G.eventDetail) : ''}`;
  }

  function renderEventDetail(item) {
    const metadata = item.metadata || {};
    const facts = Object.entries({
      '活动类型': item.event_label,
      '发生时间': fmtDate(item.occurred_at, true),
      '来源模块': SOURCE_LABELS[item.source_module] || item.source_module,
      '原始记录': item.source_record_id,
      '是否计入统计': item.valid ? '是' : '否',
    });
    return `
      <div class="growth-detail-scrim" data-growth-close-detail></div>
      <aside class="growth-detail-drawer" role="dialog" aria-modal="true" aria-label="学习活动详情">
        <div class="growth-detail-head">
          <div><span class="action-kicker">活动详情</span><h2>${esc(item.title)}</h2></div>
          <button type="button" class="icon-button" data-growth-close-detail aria-label="关闭详情">×</button>
        </div>
        <p class="growth-detail-description">${esc(item.description || '没有额外说明。')}</p>
        <dl class="growth-fact-list">
          ${facts.map(([label, value]) => `<div><dt>${esc(label)}</dt><dd>${esc(value)}</dd></div>`).join('')}
        </dl>
        ${metadata.knowledge_points?.length ? `
          <div class="growth-tag-row">${metadata.knowledge_points.map((point) => `<span>${esc(point)}</span>`).join('')}</div>` : ''}
        <div class="growth-source-state ${item.source_available ? 'is-ok' : 'is-missing'}">
          <strong>${item.source_available ? '原始内容可回查' : '原始内容已不存在'}</strong>
          <p>${item.source_available
            ? '成长档案只保存来源引用和必要摘要，不会复制原文件。'
            : '这条历史足迹仍保留，但已从当前累计统计与有效奖励中排除。'}</p>
        </div>
        ${item.source_available ? `<a class="button-primary" href="${attr(item.original_url)}" data-growth-open-locator="${attr(item.original_url)}">${item.locator?.supported ? '打开原始记录' : '打开来源模块'}</a>` : ''}
      </aside>`;
  }

  function renderCalendar() {
    if (!G.calendar) return renderLoading();
    const data = G.calendar;
    const first = new Date(data.year, 0, 1);
    const last = new Date(data.year, 11, 31);
    const start = new Date(first);
    start.setDate(first.getDate() - first.getDay());
    const end = new Date(last);
    end.setDate(last.getDate() + (6 - last.getDay()));
    const days = [];
    for (let cursor = new Date(start); cursor <= end; cursor.setDate(cursor.getDate() + 1)) {
      const key = isoDay(cursor);
      const inYear = cursor.getFullYear() === data.year;
      const count = Number(data.days?.[key]?.activities || 0);
      const level = count === 0 ? 0 : count <= 1 ? 1 : count <= 3 ? 2 : count <= 6 ? 3 : 4;
      days.push({ key, day: cursor.getDate(), inYear, count, level, detail: data.days?.[key] });
    }
    return `
      ${pageToolbar(
        '学习活跃日历',
        '一个自然日出现至少一次有效学习行为，就算一个活跃日。',
        `<div class="growth-year-nav">
          <button type="button" data-growth-year="${data.year - 1}" aria-label="上一年">←</button>
          <strong>${data.year}</strong>
          <button type="button" data-growth-year="${data.year + 1}" aria-label="下一年" ${data.year >= now.getFullYear() + 1 ? 'disabled' : ''}>→</button>
        </div>`,
      )}
      <section class="growth-streak-grid">
        ${[
          ['当前连续', data.current_streak, '天'],
          ['历史最长', data.longest_streak, '天'],
          ['本周活跃', data.week_active_days, '天'],
          ['本月活跃', data.month_active_days, '天'],
          ['本年度活跃', data.year_active_days, '天'],
        ].map(([label, value, unit]) => `
          <article><span>${label}</span><strong>${metricValue(value)}</strong><small>${unit}</small></article>`).join('')}
      </section>
      <section class="growth-panel growth-heatmap-panel">
        <div class="growth-heatmap-head">
          <div><h2>最近一年学习足迹</h2><p>颜色深浅只表示当天有效活动数量，点击任意日期查看明细。</p></div>
          <div class="growth-heatmap-legend" aria-label="活跃强度图例">
            <span>少</span>${[0, 1, 2, 3, 4].map((level) => `<i class="level-${level}"></i>`).join('')}<span>多</span>
          </div>
        </div>
        ${data.active_days === 0 ? `
          <div class="growth-calendar-empty">完成第一次学习活动，这里就会开始记录你的成长足迹。</div>` : ''}
        <div class="growth-heatmap-scroll">
          <div class="growth-weekday-labels"><span>日</span><span>一</span><span>二</span><span>三</span><span>四</span><span>五</span><span>六</span></div>
          <div class="growth-heatmap" role="grid" aria-label="${data.year} 年学习活跃热力图">
            ${days.map((item) => `
              <button type="button" role="gridcell" class="growth-heat-cell level-${item.level} ${item.inYear ? '' : 'is-outside'} ${G.selectedDate === item.key ? 'is-selected' : ''}"
                data-growth-day="${item.key}" ${item.inYear ? '' : 'tabindex="-1" aria-hidden="true"'}
                aria-label="${item.key}，${item.count} 次有效学习活动"
                title="${item.key} · ${item.count} 次有效活动">
                <span>${item.day}</span>
              </button>`).join('')}
          </div>
        </div>
      </section>
      ${G.selectedDate ? renderCalendarDay() : ''}`;
  }

  function renderCalendarDay() {
    const detail = G.calendar?.days?.[G.selectedDate];
    const events = G.calendarEvents?.items || [];
    return `
      <section class="growth-panel growth-calendar-day">
        ${pageToolbar(
          `${G.selectedDate} 的学习记录`,
          detail ? '以下数据只来自这一天的有效学习事件。' : '这一天还没有有效学习记录。',
          '<button type="button" class="button-text" data-growth-close-day>收起</button>',
        )}
        ${detail ? `
          <div class="growth-day-stats">
            <div><strong>${detail.activities}</strong><span>有效活动</span></div>
            <div><strong>${detail.tasks_completed}</strong><span>完成任务</span></div>
            <div><strong>${detail.reading_documents}</strong><span>阅读资料</span></div>
            <div><strong>${detail.exercises_completed}</strong><span>练习</span></div>
            <div><strong>${detail.focus_minutes}</strong><span>专注分钟</span></div>
          </div>` : ''}
        ${events.length ? `<div class="growth-activity-list">${events.map(renderActivityItem).join('')}</div>` : emptyState('calendar', '这一天没有学习活动', '不以刷新或页面访问补记活动。')}
      </section>`;
  }

  function renderCapability() {
    if (!G.capabilities) return renderLoading();
    const data = G.capabilities;
    if (!data.subjects?.length) {
      return `${pageToolbar('能力图谱', '掌握状态只在有真实作答证据时生成。')}
        ${emptyState('shield', '还没有可用于能力评估的练习证据', '做题并形成作答记录后，系统会按知识点展示学习状态与相关证据。')}`;
    }
    return `
      ${pageToolbar('能力图谱', '复用错题与题库中的真实知识点标签；不把浏览次数当作掌握度。')}
      <section class="growth-cap-grid">
        ${[
          ['覆盖领域', data.summary.subject_count, '个'],
          ['有证据知识点', data.summary.point_count, '个'],
          ['已掌握', data.summary.mastered_points, '个'],
          ['待复习', data.summary.review_points, '个'],
        ].map(([label, value, unit]) => `<article><span>${label}</span><strong>${value}</strong><small>${unit}</small></article>`).join('')}
      </section>
      ${renderCapabilityTrendPanel()}
      <div class="growth-cap-layout">
        <section class="growth-cap-domains">
          ${data.subjects.map((subject) => `
            <details class="growth-domain" open>
              <summary>
                <span><strong>${esc(subject.name)}</strong><small>${subject.points.length} 个知识点 · ${subject.evidence_count} 条证据</small></span>
                <span>展开</span>
              </summary>
              <div class="growth-point-list">
                ${subject.points.map((point) => `
                  <article class="growth-point-card status-${point.status}">
                    <div class="growth-point-head">
                      <div>
                        <strong>${esc(point.name)}</strong>
                        <span>系统：${esc(point.status_label)}</span>
                        ${point.self_assessment ? `<span class="is-self">自评：${esc(point.self_assessment.label)}</span>` : '<span class="is-self is-empty">自评：未填写</span>'}
                      </div>
                      <div class="growth-point-actions">
                        <button type="button" class="button-text" data-growth-capability-trend
                          data-subject="${attr(subject.name)}" data-point="${attr(point.name)}">变化趋势</button>
                        <button type="button" class="button-text" data-growth-self-edit
                          data-subject="${attr(subject.name)}" data-point="${attr(point.name)}">自评</button>
                        <button type="button" class="button-text" data-growth-toggle-point="${attr(point.name)}">查看证据</button>
                      </div>
                    </div>
                    <div class="growth-point-facts">
                      <span>${point.sample_size} 次真实作答 · ${point.unique_question_count} 道不同题目</span>
                      <span>加权正确率 ${point.correct_rate}%</span>
                      <span>${esc(point.recent_signal?.label || '近期对比证据不足')}</span>
                      <span>${point.basis}</span>
                    </div>
                    <div class="growth-point-evidence" hidden>
                      ${(point.evidence || []).map((item) => `
                        <div>
                          <span class="${item.correct ? 'is-correct' : 'is-wrong'}">${item.correct ? '正确' : '待加强'}</span>
                          <p>${esc(item.question_text)}</p>
                          <small>${esc(fmtDate(item.occurred_at, true))} · ${esc(item.source_module)} · <button type="button" class="button-text" data-growth-open-locator="${attr(item.source_url)}">打开练习记录</button></small>
                        </div>`).join('')}
                    </div>
                    ${renderSelfAssessmentEditor(subject.name, point.name)}
                    ${point.self_assessment_history?.length ? `
                      <details class="growth-self-history">
                        <summary>用户自评历史 ${point.self_assessment_history.length} 条</summary>
                        ${point.self_assessment_history.map((item) => `<p><strong>${esc(item.label)}</strong><span>${esc(fmtDate(item.created_at, true))}</span>${item.note ? `<small>${esc(item.note)}</small>` : ''}</p>`).join('')}
                      </details>` : ''}
                  </article>`).join('')}
              </div>
            </details>`).join('')}
        </section>
        <aside class="growth-panel growth-weak-panel">
          <span class="action-kicker">建议关注</span>
          <h2>可能还需要加强</h2>
          <p>这里使用你的真实作答结果发现薄弱环节，不做能力标签。</p>
          ${data.weak_points?.length ? data.weak_points.map((item) => `
            <article>
              <span>${esc(item.subject)} · ${item.correct_rate}% 正确率</span>
              <strong>${esc(item.point)}</strong>
              <p>${esc(item.reason)}</p>
              <small>${esc(item.suggestion)}</small>
            </article>`).join('') : emptyState('shield', '暂未发现明确薄弱项', '至少需要一次错题或练习作答证据，系统才会给出关注建议。')}
          <div class="growth-method-note">${esc(data.method_note)}</div>
        </aside>
      </div>`;
  }

  function renderSelfAssessmentEditor(subject, point) {
    const key = `${subject}::${point}`;
    if (G.selfEditingPoint !== key) return '';
    return `
      <form class="growth-self-form" data-growth-self-form data-subject="${attr(subject)}" data-point="${attr(point)}">
        <label>我的自评
          <select name="assessment">
            ${Object.entries(G.capabilities.self_assessment_labels || {}).map(([keyValue, label]) => `<option value="${keyValue}">${esc(label)}</option>`).join('')}
          </select>
        </label>
        <label>备注<input name="note" maxlength="1000" placeholder="可选：为什么这样判断"></label>
        <div><button type="submit" class="button-primary">保存自评</button><button type="button" class="button-text" data-growth-self-cancel>取消</button></div>
        <p>自评与系统证据结论独立保存，不会覆盖系统评估，也不会获得 XP。</p>
      </form>`;
  }

  function renderCapabilityTrendPanel() {
    const trend = G.capabilityTrend;
    const selected = trend?.selected || G.capabilitySelectedPoint;
    if (!trend) {
      return `<section class="growth-panel growth-cap-trend" id="growth-cap-trend">
        ${emptyState('chart', '选择一个知识点查看能力趋势', '系统会按真实作答日期聚合正确率、练习、复习和错题修复。')}
      </section>`;
    }
    const series = trend.series || [];
    const selectedDay = series.find((item) => item.date === G.capabilityTrendDay)
      || series.at(-1)
      || null;
    return `
      <section class="growth-panel growth-cap-trend" id="growth-cap-trend">
        <div class="growth-section-head">
          <div>
            <h2>能力变化趋势</h2>
            <p>${selected ? `${esc(selected.subject)} · ${esc(selected.knowledge_point)}` : '当前没有真实作答证据'}</p>
          </div>
          <div class="growth-trend-controls">
            <select data-growth-capability-point-select aria-label="选择知识点">
              ${(trend.available_points || []).map((item) => `<option value="${attr(`${item.subject}::${item.knowledge_point}`)}" ${selected?.subject === item.subject && selected?.knowledge_point === item.knowledge_point ? 'selected' : ''}>${esc(item.subject)} · ${esc(item.knowledge_point)}</option>`).join('')}
            </select>
            <div class="growth-segmented">
              ${[['7', '7 天'], ['30', '30 天'], ['90', '90 天'], ['all', '全部']].map(([key, label]) => `<button type="button" class="${G.capabilityTrendRange === key ? 'is-active' : ''}" data-growth-capability-range="${key}">${label}</button>`).join('')}
            </div>
          </div>
        </div>
        ${series.length ? `
          <div class="growth-cap-trend-summary">
            <div><span>范围内练习</span><strong>${trend.summary.sample_size}</strong><small>次</small></div>
            <div><span>加权正确率</span><strong>${trend.summary.correct_rate}</strong><small>%</small></div>
            <div><span>复习</span><strong>${trend.summary.review_count}</strong><small>次</small></div>
            <div><span>错题修复</span><strong>${trend.summary.mistake_fixes}</strong><small>道</small></div>
            <div><span>系统状态</span><strong class="is-text">${esc(trend.summary.system_status_label)}</strong></div>
          </div>
          ${renderCapabilityTrendChart(series)}
          <div class="growth-cap-trend-points">
            ${series.map((item) => `
              <button type="button" class="${selectedDay?.date === item.date ? 'is-active' : ''}" data-growth-capability-day="${attr(item.date)}">
                <strong>${esc(item.date)}</strong>
                <span>${item.correct_rate}% · ${item.samples} 次</span>
                <small>复习 ${item.review_count} · 修复 ${item.mistake_fixes}</small>
              </button>`).join('')}
          </div>
          ${selectedDay ? `
            <div class="growth-cap-day-evidence">
              <div class="growth-section-head"><div><h3>${esc(selectedDay.date)} 的数据点</h3><p>${esc(selectedDay.system_status_label)} · 累计正确率 ${selectedDay.cumulative_correct_rate}%</p></div></div>
              ${(selectedDay.evidence || []).map((item) => `
                <article>
                  <span class="${item.correct ? 'is-correct' : 'is-wrong'}">${item.correct ? '答对' : '待加强'}</span>
                  <div><strong>${esc(item.question_text)}</strong><small>${item.is_review ? '复习作答' : '首次作答'}${item.is_repair ? ' · 错题修复' : ''}</small></div>
                  <button type="button" class="button-text" data-growth-open-locator="${attr(item.source_url)}">打开练习记录</button>
                </article>`).join('')}
            </div>` : ''}
        ` : emptyState('chart', '这个时间范围内没有练习数据', '切换更长时间范围，或完成一次相关知识点练习。')}
        <div class="growth-trend-note">${esc(trend.sample_note)} ${esc(trend.method_note)}</div>
      </section>`;
  }

  function renderCapabilityTrendChart(series) {
    const width = 780;
    const height = 220;
    const padding = 34;
    const maxSamples = Math.max(1, ...series.map((item) => item.samples));
    const step = series.length > 1 ? (width - padding * 2) / (series.length - 1) : width - padding * 2;
    const points = series.map((item, index) => {
      const x = padding + index * step;
      const y = height - padding - item.correct_rate / 100 * (height - padding * 2);
      return { ...item, x, y };
    });
    return `
      <div class="growth-cap-chart-wrap">
        <svg class="growth-cap-trend-chart" viewBox="0 0 ${width} ${height}" role="img" aria-label="知识点加权正确率时间趋势">
          ${[25, 50, 75, 100].map((value) => {
            const y = height - padding - value / 100 * (height - padding * 2);
            return `<line x1="${padding}" y1="${y}" x2="${width - padding}" y2="${y}" class="growth-chart-grid"></line><text x="2" y="${y + 3}" class="growth-chart-label">${value}%</text>`;
          }).join('')}
          <polyline points="${points.map((item) => `${item.x},${item.y}`).join(' ')}" class="growth-chart-line"></polyline>
          ${points.map((item) => `
            <circle cx="${item.x}" cy="${item.y}" r="${4 + item.samples / maxSamples * 3}"
              class="growth-chart-dot growth-cap-dot" tabindex="0" role="button"
              data-growth-capability-day="${attr(item.date)}">
              <title>${esc(item.date)}：${item.correct_rate}%，${item.samples} 次</title>
            </circle>`).join('')}
        </svg>
        <div class="growth-chart-axis-labels"><span>${esc(series[0]?.date || '')}</span><strong>点大小表示当日练习样本数</strong><span>${esc(series.at(-1)?.date || '')}</span></div>
      </div>`;
  }

  function renderAchievements() {
    if (!G.achievements) return renderLoading();
    const data = G.achievements;
    const notify = (data.new_unlocks || []).filter((item) => !G.notifiedUnlocks.has(item.achievement_key));
    notify.forEach((item) => {
      G.notifiedUnlocks.add(item.achievement_key);
      setTimeout(() => toast(`解锁成就「${item.name}」 · +${item.xp_reward} XP`), 120);
    });
    const categories = ['exploration', 'persistence', 'task', 'ability'];
    return `
      ${pageToolbar(
        '我的成就',
        '成就代表已经发生的真实学习结果；未解锁条目保留当前进度。',
        `<div class="growth-xp-chip"><span>${fmtNumber(data.xp_balance)} XP</span><small>Lv.${data.level.level} ${esc(data.level.name)}</small></div>`,
      )}
      <section class="growth-level-banner">
        <div><span>经验值进度</span><strong>${fmtNumber(data.xp_balance)}</strong><small>${data.level.next_threshold ? `距离 ${esc(data.level.next_name)} 还需 ${fmtNumber(data.level.xp_to_next)} XP` : '已达到当前最高等级'}</small></div>
        <div class="growth-level-banner-track"><i style="width:${data.level.progress}%"></i></div>
        <p>${esc(data.anti_farming_note)}</p>
      </section>
      <div class="growth-achievement-stats">
        <span>已解锁 <strong>${data.unlocked_count}</strong> / ${data.items.length}</span>
        <span>后端幂等发放 · 同一来源只奖励一次</span>
      </div>
      ${categories.map((category) => {
        const items = data.items.filter((item) => item.category === category);
        return `
          <section class="growth-achievement-group">
            <div class="growth-section-head"><div><h2>${CATEGORY_LABELS[category]}</h2><p>${items.filter((item) => item.unlocked).length} / ${items.length} 已解锁</p></div></div>
            <div class="growth-achievement-grid">
              ${items.map((item) => `
                <article class="growth-achievement-card ${item.unlocked ? 'is-unlocked' : 'is-locked'}">
                  <div class="growth-achievement-mark">${item.unlocked ? '✦' : '◇'}</div>
                  <div>
                    <span>${item.unlocked ? '已获得' : '未解锁'} · ${item.xp_reward} XP</span>
                    <h3>${esc(item.name)}</h3>
                    <p>${esc(item.description)}</p>
                  </div>
                  <div class="achievement-stars" aria-label="成就进度 ${item.progress}%">
                    ${Array.from({ length: 5 }, (_, index) => `<span class="${index < Math.ceil(item.progress / 20) ? 'is-filled' : ''}">★</span>`).join('')}
                  </div>
                  <div class="growth-card-progress"><i style="width:${item.progress}%"></i></div>
                  <small>${item.unlocked ? `解锁于 ${fmtDate(item.unlocked_at, true)}` : `${fmtNumber(item.raw_value)} / ${fmtNumber(item.target_value)} ${esc(item.unit)}`}</small>
                  ${item.unlocked && item.unlock_reason ? `<details><summary>获得原因</summary><p>${esc(item.unlock_reason)}</p></details>` : ''}
                </article>`).join('')}
            </div>
          </section>`;
      }).join('')}
      <section class="growth-panel growth-xp-ledger">
        <details>
          <summary><span><strong>经验值流水</strong><small>最近 30 条交易，所有变动都可回查</small></span><span>展开查看</span></summary>
          <div class="growth-xp-list">
            ${data.xp_transactions.map((item) => `
              <div><span class="${item.amount >= 0 ? 'is-positive' : 'is-negative'}">${item.amount > 0 ? '+' : ''}${item.amount} XP</span><p>${esc(item.reason)}</p><small>${esc(fmtDate(item.created_at, true))}</small></div>`).join('') || '<p class="empty-row">还没有经验值变动。</p>'}
          </div>
        </details>
      </section>
      <section class="growth-panel growth-rule-note">
        <strong>经验值规则</strong>
        <div>${Object.entries(data.rules).map(([key, value]) => `<span>${esc({
          task_completed: '完成任务', exercise_submitted: '完成练习', mistake_reviewed: '修复错题',
          note_created: '新增笔记', focus_session_completed: '有效专注', analysis_completed: '完成分析',
          resource_read: '首次阅读资料', goal_completed: '完成目标',
        }[key] || key)} · ${value} XP</span>`).join('')}</div>
      </section>`;
  }

  function renderGoals() {
    if (!G.goals) return renderLoading();
    const data = G.goals;
    const active = data.items.filter((item) => item.status === 'active');
    const paused = data.items.filter((item) => item.status === 'paused');
    const completed = data.items.filter((item) => item.status === 'completed');
    const archived = data.items.filter((item) => item.status === 'archived');
    return `
      ${pageToolbar('成长目标', '进度由真实学习事件自动计算，完成后只奖励一次。')}
      <div class="growth-goal-layout">
        <section class="growth-panel growth-goal-form-panel">
          <h2>创建阶段目标</h2>
          <p>只可选择当前有可靠数据来源的目标类型。</p>
          <form id="growth-goal-form" class="growth-form">
            <label>目标名称<input name="title" maxlength="120" required placeholder="例如：本周修复 5 道错题"></label>
            <label>目标类型<select name="goal_kind" data-growth-goal-kind>
              <option value="metric">过程数量目标</option>
              <option value="knowledge_process">知识点过程目标</option>
              <option value="knowledge_ability">知识点能力目标</option>
            </select></label>
            <div class="growth-form-grid growth-goal-knowledge" hidden>
              <label>知识点<select name="knowledge_point_value" data-growth-knowledge-select>
                ${(data.knowledge_points || []).map((item) => `<option value="${attr(`${item.subject}::${item.knowledge_point}`)}">${esc(item.subject)} · ${esc(item.knowledge_point)}</option>`).join('')}
              </select></label>
              <label>能力判定
                <span class="growth-static-note">系统评估与用户自评分开保存</span>
              </label>
            </div>
            <div class="growth-form-grid">
              <label data-growth-general-metric>目标指标<select name="metric" required>
                ${data.metric_options.filter((item) => !item.key.startsWith('knowledge_')).map((item) => `<option value="${item.key}">${esc(item.label)}（${esc(item.unit)}）</option>`).join('')}
              </select></label>
              <label data-growth-knowledge-metric hidden>知识点过程指标<select name="knowledge_metric">
                <option value="knowledge_practice_count">完成知识点练习</option>
                <option value="knowledge_review_count">完成知识点复习</option>
                <option value="knowledge_mistake_fixes">修复知识点错题</option>
              </select></label>
              <label>目标值<input name="target_value" type="number" min="1" max="100000" value="5" required></label>
            </div>
            <div class="growth-form-grid" data-growth-ability-criteria hidden>
              <label>最低不同题目数<input name="min_samples" type="number" min="3" max="10000" value="3"></label>
              <label>建议正确率阈值（%）<input name="capability_target" type="number" min="1" max="100" value="80"></label>
            </div>
            <label>周期<select name="period_type" data-growth-goal-period>
              <option value="daily">每日</option><option value="weekly" selected>本周</option>
              <option value="monthly">本月</option><option value="custom">自定义范围</option>
            </select></label>
            <div class="growth-form-grid growth-goal-custom" hidden>
              <label>开始日期<input type="date" name="range_start"></label>
              <label>结束日期<input type="date" name="range_end"></label>
            </div>
            <button type="submit" class="button-primary">创建目标</button>
          </form>
        </section>
        <aside class="growth-panel growth-goal-suggestions">
          <span class="action-kicker">基于近期记录</span>
          <h2>可以试试</h2>
          <p>建议不会自动创建目标，你可以修改或拒绝。</p>
          ${data.suggestions.map((item) => `
            <article>
              <strong>${esc(item.title)}</strong>
              <p>${esc(item.reason)}</p>
              <button type="button" class="button-text" data-growth-use-suggestion
                data-suggestion-title="${attr(item.title)}"
                data-suggestion-metric="${attr(item.metric)}"
                data-suggestion-target="${item.target_value}">填入表单</button>
            </article>`).join('')}
        </aside>
      </div>
      <section class="growth-goal-section">
        <div class="growth-section-head"><div><h2>进行中的目标</h2><p>${active.length} 个目标正在跟踪</p></div></div>
        ${active.length ? `<div class="growth-goal-grid">${active.map(renderGoalCard).join('')}</div>` : emptyState('calendar', '还没有进行中的目标', '可以先从完成一件真实的小事开始。')}
      </section>
      ${paused.length ? `
        <section class="growth-goal-section">
          <div class="growth-section-head"><div><h2>已暂停目标</h2><p>暂停不会重写历史，也不会清空已有证据。</p></div></div>
          <div class="growth-goal-grid is-completed">${paused.map(renderGoalCard).join('')}</div>
        </section>` : ''}
      ${completed.length ? `
        <section class="growth-goal-section">
          <div class="growth-section-head"><div><h2>已完成目标</h2><p>完成奖励已写入经验值流水，不会重复领取。</p></div></div>
          <div class="growth-goal-grid is-completed">${completed.map(renderGoalCard).join('')}</div>
        </section>` : ''}
      ${archived.length ? `
        <section class="growth-goal-section">
          <div class="growth-section-head"><div><h2>已取消目标</h2><p>历史记录保留，不继续跟踪进度。</p></div></div>
          <div class="growth-goal-grid is-completed">${archived.map(renderGoalCard).join('')}</div>
        </section>` : ''}`;
  }

  function renderGoalCard(item) {
    const editing = G.goalEditId === item.id;
    const history = G.goalHistory[item.id];
    return `
      <article class="growth-goal-card ${item.status}">
        <div class="growth-goal-card-head">
          <span>${esc(item.metric_label)}${item.knowledge_point ? ` · ${esc(item.subject)} / ${esc(item.knowledge_point)}` : ''}</span>
          <div>
            ${item.status === 'active' ? `<button type="button" class="button-text" data-growth-goal-edit="${attr(item.id)}">修改</button><button type="button" class="button-text" data-growth-goal-pause="${attr(item.id)}">暂停</button><button type="button" class="button-text" data-growth-goal-cancel="${attr(item.id)}">取消</button>` : ''}
            ${item.status === 'paused' ? `<button type="button" class="button-text" data-growth-goal-resume="${attr(item.id)}">恢复</button><button type="button" class="button-text" data-growth-goal-cancel="${attr(item.id)}">取消</button>` : ''}
            <button type="button" class="button-text" data-growth-goal-history="${attr(item.id)}">${G.goalHistoryId === item.id ? '收起历史' : '执行历史'}</button>
            <button type="button" class="button-text is-danger" data-growth-goal-delete="${attr(item.id)}">删除</button>
          </div>
        </div>
        <h3>${esc(item.title)}</h3>
        <p>${item.range_start} 至 ${item.range_end} · ${item.status === 'completed' ? '已完成' : item.status === 'archived' ? '已取消' : item.status === 'paused' ? '已暂停' : `剩余 ${item.remaining_days} 天`}</p>
        <span class="growth-goal-state state-${attr(item.execution_state || item.progress_state)}">${esc(item.execution_label || item.progress_label || '进行中')}</span>
        <div class="growth-goal-progress">
          <div><strong>${fmtNumber(item.current_value)}</strong><span>/ ${fmtNumber(item.target_display ?? item.target_value)} ${esc(item.unit)}</span><b>${item.progress}%</b></div>
          <div class="growth-card-progress"><i style="width:${item.progress}%"></i></div>
        </div>
        ${item.knowledge_point ? `<div class="growth-goal-evidence"><span>${item.unique_question_count || 0} 道不同题目</span><span>${item.sample_size} 次相关作答</span><span>加权正确率 ${item.correct_rate}%</span><span>复习 ${item.review_count} 次</span><span>修复 ${item.mistake_fixes} 道</span></div>` : ''}
        <small>${item.status === 'completed' ? `完成于 ${fmtDate(item.completed_at, true)} · +${item.reward_xp} XP` : item.status === 'archived' ? '目标已取消，历史记录仍保留。' : item.status === 'paused' ? '目标已暂停，已有证据和历史不会被清空。' : `还差 ${fmtNumber(item.remaining)} ${esc(item.unit)}，进度自动更新。`}</small>
        ${G.goalHistoryId === item.id ? renderGoalHistory(history?.items || []) : ''}
        ${editing ? renderGoalEditForm(item) : ''}
      </article>`;
  }

  function renderGoalHistory(items) {
    const labels = {
      created: '创建目标',
      modified: '修改目标',
      paused: '暂停目标',
      resumed: '恢复目标',
      cancelled: '取消目标',
      completed: '目标达标',
      progress_changed: '进度变化',
    };
    return `
      <div class="growth-goal-history">
        <strong>执行历史</strong>
        ${items.length ? items.map((item) => {
          const snapshot = item.snapshot || {};
          return `<div>
            <span>${esc(fmtDate(item.created_at, true))}</span>
            <b>${esc(labels[item.event_type] || item.event_type)}</b>
            <small>${esc(snapshot.execution_state || '')}${snapshot.current_value !== undefined ? ` · ${fmtNumber(snapshot.current_value)} / ${fmtNumber(snapshot.target_value)}` : ''}</small>
          </div>`;
        }).join('') : '<p>历史正在建立中。</p>'}
      </div>`;
  }

  function renderGoalEditForm(item) {
    return `
      <form class="growth-goal-edit" data-growth-goal-edit-form="${attr(item.id)}">
        <label>目标名称<input name="title" value="${attr(item.title)}" maxlength="120" required></label>
        ${item.goal_kind !== 'metric' ? `<label>关联知识点<select name="knowledge_point_value">
          ${(G.goals?.knowledge_points || []).map((point) => `<option value="${attr(`${point.subject}::${point.knowledge_point}`)}" ${item.subject === point.subject && item.knowledge_point === point.knowledge_point ? 'selected' : ''}>${esc(point.subject)} · ${esc(point.knowledge_point)}</option>`).join('')}
        </select></label>` : ''}
        <div class="growth-form-grid">
          <label>周期<select name="period_type">
            ${[['daily', '每日'], ['weekly', '每周'], ['monthly', '每月'], ['custom', '自定义']].map(([key, label]) => `<option value="${key}" ${item.period_type === key ? 'selected' : ''}>${label}</option>`).join('')}
          </select></label>
          <label>目标值<input name="target_value" type="number" min="1" value="${Number(item.target_display ?? item.target_value)}" required></label>
        </div>
        ${item.period_type === 'custom' ? `<div class="growth-form-grid"><label>开始<input type="date" name="range_start" value="${attr(item.range_start)}"></label><label>结束<input type="date" name="range_end" value="${attr(item.range_end)}"></label></div>` : ''}
        ${item.goal_kind === 'knowledge_ability' ? `<div class="growth-form-grid"><label>最低不同题目数<input type="number" name="min_samples" min="3" value="${item.min_samples}"></label><label>正确率阈值<input type="number" name="capability_target" min="1" max="100" value="${Number(item.capability_target || item.target_display)}"></label></div>` : ''}
        <div><button type="submit" class="button-primary">保存修改</button><button type="button" class="button-text" data-growth-goal-edit-cancel>取消编辑</button></div>
      </form>`;
  }

  function renderPortfolio() {
    if (!G.portfolio) return renderLoading();
    const data = G.portfolio;
    const filter = G.portfolioFilter;
    const types = [...new Set([
      'note', 'course_note', 'experiment_report', 'analysis_result',
      ...data.items.map((item) => item.source_type),
      ...(data.candidates || []).map((item) => item.source_type),
    ])];
    const filtered = data.items;
    const canReorder = filter.preset === 'all'
      && !filter.query
      && !filter.type
      && data.total <= filtered.length;
    return `
      ${pageToolbar(
        '我的学习作品集',
        '作品集只引用原始成果，不复制文件；移除引用不会删除笔记、报告或实验数据。',
        `<div class="growth-count-badge">${data.counts.saved} 件已收藏</div>`,
      )}
      <section class="growth-panel growth-portfolio-filter">
        <form id="growth-portfolio-filter" class="growth-filter-form">
          <label class="growth-filter-search">搜索作品<input name="query" value="${attr(filter.query)}" placeholder="按标题或简介筛选"></label>
          <label>类型<select name="type">
            <option value="">全部类型</option>
            ${types.map((item) => `<option value="${item}" ${filter.type === item ? 'selected' : ''}>${portfolioTypeLabel(item)}</option>`).join('')}
          </select></label>
          <label>日期<select name="preset" data-growth-portfolio-date>
            ${[['all', '全部时间'], ['7d', '最近 7 天'], ['30d', '最近 30 天'], ['90d', '最近 90 天'], ['year', '本年度'], ['custom', '自定义']].map(([key, label]) => `<option value="${key}" ${filter.preset === key ? 'selected' : ''}>${label}</option>`).join('')}
          </select></label>
          <label class="growth-custom-date growth-portfolio-custom ${filter.preset === 'custom' ? 'is-visible' : ''}">开始<input type="date" name="start" value="${attr(filter.start)}"></label>
          <label class="growth-custom-date growth-portfolio-custom ${filter.preset === 'custom' ? 'is-visible' : ''}">结束<input type="date" name="end" value="${attr(filter.end)}"></label>
          <button type="submit" class="button-primary">筛选</button>
        </form>
      </section>
      <div class="growth-portfolio-layout">
        <section class="growth-portfolio-grid">
          ${filtered.length ? filtered.map((item, index) => renderPortfolioCard(item, index, filtered.length, canReorder)).join('') : emptyState('folder', '当前筛选下没有作品', '调整时间、类型或关键词，或从右侧加入可核验成果。')}
        </section>
        <aside class="growth-panel growth-portfolio-candidates">
          <div class="growth-section-head"><div><h2>可沉淀成果</h2><p>${data.counts.available} 个真实成果可加入</p></div></div>
          ${data.candidates.length ? data.candidates.slice(0, 20).map((item) => `
            <article>
              <span>${portfolioTypeLabel(item.source_type)}</span>
              <strong>${esc(item.source_title)}</strong>
              <p>${esc(item.description || '原始成果没有补充简介。')}</p>
              <label class="growth-candidate-task">关联学习任务
                <select data-portfolio-candidate-task>
                  <option value="">不关联任务</option>
                  ${(data.tasks || []).map((task) => `<option value="${attr(task.id)}">${esc(task.title)} · ${task.status === 'completed' ? '已完成' : '待完成'}</option>`).join('')}
                </select>
              </label>
              <button type="button" class="button-text" data-growth-portfolio-add
                data-source-module="${attr(item.source_module)}"
                data-source-id="${attr(item.source_record_id)}">加入作品集</button>
            </article>`).join('') : '<p class="empty-row">当前没有新的可加入成果。</p>'}
          <div class="growth-method-note">${esc(data.visibility_note)}</div>
        </aside>
      </div>`;
  }

  function portfolioTypeLabel(type) {
    return {
      note: '资料笔记',
      course_note: '课程笔记',
      experiment_report: '实验报告',
      analysis_result: '分析结果',
    }[type] || type;
  }

  function renderPortfolioCard(item, index = 0, total = 0, canReorder = false) {
    const editing = G.portfolioEditId === item.id;
    return `
      <article class="growth-portfolio-card ${item.is_pinned ? 'is-pinned' : ''} ${!item.source_available ? 'is-missing' : ''}"
        draggable="${canReorder ? 'true' : 'false'}" data-growth-portfolio-card="${attr(item.id)}">
        <div class="growth-portfolio-card-top">
          <span>${portfolioTypeLabel(item.source_type)}${item.is_pinned ? ' · 置顶' : ''}</span>
          <div>
            ${canReorder ? '<span class="growth-portfolio-drag" title="拖拽排序">⋮⋮</span>' : ''}
            <button type="button" class="${item.is_favorite ? 'is-active' : ''}" data-growth-portfolio-toggle="${attr(item.id)}" data-field="is_favorite" aria-label="收藏">★</button>
            <button type="button" class="${item.is_pinned ? 'is-active' : ''}" data-growth-portfolio-toggle="${attr(item.id)}" data-field="is_pinned" aria-label="置顶">↑</button>
          </div>
        </div>
        ${editing ? `
          <form class="growth-portfolio-edit" data-growth-portfolio-edit-form="${attr(item.id)}">
            <label>展示标题<input name="display_title" maxlength="160" value="${attr(item.display_title)}" required></label>
            <label>简介<textarea name="description" maxlength="800" rows="3">${esc(item.description)}</textarea></label>
            <label>关联学习任务<select name="related_task_id">
              <option value="">不关联任务</option>
              ${(G.portfolio?.tasks || []).map((task) => `<option value="${attr(task.id)}" ${item.related_task_id === task.id ? 'selected' : ''}>${esc(task.title)} · ${task.status === 'completed' ? '已完成' : '待完成'}</option>`).join('')}
            </select></label>
            <div><button type="submit" class="button-primary">保存</button><button type="button" class="button-text" data-growth-portfolio-edit-cancel>取消</button></div>
          </form>` : `
          <h3>${esc(item.display_title)}</h3>
          <p>${esc(item.description || '还没有添加简介。')}</p>`}
        <div class="growth-portfolio-meta">
          <span>成果时间 ${esc(fmtDate(item.business_created_at || item.created_at))}</span>
          <span>${item.is_private ? '仅自己可见' : '私人'}</span>
        </div>
        ${item.related_task ? `<div class="growth-portfolio-task"><span>关联任务：${esc(item.related_task.title)}</span><button type="button" class="button-text" data-growth-open-locator="${attr(item.related_task.url)}">打开任务</button></div>` : ''}
        <div class="growth-portfolio-mobile-order">
          <button type="button" data-growth-portfolio-move="${attr(item.id)}" data-direction="-1" ${!canReorder || index === 0 ? 'disabled' : ''}>↑ 上移</button>
          <button type="button" data-growth-portfolio-move="${attr(item.id)}" data-direction="1" ${!canReorder || index >= total - 1 ? 'disabled' : ''}>↓ 下移</button>
        </div>
        ${item.source_available ? `
          <div class="growth-portfolio-actions">
            <button type="button" class="button-text" data-growth-portfolio-edit="${attr(item.id)}">编辑</button>
            <a class="button-text" href="${attr(item.original_url)}" data-growth-open-locator="${attr(item.original_url)}">打开原记录</a>
            <button type="button" class="button-text is-danger" data-growth-portfolio-remove="${attr(item.id)}">移除引用</button>
          </div>` : `<div class="growth-source-state is-missing"><strong>原始成果已不存在</strong><p>保留历史条目，但无法再从作品集打开原记录。</p><button type="button" class="button-text" data-growth-portfolio-remove="${attr(item.id)}">移除引用</button></div>`}
      </article>`;
  }

  function renderReports() {
    if (!G.reports) return renderLoading();
    const data = G.reports;
    const range = previousMonthRange();
    return `
      ${pageToolbar('阶段报告与成果导出', '低频、可复核的学习总结；系统统计与个人反思分开保存。')}
      <div class="growth-report-layout">
        <section class="growth-panel growth-report-generator">
          <h2>生成学习报告</h2>
          <p>报告内容由当前账号、所选时间范围内的真实学习事件确定性生成，不调用 AI 补写经历。</p>
          <form id="growth-report-form" class="growth-form">
            <label>报告类型<select name="report_type" data-growth-report-type>
              <option value="last_7_days">最近 7 天阶段回顾</option>
              <option value="last_30_days" selected>最近 30 天阶段回顾</option>
              <option value="last_90_days">最近 90 天阶段回顾</option>
              <option value="weekly">上一周学习报告</option>
              <option value="monthly">上一月学习报告</option>
              <option value="custom">自定义时间范围</option>
            </select></label>
            <div class="growth-form-grid growth-report-custom" hidden>
              <label>开始日期<input type="date" name="start" value="${range.start}"></label>
              <label>结束日期<input type="date" name="end" value="${range.end}"></label>
            </div>
            <label>报告标题（可选）<input name="title" maxlength="160" placeholder="留空则使用时间范围自动命名"></label>
            <button type="submit" class="button-primary">生成并保存报告</button>
          </form>
        </section>
        <aside class="growth-panel growth-report-guidance">
          <span class="action-kicker">证据边界</span>
          <h2>报告会区分</h2>
          <ul>
            <li>系统直接统计的真实学习数据。</li>
            <li>由练习证据推导的能力状态。</li>
            <li>你自己补充的反思内容。</li>
            <li>未发生行为不会因为“看起来完整”而被补写。</li>
          </ul>
        </aside>
      </div>
      <section class="growth-report-list">
        <div class="growth-section-head"><div><h2>历史报告</h2><p>${data.total ?? data.items.length} 份报告已保存</p></div></div>
        ${data.items.length ? data.items.map(renderReportCard).join('') : emptyState('paper', '还没有阶段报告', '生成第一份报告，把一段时间的学习证据整理下来。')}
        ${(data.items.length + (data.offset || 0)) < (data.total || data.items.length) ? `
          <button type="button" class="growth-load-more" data-growth-report-more>
            加载更早报告 · 还有 ${data.total - data.offset - data.items.length} 份
          </button>` : ''}
      </section>`;
  }

  function renderReportCard(item) {
    const editing = G.reportEditId === item.id;
    const stats = item.stats || {};
    const metrics = stats.metrics || stats;
    const changes = stats.capability_changes || [];
    const goals = stats.goals || [];
    const assessments = stats.self_assessments || [];
    const works = stats.portfolio_additions || [];
    const nextGoals = stats.next_goal_candidates || [];
    return `
      <article class="growth-report-card">
        <div class="growth-report-card-head">
          <div><span>${esc(reportTypeLabel(item.report_type))}</span><h3>${esc(item.title)}</h3></div>
          <div class="growth-report-actions">
            ${['md', 'pdf', 'docx'].map((format) => `<button type="button" class="button-text" data-growth-report-export="${attr(item.id)}" data-format="${format}">${format.toUpperCase()}</button>`).join('')}
            <button type="button" class="button-text" data-growth-report-edit="${attr(item.id)}">编辑</button>
            <button type="button" class="button-text is-danger" data-growth-report-delete="${attr(item.id)}">删除</button>
          </div>
        </div>
        <p>${item.range_start} 至 ${item.range_end} · 生成于 ${esc(fmtDate(item.generated_at, true))} · ${item.sources.length} 条来源</p>
        <div class="growth-stage-summary">
          <div><span>有效学习日</span><strong>${fmtNumber(metrics.active_days)}</strong></div>
          <div><span>专注分钟</span><strong>${fmtNumber(metrics.focus_minutes)}</strong></div>
          <div><span>练习作答</span><strong>${fmtNumber(metrics.exercises_completed)}</strong></div>
          <div><span>能力变化知识点</span><strong>${fmtNumber(changes.length)}</strong></div>
          <div><span>目标进展</span><strong>${fmtNumber(goals.length)}</strong></div>
          <div><span>新增自评</span><strong>${fmtNumber(assessments.length)}</strong></div>
          <div><span>作品新增</span><strong>${fmtNumber(works.length)}</strong></div>
        </div>
        ${changes.length ? `<div class="growth-stage-changes">
          <strong>最近能力变化</strong>
          ${changes.slice(0, 4).map((change) => `<span>${esc(change.knowledge_point)} · ${change.current_correct_rate ?? '无'}%${change.delta === null || change.delta === undefined ? '' : `（${change.delta > 0 ? '+' : ''}${change.delta}%）`}</span>`).join('')}
        </div>` : ''}
        ${nextGoals.length ? `<div class="growth-next-goal-candidates">
          <strong>下一阶段计划</strong>
          <p>这些是依据真实证据给出的候选，只有你确认后才会创建目标。</p>
          ${nextGoals.map((candidate) => `<button type="button" class="button-text" data-growth-stage-goal
            data-subject="${attr(candidate.subject)}"
            data-point="${attr(candidate.knowledge_point)}"
            data-target="${candidate.suggested_capability_target}">为「${esc(candidate.knowledge_point)}」设定目标</button>`).join('')}
        </div>` : ''}
        ${editing ? `
          <form class="growth-report-edit" data-growth-report-edit-form="${attr(item.id)}">
            <label>标题<input name="title" maxlength="160" value="${attr(item.title)}" required></label>
            <label>报告正文（Markdown）<textarea name="markdown" rows="18">${esc(item.markdown)}</textarea></label>
            <label>个人补充反思<textarea name="user_reflection" rows="5" placeholder="这部分属于你自己填写的内容">${esc(item.user_reflection || '')}</textarea></label>
            <div><button type="submit" class="button-primary">保存修改</button><button type="button" class="button-text" data-growth-report-edit-cancel>取消</button></div>
          </form>` : `
          <details class="growth-report-preview">
            <summary>查看文章与来源</summary>
            <pre>${esc(item.markdown)}</pre>
            ${item.user_reflection ? `<div><strong>个人补充反思</strong><p>${esc(item.user_reflection)}</p></div>` : ''}
            <div class="growth-report-sources">
              <strong>来源引用</strong>
              ${item.sources.slice(0, 30).map((source) => `<span>${esc(source.title)} · ${esc(fmtDate(source.occurred_at, true))}</span>`).join('')}
            </div>
          </details>`}
      </article>`;
  }

  function renderInto() {
    const root = document.querySelector('#view-root');
    if (!root || !document.querySelector('#growth-archive')) return;
    const existing = document.querySelector('#growth-archive');
    if (!existing) {
      root.innerHTML = `<section class="view-page view-page-career">${renderShell()}</section>`;
    } else {
      const content = document.querySelector('#growth-content');
      if (content) content.innerHTML = renderContent();
      document.querySelectorAll('[data-growth-tab]').forEach((button) => {
        button.classList.toggle('is-active', button.dataset.growthTab === G.activeTab);
        button.setAttribute('aria-selected', String(button.dataset.growthTab === G.activeTab));
      });
    }
    if (G.activeTab === 'achievements') notifyNewUnlocks();
  }

  function notifyNewUnlocks() {
    for (const item of G.achievements?.new_unlocks || []) {
      if (G.notifiedUnlocks.has(item.achievement_key)) continue;
      G.notifiedUnlocks.add(item.achievement_key);
      setTimeout(() => toast(`解锁成就「${item.name}」 · +${item.xp_reward} XP`), 100);
    }
  }

  async function loadDashboard(force = false) {
    if (G.dashboard && !force) return;
    G.loading = true;
    G.error = '';
    renderInto();
    try {
      G.dashboard = await api(`/growth/dashboard?range=${encodeURIComponent(G.dashboardRange)}`);
      cacheDashboard(G.dashboard);
      G.recommendations = G.dashboard.recommendations;
    } catch (error) {
      G.error = error.message;
    } finally {
      G.loading = false;
      renderInto();
    }
  }

  async function loadMetricDetail(
    metric,
    {
      preset = G.metricFilter.preset,
      start = G.metricFilter.start,
      end = G.metricFilter.end,
      offset = 0,
      append = false,
    } = {},
  ) {
    G.loading = true;
    G.error = '';
    renderInto();
    try {
      if (preset === 'custom' && (!start || !end)) {
        throw new Error('自定义范围需要同时选择开始和结束日期');
      }
      const query = new URLSearchParams({
        preset,
        limit: '20',
        offset: String(offset),
      });
      if (start) query.set('start', start);
      if (end) query.set('end', end);
      const data = await api(`/growth/metrics/${encodeURIComponent(metric)}?${query}`);
      if (append && G.metricDetail) {
        G.metricDetail = {
          ...data,
          items: [...G.metricDetail.items, ...data.items],
        };
      } else {
        G.metricDetail = data;
      }
      G.metricFilter = { preset, start, end };
    } catch (error) {
      G.error = error.message;
    } finally {
      G.loading = false;
      renderInto();
    }
  }

  async function loadCapabilityTrend(subject = '', point = '', rangeKey = G.capabilityTrendRange) {
    G.capabilityTrendRange = rangeKey;
    const params = new URLSearchParams({ range: rangeKey });
    if (subject) params.set('subject', subject);
    if (point) params.set('point', point);
    G.capabilityTrend = await api(`/growth/capabilities/trends?${params}`);
    G.capabilitySelectedPoint = G.capabilityTrend.selected || null;
    G.capabilityTrendDay = G.capabilityTrend.series?.at(-1)?.date || '';
    renderInto();
  }

  async function fetchPortfolioData() {
    const filter = G.portfolioFilter;
    if (filter.preset === 'custom' && (!filter.start || !filter.end)) {
      throw new Error('自定义作品范围需要同时选择开始和结束日期');
    }
    const params = new URLSearchParams({
      preset: filter.preset || 'all',
      query: filter.query || '',
      source_type: filter.type || '',
      limit: '50',
      offset: '0',
    });
    if (filter.start) params.set('start', filter.start);
    if (filter.end) params.set('end', filter.end);
    return api(`/growth/portfolio?${params}`);
  }

  async function loadPortfolio() {
    G.loading = true;
    G.error = '';
    renderInto();
    try {
      G.portfolio = await fetchPortfolioData();
      G.loadedTabs.add('portfolio');
    } catch (error) {
      G.error = error.message;
    } finally {
      G.loading = false;
      renderInto();
    }
  }

  async function loadMoreReports() {
    const data = G.reports;
    if (!data) return;
    try {
      const page = await api(`/growth/reports?limit=20&offset=${data.items.length + (data.offset || 0)}`);
      G.reports = {
        ...page,
        items: [...data.items, ...page.items],
      };
      renderInto();
    } catch (error) {
      toast(error.message);
    }
  }

  async function loadTab(tab, force = false) {
    if (!force && G.loadedTabs.has(tab)) return;
    G.loading = true;
    G.error = '';
    renderInto();
    try {
      if (tab === 'overview') {
        G.dashboard = await api(`/growth/dashboard?range=${encodeURIComponent(G.dashboardRange)}`);
        cacheDashboard(G.dashboard);
        G.recommendations = G.dashboard.recommendations;
      } else if (tab === 'footprint') {
        G.events = await api(`/growth/events?preset=${G.eventFilters.preset}&event_types=${encodeURIComponent(G.eventFilters.type)}&query=${encodeURIComponent(G.eventFilters.query)}&limit=20&offset=0${G.eventFilters.preset === 'custom' ? `&start=${G.eventFilters.start}&end=${G.eventFilters.end}` : ''}`);
      } else if (tab === 'capability') {
        const [capabilitiesData, trend] = await Promise.all([
          api('/growth/capabilities'),
          api(`/growth/capabilities/trends?range=${G.capabilityTrendRange}`),
        ]);
        G.capabilities = capabilitiesData;
        G.capabilityTrend = trend;
        G.capabilitySelectedPoint = trend.selected || null;
        G.capabilityTrendDay = trend.series?.at(-1)?.date || '';
      } else if (tab === 'achievements') {
        G.achievements = await api('/growth/achievements');
      } else if (tab === 'goals') {
        G.goals = await api('/growth/goals');
      } else if (tab === 'portfolio') {
        G.portfolio = await fetchPortfolioData();
      } else if (tab === 'reports') {
        G.reports = await api('/growth/reports');
      }
      G.loadedTabs.add(tab);
    } catch (error) {
      G.error = error.message;
    } finally {
      G.loading = false;
      renderInto();
      notifyNewUnlocks();
    }
  }

  async function switchTab(tab) {
    if (!TABS.some(([key]) => key === tab)) return;
    G.activeTab = tab;
    G.error = '';
    localStorage.setItem('studyforge-growth-tab', tab);
    renderInto();
    await loadTab(tab);
  }

  async function refreshFootprint(offset = 0, append = false) {
    const f = G.eventFilters;
    if (f.preset === 'custom' && (!f.start || !f.end)) {
      toast('自定义范围需要同时选择开始和结束日期');
      return;
    }
    G.loading = true;
    renderInto();
    try {
      const result = await api(`/growth/events?preset=${f.preset}&event_types=${encodeURIComponent(f.type)}&query=${encodeURIComponent(f.query)}&limit=20&offset=${offset}${f.preset === 'custom' ? `&start=${f.start}&end=${f.end}` : ''}`);
      if (append && G.events) {
        G.events.items = [...G.events.items, ...result.items];
        G.events.total = result.total;
      } else {
        G.events = result;
      }
      G.loadedTabs.add('footprint');
    } catch (error) {
      G.error = error.message;
    } finally {
      G.loading = false;
      renderInto();
    }
  }

  async function showEvent(eventId) {
    try {
      G.eventDetail = await api(`/growth/events/${encodeURIComponent(eventId)}`);
      renderInto();
    } catch (error) {
      toast(error.message);
    }
  }

  async function selectDay(day) {
    G.selectedDate = day;
    G.calendarEvents = await api(`/growth/events?preset=custom&start=${day}&end=${day}&limit=100`);
    renderInto();
  }

  async function updateDashboardRange(rangeKey) {
    G.dashboardRange = rangeKey;
    await loadDashboard(true);
  }

  async function refreshRecommendations() {
    try {
      G.recommendations = await api('/growth/recommendations?limit=6');
      if (G.dashboard) G.dashboard.recommendations = G.recommendations;
      renderInto();
      toast('已根据当前真实证据重新计算学习建议。');
    } catch (error) {
      toast(error.message);
    }
  }

  async function updateRecommendationState(recommendationId, status) {
    try {
      await api(`/growth/recommendations/${encodeURIComponent(recommendationId)}`, {
        method: 'PATCH',
        body: { status },
      });
      await refreshRecommendations();
    } catch (error) {
      toast(error.message);
    }
  }

  async function acceptRecommendation(recommendationId) {
    try {
      const action = await api(
        `/growth/recommendations/${encodeURIComponent(recommendationId)}/action`,
        { method: 'POST' },
      );
      G.recommendations = await api('/growth/recommendations?limit=6');
      if (G.dashboard) G.dashboard.recommendations = G.recommendations;
      toast('学习行动已开始。只有产生新的真实学习证据后才会自动完成。');
      renderInto();
      if (action.target_url) window.StudyForgeNavigate?.(action.target_url);
    } catch (error) {
      toast(error.message);
    }
  }

  async function selfReportAction(actionId) {
    const note = window.prompt('如果你已经自行完成，可以记录说明。该自述不会生成系统能力证据。');
    if (!note?.trim()) return;
    try {
      await api(`/growth/actions/${encodeURIComponent(actionId)}/self-report`, {
        method: 'POST',
        body: { note: note.trim() },
      });
      G.recommendations = await api('/growth/recommendations?limit=6');
      if (G.dashboard) G.dashboard.recommendations = G.recommendations;
      toast('自述已单独保存，系统掌握度没有被修改。');
      renderInto();
    } catch (error) {
      toast(error.message);
    }
  }

  async function createGoal(form) {
    const payload = Object.fromEntries(new FormData(form));
    if (payload.goal_kind === 'metric') {
      delete payload.subject;
      delete payload.knowledge_point;
      delete payload.knowledge_point_value;
      delete payload.knowledge_metric;
      delete payload.min_samples;
      delete payload.capability_target;
    } else {
      const [subject, ...parts] = String(payload.knowledge_point_value || '').split('::');
      payload.subject = subject;
      payload.knowledge_point = parts.join('::');
      delete payload.knowledge_point_value;
      if (payload.goal_kind === 'knowledge_ability') {
        payload.metric = 'knowledge_accuracy';
        payload.capability_target = Number(payload.capability_target || 80);
        payload.target_value = Math.round(payload.capability_target);
        payload.min_samples = Number(payload.min_samples || 3);
      } else {
        payload.metric = payload.knowledge_metric || 'knowledge_practice_count';
        delete payload.min_samples;
        delete payload.capability_target;
      }
      delete payload.knowledge_metric;
    }
    payload.target_value = Number(payload.target_value);
    try {
      await api('/growth/goals', { method: 'POST', body: payload });
      toast('成长目标已创建，进度会自动计算。');
      G.loadedTabs.delete('goals');
      G.loadedTabs.delete('overview');
      await loadTab('goals', true);
    } catch (error) {
      toast(error.message);
    }
  }

  async function deleteGoal(goalId) {
    if (!window.confirm('删除这个目标？历史学习记录和已获得的经验值不会随之删除。')) return;
    try {
      await api(`/growth/goals/${encodeURIComponent(goalId)}`, { method: 'DELETE' });
      toast('目标已删除。');
      await loadTab('goals', true);
    } catch (error) {
      toast(error.message);
    }
  }

  async function updateGoal(goalId, values) {
    try {
      await api(`/growth/goals/${encodeURIComponent(goalId)}`, {
        method: 'PATCH',
        body: values,
      });
      G.goalEditId = '';
      toast('目标已更新。');
      await loadTab('goals', true);
    } catch (error) {
      toast(error.message);
    }
  }

  async function cancelGoal(goalId) {
    if (!window.confirm('取消这个目标？历史记录会保留，但不再跟踪进度。')) return;
    await updateGoal(goalId, { status: 'archived' });
  }

  async function showGoalHistory(goalId) {
    if (G.goalHistoryId === goalId) {
      G.goalHistoryId = '';
      renderInto();
      return;
    }
    G.goalHistoryId = goalId;
    renderInto();
    try {
      G.goalHistory[goalId] = await api(`/growth/goals/${encodeURIComponent(goalId)}/history`);
    } catch (error) {
      toast(error.message);
    }
    renderInto();
  }

  async function addPortfolio(module, recordId, relatedTaskId = '') {
    try {
      await api('/growth/portfolio', {
        method: 'POST',
        body: {
          source_module: module,
          source_record_id: recordId,
          related_task_id: relatedTaskId,
        },
      });
      toast('已加入作品集。原始成果未被复制或移动。');
      await loadTab('portfolio', true);
    } catch (error) {
      toast(error.message);
    }
  }

  async function togglePortfolio(itemId, field) {
    const item = G.portfolio?.items.find((entry) => entry.id === itemId);
    if (!item) return;
    try {
      await api(`/growth/portfolio/${encodeURIComponent(itemId)}`, {
        method: 'PATCH',
        body: { [field]: !item[field] },
      });
      await loadTab('portfolio', true);
    } catch (error) {
      toast(error.message);
    }
  }

  async function removePortfolio(itemId) {
    if (!window.confirm('从作品集移除这条引用？原始笔记、报告或实验数据不会被删除。')) return;
    try {
      await api(`/growth/portfolio/${encodeURIComponent(itemId)}`, { method: 'DELETE' });
      toast('已移除作品集引用，原始成果仍保留。');
      await loadTab('portfolio', true);
    } catch (error) {
      toast(error.message);
    }
  }

  async function persistPortfolioOrder(itemIds) {
    try {
      await api('/growth/portfolio/reorder', {
        method: 'POST',
        body: { item_ids: itemIds },
      });
      toast('作品顺序已保存。');
      await loadTab('portfolio', true);
    } catch (error) {
      toast(error.message);
      await loadTab('portfolio', true);
    }
  }

  async function movePortfolio(itemId, direction) {
    const ids = (G.portfolio?.items || []).map((item) => item.id);
    const index = ids.indexOf(itemId);
    const nextIndex = index + Number(direction);
    if (index < 0 || nextIndex < 0 || nextIndex >= ids.length) return;
    [ids[index], ids[nextIndex]] = [ids[nextIndex], ids[index]];
    await persistPortfolioOrder(ids);
  }

  async function createReport(form) {
    const payload = Object.fromEntries(new FormData(form));
    try {
      await api('/growth/reports/generate', { method: 'POST', body: payload });
      toast('阶段报告已根据真实学习记录生成。');
      await loadTab('reports', true);
    } catch (error) {
      toast(error.message);
    }
  }

  async function exportReport(reportId, format) {
    try {
      const result = await api(`/growth/reports/${encodeURIComponent(reportId)}/export`, {
        method: 'POST',
        body: { format },
      });
      const bytes = Uint8Array.from(atob(result.content_base64), (char) => char.charCodeAt(0));
      const blob = new Blob([bytes], { type: result.media_type });
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.download = result.filename;
      anchor.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      toast(`已导出 ${result.filename}`);
    } catch (error) {
      toast(error.message);
    }
  }

  function handleClick(event) {
    if (!event.target.closest('#growth-archive')) return;
    const tab = event.target.closest('[data-growth-tab]');
    if (tab) {
      switchTab(tab.dataset.growthTab);
      return;
    }
    if (event.target.closest('[data-growth-retry]')) {
      loadTab(G.activeTab, true);
      return;
    }
    if (event.target.closest('[data-growth-refresh-recommendations]')) {
      refreshRecommendations();
      return;
    }
    const acceptRecommendationButton = event.target.closest('[data-growth-recommendation-accept]');
    if (acceptRecommendationButton) {
      acceptRecommendation(acceptRecommendationButton.dataset.growthRecommendationAccept);
      return;
    }
    const recommendationState = event.target.closest('[data-growth-recommendation-state]');
    if (recommendationState) {
      updateRecommendationState(
        recommendationState.dataset.growthRecommendationState,
        recommendationState.dataset.state,
      );
      return;
    }
    const selfReport = event.target.closest('[data-growth-action-self-report]');
    if (selfReport) {
      selfReportAction(selfReport.dataset.growthActionSelfReport);
      return;
    }
    const range = event.target.closest('[data-growth-range]');
    if (range) {
      updateDashboardRange(range.dataset.growthRange);
      return;
    }
    const trend = event.target.closest('[data-growth-trend-metric]');
    if (trend) {
      G.trendMetric = trend.dataset.growthTrendMetric;
      renderInto();
      return;
    }
    const year = event.target.closest('[data-growth-year]');
    if (year) {
      G.calendarYear = Number(year.dataset.growthYear);
      G.selectedDate = '';
      G.calendar = null;
      api(`/growth/calendar?year=${G.calendarYear}`).then((data) => {
        G.calendar = data;
        renderInto();
      }).catch((error) => toast(error.message));
      return;
    }
    const day = event.target.closest('[data-growth-day]');
    if (day) {
      selectDay(day.dataset.growthDay).catch((error) => toast(error.message));
      return;
    }
    if (event.target.closest('[data-growth-close-day]')) {
      G.selectedDate = '';
      G.calendarEvents = null;
      renderInto();
      return;
    }
    const activity = event.target.closest('[data-growth-event]');
    if (activity) {
      showEvent(activity.dataset.growthEvent);
      return;
    }
    if (event.target.closest('[data-growth-close-detail]')) {
      G.eventDetail = null;
      renderInto();
      return;
    }
    if (event.target.closest('[data-growth-load-more]')) {
      refreshFootprint(G.events?.items?.length || 0, true);
      return;
    }
    const metricCard = event.target.closest('[data-growth-metric]');
    if (metricCard) {
      G.metricFilter = { preset: 'all', start: '', end: '' };
      loadMetricDetail(metricCard.dataset.growthMetric, {
        preset: 'all',
        start: '',
        end: '',
      });
      return;
    }
    if (event.target.closest('[data-growth-metric-back]')) {
      G.metricDetail = null;
      renderInto();
      return;
    }
    if (event.target.closest('[data-growth-metric-more]')) {
      const data = G.metricDetail;
      loadMetricDetail(data.metric, {
        preset: G.metricFilter.preset,
        start: G.metricFilter.start,
        end: G.metricFilter.end,
        offset: data.offset + data.limit,
        append: true,
      });
      return;
    }
    const capabilityTrend = event.target.closest('[data-growth-capability-trend]');
    if (capabilityTrend) {
      loadCapabilityTrend(
        capabilityTrend.dataset.subject,
        capabilityTrend.dataset.point,
        G.capabilityTrendRange,
      ).catch((error) => toast(error.message));
      requestAnimationFrame(() => {
        document.querySelector('#growth-cap-trend')?.scrollIntoView({
          behavior: 'smooth',
          block: 'start',
        });
      });
      return;
    }
    const capabilityRange = event.target.closest('[data-growth-capability-range]');
    if (capabilityRange) {
      const selected = G.capabilitySelectedPoint;
      loadCapabilityTrend(
        selected?.subject || '',
        selected?.knowledge_point || '',
        capabilityRange.dataset.growthCapabilityRange,
      ).catch((error) => toast(error.message));
      return;
    }
    const capabilityDay = event.target.closest('[data-growth-capability-day]');
    if (capabilityDay) {
      G.capabilityTrendDay = capabilityDay.dataset.growthCapabilityDay;
      renderInto();
      return;
    }
    const selfEdit = event.target.closest('[data-growth-self-edit]');
    if (selfEdit) {
      G.selfEditingPoint = `${selfEdit.dataset.subject}::${selfEdit.dataset.point}`;
      renderInto();
      return;
    }
    if (event.target.closest('[data-growth-self-cancel]')) {
      G.selfEditingPoint = '';
      renderInto();
      return;
    }
    const point = event.target.closest('[data-growth-toggle-point]');
    if (point) {
      const evidence = point.closest('.growth-point-card')?.querySelector('.growth-point-evidence');
      if (evidence) evidence.hidden = !evidence.hidden;
      return;
    }
    const suggestion = event.target.closest('[data-growth-use-suggestion]');
    if (suggestion) {
      switchTab('goals').then(() => {
        const form = document.querySelector('#growth-goal-form');
        if (!form) return;
        form.elements.title.value = suggestion.dataset.suggestionTitle;
        form.elements.metric.value = suggestion.dataset.suggestionMetric;
        form.elements.target_value.value = suggestion.dataset.suggestionTarget;
        form.elements.period_type.value = 'weekly';
        form.scrollIntoView({ behavior: 'smooth', block: 'center' });
      });
      return;
    }
    const goalDelete = event.target.closest('[data-growth-goal-delete]');
    if (goalDelete) {
      deleteGoal(goalDelete.dataset.growthGoalDelete);
      return;
    }
    const goalEdit = event.target.closest('[data-growth-goal-edit]');
    if (goalEdit) {
      G.goalEditId = goalEdit.dataset.growthGoalEdit;
      renderInto();
      return;
    }
    if (event.target.closest('[data-growth-goal-edit-cancel]')) {
      G.goalEditId = '';
      renderInto();
      return;
    }
    const goalCancel = event.target.closest('[data-growth-goal-cancel]');
    if (goalCancel) {
      cancelGoal(goalCancel.dataset.growthGoalCancel);
      return;
    }
    const goalPause = event.target.closest('[data-growth-goal-pause]');
    if (goalPause) {
      updateGoal(goalPause.dataset.growthGoalPause, { status: 'paused' });
      return;
    }
    const goalResume = event.target.closest('[data-growth-goal-resume]');
    if (goalResume) {
      updateGoal(goalResume.dataset.growthGoalResume, { status: 'active' });
      return;
    }
    const goalHistory = event.target.closest('[data-growth-goal-history]');
    if (goalHistory) {
      showGoalHistory(goalHistory.dataset.growthGoalHistory);
      return;
    }
    const stageGoal = event.target.closest('[data-growth-stage-goal]');
    if (stageGoal) {
      switchTab('goals').then(() => {
        const form = document.querySelector('#growth-goal-form');
        if (!form) return;
        form.elements.goal_kind.value = 'knowledge_ability';
        form.elements.goal_kind.dispatchEvent(new Event('change', { bubbles: true }));
        form.elements.title.value = `提高「${stageGoal.dataset.point}」的稳定表现`;
        form.elements.knowledge_point_value.value = `${stageGoal.dataset.subject}::${stageGoal.dataset.point}`;
        form.elements.period_type.value = 'custom';
        form.elements.period_type.dispatchEvent(new Event('change', { bubbles: true }));
        form.elements.min_samples.value = '3';
        form.elements.capability_target.value = stageGoal.dataset.target || '85';
        form.scrollIntoView({ behavior: 'smooth', block: 'center' });
      });
      return;
    }
    const add = event.target.closest('[data-growth-portfolio-add]');
    if (add) {
      const taskSelect = add.closest('article')?.querySelector('[data-portfolio-candidate-task]');
      addPortfolio(
        add.dataset.sourceModule,
        add.dataset.sourceId,
        taskSelect?.value || '',
      );
      return;
    }
    const favorite = event.target.closest('[data-growth-portfolio-toggle]');
    if (favorite) {
      togglePortfolio(favorite.dataset.growthPortfolioToggle, favorite.dataset.field);
      return;
    }
    const edit = event.target.closest('[data-growth-portfolio-edit]');
    if (edit) {
      G.portfolioEditId = edit.dataset.growthPortfolioEdit;
      renderInto();
      return;
    }
    if (event.target.closest('[data-growth-portfolio-edit-cancel]')) {
      G.portfolioEditId = '';
      renderInto();
      return;
    }
    const remove = event.target.closest('[data-growth-portfolio-remove]');
    if (remove) {
      removePortfolio(remove.dataset.growthPortfolioRemove);
      return;
    }
    const move = event.target.closest('[data-growth-portfolio-move]');
    if (move) {
      movePortfolio(move.dataset.growthPortfolioMove, move.dataset.direction);
      return;
    }
    const reportExport = event.target.closest('[data-growth-report-export]');
    if (reportExport) {
      exportReport(reportExport.dataset.growthReportExport, reportExport.dataset.format);
      return;
    }
    if (event.target.closest('[data-growth-report-more]')) {
      loadMoreReports();
      return;
    }
    const reportEdit = event.target.closest('[data-growth-report-edit]');
    if (reportEdit) {
      G.reportEditId = reportEdit.dataset.growthReportEdit;
      renderInto();
      return;
    }
    if (event.target.closest('[data-growth-report-edit-cancel]')) {
      G.reportEditId = '';
      renderInto();
      return;
    }
    const reportDelete = event.target.closest('[data-growth-report-delete]');
    if (reportDelete) {
      if (!window.confirm('删除这份报告？原始学习记录不会受影响。')) return;
      api(`/growth/reports/${encodeURIComponent(reportDelete.dataset.growthReportDelete)}`, { method: 'DELETE' })
        .then(() => loadTab('reports', true))
        .catch((error) => toast(error.message));
      return;
    }
    const locator = event.target.closest('[data-growth-open-locator]');
    if (locator) {
      event.preventDefault();
      window.StudyForgeNavigate?.(locator.dataset.growthOpenLocator);
      return;
    }
  }

  function handleSubmit(event) {
    if (!event.target.closest('#growth-archive')) return;
    if (event.target.id === 'growth-event-filter') {
      event.preventDefault();
      const values = Object.fromEntries(new FormData(event.target));
      G.eventFilters = {
        preset: values.preset,
        type: values.type,
        query: values.query.trim(),
        start: values.start,
        end: values.end,
      };
      refreshFootprint();
      return;
    }
    if (event.target.id === 'growth-metric-filter') {
      event.preventDefault();
      const values = Object.fromEntries(new FormData(event.target));
      loadMetricDetail(G.metricDetail.metric, {
        preset: values.preset,
        start: values.start,
        end: values.end,
      });
      return;
    }
    if (event.target.id === 'growth-goal-form') {
      event.preventDefault();
      createGoal(event.target);
      return;
    }
    if (event.target.matches('[data-growth-goal-edit-form]')) {
      event.preventDefault();
      const values = Object.fromEntries(new FormData(event.target));
      const goalId = event.target.dataset.growthGoalEditForm;
      const goal = G.goals?.items?.find((item) => item.id === goalId);
      values.target_value = Number(values.target_value);
      if (values.knowledge_point_value) {
        const [subject, ...parts] = values.knowledge_point_value.split('::');
        values.subject = subject;
        values.knowledge_point = parts.join('::');
        delete values.knowledge_point_value;
      }
      if (goal?.goal_kind === 'knowledge_ability') {
        values.capability_target = Number(values.capability_target || values.target_value);
        values.target_value = Math.round(values.capability_target);
        values.min_samples = Number(values.min_samples || 3);
      }
      updateGoal(goalId, values);
      return;
    }
    if (event.target.matches('[data-growth-self-form]')) {
      event.preventDefault();
      const values = Object.fromEntries(new FormData(event.target));
      api('/growth/self-assessments', {
        method: 'POST',
        body: {
          subject: event.target.dataset.subject,
          knowledge_point: event.target.dataset.point,
          assessment: values.assessment,
          note: values.note || '',
        },
      })
        .then(() => {
          G.selfEditingPoint = '';
          toast('自评已保存到独立历史，不会覆盖系统评估。');
          return loadTab('capability', true);
        })
        .catch((error) => toast(error.message));
      return;
    }
    if (event.target.id === 'growth-portfolio-filter') {
      event.preventDefault();
      const values = Object.fromEntries(new FormData(event.target));
      G.portfolioFilter = {
        query: values.query.trim(),
        type: values.type,
        preset: values.preset,
        start: values.start,
        end: values.end,
      };
      loadPortfolio().catch((error) => toast(error.message));
      return;
    }
    if (event.target.matches('[data-growth-portfolio-edit-form]')) {
      event.preventDefault();
      const itemId = event.target.dataset.growthPortfolioEditForm;
      const values = Object.fromEntries(new FormData(event.target));
      api(`/growth/portfolio/${encodeURIComponent(itemId)}`, { method: 'PATCH', body: values })
        .then(() => {
          G.portfolioEditId = '';
          toast('作品信息已保存。');
          return loadTab('portfolio', true);
        })
        .catch((error) => toast(error.message));
      return;
    }
    if (event.target.id === 'growth-report-form') {
      event.preventDefault();
      createReport(event.target);
      return;
    }
    if (event.target.matches('[data-growth-report-edit-form]')) {
      event.preventDefault();
      const reportId = event.target.dataset.growthReportEditForm;
      const values = Object.fromEntries(new FormData(event.target));
      api(`/growth/reports/${encodeURIComponent(reportId)}`, { method: 'PATCH', body: values })
        .then(() => {
          G.reportEditId = '';
          toast('报告修改已保存。');
          return loadTab('reports', true);
        })
        .catch((error) => toast(error.message));
    }
  }

  function handleChange(event) {
    if (!event.target.closest('#growth-archive')) return;
    if (
      event.target.matches('#growth-event-filter select[name="preset"]')
      || event.target.matches('#growth-metric-filter select[name="preset"]')
    ) {
      const customDates = event.target.closest('form')?.querySelectorAll('.growth-custom-date');
      customDates?.forEach((label) => {
        label.classList.toggle('is-visible', event.target.value === 'custom');
      });
      return;
    }
    if (event.target.matches('[data-growth-goal-kind]')) {
      syncGoalKindFields(event.target.closest('form'));
      return;
    }
    if (event.target.matches('[data-growth-goal-period]')) {
      const custom = event.target.closest('form')?.querySelector('.growth-goal-custom');
      if (custom) custom.hidden = event.target.value !== 'custom';
      return;
    }
    if (event.target.matches('[data-growth-capability-point-select]')) {
      const [subject, ...parts] = event.target.value.split('::');
      loadCapabilityTrend(
        subject,
        parts.join('::'),
        G.capabilityTrendRange,
      ).catch((error) => toast(error.message));
      return;
    }
    if (event.target.matches('[data-growth-portfolio-date]')) {
      const form = event.target.closest('form');
      const custom = form?.querySelector('.growth-portfolio-custom');
      if (custom) custom.hidden = event.target.value !== 'custom';
      return;
    }
    if (event.target.matches('[data-growth-report-type]')) {
      const custom = event.target.closest('form')?.querySelector('.growth-report-custom');
      if (custom) custom.hidden = event.target.value !== 'custom';
    }
  }

  function syncGoalKindFields(form) {
    if (!form) return;
    const kind = form.elements.goal_kind?.value || 'metric';
    const knowledge = form.querySelector('.growth-goal-knowledge');
    const generalMetric = form.querySelector('[data-growth-general-metric]');
    const knowledgeMetric = form.querySelector('[data-growth-knowledge-metric]');
    const abilityCriteria = form.querySelector('[data-growth-ability-criteria]');
    const targetLabel = form.elements.target_value?.closest('label');
    const knowledgeEnabled = kind !== 'metric';
    if (knowledge) knowledge.hidden = !knowledgeEnabled;
    if (generalMetric) {
      generalMetric.hidden = kind !== 'metric';
      if (generalMetric.querySelector('select')) {
        generalMetric.querySelector('select').disabled = kind !== 'metric';
      }
    }
    if (knowledgeMetric) {
      knowledgeMetric.hidden = kind !== 'knowledge_process';
      if (knowledgeMetric.querySelector('select')) {
        knowledgeMetric.querySelector('select').disabled = kind !== 'knowledge_process';
      }
    }
    if (abilityCriteria) abilityCriteria.hidden = kind !== 'knowledge_ability';
    if (form.elements.knowledge_point_value) {
      form.elements.knowledge_point_value.disabled = !knowledgeEnabled;
      form.elements.knowledge_point_value.required = knowledgeEnabled;
    }
    if (targetLabel) {
      targetLabel.hidden = kind === 'knowledge_ability';
      if (form.elements.target_value) {
        form.elements.target_value.disabled = kind === 'knowledge_ability';
      }
    }
  }

  document.addEventListener('click', handleClick);
  document.addEventListener('submit', handleSubmit);
  document.addEventListener('change', handleChange);
  let draggedPortfolioId = '';
  document.addEventListener('dragstart', (event) => {
    const card = event.target.closest('[data-growth-portfolio-card][draggable="true"]');
    if (!card) return;
    draggedPortfolioId = card.dataset.growthPortfolioCard;
    card.classList.add('is-dragging');
    event.dataTransfer.effectAllowed = 'move';
    event.dataTransfer.setData('text/plain', draggedPortfolioId);
  });
  document.addEventListener('dragover', (event) => {
    const card = event.target.closest('[data-growth-portfolio-card][draggable="true"]');
    if (!card || !draggedPortfolioId) return;
    event.preventDefault();
    card.classList.add('is-drag-over');
  });
  document.addEventListener('dragleave', (event) => {
    event.target.closest('[data-growth-portfolio-card]')?.classList.remove('is-drag-over');
  });
  document.addEventListener('drop', (event) => {
    const card = event.target.closest('[data-growth-portfolio-card][draggable="true"]');
    if (!card || !draggedPortfolioId) return;
    event.preventDefault();
    const targetId = card.dataset.growthPortfolioCard;
    const ids = (G.portfolio?.items || []).map((item) => item.id);
    const from = ids.indexOf(draggedPortfolioId);
    const to = ids.indexOf(targetId);
    if (from >= 0 && to >= 0 && from !== to) {
      ids.splice(to, 0, ids.splice(from, 1)[0]);
      persistPortfolioOrder(ids);
    }
    draggedPortfolioId = '';
  });
  document.addEventListener('dragend', () => {
    draggedPortfolioId = '';
    document.querySelectorAll('.growth-portfolio-card').forEach((card) => {
      card.classList.remove('is-dragging', 'is-drag-over');
    });
  });
  document.addEventListener('keydown', (event) => {
    if (event.key !== 'Escape') return;
    if (G.eventDetail) {
      G.eventDetail = null;
      renderInto();
    }
  });

  window.GrowthArchive = {
    render() {
      setTimeout(() => {
        if (!G.dashboard && !G.loading) loadDashboard();
      }, 0);
      if (G.dashboard && !G.loadedTabs.has(G.activeTab) && G.activeTab !== 'overview') {
        setTimeout(() => loadTab(G.activeTab), 0);
      }
      return renderShell();
    },
    async refresh() {
      G.loadedTabs.clear();
      await loadDashboard(true);
      if (G.activeTab !== 'overview') await loadTab(G.activeTab, true);
    },
    state: G,
  };
})();
