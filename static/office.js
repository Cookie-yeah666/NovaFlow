(function () {
  'use strict';

  const API_ROOT = '/api/v1/office';
  const MODE_KEY = 'studyforge-workspace-mode';
  const SECTION_KEY = 'studyforge-office-section';
  const SECTION_LABELS = {
    home: '校园',
    services: '办事大厅',
    chat: '对话办事',
    card: '校园卡补办',
    repair: '网络报修',
    leave: '请假申请',
    workorders: '我的办理',
    approvals: '审批中心',
    handoff: '人工坐席',
    knowledge: '制度知识库',
    lostfound: '失物招领',
    feedback: '意见反馈',
    notifications: '通知中心',
    audit: '审计留痕',
    directory: '学生目录',
    evaluation: '检索评测',
    system: '系统状态',
  };
  const STATUS_LABELS = {
    draft: '草稿',
    awaiting_input: '待补充',
    awaiting_confirm: '待确认',
    awaiting_approval: '待审批',
    in_progress: '处理中',
    completed: '已完成',
    cancelled: '已取消',
    failed: '未通过',
    transferred_human: '已转人工',
  };
  const WORKFLOW_LABELS = {
    card_reissue: '校园卡补办',
    network_repair: '网络报修',
    leave_request: '请假申请',
    general_handoff: '人工协助',
  };
  const EVENT_LABELS = {
    workflow_started: '发起办理',
    workflow_confirmed: '确认提交',
    workflow_cancelled: '取消办理',
    approval: '审批操作',
    leave_withdrawn: '撤回请假',
    leave_returned: '返校销假',
    handoff_requested: '请求人工',
    handoff_claimed: '认领工单',
    handoff_resolved: '人工办结',
    lost_found_created: '发布失物信息',
    lost_found_closed: '关闭失物信息',
    feedback_created: '提交反馈',
    message: '对话消息',
    session_deleted: '删除会话',
  };

  const state = {
    initialized: false,
    section: 'home',
    overview: null,
    sessions: [],
    activeSessionId: '',
    activeSession: null,
    messages: [],
    lastChatWorkflowType: '',
    workorders: [],
    approvals: [],
    handoffs: [],
    notifications: [],
    knowledgeDocs: [],
    knowledgeCategories: [],
    knowledgeCategory: '',
    knowledgeQuery: '',
    knowledgeResults: null,
    lostFound: null,
    lostFoundKind: '',
    lostFoundCampus: '',
    feedback: null,
    audit: [],
    lastOrders: {},
    chatBusy: false,
    sectionBusy: false,
  };

  function $(selector, root = document) {
    return root.querySelector(selector);
  }

  function $$(selector, root = document) {
    return Array.from(root.querySelectorAll(selector));
  }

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

  function sectionFromLocation() {
    const raw = location.hash.split('?')[1] || '';
    const requested = new URLSearchParams(raw).get('section') || '';
    return SECTION_LABELS[requested] ? requested : (localStorage.getItem(SECTION_KEY) || 'home');
  }

  function formatTime(value, withDate = true) {
    if (!value) return '—';
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return String(value).slice(0, 16).replace('T', ' ');
    return date.toLocaleString('zh-CN', withDate
      ? { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' }
      : { hour: '2-digit', minute: '2-digit' });
  }

  function statusBadge(status) {
    return `<span class="office-status ${escapeAttr(status)}">${escapeHtml(STATUS_LABELS[status] || status)}</span>`;
  }

  async function request(path, options = {}) {
    try {
      return await window.StudyForge.api(`${API_ROOT}${path}`, options);
    } catch (error) {
      if (error?.status === 401 && window.StudyForgeAuth?.state?.enabled) {
        window.location.replace(window.StudyForgeAuth.loginUrl(
          `${location.pathname}${location.search}${location.hash}`,
        ));
      }
      throw error;
    }
  }

  function errorHtml(error) {
    return `
      <section class="office-panel">
        <div class="office-empty">
          <strong>校园工作台暂时无法载入</strong>
          <p>${escapeHtml(error?.message || '请求失败')}</p>
          <div class="office-form-actions" style="justify-content:center">
            <button class="office-button-secondary" type="button" data-office-refresh>重新加载</button>
          </div>
        </div>
      </section>`;
  }

  function emptyHtml(title, copy) {
    return `<div class="office-empty"><strong>${escapeHtml(title)}</strong><p>${escapeHtml(copy)}</p></div>`;
  }

  function setActive(modeOrActive) {
    const mode = typeof modeOrActive === 'string'
      ? modeOrActive
      : (modeOrActive ? 'office' : 'study');
    const activeMode = ['study', 'office', 'life'].includes(mode) ? mode : 'study';
    document.body.classList.toggle('office-mode', activeMode === 'office');
    document.body.classList.toggle('life-mode', activeMode === 'life');
    const learningNav = $('#learning-nav');
    const officeNav = $('#office-nav');
    const lifeNav = $('#life-nav');
    const learningLabel = $('#learning-mode-label');
    const officeLabel = $('#office-mode-label');
    const lifeLabel = $('#life-mode-label');
    if (learningNav) learningNav.hidden = activeMode !== 'study';
    if (officeNav) officeNav.hidden = activeMode !== 'office';
    if (lifeNav) lifeNav.hidden = activeMode !== 'life';
    if (learningLabel) learningLabel.hidden = activeMode !== 'study';
    if (officeLabel) officeLabel.hidden = activeMode !== 'office';
    if (lifeLabel) lifeLabel.hidden = activeMode !== 'life';
    $$('[data-workspace-mode]').forEach((button) => {
      const selected = button.dataset.workspaceMode === activeMode;
      button.classList.toggle('is-active', selected);
      button.setAttribute('aria-selected', selected ? 'true' : 'false');
    });
    syncOfficeNav(state.section);
  }

  function syncOfficeNav(section = state.section) {
    $$('#office-nav [data-office-section]').forEach((button) => {
      const active = button.dataset.officeSection === section;
      button.classList.toggle('is-active', active);
      if (active) button.setAttribute('aria-current', 'page');
      else button.removeAttribute('aria-current');
    });
    $$('#office-nav .workspace-nav-group').forEach((group) => {
      const active = Boolean(group.querySelector(`[data-office-section="${section}"]`));
      group.classList.toggle('is-current', active);
      if (active) group.open = true;
    });
  }

  function updateStaffNavigation() {
    const isStaff = Boolean(state.overview?.user?.is_staff);
    $$('#office-nav [data-office-section="approvals"], #office-nav [data-office-section="handoff"], #office-nav [data-office-section="audit"], #office-nav [data-office-section="directory"], #office-nav [data-office-section="evaluation"], #office-nav [data-office-section="system"]')
      .forEach((button) => {
        button.hidden = !isStaff;
      });
    const staffGroup = $('#office-nav [data-office-group="staff"]');
    if (staffGroup) staffGroup.hidden = !isStaff;
  }

  function setSection(section, { render = true } = {}) {
    if (!SECTION_LABELS[section]) section = 'home';
    state.section = section;
    localStorage.setItem(SECTION_KEY, section);
    setActive('office');
    syncOfficeNav(section);
    if (render) {
      const target = `#/office?section=${encodeURIComponent(section)}`;
      history.pushState(null, '', target);
      if (window.StudyForgeSetView) {
        window.StudyForgeSetView('office', { updateHash: false, resetPractice: false });
      } else {
        window.StudyForgeNavigate?.(target);
      }
    }
  }

  function render() {
    state.section = sectionFromLocation();
    return `
      <div class="office-shell ${state.section === 'chat' ? 'is-chat' : ''}" id="office-root" data-office-active-section="${escapeAttr(state.section)}">
        <div class="office-loading">正在整理校园事务…</div>
      </div>`;
  }

  async function ensureOverview() {
    state.overview = await request('/overview');
    updateStaffNavigation();
    return state.overview;
  }

  async function mount(root) {
    if (!root) return;
    const section = sectionFromLocation();
    state.section = section;
    syncOfficeNav(section);
    await loadSection(root, section);
  }

  async function loadSection(root = $('#office-root'), section = state.section) {
    if (!root) return;
    root.innerHTML = '<div class="office-loading">正在加载校园事务…</div>';
    try {
      if (!state.overview) await ensureOverview();
      if (!state.overview.user.is_staff && ['approvals', 'handoff', 'audit', 'directory', 'evaluation', 'system'].includes(section)) {
        section = 'home';
        setSection('home', { render: false });
      }
      let html = '';
      if (section === 'home') html = await renderHome();
      else if (section === 'services') html = renderServices();
      else if (section === 'chat') html = await renderChat();
      else if (['card', 'repair', 'leave'].includes(section)) html = renderService(section);
      else if (section === 'workorders') html = await renderWorkorders();
      else if (section === 'approvals') html = await renderApprovals();
      else if (section === 'handoff') html = await renderHandoff();
      else if (section === 'knowledge') html = await renderKnowledge();
      else if (section === 'lostfound') html = await renderLostFound();
      else if (section === 'feedback') html = await renderFeedback();
      else if (section === 'notifications') html = await renderNotifications();
      else if (section === 'audit') html = await renderAudit();
      else if (section === 'directory') html = await renderDirectory();
      else if (section === 'evaluation') html = await renderEvaluation();
      else if (section === 'system') html = await renderSystemStatus();
      root.innerHTML = html;
      syncOfficeNav(section);
      if (section === 'chat') {
        requestAnimationFrame(() => {
          const messages = $('#office-chat-messages');
          if (messages) messages.scrollTop = messages.scrollHeight;
        });
      }
    } catch (error) {
      root.innerHTML = errorHtml(error);
    }
  }

  function renderServices() {
    const services = [
      { section: 'card', iconName: 'ticket', name: '校园卡补办', detail: '挂失、补办、预约与回执', category: '校园生活' },
      { section: 'repair', iconName: 'refresh', name: '网络报修', detail: '提交网络故障并查看处理进度', category: '设施服务' },
      { section: 'leave', iconName: 'calendar', name: '请假申请', detail: '填写请假信息并跟进审批', category: '学籍事务' },
      { section: 'lostfound', iconName: 'search', name: '失物招领', detail: '发布和查找校园失物信息', category: '校园生活' },
      { section: 'feedback', iconName: 'pen', name: '意见反馈', detail: '提交建议或问题，查看反馈记录', category: '沟通反馈' },
    ];
    return `
      <header class="office-section-head">
        <div><span class="office-eyebrow">CAMPUS SERVICES</span><h1>办事大厅</h1><p>按事项找到入口，提交后可在“我的办理”查看进度。</p></div>
      </header>
      <div class="office-service-directory">
        ${services.map((service) => `
          <button type="button" class="office-action-card office-directory-card" data-office-section="${service.section}">
            <span class="office-action-icon">${icon(service.iconName)}</span>
            <small>${service.category}</small>
            <h3>${service.name}</h3>
            <p>${service.detail}</p>
            <em>进入事项 ${icon('arrow')}</em>
          </button>`).join('')}
      </div>
      <div class="office-directory-help">
        <div><strong>还不确定该办什么？</strong><p>可以直接描述问题，或先查阅校园制度。</p></div>
        <div class="office-section-actions">
          <button type="button" class="office-button-secondary" data-office-section="chat">${icon('spark')}对话办事</button>
          <button type="button" class="office-button-secondary" data-office-section="knowledge">${icon('book')}办事指南</button>
        </div>
      </div>`;
  }

  async function renderHome() {
    const [overview, workorders, notifications] = await Promise.all([
      ensureOverview(),
      request('/workorders?limit=6'),
      request('/notifications?limit=6'),
    ]);
    state.workorders = workorders.items || [];
    state.notifications = notifications.items || [];
    const counts = overview.counts || {};
    const name = overview.user.name || '同学';
    const recent = state.workorders.length
      ? state.workorders.map((order) => `
        <button type="button" class="office-recent-row" data-office-workorder="${escapeAttr(order.id)}">
          <div>
            <strong>${escapeHtml(WORKFLOW_LABELS[order.workflow_type] || order.workflow_type)}</strong>
            <span>${escapeHtml(order.receipt_number || order.id)} · ${escapeHtml(formatTime(order.updated_at))}</span>
          </div>
          ${statusBadge(order.status)}
        </button>`).join('')
      : emptyHtml('还没有工单', '从校园卡补办、网络报修或请假申请开始，办理记录会出现在这里。');
    const notices = state.notifications.length
      ? state.notifications.map((item) => `
        <div class="office-notice-row ${item.read_at ? '' : 'is-unread'}">
          <div><strong>${escapeHtml(item.title)}</strong><span>${escapeHtml(item.message)}</span></div>
          <small>${escapeHtml(formatTime(item.created_at))}</small>
        </div>`).join('')
      : '<p style="color:var(--muted);font-size:11px">暂无新通知。</p>';
    return `
      <section class="office-hero">
        <div class="office-hero-copy">
          <span class="office-eyebrow">CAMPUS OPERATIONS</span>
          <h1>把校园事务，<br><em>办得清楚。</em></h1>
          <p>从补卡、报修、请假到审批与制度查询，保留每一步确认、回执和审计记录。学习与校园事务共用一个账号，彼此的数据边界保持独立。</p>
          <div class="office-hero-actions">
            <button type="button" class="office-button-primary" data-office-section="services">${icon('grid')}打开办事大厅</button>
            <button type="button" class="office-button-secondary" data-office-section="workorders">${icon('ticket')}查看我的办理</button>
          </div>
        </div>
        <aside class="office-hero-aside">
          <div class="office-hero-note">
            <span>TODAY'S DESK</span>
            <strong>${escapeHtml(name)} 的校园事务台</strong>
            <p>${counts.pending || 0} 项待跟进 · ${counts.completed || 0} 项已完成 · ${counts.notifications || 0} 条未读通知</p>
          </div>
          <div class="office-user-line">
            <span class="office-user-dot"></span>
            ${escapeHtml(overview.user.college || overview.mode_note)}
          </div>
        </aside>
      </section>
      <div class="office-stats">
        <article class="office-stat"><span>待跟进事务</span><strong>${counts.pending || 0}</strong><small>待填写、待确认与审批中</small></article>
        <article class="office-stat"><span>已完成办理</span><strong>${counts.completed || 0}</strong><small>已生成业务回执</small></article>
        <article class="office-stat"><span>未读通知</span><strong>${counts.notifications || 0}</strong><small>审批、转人工与办结提醒</small></article>
        <article class="office-stat"><span>${overview.user.is_staff ? '待处理工作' : '当前服务模式'}</span><strong>${overview.user.is_staff ? (counts.approvals || 0) + (counts.handoffs || 0) : '本地'}</strong><small>${overview.user.is_staff ? '审批与学生工单队列' : '本地模拟校园业务系统'}</small></article>
      </div>
      <div class="office-action-grid">
        <button type="button" class="office-action-card" data-office-section="card">
          <span class="office-action-icon">${icon('ticket')}</span>
          <h3>校园卡补办</h3>
          <p>完成挂失、欠费校验与预约，确认后生成唯一制卡回执。</p>
          <em>开始办理 ${icon('arrow')}</em>
        </button>
        <button type="button" class="office-action-card" data-office-section="repair">
          <span class="office-action-icon amber">${icon('refresh')}</span>
          <h3>网络报修</h3>
          <p>说明校区和网络故障，提交后按校区派给维护人员。</p>
          <em>提交报修 ${icon('arrow')}</em>
        </button>
        <button type="button" class="office-action-card" data-office-section="leave">
          <span class="office-action-icon rose">${icon('calendar')}</span>
          <h3>请假申请</h3>
          <p>3 天内由辅导员审批，超过 3 天自动进入学院二级审批。</p>
          <em>发起申请 ${icon('arrow')}</em>
        </button>
      </div>
      <div class="office-all-services"><span>更多校园事项</span><button type="button" class="office-button-quiet" data-office-section="services">查看全部事项 ${icon('arrow')}</button></div>
      <div class="office-columns">
        <section class="office-panel">
          <header class="office-panel-head">
            <div><h2>最近办理</h2><p>按更新时间显示当前账号可见的校园事项</p></div>
            <button type="button" class="office-button-quiet" data-office-section="workorders">全部工单</button>
          </header>
          <div class="office-recent-list">${recent}</div>
        </section>
        <section class="office-panel">
          <header class="office-panel-head">
            <div><h2>通知</h2><p>审批、派单和办结结果</p></div>
            <button type="button" class="office-button-quiet" data-office-section="notifications">通知中心</button>
          </header>
          <div class="office-notice-list">${notices}</div>
          <div style="margin-top:18px"><span class="office-mock-badge">${icon('shield')} ${escapeHtml(overview.mode_note)}</span></div>
        </section>
      </div>`;
  }

  function serviceInfo(section) {
    const info = {
      card: {
        workflowType: 'card_reissue',
        title: '校园卡补办',
        description: '先完成挂失与欠费校验，再选择预约时段。提交后生成校园卡制卡回执。',
        icon: 'ticket',
        steps: [
          ['校验身份', '确认 10 位学号与办理校区。'],
          ['自动完成前置检查', '查询挂失状态和校园卡欠费。'],
          ['确认预约', '确认服务时段、工本费与所需证件。'],
          ['生成回执', '提交后可在工单中心查看进度。'],
        ],
      },
      repair: {
        workflowType: 'network_repair',
        title: '网络报修',
        description: '描述网络故障并选择校区，确认后生成报修单并自动派单。',
        icon: 'refresh',
        steps: [
          ['填写故障', '选择校区并说明断网、WiFi 或网线问题。'],
          ['生成报修单', '系统整理故障信息，等待你确认。'],
          ['确认并派单', '提交后生成报修回执。'],
          ['跟踪进度', '在工单中心查看处理状态。'],
        ],
      },
      leave: {
        workflowType: 'leave_request',
        title: '请假申请',
        description: '填写请假天数与原因。超过 3 天会进入学院二级审批，获批后须及时销假。',
        icon: 'calendar',
        steps: [
          ['填写申请', '补充学号、校区、天数与具体原因。'],
          ['辅导员审批', '所有请假申请先进入辅导员队列。'],
          ['学院审批', '超过 3 天时自动增加学院审批。'],
          ['销假', '获批后返校，在工单详情完成销假。'],
        ],
      },
    };
    return info[section];
  }

  function renderService(section) {
    const info = serviceInfo(section);
    const studentId = state.overview?.user?.student_id || '';
    const campusOptions = (state.overview?.campuses || ['天赐庄', '独墅湖', '阳澄湖', '未来校区'])
      .map((campus) => `<option value="${escapeAttr(campus)}">${escapeHtml(campus)}</option>`).join('');
    let fields = '';
    if (section === 'card') {
      fields = `
        <div class="office-form-row">
          <label class="office-field"><span>学号</span><input name="student_id" value="${escapeAttr(studentId)}" inputmode="numeric" pattern="\\d{10}" maxlength="10" placeholder="10 位数字学号" required></label>
          <label class="office-field"><span>办理校区</span><select name="campus" required><option value="">请选择校区</option>${campusOptions}</select></label>
        </div>`;
    } else if (section === 'repair') {
      fields = `
        <div class="office-form-row">
          <label class="office-field"><span>学号</span><input name="student_id" value="${escapeAttr(studentId)}" inputmode="numeric" pattern="\\d{10}" maxlength="10" placeholder="10 位数字学号" required></label>
          <label class="office-field"><span>校区</span><select name="campus" required><option value="">请选择校区</option>${campusOptions}</select></label>
        </div>
        <label class="office-field"><span>故障类型</span><select name="repair_category"><option>网络</option><option>WiFi</option><option>有线网络</option><option>账号认证</option><option>其他</option></select></label>
        <label class="office-field"><span>故障描述</span><textarea name="description" maxlength="2000" placeholder="例如：宿舍 WiFi 能连接但无法打开网页，已重启路由器。" required></textarea></label>`;
    } else {
      fields = `
        <div class="office-form-row">
          <label class="office-field"><span>学号</span><input name="student_id" value="${escapeAttr(studentId)}" inputmode="numeric" pattern="\\d{10}" maxlength="10" placeholder="10 位数字学号" required></label>
          <label class="office-field"><span>校区</span><select name="campus" required><option value="">请选择校区</option>${campusOptions}</select></label>
        </div>
        <div class="office-form-row">
          <label class="office-field"><span>请假天数</span><input name="leave_days" type="number" min="1" max="30" value="1" required></label>
          <label class="office-field"><span>审批规则</span><input value="超过 3 天需学院审批" disabled></label>
        </div>
        <label class="office-field"><span>请假原因</span><textarea name="reason" maxlength="2000" placeholder="请说明具体事由，便于审批人判断。" required></textarea></label>`;
    }
    const lastOrder = state.lastOrders[section];
    return `
      <div class="office-service-layout">
        <section class="office-service-card">
          <div class="office-service-mark">${icon(info.icon)}</div>
          <h2>${escapeHtml(info.title)}</h2>
          <p>${escapeHtml(info.description)}</p>
          <form class="office-form" data-office-form="workflow" data-workflow-type="${escapeAttr(info.workflowType)}">
            ${fields}
            <div class="office-form-actions">
              <button type="submit" class="office-button-primary">${icon('arrow')}提交并进入确认</button>
              <button type="button" class="office-button-secondary" data-office-section="chat">改用对话办理</button>
            </div>
          </form>
          ${lastOrder ? serviceOrderHtml(section, lastOrder) : ''}
        </section>
        <aside class="office-service-card">
          <span class="office-eyebrow">HOW IT WORKS</span>
          <h2 style="margin-top:14px">办理说明</h2>
          <div class="office-guidance">
            ${info.steps.map(([title, copy], index) => `
              <div class="office-guidance-step"><span>${index + 1}</span><div><strong>${escapeHtml(title)}</strong><p>${escapeHtml(copy)}</p></div></div>`).join('')}
          </div>
          <div class="office-result-card">
            <h3>本地模拟说明</h3>
            <p>${escapeHtml(state.overview?.mode_note || '')}</p>
          </div>
        </aside>
      </div>`;
  }

  function serviceOrderHtml(section, order) {
    const actions = [];
    if (order.status === 'awaiting_confirm') {
      actions.push(`<button type="button" class="office-button-primary" data-office-confirm="${escapeAttr(order.id)}" data-office-confirm-action="confirm">确认提交</button>`);
      actions.push(`<button type="button" class="office-button-secondary" data-office-confirm="${escapeAttr(order.id)}" data-office-confirm-action="cancel">取消</button>`);
    }
    if (section === 'leave' && order.status === 'awaiting_approval') {
      actions.push(`<button type="button" class="office-button-secondary office-button-danger" data-office-leave-withdraw="${escapeAttr(order.id)}">撤回申请</button>`);
    }
    if (section === 'leave' && order.status === 'completed' && !order.result?.returned_at) {
      actions.push(`<button type="button" class="office-button-primary" data-office-leave-return="${escapeAttr(order.id)}">返校销假</button>`);
    }
    actions.push(`<button type="button" class="office-button-quiet" data-office-workorder="${escapeAttr(order.id)}">查看完整工单</button>`);
    return `
      <div class="office-result-card">
        <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap">
          <h3>${escapeHtml(WORKFLOW_LABELS[order.workflow_type] || order.workflow_type)}</h3>
          ${statusBadge(order.status)}
        </div>
        <p>${escapeHtml(order.result?.message || order.result?.summary || '申请已生成。')}</p>
        ${order.receipt_number ? `<p><strong>回执：</strong>${escapeHtml(order.receipt_number)}</p>` : ''}
        <div class="office-form-actions">${actions.join('')}</div>
      </div>`;
  }

  async function renderChat() {
    const sessionsPayload = await request('/sessions?limit=80');
    state.sessions = sessionsPayload.items || [];
    if (state.activeSessionId && !state.sessions.some((item) => item.id === state.activeSessionId)) {
      state.activeSessionId = '';
    }
    if (!state.activeSessionId && state.sessions.length) {
      state.activeSessionId = state.sessions[0].id;
    }
    if (state.activeSessionId) {
      state.activeSession = await request(`/sessions/${encodeURIComponent(state.activeSessionId)}`);
      state.messages = state.activeSession.messages || [];
    } else {
      state.activeSession = null;
      state.messages = [];
    }
    const sessionButtons = state.sessions.length
      ? state.sessions.map((session) => `
        <button type="button" class="office-session-button ${session.id === state.activeSessionId ? 'is-active' : ''}" data-office-session="${escapeAttr(session.id)}">
          <strong>${escapeHtml(session.title)}</strong>
          <span>${escapeHtml(session.last_message_preview || '还没有消息')} · ${escapeHtml(formatTime(session.updated_at))}</span>
        </button>`).join('')
      : '<p style="padding:14px;color:var(--muted);font-size:11px">还没有对话，发送第一条消息后会自动保存。</p>';
    const messages = state.messages.length
      ? state.messages.map(messageHtml).join('')
      : `
        <div class="office-chat-empty">
          <span class="office-action-icon">${icon('spark')}</span>
          <h2>直接说你要办什么</h2>
          <p>校园助手只处理校内事务。它会区分制度问答与办事流程，并在提交前要求你确认。</p>
          <div class="office-chat-suggestions">
            <button type="button" data-office-suggestion="我要补办校园卡">我要补办校园卡</button>
            <button type="button" data-office-suggestion="我要报修宿舍网络">我要报修宿舍网络</button>
            <button type="button" data-office-suggestion="请假 5 天怎么审批">请假 5 天怎么审批？</button>
            <button type="button" data-office-suggestion="奖学金申请需要什么材料">奖学金需要什么材料？</button>
          </div>
        </div>`;
    return `
      <div class="office-chat-layout">
        <aside class="office-chat-history">
          <div class="office-chat-history-head">
            <strong>校园对话</strong>
            <button type="button" class="office-icon-button" title="新建对话" data-office-new-session>${icon('plus')}</button>
          </div>
          <div class="office-session-list">${sessionButtons}</div>
        </aside>
        <section class="office-chat-main">
          <header class="office-chat-head">
            <div>
              <h2>${escapeHtml(state.activeSession?.title || '新的校园事务对话')}</h2>
              <p>制度问答与办事流程分开处理，普通问答不会展示内部执行过程。</p>
            </div>
            <div class="office-chat-tools">
              ${state.activeSessionId ? `<button type="button" title="删除会话" data-office-delete-session="${escapeAttr(state.activeSessionId)}">${icon('trash')}<span class="office-chat-tool-label">删除会话</span></button>` : ''}
              <button type="button" title="工单中心" data-office-section="workorders">${icon('ticket')}<span class="office-chat-tool-label">工单</span></button>
            </div>
          </header>
          <div class="office-chat-messages" id="office-chat-messages">${messages}</div>
          <form class="office-chat-composer" id="office-chat-form">
            <div class="office-chat-composer-inner">
              <textarea id="office-chat-input" rows="1" maxlength="4000" placeholder="输入校园事务问题，或直接说「我要补办校园卡」…" aria-label="校园对话输入"></textarea>
              <button type="submit" class="office-chat-send" aria-label="发送">${icon('send')}</button>
            </div>
            <p class="office-chat-hint">Enter 发送 · Shift + Enter 换行 · 涉及提交的业务会先要求确认</p>
          </form>
        </section>
      </div>`;
  }

  function messageHtml(message) {
    const isUser = message.role === 'user';
    const actions = Array.isArray(message.metadata?.suggested_actions)
      ? message.metadata.suggested_actions
      : [];
    return `
      <article class="office-message ${isUser ? 'is-user' : ''}">
        <span class="office-message-avatar">${isUser ? '我' : '办'}</span>
        <div class="office-message-body">
          <div class="office-message-author">${isUser ? '你' : 'NovaFlow Office'} · ${escapeHtml(formatTime(message.created_at, false))}</div>
          <div class="office-message-content">${escapeHtml(message.content)}</div>
          ${actions.length ? `<div class="office-message-actions">${actions.map((action) => `<button type="button" data-office-suggestion="${escapeAttr(action)}">${escapeHtml(action)}</button>`).join('')}</div>` : ''}
        </div>
      </article>`;
  }

  async function renderWorkorders() {
    const data = await request('/workorders?limit=200');
    state.workorders = data.items || [];
    const rows = state.workorders.length
      ? state.workorders.map((order) => `
        <tr data-office-workorder="${escapeAttr(order.id)}">
          <td><strong>${escapeHtml(order.receipt_number || order.id)}</strong><small>${escapeHtml(order.id)}</small></td>
          <td>${escapeHtml(WORKFLOW_LABELS[order.workflow_type] || order.workflow_type)}</td>
          <td>${statusBadge(order.status)}</td>
          <td>${escapeHtml(order.user_inputs?.student_id || '—')}<small>${escapeHtml(order.user_inputs?.campus || '—')}</small></td>
          <td>${order.owner?.name ? `${escapeHtml(order.owner.name)}<small>${escapeHtml(order.owner.college || '')}</small>` : '当前账号'}</td>
          <td>${escapeHtml(formatTime(order.updated_at))}</td>
        </tr>`).join('')
      : `<tr><td colspan="6">${emptyHtml('暂无工单', '发起一次校园卡补办、网络报修或请假后，办理记录会出现在这里。')}</td></tr>`;
    return `
      <header class="office-section-head">
        <div><span class="office-eyebrow">WORK ORDERS</span><h1>我的办理</h1><p>查看每张工单的状态、回执、节点轨迹和审计记录。学生只能看到自己的事项，工作人员按权限查看。</p></div>
        <div class="office-section-actions"><button type="button" class="office-button-secondary" data-office-refresh>${icon('refresh')}刷新</button></div>
      </header>
      <div class="office-table-panel">
        <table class="office-table">
          <thead><tr><th>回执 / 工单</th><th>流程</th><th>状态</th><th>学号 / 校区</th><th>办理人</th><th>更新时间</th></tr></thead>
          <tbody>${rows}</tbody>
        </table>
      </div>`;
  }

  async function renderApprovals() {
    const data = await request('/approvals/queue');
    state.approvals = data.items || [];
    const cards = state.approvals.length
      ? state.approvals.map((order) => approvalCardHtml(order)).join('')
      : emptyHtml('审批队列为空', '新提交的请假申请会按照辅导员、学院的顺序进入这里。');
    return `
      <header class="office-section-head">
        <div><span class="office-eyebrow">APPROVALS</span><h1>审批中心</h1><p>辅导员审批通过后，超过 3 天的请假会自动进入学院二级审批。所有操作都会写入审计记录。</p></div>
        <div class="office-section-actions"><button type="button" class="office-button-secondary" data-office-refresh>${icon('refresh')}刷新队列</button></div>
      </header>
      <div class="office-card-grid">${cards}</div>`;
  }

  function approvalCardHtml(order) {
    const inputs = order.user_inputs || {};
    return `
      <article class="office-review-card">
        <div class="office-review-head">
          <div>
            <h3>${escapeHtml(WORKFLOW_LABELS[order.workflow_type] || order.workflow_type)}</h3>
            <p>${escapeHtml(order.owner?.name || order.owner_name || inputs.student_name || '学生')} · ${escapeHtml(formatTime(order.updated_at))}</p>
          </div>
          ${statusBadge(order.status)}
        </div>
        <div class="office-review-meta">
          <div><span>审批层级</span><strong>${order.approval_role === 'college' ? '学院审批' : '辅导员审批'}</strong></div>
          <div><span>请假天数</span><strong>${escapeHtml(inputs.leave_days || '—')} 天</strong></div>
          <div><span>校区</span><strong>${escapeHtml(inputs.campus || '—')}</strong></div>
        </div>
        <p style="margin:0;color:var(--ink-soft);font-size:12px">${escapeHtml(inputs.reason || order.result?.summary || '')}</p>
        <input class="office-inline-note" data-office-approval-note="${escapeAttr(order.id)}" placeholder="填写审批说明（可选）">
        <div class="office-review-actions">
          <button type="button" class="approve" data-office-approval-action="approve" data-office-review-id="${escapeAttr(order.id)}">审批通过</button>
          <button type="button" class="reject" data-office-approval-action="reject" data-office-review-id="${escapeAttr(order.id)}">驳回</button>
          <button type="button" data-office-workorder="${escapeAttr(order.id)}">查看详情</button>
        </div>
      </article>`;
  }

  async function renderHandoff() {
    const data = await request('/handoff/queue');
    state.handoffs = data.items || [];
    const cards = state.handoffs.length
      ? state.handoffs.map((order) => `
        <article class="office-review-card">
          <div class="office-review-head">
            <div><h3>${escapeHtml(order.owner?.name || '学生')} 的人工协助</h3><p>${escapeHtml(order.handoff_reason || order.result?.reason || '用户请求人工处理')} · ${escapeHtml(formatTime(order.updated_at))}</p></div>
            ${statusBadge(order.status)}
          </div>
          <div class="office-review-meta">
            <div><span>学号</span><strong>${escapeHtml(order.user_inputs?.student_id || '—')}</strong></div>
            <div><span>学院</span><strong>${escapeHtml(order.owner?.college || '—')}</strong></div>
            <div><span>坐席</span><strong>${escapeHtml(order.assignee_id || '待认领')}</strong></div>
          </div>
          <div class="office-review-actions">
            ${!order.assignee_id ? `<button type="button" data-office-handoff-claim="${escapeAttr(order.id)}">认领工单</button>` : ''}
            <button type="button" class="approve" data-office-handoff-resolve="${escapeAttr(order.id)}" data-office-handoff-result="completed">办结</button>
            <button type="button" data-office-workorder="${escapeAttr(order.id)}">查看上下文</button>
          </div>
        </article>`).join('')
      : emptyHtml('没有待处理的人工工单', '学生在对话中输入“转人工”后，会带着上下文进入这里。');
    return `
      <header class="office-section-head">
        <div><span class="office-eyebrow">HUMAN DESK</span><h1>人工坐席</h1><p>待认领工单保留学生原始请求、当前会话和现有工单上下文，方便工作人员继续处理。</p></div>
        <div class="office-section-actions"><button type="button" class="office-button-secondary" data-office-refresh>${icon('refresh')}刷新队列</button></div>
      </header>
      <div class="office-card-grid">${cards}</div>`;
  }

  async function renderKnowledge() {
    const data = await request('/knowledge');
    state.knowledgeDocs = data.items || [];
    state.knowledgeCategories = data.categories || [];
    const docs = state.knowledgeCategory
      ? state.knowledgeDocs.filter((item) => item.category === state.knowledgeCategory)
      : state.knowledgeDocs;
    const categoryButtons = [{ name: '', count: state.knowledgeDocs.length }, ...state.knowledgeCategories]
      .map((category) => `<button type="button" class="${state.knowledgeCategory === category.name ? 'office-button-primary' : 'office-button-secondary'}" data-office-knowledge-category="${escapeAttr(category.name)}">${escapeHtml(category.name || '全部')} · ${category.count}</button>`).join('');
    let body = `<div class="office-doc-grid">${docs.map((doc) => `
      <button type="button" class="office-doc-card" data-office-knowledge-doc="${escapeAttr(doc.id)}">
        <span>${escapeHtml(doc.category)} · ${escapeHtml(doc.doc_number)}</span>
        <h3>${escapeHtml(doc.title)}</h3>
        <p>${escapeHtml(doc.summary)}</p>
        <small>${escapeHtml(doc.department)} · ${doc.section_count} 个章节</small>
      </button>`).join('')}</div>`;
    if (state.knowledgeResults) {
      const results = state.knowledgeResults.results || [];
      body = `<div class="office-search-results">${results.length
        ? results.map((item) => `
          <button type="button" class="office-search-result" data-office-knowledge-doc="${escapeAttr(item.doc_id)}" style="text-align:left;cursor:pointer">
            <h3>${escapeHtml(item.doc_title)}</h3>
            <small>${escapeHtml(item.chapter)} · ${escapeHtml(item.doc_number)} · 匹配度 ${Math.round(Number(item.score) * 100)}%</small>
            <p>${escapeHtml(item.content)}</p>
          </button>`).join('')
        : emptyHtml('没有找到可靠依据', '尝试换一个关键词，或直接到对话中询问。')}</div>`;
    }
    return `
      <header class="office-section-head">
        <div><span class="office-eyebrow">POLICY LIBRARY</span><h1>制度知识库</h1><p>查询办事规则、审批权限、所需材料和办理时限。回答会保留文档与章节来源，不把模拟内容说成学校正式通知。</p></div>
        <div class="office-section-actions"><span class="office-mock-badge">${icon('shield')}本地模拟制度库</span></div>
      </header>
      <section class="office-panel">
        <form class="office-search" data-office-form="knowledge-search">
          <label class="office-search-box">${icon('search')}<input name="q" value="${escapeAttr(state.knowledgeQuery)}" placeholder="搜索：补办工本费、请假审批、图书馆借期…" maxlength="200"></label>
          <button type="submit" class="office-button-primary">检索依据</button>
          ${state.knowledgeResults ? '<button type="button" class="office-button-secondary" data-office-clear-knowledge>清除检索</button>' : ''}
        </form>
        <div class="office-section-actions" style="margin:0 0 14px">${categoryButtons}</div>
        ${body}
      </section>`;
  }

  async function renderLostFound() {
    const params = new URLSearchParams();
    if (state.lostFoundKind) params.set('kind', state.lostFoundKind);
    if (state.lostFoundCampus) params.set('campus', state.lostFoundCampus);
    const data = await request(`/lost-found?${params.toString()}`);
    state.lostFound = data;
    const campuses = data.campuses || ['天赐庄', '独墅湖', '阳澄湖', '未来校区'];
    const posts = (data.items || []).length
      ? data.items.map((item) => `
        <article class="office-post-card">
          <div class="office-post-thumb">${item.image_url ? `<img src="${escapeAttr(item.image_url)}" alt="物品图片">` : icon(item.kind === 'found' ? 'search' : 'ticket')}</div>
          <div>
            <div class="office-post-meta"><span>${item.kind === 'found' ? '招领' : '寻物'}</span><span>${escapeHtml(item.campus)}</span><span>${escapeHtml(item.category || '其他')}</span><span>${escapeHtml(formatTime(item.created_at))}</span></div>
            <h3>${escapeHtml(item.title)}</h3>
            <p>${escapeHtml(item.description || '没有补充描述')}</p>
            <p>${escapeHtml([item.place, item.contact ? `联系：${item.contact}` : ''].filter(Boolean).join(' · ') || '')}</p>
            ${item.is_mine ? `<button type="button" class="office-button-quiet" data-office-lostfound-close="${escapeAttr(item.id)}">标记已解决</button>` : ''}
          </div>
        </article>`).join('')
      : emptyHtml('当前筛选下没有信息', '发布一条寻物或招领，系统会按校区和关键词尝试配对。');
    const matches = (data.matches || []).length
      ? `<div class="office-panel" style="margin-bottom:14px"><header class="office-panel-head"><div><h3>可能匹配</h3><p>同校区、不同状态的记录按关键词自动配对</p></div></header><div class="office-search-results">${data.matches.map((match) => `
        <div class="office-match"><strong>${escapeHtml(match.lost.title)} ↔ ${escapeHtml(match.found.title)}</strong><span>匹配 ${match.score}% · ${escapeHtml((match.reasons || []).join('、'))}</span></div>`).join('')}</div></div>`
      : '';
    return `
      <header class="office-section-head">
        <div><span class="office-eyebrow">LOST &amp; FOUND</span><h1>失物招领</h1><p>按校区发布寻物或招领。关键词、物品特征和地点会参与自动匹配。</p></div>
      </header>
      <div class="office-community-grid">
        <section class="office-service-card">
          <div class="office-service-mark">${icon('search')}</div>
          <h2>发布信息</h2>
          <p>只填写必要的联系信息，避免公开完整证件号码。</p>
          <form class="office-form" data-office-form="lostfound">
            <div class="office-form-row">
              <label class="office-field"><span>类型</span><select name="kind"><option value="lost">寻物</option><option value="found">招领</option></select></label>
              <label class="office-field"><span>校区</span><select name="campus">${campuses.map((campus) => `<option>${escapeHtml(campus)}</option>`).join('')}</select></label>
            </div>
            <label class="office-field"><span>物品标题</span><input name="title" maxlength="100" placeholder="例如：白色耳机充电盒" required></label>
            <div class="office-form-row">
              <label class="office-field"><span>类别</span><input name="category" maxlength="40" placeholder="电子产品 / 证件 / 日用品"></label>
              <label class="office-field"><span>地点</span><input name="place" maxlength="120" placeholder="例如：图书馆三楼"></label>
            </div>
            <label class="office-field"><span>关键词</span><input name="keywords" maxlength="200" placeholder="白色、耳机、充电盒"></label>
            <label class="office-field"><span>补充描述</span><textarea name="description" maxlength="2000" placeholder="颜色、时间和外观特征"></textarea></label>
            <label class="office-field"><span>联系方式（可选）</span><input name="contact" maxlength="120" placeholder="微信 / 手机号 / 仅站内联系"></label>
            <label class="office-field"><span>物品照片（可选）</span><input name="image" type="file" accept="image/png,image/jpeg,image/webp"></label>
            <div class="office-form-actions"><button type="submit" class="office-button-primary">发布信息</button><button type="button" class="office-button-secondary" data-office-lostfound-refresh>刷新列表</button></div>
          </form>
        </section>
        <div>${matches}<section class="office-post-list">${posts}</section></div>
      </div>`;
  }

  async function renderFeedback() {
    const data = await request('/feedback');
    state.feedback = data;
    const items = data.items || [];
    return `
      <header class="office-section-head">
        <div><span class="office-eyebrow">FEEDBACK</span><h1>意见反馈</h1><p>反馈教学、后勤、校园设施或学生服务问题。匿名提交后，工作人员视图不会显示提交人身份。</p></div>
      </header>
      <div class="office-community-grid">
        <section class="office-service-card">
          <div class="office-service-mark">${icon('pen')}</div>
          <h2>提交反馈</h2>
          <p>请尽量写明时间、地点和可以复核的情况。</p>
          <form class="office-form" data-office-form="feedback">
            <label class="office-field"><span>类别</span><select name="category"><option>教学</option><option>后勤</option><option>校园设施</option><option>学生服务</option><option>其他</option></select></label>
            <label class="office-field"><span>反馈内容</span><textarea name="content" maxlength="3000" placeholder="描述你遇到的问题或建议" required></textarea></label>
            <label class="office-checkline"><input type="checkbox" name="anonymous"> 匿名提交</label>
            <div class="office-form-actions"><button type="submit" class="office-button-primary">提交反馈</button></div>
          </form>
        </section>
        <section class="office-panel">
          <header class="office-panel-head"><div><h3>${data.staff_view ? '可见反馈' : '我的反馈'}</h3><p>${items.length} 条记录</p></div></header>
          <div class="office-post-list">${items.length ? items.map((item) => `
            <article class="office-post-card">
              <div class="office-post-thumb">${icon('pen')}</div>
              <div><div class="office-post-meta"><span>${escapeHtml(item.category)}</span><span>${escapeHtml(formatTime(item.created_at))}</span>${item.anonymous ? '<span>匿名</span>' : ''}</div><h3>${escapeHtml(item.owner_name || '我的反馈')}</h3><p>${escapeHtml(item.content)}</p></div>
            </article>`).join('') : emptyHtml('还没有反馈', '提交后会出现在这里。')}</div>
        </section>
      </div>`;
  }

  async function renderNotifications() {
    const data = await request('/notifications?limit=100');
    state.notifications = data.items || [];
    return `
      <header class="office-section-head">
        <div><span class="office-eyebrow">NOTIFICATIONS</span><h1>通知中心</h1><p>审批结果、派单、人工处理和办结结果都在这里保留。${data.unread} 条未读。</p></div>
        <div class="office-section-actions"><button type="button" class="office-button-secondary" data-office-notifications-read>全部标记已读</button></div>
      </header>
      <section class="office-panel">
        <div class="office-notice-list">${state.notifications.length ? state.notifications.map((item) => `
          <button type="button" class="office-recent-row ${item.read_at ? '' : 'is-unread'}" data-office-notification="${escapeAttr(item.id)}">
            <div><strong>${escapeHtml(item.title)}</strong><span>${escapeHtml(item.message)}</span></div>
            <small>${escapeHtml(formatTime(item.created_at))}</small>
          </button>`).join('') : emptyHtml('暂时没有通知', '工单状态发生变化后会在这里提醒。')}</div>
      </section>`;
  }

  async function renderAudit() {
    const data = await request('/audit/recent?limit=240');
    state.audit = data.items || [];
    return `
      <header class="office-section-head">
        <div><span class="office-eyebrow">AUDIT TRAIL</span><h1>审计留痕</h1><p>记录办理发起、确认、审批、撤回、销假、人工处理和社区操作。普通学生只能看到自己的事件。</p></div>
        <div class="office-section-actions"><button type="button" class="office-button-secondary" data-office-refresh>${icon('refresh')}刷新</button></div>
      </header>
      <section class="office-panel">
        ${state.audit.length ? state.audit.map((event) => `
          <div class="office-audit-row">
            <time>${escapeHtml(formatTime(event.created_at))}</time>
            <span>${escapeHtml(EVENT_LABELS[event.event_type] || event.event_type)}</span>
            <code>${escapeHtml(event.actor_name)} · ${escapeHtml(event.workorder_id || event.session_id || JSON.stringify(event.payload))}</code>
          </div>`).join('') : emptyHtml('还没有审计事件', '发起一次办理后，这里会记录完整操作轨迹。')}
      </section>`;
  }

  async function renderDirectory() {
    const data = await request('/directory');
    const rows = (data.items || []).length
      ? data.items.map((item) => `
        <tr>
          <td><strong>${escapeHtml(item.name)}</strong><small>${escapeHtml(item.student_id_masked)}</small></td>
          <td>${escapeHtml(item.college || '未填写学院')}</td>
          <td>${item.workorders}</td>
          <td>${item.pending}</td>
          <td>${item.completed}</td>
          <td>${escapeHtml(formatTime(item.last_seen_at))}</td>
        </tr>`).join('')
      : `<tr><td colspan="6">${emptyHtml('还没有学生办理记录', '学生发起校园事项后，这里会形成脱敏的参与目录。')}</td></tr>`;
    return `
      <header class="office-section-head">
        <div><span class="office-eyebrow">STUDENT DIRECTORY</span><h1>学生目录</h1><p>根据校园办理记录生成参与汇总。学号默认脱敏，不读取学习模块的数据表，也不展示不必要的个人资料。</p></div>
        <div class="office-section-actions"><button type="button" class="office-button-secondary" data-office-refresh>${icon('refresh')}刷新</button></div>
      </header>
      <div class="office-stats">
        <article class="office-stat"><span>学生总数</span><strong>${data.total}</strong><small>有校园办理记录的学生</small></article>
        <article class="office-stat"><span>覆盖学院</span><strong>${data.colleges}</strong><small>按办理账号学院汇总</small></article>
        <article class="office-stat"><span>数据边界</span><strong>脱敏</strong><small>只展示校园域汇总</small></article>
        <article class="office-stat"><span>权限</span><strong>Staff</strong><small>学生账号不可访问</small></article>
      </div>
      <div class="office-table-panel" style="margin-top:16px">
        <table class="office-table">
          <thead><tr><th>学生</th><th>学院</th><th>工单</th><th>待跟进</th><th>已完成</th><th>最近办理</th></tr></thead>
          <tbody>${rows}</tbody>
        </table>
      </div>`;
  }

  async function renderEvaluation() {
    const data = await request('/evaluation');
    const details = (data.details || []).map((item) => `
      <div class="office-search-result">
        <div style="display:flex;gap:10px;align-items:flex-start">
          <div style="flex:1"><h3>${escapeHtml(item.query)}</h3><small>期望：${escapeHtml((item.expected || []).join('、'))} · 前五名：${escapeHtml((item.top_doc_ids || []).join('、'))}</small></div>
          <span class="office-status ${item.hit ? 'completed' : 'failed'}">${item.hit ? `命中 #${item.rank}` : '未命中'}</span>
        </div>
      </div>`).join('');
    return `
      <header class="office-section-head">
        <div><span class="office-eyebrow">RETRIEVAL EVAL</span><h1>制度检索评测</h1><p>对校园制度库执行固定查询集，检查关键制度是否进入前五名。该评测验证检索链路，不代表真实模型回答质量或学校正式制度覆盖率。</p></div>
        <div class="office-section-actions"><button type="button" class="office-button-secondary" data-office-refresh>重新运行</button></div>
      </header>
      <div class="office-stats">
        <article class="office-stat"><span>Hit Rate</span><strong>${Math.round(data.hit_rate * 100)}%</strong><small>${data.dataset_size} 个固定查询</small></article>
        <article class="office-stat"><span>MRR</span><strong>${Number(data.mrr).toFixed(3)}</strong><small>首个正确结果的排名倒数</small></article>
        <article class="office-stat"><span>知识文档</span><strong>${state.knowledgeDocs.length || 8}</strong><small>本地校园制度文档</small></article>
        <article class="office-stat"><span>运行方式</span><strong>固定</strong><small>${escapeHtml(data.mode)}</small></article>
      </div>
      <section class="office-panel" style="margin-top:16px">
        <header class="office-panel-head"><div><h3>查询明细</h3><p>运行于 ${escapeHtml(formatTime(data.run_at))}</p></div></header>
        <div class="office-search-results">${details}</div>
      </section>`;
  }

  async function renderSystemStatus() {
    const data = await request('/system/status');
    const counts = data.counts || {};
    return `
      <header class="office-section-head">
        <div><span class="office-eyebrow">SYSTEM STATUS</span><h1>校园系统状态</h1><p>只读展示校园域数据库、权限边界和当前模拟接入状态，不包含学习数据库或用户原始文件。</p></div>
        <div class="office-section-actions"><span class="office-status completed">${escapeHtml(data.status)}</span></div>
      </header>
      <div class="office-stats">
        <article class="office-stat"><span>Schema</span><strong>${escapeHtml(data.schema_version)}</strong><small>${escapeHtml(data.database_scope)}</small></article>
        <article class="office-stat"><span>校园接口</span><strong>模拟</strong><small>${escapeHtml(data.campus_integration)}</small></article>
        <article class="office-stat"><span>学习表</span><strong>${data.privacy?.learning_tables_used ? '已使用' : '未使用'}</strong><small>校园数据独立归属</small></article>
        <article class="office-stat"><span>原始文件</span><strong>${data.privacy?.raw_files_uploaded ? '会上传' : '不上传'}</strong><small>校园库只保存业务字段</small></article>
      </div>
      <div class="office-columns">
        <section class="office-panel">
          <header class="office-panel-head"><div><h3>数据计数</h3><p>当前正式校园域记录</p></div></header>
          <div class="office-recent-list">
            ${Object.entries(counts).map(([key, value]) => `<div class="office-recent-row"><strong>${escapeHtml(key)}</strong><span>${value} 条记录</span></div>`).join('')}
          </div>
        </section>
        <section class="office-panel">
          <header class="office-panel-head"><div><h3>权限边界</h3><p>当前实现的安全约束</p></div></header>
          <div class="office-guidance">
            <div class="office-guidance-step"><span>1</span><div><strong>身份统一</strong><p>校园记录使用 NovaFlow 当前 user_id 归属。</p></div></div>
            <div class="office-guidance-step"><span>2</span><div><strong>数据隔离</strong><p>校园使用独立 office.db；不修改 learning.db 表结构。</p></div></div>
            <div class="office-guidance-step"><span>3</span><div><strong>角色访问</strong><p>审批、人工坐席、学生目录和审计只对工作人员开放。</p></div></div>
          </div>
        </section>
      </div>`;
  }

  async function submitWorkflow(form) {
    const workflowType = form.dataset.workflowType;
    const values = Object.fromEntries(new FormData(form).entries());
    const section = workflowType === 'card_reissue' ? 'card' : workflowType === 'network_repair' ? 'repair' : 'leave';
    const button = form.querySelector('[type="submit"]');
    if (button) button.disabled = true;
    try {
      const order = await request('/workflows/start', {
        method: 'POST',
        body: {
          workflow_type: workflowType,
          student_id: values.student_id,
          campus: values.campus,
          description: values.description || '',
          repair_category: values.repair_category || '网络',
          leave_days: values.leave_days ? Number(values.leave_days) : null,
          reason: values.reason || '',
        },
      });
      state.lastOrders[section] = order;
      window.StudyForge.toast(
        order.status === 'awaiting_confirm'
          ? '信息已校验，请确认后提交。'
          : order.status === 'awaiting_approval'
            ? '申请已提交，等待审批。'
            : '办理记录已更新。',
      );
      await loadSection($('#office-root'), section);
    } catch (error) {
      const box = document.createElement('div');
      box.className = 'office-error-box';
      box.textContent = error.message || '提交失败';
      form.prepend(box);
    } finally {
      if (button) button.disabled = false;
    }
  }

  async function confirmOrder(workorderId, action) {
    try {
      const order = await request(`/workorders/${encodeURIComponent(workorderId)}/confirm`, {
        method: 'POST',
        body: { action },
      });
      const section = order.workflow_type === 'card_reissue' ? 'card' : order.workflow_type === 'network_repair' ? 'repair' : 'leave';
      state.lastOrders[section] = order;
      window.StudyForge.toast(action === 'confirm' ? '已提交办理。' : '已取消办理。');
      await loadSection($('#office-root'), state.section);
    } catch (error) {
      window.StudyForge.toast(error.message || '操作失败');
    }
  }

  async function sendChat(form) {
    const input = $('#office-chat-input', form);
    const message = input?.value.trim() || '';
    if (!message || state.chatBusy) return;
    state.chatBusy = true;
    input.value = '';
    const messages = $('#office-chat-messages');
    if (messages) {
      messages.insertAdjacentHTML('beforeend', messageHtml({
        role: 'user',
        content: message,
        created_at: new Date().toISOString(),
        metadata: {},
      }));
      messages.scrollTop = messages.scrollHeight;
    }
    try {
      const result = await request('/chat/send', {
        method: 'POST',
        body: {
          message,
          session_id: state.activeSessionId || null,
        },
      });
      state.activeSessionId = result.session_id;
      state.activeSession = await request(`/sessions/${encodeURIComponent(result.session_id)}`);
      state.messages = state.activeSession.messages || [];
      state.lastChatWorkflowType = result.workorder?.workflow_type || state.lastChatWorkflowType;
      state.sessions = (await request('/sessions?limit=80')).items || [];
      await loadSection($('#office-root'), 'chat');
    } catch (error) {
      window.StudyForge.toast(error.message || '发送失败');
    } finally {
      state.chatBusy = false;
    }
  }

  async function newSession() {
    try {
      const session = await request('/sessions', {
        method: 'POST',
        body: { title: '新的校园事务会话' },
      });
      state.activeSessionId = session.id;
      await loadSection($('#office-root'), 'chat');
      requestAnimationFrame(() => $('#office-chat-input')?.focus());
    } catch (error) {
      window.StudyForge.toast(error.message || '新建会话失败');
    }
  }

  async function deleteSession(sessionId) {
    if (!window.confirm('删除这个校园会话及其消息？工单记录不会被删除。')) return;
    try {
      await request(`/sessions/${encodeURIComponent(sessionId)}`, { method: 'DELETE' });
      if (state.activeSessionId === sessionId) state.activeSessionId = '';
      await loadSection($('#office-root'), 'chat');
    } catch (error) {
      window.StudyForge.toast(error.message || '删除失败');
    }
  }

  async function openWorkorder(workorderId) {
    try {
      const order = await request(`/workorders/${encodeURIComponent(workorderId)}`);
      const inputs = order.user_inputs || {};
      const result = order.result || {};
      const nodes = (order.node_history || []).map((node) => `
        <li class="office-node"><div><strong>${escapeHtml(node.node_name)}</strong><span>${escapeHtml(node.node_type)} · ${escapeHtml(formatTime(node.started_at))} · ${Number(node.duration_ms || 0)}ms</span></div></li>`).join('');
      const actions = [];
      if (order.status === 'awaiting_confirm') {
        actions.push(`<button type="button" class="office-button-primary" data-office-confirm="${escapeAttr(order.id)}" data-office-confirm-action="confirm">确认提交</button>`);
        actions.push(`<button type="button" class="office-button-secondary" data-office-confirm="${escapeAttr(order.id)}" data-office-confirm-action="cancel">取消</button>`);
      }
      if (order.workflow_type === 'leave_request' && order.status === 'awaiting_approval') {
        actions.push(`<button type="button" class="office-button-secondary office-button-danger" data-office-leave-withdraw="${escapeAttr(order.id)}">撤回申请</button>`);
      }
      if (order.workflow_type === 'leave_request' && order.status === 'completed' && !result.returned_at) {
        actions.push(`<button type="button" class="office-button-primary" data-office-leave-return="${escapeAttr(order.id)}">返校销假</button>`);
      }
      actions.push('<button type="button" class="office-button-secondary" data-office-close-overlay>关闭</button>');
      window.StudyForge.openOverlay(`
        <div class="office-overlay-head">
          <div><span class="office-eyebrow">${escapeHtml(WORKFLOW_LABELS[order.workflow_type] || order.workflow_type)}</span><h2>${escapeHtml(order.receipt_number || order.id)}</h2><p>更新于 ${escapeHtml(formatTime(order.updated_at))}</p></div>
          ${statusBadge(order.status)}
          <button type="button" class="office-icon-button" data-office-close-overlay>${icon('close')}</button>
        </div>
        <div class="office-detail-grid">
          <div><span>流程</span><strong>${escapeHtml(WORKFLOW_LABELS[order.workflow_type] || order.workflow_type)}</strong></div>
          <div><span>学号</span><strong>${escapeHtml(inputs.student_id || '—')}</strong></div>
          <div><span>校区</span><strong>${escapeHtml(inputs.campus || '—')}</strong></div>
          <div><span>当前节点</span><strong>${escapeHtml(order.current_node || '—')}</strong></div>
          <div><span>审批层级</span><strong>${escapeHtml(order.approval_role === 'college' ? '学院' : order.approval_role === 'counselor' ? '辅导员' : '—')}</strong></div>
          <div><span>回执</span><strong>${escapeHtml(order.receipt_number || '待生成')}</strong></div>
        </div>
        ${result.message || result.summary ? `<div class="office-result-card"><h3>办理结果</h3><p>${escapeHtml(result.message || result.summary)}</p></div>` : ''}
        ${order.error_message ? `<div class="office-error-box">${escapeHtml(order.error_message)}</div>` : ''}
        <section class="office-panel" style="margin-top:16px">
          <header class="office-panel-head"><div><h3>节点轨迹</h3><p>${(order.node_history || []).length} 个节点</p></div></header>
          ${nodes ? `<ol class="office-node-list">${nodes}</ol>` : '<p style="color:var(--muted);font-size:11px">暂无节点记录。</p>'}
        </section>
        <div class="office-overlay-actions">${actions.join('')}</div>
      `, 'office-detail-overlay');
    } catch (error) {
      window.StudyForge.toast(error.message || '无法打开工单');
    }
  }

  async function performApproval(workorderId, action) {
    const note = $(`[data-office-approval-note="${CSS.escape(workorderId)}"]`)?.value.trim() || '';
    try {
      await request(`/approvals/${encodeURIComponent(workorderId)}/${action}`, {
        method: 'POST',
        body: { note },
      });
      window.StudyForge.toast(action === 'approve' ? '审批已通过。' : '申请已驳回。');
      await loadSection($('#office-root'), 'approvals');
    } catch (error) {
      window.StudyForge.toast(error.message || '审批失败');
    }
  }

  async function withdrawLeave(workorderId) {
    if (!window.confirm('撤回后本次请假申请会取消，需要重新提交。确认撤回？')) return;
    try {
      await request(`/approvals/${encodeURIComponent(workorderId)}/withdraw`, { method: 'POST' });
      window.StudyForge.toast('请假申请已撤回。');
      window.StudyForge.closeOverlay();
      await loadSection($('#office-root'), state.section);
    } catch (error) {
      window.StudyForge.toast(error.message || '撤回失败');
    }
  }

  async function returnLeave(workorderId) {
    if (!window.confirm('确认已返校并销假？销假后会写入工单轨迹。')) return;
    try {
      await request(`/approvals/${encodeURIComponent(workorderId)}/return`, { method: 'POST' });
      window.StudyForge.toast('销假完成。');
      window.StudyForge.closeOverlay();
      await loadSection($('#office-root'), state.section);
    } catch (error) {
      window.StudyForge.toast(error.message || '销假失败');
    }
  }

  async function claimHandoff(workorderId) {
    try {
      await request(`/handoff/${encodeURIComponent(workorderId)}/claim`, { method: 'POST' });
      window.StudyForge.toast('工单已认领。');
      await loadSection($('#office-root'), 'handoff');
    } catch (error) {
      window.StudyForge.toast(error.message || '认领失败');
    }
  }

  async function resolveHandoff(workorderId, resultStatus) {
    const note = window.prompt('填写处理说明，学生会收到这条通知：');
    if (!note?.trim()) return;
    try {
      await request(`/handoff/${encodeURIComponent(workorderId)}/resolve`, {
        method: 'POST',
        body: { note: note.trim(), result: resultStatus },
      });
      window.StudyForge.toast('工单已办结。');
      await loadSection($('#office-root'), 'handoff');
    } catch (error) {
      window.StudyForge.toast(error.message || '办结失败');
    }
  }

  async function openKnowledgeDocument(docId) {
    try {
      const doc = await request(`/knowledge/${encodeURIComponent(docId)}`);
      window.StudyForge.openOverlay(`
        <div class="office-overlay-head">
          <div><span class="office-eyebrow">${escapeHtml(doc.category)} · ${escapeHtml(doc.doc_number)}</span><h2>${escapeHtml(doc.title)}</h2><p>${escapeHtml(doc.department)} · ${escapeHtml(doc.summary)}</p></div>
          <button type="button" class="office-icon-button" data-office-close-overlay>${icon('close')}</button>
        </div>
        ${doc.sections.map((section) => `
          <section class="office-panel" style="margin-top:12px">
            <h3 style="margin:0;font-family:var(--serif);font-size:20px;font-weight:500">${escapeHtml(section.heading)}</h3>
            ${section.paragraphs.map((paragraph) => `<p style="color:var(--ink-soft);font-size:12px;line-height:1.8">${escapeHtml(paragraph)}</p>`).join('')}
          </section>`).join('')}
        <div class="office-overlay-actions"><button type="button" class="office-button-secondary" data-office-close-overlay>关闭</button></div>
      `, 'office-detail-overlay');
    } catch (error) {
      window.StudyForge.toast(error.message || '无法打开文档');
    }
  }

  async function searchKnowledge(form) {
    const query = new FormData(form).get('q')?.toString().trim() || '';
    state.knowledgeQuery = query;
    if (!query) {
      state.knowledgeResults = null;
      await loadSection($('#office-root'), 'knowledge');
      return;
    }
    try {
      state.knowledgeResults = await request(`/knowledge/search?q=${encodeURIComponent(query)}`);
      await loadSection($('#office-root'), 'knowledge');
    } catch (error) {
      window.StudyForge.toast(error.message || '检索失败');
    }
  }

  function readFileAsDataUrl(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result || ''));
      reader.onerror = () => reject(new Error('图片读取失败'));
      reader.readAsDataURL(file);
    });
  }

  async function submitLostFound(form) {
    const button = form.querySelector('[type="submit"]');
    if (button) button.disabled = true;
    try {
      const values = Object.fromEntries(new FormData(form).entries());
      const file = form.querySelector('[name="image"]')?.files?.[0];
      if (file && file.size > 2 * 1024 * 1024) throw new Error('图片不能超过 2MB');
      const imageData = file ? await readFileAsDataUrl(file) : '';
      await request('/lost-found', {
        method: 'POST',
        body: {
          kind: values.kind,
          campus: values.campus,
          title: values.title,
          description: values.description || '',
          category: values.category || '其他',
          keywords: values.keywords || '',
          place: values.place || '',
          contact: values.contact || '',
          image_data: imageData,
        },
      });
      window.StudyForge.toast('信息已发布。');
      state.lostFoundKind = values.kind;
      state.lostFoundCampus = values.campus;
      await loadSection($('#office-root'), 'lostfound');
    } catch (error) {
      window.StudyForge.toast(error.message || '发布失败');
    } finally {
      if (button) button.disabled = false;
    }
  }

  async function submitFeedback(form) {
    const button = form.querySelector('[type="submit"]');
    if (button) button.disabled = true;
    try {
      const values = Object.fromEntries(new FormData(form).entries());
      await request('/feedback', {
        method: 'POST',
        body: {
          category: values.category || '其他',
          content: values.content,
          anonymous: Boolean(form.querySelector('[name="anonymous"]')?.checked),
        },
      });
      window.StudyForge.toast('反馈已提交。');
      await loadSection($('#office-root'), 'feedback');
    } catch (error) {
      window.StudyForge.toast(error.message || '提交失败');
    } finally {
      if (button) button.disabled = false;
    }
  }

  async function markNotificationsRead() {
    try {
      await request('/notifications/read', { method: 'POST', body: {} });
      window.StudyForge.toast('通知已全部标记为已读。');
      await loadSection($('#office-root'), 'notifications');
    } catch (error) {
      window.StudyForge.toast(error.message || '操作失败');
    }
  }

  async function handleClick(event) {
    if (event.defaultPrevented) return;
    const sectionButton = event.target.closest('[data-office-section]');
    if (sectionButton && !sectionButton.classList.contains('office-session-button')) {
      setSection(sectionButton.dataset.officeSection);
      return;
    }

    if (event.target.closest('[data-office-refresh]')) {
      await loadSection($('#office-root'), state.section);
      return;
    }

    const closeOverlay = event.target.closest('[data-office-close-overlay]');
    if (closeOverlay) {
      window.StudyForge.closeOverlay();
      return;
    }

    const confirm = event.target.closest('[data-office-confirm]');
    if (confirm) {
      event.preventDefault();
      await confirmOrder(confirm.dataset.officeConfirm, confirm.dataset.officeConfirmAction);
      return;
    }

    const orderButton = event.target.closest('[data-office-workorder]');
    if (orderButton) {
      await openWorkorder(orderButton.dataset.officeWorkorder);
      return;
    }

    const sessionButton = event.target.closest('[data-office-session]');
    if (sessionButton) {
      state.activeSessionId = sessionButton.dataset.officeSession;
      await loadSection($('#office-root'), 'chat');
      return;
    }

    if (event.target.closest('[data-office-new-session]')) {
      await newSession();
      return;
    }

    const deleteSessionButton = event.target.closest('[data-office-delete-session]');
    if (deleteSessionButton) {
      await deleteSession(deleteSessionButton.dataset.officeDeleteSession);
      return;
    }

    const suggestion = event.target.closest('[data-office-suggestion]');
    if (suggestion) {
      const value = suggestion.dataset.officeSuggestion;
      if (value === '查看工单') {
        setSection('workorders');
        return;
      }
      if (value === '打开办理页面' && state.lastChatWorkflowType) {
        setSection(state.lastChatWorkflowType === 'card_reissue' ? 'card' : state.lastChatWorkflowType === 'network_repair' ? 'repair' : 'leave');
        return;
      }
      if (['校园卡补办', '网络报修', '请假申请'].includes(value)) {
        setSection(value === '校园卡补办' ? 'card' : value === '网络报修' ? 'repair' : 'leave');
        return;
      }
      if (value === '转人工') {
        state.section = 'chat';
        await loadSection($('#office-root'), 'chat');
        const input = $('#office-chat-input');
        if (input) {
          input.value = '转人工';
          input.focus();
        }
        return;
      }
      const input = $('#office-chat-input');
      if (input) {
        input.value = value;
        input.focus();
      }
      return;
    }

    const approval = event.target.closest('[data-office-approval-action]');
    if (approval) {
      await performApproval(
        approval.dataset.officeReviewId,
        approval.dataset.officeApprovalAction,
      );
      return;
    }

    const withdraw = event.target.closest('[data-office-leave-withdraw]');
    if (withdraw) {
      await withdrawLeave(withdraw.dataset.officeLeaveWithdraw);
      return;
    }

    const leaveReturn = event.target.closest('[data-office-leave-return]');
    if (leaveReturn) {
      await returnLeave(leaveReturn.dataset.officeLeaveReturn);
      return;
    }

    const claim = event.target.closest('[data-office-handoff-claim]');
    if (claim) {
      await claimHandoff(claim.dataset.officeHandoffClaim);
      return;
    }

    const resolve = event.target.closest('[data-office-handoff-resolve]');
    if (resolve) {
      await resolveHandoff(resolve.dataset.officeHandoffResolve, resolve.dataset.officeHandoffResult || 'completed');
      return;
    }

    const knowledgeDoc = event.target.closest('[data-office-knowledge-doc]');
    if (knowledgeDoc) {
      await openKnowledgeDocument(knowledgeDoc.dataset.officeKnowledgeDoc);
      return;
    }

    const knowledgeCategory = event.target.closest('[data-office-knowledge-category]');
    if (knowledgeCategory) {
      state.knowledgeCategory = knowledgeCategory.dataset.officeKnowledgeCategory;
      state.knowledgeResults = null;
      await loadSection($('#office-root'), 'knowledge');
      return;
    }

    if (event.target.closest('[data-office-clear-knowledge]')) {
      state.knowledgeResults = null;
      state.knowledgeQuery = '';
      await loadSection($('#office-root'), 'knowledge');
      return;
    }

    const lostFoundClose = event.target.closest('[data-office-lostfound-close]');
    if (lostFoundClose) {
      if (!window.confirm('标记这条信息为已解决？')) return;
      try {
        await request(`/lost-found/${encodeURIComponent(lostFoundClose.dataset.officeLostfoundClose)}/close`, { method: 'POST' });
        await loadSection($('#office-root'), 'lostfound');
      } catch (error) {
        window.StudyForge.toast(error.message || '操作失败');
      }
      return;
    }

    if (event.target.closest('[data-office-lostfound-refresh]')) {
      await loadSection($('#office-root'), 'lostfound');
      return;
    }

    if (event.target.closest('[data-office-notifications-read]')) {
      await markNotificationsRead();
      return;
    }

    const notification = event.target.closest('[data-office-notification]');
    if (notification) {
      try {
        await request('/notifications/read', {
          method: 'POST',
          body: { notification_id: notification.dataset.officeNotification },
        });
        await loadSection($('#office-root'), 'notifications');
      } catch (error) {
        window.StudyForge.toast(error.message || '操作失败');
      }
    }
  }

  async function handleSubmit(event) {
    const form = event.target.closest('[data-office-form]');
    if (!form) return;
    event.preventDefault();
    const kind = form.dataset.officeForm;
    if (kind === 'workflow') await submitWorkflow(form);
    else if (kind === 'knowledge-search') await searchKnowledge(form);
    else if (kind === 'lostfound') await submitLostFound(form);
    else if (kind === 'feedback') await submitFeedback(form);
  }

  function handleKeydown(event) {
    if (event.target.id !== 'office-chat-input' || event.key !== 'Enter' || event.shiftKey || event.isComposing) {
      return;
    }
    event.preventDefault();
    const form = event.target.closest('#office-chat-form');
    if (form) void sendChat(form);
  }

  function bindGlobalEvents() {
    document.addEventListener('click', (event) => {
      handleClick(event).catch((error) => {
        console.error('Office click handler failed', error);
        window.StudyForge?.toast?.(error.message || '校园操作失败');
      });
    });
    document.addEventListener('submit', (event) => {
      if (event.target.id === 'office-chat-form') {
        event.preventDefault();
        void sendChat(event.target);
        return;
      }
      handleSubmit(event).catch((error) => {
        console.error('Office submit handler failed', error);
        window.StudyForge?.toast?.(error.message || '校园操作失败');
      });
    });
    document.addEventListener('keydown', handleKeydown);
  }

  async function initialize(route = {}) {
    if (!state.initialized) {
      bindGlobalEvents();
      state.initialized = true;
    }
    const initialMode = ['office', 'life'].includes(route.view) ? route.view : 'study';
    setActive(initialMode);
    try {
      await ensureOverview();
    } catch {
      updateStaffNavigation();
    }
    const savedMode = localStorage.getItem(MODE_KEY);
    if (!location.hash && ['office', 'life'].includes(savedMode)) {
      if (savedMode === 'office') {
        setActive('office');
        setSection(localStorage.getItem(SECTION_KEY) || 'home', { render: false });
        window.StudyForgeNavigate?.('#/office?section=' + encodeURIComponent(state.section));
      } else {
        setActive('life');
        window.StudyForgeNavigate?.('#/life');
      }
    }
  }

  window.StudyForgeOffice = {
    initialize,
    render,
    mount,
    setActive,
  };

  if (!state.initialized) {
    bindGlobalEvents();
    state.initialized = true;
  }

  const autoInitialize = () => {
    const officeActive = location.hash.startsWith("#/office");
    const lifeActive = location.hash.startsWith("#/life");
    initialize({ view: officeActive ? "office" : (lifeActive ? "life" : "today") }).catch((error) => {
      console.warn("NovaFlow office initialization failed", error);
    });
  };
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", () => window.setTimeout(autoInitialize, 0), { once: true });
  } else {
    window.setTimeout(autoInitialize, 0);
  }
})();
