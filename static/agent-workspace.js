(() => {
  const AGENT_API = '/api/v1/agent';
  const EVENT_TYPES = [
    'task.created',
    'task.running',
    'task.failed',
    'task.cancelled',
    'task.paused',
    'task.completed',
    'task.summary',
    'agent.repair_requested',
    'plan.updated',
    'assistant.started',
    'assistant.delta',
    'assistant.completed',
    'tool.pending',
    'tool.started',
    'tool.succeeded',
    'tool.failed',
    'tool.denied',
    'terminal.output',
    'command.background_started',
    'workspace.changed',
    'approval.required',
  ];

  const A = {
    loaded: false,
    loading: null,
    status: null,
    workspaces: [],
    archivedWorkspaces: [],
    activeWorkspaceId: '',
    tree: [],
    selectedFile: null,
    fileContent: '',
    fileDirty: false,
    changes: [],
    terminalHistory: [],
    terminalOutput: [],
    background: [],
    gitStatus: null,
    mcpServers: [],
    skills: [],
    tasks: [],
    activeTaskId: '',
    activeTask: null,
    events: [],
    approvals: [],
    taskSummary: null,
    streamingAnswer: '',
    stream: null,
    seenEvents: new Set(),
    leftCollapsed: false,
    rightCollapsed: false,
    leftWidth: Number(localStorage.getItem('studyforge-agent-left-width')) || 250,
    rightWidth: Number(localStorage.getItem('studyforge-agent-right-width')) || 320,
    bottomOpen: false,
    rightTab: 'files',
    mobilePanel: '',
    search: '',
    refreshTimer: 0,
    theme: localStorage.getItem('studyforge-agent-theme') || 'light',
    busy: false,
    directPending: null,
    attachPaths: [],
    mode: localStorage.getItem('studyforge-ai-mode') || 'chat',
    browserWorkspaceMode: ['local', 'server'].includes(localStorage.getItem('novaflow-browser-agent-environment'))
      ? localStorage.getItem('novaflow-browser-agent-environment') : '',
  };

  function esc(value) {
    return window.escapeHtml(String(value ?? ''));
  }

  function attr(value) {
    return window.escapeAttr(String(value ?? ''));
  }

  function icon(name) {
    return window.icon(name);
  }

  function currentProject() {
    return A.workspaces.find((item) => item.id === A.activeWorkspaceId) || null;
  }

  function currentConversation() {
    return state.aiConversations.find((item) => item.id === state.aiConversationId) || null;
  }

  function conversationTasks(conversationId) {
    return A.tasks
      .filter((item) => item.conversation_id === conversationId)
      .sort((left, right) => String(right.updated_at).localeCompare(String(left.updated_at)));
  }

  function latestTaskForConversation(conversationId) {
    return conversationTasks(conversationId)[0] || null;
  }

  function taskStatusLabel(status) {
    return {
      queued: '等待执行',
      running: '执行中',
      waiting_approval: '等待审批',
      interrupted: '已暂停',
      completed: '已完成',
      failed: '失败',
      cancelled: '已停止',
      paused: '已暂停',
    }[status] || '待开始';
  }

  function eventTone(type) {
    if (type.includes('failed') || type.includes('denied')) return 'is-error';
    if (type.includes('approval')) return 'is-warning';
    if (type.includes('completed') || type.includes('succeeded')) return 'is-success';
    return '';
  }

  function renderCodeBlockSafe(value) {
    return window.renderRichText(value);
  }

  function renderTaskTrace() {
    const visible = A.events.filter((event) => ![
      'assistant.delta',
      'assistant.started',
      'task.created',
      'task.running',
    ].includes(event.eventType));
    if (!visible.length) return '';
    const calls = new Map();
    const terminal = [];
    const plans = [];
    for (const event of visible) {
      const payload = event.payload || {};
      if (event.eventType === 'tool.pending') {
        calls.set(payload.toolCallId, {
          id: payload.toolCallId,
          tool: payload.tool,
          arguments: payload.arguments || {},
          reason: payload.reason || '',
          status: 'pending',
          result: null,
        });
      } else if (event.eventType === 'tool.started') {
        const call = calls.get(payload.toolCallId) || {
          id: payload.toolCallId,
          tool: payload.tool,
          arguments: payload.arguments || {},
        };
        call.status = 'running';
        calls.set(payload.toolCallId, call);
      } else if (event.eventType === 'tool.succeeded' || event.eventType === 'tool.failed' || event.eventType === 'tool.denied') {
        const call = calls.get(payload.toolCallId) || {
          id: payload.toolCallId,
          tool: payload.tool,
          arguments: {},
        };
        call.status = event.eventType === 'tool.succeeded' ? 'succeeded' : event.eventType === 'tool.denied' ? 'denied' : 'failed';
        call.result = payload.result || { message: payload.message };
        calls.set(payload.toolCallId, call);
      } else if (event.eventType === 'terminal.output') {
        terminal.push({ ...payload, eventId: event.eventId });
      } else if (event.eventType === 'plan.updated') {
        plans.push(payload);
      }
    }
    const callCards = [...calls.values()].map((call) => `
      <article class="agent-tool-card is-${attr(call.status)}">
        <div class="agent-tool-icon">${call.status === 'running' ? '<span class="inline-loader"></span>' : call.status === 'succeeded' ? icon('check') : '!'}</div>
        <div>
          <div class="agent-tool-head"><strong>${esc(call.tool)}</strong><span>${call.status === 'running' ? '执行中' : call.status === 'succeeded' ? '已完成' : call.status === 'denied' ? '已拒绝' : '失败'}</span></div>
          ${call.reason ? `<p>${esc(call.reason)}</p>` : ''}
          <details><summary>查看参数与结果</summary><pre>${esc(JSON.stringify({ arguments: call.arguments, result: call.result }, null, 2))}</pre></details>
        </div>
      </article>`).join('');
    const terminalCards = terminal.map((item) => `
      <details class="agent-terminal-event" ${item.exitCode !== 0 ? 'open' : ''}>
        <summary><code>$ ${esc(item.command || '')}</code><span class="${item.exitCode === 0 ? 'is-ok' : 'is-bad'}">exit ${esc(item.exitCode ?? '?')} · ${esc(item.durationMs || 0)}ms</span></summary>
        ${item.stdout ? `<pre>${esc(item.stdout)}</pre>` : ''}
        ${item.stderr ? `<pre class="is-stderr">${esc(item.stderr)}</pre>` : ''}
      </details>`).join('');
    return `<section class="agent-run-trace"><header><strong>执行过程</strong><span>${calls.size} 次工具 · ${terminal.length} 条命令</span></header>${plans.length ? `<p class="agent-plan-summary">${esc(plans.at(-1)?.summary || '')}</p>` : ''}${callCards}${terminalCards}</section>`;
  }

  function renderPlan() {
    const plan = A.activeTask?.plan || latestTaskForConversation(state.aiConversationId)?.plan || [];
    if (!plan.length) return '';
    return `<section class="agent-plan">
      <header><strong>任务计划</strong><span>${taskStatusLabel(A.activeTask?.status || 'queued')}</span></header>
      <ol>${plan.map((step) => `<li class="is-${attr(step.status)}"><span>${step.status === 'completed' ? icon('check') : step.status === 'in_progress' ? '<i></i>' : ''}</span><p>${esc(step.title)}</p></li>`).join('')}</ol>
    </section>`;
  }

  function renderMessages() {
    const messages = state.aiMessages || [];
    const messageHtml = messages.map((message) => `
      <article class="agent-message is-${attr(message.role)}">
        <div class="agent-message-author">${message.role === 'user' ? '<span>你</span>' : `<span>${icon('spark')}</span><strong>NovaFlow Agent</strong>`}</div>
        <div class="rich-answer agent-rich-answer">${message.role === 'user'
          ? `<p class="agent-plain-text">${esc(message.content)}</p>`
          : renderCodeBlockSafe(message.content)}</div>
      </article>`).join('');
    const streaming = A.streamingAnswer
      ? `<article class="agent-message is-assistant is-streaming"><div class="agent-message-author"><span>${icon('spark')}</span><strong>NovaFlow Agent</strong></div><div class="rich-answer agent-rich-answer">${renderCodeBlockSafe(A.streamingAnswer)}</div></article>`
      : '';
    if (!messageHtml && !streaming) {
      return `<div class="agent-empty-state">
        <span>${icon('spark')}</span>
        <h2>把问题、资料和项目操作放在一个工作区</h2>
        <p>普通问题可以直接提问；需要读写文件或运行测试时，先创建并选择服务端工作区。</p>
        <div>
          <button type="button" data-agent-suggest="解释自注意力为什么可以并行">解释一个概念</button>
          <button type="button" data-agent-suggest="阅读项目，找出测试失败原因并修复">修复一个项目</button>
          <button type="button" data-agent-suggest="根据我的资料整理一份复习计划">整理学习计划</button>
        </div>
      </div>`;
    }
    return `${messageHtml}${streaming}${renderTaskTrace()}`;
  }

  function renderApproval() {
    const approval = A.approvals.find((item) => item.status === 'pending');
    if (!approval) return '';
    const payload = approval.payload || {};
    const preview = payload.preview || {};
    return `<section class="agent-approval-card">
      <div><span>需要你的确认</span><strong>${esc(approval.summary)}</strong><p>${esc(payload.reason || 'Agent 准备执行一个需要授权的操作。')}</p></div>
      <pre>${esc(preview.diff || JSON.stringify({ tool: payload.tool, arguments: payload.arguments }, null, 2))}</pre>
      <div><button type="button" class="button-secondary" data-agent-approval="${attr(approval.id)}" data-decision="denied">拒绝</button><button type="button" class="button-primary" data-agent-approval="${attr(approval.id)}" data-decision="approved">允许一次</button></div>
    </section>`;
  }

  function renderDirectApproval() {
    const pending = A.directPending;
    if (!pending) return '';
    return `<section class="agent-approval-card agent-direct-approval">
      <div><span>本地改动预览</span><strong>在左侧工作区创建 ${esc(pending.path)}</strong><p>确认后会写入 Desktop 本地工作区，再重新读取校验。</p></div>
      <pre>${pending.existed ? `− ${esc(pending.before)}` : '新建文件'}\n+ ${esc(pending.content)}</pre>
      <div><button type="button" class="button-secondary" data-agent-direct-cancel>取消</button><button type="button" class="button-primary" data-agent-direct-apply ${A.busy ? 'disabled' : ''}>确认写入</button></div>
    </section>`;
  }

  function renderExecutionSummary() {
    const summary = A.taskSummary || A.activeTask?.state?.execution_summary;
    if (!summary) return '';
    return `<section class="agent-execution-summary is-${attr(summary.status || 'completed')}">
      <header><div><strong>${summary.status === 'completed' ? '执行结果' : '任务未完成'}</strong><span>${summary.filesChanged?.length || 0} 个文件 · ${summary.commandsRun?.length || 0} 条命令</span></div>${summary.status === 'completed' ? icon('check') : '!'}</header>
      ${summary.filesChanged?.length ? `<div class="agent-summary-files">${summary.filesChanged.map((path) => `<code>${esc(path)}</code>`).join('')}</div>` : ''}
      ${summary.tests?.length ? `<div class="agent-summary-tests">${summary.tests.map((test) => `<span class="${test.exitCode === 0 ? 'is-ok' : 'is-bad'}">${esc(test.command)} · ${test.exitCode === 0 ? '通过' : `失败 (${esc(test.exitCode)})`}</span>`).join('')}</div>` : '<p class="agent-summary-muted">本次任务没有运行自动化测试。</p>'}
      ${summary.remainingIssues?.length ? `<div class="agent-summary-issues"><strong>遗留问题</strong>${summary.remainingIssues.map((issue) => `<p>${esc(issue)}</p>`).join('')}</div>` : ''}
    </section>`;
  }

  function renderConversationList() {
    const needle = A.search.trim().toLowerCase();
    const items = state.aiConversations.filter((item) => {
      if (state.aiArchivedConversationIds.has(item.id)) return false;
      return !needle
        || String(item.title || '').toLowerCase().includes(needle)
        || String(item.preview || '').toLowerCase().includes(needle);
    });
    return items.map((item) => {
      const latest = item.latest_task || latestTaskForConversation(item.id);
      return `<div class="agent-session-row ${item.id === state.aiConversationId ? 'is-active' : ''}">
        <button type="button" class="agent-session-open" data-agent-conversation="${attr(item.id)}">
          <span>${esc(item.title || '新对话')}</span>
          <small>${esc(item.preview || '还没有消息').slice(0, 58)}</small>
        </button>
        <span class="agent-session-state is-${attr(latest?.status || 'idle')}">${taskStatusLabel(latest?.status || '')}</span>
        <button type="button" class="agent-mini-button" data-agent-conversation-menu="${attr(item.id)}" aria-label="会话操作">⋯</button>
      </div>`;
    }).join('') || '<p class="agent-list-empty">没有匹配的会话</p>';
  }

  function renderWorkspaceList() {
    return A.workspaces.map((workspace) => `
      <div class="agent-project-wrap">
        <button type="button" class="agent-project-row ${workspace.id === A.activeWorkspaceId ? 'is-active' : ''}" data-agent-workspace="${attr(workspace.id)}">
          <span>${icon('folder')}</span>
          <span><strong>${esc(workspace.name)}</strong><small>${esc(workspace.permission === 'full' ? '完整工作区' : workspace.permission === 'approval' ? '写入需审批' : '只读')}</small></span>
        </button>
        <button type="button" class="agent-favorite ${workspace.favorite ? 'is-active' : ''}" data-agent-favorite="${attr(workspace.id)}" aria-label="${workspace.favorite ? '取消收藏' : '收藏工作区'}">${workspace.favorite ? '★' : '☆'}</button>
      </div>`).join('') || '<p class="agent-list-empty">还没有工作区</p>';
  }

  function folderDepth(path) {
    return Math.max(0, String(path).split('/').length - 1);
  }

  function renderFileTree() {
    if (!A.activeWorkspaceId) return '<div class="agent-panel-empty"><strong>没有选择工作区</strong><p>新建工作区后可以上传文件或 ZIP。</p></div>';
    if (!A.tree.length) return '<div class="agent-panel-empty"><strong>工作区是空的</strong><p>上传文件、文件夹或 ZIP 项目开始。</p></div>';
    return `<div class="agent-file-tree">${A.tree.map((item) => `
      <button type="button" class="agent-file-row is-${attr(item.kind)}" data-agent-file="${attr(item.path)}" style="--depth:${folderDepth(item.path)}">
        <span>${item.kind === 'directory' ? icon('folder') : (item.extension || item.name).replace('.', '').slice(0, 4).toUpperCase()}</span>
        <strong>${esc(item.name)}</strong>
        ${item.kind === 'file' ? `<small>${Math.max(1, Math.round((item.size || 0) / 1024))} KB</small>` : ''}
      </button>`).join('')}</div>`;
  }

  function renderFileViewer() {
    if (!A.selectedFile) return '';
    const item = A.tree.find((entry) => entry.path === A.selectedFile);
    if (!item) return '';
    if (!item.text) {
      return `<section class="agent-file-viewer"><header><div><strong>${esc(item.name)}</strong><small>${esc(item.path)}</small></div><div><a class="button-text" href="${AGENT_API}/workspaces/${encodeURIComponent(A.activeWorkspaceId)}/download?path=${encodeURIComponent(item.path)}" download>下载</a><button type="button" class="button-text" data-agent-delete-file>删除</button><button type="button" class="agent-mini-button" data-agent-close-file>×</button></div></header><div class="agent-panel-empty"><strong>二进制或图片文件</strong><p>${Math.max(1, Math.round((item.size || 0) / 1024))} KB。Agent 可以在工作区中处理该路径。</p></div></section>`;
    }
    return `<section class="agent-file-viewer"><header><div><strong>${esc(item.name)}</strong><small>${esc(item.path)}</small></div><div><a class="button-text" href="${AGENT_API}/workspaces/${encodeURIComponent(A.activeWorkspaceId)}/download?path=${encodeURIComponent(item.path)}" download>下载</a><button type="button" class="button-text ${A.fileDirty ? 'is-dirty' : ''}" data-agent-save-file ${A.fileDirty ? '' : 'disabled'}>${A.fileDirty ? '保存修改' : '已保存'}</button><button type="button" class="button-text" data-agent-delete-file>删除</button><button type="button" class="agent-mini-button" data-agent-close-file>×</button></div></header><textarea id="agent-file-editor" spellcheck="false">${esc(A.fileContent)}</textarea></section>`;
  }

  function renderChanges() {
    if (!A.changes.length) return '<div class="agent-panel-empty"><strong>还没有文件修改</strong><p>Agent 或手动编辑后的 Diff 会显示在这里。</p></div>';
    return A.changes.map((change) => `
      <article class="agent-change-card">
        <header><div><strong>${esc(change.path)}</strong><small>${esc(change.created_at)} · ${esc(change.status)} · ${change.source === 'terminal' ? '终端命令' : '文件工具'} · ${esc(change.change_type || 'modified')}</small></div><div>${change.status === 'applied' ? `<button type="button" class="button-text" data-agent-accept="${attr(change.id)}">确认保留</button>` : ''}${['applied', 'accepted'].includes(change.status) ? `<button type="button" class="button-text" data-agent-rollback="${attr(change.id)}">撤销</button>` : ''}</div></header>
        <pre>${esc(change.diff || '内容没有差异')}</pre>
      </article>`).join('');
  }

  function renderStatusPanel() {
    const workspace = currentProject();
    const executionMode = A.status?.executionMode || 'disabled';
    const executionLabel = executionMode === 'docker'
      ? 'Docker 隔离容器'
      : executionMode === 'local-process'
        ? '开发环境受限进程'
        : '生产环境终端已禁用';
    return `<div class="agent-status-panel">
      <section><span>执行环境</span><strong>${esc(executionLabel)}</strong><p>${executionMode === 'docker' ? '命令在无网络、只读根文件系统、限制 CPU/内存/PID 的容器中执行。' : '命令在服务端工作区执行，不接收模型 API Key。公网部署前应切换 Docker 容器。'}</p></section>
      <section><span>当前工作区</span><strong>${esc(workspace?.name || '普通对话')}</strong><p>${workspace ? `${A.tree.filter((item) => item.kind === 'file').length} 个文件 · ${A.changes.length} 条修改记录` : '没有文件或命令权限'}</p></section>
      <section><span>任务调度</span><strong>${esc(A.status?.workerMode === 'queue' ? '持久队列 + 独立 Worker' : '开发内联线程')}</strong><p>${A.status?.workerMode === 'queue' ? `${(A.status?.workers || []).filter((worker) => worker.status === 'running').length} 个 Worker 运行中 · 排队 ${esc(A.status?.queue?.queued || 0)} 个任务` : '生产环境应使用独立 Worker 进程。'}</p></section>
      <section><span>运行限制</span><strong>${esc(A.status?.limits?.iterations || 14)} 轮 / ${esc(A.status?.limits?.toolCalls || 30)} 次工具</strong><p>任务可中断、恢复；高风险操作必须审批。</p></section>
      <section><span>实时连接</span><strong>${A.stream ? '已连接' : '未运行'}</strong><p>事件带序号保存，刷新后可以继续读取。</p></section>
      <section><span>后台进程</span><strong>${A.background.filter((item) => item.running).length} 个运行中</strong>${A.background.map((item) => `<p><code>${esc(item.command)}</code> ${item.running ? `<button type="button" class="button-text" data-agent-stop-background="${attr(item.backgroundId)}">停止</button>` : `exit ${esc(item.exitCode ?? '?')}`}</p>`).join('') || '<p>没有后台进程。</p>'}</section>
      <section><span>Git 状态</span><strong>${A.gitStatus?.repository ? '已检测到仓库' : '尚未检查'}</strong>${A.gitStatus ? `<pre>${esc(A.gitStatus.stdout || A.gitStatus.stderr || '工作区没有 Git 仓库')}</pre>` : ''}<button type="button" class="button-text" data-agent-git-status>检查 Git 状态</button></section>
    </div>`;
  }

  function renderRightPanel() {
    if (A.rightCollapsed) return '';
    return `<aside class="agent-right">
      <button type="button" class="agent-resize-handle is-right" data-agent-resizer="right" aria-label="调整右栏宽度"></button>
      <header class="agent-panel-head"><div class="agent-tabs"><button type="button" class="${A.rightTab === 'files' ? 'is-active' : ''}" data-agent-right-tab="files">文件</button><button type="button" class="${A.rightTab === 'changes' ? 'is-active' : ''}" data-agent-right-tab="changes">Diff ${A.changes.length ? `<b>${A.changes.length}</b>` : ''}</button><button type="button" class="${A.rightTab === 'status' ? 'is-active' : ''}" data-agent-right-tab="status">状态</button></div><div><button type="button" class="agent-mini-button" data-agent-new-file title="新建文件">＋</button><button type="button" class="agent-mini-button" data-agent-upload title="上传文件">${icon('upload')}</button><button type="button" class="agent-mini-button" data-agent-upload-folder title="导入文件夹">▤</button><button type="button" class="agent-mini-button" data-agent-upload-zip title="导入 ZIP">ZIP</button><button type="button" class="agent-mini-button" data-agent-collapse-right title="收起右侧">×</button></div></header>
      <div class="agent-right-body">
        ${A.rightTab === 'files' ? `${renderFileTree()}${renderFileViewer()}` : ''}
        ${A.rightTab === 'changes' ? renderChanges() : ''}
        ${A.rightTab === 'status' ? renderStatusPanel() : ''}
      </div>
    </aside>`;
  }

  function renderBottom() {
    if (!A.bottomOpen) return '';
    return `<section class="agent-bottom">
      <header><div><strong>终端与运行日志</strong><span>${A.terminalHistory.length} 条历史命令</span></div><button type="button" class="agent-mini-button" data-agent-close-bottom>×</button></header>
      <div class="agent-bottom-grid">
        <div class="agent-terminal">
          <div class="agent-terminal-output">${A.terminalHistory.length ? [...A.terminalHistory].reverse().map((item) => `<div><code>$ ${esc(item.command)}</code>${item.stdout ? `<pre>${esc(item.stdout)}</pre>` : ''}${item.stderr ? `<pre class="is-stderr">${esc(item.stderr)}</pre>` : ''}<small>exit ${esc(item.exit_code ?? '?')} · ${esc(item.duration_ms)}ms</small></div>`).join('') : '<p>选择工作区后，可以直接运行测试、构建或受控脚本。</p>'}</div>
          <form id="agent-terminal-form"><span>$</span><input id="agent-terminal-command" autocomplete="off" placeholder="python -m pytest -q"><button type="submit">运行</button></form>
        </div>
        <div class="agent-event-log">${A.events.map((event) => `<div class="${eventTone(event.eventType)}"><time>${esc(String(event.timestamp || '').slice(11, 19))}</time><span>${esc(event.eventType)}</span><p>${esc(event.payload?.message || event.payload?.tool || event.payload?.command || '')}</p></div>`).join('') || '<p>任务开始后，工具与状态事件会显示在这里。</p>'}</div>
      </div>
    </section>`;
  }

  function renderModeSwitch() {
    return `<div class="ai-view-mode-bar">
      <div class="ai-view-mode-switch" role="tablist" aria-label="AI 使用模式">
        <button type="button" role="tab" aria-selected="${A.mode !== 'agent'}" data-ai-mode="chat" class="${A.mode !== 'agent' ? 'is-active' : ''}">普通对话</button>
        <button type="button" role="tab" aria-selected="${A.mode === 'agent'}" data-ai-mode="agent" class="${A.mode === 'agent' ? 'is-active' : ''}">Coding Agent</button>
      </div>
      <span>普通问答与 Coding Agent 分开记录</span>
    </div>`;
  }

  function renderBrowserEnvironmentSwitch() {
    const desktop = window.StudyForgeDesktop?.state?.role === 'desktop-local';
    const current = A.browserWorkspaceMode || (desktop ? 'server' : 'local');
    return `<div class="agent-browser-environment" role="group" aria-label="Coding Agent 工作环境">
      <button type="button" class="${current === 'local' ? 'is-active' : ''}" data-agent-browser-environment="local">本机文件夹</button>
      <button type="button" class="${current === 'server' ? 'is-active' : ''}" data-agent-browser-environment="server">${desktop ? 'Runtime 项目' : '云端项目'}</button>
      <span>${current === 'local' ? '由浏览器授权，只在选定文件夹内读写' : desktop ? '本机 Runtime 工作区，支持模型工具与终端' : '文件上传到账号的云端工作区'}</span>
    </div>`;
  }

  function render() {
    if (A.mode !== 'agent') {
      return window.renderStudyForgeChat?.({
        modeSwitch: true,
      }) || '<section class="agent-view agent-loading"><strong>普通 AI 对话加载中</strong></section>';
    }
    const desktop = window.StudyForgeDesktop?.state?.role === 'desktop-local';
    if ((A.browserWorkspaceMode || (desktop ? 'server' : 'local')) === 'local') {
      return window.BrowserLocalAgent?.render(`${renderModeSwitch()}${renderBrowserEnvironmentSwitch()}`)
        || '<section class="agent-view agent-loading"><strong>本地文件工作台加载中</strong></section>';
    }
    if (!A.loaded) {
      ensureLoaded();
      return `<section class="agent-view agent-loading"><div class="inline-loader"></div><strong>正在连接 Agent 工作区</strong><p>读取模型、会话和工作区状态。</p></section>`;
    }
    const conversation = currentConversation();
    const workspace = currentProject();
    const latestTask = A.activeTaskId
      ? (A.activeTask?.id === A.activeTaskId
        ? A.activeTask
        : A.tasks.find((item) => item.id === A.activeTaskId))
      : latestTaskForConversation(state.aiConversationId);
    const title = conversation?.title || '新对话';
    const modelReady = Boolean(A.status?.modelReady);
    const activeModel = state.modelProfiles.find((item) => item.is_active && item.status === 'ok');
    requestAnimationFrame(() => {
      highlightAgentCode();
      const scroll = document.querySelector('.agent-messages');
      if (scroll) scroll.scrollTop = scroll.scrollHeight;
    });
    return `<section class="agent-view-page agent-page-theme-${attr(A.theme)}">
      ${renderModeSwitch()}
      ${renderBrowserEnvironmentSwitch()}
      <section class="agent-view agent-theme-${attr(A.theme)} ${A.leftCollapsed ? 'is-left-collapsed' : ''} ${A.rightCollapsed ? 'is-right-collapsed' : ''} ${A.mobilePanel ? `is-mobile-${attr(A.mobilePanel)}` : ''}">
      <button type="button" class="agent-mobile-scrim" data-agent-mobile-close aria-label="关闭面板"></button>
      <div class="agent-workspace-shell" style="--agent-left:${A.leftWidth}px;--agent-right:${A.rightWidth}px">
        ${A.leftCollapsed ? '' : `<aside class="agent-left">
          <header class="agent-brand"><div><span>${icon('spark')}</span><strong>NovaFlow Agent</strong></div><button type="button" class="agent-mini-button" data-agent-collapse-left title="收起左侧">×</button></header>
          <button type="button" class="agent-new-task" data-agent-new>＋ 新建对话</button>
          <label class="agent-search">${icon('search')}<input id="agent-session-search" value="${attr(A.search)}" placeholder="搜索会话"></label>
          <div class="agent-left-section"><div class="agent-left-title"><span>最近会话</span><b>${state.aiConversations.length}</b></div><div class="agent-session-list">${renderConversationList()}</div></div>
          <div class="agent-left-section is-projects"><div class="agent-left-title"><span>工作区</span><button type="button" data-agent-new-workspace>＋</button></div><div class="agent-project-list">${renderWorkspaceList()}</div></div>
          <div class="agent-left-section is-files"><div class="agent-left-title"><span>当前项目文件</span><button type="button" data-agent-new-file title="新建文件">＋</button></div>${renderFileTree()}</div>
          <div class="agent-left-footer">
            <button type="button" data-agent-toggle-theme>${A.theme === 'dark' ? '切换浅色' : '切换深色'}</button>
            <button type="button" data-agent-open-model>模型设置</button>
            <button type="button" class="is-wide" data-agent-extensions>MCP 与 Skills</button>
            <details class="agent-help"><summary>能力与边界</summary><p>文件、终端和 Diff 都由服务端真实执行。危险操作会暂停等待审批；模型永远拿不到 API Key。</p></details>
          </div>
          <button type="button" class="agent-resize-handle is-left" data-agent-resizer="left" aria-label="调整左栏宽度"></button>
        </aside>`}
        <button type="button" class="agent-collapsed-rail is-left" data-agent-collapse-left>›</button>
        <main class="agent-center">
          <header class="agent-main-head">
            <div class="agent-title-block"><span>${icon('folder')}</span><div><input id="agent-conversation-title" value="${attr(title)}" data-agent-title-conversation="${attr(conversation?.id || '')}" ${conversation ? '' : 'disabled'} aria-label="对话标题"><p>${esc(workspace?.name || '普通对话')} · ${taskStatusLabel(latestTask?.status || '')}</p></div></div>
            <div class="agent-main-actions">
              <button type="button" class="agent-mini-button agent-mobile-only" data-agent-mobile="left" title="会话与工作区">☰</button>
              ${latestTask && ['running', 'queued', 'waiting_approval'].includes(latestTask.status) ? `<button type="button" class="button-secondary" data-agent-pause="${attr(latestTask.id)}">暂停</button><button type="button" class="button-secondary" data-agent-stop="${attr(latestTask.id)}">停止</button>` : ''}
              ${['interrupted', 'paused'].includes(latestTask?.status || '') ? `<button type="button" class="button-secondary" data-agent-resume="${attr(latestTask.id)}">继续</button>` : ''}
              ${latestTask?.status === 'completed' && latestTask.workspace_id ? `<button type="button" class="button-secondary" data-agent-rollback-task="${attr(latestTask.id)}">撤销本任务修改</button>` : ''}
              <button type="button" class="agent-mini-button" data-agent-toggle-bottom title="终端与日志">⌨</button>
              <button type="button" class="agent-mini-button agent-mobile-only" data-agent-mobile="right" title="文件与 Diff">▤</button>
              ${A.rightCollapsed ? `<button type="button" class="agent-mini-button" data-agent-collapse-right title="展开右侧">‹</button>` : ''}
            </div>
          </header>
          <div class="agent-run-strip">
            <span class="agent-current-model ${modelReady ? 'is-ready' : ''}"><span>当前模型</span><strong>${esc(activeModel?.name || '未连接')}</strong><button type="button" data-agent-open-model>切换</button></span>
            ${latestTask ? `<span>${esc(latestTask.title)}</span>` : '<span>可选工作区后执行真实任务</span>'}
          </div>
          ${modelReady ? '' : `<div class="agent-model-callout"><div><strong>先连接一个模型</strong><p>普通对话、计划生成和工具决策都使用你在模型设置中验证过的配置。</p></div><button type="button" class="button-secondary" data-agent-open-model>打开模型设置</button></div>`}
          <div class="agent-main-scroll">
            ${renderPlan()}
            ${renderApproval()}
            ${renderDirectApproval()}
            ${renderExecutionSummary()}
            <div class="agent-messages">${renderMessages()}</div>
          </div>
          <form class="agent-composer" id="agent-task-form">
            ${A.attachPaths.length ? `<div class="agent-attachments">${A.attachPaths.map((path) => `<span>${esc(path)}<button type="button" data-agent-remove-attachment="${attr(path)}">×</button></span>`).join('')}</div>` : ''}
            <textarea id="agent-composer" rows="3" maxlength="12000" placeholder="${workspace ? `描述任务，例如：读取项目，找出测试失败原因并修复。` : '问一个学习问题，或选择工作区后执行项目任务。'}"></textarea>
            <div class="agent-composer-row">
              <span class="agent-environment-badge"><span>环境</span><strong>${window.StudyForgeDesktop?.state?.role === 'desktop-local' ? 'Desktop 本地工作区' : '云端项目工作区'}</strong></span>
              <label><span>工作区</span><select id="agent-workspace-select"><option value="">不选择</option>${A.workspaces.map((item) => `<option value="${attr(item.id)}" ${item.id === A.activeWorkspaceId ? 'selected' : ''}>${esc(item.name)}</option>`).join('')}</select></label>
              <label class="agent-permission-pill"><span>权限</span><select id="agent-permission">${workspace ? `<option value="project" ${workspace.permission === 'project' ? 'selected' : ''}>只读</option><option value="approval" ${workspace.permission === 'approval' ? 'selected' : ''}>写入需审批</option><option value="full" ${workspace.permission === 'full' ? 'selected' : ''}>自动执行</option>` : '<option>普通对话</option>'}</select></label>
              <div class="agent-composer-tools"><button type="button" class="agent-mini-button" data-agent-upload title="上传附件">${icon('upload')}</button><button type="button" class="agent-mini-button voice-button" data-agent-voice data-voice-target="agent-composer">${icon('mic')}</button><button type="submit" class="button-primary" ${A.busy ? 'disabled' : ''}>${A.busy ? '执行中…' : '发送'}</button></div>
            </div>
            <p class="agent-composer-note">Enter 发送 · Shift + Enter 换行 · ${window.StudyForgeDesktop?.state?.role === 'desktop-local' ? '文件保存在本机 Runtime 工作区' : '文件保存在云端项目工作区'}</p>
          </form>
        </main>
        ${renderRightPanel()}
        ${A.rightCollapsed ? '<button type="button" class="agent-collapsed-rail is-right" data-agent-collapse-right>‹</button>' : ''}
      </div>
      ${renderBottom()}
      <input id="agent-upload-files" type="file" multiple hidden>
      <input id="agent-upload-folder" type="file" webkitdirectory directory multiple hidden>
      <input id="agent-upload-zip" type="file" accept=".zip" hidden>
      </section>
    </section>`;
  }

  async function ensureLoaded() {
    if (A.loading) return A.loading;
    A.loading = (async () => {
      try {
        const [status, workspaces, conversations, tasks, archived, mcpServers, skills] = await Promise.all([
          window.api(`${AGENT_API}/status`),
          window.api(`${AGENT_API}/workspaces`),
          window.api(`${AGENT_API}/conversations`),
          window.api(`${AGENT_API}/tasks?limit=200`),
          window.api(`${AGENT_API}/workspaces?include_archived=true`),
          window.api(`${AGENT_API}/mcp/servers`),
          window.api(`${AGENT_API}/skills`),
        ]);
        A.status = status;
        A.workspaces = workspaces.items || [];
        A.archivedWorkspaces = (archived.items || []).filter((item) => item.archived_at);
        state.aiConversations = conversations.items || [];
        state.aiArchivedConversationIds = new Set(
          state.aiConversations.filter((item) => item.archived_at).map((item) => item.id),
        );
        A.tasks = tasks.items || [];
        A.mcpServers = mcpServers.items || [];
        A.skills = skills.items || [];
        if (!A.workspaces.some((item) => item.id === A.activeWorkspaceId)) {
          A.activeWorkspaceId = A.workspaces[0]?.id || '';
        }
        if (!state.aiConversationId && state.aiConversations.length) {
          const first = state.aiConversations[0];
          state.aiConversationId = first.id;
          const detail = await window.api(`/api/v1/learning/ai/conversations/${encodeURIComponent(first.id)}`);
          state.aiMessages = detail.messages || [];
        }
        const latest = latestTaskForConversation(state.aiConversationId);
        if (latest && ['queued', 'running', 'waiting_approval', 'interrupted'].includes(latest.status)) {
          A.activeTaskId = latest.id;
          A.activeTask = latest;
          await loadTaskEvents(latest.id);
        } else if (latest?.state?.execution_summary) {
          A.activeTask = latest;
          A.activeTaskId = latest.id;
          A.taskSummary = latest.state.execution_summary;
        }
        if (A.activeWorkspaceId) await loadWorkspaceDetail(A.activeWorkspaceId, false);
        A.loaded = true;
      } catch (error) {
        window.toast(error.message, 'error');
        A.loaded = true;
      } finally {
        A.loading = null;
        window.render();
      }
    })();
    return A.loading;
  }

  async function loadWorkspaceDetail(workspaceId, shouldRender = true) {
    if (!workspaceId) {
      A.tree = [];
      A.changes = [];
      A.terminalHistory = [];
      return;
    }
    const [tree, changes, terminal, background] = await Promise.all([
      window.api(`${AGENT_API}/workspaces/${encodeURIComponent(workspaceId)}/tree`),
      window.api(`${AGENT_API}/workspaces/${encodeURIComponent(workspaceId)}/changes`),
      window.api(`${AGENT_API}/workspaces/${encodeURIComponent(workspaceId)}/terminal`),
      window.api(`${AGENT_API}/workspaces/${encodeURIComponent(workspaceId)}/background`),
    ]);
    A.tree = tree.items || [];
    A.changes = changes.items || [];
    A.terminalHistory = terminal.items || [];
    A.background = background.items || [];
    if (A.selectedFile && !A.tree.some((item) => item.path === A.selectedFile && item.kind === 'file')) {
      A.selectedFile = null;
      A.fileContent = '';
    }
    if (shouldRender) window.render();
  }

  async function loadTaskEvents(taskId) {
    const [task, approvals, events] = await Promise.all([
      window.api(`${AGENT_API}/tasks/${encodeURIComponent(taskId)}`),
      window.api(`${AGENT_API}/tasks/${encodeURIComponent(taskId)}/approvals`),
      window.api(`${AGENT_API}/tasks/${encodeURIComponent(taskId)}/event-list?after=0`),
    ]);
    A.activeTask = task;
    A.tasks = [
      task,
      ...A.tasks.filter((item) => item.id !== task.id),
    ];
    A.approvals = approvals.items || [];
    A.events = events.items || [];
    A.seenEvents = new Set(A.events.map((event) => event.eventId));
    A.streamingAnswer = ['running', 'queued', 'waiting_approval'].includes(task.status)
      ? (A.activeTask?.state?.final_content || '')
      : '';
    if (['running', 'queued', 'waiting_approval'].includes(task.status)) streamTask(taskId);
  }

  function applyEvent(event) {
    if (!event || A.seenEvents.has(event.eventId)) return;
    A.seenEvents.add(event.eventId);
    A.events.push(event);
    if (event.eventType === 'assistant.delta') {
      A.streamingAnswer += event.payload?.content || '';
    }
    if (event.eventType === 'assistant.completed') {
      A.streamingAnswer = '';
    }
    if (event.eventType === 'task.summary') {
      A.taskSummary = event.payload || null;
    }
    if (event.eventType === 'task.completed' || event.eventType === 'task.failed' || event.eventType === 'task.cancelled') {
      finishTaskRefresh(event.taskId);
    }
    if (event.eventType === 'approval.required') {
      if (A.stream) {
        A.stream.close();
        A.stream = null;
      }
      loadApprovals(event.taskId);
    }
    scheduleRender();
  }

  function scheduleRender() {
    window.clearTimeout(A.refreshTimer);
    A.refreshTimer = window.setTimeout(() => {
      const draft = document.querySelector('#agent-composer')?.value || '';
      window.render();
      requestAnimationFrame(() => {
        const input = document.querySelector('#agent-composer');
        if (input && draft) input.value = draft;
      });
    }, 70);
  }

  async function finishTaskRefresh(taskId) {
    if (A.stream) {
      A.stream.close();
      A.stream = null;
    }
    try {
      const task = await window.api(`${AGENT_API}/tasks/${encodeURIComponent(taskId)}`);
      A.activeTask = task;
    A.taskSummary = task.state?.execution_summary || null;
      A.tasks = [
        task,
        ...A.tasks.filter((item) => item.id !== task.id),
      ];
      const detail = await window.api(`/api/v1/learning/ai/conversations/${encodeURIComponent(task.conversation_id)}`);
      state.aiMessages = detail.messages || [];
      const conversations = await window.api(`${AGENT_API}/conversations`);
      state.aiConversations = conversations.items || [];
      if (task.workspace_id) await loadWorkspaceDetail(task.workspace_id, false);
    } catch (error) {
      window.toast(error.message, 'error');
    }
    scheduleRender();
  }

  function streamTask(taskId) {
    if (A.stream) A.stream.close();
    A.streamingAnswer = '';
    const url = `${AGENT_API}/tasks/${encodeURIComponent(taskId)}/events?after=0`;
    const source = new EventSource(url, { withCredentials: true });
    A.stream = source;
    for (const type of EVENT_TYPES) {
      source.addEventListener(type, (event) => {
        try {
          applyEvent(JSON.parse(event.data));
        } catch {
          // Ignore malformed events; persisted task state remains authoritative.
        }
      });
    }
    source.onerror = () => {
      if (A.stream === source && !['completed', 'failed', 'cancelled'].includes(A.activeTask?.status || '')) {
        // Browser EventSource reconnects automatically; persisted events deduplicate by eventId.
      }
    };
  }

  async function loadApprovals(taskId) {
    try {
      const data = await window.api(`${AGENT_API}/tasks/${encodeURIComponent(taskId)}/approvals`);
      A.approvals = data.items || [];
      scheduleRender();
    } catch {
      A.approvals = [];
    }
  }

  async function openConversation(conversationId) {
    if (A.stream) {
      A.stream.close();
      A.stream = null;
    }
    state.aiConversationId = conversationId;
    A.activeTaskId = '';
    A.activeTask = null;
    A.taskSummary = null;
    A.events = [];
    A.approvals = [];
    A.streamingAnswer = '';
    const [detail, conversations] = await Promise.all([
      window.api(`/api/v1/learning/ai/conversations/${encodeURIComponent(conversationId)}`),
      window.api(`${AGENT_API}/conversations`),
    ]);
    state.aiMessages = detail.messages || [];
    state.aiConversations = conversations.items || [];
    const latest = latestTaskForConversation(conversationId);
    if (latest) {
      A.activeTaskId = latest.id;
      A.activeTask = latest;
      await loadTaskEvents(latest.id);
    }
    window.render();
  }

  async function newConversation() {
    if (A.stream) {
      A.stream.close();
      A.stream = null;
    }
    state.aiConversationId = '';
    state.aiMessages = [];
    A.activeTaskId = '';
    A.activeTask = null;
    A.taskSummary = null;
    A.events = [];
    A.approvals = [];
    A.streamingAnswer = '';
    window.render();
    requestAnimationFrame(() => document.querySelector('#agent-composer')?.focus());
  }

  async function createTask(message) {
    if (!message.trim() || A.busy) return;
    let direct;
    try { direct = window.BrowserLocalAgent?.parseCreate(message); }
    catch (error) { window.toast(error.message, 'error'); return; }
    if (direct) {
      await prepareDirectWrite(direct, message);
      return;
    }
    A.busy = true;
    window.render();
    try {
      const workspaceId = document.querySelector('#agent-workspace-select')?.value || A.activeWorkspaceId;
      const result = await window.api(`${AGENT_API}/tasks`, {
        method: 'POST',
        body: JSON.stringify({
          conversation_id: state.aiConversationId,
          workspace_id: workspaceId,
          message,
        }),
      });
      state.aiConversationId = result.conversation.id;
      state.aiMessages = result.conversation.messages || [];
      A.activeTaskId = result.task.id;
      A.activeTask = result.task;
      A.taskSummary = null;
      A.events = [];
      A.seenEvents = new Set();
      A.streamingAnswer = '';
      A.busy = false;
      streamTask(result.task.id);
      window.render();
    } catch (error) {
      A.busy = false;
      window.toast(error.message, 'error');
      window.render();
    }
  }

  async function prepareDirectWrite(command, message) {
    const workspaceId = document.querySelector('#agent-workspace-select')?.value || A.activeWorkspaceId;
    const workspace = A.workspaces.find((item) => item.id === workspaceId);
    if (!workspace) return window.toast('先在左侧选择或新建本地工作区', 'error');
    if (workspace.permission === 'project') return window.toast('当前工作区为只读，请切换为写入需审批或自动执行', 'error');
    try {
      const tree = await window.api(`${AGENT_API}/workspaces/${encodeURIComponent(workspaceId)}/tree`);
      const entry = tree.items.find((item) => item.path === command.path);
      if (entry && entry.kind !== 'file') throw new Error('目标路径已经是文件夹');
      const existed = !!entry;
      const before = existed
        ? (await window.api(`${AGENT_API}/workspaces/${encodeURIComponent(workspaceId)}/file?path=${encodeURIComponent(command.path)}`)).content || ''
        : '';
      A.directPending = { workspaceId, path: command.path, content: command.content, message, before, existed };
      window.render();
    } catch (error) { window.toast(error.message, 'error'); }
  }

  async function applyDirectWrite() {
    const pending = A.directPending;
    if (!pending || A.busy) return;
    A.busy = true;
    try {
      const tree = await window.api(`${AGENT_API}/workspaces/${encodeURIComponent(pending.workspaceId)}/tree`);
      const currentExists = tree.items.some((item) => item.path === pending.path && item.kind === 'file');
      if (currentExists !== pending.existed) throw new Error('文件在预览后发生变化，请重新提交任务');
      if (currentExists) {
        const current = await window.api(`${AGENT_API}/workspaces/${encodeURIComponent(pending.workspaceId)}/file?path=${encodeURIComponent(pending.path)}`);
        if ((current.content || '') !== pending.before) throw new Error('文件在预览后发生变化，请重新提交任务');
      }
      await window.api(`${AGENT_API}/workspaces/${encodeURIComponent(pending.workspaceId)}/file`, {
        method: 'PUT',
        body: JSON.stringify({ path: pending.path, content: pending.content }),
      });
      const verified = await window.api(`${AGENT_API}/workspaces/${encodeURIComponent(pending.workspaceId)}/file?path=${encodeURIComponent(pending.path)}`);
      if (verified.content !== pending.content) throw new Error('写入后校验失败');
      if (!state.aiConversationId || latestTaskForConversation(state.aiConversationId)) {
        const created = await window.api('/api/v1/learning/ai/conversations', {
          method: 'POST',
          body: JSON.stringify({ title: pending.message.slice(0, 64) }),
        });
        state.aiConversationId = created.id;
      }
      A.activeTaskId = '';
      A.activeTask = null;
      A.taskSummary = null;
      A.events = [];
      A.approvals = [];
      const saved = await window.api(`/api/v1/learning/ai/conversations/${encodeURIComponent(state.aiConversationId)}/local-result`, {
        method: 'POST',
        body: JSON.stringify({
          user_message: pending.message,
          assistant_message: `已在 ${window.StudyForgeDesktop?.state?.role === 'desktop-local' ? 'Desktop 本地工作区' : '云端项目工作区'}${pending.existed ? '更新' : '创建'} ${pending.path}，并重新读取确认内容。`,
        }),
      });
      state.aiMessages = saved.messages || [];
      const conversations = await window.api(`${AGENT_API}/conversations`);
      state.aiConversations = conversations.items || [];
      A.directPending = null;
      await loadWorkspaceDetail(pending.workspaceId, false);
      await openFile(pending.path);
      window.toast(`已${pending.existed ? '更新' : '创建'} ${pending.path}`);
    } catch (error) { window.toast(error.message, 'error'); }
    finally { A.busy = false; window.render(); }
  }

  function openWorkspaceDialog() {
    window.openOverlay(`
      <div class="overlay-head"><div><span class="tag">Agent 工作区</span><h2>创建一个受控项目空间</h2><p>文件保存在当前账号名下，Agent 的读写与命令都限制在此目录。</p></div><button type="button" class="icon-close" data-close-overlay>${icon('close')}</button></div>
      <form id="agent-workspace-form" class="agent-modal-form">
        <label><span>工作区名称</span><input id="agent-workspace-name" maxlength="80" placeholder="例如：数据结构课程设计" required></label>
        <label><span>权限策略</span><select id="agent-workspace-permission"><option value="approval">写入与命令需审批</option><option value="full">安全操作用户自动执行</option><option value="project">只读检查</option></select></label>
        <div class="overlay-actions"><button type="button" class="button-secondary" data-close-overlay>取消</button><button type="submit" class="button-primary">创建工作区</button></div>
      </form>`, 'agent-workspace-overlay');
  }

  function openNewFileDialog() {
    if (!A.activeWorkspaceId) return window.toast('先选择一个工作区', 'error');
    window.openOverlay(`
      <div class="overlay-head"><div><span class="tag">工作区文件</span><h2>新建文本文件</h2><p>创建后立即写入服务端工作区并记录 Diff。</p></div><button type="button" class="icon-close" data-close-overlay>${icon('close')}</button></div>
      <form id="agent-file-form" class="agent-modal-form">
        <label><span>文件路径</span><input id="agent-new-file-path" placeholder="src/notes.md" required></label>
        <label><span>初始内容</span><textarea id="agent-new-file-content" rows="8"></textarea></label>
        <div class="overlay-actions"><button type="button" class="button-secondary" data-close-overlay>取消</button><button type="submit" class="button-primary">创建文件</button></div>
      </form>`, 'agent-file-overlay');
  }

  function openExtensionsDialog() {
    window.openOverlay(`
      <div class="overlay-head"><div><span class="tag">可扩展工具</span><h2>MCP 与 Skills</h2><p>MCP 工具会进入统一权限和审批流程；Skill 只提供任务指导，不直接获得系统权限。</p></div><button type="button" class="icon-close" data-close-overlay>${icon('close')}</button></div>
      <div class="agent-extensions-grid">
        <section>
          <h3>MCP Servers</h3>
          <div class="agent-extension-list">${A.mcpServers.map((server) => `<div><span><strong>${esc(server.name)}</strong><small>${esc(server.url)}</small></span><a href="${attr(server.url)}" target="_blank" rel="noreferrer">打开</a></div>`).join('') || '<p>尚未连接 MCP Server。</p>'}</div>
          <form id="agent-mcp-form" class="agent-modal-form compact">
            <label><span>名称</span><input id="agent-mcp-name" placeholder="课程资料 MCP" required></label>
            <label><span>HTTP Endpoint</span><input id="agent-mcp-url" placeholder="https://example.com/mcp" required></label>
            <label><span>Headers JSON（可选）</span><textarea id="agent-mcp-headers" rows="3">{}</textarea></label>
            <button type="submit" class="button-secondary">添加并发现工具</button>
          </form>
        </section>
        <section>
          <h3>Skills</h3>
          <div class="agent-extension-list">${A.skills.map((skill) => `<div><span><strong>${esc(skill.name)}</strong><small>${esc(skill.description || '')}</small></span></div>`).join('') || '<p>尚未导入 Skill。</p>'}</div>
          <form id="agent-skill-form" class="agent-modal-form compact">
            <label><span>Skill 内容</span><textarea id="agent-skill-content" rows="9" placeholder="---&#10;name: thesis-review&#10;description: 论文审阅流程&#10;---&#10;&#10;具体指导..." required></textarea></label>
            <button type="submit" class="button-secondary">导入 Skill</button>
          </form>
        </section>
      </div>`, 'agent-extensions-overlay');
  }

  function openSessionMenu(conversationId, x, y) {
    document.querySelector('.agent-session-menu')?.remove();
    const menu = document.createElement('div');
    menu.className = 'agent-session-menu';
    menu.style.left = `${Math.min(window.innerWidth - 190, Math.max(8, x))}px`;
    menu.style.top = `${Math.min(window.innerHeight - 130, Math.max(8, y))}px`;
    menu.innerHTML = `<button type="button" data-agent-rename-session="${attr(conversationId)}">${icon('edit')}重命名</button><button type="button" data-agent-archive-session="${attr(conversationId)}">${icon('folder')}归档</button><button type="button" class="is-danger" data-agent-delete-session="${attr(conversationId)}">${icon('trash')}删除</button>`;
    document.body.appendChild(menu);
  }

  async function renameConversation(conversationId) {
    const current = state.aiConversations.find((item) => item.id === conversationId);
    const title = window.prompt('新的会话名称', current?.title || '');
    if (!title?.trim()) return;
    try {
      const updated = await window.api(`/api/v1/learning/ai/conversations/${encodeURIComponent(conversationId)}`, {
        method: 'PATCH',
        body: JSON.stringify({ title: title.trim() }),
      });
      state.aiConversations = state.aiConversations.map((item) => item.id === updated.id ? { ...item, ...updated } : item);
      window.render();
    } catch (error) {
      window.toast(error.message, 'error');
    }
  }

  async function deleteConversation(conversationId) {
    if (!window.confirm('删除这段会话及其消息？')) return;
    try {
      await window.api(`/api/v1/learning/ai/conversations/${encodeURIComponent(conversationId)}`, { method: 'DELETE' });
      state.aiConversations = state.aiConversations.filter((item) => item.id !== conversationId);
      if (state.aiConversationId === conversationId) await newConversation();
      else window.render();
    } catch (error) {
      window.toast(error.message, 'error');
    }
  }

  async function uploadFileList(fileList) {
    if (!A.activeWorkspaceId || !fileList?.length) return;
    try {
      const files = [];
      for (const file of [...fileList].slice(0, 500)) {
        const path = file.webkitRelativePath || file.name;
        if (file.size > 2 * 1024 * 1024) continue;
        files.push({ path, content_base64: await window.readFileBase64(file) });
      }
      if (!files.length) throw new Error('没有可上传的小于 2MB 文件');
      await window.api(`${AGENT_API}/workspaces/${encodeURIComponent(A.activeWorkspaceId)}/files`, {
        method: 'POST',
        body: JSON.stringify({ files }),
      });
      A.attachPaths = [...new Set([...A.attachPaths, ...files.map((item) => item.path)])];
      await loadWorkspaceDetail(A.activeWorkspaceId);
      window.toast(`已上传 ${files.length} 个文件。`);
    } catch (error) {
      window.toast(error.message, 'error');
    }
  }

  async function uploadZip(file) {
    if (!A.activeWorkspaceId || !file) return;
    try {
      await window.api(`${AGENT_API}/workspaces/${encodeURIComponent(A.activeWorkspaceId)}/archive`, {
        method: 'POST',
        body: JSON.stringify({
          filename: file.name,
          content_base64: await window.readFileBase64(file),
        }),
      });
      await loadWorkspaceDetail(A.activeWorkspaceId);
      window.toast('ZIP 项目已安全解压到工作区。');
    } catch (error) {
      window.toast(error.message, 'error');
    }
  }

  async function openFile(path) {
    const item = A.tree.find((entry) => entry.path === path);
    if (!item || item.kind !== 'file') return;
    A.selectedFile = path;
    if (item.text) {
      try {
        const data = await window.api(`${AGENT_API}/workspaces/${encodeURIComponent(A.activeWorkspaceId)}/file?path=${encodeURIComponent(path)}`);
        A.fileContent = data.content || '';
      } catch (error) {
        window.toast(error.message, 'error');
        A.fileContent = '';
      }
    }
    A.fileDirty = false;
    window.render();
  }

  async function saveFile() {
    if (!A.selectedFile) return;
    try {
      const result = await window.api(`${AGENT_API}/workspaces/${encodeURIComponent(A.activeWorkspaceId)}/file`, {
        method: 'PUT',
        body: JSON.stringify({ path: A.selectedFile, content: A.fileContent }),
      });
      A.fileDirty = false;
      await loadWorkspaceDetail(A.activeWorkspaceId, false);
      window.toast(result.diff ? '文件已保存并生成 Diff。' : '文件没有变化。');
      window.render();
    } catch (error) {
      window.toast(error.message, 'error');
    }
  }

  async function deleteSelectedFile() {
    if (!A.selectedFile || !A.activeWorkspaceId) return;
    if (!window.confirm(`删除工作区文件「${A.selectedFile}」？`)) return;
    try {
      await window.api(`${AGENT_API}/workspaces/${encodeURIComponent(A.activeWorkspaceId)}/file?path=${encodeURIComponent(A.selectedFile)}`, {
        method: 'DELETE',
      });
      A.selectedFile = null;
      A.fileContent = '';
      A.fileDirty = false;
      await loadWorkspaceDetail(A.activeWorkspaceId);
      window.toast('文件已删除，并保留可回滚记录。');
    } catch (error) {
      window.toast(error.message, 'error');
    }
  }

  async function rollback(changeId) {
    try {
      await window.api(`${AGENT_API}/changes/${encodeURIComponent(changeId)}/rollback`, { method: 'POST' });
      await loadWorkspaceDetail(A.activeWorkspaceId);
      window.toast('文件修改已撤销。');
    } catch (error) {
      window.toast(error.message, 'error');
    }
  }

  async function runTerminal(command) {
    if (!A.activeWorkspaceId || !command.trim()) return;
    const form = document.querySelector('#agent-terminal-form');
    const button = form?.querySelector('button[type=submit]');
    window.setExamButtonBusy?.(button, true, '运行中…');
    try {
      const result = await window.api(`${AGENT_API}/workspaces/${encodeURIComponent(A.activeWorkspaceId)}/terminal`, {
        method: 'POST',
        body: JSON.stringify({ command, timeout_ms: 30000 }),
      });
      A.terminalOutput.push(result);
      await loadWorkspaceDetail(A.activeWorkspaceId, false);
      window.render();
    } catch (error) {
      window.toast(error.message, 'error');
    } finally {
      window.setExamButtonBusy?.(button, false);
    }
  }

  async function handleApproval(id, decision) {
    try {
      await window.api(`${AGENT_API}/approvals/${encodeURIComponent(id)}`, {
        method: 'POST',
        body: JSON.stringify({ decision }),
      });
      A.approvals = A.approvals.map((item) => item.id === id ? { ...item, status: decision } : item);
      if (decision === 'approved') streamTask(A.activeTaskId);
      else streamTask(A.activeTaskId);
      window.toast(decision === 'approved' ? '已允许本次操作。' : '已拒绝本次操作。');
      window.render();
    } catch (error) {
      window.toast(error.message, 'error');
    }
  }

  function highlightAgentCode() {
    document.querySelectorAll('.agent-view .code-block').forEach((block) => {
      const code = block.querySelector('code');
      const label = block.querySelector('span')?.textContent || 'text';
      if (!code || code.dataset.highlighted) return;
      code.dataset.highlighted = '1';
      const text = code.textContent || '';
      const tokenRe = /(#[^\n]*|\/\/[^\n]*|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|\b(?:async|await|class|const|def|else|export|for|from|function|if|import|in|let|new|pass|return|try|except|raise|while|with|yield|True|False|None|var)\b)/g;
      let output = '';
      let last = 0;
      for (const match of text.matchAll(tokenRe)) {
        output += esc(text.slice(last, match.index));
        const token = match[0];
        const kind = token.startsWith('#') || token.startsWith('//')
          ? 'tok-comment'
          : /^['"]/.test(token)
            ? 'tok-string'
            : 'tok-keyword';
        output += `<span class="${kind}">${esc(token)}</span>`;
        last = match.index + token.length;
      }
      output += esc(text.slice(last));
      code.innerHTML = output;
      block.dataset.language = label.toLowerCase();
    });
  }

  function setTheme() {
    A.theme = A.theme === 'dark' ? 'light' : 'dark';
    localStorage.setItem('studyforge-agent-theme', A.theme);
    window.render();
  }

  document.addEventListener('click', async (event) => {
    const browserEnvironment = event.target.closest('[data-agent-browser-environment]');
    if (browserEnvironment) {
      A.browserWorkspaceMode = browserEnvironment.dataset.agentBrowserEnvironment === 'server' ? 'server' : 'local';
      localStorage.setItem('novaflow-browser-agent-environment', A.browserWorkspaceMode);
      window.render();
      return;
    }
    if (!document.querySelector('.agent-view')) return;
    const target = event.target;
    if (target.closest('[data-agent-direct-cancel]')) { A.directPending = null; window.render(); return; }
    if (target.closest('[data-agent-direct-apply]')) return applyDirectWrite();
    if (!target.closest('.agent-session-menu')) document.querySelector('.agent-session-menu')?.remove();
    if (target.closest('[data-agent-new]')) return newConversation();
    const conversationMenu = target.closest('[data-agent-conversation-menu]');
    if (conversationMenu) {
      event.stopPropagation();
      const rect = conversationMenu.getBoundingClientRect();
      return openSessionMenu(conversationMenu.dataset.agentConversationMenu, rect.right - 170, rect.bottom + 5);
    }
    const renameSession = target.closest('[data-agent-rename-session]');
    if (renameSession) {
      document.querySelector('.agent-session-menu')?.remove();
      return renameConversation(renameSession.dataset.agentRenameSession);
    }
    const archiveSession = target.closest('[data-agent-archive-session]');
    if (archiveSession) {
      const conversationId = archiveSession.dataset.agentArchiveSession;
      await window.api(`/api/v1/learning/ai/conversations/${encodeURIComponent(conversationId)}`, {
        method: 'PATCH',
        body: JSON.stringify({ archived: true }),
      }).catch((error) => window.toast(error.message, 'error'));
      state.aiArchivedConversationIds.add(conversationId);
      document.querySelector('.agent-session-menu')?.remove();
      if (state.aiConversationId === conversationId) return newConversation();
      return window.render();
    }
    const deleteSession = target.closest('[data-agent-delete-session]');
    if (deleteSession) {
      document.querySelector('.agent-session-menu')?.remove();
      return deleteConversation(deleteSession.dataset.agentDeleteSession);
    }
    const conversation = target.closest('[data-agent-conversation]');
    if (conversation) return openConversation(conversation.dataset.agentConversation);
    const workspace = target.closest('[data-agent-workspace]');
    if (workspace) {
      A.activeWorkspaceId = workspace.dataset.agentWorkspace;
      A.selectedFile = null;
      A.fileContent = '';
      await loadWorkspaceDetail(A.activeWorkspaceId);
      return;
    }
    const favorite = target.closest('[data-agent-favorite]');
    if (favorite) {
      event.stopPropagation();
      const current = A.workspaces.find((item) => item.id === favorite.dataset.agentFavorite);
      try {
        const updated = await window.api(`${AGENT_API}/workspaces/${encodeURIComponent(favorite.dataset.agentFavorite)}`, {
          method: 'PATCH',
          body: JSON.stringify({ favorite: !current?.favorite }),
        });
        A.workspaces = A.workspaces.map((item) => item.id === updated.id ? updated : item);
        A.workspaces.sort((left, right) => Number(right.favorite) - Number(left.favorite));
        window.render();
      } catch (error) {
        window.toast(error.message, 'error');
      }
      return;
    }
    if (target.closest('[data-agent-new-workspace]')) return openWorkspaceDialog();
    if (target.closest('[data-agent-upload]')) return document.querySelector('#agent-upload-files')?.click();
    if (target.closest('[data-agent-upload-folder]')) return document.querySelector('#agent-upload-folder')?.click();
    if (target.closest('[data-agent-upload-zip]')) return document.querySelector('#agent-upload-zip')?.click();
    if (target.closest('[data-agent-open-model]')) return window.openModelSettings?.(false);
    if (target.closest('[data-agent-extensions]')) return openExtensionsDialog();
    if (target.closest('[data-agent-git-status]')) {
      if (!A.activeWorkspaceId) return;
      try {
        A.gitStatus = await window.api(`${AGENT_API}/workspaces/${encodeURIComponent(A.activeWorkspaceId)}/git-status`);
        window.render();
      } catch (error) {
        window.toast(error.message, 'error');
      }
      return;
    }
    if (target.closest('[data-agent-toggle-theme]')) return setTheme();
    const mobile = target.closest('[data-agent-mobile]');
    if (mobile) {
      A.mobilePanel = mobile.dataset.agentMobile === A.mobilePanel ? '' : mobile.dataset.agentMobile;
      return window.render();
    }
    if (target.closest('[data-agent-mobile-close]')) {
      A.mobilePanel = '';
      return window.render();
    }
    if (target.closest('[data-agent-collapse-left]')) {
      if (window.matchMedia('(max-width: 940px)').matches && A.mobilePanel) {
        A.mobilePanel = '';
        return window.render();
      }
      A.leftCollapsed = !A.leftCollapsed;
      return window.render();
    }
    if (target.closest('[data-agent-collapse-right]')) {
      if (window.matchMedia('(max-width: 940px)').matches && A.mobilePanel) {
        A.mobilePanel = '';
        return window.render();
      }
      A.rightCollapsed = !A.rightCollapsed;
      return window.render();
    }
    if (target.closest('[data-agent-toggle-bottom]')) {
      A.bottomOpen = !A.bottomOpen;
      return window.render();
    }
    if (target.closest('[data-agent-close-bottom]')) {
      A.bottomOpen = false;
      return window.render();
    }
    const tab = target.closest('[data-agent-right-tab]');
    if (tab) {
      A.rightTab = tab.dataset.agentRightTab;
      return window.render();
    }
    const file = target.closest('[data-agent-file]');
    if (file) return openFile(file.dataset.agentFile);
    if (target.closest('[data-agent-close-file]')) {
      A.selectedFile = null;
      A.fileContent = '';
      A.fileDirty = false;
      return window.render();
    }
    if (target.closest('[data-agent-save-file]')) return saveFile();
    if (target.closest('[data-agent-delete-file]')) return deleteSelectedFile();
    if (target.closest('[data-agent-new-file]')) return openNewFileDialog();
    const rollbackButton = target.closest('[data-agent-rollback]');
    if (rollbackButton) return rollback(rollbackButton.dataset.agentRollback);
    const acceptButton = target.closest('[data-agent-accept]');
    if (acceptButton) {
      try {
        await window.api(`${AGENT_API}/changes/${encodeURIComponent(acceptButton.dataset.agentAccept)}/accept`, { method: 'POST' });
        await loadWorkspaceDetail(A.activeWorkspaceId);
        window.toast('已确认保留此次修改。');
      } catch (error) {
        window.toast(error.message, 'error');
      }
      return;
    }
    const approval = target.closest('[data-agent-approval]');
    if (approval) return handleApproval(approval.dataset.agentApproval, approval.dataset.decision);
    const stop = target.closest('[data-agent-stop]');
    if (stop) {
      try {
        await window.api(`${AGENT_API}/tasks/${encodeURIComponent(stop.dataset.agentStop)}/cancel`, { method: 'POST' });
        await finishTaskRefresh(stop.dataset.agentStop);
      } catch (error) {
        window.toast(error.message, 'error');
      }
      return;
    }
    const pause = target.closest('[data-agent-pause]');
    if (pause) {
      try {
        await window.api(`${AGENT_API}/tasks/${encodeURIComponent(pause.dataset.agentPause)}/pause`, { method: 'POST' });
        await finishTaskRefresh(pause.dataset.agentPause);
      } catch (error) {
        window.toast(error.message, 'error');
      }
      return;
    }
    const rollbackTask = target.closest('[data-agent-rollback-task]');
    if (rollbackTask) {
      if (!window.confirm('撤销这个 Agent 任务产生的全部文件修改？若文件之后又被改过，冲突项会保留。')) return;
      try {
        const result = await window.api(`${AGENT_API}/tasks/${encodeURIComponent(rollbackTask.dataset.agentRollbackTask)}/rollback`, { method: 'POST' });
        await loadWorkspaceDetail(A.activeWorkspaceId);
        window.toast(
          result.conflicts?.length
            ? `已撤销 ${result.restored.length} 项，${result.conflicts.length} 项发生冲突。`
            : `已撤销 ${result.restored.length} 项文件修改。`,
        );
      } catch (error) {
        window.toast(error.message, 'error');
      }
      return;
    }
    const stopBackground = target.closest('[data-agent-stop-background]');
    if (stopBackground) {
      try {
        await window.api(`${AGENT_API}/background/${encodeURIComponent(stopBackground.dataset.agentStopBackground)}/stop`, { method: 'POST' });
        await loadWorkspaceDetail(A.activeWorkspaceId);
        window.toast('后台进程已停止。');
      } catch (error) {
        window.toast(error.message, 'error');
      }
      return;
    }
    const resume = target.closest('[data-agent-resume]');
    if (resume) {
      try {
        await window.api(`${AGENT_API}/tasks/${encodeURIComponent(resume.dataset.agentResume)}/resume`, { method: 'POST' });
        streamTask(resume.dataset.agentResume);
      } catch (error) {
        window.toast(error.message, 'error');
      }
      return;
    }
    const suggestion = target.closest('[data-agent-suggest]');
    if (suggestion) {
      const input = document.querySelector('#agent-composer');
      if (input) {
        input.value = suggestion.dataset.agentSuggest;
        input.focus();
      }
    }
    const removeAttachment = target.closest('[data-agent-remove-attachment]');
    if (removeAttachment) {
      A.attachPaths = A.attachPaths.filter((path) => path !== removeAttachment.dataset.agentRemoveAttachment);
      window.render();
    }
  });

  document.addEventListener('input', (event) => {
    if (event.target.id === 'agent-file-editor') {
      A.fileContent = event.target.value;
      if (!A.fileDirty) {
        A.fileDirty = true;
        const button = document.querySelector('[data-agent-save-file]');
        if (button) {
          button.disabled = false;
          button.textContent = '保存修改';
          button.classList.add('is-dirty');
        }
      }
    }
    if (event.target.id === 'agent-session-search') {
      A.search = event.target.value;
      scheduleRender();
    }
  });

  document.addEventListener('change', async (event) => {
    if (!document.querySelector('.agent-view')) return;
    if (event.target.id === 'agent-upload-files') {
      await uploadFileList(event.target.files);
      event.target.value = '';
    }
    if (event.target.id === 'agent-upload-folder') {
      await uploadFileList(event.target.files);
      event.target.value = '';
    }
    if (event.target.id === 'agent-upload-zip') {
      await uploadZip(event.target.files?.[0]);
      event.target.value = '';
    }
    if (event.target.id === 'agent-workspace-select') {
      A.activeWorkspaceId = event.target.value;
      await loadWorkspaceDetail(A.activeWorkspaceId);
    }
    if (event.target.id === 'agent-permission' && A.activeWorkspaceId) {
      try {
        const updated = await window.api(`${AGENT_API}/workspaces/${encodeURIComponent(A.activeWorkspaceId)}`, {
          method: 'PATCH',
          body: JSON.stringify({ permission: event.target.value }),
        });
        A.workspaces = A.workspaces.map((item) => item.id === updated.id ? updated : item);
      } catch (error) {
        window.toast(error.message, 'error');
      }
    }
    if (event.target.id === 'agent-conversation-title') {
      const conversationId = event.target.dataset.agentTitleConversation;
      const title = event.target.value.trim();
      if (!conversationId || !title) return;
      try {
        const updated = await window.api(`/api/v1/learning/ai/conversations/${encodeURIComponent(conversationId)}`, {
          method: 'PATCH',
          body: JSON.stringify({ title }),
        });
        state.aiConversations = state.aiConversations.map((item) => item.id === updated.id ? { ...item, ...updated } : item);
      } catch (error) {
        window.toast(error.message, 'error');
      }
    }
  });

  document.addEventListener('submit', async (event) => {
    if (event.target.id === 'agent-task-form') {
      event.preventDefault();
      const input = document.querySelector('#agent-composer');
      const message = input?.value.trim() || '';
      if (!message) return;
      const attachmentLine = A.attachPaths.length ? `\n\n附件路径：\n${A.attachPaths.map((path) => `- ${path}`).join('\n')}` : '';
      A.attachPaths = [];
      input.value = '';
      await createTask(`${message}${attachmentLine}`);
    }
    if (event.target.id === 'agent-workspace-form') {
      event.preventDefault();
      try {
        const created = await window.api(`${AGENT_API}/workspaces`, {
          method: 'POST',
          body: JSON.stringify({
            name: document.querySelector('#agent-workspace-name')?.value.trim(),
            permission: document.querySelector('#agent-workspace-permission')?.value || 'approval',
          }),
        });
        A.workspaces.unshift(created);
        A.activeWorkspaceId = created.id;
        window.closeOverlay();
        await loadWorkspaceDetail(created.id);
      } catch (error) {
        window.toast(error.message, 'error');
      }
    }
    if (event.target.id === 'agent-file-form') {
      event.preventDefault();
      try {
        await window.api(`${AGENT_API}/workspaces/${encodeURIComponent(A.activeWorkspaceId)}/file`, {
          method: 'PUT',
          body: JSON.stringify({
            path: document.querySelector('#agent-new-file-path')?.value.trim(),
            content: document.querySelector('#agent-new-file-content')?.value || '',
          }),
        });
        window.closeOverlay();
        await loadWorkspaceDetail(A.activeWorkspaceId);
      } catch (error) {
        window.toast(error.message, 'error');
      }
    }
    if (event.target.id === 'agent-terminal-form') {
      event.preventDefault();
      const input = document.querySelector('#agent-terminal-command');
      const command = input?.value.trim() || '';
      input.value = '';
      await runTerminal(command);
    }
    if (event.target.id === 'agent-mcp-form') {
      event.preventDefault();
      try {
        let headers = {};
        try {
          headers = JSON.parse(document.querySelector('#agent-mcp-headers')?.value || '{}');
        } catch {
          throw new Error('Headers 必须是合法 JSON');
        }
        const server = await window.api(`${AGENT_API}/mcp/servers`, {
          method: 'POST',
          body: JSON.stringify({
            name: document.querySelector('#agent-mcp-name')?.value.trim(),
            url: document.querySelector('#agent-mcp-url')?.value.trim(),
            headers,
          }),
        });
        await window.api(`${AGENT_API}/mcp/servers/${encodeURIComponent(server.id)}/discover`, { method: 'POST' });
        A.mcpServers.unshift(server);
        window.closeOverlay();
        window.toast('MCP Server 已连接并同步工具。');
        window.render();
      } catch (error) {
        window.toast(error.message, 'error');
      }
    }
    if (event.target.id === 'agent-skill-form') {
      event.preventDefault();
      try {
        const skill = await window.api(`${AGENT_API}/skills`, {
          method: 'POST',
          body: JSON.stringify({
            filename: 'SKILL.md',
            content: document.querySelector('#agent-skill-content')?.value.trim(),
          }),
        });
        A.skills.unshift(skill);
        window.closeOverlay();
        window.toast('Skill 已导入。');
        window.render();
      } catch (error) {
        window.toast(error.message, 'error');
      }
    }
  });

  document.addEventListener('keydown', (event) => {
    if (event.target.id === 'agent-composer' && event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      document.querySelector('#agent-task-form')?.requestSubmit();
    }
    if (event.target.id === 'agent-conversation-title' && event.key === 'Enter') {
      event.preventDefault();
      event.target.blur();
    }
  });

  document.addEventListener('pointerdown', (event) => {
    const handle = event.target.closest('[data-agent-resizer]');
    if (!handle) return;
    event.preventDefault();
    const side = handle.dataset.agentResizer;
    const shell = document.querySelector('.agent-workspace-shell');
    if (!shell) return;
    const startX = event.clientX;
    const startWidth = side === 'left' ? A.leftWidth : A.rightWidth;
    const move = (moveEvent) => {
      const delta = side === 'left'
        ? moveEvent.clientX - startX
        : startX - moveEvent.clientX;
      const next = side === 'left'
        ? Math.max(190, Math.min(380, startWidth + delta))
        : Math.max(240, Math.min(500, startWidth + delta));
      shell.style.setProperty(side === 'left' ? '--agent-left' : '--agent-right', `${next}px`);
    };
    const up = (upEvent) => {
      const delta = side === 'left'
        ? upEvent.clientX - startX
        : startX - upEvent.clientX;
      if (side === 'left') A.leftWidth = Math.max(190, Math.min(380, startWidth + delta));
      else A.rightWidth = Math.max(240, Math.min(500, startWidth + delta));
      localStorage.setItem(
        `studyforge-agent-${side}-width`,
        String(side === 'left' ? A.leftWidth : A.rightWidth),
      );
      document.removeEventListener('pointermove', move);
      document.removeEventListener('pointerup', up);
    };
    document.addEventListener('pointermove', move);
    document.addEventListener('pointerup', up, { once: true });
  });

  window.StudyForgeAgentWorkspace = {
    render,
    ensureLoaded,
    openConversation,
    newConversation,
    setMode(mode) {
      A.mode = mode === 'agent' ? 'agent' : 'chat';
      localStorage.setItem('studyforge-ai-mode', A.mode);
      window.render?.();
    },
    currentMode() {
      return A.mode;
    },
  };
})();
