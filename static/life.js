(function () {
  'use strict';

  const API_ROOT = '/api/v1/life';
  const SECTION_KEY = 'studyforge-life-section';
  const SECTION_META = {
    home: {
      label: '生活总览',
      eyebrow: 'LIFE WORKSPACE',
      title: '把每一天，放进同一条生活时间线。',
      description: '打卡、运动、收支、心情、热点和追剧各自记录，再由总览显示真实发生的今天。',
    },
    checkin: {
      label: '月度打卡',
      eyebrow: 'MONTHLY CHECK-IN',
      title: '看见这个月真正坚持了什么。',
      description: '为每个习惯保留整月格子，支持补签与连续天数统计。',
    },
    fitness: {
      label: '每日锻炼',
      eyebrow: 'DAILY FITNESS',
      title: '每天给身体留一段可回看的时间。',
      description: '记录运动类型、时长和强度，按真实记录汇总近 30 天活动。',
    },
    finance: {
      label: '记账本',
      eyebrow: 'PERSONAL FINANCE',
      title: '日常收支有去处，也有来路。',
      description: '记录每一笔收入与支出，设置月预算，并查看分类构成。',
    },
    mood: {
      label: '心情日记',
      eyebrow: 'MOOD JOURNAL',
      title: '让每天的情绪留下一个可复盘的刻度。',
      description: '同一天可以反复修改，心情、能量、睡眠和日记集中保存在这里。',
    },
    trends: {
      label: '今日热点',
      eyebrow: 'TODAY’S BUZZ',
      title: '先知道今天大家在聊什么。',
      description: '聚合公开 RSS 的最新标题，保留来源、时间和原文链接，并可收藏稍后查看。',
    },
    news: {
      label: '新闻热点',
      eyebrow: 'NEWS RADAR',
      title: '把新闻读完，而不是只被标题推着走。',
      description: '多个公开 RSS 来源统一排序，单独列出抓取状态，不使用虚构新闻填充。',
    },
    shows: {
      label: '追剧分享',
      eyebrow: 'WATCH & SHARE',
      title: '记录正在追的剧，也记录为什么值得分享。',
      description: '维护观看状态、季集进度、评分和短评，并生成可复制的推荐文本。',
    },
  };

  const state = {
    initialized: false,
    section: 'home',
    checkinMonth: localMonth(new Date()),
    financeMonth: localMonth(new Date()),
    loading: false,
    busy: false,
    error: '',
    cache: new Map(),
  };

  function $(selector, root = document) {
    return root.querySelector(selector);
  }

  function $$(selector, root = document) {
    return Array.from(root.querySelectorAll(selector));
  }

  function escapeHtml(value) {
    return String(value ?? '')
      .replaceAll('&', '&amp;')
      .replaceAll('<', '&lt;')
      .replaceAll('>', '&gt;')
      .replaceAll('"', '&quot;')
      .replaceAll("'", '&#039;');
  }

  function icon(name) {
    return `<svg aria-hidden="true"><use href="#icon-${name}"></use></svg>`;
  }

  function localDate(value = new Date()) {
    const year = value.getFullYear();
    const month = String(value.getMonth() + 1).padStart(2, '0');
    const day = String(value.getDate()).padStart(2, '0');
    return `${year}-${month}-${day}`;
  }

  function localMonth(value = new Date()) {
    return localDate(value).slice(0, 7);
  }

  function shiftMonth(value, amount) {
    const [year, month] = value.split('-').map(Number);
    const next = new Date(year, month - 1 + amount, 1);
    return localMonth(next);
  }

  function monthLabel(value) {
    const [year, month] = value.split('-').map(Number);
    return `${year} 年 ${month} 月`;
  }

  function formatDate(value) {
    if (!value) return '—';
    const date = new Date(`${value.slice(0, 10)}T00:00:00`);
    if (Number.isNaN(date.getTime())) return value;
    return date.toLocaleDateString('zh-CN', { month: 'short', day: 'numeric' });
  }

  function formatDateTime(value) {
    if (!value) return '—';
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return String(value).slice(0, 16);
    return date.toLocaleString('zh-CN', {
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
    });
  }

  function money(value) {
    return `¥${Number(value || 0).toFixed(2)}`;
  }

  function sectionFromLocation() {
    const raw = location.hash.split('?')[1] || '';
    const requested = new URLSearchParams(raw).get('section') || '';
    return SECTION_META[requested] ? requested : (localStorage.getItem(SECTION_KEY) || 'home');
  }

  function syncNav(section) {
    $$('#life-nav [data-life-section]').forEach((button) => {
      button.classList.toggle('is-active', button.dataset.lifeSection === section);
    });
  }

  async function request(path, options = {}) {
    return window.StudyForge.api(`${API_ROOT}${path}`, options);
  }

  function toast(message) {
    window.StudyForge?.toast?.(message);
  }

  function cacheKey(section = state.section) {
    if (section === 'checkin') return `${section}:${state.checkinMonth}`;
    if (section === 'finance') return `${section}:${state.financeMonth}`;
    return section;
  }

  function endpointFor(section = state.section) {
    if (section === 'home') return '/overview';
    if (section === 'checkin') return `/checkins?month=${encodeURIComponent(state.checkinMonth)}`;
    if (section === 'finance') return `/finance?month=${encodeURIComponent(state.financeMonth)}`;
    if (section === 'mood') return '/moods';
    if (section === 'shows') return '/shows';
    return `/${section}`;
  }

  function paint() {
    const root = $('#view-root');
    if (!root) return;
    root.innerHTML = `<section class="view-page view-page-life">${render()}</section>`;
    syncNav(state.section);
  }

  async function loadSection(force = false) {
    const section = state.section;
    const key = cacheKey(section);
    if (force) state.cache.delete('home');
    if (!force && state.cache.has(key)) {
      state.error = '';
      state.loading = false;
      paint();
      return;
    }
    state.loading = true;
    state.error = '';
    paint();
    try {
      const data = await request(endpointFor(section));
      if (state.section === section && cacheKey(section) === key) {
        state.cache.set(key, data);
      }
    } catch (error) {
      if (state.section === section) {
        state.error = error?.message || '生活数据加载失败';
      }
    } finally {
      if (state.section === section) {
        state.loading = false;
        paint();
      }
    }
  }

  function loadingState(label) {
    return `
      <section class="life-shell" id="life-root">
        <div class="life-loading-card">
          <span class="life-loading-dot"></span>
          <strong>正在加载${escapeHtml(label)}</strong>
          <p>只读取当前账号的真实记录。</p>
        </div>
      </section>`;
  }

  function errorState() {
    return `
      <section class="life-shell" id="life-root">
        <div class="life-loading-card is-error">
          <strong>生活数据暂时无法载入</strong>
          <p>${escapeHtml(state.error || '请稍后重试')}</p>
          <button type="button" class="life-button primary" data-life-action="retry">重新加载</button>
        </div>
      </section>`;
  }

  function hero(meta, aside = '') {
    return `
      <div class="life-module-hero compact">
        <div>
          <span class="life-eyebrow">${escapeHtml(meta.eyebrow)}</span>
          <h1>${escapeHtml(meta.title)}</h1>
          <p>${escapeHtml(meta.description)}</p>
        </div>
        ${aside}
      </div>`;
  }

  function emptyState(title, copy) {
    return `<div class="life-empty"><strong>${escapeHtml(title)}</strong><p>${escapeHtml(copy)}</p></div>`;
  }

  function moduleCard(section, iconName, description) {
    const meta = SECTION_META[section];
    const actions = {
      checkin: '去打卡',
      fitness: '记录运动',
      finance: '记一笔',
      mood: '写今天',
      trends: '看热点',
      news: '读新闻',
      shows: '管理片单',
    };
    return `
      <button type="button" class="life-module-card" data-life-section="${section}">
        <span class="life-module-icon">${icon(iconName)}</span>
        <span class="life-module-copy">
          <strong>${escapeHtml(meta.label)}</strong>
          <small>${escapeHtml(description)}</small>
        </span>
        <span class="life-module-state is-live">${escapeHtml(actions[section] || '打开')}</span>
      </button>`;
  }

  function renderHome(data) {
    const moodLabels = { 1: '低落', 2: '疲惫', 3: '平稳', 4: '不错', 5: '很好' };
    const moodText = data.mood
      ? `${moodLabels[data.mood.mood] || data.mood.mood} · 能量 ${data.mood.energy}/5`
      : '今天还没记录';
    return `
      <section class="life-shell" id="life-root" data-life-active-section="home">
        <div class="life-hero">
          <div>
            <span class="life-eyebrow">LIFE WORKSPACE</span>
            <h1>把每一天，<br>放进同一条生活时间线。</h1>
            <p>${escapeHtml(data.date)} 的真实记录：${data.today_checkins} 项打卡、${data.fitness_minutes} 分钟运动、${money(data.balance)} 本月结余。没有记录的日子保持空白。</p>
          </div>
          <div class="life-hero-mark" aria-hidden="true">${icon('heart')}</div>
        </div>

        <div class="life-dashboard-stats">
          <article><span>今日打卡</span><strong>${data.today_checkins}<small>/${data.habits}</small></strong><p>${data.today_checkins ? '今天已有完成记录' : '还没有完成打卡'}</p></article>
          <article><span>今日运动</span><strong>${data.fitness_minutes}<small>分钟</small></strong><p>${data.fitness_sessions} 次训练记录</p></article>
          <article><span>本月结余</span><strong class="${data.balance < 0 ? 'is-negative' : ''}">${money(data.balance)}</strong><p>收入 ${money(data.income)} · 支出 ${money(data.expense)}</p></article>
          <article><span>今天的心情</span><strong class="is-text">${escapeHtml(moodText)}</strong><p>心情记录仅向你展示</p></article>
          <article><span>收藏热点</span><strong>${data.saved_topics}</strong><p>来自公开资讯的稍后阅读</p></article>
          <article><span>正在追</span><strong>${data.watching_shows}</strong><p>部剧集、电影或动漫</p></article>
        </div>

        <div class="life-section-head">
          <div><h2>生活模块</h2><p>从今天最常用的事开始，少跳转，少重复录入。</p></div>
          <span class="life-honesty-badge">只显示你的真实记录</span>
        </div>
        <div class="life-module-grid">
          ${moduleCard('checkin', 'calendar', '自定义习惯、整月打卡与连续天数')}
          ${moduleCard('fitness', 'dumbbell', '运动类型、时长和强度记录')}
          ${moduleCard('finance', 'wallet', '收支流水、月预算和分类汇总')}
          ${moduleCard('mood', 'heart', '心情、能量、睡眠与日记')}
          ${moduleCard('trends', 'flame', '公开热点聚合与收藏')}
          ${moduleCard('news', 'news', '公开 RSS 新闻和来源状态')}
          ${moduleCard('shows', 'tv', '追剧进度、短评与分享文本')}
        </div>
      </section>`;
  }

  function dayGrid(habit, days, month) {
    return Array.from({ length: days }, (_, index) => {
      const day = index + 1;
      const checkinDate = `${month}-${String(day).padStart(2, '0')}`;
      const active = Boolean(habit.entries?.[checkinDate]);
      return `
        <button
          type="button"
          class="life-day-button ${active ? 'is-active' : ''} ${checkinDate === localDate() ? 'is-today' : ''}"
          data-life-action="toggle-checkin"
          data-habit-id="${escapeHtml(habit.id)}"
          data-date="${checkinDate}"
          title="${checkinDate}${active ? ' 已打卡，点击取消' : ' 点击打卡'}"
          aria-label="${checkinDate}${active ? ' 已打卡' : ' 未打卡'}"
        >${day}</button>`;
    }).join('');
  }

  function renderCheckin(data) {
    const meta = SECTION_META.checkin;
    const items = data.items || [];
    return `
      <section class="life-shell" id="life-root" data-life-active-section="checkin">
        ${hero(meta, `<span class="life-module-state large">${escapeHtml(monthLabel(data.month))}</span>`)}
        <div class="life-toolbar">
          <div class="life-month-switch">
            <button type="button" data-life-action="shift-month" data-scope="checkin" data-amount="-1">← 上月</button>
            <strong>${escapeHtml(monthLabel(data.month))}</strong>
            <button type="button" data-life-action="shift-month" data-scope="checkin" data-amount="1">下月 →</button>
          </div>
        </div>
        <section class="life-panel">
          <div class="life-panel-head"><div><h2>新建打卡项</h2><p>例如早睡、阅读、喝水或复盘。</p></div></div>
          <form class="life-inline-form" data-life-form="habit">
            <label><span>习惯名称</span><input name="name" maxlength="60" required placeholder="例如：23:30 前睡觉"></label>
            <button type="submit" class="life-button primary">添加打卡项</button>
          </form>
        </section>
        ${items.length ? `
          <section class="life-panel">
            <div class="life-panel-head"><div><h2>${escapeHtml(monthLabel(data.month))}打卡</h2><p>点击任意日期完成或取消；历史日期也可以补签。</p></div><span>${items.reduce((sum, item) => sum + item.month_count, 0)} 次</span></div>
            <div class="life-habit-list">
              ${items.map((habit) => `
                <article class="life-habit-row">
                  <div class="life-habit-title">
                    <strong>${escapeHtml(habit.name)}</strong>
                    <span>本月 ${habit.month_count} 次 · 连续 ${habit.streak} 天</span>
                  </div>
                  <div class="life-month-grid" style="--days:${data.days}">${dayGrid(habit, data.days, data.month)}</div>
                  <button type="button" class="life-icon-button danger" data-life-action="delete-habit" data-id="${escapeHtml(habit.id)}" title="删除打卡项">×</button>
                </article>`).join('')}
            </div>
          </section>` : emptyState('还没有打卡项', '先添加一个你真正想坚持的习惯，再开始记录。')}
      </section>`;
  }

  function renderFitness(data) {
    const meta = SECTION_META.fitness;
    return `
      <section class="life-shell" id="life-root" data-life-active-section="fitness">
        ${hero(meta, '<span class="life-module-state large">近 30 天</span>')}
        <div class="life-dashboard-stats compact">
          <article><span>今日运动</span><strong>${data.today_minutes}<small>分钟</small></strong></article>
          <article><span>近 30 天</span><strong>${data.total_minutes}<small>分钟</small></strong></article>
          <article><span>训练次数</span><strong>${data.sessions}</strong></article>
          <article><span>连续运动</span><strong>${data.streak}<small>天</small></strong></article>
        </div>
        <section class="life-panel">
          <div class="life-panel-head"><div><h2>记录一次运动</h2><p>时长按分钟记录，强度用于帮助回看节奏。</p></div></div>
          <form class="life-form-grid" data-life-form="fitness">
            <label><span>日期</span><input type="date" name="occurred_on" value="${localDate()}" required></label>
            <label><span>运动项目</span><input name="activity" maxlength="60" required placeholder="跑步 / 游泳 / 力量训练"></label>
            <label><span>时长（分钟）</span><input type="number" name="minutes" min="1" max="1440" required value="30"></label>
            <label><span>强度</span><select name="intensity"><option>低</option><option selected>中</option><option>高</option></select></label>
            <label class="wide"><span>备注</span><input name="note" maxlength="1000" placeholder="配速、部位、感受或训练内容"></label>
            <div class="life-form-actions"><button type="submit" class="life-button primary">保存运动记录</button></div>
          </form>
        </section>
        <section class="life-panel">
          <div class="life-panel-head"><div><h2>最近记录</h2><p>只显示当前账号近 30 天内的数据。</p></div><span>${data.items.length} 条</span></div>
          ${data.items.length ? `<div class="life-record-list">${data.items.map((item) => `
            <article class="life-record-row">
              <div class="life-record-date">${escapeHtml(formatDate(item.occurred_on))}</div>
              <div class="life-record-main"><strong>${escapeHtml(item.activity)}</strong><span>${item.minutes} 分钟 · ${escapeHtml(item.intensity)}强度${item.note ? ` · ${escapeHtml(item.note)}` : ''}</span></div>
              <button type="button" class="life-text-button danger" data-life-action="delete-fitness" data-id="${escapeHtml(item.id)}">删除</button>
            </article>`).join('')}</div>` : emptyState('还没有运动记录', '完成一次真实运动后，再从这里留下记录。')}
        </section>
      </section>`;
  }

  function renderFinance(data) {
    const meta = SECTION_META.finance;
    const categories = data.category_totals || [];
    return `
      <section class="life-shell" id="life-root" data-life-active-section="finance">
        ${hero(meta, `<span class="life-module-state large">${escapeHtml(monthLabel(data.month))}</span>`)}
        <div class="life-toolbar">
          <div class="life-month-switch">
            <button type="button" data-life-action="shift-month" data-scope="finance" data-amount="-1">← 上月</button>
            <strong>${escapeHtml(monthLabel(data.month))}</strong>
            <button type="button" data-life-action="shift-month" data-scope="finance" data-amount="1">下月 →</button>
          </div>
          <button type="button" class="life-button secondary" data-life-action="export-finance">导出 CSV</button>
        </div>
        <div class="life-dashboard-stats compact">
          <article><span>本月收入</span><strong class="is-positive">${money(data.income)}</strong></article>
          <article><span>本月支出</span><strong>${money(data.expense)}</strong></article>
          <article><span>本月结余</span><strong class="${data.balance < 0 ? 'is-negative' : ''}">${money(data.balance)}</strong></article>
          <article><span>预算剩余</span><strong class="${Number(data.budget_remaining) < 0 ? 'is-negative' : ''}">${data.monthly_limit == null ? '未设置' : money(data.budget_remaining)}</strong><p>${data.monthly_limit == null ? '可设置月预算' : `预算 ${money(data.monthly_limit)}`}</p></article>
        </div>
        <section class="life-panel">
          <div class="life-panel-head"><div><h2>记一笔</h2><p>金额保存到分，避免浮点累计误差。</p></div></div>
          <form class="life-form-grid" data-life-form="transaction">
            <label><span>类型</span><select name="kind"><option value="expense">支出</option><option value="income">收入</option></select></label>
            <label><span>金额（元）</span><input type="number" name="amount" min="0.01" step="0.01" required placeholder="0.00"></label>
            <label><span>分类</span><input name="category" maxlength="50" required placeholder="餐饮 / 交通 / 工资"></label>
            <label><span>日期</span><input type="date" name="occurred_on" value="${localDate()}" required></label>
            <label class="wide"><span>备注</span><input name="note" maxlength="1000" placeholder="这笔钱花在了哪里"></label>
            <div class="life-form-actions"><button type="submit" class="life-button primary">保存收支</button></div>
          </form>
          <form class="life-inline-form budget-form" data-life-form="budget">
            <label><span>本月预算</span><input type="number" name="monthly_limit" min="0" step="0.01" value="${data.monthly_limit ?? ''}" placeholder="不设置可留空为 0"></label>
            <button type="submit" class="life-button secondary">更新预算</button>
          </form>
        </section>
        <div class="life-split">
          <section class="life-panel">
            <div class="life-panel-head"><div><h2>支出分类</h2><p>按本月真实支出排序。</p></div></div>
            ${categories.length ? `<div class="life-category-list">${categories.map((item) => `
              <div><span>${escapeHtml(item.category)}</span><strong>${money(item.amount)}</strong><i style="--ratio:${Math.max(4, Math.round(item.amount / Math.max(data.expense, 0.01) * 100))}%"></i></div>`).join('')}</div>` : emptyState('本月还没有支出', '记录第一笔支出后，这里会出现分类占比。')}
          </section>
          <section class="life-panel">
            <div class="life-panel-head"><div><h2>本月流水</h2><p>${data.items.length} 条记录</p></div></div>
            ${data.items.length ? `<div class="life-record-list compact">${data.items.map((item) => `
              <article class="life-record-row">
                <div class="life-record-date">${escapeHtml(formatDate(item.occurred_on))}</div>
                <div class="life-record-main"><strong>${escapeHtml(item.category)}</strong><span>${item.kind === 'income' ? '收入' : '支出'}${item.note ? ` · ${escapeHtml(item.note)}` : ''}</span></div>
                <b class="${item.kind === 'income' ? 'is-positive' : ''}">${item.kind === 'income' ? '+' : '-'}${money(item.amount)}</b>
                <button type="button" class="life-text-button danger" data-life-action="delete-transaction" data-id="${escapeHtml(item.id)}">删除</button>
              </article>`).join('')}</div>` : emptyState('本月还没有流水', '用上方表单记录第一笔真实收支。')}
          </section>
        </div>
      </section>`;
  }

  function moodFace(value) {
    return ({ 1: '低落', 2: '疲惫', 3: '平稳', 4: '不错', 5: '很好' })[value] || '未记录';
  }

  function renderMood(data) {
    const meta = SECTION_META.mood;
    const today = data.today || {};
    return `
      <section class="life-shell" id="life-root" data-life-active-section="mood">
        ${hero(meta, '<span class="life-module-state large">仅自己可见</span>')}
        <div class="life-dashboard-stats compact">
          <article><span>近 30 天平均心情</span><strong>${data.average_mood ?? '—'}<small>${data.average_mood ? '/5' : ''}</small></strong></article>
          <article><span>平均能量</span><strong>${data.average_energy ?? '—'}<small>${data.average_energy ? '/5' : ''}</small></strong></article>
          <article><span>今天</span><strong class="is-text">${today.mood ? moodFace(today.mood) : '还没记录'}</strong></article>
        </div>
        <section class="life-panel">
          <div class="life-panel-head"><div><h2>${today.mood ? '更新今天的心情' : '记录今天的心情'}</h2><p>同一天再次保存会更新原记录，不会重复累加。</p></div></div>
          <form class="life-form-grid" data-life-form="mood">
            <label><span>日期</span><input type="date" name="mood_date" value="${escapeHtml(today.mood_date || localDate())}" required></label>
            <label><span>心情</span><select name="mood">${[1,2,3,4,5].map((value) => `<option value="${value}" ${Number(today.mood || 3) === value ? 'selected' : ''}>${value} · ${moodFace(value)}</option>`).join('')}</select></label>
            <label><span>能量</span><select name="energy">${[1,2,3,4,5].map((value) => `<option value="${value}" ${Number(today.energy || 3) === value ? 'selected' : ''}>${value} / 5</option>`).join('')}</select></label>
            <label><span>睡眠（小时）</span><input type="number" name="sleep_hours" min="0" max="24" step="0.1" value="${today.sleep_hours ?? ''}" placeholder="可选"></label>
            <label class="wide"><span>心情标签</span><input name="tags" maxlength="200" value="${escapeHtml((today.tags || []).join('、'))}" placeholder="例如：充实、焦虑、被理解"></label>
            <label class="wide"><span>今天的日记</span><textarea name="note" maxlength="3000" rows="5" placeholder="发生了什么，你当时有什么感受？">${escapeHtml(today.note || '')}</textarea></label>
            <div class="life-form-actions"><button type="submit" class="life-button primary">${today.mood ? '更新今天' : '保存今天'}</button></div>
          </form>
        </section>
        <section class="life-panel">
          <div class="life-panel-head"><div><h2>最近的心情</h2><p>最近 30 天，按日期倒序。</p></div><span>${data.items.length} 天</span></div>
          ${data.items.length ? `<div class="life-mood-list">${data.items.map((item) => `
            <article class="life-mood-card">
              <div class="life-mood-score"><strong>${item.mood}</strong><span>${moodFace(item.mood)}</span></div>
              <div class="life-mood-copy">
                <header><strong>${escapeHtml(formatDate(item.mood_date))}</strong><span>能量 ${item.energy}/5${item.sleep_hours != null ? ` · 睡眠 ${item.sleep_hours}h` : ''}</span></header>
                ${item.note ? `<p>${escapeHtml(item.note)}</p>` : '<p class="muted">没有写正文。</p>'}
                ${item.tags?.length ? `<div class="life-tags">${item.tags.map((tag) => `<span>${escapeHtml(tag)}</span>`).join('')}</div>` : ''}
              </div>
            </article>`).join('')}</div>` : emptyState('还没有心情记录', '第一次记录之后，这里会形成自己的情绪时间线。')}
        </section>
      </section>`;
  }

  function sourceStatus(sources) {
    return `<div class="life-source-strip">${sources.map((source) => `
      <span class="${source.error ? 'is-error' : ''}" title="${escapeHtml(source.error || source.url)}">${escapeHtml(source.name)} · ${source.error ? '暂不可用' : `${source.count} 条`}</span>`).join('')}</div>`;
  }

  function renderTrends(data) {
    const meta = SECTION_META.trends;
    return `
      <section class="life-shell" id="life-root" data-life-active-section="trends">
        ${hero(meta, `<button type="button" class="life-button secondary" data-life-action="refresh-news">刷新热点</button>`)}
        ${sourceStatus(data.sources || [])}
        <section class="life-panel">
          <div class="life-panel-head"><div><h2>正在发生</h2><p>更新于 ${escapeHtml(formatDateTime(data.fetched_at))}${data.cached ? ' · 缓存结果' : ''}</p></div><span>${data.items.length} 条</span></div>
          ${data.items.length ? `<div class="life-news-list">${data.items.map((item) => `
            <article class="life-news-card">
              <div class="life-news-source">${escapeHtml(item.source)}<span>${escapeHtml(formatDateTime(item.published_at))}</span></div>
              <a href="${escapeHtml(item.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(item.title)}</a>
              <button type="button" class="life-text-button ${item.saved ? 'is-saved' : ''}" data-life-action="${item.saved ? 'unsave-topic' : 'save-topic'}" data-title="${escapeHtml(item.title)}" data-url="${escapeHtml(item.url)}" data-source="${escapeHtml(item.source)}" data-published="${escapeHtml(item.published_at)}" data-id="${escapeHtml(item.saved_id || '')}">${item.saved ? '已收藏' : '收藏'}</button>
            </article>`).join('')}</div>` : emptyState('暂时没有获取到热点', '公开 RSS 可能暂时不可达，点击刷新重试；不会用假数据填充。')}
        </section>
        <section class="life-panel">
          <div class="life-panel-head"><div><h2>我的收藏</h2><p>稍后读和内容灵感都留在这里。</p></div><span>${data.saved.length} 条</span></div>
          ${data.saved.length ? `<div class="life-record-list compact">${data.saved.map((item) => `
            <article class="life-record-row">
              <div class="life-record-main"><a href="${escapeHtml(item.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(item.title)}</a><span>${escapeHtml(item.source)} · ${escapeHtml(formatDateTime(item.published_at || item.saved_at))}</span></div>
              <button type="button" class="life-text-button danger" data-life-action="delete-topic" data-id="${escapeHtml(item.id)}">移除</button>
            </article>`).join('')}</div>` : emptyState('还没有收藏热点', '从上方列表收藏感兴趣的话题。')}
        </section>
      </section>`;
  }

  function renderNews(data) {
    const meta = SECTION_META.news;
    return `
      <section class="life-shell" id="life-root" data-life-active-section="news">
        ${hero(meta, `<button type="button" class="life-button secondary" data-life-action="refresh-news">刷新新闻</button>`)}
        ${sourceStatus(data.sources || [])}
        <section class="life-panel">
          <div class="life-panel-head"><div><h2>公开 RSS 新闻</h2><p>更新于 ${escapeHtml(formatDateTime(data.fetched_at))}${data.cached ? ' · 缓存结果' : ''}，点击标题阅读原文。</p></div><span>${data.items.length} 条</span></div>
          ${data.items.length ? `<div class="life-news-grid">${data.items.map((item) => `
            <article class="life-news-tile">
              <div><span>${escapeHtml(item.source)}</span><time>${escapeHtml(formatDateTime(item.published_at))}</time></div>
              <a href="${escapeHtml(item.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(item.title)}</a>
            </article>`).join('')}</div>` : emptyState('暂时没有获取到新闻', '公开 RSS 可能暂时不可达；可以稍后刷新。')}
        </section>
      </section>`;
  }

  const SHOW_STATUS = {
    want: '想看',
    watching: '在看',
    finished: '看完',
    dropped: '弃剧',
  };

  function renderShows(data) {
    const meta = SECTION_META.shows;
    return `
      <section class="life-shell" id="life-root" data-life-active-section="shows">
        ${hero(meta, `<span class="life-module-state large">${data.items.length} 部</span>`)}
        <div class="life-dashboard-stats compact">
          <article><span>想看</span><strong>${data.want}</strong></article>
          <article><span>在看</span><strong>${data.watching}</strong></article>
          <article><span>看完</span><strong>${data.finished}</strong></article>
        </div>
        <section class="life-panel">
          <div class="life-panel-head"><div><h2>加入片单</h2><p>进度可填写“已看集数 / 总集数”。</p></div></div>
          <form class="life-form-grid" data-life-form="show">
            <label><span>名称</span><input name="title" maxlength="160" required placeholder="剧名或电影名"></label>
            <label><span>类型</span><select name="kind"><option>剧集</option><option>电影</option><option>动漫</option><option>综艺</option><option>纪录片</option><option>其他</option></select></label>
            <label><span>状态</span><select name="status"><option value="watching">在看</option><option value="want">想看</option><option value="finished">看完</option><option value="dropped">弃剧</option></select></label>
            <label><span>平台</span><input name="platform" maxlength="80" placeholder="例如：B站 / 腾讯视频"></label>
            <label><span>已看</span><input type="number" name="progress_current" min="0" value="0"></label>
            <label><span>共</span><input type="number" name="progress_total" min="0" placeholder="集数，可选"></label>
            <label><span>评分</span><select name="rating"><option value="">未评分</option>${[1,2,3,4,5].map((value) => `<option value="${value}">${value} 星</option>`).join('')}</select></label>
            <label class="wide"><span>短评 / 推荐理由</span><textarea name="note" rows="3" maxlength="2000" placeholder="为什么想看，或者看到现在最喜欢什么"></textarea></label>
            <div class="life-form-actions"><button type="submit" class="life-button primary">保存到片单</button></div>
          </form>
        </section>
        <section class="life-panel">
          <div class="life-panel-head"><div><h2>我的片单</h2><p>在看优先，其余按最近更新排序。</p></div></div>
          ${data.items.length ? `<div class="life-show-grid">${data.items.map((item) => {
            const progress = item.progress_total
              ? `${item.progress_current}/${item.progress_total}`
              : item.progress_current
                ? `${item.progress_current}`
                : '未记录进度';
            return `
              <article class="life-show-card">
                <div class="life-show-cover">${icon(item.kind === '电影' ? 'tv' : 'play')}</div>
                <div class="life-show-main">
                  <div class="life-show-title"><span>${escapeHtml(item.kind)} · ${escapeHtml(item.platform || '未填写平台')}</span><strong>${escapeHtml(item.title)}</strong></div>
                  <div class="life-show-meta"><span class="status-${escapeHtml(item.status)}">${escapeHtml(SHOW_STATUS[item.status] || item.status)}</span><span>${escapeHtml(progress)}</span>${item.rating ? `<span>${'★'.repeat(item.rating)}</span>` : ''}</div>
                  ${item.note ? `<p>${escapeHtml(item.note)}</p>` : ''}
                  <div class="life-show-actions">
                    ${item.status !== 'finished' ? `<button type="button" class="life-text-button" data-life-action="advance-show" data-id="${escapeHtml(item.id)}">+1 集</button><button type="button" class="life-text-button" data-life-action="finish-show" data-id="${escapeHtml(item.id)}">标记看完</button>` : ''}
                    <button type="button" class="life-text-button" data-life-action="share-show" data-id="${escapeHtml(item.id)}">生成分享</button>
                    <button type="button" class="life-text-button danger" data-life-action="delete-show" data-id="${escapeHtml(item.id)}">删除</button>
                  </div>
                </div>
              </article>`;
          }).join('')}</div>` : emptyState('片单还是空的', '加入一部正在看或想看的作品，之后可以生成分享文本。')}
        </section>
      </section>`;
  }

  function render() {
    state.section = sectionFromLocation();
    if (state.loading) return loadingState(SECTION_META[state.section].label);
    if (state.error) return errorState();
    const data = state.cache.get(cacheKey(state.section));
    if (!data) return loadingState(SECTION_META[state.section].label);
    if (state.section === 'home') return renderHome(data);
    if (state.section === 'checkin') return renderCheckin(data);
    if (state.section === 'fitness') return renderFitness(data);
    if (state.section === 'finance') return renderFinance(data);
    if (state.section === 'mood') return renderMood(data);
    if (state.section === 'trends') return renderTrends(data);
    if (state.section === 'news') return renderNews(data);
    return renderShows(data);
  }

  function mount() {
    state.section = sectionFromLocation();
    syncNav(state.section);
    const key = cacheKey(state.section);
    if (!state.cache.has(key) || state.error) void loadSection();
    else {
      state.loading = false;
      paint();
    }
  }

  function setSection(section) {
    if (!SECTION_META[section]) section = 'home';
    state.section = section;
    state.error = '';
    localStorage.setItem(SECTION_KEY, section);
    const target = section === 'home'
      ? '#/life'
      : `#/life?section=${encodeURIComponent(section)}`;
    history.pushState(null, '', target);
    window.StudyForgeOffice?.setActive?.('life');
    if (window.StudyForgeSetView) {
      window.StudyForgeSetView('life', { updateHash: false, resetPractice: false });
    } else {
      window.StudyForgeNavigate?.(target);
    }
  }

  async function mutate(path, method, body) {
    if (state.busy) return null;
    state.busy = true;
    try {
      return await request(path, { method, body });
    } finally {
      state.busy = false;
    }
  }

  async function submitForm(form) {
    const kind = form.dataset.lifeForm;
    const values = Object.fromEntries(new FormData(form).entries());
    try {
      if (kind === 'habit') {
        await mutate('/checkins/habits', 'POST', { name: values.name });
        toast('打卡项已添加。');
      } else if (kind === 'fitness') {
        await mutate('/fitness', 'POST', values);
        toast('运动记录已保存。');
      } else if (kind === 'transaction') {
        await mutate('/finance/transactions', 'POST', values);
        toast('收支记录已保存。');
      } else if (kind === 'budget') {
        await mutate('/finance/budget', 'PUT', {
          monthly_limit: Number(values.monthly_limit || 0),
        });
        toast('本月预算已更新。');
      } else if (kind === 'mood') {
        await mutate('/moods', 'PUT', {
          ...values,
          mood: Number(values.mood),
          energy: Number(values.energy),
          sleep_hours: values.sleep_hours === '' ? null : Number(values.sleep_hours),
          tags: String(values.tags || '').split(/[,，\s]+/).filter(Boolean),
        });
        toast('心情日记已保存。');
      } else if (kind === 'show') {
        await mutate('/shows', 'POST', {
          ...values,
          progress_current: Number(values.progress_current || 0),
          progress_total: values.progress_total === '' ? null : Number(values.progress_total),
          rating: values.rating === '' ? null : Number(values.rating),
        });
        toast('片单已更新。');
      }
      form.reset();
      await loadSection(true);
    } catch (error) {
      toast(error?.message || '保存失败');
    }
  }

  async function shareShow(itemId) {
    const data = state.cache.get('shows');
    const item = data?.items?.find((entry) => entry.id === itemId);
    if (!item) return;
    const progress = item.progress_total
      ? `${item.progress_current}/${item.progress_total}`
      : String(item.progress_current || '');
    const text = [
      `正在${SHOW_STATUS[item.status] || '关注'}《${item.title}》`,
      item.rating ? `我的评分：${item.rating}/5` : '',
      progress ? `观看进度：${progress}` : '',
      item.platform ? `平台：${item.platform}` : '',
      item.note ? `推荐理由：${item.note}` : '',
      '来自 NovaFlow 生活工作台',
    ].filter(Boolean).join('\n');
    try {
      if (navigator.share) {
        await navigator.share({ title: `推荐《${item.title}》`, text });
      } else {
        await navigator.clipboard.writeText(text);
        toast('分享文本已复制。');
      }
    } catch (error) {
      if (error?.name !== 'AbortError') toast('分享失败，请稍后重试。');
    }
  }

  function exportFinance() {
    const data = state.cache.get(cacheKey('finance'));
    if (!data?.items?.length) {
      toast('本月还没有可导出的流水。');
      return;
    }
    const rows = [
      ['日期', '类型', '分类', '金额', '备注'],
      ...data.items.map((item) => [
        item.occurred_on,
        item.kind === 'income' ? '收入' : '支出',
        item.category,
        Number(item.amount).toFixed(2),
        item.note || '',
      ]),
    ];
    const csv = rows.map((row) => row.map((cell) => `"${String(cell).replaceAll('"', '""')}"`).join(',')).join('\n');
    const blob = new Blob([`\ufeff${csv}`], { type: 'text/csv;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement('a');
    anchor.href = url;
    anchor.download = `生活账本-${data.month}.csv`;
    anchor.click();
    URL.revokeObjectURL(url);
  }

  async function handleClick(event) {
    const sectionButton = event.target.closest('[data-life-section]');
    if (sectionButton) {
      event.preventDefault();
      setSection(sectionButton.dataset.lifeSection);
      return;
    }
    const action = event.target.closest('[data-life-action]');
    if (!action) return;
    event.preventDefault();
    const kind = action.dataset.lifeAction;
    try {
      if (kind === 'retry') {
        await loadSection(true);
      } else if (kind === 'shift-month') {
        const scope = action.dataset.scope;
        const amount = Number(action.dataset.amount || 0);
        if (scope === 'checkin') state.checkinMonth = shiftMonth(state.checkinMonth, amount);
        if (scope === 'finance') state.financeMonth = shiftMonth(state.financeMonth, amount);
        await loadSection(true);
      } else if (kind === 'toggle-checkin') {
        await mutate('/checkins/toggle', 'POST', {
          habit_id: action.dataset.habitId,
          date: action.dataset.date,
        });
        await loadSection(true);
      } else if (kind === 'delete-habit') {
        if (!window.confirm('删除这个打卡项及其全部历史打卡？')) return;
        await mutate(`/checkins/habits/${encodeURIComponent(action.dataset.id)}`, 'DELETE');
        await loadSection(true);
      } else if (kind === 'delete-fitness') {
        if (!window.confirm('删除这条运动记录？')) return;
        await mutate(`/fitness/${encodeURIComponent(action.dataset.id)}`, 'DELETE');
        await loadSection(true);
      } else if (kind === 'delete-transaction') {
        if (!window.confirm('删除这条收支记录？')) return;
        await mutate(`/finance/transactions/${encodeURIComponent(action.dataset.id)}`, 'DELETE');
        await loadSection(true);
      } else if (kind === 'delete-show') {
        if (!window.confirm('从片单删除这部作品？')) return;
        await mutate(`/shows/${encodeURIComponent(action.dataset.id)}`, 'DELETE');
        await loadSection(true);
      } else if (kind === 'advance-show') {
        const shows = state.cache.get('shows');
        const item = shows?.items?.find((entry) => entry.id === action.dataset.id);
        if (!item) return;
        const next = Number(item.progress_current || 0) + 1;
        await mutate(`/shows/${encodeURIComponent(item.id)}`, 'PATCH', {
          progress_current: item.progress_total ? Math.min(next, item.progress_total) : next,
          status: 'watching',
        });
        toast('观看进度已更新。');
        await loadSection(true);
      } else if (kind === 'finish-show') {
        const shows = state.cache.get('shows');
        const item = shows?.items?.find((entry) => entry.id === action.dataset.id);
        await mutate(`/shows/${encodeURIComponent(action.dataset.id)}`, 'PATCH', {
          progress_current: item?.progress_total || item?.progress_current || 0,
          status: 'finished',
        });
        toast('已标记看完。');
        await loadSection(true);
      } else if (kind === 'share-show') {
        await shareShow(action.dataset.id);
      } else if (kind === 'export-finance') {
        exportFinance();
      } else if (kind === 'refresh-news') {
        const endpoint = state.section === 'trends' ? '/trends?refresh=true' : '/news?refresh=true';
        state.loading = true;
        paint();
        try {
          state.cache.set(state.section, await request(endpoint));
          toast('资讯已刷新。');
        } finally {
          state.loading = false;
          paint();
        }
      } else if (kind === 'save-topic') {
        await mutate('/trends/saved', 'POST', {
          title: action.dataset.title,
          url: action.dataset.url,
          source: action.dataset.source,
          published_at: action.dataset.published,
        });
        toast('热点已收藏。');
        await loadSection(true);
      } else if (kind === 'unsave-topic') {
        if (!action.dataset.id) return;
        await mutate(`/trends/saved/${encodeURIComponent(action.dataset.id)}`, 'DELETE');
        await loadSection(true);
      } else if (kind === 'delete-topic') {
        await mutate(`/trends/saved/${encodeURIComponent(action.dataset.id)}`, 'DELETE');
        await loadSection(true);
      }
    } catch (error) {
      toast(error?.message || '操作失败');
    }
  }

  async function handleSubmit(event) {
    const form = event.target.closest('[data-life-form]');
    if (!form) return;
    event.preventDefault();
    await submitForm(form);
  }

  function initialize() {
    if (state.initialized) return;
    state.initialized = true;
    document.addEventListener('click', (event) => {
      handleClick(event).catch((error) => toast(error?.message || '操作失败'));
    });
    document.addEventListener('submit', (event) => {
      handleSubmit(event).catch((error) => toast(error?.message || '保存失败'));
    });
  }

  window.StudyForgeLife = {
    initialize,
    render,
    mount,
    setSection,
  };

  initialize();
})();
